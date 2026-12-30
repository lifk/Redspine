package dev.luis.redspine.app;

import android.animation.ValueAnimator;
import android.app.AlertDialog;
import android.app.KeyguardManager;
import android.app.NativeActivity;
import android.app.Notification;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentResolver;
import android.content.ComponentName;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.graphics.Color;
import android.graphics.Insets;
import android.graphics.Rect;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Looper;
import android.os.Environment;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.provider.Settings;
import android.text.InputType;
import android.view.DisplayCutout;
import android.view.GestureDetector;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityManager;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityNodeInfo.AccessibilityAction;
import android.view.accessibility.AccessibilityNodeProvider;
import android.widget.EditText;
import android.window.OnBackInvokedCallback;
import android.window.OnBackInvokedDispatcher;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLConnection;
import java.net.URLEncoder;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.security.cert.Certificate;
import java.security.cert.CertificateFactory;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Collection;
import java.util.HashMap;
import java.util.List;
import javax.crypto.Cipher;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.PBEKeySpec;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManagerFactory;
import org.json.JSONArray;
import org.json.JSONObject;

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

    static String rpReadText(File file) {
        StringBuilder sb = new StringBuilder();
        BufferedReader br = null;
        try {
            br = new BufferedReader(new InputStreamReader(new FileInputStream(file), StandardCharsets.UTF_8));
            String line;
            while ((line = br.readLine()) != null) {
                if (sb.length() > 0) sb.append('\n');
                sb.append(line);
            }
        } catch (Throwable ignored) {
        } finally {
            try { if (br != null) br.close(); } catch (Throwable ignored) {}
        }
        return sb.toString();
    }

    static String rpCfgValue(String raw, String key) {
        for (String line : raw.split("\n")) {
            int eq = line.indexOf('=');
            if (eq > 0 && line.substring(0, eq).trim().equals(key)) {
                return line.substring(eq + 1).trim();
            }
        }
        return "";
    }

    static byte[] rpHexBytes(String hex) {
        if ((hex.length() & 1) != 0) return null;
        byte[] out = new byte[hex.length() / 2];
        for (int i = 0; i < out.length; i++) {
            int hi = Character.digit(hex.charAt(i * 2), 16);
            int lo = Character.digit(hex.charAt(i * 2 + 1), 16);
            if (hi < 0 || lo < 0) return null;
            out[i] = (byte) ((hi << 4) | lo);
        }
        return out;
    }

    static String rpDecryptToken(String enc) {
        try {
            if (enc == null || !enc.startsWith("v1:")) return "";
            int colon = enc.indexOf(':', 3);
            if (colon <= 3 || colon + 1 >= enc.length()) return "";
            byte[] iv = rpHexBytes(enc.substring(3, colon));
            byte[] ct = rpHexBytes(enc.substring(colon + 1));
            if (iv == null || ct == null) return "";
            KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
            ks.load(null);
            java.security.Key key = ks.getKey("redspine_token_v1", null);
            if (key == null) return "";
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, key, new GCMParameterSpec(128, iv));
            return new String(cipher.doFinal(ct), StandardCharsets.UTF_8);
        } catch (Throwable ignored) {
            return "";
        }
    }

    static void rpApplyCustomCa(HttpURLConnection conn, String caFile) throws Exception {
        if (!(conn instanceof HttpsURLConnection) || caFile == null || caFile.isEmpty()) return;
        File f = new File(caFile);
        if (!f.isFile()) return;
        CertificateFactory cf = CertificateFactory.getInstance("X.509");
        KeyStore ks = KeyStore.getInstance(KeyStore.getDefaultType());
        ks.load(null, null);
        int idx = 0;
        try (InputStream in = new FileInputStream(f)) {
            Collection<? extends Certificate> certs = cf.generateCertificates(in);
            for (Certificate c : certs) {
                ks.setCertificateEntry("ca_" + (idx++), c);
            }
        }
        if (idx == 0) return;
        TrustManagerFactory tmf = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
        tmf.init(ks);
        SSLContext sc = SSLContext.getInstance("TLS");
        sc.init(null, tmf.getTrustManagers(), null);
        ((HttpsURLConnection) conn).setSSLSocketFactory(sc.getSocketFactory());
    }

    static String rpHttpJson(String urlText, String method, String token, String body, int timeoutMs) throws Exception {
        return rpHttpJson(urlText, method, token, body, timeoutMs, "");
    }

    static String rpHttpJson(String urlText, String method, String token, String body, int timeoutMs, String caFile) throws Exception {
        HttpURLConnection conn = null;
        InputStream in = null;
        try {
            URL url = new URL(urlText);
            conn = (HttpURLConnection) url.openConnection();
            rpApplyCustomCa(conn, caFile);
            conn.setConnectTimeout(timeoutMs);
            conn.setReadTimeout(timeoutMs);
            conn.setRequestMethod(method);
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("User-Agent", "Redspine-Android");
            if (token != null && !token.isEmpty()) {
                conn.setRequestProperty("Authorization", "Bearer " + token);
            }
            if (body != null) {
                byte[] payload = body.getBytes(StandardCharsets.UTF_8);
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json");
                conn.setFixedLengthStreamingMode(payload.length);
                OutputStream out = conn.getOutputStream();
                out.write(payload);
                out.flush();
                out.close();
            }
            int code = conn.getResponseCode();
            in = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
            StringBuilder sb = new StringBuilder();
            if (in != null) {
                BufferedReader br = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8));
                String line;
                while ((line = br.readLine()) != null) sb.append(line);
                br.close();
                in = null;
            }
            if (code < 200 || code >= 300) throw new Exception("HTTP " + code);
            return sb.toString();
        } finally {
            try { if (in != null) in.close(); } catch (Throwable ignored) {}
            try { if (conn != null) conn.disconnect(); } catch (Throwable ignored) {}
        }
    }

    private static String rpJsonString(String json, String key) {
        try {
            JSONObject obj = new JSONObject(json);
            if (obj.has(key) && !obj.isNull(key)) return obj.optString(key, "");
            JSONArray items = obj.optJSONArray("items");
            if (items != null && items.length() > 0) {
                JSONObject first = items.optJSONObject(0);
                if (first != null && first.has(key) && !first.isNull(key)) return first.optString(key, "");
            }
        } catch (Throwable ignored) {
        }
        return "";
    }

    static boolean rpJsonBool(String json, String key, boolean fallback) {
        try {
            JSONObject obj = new JSONObject(json);
            if (obj.has(key) && !obj.isNull(key)) return obj.optBoolean(key, fallback);
        } catch (Throwable ignored) {
        }
        return fallback;
    }

    static long rpJsonLong(String json, String key, long fallback) {
        try {
            JSONObject obj = new JSONObject(json);
            if (obj.has(key) && !obj.isNull(key)) return obj.optLong(key, fallback);
        } catch (Throwable ignored) {
        }
        return fallback;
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

    static boolean rpQuietNow(int start, int end) {
        if (start == end || (start == 0 && end == 0)) return false;
        Calendar cal = Calendar.getInstance();
        int hour = cal.get(Calendar.HOUR_OF_DAY);
        if (start < end) return hour >= start && hour < end;
        return hour >= start || hour < end;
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

    private static void rpRunBackgroundRefresh(Context ctx) throws Exception {
        File cfgFile = new File(ctx.getFilesDir(), "redspine.conf");
        String raw = rpReadText(cfgFile);
        String server = rpCfgValue(raw, "server_url");
        String tokenEnc = rpCfgValue(raw, "token_enc");
        String caFile = rpCfgValue(raw, "ca_file");
        if (server.isEmpty() || tokenEnc.isEmpty()) return;
        if (!server.endsWith("/")) server = server + "/";
        String token = rpDecryptToken(tokenEnc);
        if (token.isEmpty()) return;
        SharedPreferences sp = ctx.getSharedPreferences(RP_BG_PREFS, Context.MODE_PRIVATE);
        String opts = rpHttpJson(server + "api/v1/options", "GET", token, null, 15000, caFile);
        if (!rpJsonBool(opts, "refresh_enabled", true)) return;
        long interval = rpJsonLong(opts, "refresh_interval_s", 1800L);
        long overrideInterval = rpJsonLong(opts, "refresh_override_min_interval_s", 0L);
        if (overrideInterval >= 900L && overrideInterval < interval) interval = overrideInterval;
        if (interval < 900L) interval = 900L;
        if (interval > 604800L) interval = 604800L;
        if (rpJsonBool(opts, "refresh_wifi_only", false) && rpMetered(ctx)) return;
        long now = System.currentTimeMillis();
        long last = sp.getLong("last_refresh_ms", 0L);
        if (last > 0L && now >= last && now - last < interval * 1000L) return;
        int qs = (int) rpJsonLong(opts, "notify_quiet_start", 22L);
        int qe = (int) rpJsonLong(opts, "notify_quiet_end", 7L);
        boolean quiet = rpQuietNow(qs, qe);
        try {
            rpHttpJson(server + "api/v1/sources/refresh-chapters", "POST", token, "{}", 30000, caFile);
            String upd = rpHttpJson(server + "api/v1/updates?unread=1", "GET", token, null, 15000, caFile);
            long unread = rpJsonLong(upd, "unread", 0L);
            int lastUnread = sp.getInt("last_unread", 0);
            if (rpJsonBool(opts, "notify_new_chapters", true) && unread > lastUnread && !quiet) {
                String body = unread == 1L ? "1 new chapter is available" : (unread + " new chapters are available");
                String firstWork = rpJsonString(upd, "work_id");
                String target = firstWork.isEmpty() ? "updates" : ("work/" + firstWork);
                if (rpNotify(ctx, "New chapters", body, target)) {
                    sp.edit().putInt("last_unread", (int) unread).apply();
                }
            } else if (unread < lastUnread) {
                sp.edit().putInt("last_unread", (int) unread).apply();
            }
            sp.edit().putLong("last_refresh_ms", now).putString("last_error", "").apply();
        } catch (Exception e) {
            String msg = e.getMessage();
            if (msg == null || msg.trim().isEmpty()) msg = "Background refresh failed";
            if (rpJsonBool(opts, "notify_errors", true) && !quiet && !msg.equals(sp.getString("last_error", ""))) {
                rpNotify(ctx, "Source refresh failed", msg, "updates");
            }
            sp.edit().putLong("last_refresh_ms", now).putString("last_error", msg).apply();
        }
    }
}

/** Background transfer of queued offline chapters when the activity is paused or its process was killed. */
