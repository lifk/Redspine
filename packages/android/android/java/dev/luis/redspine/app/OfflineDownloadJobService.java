package dev.luis.redspine.app;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;

import java.util.Calendar;

public class OfflineDownloadJobService extends JobService {
    private static final int RP_OFFLINE_JOB_ID = 4206;

    @Override
    public boolean onStartJob(final JobParameters params) {
        Thread worker = new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    rpRun(OfflineDownloadJobService.this);
                } catch (Throwable ignored) {
                } finally {
                    jobFinished(params, false);
                }
            }
        }, "redspine-offline-download");
        worker.start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        return false;
    }

    static boolean hasQueued(Context ctx) {
        try {
            if (ctx == null || ctx.getFilesDir() == null) return false;
            return RedspineJobBridge.nativeOfflineHasQueued(ctx.getFilesDir().getAbsolutePath());
        } catch (Throwable ignored) {
            return false;
        }
    }

    static void schedule(Context ctx, long delayMs) {
        try {
            JobScheduler js = (JobScheduler) ctx.getSystemService(Context.JOB_SCHEDULER_SERVICE);
            if (js == null) return;
            if (js.getPendingJob(RP_OFFLINE_JOB_ID) != null) return;
            ComponentName cn = new ComponentName(ctx, OfflineDownloadJobService.class);
            JobInfo.Builder builder = new JobInfo.Builder(RP_OFFLINE_JOB_ID, cn)
                    .setPersisted(true)
                    .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                    .setMinimumLatency(Math.max(0L, delayMs));
            try {
                builder.setBackoffCriteria(30000L, JobInfo.BACKOFF_POLICY_LINEAR);
            } catch (Throwable ignored) {
            }
            js.schedule(builder.build());
        } catch (Throwable ignored) {
        }
    }

    private static void rpRun(Context ctx) {
        try {
            rpRunInner(ctx);
        } catch (Throwable ignored) {
        }
    }

    private static void rpRunInner(Context ctx) {
        if (ctx == null || ctx.getFilesDir() == null) return;
        long now = System.currentTimeMillis();
        long deadline = now + 45000L;
        int localHour = Calendar.getInstance().get(Calendar.HOUR_OF_DAY);
        String result = RedspineJobBridge.nativeOfflineRun(
                ctx.getFilesDir().getAbsolutePath(), now, deadline, localHour);
        if (result == null || result.isEmpty()) return;
        if ("1".equals(RefreshJobService.rpResultValue(result, "aborted"))) return;
        if ("1".equals(RefreshJobService.rpResultValue(result, "outstanding"))) {
            schedule(ctx, 1500L);
        }
        String title = RefreshJobService.rpResultValue(result, "notify_title");
        if (!title.isEmpty()) {
            String body = RefreshJobService.rpResultValue(result, "notify_body");
            String tag = RefreshJobService.rpResultValue(result, "notify_tag");
            RefreshJobService.rpNotify(ctx, title, body, tag);
        }
    }
}
