package dev.luis.redspine.app;

import android.animation.ValueAnimator;
import android.app.NativeActivity;
import android.content.ClipData;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.graphics.Color;
import android.graphics.Insets;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.provider.Settings;
import android.view.DisplayCutout;
import android.view.GestureDetector;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.View;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLConnection;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import javax.net.ssl.HttpsURLConnection;

/**
 * Tiny host bridge for Android platform actions that require an Activity result or
 * MediaStore access. All UI and state remain in Blood; this class only forwards
 * ACTION_OPEN_DOCUMENT selections and saves/shares downloaded files.
 */
public class RedspineActivity extends NativeActivity {
    private static final int RP_REQ_PICK = 4201;
    private static final long RP_BOOK_MAX = 32L * 1024L * 1024L;
    private static final long RP_COVER_MAX = 2L * 1024L * 1024L;
    private static final long RP_UPDATE_MAX = 100L * 1024L * 1024L;
    private static final int RP_UPDATE_MAX_REDIRECTS = 5;
    private static final String RP_APK_MIME = "application/vnd.android.package-archive";
    private static final int RP_UPDATE_IDLE = 0;
    private static final int RP_UPDATE_DOWNLOADING = 1;
    private static final int RP_UPDATE_DONE = 2;
    private static final int RP_UPDATE_ERROR = 3;
    private static final int RP_UPDATE_NEEDS_PERMISSION = 4;

    private volatile boolean rpPickReady = false;
    private volatile String rpPickKind = "book";
    private volatile boolean rpFullscreen = false;
    private final Object rpUpdateLock = new Object();
    private volatile int rpUpdateState = RP_UPDATE_IDLE;
    private volatile String rpUpdateNote = "";
    private volatile String rpUpdateErr = "";
    private final Object rpInsetsLock = new Object();
    private long rpInsetsPacked = 0L;
    private boolean rpInsetsValid = false;
    private final Object rpZoomLock = new Object();
    private int rpReaderZoomPct = 100;
    private boolean rpReaderZoomDirty = false;
    private float rpReaderZoomF = 100.0f;
    private float rpReaderPanX = 0.0f;
    private float rpReaderPanY = 0.0f;
    private boolean rpReaderPanDirty = false;
    private boolean rpReaderPanYDirty = false;
    private float rpLastFocusY = 0.0f;
    private float rpLastFocusX = 0.0f;
    private boolean rpFocusValid = false;
    private boolean rpDoubleTapDrag = false;
    private float rpDoubleTapLastY = 0.0f;
    private float rpDoubleTapLastX = 0.0f;
    private boolean rpZoomCancelSent = false;
    private long rpLastZoomWakeMs = 0L;
    private ScaleGestureDetector rpScaleDetector;
    private GestureDetector rpGestureDetector;

    private native void rpNativeInsetsChanged();
    private native boolean rpNativeBackPressed();

    public boolean rpReduceMotion() {
        try {
            return !ValueAnimator.areAnimatorsEnabled();
        } catch (Throwable ignored) {
            return false;
        }
    }

    public void rpSetKeepAwake(final boolean enabled) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                Window win = getWindow();
                if (win == null) return;
                if (enabled) {
                    win.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                } else {
                    win.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                }
            }
        });
    }

    public int rpFontScaleMilli() {
        try {
            float fs = getResources().getConfiguration().fontScale;
            if (!(fs > 0.0f)) return 1000;
            long milli = Math.round(fs * 1000.0f);
            if (milli < 800L) milli = 800L;
            if (milli > 2000L) milli = 2000L;
            return (int) milli;
        } catch (Throwable ignored) {
            return 1000;
        }
    }

    public boolean rpIsMeteredNetwork() {
        try {
            ConnectivityManager cm = (ConnectivityManager) getSystemService(CONNECTIVITY_SERVICE);
            if (cm == null) return false;
            Network network = cm.getActiveNetwork();
            if (network == null) return true;
            NetworkCapabilities caps = cm.getNetworkCapabilities(network);
            if (caps == null) return true;
            return !caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED);
        } catch (Throwable ignored) {
            return false;
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        rpScaleDetector = new ScaleGestureDetector(this, new ScaleGestureDetector.SimpleOnScaleGestureListener() {
            @Override
            public boolean onScale(ScaleGestureDetector detector) {
                if (rpFullscreen && detector != null) {
                    synchronized (rpZoomLock) {
                        rpReaderZoomF *= detector.getScaleFactor();
                        if (rpReaderZoomF < 50.0f) rpReaderZoomF = 50.0f;
                        if (rpReaderZoomF > 300.0f) rpReaderZoomF = 300.0f;
                        rpReaderZoomPct = Math.round(rpReaderZoomF);
                        rpReaderZoomDirty = true;
                        if (rpReaderZoomF <= 100.0f) {
                            rpReaderPanX = 0.0f;
                            rpReaderPanY = 0.0f;
                            rpReaderPanDirty = false;
                            rpReaderPanYDirty = false;
                            rpFocusValid = false;
                        } else if (rpReaderZoomF <= 105.0f && (rpReaderPanX != 0.0f || rpReaderPanY != 0.0f)) {
                            rpReaderPanX = 0.0f;
                            rpReaderPanY = 0.0f;
                            rpReaderPanDirty = true;
                            rpReaderPanYDirty = true;
                        }
                    }
                    rpWakeForReaderGesture();
                }
                return true;
            }
        });
        rpGestureDetector = new GestureDetector(this, new GestureDetector.SimpleOnGestureListener() {
            @Override
            public boolean onDoubleTap(MotionEvent e) {
                if (rpFullscreen) {
                    synchronized (rpZoomLock) {
                        if (rpReaderZoomF > 110.0f) {
                            rpReaderZoomF = 100.0f;
                            rpReaderPanX = 0.0f;
                            rpReaderPanY = 0.0f;
                            rpReaderPanDirty = false;
                            rpReaderPanYDirty = false;
                            rpFocusValid = false;
                        } else {
                            rpReaderZoomF = 175.0f;
                            android.util.DisplayMetrics dm = getResources().getDisplayMetrics();
                            float screenW = dm != null && dm.widthPixels > 0 ? (float) dm.widthPixels : 720.0f;
                            float screenH = dm != null && dm.heightPixels > 0 ? (float) dm.heightPixels : 1280.0f;
                            float dx = (e != null ? e.getRawX() : screenW * 0.5f) - screenW * 0.5f;
                            float dy = (e != null ? e.getRawY() : screenH * 0.5f) - screenH * 0.5f;
                            rpReaderPanX = -dx * 0.75f / rpDensity();
                            rpReaderPanY = -dy * 0.75f / rpDensity();
                            rpReaderPanDirty = true;
                            rpReaderPanYDirty = true;
                        }
                        rpDoubleTapDrag = true;
                        rpDoubleTapLastY = e != null ? e.getRawY() : 0.0f;
                        rpDoubleTapLastX = e != null ? e.getRawX() : 0.0f;
                        rpReaderZoomPct = Math.round(rpReaderZoomF);
                        rpReaderZoomDirty = true;
                    }
                    rpWakeForReaderGesture();
                }
                return true;
            }
        });
        Window win = getWindow();
        if (win == null) return;
        win.setStatusBarColor(Color.TRANSPARENT);
        win.setNavigationBarColor(Color.TRANSPARENT);
        WindowManager.LayoutParams lp = win.getAttributes();
        if (Build.VERSION.SDK_INT >= 28 && lp != null) {
            lp.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            win.setAttributes(lp);
        }
        View decor = win.getDecorView();
        if (Build.VERSION.SDK_INT >= 30) {
            win.setDecorFitsSystemWindows(false);
            WindowInsetsController ctl = win.getInsetsController();
            if (ctl != null) {
                ctl.setSystemBarsAppearance(0,
                        WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                                | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS);
            }
        } else if (decor != null) {
            int flags = View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                    | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION;
            decor.setSystemUiVisibility(flags);
        }
        if (decor != null) {
            decor.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
                @Override
                public WindowInsets onApplyWindowInsets(final View v, WindowInsets insets) {
                    final long packed = rpPackInsets(insets);
                    synchronized (rpInsetsLock) {
                        rpInsetsPacked = packed;
                        rpInsetsValid = true;
                    }
                    v.post(new Runnable() {
                        @Override
                        public void run() {
                            rpNotifyInsetsChanged();
                        }
                    });
                    return v.onApplyWindowInsets(insets);
                }
            });
        }
    }

    @Override
    public boolean dispatchTouchEvent(MotionEvent ev) {
        boolean swallowMove = false;
        if (rpFullscreen && ev != null) {
            int action = ev.getActionMasked();
            int pointers = ev.getPointerCount();
            if (action == MotionEvent.ACTION_DOWN
                    || action == MotionEvent.ACTION_POINTER_DOWN
                    || action == MotionEvent.ACTION_POINTER_UP) {
                synchronized (rpZoomLock) {
                    rpFocusValid = false;
                }
            }
            if (rpScaleDetector != null) rpScaleDetector.onTouchEvent(ev);
            if (rpGestureDetector != null) rpGestureDetector.onTouchEvent(ev);
            float density = rpDensity();
            if (action == MotionEvent.ACTION_MOVE && pointers >= 2) {
                float focusX = rpScaleDetector != null ? rpScaleDetector.getFocusX() : ev.getX(0);
                float focusY = rpScaleDetector != null ? rpScaleDetector.getFocusY() : ev.getY(0);
                boolean woke = false;
                synchronized (rpZoomLock) {
                    if (rpReaderZoomF > 105.0f) {
                        if (rpFocusValid) {
                            rpApplyPanDeltaLocked(focusX - rpLastFocusX, focusY - rpLastFocusY, density);
                            woke = rpReaderPanDirty || rpReaderPanYDirty;
                        }
                        rpLastFocusX = focusX;
                        rpLastFocusY = focusY;
                        rpFocusValid = true;
                    } else {
                        rpFocusValid = false;
                    }
                }
                if (woke) rpWakeForReaderGesture();
                swallowMove = true;
            }
            if (rpDoubleTapDrag) {
                if (action == MotionEvent.ACTION_MOVE) {
                    float rawX = ev.getRawX();
                    float rawY = ev.getRawY();
                    synchronized (rpZoomLock) {
                        float dx = rawX - rpDoubleTapLastX;
                        float dy = rawY - rpDoubleTapLastY;
                        rpDoubleTapLastX = rawX;
                        rpDoubleTapLastY = rawY;
                        rpReaderZoomF += dy * 0.45f;
                        if (rpReaderZoomF < 50.0f) rpReaderZoomF = 50.0f;
                        if (rpReaderZoomF > 300.0f) rpReaderZoomF = 300.0f;
                        rpReaderZoomPct = Math.round(rpReaderZoomF);
                        rpReaderZoomDirty = true;
                        if (rpReaderZoomF > 105.0f) {
                            rpApplyPanDeltaLocked(dx, 0.0f, density);
                        } else if (rpReaderPanX != 0.0f || rpReaderPanY != 0.0f) {
                            rpReaderPanX = 0.0f;
                            rpReaderPanY = 0.0f;
                            rpReaderPanDirty = true;
                            rpReaderPanYDirty = true;
                        }
                        if (rpReaderZoomF <= 100.0f) {
                            rpReaderPanX = 0.0f;
                            rpReaderPanY = 0.0f;
                            rpReaderPanDirty = false;
                            rpReaderPanYDirty = false;
                        }
                    }
                    rpWakeForReaderGesture();
                    swallowMove = true;
                } else if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
                    synchronized (rpZoomLock) {
                        rpDoubleTapDrag = false;
                        rpFocusValid = false;
                    }
                    rpZoomCancelSent = false;
                }
            }
            if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
                synchronized (rpZoomLock) {
                    rpFocusValid = false;
                }
                rpZoomCancelSent = false;
            }
        }
        if (swallowMove) {
            if (!rpZoomCancelSent && ev != null) {
                rpZoomCancelSent = true;
                MotionEvent cancel = MotionEvent.obtain(ev);
                if (cancel != null) {
                    cancel.setAction(MotionEvent.ACTION_CANCEL);
                    super.dispatchTouchEvent(cancel);
                    cancel.recycle();
                }
            }
            return true;
        }
        return super.dispatchTouchEvent(ev);
    }

    private void rpWakeForReaderGesture() {
        long now = android.os.SystemClock.uptimeMillis();
        if (now - rpLastZoomWakeMs < 14L) return;
        rpLastZoomWakeMs = now;
        rpNotifyInsetsChanged();
    }

    private float rpDensity() {
        try {
            float d = getResources().getDisplayMetrics().density;
            return d > 0.0f ? d : 1.0f;
        } catch (Throwable ignored) {
            return 1.0f;
        }
    }

    private void rpApplyPanDeltaLocked(float dxPx, float dyPx, float density) {
        if (rpReaderZoomF <= 105.0f || (dxPx == 0.0f && dyPx == 0.0f)) return;
        if (density <= 0.0f) density = 1.0f;
        rpReaderPanX += dxPx / density;
        rpReaderPanY += dyPx / density;
        if (rpReaderPanX > 2000.0f) rpReaderPanX = 2000.0f;
        if (rpReaderPanX < -2000.0f) rpReaderPanX = -2000.0f;
        if (rpReaderPanY > 3000.0f) rpReaderPanY = 3000.0f;
        if (rpReaderPanY < -3000.0f) rpReaderPanY = -3000.0f;
        rpReaderPanDirty = true;
        rpReaderPanYDirty = true;
    }

    private void rpNotifyInsetsChanged() {
        try {
            rpNativeInsetsChanged();
        } catch (Throwable ignored) {
        }
    }

    // Android routes Back to the activity when the raw key is not consumed (for example
    // while a resize is in flight). Give the shared/native UI the same chance to handle it
    // before the activity finishes.
    @Override
    public void onBackPressed() {
        try {
            if (rpNativeBackPressed()) {
                return;
            }
        } catch (Throwable ignored) {
        }
        super.onBackPressed();
    }

    private long rpPackInsets(WindowInsets wi) {
        if (wi == null) return 0L;
        try {
            float density = getResources().getDisplayMetrics().density;
            if (density <= 0f) density = 1f;
            int top;
            int bottom;
            int left;
            int right;
            if (Build.VERSION.SDK_INT >= 30) {
                Insets bars = wi.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                Insets ime = wi.getInsets(WindowInsets.Type.ime());
                top = bars.top;
                left = bars.left;
                right = bars.right;
                bottom = Math.max(bars.bottom, ime.bottom);
            } else {
                top = wi.getSystemWindowInsetTop();
                bottom = wi.getSystemWindowInsetBottom();
                left = wi.getSystemWindowInsetLeft();
                right = wi.getSystemWindowInsetRight();
            }
            long qTop = Math.min(65535L, Math.max(0L, Math.round(top / density * 4f)));
            long qBottom = Math.min(65535L, Math.max(0L, Math.round(bottom / density * 4f)));
            long qLeft = Math.min(65535L, Math.max(0L, Math.round(left / density * 4f)));
            long qRight = Math.min(65535L, Math.max(0L, Math.round(right / density * 4f)));
            return (qTop << 48) | (qBottom << 32) | (qLeft << 16) | qRight;
        } catch (Exception e) {
            return 0L;
        }
    }

    private File rpMetaFile() {
        return new File(getFilesDir(), "bridge_pick.txt");
    }

    private File rpBinFile() {
        return new File(getFilesDir(), "bridge_pick.bin");
    }

    private static String metaLine(String s) {
        if (s == null) return "";
        return s.replace('\n', ' ').replace('\r', ' ').replace('\t', ' ');
    }

    private static String safeFileName(String raw, String fallback) {
        String s = raw == null ? "" : raw.trim();
        if (s.isEmpty()) s = fallback;
        s = s.replace('/', '_').replace('\\', '_').replace('\n', ' ').replace('\r', ' ');
        if (s.isEmpty() || s.equals(".") || s.equals("..")) s = fallback;
        return s;
    }

    private void writePickResult(String status, String name, String mime, long size, String detail) {
        try {
            File meta = rpMetaFile();
            String text = "status=" + metaLine(status) + "\n"
                    + "name=" + metaLine(name) + "\n"
                    + "mime=" + metaLine(mime) + "\n"
                    + "size=" + size + "\n"
                    + "detail=" + metaLine(detail) + "\n";
            try (FileOutputStream out = new FileOutputStream(meta, false)) {
                out.write(text.getBytes(StandardCharsets.UTF_8));
                out.flush();
            }
            if (!"ok".equals(status)) rpBinFile().delete();
        } catch (Exception ignored) {
        }
        rpPickReady = true;
    }

    private void applySystemBars() {
        Window win = getWindow();
        if (win == null) return;
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController ctl = win.getInsetsController();
            if (ctl == null) return;
            if (rpFullscreen) {
                ctl.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                ctl.hide(WindowInsets.Type.statusBars() | WindowInsets.Type.navigationBars());
            } else {
                ctl.show(WindowInsets.Type.statusBars() | WindowInsets.Type.navigationBars());
                ctl.setSystemBarsAppearance(0,
                        WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                                | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS);
            }
        } else {
            View decor = win.getDecorView();
            if (decor == null) return;
            int flags = View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                    | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION;
            if (rpFullscreen) {
                flags |= View.SYSTEM_UI_FLAG_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY;
            }
            decor.setSystemUiVisibility(flags);
        }
    }

    public void rpSetFullscreen(final boolean fullscreen) {
        if (rpFullscreen == fullscreen) return;
        rpFullscreen = fullscreen;
        if (!fullscreen) {
            synchronized (rpZoomLock) {
                rpReaderZoomF = 100.0f;
                rpReaderZoomPct = 100;
                rpReaderZoomDirty = false;
                rpReaderPanX = 0.0f;
                rpReaderPanY = 0.0f;
                rpReaderPanDirty = false;
                rpReaderPanYDirty = false;
                rpFocusValid = false;
                rpDoubleTapDrag = false;
            }
            rpZoomCancelSent = false;
        }
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                applySystemBars();
            }
        });
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) {
            applySystemBars();
        }
    }

    public int rpPollReaderZoom() {
        synchronized (rpZoomLock) {
            if (!rpReaderZoomDirty) return 0;
            rpReaderZoomDirty = false;
            return rpReaderZoomPct;
        }
    }

    public int rpPollReaderPanX() {
        synchronized (rpZoomLock) {
            if (!rpReaderPanDirty) return 0;
            rpReaderPanDirty = false;
            int v = Math.round(rpReaderPanX);
            if (v > 2000) v = 2000;
            if (v < -2000) v = -2000;
            return v + 4000;
        }
    }

    public int rpPollReaderPanY() {
        synchronized (rpZoomLock) {
            if (!rpReaderPanYDirty) return 0;
            rpReaderPanYDirty = false;
            int v = Math.round(rpReaderPanY);
            if (v > 3000) v = 3000;
            if (v < -3000) v = -3000;
            return v + 6000;
        }
    }

    public int rpCutoutTopQuarterDp() {
        try {
            if (Build.VERSION.SDK_INT < 28) return 0;
            WindowInsets wi = getWindow().getDecorView().getRootWindowInsets();
            if (wi == null) return 0;
            DisplayCutout dc = wi.getDisplayCutout();
            if (dc == null) return 0;
            int topPx = dc.getSafeInsetTop();
            if (topPx <= 0) return 0;
            float density = getResources().getDisplayMetrics().density;
            if (density <= 0f) density = 1f;
            return Math.min(65535, Math.max(0, Math.round(topPx / density * 4f)));
        } catch (Exception e) {
            return 0;
        }
    }

    public boolean rpPickReady() {
        return rpPickReady;
    }

    /**
     * Returns system bar / display cutout / IME insets packed as four 16-bit quarter-dp
     * values: top << 48 | bottom << 32 | left << 16 | right. Zero before the window is attached.
     */
    public long rpWindowInsets() {
        synchronized (rpInsetsLock) {
            if (rpInsetsValid) return rpInsetsPacked;
        }
        try {
            WindowInsets wi = getWindow().getDecorView().getRootWindowInsets();
            if (wi == null) return 0L;
            return rpPackInsets(wi);
        } catch (Exception e) {
            return 0L;
        }
    }

    public boolean rpPickDocument(String kind) {
        if (rpPickReady) return false;
        rpPickKind = "cover".equals(kind) ? "cover" : "book";
        rpBinFile().delete();
        rpMetaFile().delete();
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        if ("cover".equals(rpPickKind)) {
            intent.setType("image/*");
        } else {
            intent.setType("*/*");
            intent.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{
                    "application/epub+zip", "application/pdf", "application/octet-stream"
            });
        }
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            startActivityForResult(intent, RP_REQ_PICK);
            return true;
        } catch (Exception first) {
            try {
                Intent fallback = new Intent(Intent.ACTION_GET_CONTENT);
                fallback.addCategory(Intent.CATEGORY_OPENABLE);
                fallback.setType("cover".equals(rpPickKind) ? "image/*" : "*/*");
                fallback.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                startActivityForResult(Intent.createChooser(fallback, "Choose file"), RP_REQ_PICK);
                return true;
            } catch (Exception second) {
                writePickResult("error", "", "", 0, "No file picker available");
                return false;
            }
        }
    }

    public void rpPickClear() {
        rpPickReady = false;
        rpMetaFile().delete();
        rpBinFile().delete();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != RP_REQ_PICK) return;
        if (resultCode != RESULT_OK || data == null || data.getData() == null) {
            writePickResult("canceled", "", "", 0, "No file selected");
            return;
        }
        Uri uri = data.getData();
        ContentResolver cr = getContentResolver();
        String name = "";
        long declaredSize = 0;
        Cursor c = null;
        try {
            c = cr.query(uri, new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE}, null, null, null);
            if (c != null && c.moveToFirst()) {
                int ni = c.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                if (ni >= 0 && !c.isNull(ni)) name = c.getString(ni);
                int si = c.getColumnIndex(OpenableColumns.SIZE);
                if (si >= 0 && !c.isNull(si)) declaredSize = c.getLong(si);
            }
        } catch (Exception ignored) {
        } finally {
            if (c != null) c.close();
        }
        if (name == null || name.trim().isEmpty()) {
            String last = uri.getLastPathSegment();
            name = last != null ? last : "selected-file";
        }
        name = metaLine(name).trim();
        String mime = cr.getType(uri);
        if (mime == null || mime.trim().isEmpty()) mime = "application/octet-stream";
        long limit = "cover".equals(rpPickKind) ? RP_COVER_MAX : RP_BOOK_MAX;
        if (declaredSize > limit) {
            writePickResult("too_large", name, mime, declaredSize,
                    "File is larger than " + (limit / (1024L * 1024L)) + " MiB");
            return;
        }
        File bin = rpBinFile();
        long total = 0;
        InputStream in = null;
        FileOutputStream out = null;
        try {
            in = cr.openInputStream(uri);
            if (in == null) throw new Exception("Could not open picked file");
            out = new FileOutputStream(bin, false);
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) > 0) {
                total += n;
                if (total > limit) {
                    try { out.close(); } catch (Exception ignored) {}
                    out = null;
                    bin.delete();
                    writePickResult("too_large", name, mime, total,
                            "File is larger than " + (limit / (1024L * 1024L)) + " MiB");
                    return;
                }
                out.write(buf, 0, n);
            }
            out.flush();
            out.close();
            out = null;
            in.close();
            in = null;
            if (total <= 0) {
                bin.delete();
                writePickResult("empty", name, mime, 0, "Selected file is empty");
                return;
            }
            writePickResult("ok", name, mime, total, "");
        } catch (Exception e) {
            try { if (out != null) out.close(); } catch (Exception ignored) {}
            try { if (in != null) in.close(); } catch (Exception ignored) {}
            bin.delete();
            writePickResult("error", name, mime, total, "Could not read selected file");
        }
    }

    public String rpSaveDownload(String name, String mime, String srcPath) {
        File src = new File(srcPath == null ? "" : srcPath);
        if (!src.exists() || src.length() == 0) return "";
        String safeName = safeFileName(name, "redspine-download.bin");
        String safeMime = (mime == null || mime.trim().isEmpty()) ? "application/octet-stream" : mime.trim();
        try {
            if (Build.VERSION.SDK_INT >= 29) {
                ContentResolver cr = getContentResolver();
                ContentValues values = new ContentValues();
                values.put(MediaStore.Downloads.DISPLAY_NAME, safeName);
                values.put(MediaStore.Downloads.MIME_TYPE, safeMime);
                values.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/Redspine");
                values.put(MediaStore.Downloads.IS_PENDING, 1);
                Uri item = cr.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
                if (item == null) return "";
                try (InputStream in = new FileInputStream(src);
                     OutputStream out = cr.openOutputStream(item)) {
                    if (out == null) {
                        cr.delete(item, null, null);
                        return "";
                    }
                    byte[] buf = new byte[65536];
                    int n;
                    while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
                    out.flush();
                }
                values.clear();
                values.put(MediaStore.Downloads.IS_PENDING, 0);
                cr.update(item, values, null, null);
                return item.toString();
            }
            File dir = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
            if (dir == null) dir = new File(getFilesDir(), "downloads");
            if (!dir.exists()) dir.mkdirs();
            File dst = new File(dir, safeName);
            try (InputStream in = new FileInputStream(src);
                 OutputStream out = new FileOutputStream(dst, false)) {
                byte[] buf = new byte[65536];
                int n;
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            }
            return Uri.fromFile(dst).toString();
        } catch (Exception e) {
            return "";
        }
    }

    public boolean rpShareDownload(String uriText, String mime, String title) {
        if (uriText == null || !uriText.startsWith("content://")) return false;
        try {
            Uri uri = Uri.parse(uriText);
            String type = (mime == null || mime.trim().isEmpty()) ? "application/octet-stream" : mime.trim();
            Intent send = new Intent(Intent.ACTION_SEND);
            send.setType(type);
            send.putExtra(Intent.EXTRA_STREAM, uri);
            if (title != null && !title.isEmpty()) {
                send.putExtra(Intent.EXTRA_SUBJECT, title);
                send.putExtra(Intent.EXTRA_TITLE, title);
            }
            String clipLabel = (title != null && !title.isEmpty()) ? title : "Redspine download";
            send.setClipData(ClipData.newUri(getContentResolver(), clipLabel, uri));
            send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivity(Intent.createChooser(send, "Share download"));
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    private void rpUpdateSet(int state, String note, String error) {
        synchronized (rpUpdateLock) {
            rpUpdateState = state;
            rpUpdateNote = note == null ? "" : note;
            rpUpdateErr = error == null ? "" : error;
        }
    }

    public int rpUpdateStatus() {
        synchronized (rpUpdateLock) {
            return rpUpdateState;
        }
    }

    public String rpUpdateMessage() {
        synchronized (rpUpdateLock) {
            return rpUpdateNote;
        }
    }

    public String rpUpdateError() {
        synchronized (rpUpdateLock) {
            return rpUpdateErr;
        }
    }

    /**
     * Starts an asynchronous HTTPS APK download and installer launch. Returns 1 when the
     * background download was accepted, 0 when it was rejected immediately; progress is
     * reported through rpUpdateStatus()/rpUpdateMessage()/rpUpdateError().
     */
    public int rpDownloadUpdateApk(String urlStr, String sha256Hex, String fileName) {
        String url = urlStr == null ? "" : urlStr.trim();
        if (!url.startsWith("https://")) {
            rpUpdateSet(RP_UPDATE_ERROR, "", "Update download requires an HTTPS URL");
            return 0;
        }
        final String safeName = safeFileName(fileName, "Redspine-update.apk");
        final String expectedSha = sha256Hex == null ? "" : sha256Hex.trim();
        synchronized (rpUpdateLock) {
            if (rpUpdateState == RP_UPDATE_DOWNLOADING) {
                return 0;
            }
            rpUpdateState = RP_UPDATE_DOWNLOADING;
            rpUpdateNote = "Downloading update…";
            rpUpdateErr = "";
        }
        try {
            Thread worker = new Thread(new Runnable() {
                @Override
                public void run() {
                    rpDownloadUpdateRun(url, expectedSha, safeName);
                }
            }, "redspine-update-download");
            worker.setDaemon(true);
            worker.start();
            return 1;
        } catch (Throwable e) {
            rpUpdateSet(RP_UPDATE_ERROR, "", "Could not start the update download");
            return 0;
        }
    }

    private static String rpHex(byte[] bytes) {
        final char[] digits = "0123456789abcdef".toCharArray();
        char[] out = new char[bytes.length * 2];
        for (int i = 0; i < bytes.length; i++) {
            int v = bytes[i] & 0xff;
            out[i * 2] = digits[v >>> 4];
            out[i * 2 + 1] = digits[v & 0x0f];
        }
        return new String(out);
    }

    private void rpDownloadUpdateRun(String urlStr, String expectedSha, String safeName) {
        File tmp = null;
        HttpURLConnection conn = null;
        InputStream in = null;
        OutputStream out = null;
        try {
            File cacheDir = getCacheDir();
            if (cacheDir == null) cacheDir = getFilesDir();
            tmp = new File(cacheDir, "rp-update-" + System.nanoTime() + ".apk");
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            String current = urlStr;
            int redirects = 0;
            for (;;) {
                URL url = new URL(current);
                if (!"https".equalsIgnoreCase(url.getProtocol())) {
                    throw new IOException("Update download requires an HTTPS URL");
                }
                URLConnection raw = url.openConnection();
                if (!(raw instanceof HttpsURLConnection)) {
                    throw new IOException("Update download requires HTTPS");
                }
                HttpURLConnection c = (HttpURLConnection) raw;
                c.setInstanceFollowRedirects(false);
                c.setConnectTimeout(15000);
                c.setReadTimeout(30000);
                c.setRequestMethod("GET");
                c.setRequestProperty("User-Agent", "Redspine-Android");
                c.setRequestProperty("Accept", RP_APK_MIME + ", */*");
                int code = c.getResponseCode();
                if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
                    String location = c.getHeaderField("Location");
                    c.disconnect();
                    if (location == null || location.trim().isEmpty()) {
                        throw new IOException("Update redirect did not include a location");
                    }
                    if (redirects >= RP_UPDATE_MAX_REDIRECTS) {
                        throw new IOException("Update download redirected too many times");
                    }
                    URL next = new URL(url, location.trim());
                    if (!"https".equalsIgnoreCase(next.getProtocol())) {
                        throw new IOException("Update redirect must use HTTPS");
                    }
                    current = next.toString();
                    redirects++;
                    continue;
                }
                if (code != 200) {
                    c.disconnect();
                    throw new IOException("Update download failed: HTTP " + code);
                }
                long declared = c.getContentLengthLong();
                if (declared > RP_UPDATE_MAX) {
                    c.disconnect();
                    throw new IOException("Update APK is too large (limit 100 MB)");
                }
                conn = c;
                break;
            }
            if (conn == null) throw new IOException("Update download failed");
            in = conn.getInputStream();
            if (in == null) throw new IOException("Update download returned no data");
            out = new FileOutputStream(tmp, false);
            byte[] buf = new byte[65536];
            long total = 0L;
            int n;
            while ((n = in.read(buf)) > 0) {
                total += n;
                if (total > RP_UPDATE_MAX) {
                    throw new IOException("Update APK is too large (limit 100 MB)");
                }
                md.update(buf, 0, n);
                out.write(buf, 0, n);
            }
            out.flush();
            out.close();
            out = null;
            in.close();
            in = null;
            conn.disconnect();
            conn = null;
            if (total <= 0L) throw new IOException("Update download was empty");
            String actual = rpHex(md.digest());
            if (!expectedSha.isEmpty() && !actual.equalsIgnoreCase(expectedSha)) {
                throw new IOException("Update APK SHA-256 mismatch");
            }
            String savedUri = rpSaveUpdateApk(tmp, safeName);
            if (savedUri == null || savedUri.isEmpty()) {
                throw new IOException("Could not save the update APK to Downloads");
            }
            tmp.delete();
            tmp = null;
            final Uri item = Uri.parse(savedUri);
            boolean canInstall;
            try {
                PackageManager pm = getPackageManager();
                canInstall = pm != null && pm.canRequestPackageInstalls();
            } catch (Throwable ignored) {
                canInstall = false;
            }
            if (canInstall) {
                rpUpdateSet(RP_UPDATE_DOWNLOADING, "Update downloaded. Opening installer…", "");
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        try {
                            Intent install = new Intent(Intent.ACTION_VIEW);
                            install.setDataAndType(item, RP_APK_MIME);
                            install.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
                            try {
                                install.setClipData(ClipData.newUri(getContentResolver(), safeName, item));
                            } catch (Throwable ignored) {
                            }
                            startActivity(install);
                            rpUpdateSet(RP_UPDATE_DONE, "Update downloaded. Opened the installer for " + safeName + ".", "");
                        } catch (Throwable e) {
                            rpUpdateSet(RP_UPDATE_ERROR, "", "Update saved to Downloads, but the installer could not open");
                        }
                    }
                });
            } else {
                final String note = "Update saved to Downloads. Enable \"Install unknown apps\" for Redspine to finish installing.";
                rpUpdateSet(RP_UPDATE_NEEDS_PERMISSION, note, "");
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        try {
                            Intent settings = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES);
                            settings.setData(Uri.parse("package:" + getPackageName()));
                            settings.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                            startActivity(settings);
                        } catch (Throwable first) {
                            try {
                                Intent fallback = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES);
                                fallback.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                                startActivity(fallback);
                            } catch (Throwable ignored) {
                            }
                        }
                    }
                });
            }
        } catch (Throwable e) {
            String detail = e.getMessage();
            if (detail == null || detail.trim().isEmpty()) detail = "Update download failed";
            rpUpdateSet(RP_UPDATE_ERROR, "", detail);
        } finally {
            try { if (out != null) out.close(); } catch (Throwable ignored) {}
            try { if (in != null) in.close(); } catch (Throwable ignored) {}
            try { if (conn != null) conn.disconnect(); } catch (Throwable ignored) {}
            if (tmp != null) {
                try { tmp.delete(); } catch (Throwable ignored) {}
            }
        }
    }

    private String rpSaveUpdateApk(File src, String safeName) {
        try {
            ContentResolver cr = getContentResolver();
            if (Build.VERSION.SDK_INT >= 29) {
                ContentValues values = new ContentValues();
                values.put(MediaStore.Downloads.DISPLAY_NAME, safeName);
                values.put(MediaStore.Downloads.MIME_TYPE, RP_APK_MIME);
                values.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/Redspine");
                values.put(MediaStore.Downloads.IS_PENDING, 1);
                Uri item = cr.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
                if (item == null) return null;
                InputStream in = null;
                OutputStream out = null;
                try {
                    out = cr.openOutputStream(item);
                    if (out == null) {
                        cr.delete(item, null, null);
                        return null;
                    }
                    in = new FileInputStream(src);
                    byte[] buf = new byte[65536];
                    int n;
                    while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
                    out.flush();
                    out.close();
                    out = null;
                    in.close();
                    in = null;
                    values.clear();
                    values.put(MediaStore.Downloads.IS_PENDING, 0);
                    cr.update(item, values, null, null);
                    return item.toString();
                } catch (Throwable e) {
                    try { if (out != null) out.close(); } catch (Throwable ignored) {}
                    try { if (in != null) in.close(); } catch (Throwable ignored) {}
                    try { cr.delete(item, null, null); } catch (Throwable ignored) {}
                    return null;
                }
            }
            File dir = new File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), "Redspine");
            if (!dir.exists() && !dir.mkdirs()) return null;
            File dst = new File(dir, safeName);
            try (InputStream in = new FileInputStream(src);
                 OutputStream out = new FileOutputStream(dst, false)) {
                byte[] buf = new byte[65536];
                int n;
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            }
            ContentValues values = new ContentValues();
            values.put(MediaStore.MediaColumns.DISPLAY_NAME, safeName);
            values.put(MediaStore.MediaColumns.MIME_TYPE, RP_APK_MIME);
            values.put(MediaStore.MediaColumns.DATA, dst.getAbsolutePath());
            Uri item = cr.insert(MediaStore.Files.getContentUri("external"), values);
            return item == null ? null : item.toString();
        } catch (Throwable e) {
            return null;
        }
    }
}
