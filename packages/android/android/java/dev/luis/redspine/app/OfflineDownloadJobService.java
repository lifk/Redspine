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

public class OfflineDownloadJobService extends JobService {
    private static final int RP_OFFLINE_JOB_ID = 4206;

    private static final class HttpRaw {
        final int status;
        final byte[] body;
        final String contentType;
        HttpRaw(int status, byte[] body, String contentType) {
            this.status = status;
            this.body = body;
            this.contentType = contentType;
        }
    }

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
            File f = new File(ctx.getFilesDir(), "offline_downloads.json");
            if (!f.exists()) return false;
            String raw = RefreshJobService.rpReadText(f);
            String compact = raw.replaceAll("\\s+", "");
            return compact.contains("\"state\":\"queued\"") || compact.contains("\"state\":\"downloading\"");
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
        if (RedspineActivity.rpInForeground) return;
        try {
            rpRunInner(ctx);
        } catch (Throwable ignored) {
        }
    }

    private static void rpRunInner(Context ctx) throws Exception {
        File files = ctx.getFilesDir();
        File manifestFile = new File(files, "offline_downloads.json");
        if (!manifestFile.exists()) return;
        String raw = RefreshJobService.rpReadText(manifestFile);
        if (raw == null || raw.trim().isEmpty()) return;
        JSONObject root = new JSONObject(raw);
        JSONArray downloads = root.optJSONArray("downloads");
        if (downloads == null || downloads.length() == 0) return;
        String cfgRaw = RefreshJobService.rpReadText(new File(files, "redspine.conf"));
        String server = RefreshJobService.rpCfgValue(cfgRaw, "server_url");
        String tokenEnc = RefreshJobService.rpCfgValue(cfgRaw, "token_enc");
        String caFile = RefreshJobService.rpCfgValue(cfgRaw, "ca_file");
        if (server.isEmpty() || tokenEnc.isEmpty()) return;
        if (!server.endsWith("/")) server = server + "/";
        String token = RefreshJobService.rpDecryptToken(tokenEnc);
        if (token.isEmpty()) return;
        long deadline = System.currentTimeMillis() + 45000L;
        int completedNow = 0;
        for (int i = 0; i < downloads.length(); i++) {
            if (RedspineActivity.rpInForeground) return;
            JSONObject d = downloads.optJSONObject(i);
            if (d == null) continue;
            String st = d.optString("state", "queued");
            if (!"queued".equals(st) && !"downloading".equals(st)) continue;
            if (System.currentTimeMillis() > deadline) break;
            try {
                if (rpProcessDownload(ctx, files, server, token, caFile, root, manifestFile, d, deadline)) {
                    completedNow++;
                }
            } catch (Throwable e) {
                if (RedspineActivity.rpInForeground) return;
                String msg = e.getMessage();
                if (msg == null || msg.trim().isEmpty()) msg = "Background download failed";
                d.put("state", "error");
                d.put("error", msg);
                rpWriteManifest(manifestFile, root);
            }
        }
        if (RedspineActivity.rpInForeground) return;
        boolean outstanding = false;
        for (int i = 0; i < downloads.length(); i++) {
            JSONObject d = downloads.optJSONObject(i);
            if (d == null) continue;
            String st = d.optString("state", "");
            if ("queued".equals(st) || "downloading".equals(st)) { outstanding = true; break; }
        }
        if (outstanding) schedule(ctx, 1500L);
        if (completedNow > 0) rpNotifyCompleted(ctx, server, token, caFile, completedNow);
    }

    private static boolean rpProcessDownload(Context ctx, File files, String server, String token,
            String caFile, JSONObject root, File manifestFile, JSONObject d, long deadline) throws Exception {
        if (RedspineActivity.rpInForeground) return false;
        String chapterId = d.optString("chapter_id", "");
        if (chapterId.isEmpty()) throw new Exception("Missing chapter id");
        JSONArray pages = d.optJSONArray("pages");
        if (pages == null || pages.length() == 0) {
            pages = rpFetchManifestPages(server, token, caFile, d);
            if (RedspineActivity.rpInForeground) return false;
            if (pages == null || pages.length() == 0) throw new Exception("No pages found in this chapter");
            d.put("pages", pages);
            d.put("total", pages.length());
            d.put("done", 0);
            d.put("bytes", 0);
            d.put("error", "");
            d.put("state", "downloading");
            rpWriteManifest(manifestFile, root);
        }
        String slug = rpSlug(chapterId);
        File dir = new File(new File(files, "downloads"), slug);
        if (!dir.exists() && !dir.mkdirs()) throw new Exception("Could not create download folder");
        String localDir = dir.getAbsolutePath();
        String assetId = d.optString("asset_id", "");
        String sourceId = d.optString("source_id", "");
        int total = pages.length();
        int done = 0;
        long totalBytes = 0L;
        for (int pi = 0; pi < total; pi++) {
            JSONObject pg = pages.optJSONObject(pi);
            if (pg == null) continue;
            String u = pg.optString("url", "");
            File target = new File(dir, "page_" + pi + ".img");
            if (u.startsWith("file://")) {
                File existing = new File(u.substring(7));
                if (existing.exists() && existing.length() > 0L) {
                    done++;
                    totalBytes += existing.length();
                    continue;
                }
            }
            if (System.currentTimeMillis() > deadline) {
                d.put("done", done);
                d.put("bytes", totalBytes);
                d.put("state", "downloading");
                d.put("local_dir", localDir);
                rpWriteManifest(manifestFile, root);
                return false;
            }
            String rel = u;
            if (rel.startsWith("file://")) rel = "";
            String fetchUrl;
            if (rel.startsWith("https://") || rel.startsWith("http://")) {
                if (sourceId.isEmpty()) throw new Exception("Source page has no source plugin");
                fetchUrl = server + "api/v1/sources/" + rpUrlEncode(sourceId) + "/image?url=" + rpUrlEncode(rel);
                long cropH = pg.optLong("crop_h", 0L);
                if (cropH > 0L) {
                    fetchUrl += "&y=" + pg.optLong("crop_y", 0L) + "&h=" + cropH;
                }
            } else {
                if (!rel.startsWith("/")) {
                    if (!assetId.isEmpty()) {
                        long pageIdx = pg.optLong("index", pi);
                        rel = "/api/v1/assets/" + assetId + "/pages/" + pageIdx;
                    } else {
                        throw new Exception("Page has no source URL");
                    }
                }
                fetchUrl = server + rel.substring(1);
            }
            if (RedspineActivity.rpInForeground) return false;
            HttpRaw image = rpHttpRaw(fetchUrl, "GET", token, null, null, 30000, caFile);
            if (RedspineActivity.rpInForeground) return false;
            if (image.status != 200 || image.body.length == 0) throw new Exception("Could not download page " + (pi + 1));
            rpWriteAtomic(target, image.body);
            pg.put("url", "file://" + target.getAbsolutePath());
            pg.put("byte_size", image.body.length);
            done++;
            totalBytes += image.body.length;
            boolean complete = done >= total;
            d.put("done", done);
            d.put("bytes", totalBytes);
            d.put("local_dir", localDir);
            d.put("error", "");
            d.put("state", complete ? "complete" : "downloading");
            rpWriteManifest(manifestFile, root);
            if (complete) return true;
        }
        if (done >= total) {
            d.put("done", done);
            d.put("bytes", totalBytes);
            d.put("local_dir", localDir);
            d.put("error", "");
            d.put("state", "complete");
            rpWriteManifest(manifestFile, root);
            return true;
        }
        return false;
    }

    private static JSONArray rpFetchManifestPages(String server, String token, String caFile, JSONObject d) throws Exception {
        String assetId = d.optString("asset_id", "");
        if (!assetId.isEmpty()) {
            HttpRaw res = rpHttpRaw(server + "api/v1/assets/" + assetId + "/pages", "GET", token, null, null, 30000, caFile);
            if (res.status != 200) throw new Exception("Could not load chapter manifest (HTTP " + res.status + ")");
            JSONObject obj = new JSONObject(new String(res.body, StandardCharsets.UTF_8));
            JSONArray rawPages = obj.optJSONArray("pages");
            JSONArray out = new JSONArray();
            if (rawPages != null) {
                for (int i = 0; i < rawPages.length(); i++) {
                    JSONObject rp = rawPages.optJSONObject(i);
                    if (rp == null) continue;
                    long idx = rp.optLong("index", i);
                    JSONObject pg = new JSONObject();
                    pg.put("index", idx);
                    pg.put("name", rp.optString("name", ""));
                    pg.put("content_type", rp.optString("content_type", ""));
                    pg.put("byte_size", rp.optLong("byte_size", 0L));
                    pg.put("width", rp.optLong("width", 0L));
                    pg.put("height", rp.optLong("height", 0L));
                    pg.put("url", "/api/v1/assets/" + assetId + "/pages/" + idx);
                    pg.put("crop_y", 0L);
                    pg.put("crop_h", 0L);
                    pg.put("asset_id", assetId);
                    out.put(pg);
                }
            }
            return out;
        }
        String sourceId = d.optString("source_id", "");
        String chapterId = d.optString("source_chapter_id", "");
        if (sourceId.isEmpty() || chapterId.isEmpty()) throw new Exception("No readable source is attached to this chapter");
        JSONObject body = new JSONObject();
        body.put("series_id", d.optString("remote_series_id", ""));
        body.put("chapter_id", chapterId);
        HttpRaw res = rpHttpRaw(server + "api/v1/sources/" + rpUrlEncode(sourceId) + "/pages", "POST", token,
                body.toString().getBytes(StandardCharsets.UTF_8), "application/json", 30000, caFile);
        if (res.status != 200) throw new Exception("Could not load source pages (HTTP " + res.status + ")");
        JSONObject obj = new JSONObject(new String(res.body, StandardCharsets.UTF_8));
        JSONArray rawPages = obj.optJSONArray("pages");
        if (rawPages == null) rawPages = obj.optJSONArray("items");
        JSONArray out = new JSONArray();
        if (rawPages == null) return out;
        for (int i = 0; i < rawPages.length(); i++) {
            JSONObject rp = rawPages.optJSONObject(i);
            if (rp == null) continue;
            String u = rp.optString("url", "").trim();
            if (u.isEmpty()) continue;
            long width = rp.optLong("width", 0L);
            long height = rp.optLong("height", 0L);
            long idx = rp.has("index") ? rp.optLong("index", i) : i;
            if (width > 0L && height > 2200L && u.startsWith("https://")) {
                long y = 0L;
                while (y < height) {
                    long slice = Math.min(1500L, height - y);
                    JSONObject pg = new JSONObject();
                    pg.put("index", out.length());
                    pg.put("name", "");
                    pg.put("content_type", "");
                    pg.put("byte_size", 0L);
                    pg.put("width", width);
                    pg.put("height", slice);
                    pg.put("url", u);
                    pg.put("crop_y", y);
                    pg.put("crop_h", slice);
                    pg.put("asset_id", "");
                    out.put(pg);
                    y += slice;
                }
            } else {
                JSONObject pg = new JSONObject();
                pg.put("index", idx);
                pg.put("name", "");
                pg.put("content_type", "");
                pg.put("byte_size", 0L);
                pg.put("width", width);
                pg.put("height", height);
                pg.put("url", u);
                pg.put("crop_y", 0L);
                pg.put("crop_h", 0L);
                pg.put("asset_id", "");
                out.put(pg);
            }
        }
        return out;
    }

    private static HttpRaw rpHttpRaw(String urlText, String method, String token, byte[] body,
            String contentType, int timeoutMs, String caFile) throws Exception {
        HttpURLConnection conn = null;
        InputStream in = null;
        try {
            URL url = new URL(urlText);
            conn = (HttpURLConnection) url.openConnection();
            RefreshJobService.rpApplyCustomCa(conn, caFile);
            conn.setConnectTimeout(timeoutMs);
            conn.setReadTimeout(timeoutMs);
            conn.setRequestMethod(method);
            conn.setRequestProperty("Accept", "*/*");
            conn.setRequestProperty("User-Agent", "Redspine-Android");
            if (token != null && !token.isEmpty()) conn.setRequestProperty("Authorization", "Bearer " + token);
            if (body != null) {
                conn.setDoOutput(true);
                if (contentType != null && !contentType.isEmpty()) conn.setRequestProperty("Content-Type", contentType);
                conn.setFixedLengthStreamingMode(body.length);
                OutputStream out = conn.getOutputStream();
                out.write(body);
                out.flush();
                out.close();
            }
            int code = conn.getResponseCode();
            in = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            if (in != null) {
                byte[] chunk = new byte[16384];
                int n;
                while ((n = in.read(chunk)) > 0) buf.write(chunk, 0, n);
            }
            return new HttpRaw(code, buf.toByteArray(), conn.getContentType());
        } finally {
            try { if (in != null) in.close(); } catch (Throwable ignored) {}
            try { if (conn != null) conn.disconnect(); } catch (Throwable ignored) {}
        }
    }

    private static synchronized void rpWriteManifest(File file, JSONObject root) throws Exception {
        if (RedspineActivity.rpInForeground) return;
        rpWriteAtomic(file, root.toString().getBytes(StandardCharsets.UTF_8));
    }

    private static void rpWriteAtomic(File target, byte[] data) throws Exception {
        File parent = target.getParentFile();
        if (parent != null && !parent.exists() && !parent.mkdirs()) throw new Exception("Could not create folder");
        File tmp = new File(target.getAbsolutePath() + ".tmp");
        FileOutputStream out = null;
        try {
            out = new FileOutputStream(tmp, false);
            out.write(data);
            out.flush();
            out.close();
            out = null;
            if (target.exists() && !target.delete()) {
                // overwrite fallback below
            }
            if (!tmp.renameTo(target)) {
                FileOutputStream direct = new FileOutputStream(target, false);
                try {
                    direct.write(data);
                    direct.flush();
                } finally {
                    try { direct.close(); } catch (Throwable ignored) {}
                }
                tmp.delete();
            }
        } finally {
            try { if (out != null) out.close(); } catch (Throwable ignored) {}
            if (tmp.exists()) tmp.delete();
        }
    }

    private static String rpSlug(String id) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < id.length(); i++) {
            char c = id.charAt(i);
            boolean ok = (c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || c == '-' || c == '_';
            sb.append(ok ? c : '_');
        }
        return sb.length() == 0 ? "chapter" : sb.toString();
    }

    private static String rpUrlEncode(String value) {
        try {
            return URLEncoder.encode(value, "UTF-8").replace("+", "%20");
        } catch (Throwable ignored) {
            return value;
        }
    }

    private static void rpNotifyCompleted(Context ctx, String server, String token, String caFile, int count) {
        try {
            String opts = RefreshJobService.rpHttpJson(server + "api/v1/options", "GET", token, null, 10000, caFile);
            if (!RefreshJobService.rpJsonBool(opts, "notify_downloads", true)) return;
            int qs = (int) RefreshJobService.rpJsonLong(opts, "notify_quiet_start", 22L);
            int qe = (int) RefreshJobService.rpJsonLong(opts, "notify_quiet_end", 7L);
            if (RefreshJobService.rpQuietNow(qs, qe)) return;
            String body = count == 1 ? "1 downloaded chapter ready offline" : (count + " downloaded chapters ready offline");
            RefreshJobService.rpNotify(ctx, "Chapter download complete", body, "storage");
        } catch (Throwable ignored) {
        }
    }
}
