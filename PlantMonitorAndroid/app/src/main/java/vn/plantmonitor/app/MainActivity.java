package vn.plantmonitor.app;

import android.app.Activity;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;

import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private static final int BACKGROUND = Color.rgb(16, 37, 31);
    private static final int PANEL = Color.rgb(28, 55, 45);
    private static final int TEXT = Color.rgb(239, 247, 235);
    private static final int MUTED = Color.rgb(181, 205, 185);
    private static final int ACCENT = Color.rgb(215, 245, 144);
    private static final int WARNING = Color.rgb(255, 184, 155);

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newFixedThreadPool(2);
    private String baseUrl = "";
    private String token = "";
    private long generation, started;
    private int frames;
    private boolean online;
    private ApiClient.FrameCache cache;
    private android.app.Dialog viewer;
    private ImageView enlarged;
    private boolean active = false;
    private LinearLayout setupCard, dashboard;
    private EditText urlInput, tokenInput;
    private Button topAction;
    private TextView connection, setupError, cameraState, cameraEmpty, healthTitle, healthDetail;
    private TextView station, pump, nutrient, fan, temperature, humidity, soil, lux, alerts, advice, modelNote;
    private ImageView camera;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setStatusBarColor(BACKGROUND);
        getWindow().setNavigationBarColor(BACKGROUND);
        buildUi();
        AlertNotifier.setup(this);
        urlInput.setText(getPreferences(MODE_PRIVATE).getString("server_url", ""));
    }

    @Override protected void onResume() {
        super.onResume();
        active = true;
        java.io.File pair = new java.io.File(getFilesDir(), "pair");
        if (pair.exists()) {
            try (java.io.BufferedReader in = new java.io.BufferedReader(new java.io.FileReader(pair))) {
                urlInput.setText(in.readLine());
                tokenInput.setText(in.readLine());
                connect();
            } catch (Exception ignored) {
                disconnect("Hãy ghép nối lại qua USB.");
            } finally { pair.delete(); }
        } else if (token.isEmpty()) {
            String saved = getPreferences(MODE_PRIVATE).getString("key", "");
            if (!saved.isEmpty()) {
                tokenInput.setText(saved);
                connect();
            }
        } else {
            AlertJobService.schedule(this);
            AlertNotifier.requestPermission(this);
            start();
        }
    }

    @Override protected void onPause() {
        active = false;
        generation++;
        handler.removeCallbacksAndMessages(null);
        super.onPause();
    }

    @Override protected void onDestroy() {
        if (viewer != null) viewer.dismiss();
        worker.shutdownNow();
        super.onDestroy();
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }

    private GradientDrawable shape(int color, int radius) {
        GradientDrawable drawable = new GradientDrawable();
        drawable.setColor(color);
        drawable.setCornerRadius(dp(radius));
        drawable.setStroke(dp(1), Color.rgb(67, 97, 75));
        return drawable;
    }

    private TextView text(String value, int size, int color, boolean bold) {
        TextView view = new TextView(this);
        view.setText(value);
        view.setTextColor(color);
        view.setTextSize(TypedValue.COMPLEX_UNIT_SP, size);
        if (bold) view.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return view;
    }

    private LinearLayout column() {
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        return layout;
    }

    private LinearLayout card(LinearLayout parent) {
        LinearLayout card = column();
        card.setPadding(dp(18), dp(18), dp(18), dp(18));
        card.setBackground(shape(PANEL, 20));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.bottomMargin = dp(12);
        parent.addView(card, params);
        return card;
    }

    private void add(LinearLayout parent, View child, int top) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.topMargin = dp(top);
        parent.addView(child, params);
    }

    private Button button(String label) {
        Button button = new Button(this);
        button.setText(label);
        button.setAllCaps(false);
        button.setTextColor(BACKGROUND);
        button.setBackground(shape(ACCENT, 14));
        button.setMinHeight(dp(48));
        return button;
    }

    private EditText input(String hint) {
        EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setHint(hint);
        input.setHintTextColor(MUTED);
        input.setTextColor(TEXT);
        input.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        input.setPadding(dp(13), dp(10), dp(13), dp(10));
        input.setBackground(shape(BACKGROUND, 12));
        return input;
    }

    private LinearLayout past;
    private TextView totals, journal;
    private final java.util.List<TrendView> charts = new java.util.ArrayList<>();
    private JSONObject history;
    private String historyRange = "week";
    private boolean warningsOnly;
    private long nextHistory;

    private void displayHistory(JSONObject data) {
        history = data;
        JSONArray days = data.optJSONArray("days");
        for (TrendView chart : charts) chart.update(days);
        JSONArray events = data.optJSONArray("events");
        StringBuilder body = new StringBuilder();
        if (events != null) for (int i = 0; i < events.length(); i++) {
            JSONObject event = events.optJSONObject(i);
            boolean warning = "warning".equals(event.optString("kind"));
            if (warningsOnly && !warning) continue;
            if (body.length() > 0) body.append("\n\n");
            body.append(event.optString("time")).append(warning ? "   • Cảnh báo" : "   • Hoạt động")
                .append("\n").append(event.optString("message"));
        }
        journal.setText(data.optString("error", body.length() == 0 ? "Chưa có sự kiện." : body.toString()));
    }

    private void buildUi() {
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(BACKGROUND);
        LinearLayout root = column();
        root.setPadding(dp(16), dp(20), dp(16), dp(28));
        scroll.addView(root);
        setContentView(scroll);

        LinearLayout header = new LinearLayout(this);
        header.setGravity(Gravity.CENTER_VERTICAL);
        TextView brand = text("PLANT MONITOR", 15, ACCENT, true);
        header.addView(brand, new LinearLayout.LayoutParams(0, -2, 1));
        topAction = button("Đổi kết nối");
        topAction.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        topAction.setVisibility(View.GONE);
        topAction.setOnClickListener(view -> new android.app.AlertDialog.Builder(this)
                .setTitle("Quên máy tính này?")
                .setMessage("Bạn sẽ cần ghép nối lại qua USB hoặc nhập mã thủ công.")
                .setNegativeButton("Hủy", null)
                .setPositiveButton("Quên kết nối", (dialog, which) -> disconnect("")).show());
        header.addView(topAction, new LinearLayout.LayoutParams(-2, dp(48)));
        add(root, header, 0);
        connection = text("Chưa kết nối", 12, WARNING, false);
        add(root, connection, 8);
        connection.setPadding(0, 0, 0, dp(16));

        setupCard = card(root);
        add(setupCard, text("Ghép nối với máy tính", 25, TEXT, true), 0);
        add(setupCard, text("Cùng mạng Wi-Fi, kết nối cáp USB rồi chạy pair-usb.ps1 trên máy tính. Lần sau ứng dụng tự kết nối.", 13, MUTED, false), 9);
        Button toggle = button("Kết nối thủ công");
        add(setupCard, toggle, 22);
        LinearLayout manual = column();
        manual.setVisibility(View.GONE);
        add(setupCard, manual, 0);
        toggle.setOnClickListener(v -> {
            boolean expand = manual.getVisibility() == View.GONE;
            manual.setVisibility(expand ? View.VISIBLE : View.GONE);
            toggle.setText(expand ? "Ẩn tùy chọn thủ công" : "Kết nối thủ công");
        });
        add(manual, text("IP MÁY TÍNH", 11, ACCENT, true), 20);
        urlInput = input("192.168.1.10");
        urlInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        add(manual, urlInput, 7);
        add(manual, text("MÃ TRUY CẬP", 11, ACCENT, true), 16);
        tokenInput = input("Dán mã từ tệp .lan-token");
        tokenInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        add(manual, tokenInput, 7);
        Button connect = button("Kết nối");
        connect.setOnClickListener(view -> connect());

        setupError = text("", 12, WARNING, false);
        setupError.setVisibility(View.GONE);
        add(setupCard, setupError, 10);
        add(manual, connect, 16);

        dashboard = column();
        dashboard.setVisibility(View.GONE);
        add(root, dashboard, 0);

        Button switchPage = button("Xem biểu đồ và nhật ký");
        add(dashboard, switchPage, 0);
        LinearLayout live = column();
        add(dashboard, live, 0);
        past = column();
        add(dashboard, past, 0);
        past.setVisibility(View.GONE);
        switchPage.setOnClickListener(v -> {
            boolean opening = past.getVisibility() != View.VISIBLE;
            live.setVisibility(opening ? View.GONE : View.VISIBLE);
            past.setVisibility(opening ? View.VISIBLE : View.GONE);
            switchPage.setText(opening ? "Trở về quan sát" : "Xem biểu đồ và nhật ký");
            nextHistory = 0;
        });
        add(past, text("Diễn biến của cây và môi trường", 22, ACCENT, true), 16);
        Button rangeButton = button("1 tuần ▾");
        add(past, rangeButton, 10);
        final String[] rangeIds = {"hour", "day", "week", "month", "year"};
        final String[] rangeNames = {"1 giờ", "1 ngày", "1 tuần", "1 tháng", "1 năm"};
        rangeButton.setOnClickListener(v -> {
            android.widget.PopupMenu menu = new android.widget.PopupMenu(this, rangeButton);
            for (int i = 0; i < rangeNames.length; i++) menu.getMenu().add(0, i, i, rangeNames[i]);
            menu.setOnMenuItemClickListener(item -> {
                int selected = item.getItemId();
                historyRange = rangeIds[selected];
                rangeButton.setText(rangeNames[selected] + " ▾");
                history = null;
                for (TrendView chart : charts) chart.update(new JSONArray());
                journal.setText("Đang tải…");
                nextHistory = 0;
                return true;
            });
            menu.show();
        });
        add(past, text("Hoa và trái cao nhất trong từng khoảng. Cảm biến lấy trung bình; chỗ trống là lúc chưa có số đo.", 13, MUTED, false), 6);
        String[][] metrics = {{"flowers","Hoa"},{"fruits","Tổng trái"},{"ripe","Trái chín"},
                {"soil","Độ ẩm đất (%)"},{"temp","Nhiệt độ (°C)"},{"humidity","Độ ẩm không khí (%)"}};
        for (String[] metric : metrics) {
            LinearLayout panel = card(past);
            add(panel, text(metric[1], 16, TEXT, true), 0);
            TrendView chart = new TrendView(this, metric[0]);
            charts.add(chart);
            panel.addView(chart, new LinearLayout.LayoutParams(-1, dp(110)));
        }
        LinearLayout log = card(past);
        add(log, text("Nhật ký gần nhất", 20, ACCENT, true), 0);
        Button filter = button("Chỉ xem cảnh báo");
        add(log, filter, 10);
        journal = text("Đang tải…", 14, TEXT, false);
        add(log, journal, 14);
        filter.setOnClickListener(v -> {
            warningsOnly = !warningsOnly;
            filter.setText(warningsOnly ? "Xem tất cả" : "Chỉ xem cảnh báo");
            if (history != null) displayHistory(history);
        });

        LinearLayout cameraCard = card(live);
        cameraState = text("Đang chờ camera", 12, MUTED, false);
        add(cameraCard, cameraState, 0);
        camera = new ImageView(this);
        camera.setContentDescription("Camera cây ớt · Chạm để phóng to");
        camera.setOnClickListener(v -> {
            viewer = new android.app.Dialog(this, android.R.style.Theme_Material_NoActionBar_Fullscreen);
            enlarged = new ImageView(this);
            enlarged.setImageDrawable(camera.getDrawable());
            enlarged.setContentDescription("Chạm để đóng · Nhấn giữ để phóng to hoặc thu nhỏ");
            enlarged.setOnClickListener(image -> viewer.dismiss());
            enlarged.setOnLongClickListener(image -> {
                float scale = image.getScaleX() == 1f ? 2f : 1f;
                image.setScaleX(scale);
                image.setScaleY(scale);
                return true;
            });
            viewer.setContentView(enlarged);
            viewer.setOnDismissListener(dialog -> enlarged = null);
            viewer.show();
        });
        camera.setScaleType(ImageView.ScaleType.FIT_CENTER);
        camera.setBackground(shape(BACKGROUND, 14));
        camera.setVisibility(View.GONE);
        LinearLayout.LayoutParams imageParams = new LinearLayout.LayoutParams(-1, dp(206));
        imageParams.topMargin = dp(12);
        cameraCard.addView(camera, imageParams);
        cameraEmpty = text("Chưa có ảnh camera", 13, MUTED, false);
        cameraEmpty.setGravity(Gravity.CENTER);
        cameraEmpty.setBackground(shape(BACKGROUND, 14));
        LinearLayout.LayoutParams emptyParams = new LinearLayout.LayoutParams(-1, dp(206));
        emptyParams.topMargin = dp(12);
        cameraCard.addView(cameraEmpty, emptyParams);

        totals = text("Hoa —    Trái —    Chín —", 14, ACCENT, true);
        add(cameraCard, totals, 10);
        LinearLayout healthCard = card(live);
        add(healthCard, text("TÌNH TRẠNG LÁ", 11, ACCENT, true), 0);
        healthTitle = text("Chưa đủ dữ liệu", 22, TEXT, true);
        add(healthCard, healthTitle, 8);
        healthDetail = text("Mô hình hiện tại chưa nhận diện bệnh lá.", 12, MUTED, false);
        add(healthCard, healthDetail, 6);

        LinearLayout sensors = card(live);
        LinearLayout first = new LinearLayout(this), second = new LinearLayout(this);
        add(sensors, first, 0);
        add(sensors, second, 18);
        temperature = reading(first, "Nhiệt độ");
        humidity = reading(first, "Độ ẩm không khí");
        soil = reading(second, "Độ ẩm đất");
        lux = reading(second, "Ánh sáng");

        LinearLayout devices = card(live);
        station = text("ESP32-S3", 13, ACCENT, true);
        add(devices, station, 0);
        pump = text("", 14, TEXT, true);
        nutrient = text("", 14, TEXT, true);
        fan = text("", 14, TEXT, true);
        for (TextView row : new TextView[]{pump, nutrient, fan}) add(devices, row, 12);

        LinearLayout alertCard = card(live);
        add(alertCard, text("CẢNH BÁO", 11, ACCENT, true), 0);
        alerts = text("Chưa có cảnh báo.", 14, TEXT, false);
        add(alertCard, alerts, 12);

        LinearLayout adviceCard = card(live);
        add(adviceCard, text("GỢI Ý", 11, ACCENT, true), 0);
        advice = text("Đang chờ dữ liệu.", 14, TEXT, false);
        add(adviceCard, advice, 12);
        modelNote = text("", 11, MUTED, false);
        add(live, modelNote, 4);
        add(live, text("Chỉ xem từ xa · Điều khiển bơm và quạt trên máy tính", 11, MUTED, false), 16);
    }

    private TextView reading(LinearLayout parent, String label) {
        LinearLayout cell = column();
        parent.addView(cell, new LinearLayout.LayoutParams(0, -2, 1));
        add(cell, text(label, 13, MUTED, false), 0);
        TextView value = text("—", 20, TEXT, true);
        add(cell, value, 4);
        return value;
    }

    private void connect() {
        try {
            String url = Rules.validateBaseUrl(urlInput.getText().toString());
            String entered = tokenInput.getText().toString().trim();
            if (!Rules.validToken(entered)) throw new IllegalArgumentException("Dán mã từ .lan-token hoặc ghép nối qua USB.");
            baseUrl = url;
            token = entered;
            tokenInput.setText("");
            getPreferences(MODE_PRIVATE).edit().putString("server_url", url).putString("key", token).apply();
            setupCard.setVisibility(View.GONE);
            topAction.setVisibility(View.VISIBLE);
            start();
            AlertJobService.schedule(this);
            AlertNotifier.requestPermission(this);
        } catch (IllegalArgumentException error) {
            disconnect(error.getMessage());
        }
    }

    private void disconnect(String reason) {
        displayHistory(new JSONObject());
        AlertJobService.cancel(this);
        AlertNotifier.clear(this);
        generation++;
        getPreferences(MODE_PRIVATE).edit().remove("key").apply();
        token = "";
        tokenInput.setText("");
        offline("Chưa kết nối");
        setupCard.setVisibility(View.VISIBLE);
        topAction.setVisibility(View.GONE);
        setupError.setText(reason);
        setupError.setVisibility(reason.isEmpty() ? View.GONE : View.VISIBLE);
    }

    private void offline(String message) {
        online = false;
        cache = new ApiClient.FrameCache();
        connection.setText(message);
        connection.setTextColor(WARNING);
        dashboard.setVisibility(View.GONE);
        showFrame(null);
    }

    private void start() {
        offline("Đang kết nối…");
        frames = 0;
        started = android.os.SystemClock.elapsedRealtime();
        poll(++generation, false);
        poll(generation, true);
    }

    private void poll(long id, boolean video) {
        if (!Rules.current(active, generation, id)) return;
        boolean loadHistory = !video && past.isShown() && android.os.SystemClock.elapsedRealtime() >= nextHistory;
        if (loadHistory) nextHistory = android.os.SystemClock.elapsedRealtime() + 5000;
        String url = baseUrl, key = token;
        String selectedRange = historyRange;
        ApiClient.FrameCache current = cache;
        worker.execute(() -> {
            try {
                if (loadHistory) {
                    try {
                        JSONObject result = ApiClient.history(url, key, selectedRange);
                        handler.post(() -> {
                            if (Rules.current(active, generation, id) && selectedRange.equals(historyRange)) displayHistory(result);
                        });
                    } catch (Exception unavailable) {
                        handler.post(() -> {
                            if (Rules.current(active, generation, id) && selectedRange.equals(historyRange))
                                journal.setText("Không tải được lịch sử. Đang thử lại…");
                        });
                    }
                }
                Object data = video ? ApiClient.frame(url, key, current) : ApiClient.status(url, key);
                handler.post(() -> {
                    if (!Rules.current(active, generation, id)) return;
                    if (video) {
                        if (!online || current != cache) cache = new ApiClient.FrameCache();
                        else if (data != null) showFrame((Bitmap)data);
                    }
                    else render((JSONObject)data);
                    handler.postDelayed(() -> poll(id, video), video ? 16 : 1000);
                });
            } catch (Exception error) {
                handler.post(() -> {
                    if (!Rules.current(active, generation, id)) return;
                    if (error instanceof ApiClient.Unauthorized) {
                        disconnect(error.getMessage());
                        return;
                    }
                    if (video) { cache = new ApiClient.FrameCache(); showFrame(null); }
                    else {
                        if (error instanceof java.io.IOException) AlertNotifier.unavailable(this);
                        offline("Mất kết nối · Đang thử lại. Kiểm tra Wi-Fi và máy tính.");
                    }
                    handler.postDelayed(() -> poll(id, video), 1500);
                });
            }
        });
    }

    private void showFrame(Bitmap image) {
        if (image != null && !online) return;
        camera.setImageBitmap(image);
        camera.setVisibility(image == null ? View.GONE : View.VISIBLE);
        cameraEmpty.setVisibility(image == null ? View.VISIBLE : View.GONE);
        if (image == null && viewer != null && viewer.isShowing()) viewer.dismiss();
        if (enlarged != null) enlarged.setImageBitmap(image);
        if (image != null && ++frames % 30 == 0 && BuildConfig.DEBUG) {
            long elapsed = android.os.SystemClock.elapsedRealtime() - started;
            android.util.Log.i("PlantFrames", frames+" frames / "+elapsed+" ms "+image.getWidth()+"x"+image.getHeight());
        }
    }

    private String reading(JSONObject json, String key, String unit, int digits) {
        if (json == null || json.isNull(key)) return "—";
        double value = json.optDouble(key, Double.NaN);
        if (!Double.isFinite(value)) return "—";
        return String.format(java.util.Locale.forLanguageTag("vi-VN"), "%1$." + digits + "f %2$s", value, unit);
    }

    private String lines(JSONArray array, String fallback, boolean alert) {
        if (array == null || array.length() == 0) return fallback;
        StringBuilder result = new StringBuilder();
        for (int i = 0; i < array.length(); i++) {
            String value = alert ? array.optJSONObject(i) == null ? "" : array.optJSONObject(i).optString("message") : array.optString(i);
            if (!value.isEmpty()) {
                if (result.length() > 0) result.append("\n\n");
                result.append("• ").append(value);
            }
        }
        return result.length() == 0 ? fallback : result.toString();
    }

    private void showDevice(TextView row, String name, String state) {
        row.setText(name + " · " + Rules.deviceLabel(state));
        row.setTextColor("on".equals(state) ? ACCENT : "fault".equals(state) ? WARNING : TEXT);
    }

    private void render(JSONObject status) {
        AlertNotifier.consume(this, status);
        online = true;
        dashboard.setVisibility(View.VISIBLE);
        connection.setText("Đã kết nối · Vừa cập nhật");
        connection.setTextColor(ACCENT);
        JSONObject counts = status.optJSONObject("visual_counts");
        boolean model = status.optBoolean("disease_model_available", false);
        boolean fresh = status.optBoolean("camera_fresh", "đang quan sát".equals(status.optString("camera")));
        totals.setText(fresh && counts != null ? "Hoa " + counts.optInt("chili_flower")
                + "    Trái " + status.optInt("fruit_total") + "    Chín " + counts.optInt("chili_ripe")
                : "Hoa —    Trái —    Chín —");
        JSONArray alertArray = status.optJSONArray("alerts");
        boolean diseaseAlert = false, unclear = false;
        if (alertArray != null) for (int i = 0; i < alertArray.length(); i++) {
            JSONObject item = alertArray.optJSONObject(i);
            if (item == null) continue;
            String code = item.optString("code");
            diseaseAlert |= "diseased".equals(code);
            unclear |= "image_unclear".equals(code);
        }
        cameraState.setTextColor(unclear || !fresh ? WARNING : MUTED);
        cameraState.setText(unclear ? "Ảnh thiếu chi tiết · Kiểm tra ánh sáng và nguồn camera"
                : "Camera · " + status.optString("camera", "chưa có ảnh") + "   ↗");
        healthTitle.setText(Rules.health(model, fresh && !unclear, diseaseAlert,
                counts == null ? 0 : counts.optInt("diseased"), counts == null ? 0 : counts.optInt("healthy")));
        healthTitle.setTextColor(diseaseAlert ? WARNING : TEXT);
        healthDetail.setText(model ? "Chỉ đánh giá vùng lá trong khung camera; kiểm tra cây thật trước khi xử lý." : "Mô hình đang dùng chưa có lớp có bệnh.");
        station.setText(Rules.stationLabel(status.optInt("soil_gpio", -1)));
        showDevice(pump, "Bơm nước", status.optString("pump_state", "unknown"));
        showDevice(nutrient, "Bơm dinh dưỡng", status.optString("nutrient_state", "unknown"));
        showDevice(fan, "Quạt", status.optString("fan_state", "unknown"));
        JSONObject sensor = status.optJSONObject("sensor");
        temperature.setText(reading(sensor, "temperature_c", "°C", 1));
        humidity.setText(reading(sensor, "humidity_pct", "%", 1));
        soil.setText(!status.isNull("soil_percent") ? reading(status, "soil_percent", "%", 1) : reading(sensor, "soil_adc", "ADC", 0));
        lux.setText(reading(sensor, "lux", "lx", 0));
        alerts.setText(lines(alertArray, "Chưa có cảnh báo.", true));
        advice.setText(lines(status.optJSONArray("advice"), "Chưa có gợi ý.", false));
        modelNote.setText(status.optString("model_note", ""));
    }
}
