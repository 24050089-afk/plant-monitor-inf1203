package vn.plantmonitor.app;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.SharedPreferences;
import org.json.JSONObject;

public final class AlertJobService extends JobService {
    private static final int JOB_ID = 2405;
    private volatile boolean stopped;

    static void schedule(Context context) {
        JobScheduler scheduler = context.getSystemService(JobScheduler.class);
        if (scheduler.getPendingJob(JOB_ID) != null) return;
        JobInfo job = new JobInfo.Builder(JOB_ID, new ComponentName(context, AlertJobService.class))
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setPeriodic(15 * 60 * 1000L)
                .setPersisted(true)
                .build();
        scheduler.schedule(job);
    }

    static void cancel(Context context) {
        context.getSystemService(JobScheduler.class).cancel(JOB_ID);
    }

    @Override public boolean onStartJob(JobParameters params) {
        stopped = false;
        new Thread(() -> {
            try {
                SharedPreferences pairing = getSharedPreferences("MainActivity", Context.MODE_PRIVATE);
                String url = pairing.getString("server_url", "");
                String token = pairing.getString("key", "");
                if (!url.isEmpty() && !token.isEmpty()) {
                    JSONObject status = ApiClient.status(url, token);
                    if (!stopped) AlertNotifier.consume(getApplicationContext(), status);
                }
            } catch (ApiClient.Unauthorized invalidPairing) {
                cancel(this);
            } catch (java.io.IOException connectionLost) {
                if (!stopped) AlertNotifier.unavailable(getApplicationContext());
            } catch (Exception unavailable) {
                // Keep the previous alert state; a later successful check can still notify.
            } finally {
                if (!stopped) jobFinished(params, false);
            }
        }, "garden-alert-check").start();
        return true;
    }

    @Override public boolean onStopJob(JobParameters params) {
        stopped = true;
        return true;
    }
}
