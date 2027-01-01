package dev.luis.redspine.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.job.JobParameters;
import android.app.job.JobService;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.Build;

import java.util.Calendar;

public class RefreshJobService extends JobService {
    private static final String RP_BG_PREFS = "redspine_bg_refresh";

    @Override
    public boolean onStartJob(final JobParameters params) {
        Thread worker = new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    rpRunBackgroundRefresh(RefreshJobService.this);
                } catch (Throwable ignored) {
                } finally {
                    jobFinished(params, false);
                }
            }
        }, "redspine-bg-refresh");
        worker.start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        return false;
    }

    static String rpResultValue(String text, String key) {
        if (text == null) return "";
        String[] lines = text.split("\n");
        for (int i = 0; i < lines.length; i++) {
            String line = lines[i];
            int eq = line.indexOf('=');
            if (eq > 0 && line.substring(0, eq).trim().equals(key)) {
                return line.substring(eq + 1);
            }
        }
        return "";
    }

    private static int rpResultInt(String value, int fallback) {
        try {
            return Integer.parseInt(value == null ? "" : value.trim());
        } catch (Throwable ignored) {
            return fallback;
        }
    }

    private static long rpResultLong(String value, long fallback) {
        try {
            return Long.parseLong(value == null ? "" : value.trim());
        } catch (Throwable ignored) {
            return fallback;
        }
    }

    private static boolean rpMetered(Context ctx) {
        try {
            ConnectivityManager cm = (ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return false;
            Network net = cm.getActiveNetwork();
            if (net == null) return true;
            NetworkCapabilities caps = cm.getNetworkCapabilities(net);
            if (caps == null) return true;
            return !caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static int rpLocalHour() {
        try {
            return Calendar.getInstance().get(Calendar.HOUR_OF_DAY);
        } catch (Throwable ignored) {
            return 0;
        }
    }

    static boolean rpNotify(Context ctx, String title, String body, String tag) {
        try {
            if (Build.VERSION.SDK_INT >= 33
                    && ctx.checkSelfPermission("android.permission.POST_NOTIFICATIONS") != PackageManager.PERMISSION_GRANTED) {
                return false;
            }
            NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return false;
            if (Build.VERSION.SDK_INT >= 26) {
                NotificationChannel ch = new NotificationChannel("redspine_updates", "Redspine updates", NotificationManager.IMPORTANCE_DEFAULT);
                ch.setLockscreenVisibility(Notification.VISIBILITY_PRIVATE);
                nm.createNotificationChannel(ch);
            }
            Intent open = new Intent(ctx, RedspineActivity.class);
            open.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            String notifyTarget = tag == null || tag.isEmpty() ? "updates" : tag;
            open.putExtra("redspine_notify_target", notifyTarget);
            int flags = PendingIntent.FLAG_UPDATE_CURRENT;
            if (Build.VERSION.SDK_INT >= 23) flags |= PendingIntent.FLAG_IMMUTABLE;
            PendingIntent pending = PendingIntent.getActivity(ctx, notifyTarget.hashCode() & 0x3fffffff, open, flags);
            Notification.Builder builder = Build.VERSION.SDK_INT >= 26
                    ? new Notification.Builder(ctx, "redspine_updates")
                    : new Notification.Builder(ctx);
            builder.setSmallIcon(android.R.drawable.stat_notify_sync)
                    .setContentTitle(title)
                    .setContentText(body)
                    .setVisibility(Notification.VISIBILITY_PRIVATE)
                    .setAutoCancel(true)
                    .setContentIntent(pending);
            nm.notify(4205, builder.build());
            android.util.Log.i("RedspineJob", "notify posted: " + title);
            return true;
        } catch (Throwable e) {
            android.util.Log.w("RedspineJob", "notify failed", e);
            return false;
        }
    }

    private static void rpRunBackgroundRefresh(Context ctx) {
        try {
            SharedPreferences sp = ctx.getSharedPreferences(RP_BG_PREFS, Context.MODE_PRIVATE);
            long lastRefresh = sp.getLong("last_refresh_ms", 0L);
            int lastUnread = sp.getInt("last_unread", 0);
            String lastError = sp.getString("last_error", "");
            if (lastError == null) lastError = "";
            String filesDir = ctx.getFilesDir() == null ? "" : ctx.getFilesDir().getAbsolutePath();
            long now = System.currentTimeMillis();
            String result = RedspineJobBridge.nativeRefresh(
                    filesDir, rpMetered(ctx), now, rpLocalHour(), lastRefresh, lastUnread, lastError);
            if (result == null || result.isEmpty()) return;
            if (!"1".equals(rpResultValue(result, "persist"))) return;
            long newLastRefresh = rpResultLong(rpResultValue(result, "last_refresh_ms"), now);
            String newError = rpResultValue(result, "last_error");
            boolean unreadUpdate = "1".equals(rpResultValue(result, "unread_update"));
            int unreadValue = rpResultInt(rpResultValue(result, "unread_value"), lastUnread);
            String title = rpResultValue(result, "notify_title");
            boolean writeUnread = false;
            if (!title.isEmpty()) {
                String body = rpResultValue(result, "notify_body");
                String tag = rpResultValue(result, "notify_tag");
                boolean notified = rpNotify(ctx, title, body, tag);
                if (unreadUpdate && notified) writeUnread = true;
            } else if (unreadUpdate) {
                writeUnread = true;
            }
            SharedPreferences.Editor ed = sp.edit();
            if (writeUnread) ed.putInt("last_unread", unreadValue);
            ed.putLong("last_refresh_ms", newLastRefresh).putString("last_error", newError).apply();
        } catch (Throwable ignored) {
        }
    }
}
