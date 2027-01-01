package dev.luis.redspine.app;

/**
 * Thin JNI bridge for background refresh / offline download jobs. Loading the shared
 * library here (cold JobService process or Activity preload) runs JNI_OnLoad, which
 * captures the JavaVM and registers these native methods on this class.
 */
final class RedspineJobBridge {
    static {
        System.loadLibrary("redspine_android");
    }

    private RedspineJobBridge() {}

    static void ensureLoaded() {}

    static native String nativeRefresh(
            String filesDir, boolean metered, long nowMs, int localHour,
            long lastRefreshMs, int lastUnread, String lastError);

    static native String nativeOfflineRun(
            String filesDir, long nowMs, long deadlineMs, int localHour);

    static native boolean nativeOfflineHasQueued(String filesDir);

    static native void nativeSetForeground(boolean active);
}
