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
import android.icu.text.BreakIterator;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.util.Log;
import android.view.DisplayCutout;
import android.view.GestureDetector;
import android.view.KeyEvent;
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
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.view.inputmethod.InputConnectionWrapper;
import android.view.inputmethod.InputMethodManager;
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

/**
 * Tiny host bridge for Android platform actions that require an Activity result or
 * MediaStore access. All UI and state remain in Blood; this class only forwards
 * ACTION_OPEN_DOCUMENT selections and saves/shares downloaded files.
 */
public class RedspineActivity extends NativeActivity {
    static {
        RedspineJobBridge.ensureLoaded();
    }

    private static final int RP_REQ_PICK = 4201;
    private static final int RP_REQ_NOTIFY = 4202;
    private static final int RP_REQ_DEVICE_UNLOCK = 4203;
    private static final String RP_INPUT_TAG = "RedspineInput";
    private static final String RP_LOCK_PREFS = "redspine_lock";
    private static final String RP_NOTIFY_CHANNEL = "redspine_updates";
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

    static volatile boolean rpInForeground = false;
    private volatile String rpNotificationTarget = "";
    private volatile String rpOAuthResult = "";
    private volatile String rpDeepLink = "";
    private volatile boolean rpSharePending = false;
    private final Object rpShareLock = new Object();
    private volatile boolean rpUnlocked = true;
    private static final int RP_A11Y_ROLE_GROUP = 0, RP_A11Y_ROLE_GRID = 1, RP_A11Y_ROLE_SCROLL = 2,
            RP_A11Y_ROLE_LIST = 3, RP_A11Y_ROLE_LIST_ITEM = 4, RP_A11Y_ROLE_HEADING = 5,
            RP_A11Y_ROLE_LABEL = 6, RP_A11Y_ROLE_BUTTON = 7, RP_A11Y_ROLE_TEXT_FIELD = 8,
            RP_A11Y_ROLE_SWITCH = 9, RP_A11Y_ROLE_DIALOG = 10, RP_A11Y_ROLE_EMBED = 11,
            RP_A11Y_ROLE_RADIO = 12, RP_A11Y_ROLE_IMAGE = 13;
    private static final int RP_A11Y_NODE_BYTES = 64;
    private View rpA11yHost;
    private final List<RpA11yNode> rpA11yNodes = new ArrayList<>();
    private final HashMap<Long, Integer> rpA11yVirtualIds = new HashMap<>();
    private final RpA11yNodeProvider rpA11yProvider = new RpA11yNodeProvider();
    private int rpA11yFocusVirtual = View.NO_ID;
    private int rpA11yHoverVirtual = View.NO_ID;
    private volatile long rpLastPauseMs = 0L;
    private AlertDialog rpLockDialog;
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
    private RpTextInputEditText rpTextInput;
    private boolean rpTextInputActive = false;
    private boolean rpTextInputSyncing = false;
    private boolean rpTextInputApplying = false;
    private String rpTextInputLast = "";
    private int rpTextInputSelStart = 0;
    private int rpTextInputSelEnd = 0;
    private boolean rpTextInputPending = false;
    private long rpTextInputPendingField = 0L;
    private String rpTextInputPendingText = "";
    private int rpTextInputPendingStart = 0;
    private int rpTextInputPendingEnd = 0;

    private native void rpNativeInsetsChanged();
    private native boolean rpNativeBackPressed();
    private native void rpNativeEditorSelect(int anchor, int caret);
    private native void rpNativeEditorReplace(int start, int end, byte[] insertUtf8);
    private native void rpNativeEditorKey(int keyCode);

    public boolean rpReduceMotion() {
        try {
            return !ValueAnimator.areAnimatorsEnabled();
        } catch (Throwable ignored) {
            return false;
        }
    }

    private void rpInstallTextInput() {
        try {
            if (rpTextInput != null) return;
            RpTextInputEditText edit = new RpTextInputEditText(this);
            edit.setBackground(null);
            edit.setPadding(0, 0, 0, 0);
            edit.setTextColor(0x00000000);
            edit.setAlpha(0f);
            edit.setCursorVisible(false);
            edit.setSingleLine(true);
            edit.setTextSize(1f);
            edit.setInputType(InputType.TYPE_CLASS_TEXT);
            edit.setImeOptions(EditorInfo.IME_ACTION_DONE);
            edit.setFocusable(false);
            edit.setFocusableInTouchMode(false);
            edit.setClickable(false);
            edit.setLongClickable(false);
            edit.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            edit.setText("");
            edit.addTextChangedListener(new TextWatcher() {
                @Override public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
                @Override public void onTextChanged(CharSequence s, int start, int before, int count) {}
                @Override public void afterTextChanged(Editable s) {
                    if (rpTextInputSyncing || rpTextInputApplying || !rpTextInputActive) return;
                    rpOnTextInputChanged(s == null ? "" : s.toString());
                }
            });
            rpTextInput = edit;
            Window win = getWindow();
            View decor = win == null ? null : win.getDecorView();
            if (decor instanceof ViewGroup) {
                ((ViewGroup) decor).addView(edit, new ViewGroup.LayoutParams(1, 1));
            }
        } catch (Throwable ignored) {
        }
    }

    private static void rpLogInput(String msg) {
        try { Log.d(RP_INPUT_TAG, msg); } catch (Throwable ignored) {}
    }

    public boolean rpShowTextInput() {
        try {
            if (rpTextInput == null) {
                rpLogInput("ime show skipped=no-input");
                return false;
            }
            rpTextInputActive = true;
            rpTextInput.setFocusable(true);
            rpTextInput.setFocusableInTouchMode(true);
            rpTextInput.requestFocus();
            InputMethodManager imm = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
            boolean shown = imm != null && imm.showSoftInput(rpTextInput, 0);
            rpLogInput("ime show shown=" + shown + " focused=" + rpTextInput.isFocused() + " active=" + rpTextInputActive);
            return shown || rpTextInput.isFocused();
        } catch (Throwable ignored) {
            rpLogInput("ime show error");
            return false;
        }
    }

    public boolean rpHideTextInput() {
        try {
            if (rpTextInput == null) {
                rpLogInput("ime hide skipped=no-input");
                return false;
            }
            rpTextInputActive = false;
            rpLogInput("ime hide focused=" + rpTextInput.isFocused() + " active=false");
            InputMethodManager imm = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
            if (imm != null) {
                try { imm.hideSoftInputFromWindow(rpTextInput.getWindowToken(), 0); } catch (Throwable ignored) {}
            }
            rpTextInputSyncing = true;
            try {
                rpTextInput.clearFocus();
                rpTextInput.setFocusable(false);
                rpTextInput.setFocusableInTouchMode(false);
                Window win = getWindow();
                View decor = win == null ? null : win.getDecorView();
                if (decor != null) decor.requestFocus();
            } finally {
                rpTextInputSyncing = false;
            }
            return true;
        } catch (Throwable ignored) {
            rpLogInput("ime hide error");
            return false;
        }
    }

    public void rpSetEditorState(final long fieldId, final byte[] valueUtf8, final int selStart, final int selEnd) {
        final String value = valueUtf8 == null ? "" : new String(valueUtf8, StandardCharsets.UTF_8);
        Runnable apply = new Runnable() {
            @Override
            public void run() {
                if (rpTextInputApplying) {
                    rpTextInputPending = true;
                    rpTextInputPendingField = fieldId;
                    rpTextInputPendingText = value;
                    rpTextInputPendingStart = selStart;
                    rpTextInputPendingEnd = selEnd;
                    return;
                }
                rpApplyEditorState(fieldId, value, selStart, selEnd);
            }
        };
        try {
            if (Looper.myLooper() == Looper.getMainLooper()) apply.run();
            else runOnUiThread(apply);
        } catch (Throwable ignored) {
        }
    }

    private void rpApplyEditorState(long fieldId, String value, int selStart, int selEnd) {
        if (rpTextInput == null) return;
        String text = value == null ? "" : value;
        int len = text.length();
        int s = Math.max(0, Math.min(selStart, len));
        int e = Math.max(0, Math.min(selEnd, len));
        rpTextInputSyncing = true;
        try {
            Editable cur = rpTextInput.getText();
            if (cur == null) {
                rpTextInput.setText(text);
            } else if (!text.equals(cur.toString())) {
                String curText = cur.toString();
                int[] bounds = rpGraphemeDiffBounds(curText, text);
                cur.replace(bounds[0], bounds[1], text.substring(bounds[2], bounds[3]));
            }
            Editable now = rpTextInput.getText();
            int nowLen = now == null ? 0 : now.length();
            int cs = Math.max(0, Math.min(s, nowLen));
            int ce = Math.max(0, Math.min(e, nowLen));
            if (rpTextInput.getSelectionStart() != cs || rpTextInput.getSelectionEnd() != ce) {
                rpTextInput.setSelection(cs, ce);
            }
            rpTextInputLast = text;
            rpTextInputSelStart = cs;
            rpTextInputSelEnd = ce;
        } catch (Throwable ignored) {
        } finally {
            rpTextInputSyncing = false;
        }
    }

    private void rpFlushPendingEditorState() {
        if (!rpTextInputPending) return;
        rpTextInputPending = false;
        long f = rpTextInputPendingField;
        String t = rpTextInputPendingText;
        int s = rpTextInputPendingStart;
        int e = rpTextInputPendingEnd;
        rpApplyEditorState(f, t, s, e);
    }

    void rpOnTextInputChanged(String nextText) {
        if (rpTextInput == null) return;
        String oldText = rpTextInputLast;
        if (nextText.equals(oldText)) return;
        rpTextInputLast = nextText;
        int[] bounds = rpGraphemeDiffBounds(oldText, nextText);
        int start = bounds[0];
        int end = bounds[1];
        String insert = nextText.substring(bounds[2], bounds[3]);
        byte[] utf8 = insert.getBytes(StandardCharsets.UTF_8);
        rpTextInputApplying = true;
        try {
            rpNativeEditorReplace(start, end, utf8);
        } catch (Throwable ignored) {
        } finally {
            rpTextInputApplying = false;
            rpFlushPendingEditorState();
        }
    }

    void rpOnTextInputSelectionChanged(int selStart, int selEnd) {
        if (rpTextInput == null || rpTextInputSyncing || rpTextInputApplying || !rpTextInputActive) return;
        Editable ed = rpTextInput.getText();
        if (ed == null || !ed.toString().equals(rpTextInputLast)) return;
        if (selStart == rpTextInputSelStart && selEnd == rpTextInputSelEnd) return;
        rpTextInputSelStart = selStart;
        rpTextInputSelEnd = selEnd;
        rpTextInputApplying = true;
        try {
            rpNativeEditorSelect(selStart, selEnd);
        } catch (Throwable ignored) {
        } finally {
            rpTextInputApplying = false;
            rpFlushPendingEditorState();
        }
    }

    void rpOnTextInputEnter() {
        if (rpTextInput == null) return;
        rpTextInputApplying = true;
        try {
            rpNativeEditorKey(13);
        } catch (Throwable ignored) {
        } finally {
            rpTextInputApplying = false;
            rpFlushPendingEditorState();
        }
    }

    // Returns UTF-16 [oldStart, oldEnd, nextStart, nextEnd] for the differing grapheme run.
    private static int[] rpGraphemeDiffBounds(String oldText, String nextText) {
        int[] a = rpGraphemeOffsets(oldText);
        int[] b = rpGraphemeOffsets(nextText);
        int na = a.length - 1;
        int nb = b.length - 1;
        int prefix = 0;
        while (prefix < na && prefix < nb
                && oldText.substring(a[prefix], a[prefix + 1]).equals(nextText.substring(b[prefix], b[prefix + 1]))) {
            prefix++;
        }
        int suffix = 0;
        int maxSuffix = Math.min(na - prefix, nb - prefix);
        while (suffix < maxSuffix
                && oldText.substring(a[na - suffix - 1], a[na - suffix]).equals(nextText.substring(b[nb - suffix - 1], b[nb - suffix]))) {
            suffix++;
        }
        return new int[] { a[prefix], a[na - suffix], b[prefix], b[nb - suffix] };
    }

    private static int[] rpGraphemeOffsets(String text) {
        if (text == null) text = "";
        int n = text.length();
        if (n == 0) return new int[] { 0 };
        ArrayList<Integer> out = new ArrayList<>();
        out.add(0);
        try {
            BreakIterator bi = BreakIterator.getCharacterInstance();
            bi.setText(text);
            int p = bi.next();
            while (p != BreakIterator.DONE && p < n) {
                out.add(p);
                p = bi.next();
            }
        } catch (Throwable ignored) {
        }
        if (out.get(out.size() - 1) != n) out.add(n);
        int[] res = new int[out.size()];
        for (int i = 0; i < res.length; i++) res[i] = out.get(i);
        return res;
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

    private static final class RpA11yNode {
        long id;
        int virtualId;
        int role;
        int flags;
        final Rect bounds = new Rect();
        String label = "";
        String value = "";
    }

    private void rpInstallAccessibility() {
        try {
            View decor = getWindow().getDecorView();
            if (decor == null) return;
            rpA11yHost = decor;
            decor.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_YES);
            disableRealChildAccessibility(decor);
            decor.setAccessibilityDelegate(new View.AccessibilityDelegate() {
                @Override
                public AccessibilityNodeProvider getAccessibilityNodeProvider(View host) {
                    return rpA11yProvider;
                }
            });
            decor.setFocusable(true);
        } catch (Throwable ignored) {
        }
    }

    private void disableRealChildAccessibility(View view) {
        try {
            if (view == null) return;
            if (view instanceof ViewGroup) {
                ViewGroup vg = (ViewGroup) view;
                for (int i = 0; i < vg.getChildCount(); i++) {
                    View child = vg.getChildAt(i);
                    child.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
                    disableRealChildAccessibility(child);
                }
            }
        } catch (Throwable ignored) {
        }
    }

    private void rpSendA11yEvent(int type, int virtualId, int contentChange) {
        try {
            View host = rpA11yHost;
            if (host == null) return;
            AccessibilityManager am = (AccessibilityManager) getSystemService(ACCESSIBILITY_SERVICE);
            if (am == null || !am.isEnabled()) return;
            AccessibilityEvent ev = AccessibilityEvent.obtain(type);
            if (virtualId != View.NO_ID) ev.setSource(host, virtualId);
            else ev.setSource(host);
            ev.setPackageName(getPackageName());
            if (contentChange != 0) {
                try { ev.setContentChangeTypes(contentChange); } catch (Throwable ignored) {}
            }
            RpA11yNode node = rpA11yNode(virtualId);
            if (node != null && node.label != null && !node.label.isEmpty()) ev.getText().add(node.label);
            ViewParent parent = host.getParent();
            if (parent != null) parent.requestSendAccessibilityEvent(host, ev);
            else host.sendAccessibilityEvent(type);
        } catch (Throwable ignored) {
        }
    }

    private RpA11yNode rpA11yNode(int virtualId) {
        for (RpA11yNode n : rpA11yNodes) if (n.virtualId == virtualId) return n;
        return null;
    }

    /** Called from native_activity.c with packed [focus u64][count u32][textLen u32][A11yNode*count][text]. */
    public void rpApplyA11yNodes(final byte[] raw) {
        if (raw == null || raw.length < 16) return;
        Runnable apply = new Runnable() {
            @Override
            public void run() {
                try {
                    ByteBuffer b = ByteBuffer.wrap(raw).order(ByteOrder.LITTLE_ENDIAN);
                    long focusId = b.getLong(0);
                    int count = b.getInt(8);
                    if (count < 0 || count > 65536) return;
                    int textAt = 16 + count * RP_A11Y_NODE_BYTES;
                    if (textAt > raw.length) return;
                    float density = getResources().getDisplayMetrics().density;
                    if (!(density > 0f)) density = 1f;
                    List<RpA11yNode> next = new ArrayList<>(count);
                    for (int i = 0; i < count; i++) {
                        int at = 16 + i * RP_A11Y_NODE_BYTES;
                        RpA11yNode n = new RpA11yNode();
                        n.id = b.getLong(at);
                        Integer existing = rpA11yVirtualIds.get(n.id);
                        if (existing == null) {
                            existing = rpA11yVirtualIds.size() + 1;
                            rpA11yVirtualIds.put(n.id, existing);
                        }
                        n.virtualId = existing;
                        float x = b.getFloat(at + 16), y = b.getFloat(at + 20);
                        float w = b.getFloat(at + 24), h = b.getFloat(at + 28);
                        n.bounds.set(Math.round(x * density), Math.round(y * density),
                                Math.round((x + w) * density), Math.round((y + h) * density));
                        int labelAt = b.getInt(at + 32), labelLen = b.getInt(at + 36);
                        int valueAt = b.getInt(at + 40), valueLen = b.getInt(at + 44);
                        if (labelAt >= 0 && labelLen >= 0 && textAt + labelAt + labelLen <= raw.length) {
                            n.label = new String(raw, textAt + labelAt, labelLen, StandardCharsets.UTF_8);
                        }
                        if (valueAt >= 0 && valueLen >= 0 && textAt + valueAt + valueLen <= raw.length) {
                            n.value = new String(raw, textAt + valueAt, valueLen, StandardCharsets.UTF_8);
                        }
                        n.role = raw[at + 56] & 0xff;
                        n.flags = raw[at + 57] & 0xff;
                        next.add(n);
                    }
                    rpA11yNodes.clear();
                    rpA11yNodes.addAll(next);
                    if (focusId == 0L) {
                        // Keep the previous accessibility focus virtual id if still present.
                        if (rpA11yNode(rpA11yFocusVirtual) == null) rpA11yFocusVirtual = View.NO_ID;
                    } else {
                        Integer focusVirtual = rpA11yVirtualIds.get(focusId);
                        if (focusVirtual != null) rpA11yFocusVirtual = focusVirtual;
                    }
                    if (rpA11yNode(rpA11yHoverVirtual) == null) rpA11yHoverVirtual = View.NO_ID;
                    rpSendA11yEvent(AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED, View.NO_ID,
                            AccessibilityEvent.CONTENT_CHANGE_TYPE_SUBTREE);
                } catch (Throwable ignored) {
                }
            }
        };
        try {
            if (Looper.myLooper() == Looper.getMainLooper()) apply.run();
            else runOnUiThread(apply);
        } catch (Throwable ignored) {
        }
    }

    public void rpA11yAnnounceRaw(byte[] raw) {
        if (raw == null || raw.length == 0) return;
        try {
            rpA11yAnnounce(new String(raw, StandardCharsets.UTF_8));
        } catch (Throwable ignored) {
        }
    }

    public void rpA11yAnnounce(final String text) {
        if (text == null || text.isEmpty()) return;
        try {
            Runnable r = new Runnable() {
                @Override
                public void run() {
                    try {
                        View host = rpA11yHost;
                        if (host != null) host.announceForAccessibility(text);
                    } catch (Throwable ignored) {
                    }
                }
            };
            if (Looper.myLooper() == Looper.getMainLooper()) r.run();
            else runOnUiThread(r);
        } catch (Throwable ignored) {
        }
    }

    private static String rpA11yClassName(int role) {
        switch (role) {
            case RP_A11Y_ROLE_GROUP: return "android.view.ViewGroup";
            case RP_A11Y_ROLE_GRID: return "android.widget.GridView";
            case RP_A11Y_ROLE_SCROLL: return "android.widget.ScrollView";
            case RP_A11Y_ROLE_LIST: return "android.widget.ListView";
            case RP_A11Y_ROLE_LIST_ITEM: return "android.widget.ListView";
            case RP_A11Y_ROLE_HEADING: return "android.widget.TextView";
            case RP_A11Y_ROLE_BUTTON: return "android.widget.Button";
            case RP_A11Y_ROLE_TEXT_FIELD: return "android.widget.EditText";
            case RP_A11Y_ROLE_SWITCH: return "android.widget.Switch";
            case RP_A11Y_ROLE_DIALOG: return "android.app.Dialog";
            case RP_A11Y_ROLE_RADIO: return "android.widget.RadioButton";
            case RP_A11Y_ROLE_IMAGE: return "android.widget.ImageView";
            default: return "android.widget.TextView";
        }
    }

    private final class RpA11yNodeProvider extends AccessibilityNodeProvider {
        @Override
        public AccessibilityNodeInfo createAccessibilityNodeInfo(int virtualViewId) {
            View host = rpA11yHost;
            if (host == null) return null;
            try {
                if (virtualViewId == HOST_VIEW_ID) {
                    AccessibilityNodeInfo info = AccessibilityNodeInfo.obtain(host);
                    host.onInitializeAccessibilityNodeInfo(info);
                    info.setClassName("android.view.ViewGroup");
                    info.setPackageName(getPackageName());
                    info.setContentDescription("Redspine");
                    info.setScrollable(true);
                    int[] loc = new int[2];
                    host.getLocationOnScreen(loc);
                    Rect rootRect = new Rect(loc[0], loc[1], loc[0] + Math.max(host.getWidth(), 1), loc[1] + Math.max(host.getHeight(), 1));
                    info.setBoundsInScreen(rootRect);
                    for (RpA11yNode n : rpA11yNodes) info.addChild(host, n.virtualId);
                    return info;
                }
                RpA11yNode n = rpA11yNode(virtualViewId);
                if (n == null) return null;
                AccessibilityNodeInfo info = AccessibilityNodeInfo.obtain(host, virtualViewId);
                info.setParent(host);
                info.setPackageName(getPackageName());
                if (n.role == RP_A11Y_ROLE_TEXT_FIELD && !n.value.isEmpty()) {
                    info.setText(n.value);
                    if (!n.label.isEmpty()) info.setHintText(n.label);
                } else {
                    info.setText(n.label);
                    if (!n.value.isEmpty()) {
                        if (Build.VERSION.SDK_INT >= 30) info.setStateDescription(n.value);
                        else info.setText(n.label + ", " + n.value);
                    }
                }
                info.setClassName(rpA11yClassName(n.role));
                info.setHeading(n.role == RP_A11Y_ROLE_HEADING);
                info.setCheckable(n.role == RP_A11Y_ROLE_SWITCH || n.role == RP_A11Y_ROLE_RADIO);
                info.setChecked((n.flags & 1) != 0);
                info.setSelected((n.flags & 4) != 0);
                info.setEnabled((n.flags & 8) == 0);
                info.setVisibleToUser(host.isShown());
                info.setFocusable(true);
                boolean clickable = n.role == RP_A11Y_ROLE_BUTTON || n.role == RP_A11Y_ROLE_SWITCH
                        || n.role == RP_A11Y_ROLE_TEXT_FIELD || n.role == RP_A11Y_ROLE_RADIO;
                if (clickable) {
                    info.setClickable(true);
                    if ((n.flags & 8) == 0) info.addAction(AccessibilityAction.ACTION_CLICK);
                }
                int[] loc = new int[2];
                host.getLocationOnScreen(loc);
                Rect r = new Rect(n.bounds);
                r.offset(loc[0], loc[1]);
                info.setBoundsInScreen(r);
                info.setAccessibilityFocused(virtualViewId == rpA11yFocusVirtual);
                info.addAction(virtualViewId == rpA11yFocusVirtual
                        ? AccessibilityAction.ACTION_CLEAR_ACCESSIBILITY_FOCUS
                        : AccessibilityAction.ACTION_ACCESSIBILITY_FOCUS);
                return info;
            } catch (Throwable ignored) {
                return null;
            }
        }

        @Override
        public boolean performAction(int virtualViewId, int action, Bundle arguments) {
            View host = rpA11yHost;
            if (host == null) return false;
            try {
                if (virtualViewId == HOST_VIEW_ID) {
                    return host.performAccessibilityAction(action, arguments);
                }
                RpA11yNode n = rpA11yNode(virtualViewId);
                if (n == null) return false;
                if (action == AccessibilityNodeInfo.ACTION_CLICK) {
                    if ((n.flags & 8) != 0) return false;
                    rpNativeA11yAction(n.id, 1);
                    rpSendA11yEvent(AccessibilityEvent.TYPE_VIEW_CLICKED, virtualViewId, 0);
                    return true;
                }
                if (action == AccessibilityNodeInfo.ACTION_ACCESSIBILITY_FOCUS) {
                    if (rpA11yFocusVirtual == virtualViewId) return false;
                    rpA11yFocusVirtual = virtualViewId;
                    rpNativeA11yAction(n.id, 2);
                    rpSendA11yEvent(AccessibilityEvent.TYPE_VIEW_ACCESSIBILITY_FOCUSED, virtualViewId, 0);
                    return true;
                }
                if (action == AccessibilityNodeInfo.ACTION_CLEAR_ACCESSIBILITY_FOCUS) {
                    if (rpA11yFocusVirtual != virtualViewId) return false;
                    rpA11yFocusVirtual = View.NO_ID;
                    rpSendA11yEvent(AccessibilityEvent.TYPE_VIEW_ACCESSIBILITY_FOCUS_CLEARED, virtualViewId, 0);
                    return true;
                }
            } catch (Throwable ignored) {
            }
            return false;
        }
    }

    private int rpA11yNodeAt(float screenX, float screenY) {
        View host = rpA11yHost;
        if (host == null) return View.NO_ID;
        int[] loc = new int[2];
        host.getLocationOnScreen(loc);
        for (int i = rpA11yNodes.size() - 1; i >= 0; i--) {
            RpA11yNode n = rpA11yNodes.get(i);
            Rect r = new Rect(n.bounds);
            r.offset(loc[0], loc[1]);
            if (r.contains(Math.round(screenX), Math.round(screenY))) return n.virtualId;
        }
        return View.NO_ID;
    }

    @Override
    public boolean dispatchGenericMotionEvent(MotionEvent ev) {
        try {
            if (ev != null && rpA11yHost != null) {
                AccessibilityManager am = (AccessibilityManager) getSystemService(ACCESSIBILITY_SERVICE);
                int action = ev.getActionMasked();
                if (am != null && am.isTouchExplorationEnabled()
                        && (action == MotionEvent.ACTION_HOVER_ENTER || action == MotionEvent.ACTION_HOVER_MOVE
                        || action == MotionEvent.ACTION_HOVER_EXIT)) {
                    int hit = View.NO_ID;
                    if (action != MotionEvent.ACTION_HOVER_EXIT) hit = rpA11yNodeAt(ev.getX(), ev.getY());
                    if (hit != rpA11yHoverVirtual) {
                        int old = rpA11yHoverVirtual;
                        rpA11yHoverVirtual = hit;
                        if (old != View.NO_ID) rpSendA11yEvent(AccessibilityEvent.TYPE_VIEW_HOVER_EXIT, old, 0);
                        if (hit != View.NO_ID) rpSendA11yEvent(AccessibilityEvent.TYPE_VIEW_HOVER_ENTER, hit, 0);
                    }
                    return true;
                }
            }
        } catch (Throwable ignored) {
        }
        return super.dispatchGenericMotionEvent(ev);
    }

    private native boolean rpNativeA11yAction(long nodeId, int action);

    private void rpCaptureNotificationIntent(Intent intent) {
        if (intent == null) return;
        String target = intent.getStringExtra("redspine_notify_target");
        if (target != null && !target.isEmpty()) rpNotificationTarget = target;
        try {
            Uri data = intent.getData();
            if (data != null && "redspine".equals(data.getScheme())) {
                String host = data.getHost() == null ? "" : data.getHost();
                String path = data.getPath() == null ? "" : data.getPath();
                String code = data.getQueryParameter("code");
                String state = data.getQueryParameter("state");
                if ("tracker".equals(host) && code != null && !code.isEmpty()) {
                    rpOAuthResult = code + "|" + (state == null ? "" : state);
                } else if (!"tracker".equals(host)) {
                    rpDeepLink = host + path;
                }
            }
        } catch (Throwable ignored) {
        }
        try {
            String action = intent.getAction();
            if (Intent.ACTION_SEND.equals(action)) {
                Uri shared = null;
                Object extra = intent.getParcelableExtra(Intent.EXTRA_STREAM);
                if (extra instanceof Uri) shared = (Uri) extra;
                if (shared == null) {
                    ClipData clip = intent.getClipData();
                    if (clip != null && clip.getItemCount() > 0) shared = clip.getItemAt(0).getUri();
                }
                if (shared != null) rpQueueShare(shared);
            }
        } catch (Throwable ignored) {
        }
    }

    private void rpQueueShare(final Uri uri) {
        if (uri == null) return;
        synchronized (rpShareLock) {
            if (rpSharePending) return;
        }
        new Thread(new Runnable() {
            @Override
            public void run() {
                File meta = new File(getFilesDir(), "bridge_share.txt");
                File bin = new File(getFilesDir(), "bridge_share.bin");
                File tmp = new File(getFilesDir(), "bridge_share.tmp");
                String name = "";
                String mime = "";
                long declaredSize = 0;
                Cursor c = null;
                try {
                    ContentResolver cr = getContentResolver();
                    c = cr.query(uri, new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE}, null, null, null);
                    if (c != null && c.moveToFirst()) {
                        int ni = c.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                        if (ni >= 0 && !c.isNull(ni)) name = c.getString(ni);
                        int si = c.getColumnIndex(OpenableColumns.SIZE);
                        if (si >= 0 && !c.isNull(si)) declaredSize = c.getLong(si);
                    }
                    mime = cr.getType(uri);
                } catch (Throwable ignored) {
                } finally {
                    if (c != null) c.close();
                }
                if (name == null || name.trim().isEmpty()) {
                    String last = uri.getLastPathSegment();
                    name = last != null ? last : "shared-file";
                }
                name = metaLine(name).trim();
                if (mime == null || mime.trim().isEmpty()) mime = "application/octet-stream";
                String status = "ok";
                String detail = "";
                long total = 0;
                if (declaredSize > RP_BOOK_MAX) {
                    status = "too_large";
                    detail = "File is larger than 32 MiB";
                } else {
                    InputStream in = null;
                    FileOutputStream out = null;
                    try {
                        ContentResolver cr = getContentResolver();
                        in = cr.openInputStream(uri);
                        if (in == null) throw new Exception("Could not open shared file");
                        out = new FileOutputStream(tmp, false);
                        byte[] buf = new byte[65536];
                        int n;
                        while ((n = in.read(buf)) > 0) {
                            total += n;
                            if (total > RP_BOOK_MAX) {
                                status = "too_large";
                                detail = "File is larger than 32 MiB";
                                break;
                            }
                            out.write(buf, 0, n);
                        }
                        out.flush();
                        out.close();
                        out = null;
                        in.close();
                        in = null;
                        if ("ok".equals(status) && total <= 0) {
                            status = "empty";
                            detail = "Shared file is empty";
                        }
                    } catch (Throwable e) {
                        status = "error";
                        detail = "Could not read shared file";
                    } finally {
                        try { if (out != null) out.close(); } catch (Throwable ignored) {}
                        try { if (in != null) in.close(); } catch (Throwable ignored) {}
                    }
                }
                try {
                    if ("ok".equals(status)) {
                        if (!tmp.renameTo(bin)) {
                            FileInputStream fin = new FileInputStream(tmp);
                            FileOutputStream fout = new FileOutputStream(bin, false);
                            byte[] buf = new byte[65536];
                            int n;
                            while ((n = fin.read(buf)) > 0) fout.write(buf, 0, n);
                            fin.close();
                            fout.close();
                            tmp.delete();
                        }
                    } else {
                        tmp.delete();
                        bin.delete();
                    }
                    String text = "status=" + metaLine(status) + "\n"
                            + "name=" + metaLine(name) + "\n"
                            + "mime=" + metaLine(mime) + "\n"
                            + "size=" + total + "\n"
                            + "detail=" + metaLine(detail) + "\n";
                    try (FileOutputStream mout = new FileOutputStream(meta, false)) {
                        mout.write(text.getBytes(StandardCharsets.UTF_8));
                        mout.flush();
                    }
                    synchronized (rpShareLock) {
                        rpSharePending = true;
                    }
                } catch (Throwable ignored) {
                }
            }
        }, "redspine-share").start();
    }

    public long rpFreeBytes() {
        try {
            File dir = getFilesDir();
            return dir == null ? 0L : Math.max(0L, dir.getUsableSpace());
        } catch (Throwable ignored) {
            return 0L;
        }
    }

    public String rpSystemLocale() {
        try {
            String lang = java.util.Locale.getDefault().getLanguage();
            return lang == null ? "en" : lang;
        } catch (Throwable ignored) {
            return "en";
        }
    }

    public void rpHaptic(int kind) {
        try {
            final int k = kind;
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        Window win = getWindow();
                        if (win == null) return;
                        int constant = android.view.HapticFeedbackConstants.VIRTUAL_KEY;
                        if (k == 2) constant = android.view.HapticFeedbackConstants.LONG_PRESS;
                        else if (k == 3) constant = android.view.HapticFeedbackConstants.CONFIRM;
                        win.getDecorView().performHapticFeedback(constant);
                    } catch (Throwable ignored) {
                    }
                }
            });
        } catch (Throwable ignored) {
        }
    }

    public boolean rpSharePending() {
        return rpSharePending;
    }

    public void rpShareClear() {
        synchronized (rpShareLock) {
            rpSharePending = false;
        }
        try { new File(getFilesDir(), "bridge_share.txt").delete(); } catch (Throwable ignored) {}
        try { new File(getFilesDir(), "bridge_share.bin").delete(); } catch (Throwable ignored) {}
        try { new File(getFilesDir(), "bridge_share.tmp").delete(); } catch (Throwable ignored) {}
    }

    public String rpTakeDeepLink() {
        String value = rpDeepLink;
        rpDeepLink = "";
        return value == null ? "" : value;
    }

    public String rpTakeOAuthResult() {
        String value = rpOAuthResult;
        rpOAuthResult = "";
        return value == null ? "" : value;
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        rpCaptureNotificationIntent(intent);
    }

    @Override
    protected void onResume() {
        super.onResume();
        rpInForeground = true;
        RedspineJobBridge.nativeSetForeground(true);
        if (rpAppLockEnabled() && !rpUnlocked) {
            long elapsed = rpLastPauseMs > 0L ? System.currentTimeMillis() - rpLastPauseMs : Long.MAX_VALUE;
            if (rpLastPauseMs == 0L || elapsed >= rpAppLockDelayMs()) {
                rpPromptUnlock();
            } else {
                rpUnlocked = true;
            }
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        rpInForeground = false;
        RedspineJobBridge.nativeSetForeground(false);
        rpLastPauseMs = System.currentTimeMillis();
        if (rpAppLockEnabled()) rpUnlocked = false;
        try {
            if (OfflineDownloadJobService.hasQueued(this)) {
                OfflineDownloadJobService.schedule(this, 2000L);
            }
        } catch (Throwable ignored) {
        }
    }

    public String rpTakeNotificationTarget() {
        String value = rpNotificationTarget;
        rpNotificationTarget = "";
        return value == null ? "" : value;
    }

    public boolean rpCopyText(String text) {
        try {
            ClipboardManager cm = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
            if (cm == null) return false;
            cm.setPrimaryClip(ClipData.newPlainText("Redspine diagnostics", text == null ? "" : text));
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public boolean rpShareText(String text, String title) {
        try {
            Intent send = new Intent(Intent.ACTION_SEND);
            send.setType("text/plain");
            send.putExtra(Intent.EXTRA_SUBJECT, title == null ? "Redspine" : title);
            send.putExtra(Intent.EXTRA_TEXT, text == null ? "" : text);
            startActivity(Intent.createChooser(send, title == null ? "Share" : title));
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public void rpSetSecureScreen(final boolean enabled) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                Window win = getWindow();
                if (win == null) return;
                if (enabled) win.addFlags(WindowManager.LayoutParams.FLAG_SECURE);
                else win.clearFlags(WindowManager.LayoutParams.FLAG_SECURE);
            }
        });
    }

    public void rpSetAppLockDelay(final int seconds) {
        int safe = seconds < 0 ? 0 : (seconds > 3600 ? 3600 : seconds);
        try {
            SharedPreferences sp = getSharedPreferences(RP_LOCK_PREFS, MODE_PRIVATE);
            sp.edit().putInt("delay_s", safe).apply();
        } catch (Throwable ignored) {
        }
    }

    public void rpSetAppLock(final String pin) {
        try {
            SharedPreferences sp = getSharedPreferences(RP_LOCK_PREFS, MODE_PRIVATE);
            if (pin == null || pin.isEmpty()) {
                sp.edit().putBoolean("enabled", false).remove("pin_hash").apply();
                rpUnlocked = true;
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        if (rpLockDialog != null) {
                            try { rpLockDialog.dismiss(); } catch (Throwable ignored) {}
                            rpLockDialog = null;
                        }
                    }
                });
                return;
            }
            byte[] salt = new byte[16];
            new SecureRandom().nextBytes(salt);
            String derived = rpPbkdf2Pin(pin, salt);
            sp.edit()
                .putBoolean("enabled", true)
                .putString("pin_hash", "pbkdf2:" + rpHex(salt) + ":" + derived)
                .putInt("pin_failures", 0)
                .putLong("pin_lockout_until", 0L)
                .apply();
            rpUnlocked = true;
        } catch (Throwable ignored) {
        }
    }

    private static String rpPbkdf2Pin(String pin, byte[] salt) throws Exception {
        PBEKeySpec spec = new PBEKeySpec(pin.toCharArray(), salt, 100000, 256);
        try {
            SecretKeyFactory skf = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256");
            return rpHex(skf.generateSecret(spec).getEncoded());
        } finally {
            spec.clearPassword();
        }
    }

    private static boolean rpConstEq(String a, String b) {
        if (a == null || b == null || a.length() != b.length()) return false;
        int diff = 0;
        for (int i = 0; i < a.length(); i++) diff |= (a.charAt(i) ^ b.charAt(i));
        return diff == 0;
    }

    private boolean rpAppLockEnabled() {
        try {
            return getSharedPreferences(RP_LOCK_PREFS, MODE_PRIVATE).getBoolean("enabled", false);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private long rpAppLockDelayMs() {
        try {
            int s = getSharedPreferences(RP_LOCK_PREFS, MODE_PRIVATE).getInt("delay_s", 30);
            if (s < 0) s = 0;
            if (s > 3600) s = 3600;
            return s * 1000L;
        } catch (Throwable ignored) {
            return 30000L;
        }
    }

    private void rpPromptUnlock() {
        if (rpLockDialog != null) return;
        final EditText input = new EditText(this);
        input.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_VARIATION_PASSWORD);
        input.setHint("PIN");
        AlertDialog.Builder b = new AlertDialog.Builder(this);
        b.setTitle("Redspine locked");
        b.setMessage("Enter your PIN or use device unlock to continue.");
        b.setView(input);
        b.setCancelable(false);
        b.setPositiveButton("Unlock", null);
        KeyguardManager km = (KeyguardManager) getSystemService(KEYGUARD_SERVICE);
        final Intent deviceIntent = km != null && km.isDeviceSecure() ? km.createConfirmDeviceCredentialIntent("Unlock Redspine", null) : null;
        if (deviceIntent != null) {
            b.setNeutralButton("Device unlock", new android.content.DialogInterface.OnClickListener() {
                @Override
                public void onClick(android.content.DialogInterface d, int which) {
                    try {
                        startActivityForResult(deviceIntent, RP_REQ_DEVICE_UNLOCK);
                    } catch (Throwable ignored) {
                    }
                }
            });
        }
        final AlertDialog dlg = b.create();
        rpLockDialog = dlg;
        dlg.setOnShowListener(new android.content.DialogInterface.OnShowListener() {
            @Override
            public void onShow(android.content.DialogInterface d) {
                android.widget.Button btn = dlg.getButton(AlertDialog.BUTTON_POSITIVE);
                if (btn == null) return;
                btn.setOnClickListener(new View.OnClickListener() {
                    @Override
                    public void onClick(View view) {
                        String pin = input.getText() == null ? "" : input.getText().toString();
                        if (rpCheckPin(pin)) {
                            rpUnlocked = true;
                            try { dlg.dismiss(); } catch (Throwable ignored) {}
                            rpLockDialog = null;
                        } else {
                            input.setError("Incorrect PIN");
                            input.setText("");
                        }
                    }
                });
            }
        });
        dlg.show();
    }

    private boolean rpCheckPin(String pin) {
        try {
            SharedPreferences sp = getSharedPreferences(RP_LOCK_PREFS, MODE_PRIVATE);
            long now = System.currentTimeMillis();
            long lockoutUntil = sp.getLong("pin_lockout_until", 0L);
            if (lockoutUntil > now) return false;
            String want = sp.getString("pin_hash", "");
            // Fail closed if lock is enabled without a valid stored hash.
            if (want == null || want.isEmpty()) return false;
            boolean ok = false;
            if (want.startsWith("pbkdf2:")) {
                String[] parts = want.split(":");
                if (parts.length == 3) {
                    byte[] salt = rpHexBytes(parts[1]);
                    if (salt != null && salt.length > 0) {
                        ok = rpConstEq(parts[2], rpPbkdf2Pin(pin, salt));
                    }
                }
            } else {
                // Legacy unsalted SHA-256 fallback; upgrade on successful match.
                String got = rpHex(MessageDigest.getInstance("SHA-256").digest(pin.getBytes(StandardCharsets.UTF_8)));
                ok = rpConstEq(want, got);
                if (ok) {
                    byte[] salt = new byte[16];
                    new SecureRandom().nextBytes(salt);
                    sp.edit().putString("pin_hash", "pbkdf2:" + rpHex(salt) + ":" + rpPbkdf2Pin(pin, salt)).apply();
                }
            }
            if (ok) {
                sp.edit().putInt("pin_failures", 0).putLong("pin_lockout_until", 0L).apply();
            } else {
                int fails = sp.getInt("pin_failures", 0) + 1;
                long until = fails >= 5 ? (now + 30000L) : 0L;
                sp.edit().putInt("pin_failures", fails).putLong("pin_lockout_until", until).apply();
            }
            return ok;
        } catch (Throwable ignored) {
            return false;
        }
    }

    public boolean rpNotify(String title, String body, String tag) {
        try {
            if (Build.VERSION.SDK_INT >= 33
                    && checkSelfPermission("android.permission.POST_NOTIFICATIONS") != PackageManager.PERMISSION_GRANTED) {
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        try {
                            requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, RP_REQ_NOTIFY);
                        } catch (Throwable ignored) {
                        }
                    }
                });
                return false;
            }
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            if (nm == null) return false;
            if (Build.VERSION.SDK_INT >= 26) {
                NotificationChannel channel = new NotificationChannel(
                        RP_NOTIFY_CHANNEL,
                        "Chapter updates & downloads",
                        NotificationManager.IMPORTANCE_DEFAULT);
                channel.setDescription("New chapters, completed downloads and refresh errors");
                nm.createNotificationChannel(channel);
            }
            Intent open = new Intent(this, RedspineActivity.class);
            open.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            String notifyTarget = tag == null || tag.isEmpty() ? "updates" : tag;
            open.putExtra("redspine_notify_target", notifyTarget);
            int flags = PendingIntent.FLAG_UPDATE_CURRENT;
            if (Build.VERSION.SDK_INT >= 23) flags |= PendingIntent.FLAG_IMMUTABLE;
            PendingIntent pending = PendingIntent.getActivity(this, notifyTarget.hashCode() & 0x3fffffff, open, flags);
            Notification.Builder builder = Build.VERSION.SDK_INT >= 26
                    ? new Notification.Builder(this, RP_NOTIFY_CHANNEL)
                    : new Notification.Builder(this);
            builder.setSmallIcon(android.R.drawable.stat_notify_sync)
                    .setContentTitle(title == null ? "Redspine" : title)
                    .setContentText(body == null ? "" : body)
                    .setVisibility(Notification.VISIBILITY_PRIVATE)
                    .setAutoCancel(true)
                    .setContentIntent(pending);
            nm.notify((int) ((System.currentTimeMillis() / 1000L) & 0x7fffffff), builder.build());
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private void rpScheduleBackgroundRefresh() {
        try {
            JobScheduler js = (JobScheduler) getSystemService(Context.JOB_SCHEDULER_SERVICE);
            if (js == null) return;
            ComponentName cn = new ComponentName(this, RefreshJobService.class);
            if (js.getPendingJob(4204) != null) return;
            JobInfo job = new JobInfo.Builder(4204, cn)
                    .setPersisted(true)
                    .setPeriodic(15L * 60L * 1000L)
                    .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                    .build();
            int rc = js.schedule(job);
            android.util.Log.i("RedspineJob", "schedule background refresh result=" + rc);
        } catch (Throwable e) {
            android.util.Log.w("RedspineJob", "schedule background refresh failed", e);
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        rpInstallPredictiveBack();
        rpInstallAccessibility();
        rpInstallTextInput();
        rpCaptureNotificationIntent(getIntent());
        rpScheduleBackgroundRefresh();
        if (rpAppLockEnabled()) { rpUnlocked = false; rpLastPauseMs = 0L; }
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

    private static final class Api33Back {
        static void register(final RedspineActivity activity) {
            activity.getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    OnBackInvokedDispatcher.PRIORITY_DEFAULT,
                    new OnBackInvokedCallback() {
                        @Override
                        public void onBackInvoked() {
                            activity.rpHandleBackGesture();
                        }
                    });
        }
    }

    private void rpInstallPredictiveBack() {
        if (Build.VERSION.SDK_INT >= 33) {
            try {
                Api33Back.register(this);
            } catch (Throwable ignored) {
            }
        }
    }

    private void rpHandleBackGesture() {
        try {
            if (rpNativeBackPressed()) {
                return;
            }
        } catch (Throwable ignored) {
        }
        try {
            finish();
        } catch (Throwable ignored) {
        }
    }

    // Android routes Back to the activity when the raw key is not consumed (for example
    // while a resize is in flight). Give the shared/native UI the same chance to handle it
    // before the activity finishes. On API 33+ the predictive Back callback routes here too.
    @Override
    public void onBackPressed() {
        if (Build.VERSION.SDK_INT >= 33) {
            rpHandleBackGesture();
            return;
        }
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
        if (requestCode == RP_REQ_DEVICE_UNLOCK) {
            if (resultCode == RESULT_OK) {
                rpUnlocked = true;
                if (rpLockDialog != null) {
                    try { rpLockDialog.dismiss(); } catch (Throwable ignored) {}
                    rpLockDialog = null;
                }
            }
            return;
        }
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
                // Idempotent start: an active download is already running.
                return 1;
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

    private static byte[] rpHexBytes(String hex) {
        if (hex == null || (hex.length() & 1) != 0) return null;
        byte[] out = new byte[hex.length() / 2];
        for (int i = 0; i < out.length; i++) {
            int hi = Character.digit(hex.charAt(i * 2), 16);
            int lo = Character.digit(hex.charAt(i * 2 + 1), 16);
            if (hi < 0 || lo < 0) return null;
            out[i] = (byte) ((hi << 4) | lo);
        }
        return out;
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

    private static final class RpTextInputEditText extends EditText {
        private final RedspineActivity owner;

        RpTextInputEditText(RedspineActivity activity) {
            super(activity);
            owner = activity;
        }

        @Override
        protected void onSelectionChanged(int selStart, int selEnd) {
            super.onSelectionChanged(selStart, selEnd);
            if (owner != null) owner.rpOnTextInputSelectionChanged(selStart, selEnd);
        }

        @Override
        public void onEditorAction(int actionId) {
            rpLogInput("editorAction actionId=" + actionId + " focused=" + isFocused());
            if (owner != null) owner.rpOnTextInputEnter();
        }

        @Override
        public InputConnection onCreateInputConnection(EditorInfo outAttrs) {
            InputConnection base = super.onCreateInputConnection(outAttrs);
            if (base == null) {
                rpLogInput("ime connect base=null focused=" + isFocused());
                return null;
            }
            rpLogInput("ime connect focused=" + isFocused());
            return new InputConnectionWrapper(base, false) {
                @Override
                public boolean commitText(CharSequence text, int newCursorPosition) {
                    int len = text == null ? 0 : text.length();
                    rpLogInput("commitText len=" + len + " cursor=" + newCursorPosition + " focused=" + isFocused());
                    return super.commitText(text, newCursorPosition);
                }

                @Override
                public boolean deleteSurroundingText(int beforeLength, int afterLength) {
                    rpLogInput("deleteSurroundingText before=" + beforeLength + " after=" + afterLength + " focused=" + isFocused());
                    return super.deleteSurroundingText(beforeLength, afterLength);
                }

                @Override
                public boolean sendKeyEvent(KeyEvent event) {
                    int keyCode = event == null ? -1 : event.getKeyCode();
                    int action = event == null ? -1 : event.getAction();
                    rpLogInput("sendKeyEvent keyCode=" + keyCode + " action=" + action + " focused=" + isFocused());
                    return super.sendKeyEvent(event);
                }
            };
        }

        @Override
        public boolean dispatchKeyEvent(KeyEvent event) {
            if (event != null && event.getKeyCode() == KeyEvent.KEYCODE_ENTER) {
                rpLogInput("key enter action=" + event.getAction() + " repeat=" + event.getRepeatCount() + " focused=" + isFocused());
                if (event.getAction() == KeyEvent.ACTION_DOWN && event.getRepeatCount() == 0) {
                    if (owner != null) owner.rpOnTextInputEnter();
                }
                return true;
            }
            return super.dispatchKeyEvent(event);
        }

        @Override
        public boolean onTouchEvent(MotionEvent event) {
            return false;
        }
    }
}
