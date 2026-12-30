package vn.plantmonitor.app;

import android.Manifest;
import android.app.Activity;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

final class AlertNotifier {
    private static final Object LOCK = new Object();
    private static final String STATE = "garden_alerts";
    private static boolean channelsReady;

    private AlertNotifier() {}

    static void setup(Context context) {
        synchronized (LOCK) {
            if (channelsReady) return;
            NotificationManager manager = context.getSystemService(NotificationManager.class);
            channel(manager, NoticeRules.PLANT, "Dấu hiệu trên cây", NotificationManager.IMPORTANCE_HIGH);
            channel(manager, NoticeRules.HARVEST, "Trái chín", NotificationManager.IMPORTANCE_DEFAULT);
            channel(manager, NoticeRules.ENVIRONMENT, "Môi trường", NotificationManager.IMPORTANCE_DEFAULT);
            channel(manager, NoticeRules.DEVICE, "Thiết bị và kết nối", NotificationManager.IMPORTANCE_HIGH);
            channelsReady = true;
        }
    }

    private static void channel(NotificationManager manager, String id, String name, int importance) {
        NotificationChannel channel = new NotificationChannel(id, name, importance);
        channel.setDescription("Thông báo từ Plant Monitor khi có cảnh báo mới");
        manager.createNotificationChannel(channel);
    }

    static void requestPermission(Activity activity) {
        if (Build.VERSION.SDK_INT < 33 ||
                activity.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED)
            return;
        SharedPreferences preferences = activity.getSharedPreferences(STATE, Context.MODE_PRIVATE);
        if (!preferences.getBoolean("permission_asked", false)) {
            preferences.edit().putBoolean("permission_asked", true).apply();
            activity.requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 40);
        }
    }

    static void clear(Context context) {
        synchronized (LOCK) {
            context.getSharedPreferences(STATE, Context.MODE_PRIVATE).edit()
                    .remove("active").remove("offline").apply();
            context.getSystemService(NotificationManager.class).cancelAll();
        }
    }

    static void unavailable(Context context) {
        setup(context);
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        if (!manager.areNotificationsEnabled() ||
                (Build.VERSION.SDK_INT >= 33 &&
                 context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED))
            return;
        synchronized (LOCK) {
            SharedPreferences preferences = context.getSharedPreferences(STATE, Context.MODE_PRIVATE);
            if (preferences.getBoolean("offline", false)) return;
            preferences.edit().putBoolean("offline", true).apply();
            post(context, manager, "offline", NoticeRules.DEVICE, "Mất kết nối Plant Monitor",
                    "Điện thoại không nhận được dữ liệu mới. Kiểm tra Wi-Fi và máy tính.", "");
        }
    }

    static void consume(Context context, JSONObject status) {
        synchronized (LOCK) {
            SharedPreferences preferences = context.getSharedPreferences(STATE, Context.MODE_PRIVATE);
            if (preferences.getBoolean("offline", false))
                context.getSystemService(NotificationManager.class).cancel("offline".hashCode() & Integer.MAX_VALUE);
            preferences.edit().putBoolean("offline", false).apply();
        }
        if (status.optJSONObject("simulation") != null &&
                status.optJSONObject("simulation").optBoolean("active")) return;
        setup(context);
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        if (!manager.areNotificationsEnabled() ||
                (Build.VERSION.SDK_INT >= 33 &&
                 context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED))
            return;
        JSONArray alerts = status.optJSONArray("alerts");
        Set<String> active = new HashSet<>();
        Map<String, JSONObject> current = new LinkedHashMap<>();
        if (alerts != null) for (int i = 0; i < alerts.length(); i++) {
            JSONObject alert = alerts.optJSONObject(i);
            if (alert == null) continue;
            String code = alert.optString("code");
            if (NoticeRules.category(code) == null) continue;
            String identity = NoticeRules.identity(code);
            active.add(identity);
            current.putIfAbsent(identity, alert);
        }
        synchronized (LOCK) {
            SharedPreferences preferences = context.getSharedPreferences(STATE, Context.MODE_PRIVATE);
            Set<String> previous = new HashSet<>(preferences.getStringSet("active", new HashSet<>()));
            preferences.edit().putStringSet("active", active).apply();
            for (String identity : NoticeRules.fresh(active, previous)) {
                JSONObject alert = current.get(identity);
                String code = alert.optString("code");
                String title = "diseased".equals(code) ? "Dấu hiệu lá bất thường" : alert.optString("title", "Cảnh báo vườn");
                String message = alert.optString("message", "Kiểm tra cây và thiết bị.");
                String action = alert.optString("action");
                post(context, manager, identity, NoticeRules.category(code), title, message, action);
            }
        }
    }

    private static void post(Context context, NotificationManager manager, String identity,
                             String channel, String title, String message, String action) {
        int id = identity.hashCode() & Integer.MAX_VALUE;
        Intent open = new Intent(context, MainActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent pending = PendingIntent.getActivity(context, id, open,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification notice = new Notification.Builder(context, channel)
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setColor(0xffd7f590)
                .setContentTitle(title)
                .setContentText(message)
                .setStyle(new Notification.BigTextStyle().bigText(message + (action.isEmpty() ? "" : "\n" + action)))
                .setContentIntent(pending)
                .setAutoCancel(true)
                .setVisibility(Notification.VISIBILITY_PRIVATE)
                .build();
        manager.notify(id, notice);
    }
}
