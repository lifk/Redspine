// C23 Android ANativeActivity host shell driving `ui.android.Surface<Msg>`.
//
// Each activity owns a `BloodAndroidHost` stored in `activity->instance` (no global
// singleton surface). Every host callback entrypoint pins `pin_depth` so re-entrant
// `onDestroy` or window replacement never frees the host or destroys a renderer while a
// caller is on the stack; retired renderers, deferred host teardown, and deferred window
// configures drain in FIFO order when the outermost pin unwinds. Monotonic non-zero
// `window_gen` and `input_queue_gen` counters guard against stale pointers and ABA reuse.
// Blood `WindowHost` callbacks are resolved only while an event dispatch is actively in
// flight on the host's UI thread through a bounded, handle-keyed borrow table
// (`UI_MAX_WINDOWS` slots). Queued `AChoreographer` and `ALooper` callbacks hold a
// generation-tagged slot token rather than a raw pointer so callbacks arriving after
// `onDestroy` are ignored without dereferencing freed memory.
#ifndef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#endif

#include <math.h>
#include <pthread.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include <android/choreographer.h>
#include <android/configuration.h>
#include <android/input.h>
#include <android/keycodes.h>
#include <android/log.h>
#include <android/looper.h>
#include <android/native_activity.h>
#include <android/native_window.h>
#include <jni.h>

#include "../AndroidApp.h"
#include "android_renderer.h"
#include "image_store.h"
#include "font_assets.h"
#ifdef BLOOD_ANDROID_VIEW
#include "a11y_announce.h"
#endif

extern int redspine_android_reader_fullscreen_is_active(void);
extern void redspine_android_reader_gesture_set(int zoom_pct, int pan_x_dp, int pan_y_dp);
extern void redspine_android_platform_reader_gesture_idle(void);

/* Native AInputQueue pinch-to-zoom, 2-finger pan, and double-tap-hold-drag state (UI thread only). */
static bool g_rp_pinch_active = false;
static float g_rp_pinch_prev_dist = 0.0f;
static float g_rp_pinch_prev_cx = 0.0f;
static float g_rp_pinch_prev_cy = 0.0f;
static float g_rp_zoom_f = 100.0f;
static float g_rp_pan_x_dp = 0.0f;
static float g_rp_pan_y_dp = 0.0f;
static bool g_rp_dtap_drag = false;
static uint64_t g_rp_last_tap_ns = 0uLL;
static float g_rp_last_tap_x = 0.0f;
static float g_rp_last_tap_y = 0.0f;
static float g_rp_dtap_last_x = 0.0f;
static float g_rp_dtap_last_y = 0.0f;
static bool g_rp_tap_candidate = false;
static bool g_rp_tap_was_fling = false;
static uint64_t g_rp_tap_down_ns = 0uLL;
static float g_rp_tap_down_x = 0.0f;
static float g_rp_tap_down_y = 0.0f;
static bool g_rp_dtap_pending = false;
static uint64_t g_rp_dtap_down_ns = 0uLL;
static float g_rp_dtap_down_x = 0.0f;
static float g_rp_dtap_down_y = 0.0f;

void blood_android_reader_gesture_reset(void) {
    g_rp_pinch_active = false;
    g_rp_pinch_prev_dist = 0.0f;
    g_rp_pinch_prev_cx = 0.0f;
    g_rp_pinch_prev_cy = 0.0f;
    g_rp_zoom_f = 100.0f;
    g_rp_pan_x_dp = 0.0f;
    g_rp_pan_y_dp = 0.0f;
    g_rp_dtap_drag = false;
    g_rp_last_tap_ns = 0uLL;
    g_rp_last_tap_x = 0.0f;
    g_rp_last_tap_y = 0.0f;
    g_rp_dtap_last_x = 0.0f;
    g_rp_dtap_last_y = 0.0f;
    g_rp_tap_candidate = false;
    g_rp_tap_was_fling = false;
    g_rp_tap_down_ns = 0uLL;
    g_rp_tap_down_x = 0.0f;
    g_rp_tap_down_y = 0.0f;
    g_rp_dtap_pending = false;
    g_rp_dtap_down_ns = 0uLL;
    g_rp_dtap_down_x = 0.0f;
    g_rp_dtap_down_y = 0.0f;
}

#define BLOOD_ANDROID_LOG_TAG            "BloodAndroid"
#define REDSPINE_INPUT_LOG_TAG           "RedspineInput"
// Keep instance-state snapshots safely below Android's shared ~1 MiB per-process Binder
// transaction buffer (TransactionTooLargeException); persist larger state externally under
// `activity->internalDataPath`.
#define BLOOD_ANDROID_MAX_SNAPSHOT_BYTES    (512u * 1024u)
#define BLOOD_ANDROID_MAX_CONFIGURE_REPLAYS 4u
#define BLOOD_ANDROID_DRAG_SLOP_DP          7.0f
// Touch fling velocity is measured over the final finger movement, like Android's VelocityTracker.
#define BLOOD_ANDROID_VEL_WINDOW_NS         100000000uLL
#define BLOOD_ANDROID_VEL_MIN_SPAN_NS       3000000uLL
#define BLOOD_ANDROID_VEL_SAMPLES           12u
// Fling uses Android OverScroller (RecyclerView) spline physics, expressed in dp.
#define BLOOD_ANDROID_FLING_MIN_VELOCITY_DP_S 50.0f
#define BLOOD_ANDROID_FLING_MAX_VELOCITY_DP_S 8000.0f
// Private EV_SCROLL mods bit (unused by ui wheel phase/momentum/precise bits 16..22)
// marking direct-touch scrolls so the ABI can suppress hover re-picking for them.
#define BLOOD_ANDROID_EV_SCROLL_TOUCH        0x00800000u
// Matches ui.ios.EV_SELECT: focused single-line field selection in UTF-16 units.
#define BLOOD_ANDROID_EV_SELECT              256u
#define BLOOD_ANDROID_WHEEL_NOTCH_DP        24.0f
#define BLOOD_ANDROID_MIN_SCALE             0.5f
#define BLOOD_ANDROID_MAX_SCALE             8.0f

#ifndef AMOTION_EVENT_FLAG_CANCELED
#define AMOTION_EVENT_FLAG_CANCELED 0x20
#endif

#ifndef AKEY_EVENT_FLAG_CANCELED
#define AKEY_EVENT_FLAG_CANCELED 0x20
#endif

#ifndef BLOOD_ANDROID_EXPORT
#if defined(__GNUC__) || defined(__clang__)
#define BLOOD_ANDROID_EXPORT __attribute__((visibility("default")))
#else
#define BLOOD_ANDROID_EXPORT
#endif
#endif

_Static_assert(sizeof(uintptr_t) >= sizeof(uint64_t), "frame token requires 64-bit uintptr_t");
_Static_assert(UI_MAX_WINDOWS >= 1u, "UI_MAX_WINDOWS must be >= 1");
_Static_assert(UI_MAX_WINDOWS <= 0xFFFFu, "UI_MAX_WINDOWS must be <= 0xFFFF");
_Static_assert(BLOOD_ANDROID_REQ_DRAGGING == 16u, "BLOOD_ANDROID_REQ_DRAGGING must be bit 4 (16u)");
_Static_assert(
    (BLOOD_ANDROID_REQ_DRAGGING &
     (BLOOD_ANDROID_REQ_WANTS_FRAME | BLOOD_ANDROID_REQ_WANTS_KEYBOARD |
      BLOOD_ANDROID_REQ_SNAPSHOT | BLOOD_ANDROID_REQ_HANDLED)) == 0u,
    "BLOOD_ANDROID_REQ_DRAGGING must not overlap bits 0..3");
_Static_assert(
    BLOOD_ANDROID_REQ_DRAGGING < (1u << BLOOD_ANDROID_EDITOR_BYTES_SHIFT),
    "BLOOD_ANDROID_REQ_DRAGGING must fit below editor byte budget shift");

typedef struct BloodAndroidRetiredNode {
    BloodAndroidRenderer           *renderer;
    ANativeWindow                  *window;
    BloodAndroidRendererOps         ops;
    struct BloodAndroidRetiredNode *next;
} BloodAndroidRetiredNode;

typedef struct BloodAndroidHost {
    ANativeActivity            *activity;
    ANativeWindow              *window;
    AInputQueue                *input_queue;
    AInputEvent                *pending_input_event;
    ALooper                    *looper;
    AChoreographer             *choreographer;
    AConfiguration             *config;
    pthread_t                   ui_thread;
    uint64_t                    handle;
    uint64_t                    frame_token;
    uint64_t                    window_gen;
    uint64_t                    input_queue_gen;
    uint64_t                    last_now_ns;
    uint32_t                    pin_depth;
    BloodAndroidRenderer       *renderer;
    BloodAndroidRendererOps     renderer_ops;
    BloodAndroidRetiredNode    *renderer_retire_node;
    BloodAndroidRetiredNode    *retired_head;
    BloodAndroidRetiredNode    *retired_tail;
    uint8_t                    *saved_state;
    size_t                      saved_state_len;
    uint8_t                    *a11y_payload;
    size_t                      a11y_payload_len;
    uint64_t                    editor_field;
    int32_t                     editor_sel_start;
    int32_t                     editor_sel_end;
    uint8_t                    *editor_value;
    size_t                      editor_value_len;
    bool                        editor_valid;
    bool                        editor_dirty;
    uint32_t                    editor_batch_depth;
    uint32_t                    width_px;
    uint32_t                    height_px;
    float                       scale;
    int32_t                     active_pointer_id;
    float                       origin_x_dp;
    float                       origin_y_dp;
    float                       previous_y_dp;
    uint64_t                    vel_t_ns[BLOOD_ANDROID_VEL_SAMPLES];
    float                       vel_y_dp[BLOOD_ANDROID_VEL_SAMPLES];
    uint32_t                    vel_count;
    uint32_t                    vel_head;
    uint64_t                    last_move_ns;
    bool                        fling_active;
    uint64_t                    fling_start_ns;
    uint64_t                    fling_duration_ns;
    double                      fling_distance_dp;
    int64_t                     fling_sent_fixed16;
    AndroidImages               images;
    BloodAndroidFonts           fonts;
    bool                        has_renderer;
    bool                        dragging;
    // `grabbed`: EV_DOWN returned BLOOD_ANDROID_REQ_DRAGGING (active View.on_drag).
    // `sliding`: sideways movement locked this touch to the control instead of scrolling.
    bool                        grabbed;
    bool                        sliding;
    bool                        configured;
    bool                        configure_pending;
    bool                        blur_pending;
    bool                        configure_force_resize;
    bool                        configure_in_flight;
    bool                        draining_retired;
    bool                        paused;
    bool                        stopped;
    bool                        destroyed;
    bool                        destroy_pending;
    bool                        trapped;
    bool                        event_in_flight;
    bool                        wants_frame;
    bool                        frame_posted;
    bool                        retry;
    bool                        window_focused;
    bool                        reduce_motion;
    bool                        wants_keyboard;
    bool                        keyboard_open;
    bool                        keyboard_dismissed;
    bool                        keyboard_shown_in_tap;
    bool                        keyboard_retry_show;
    bool                        keyboard_show_rejected;
    bool                        keyboard_sync_in_flight;
    uint64_t                    keyboard_dismiss_seq;
    uint64_t                    keyboard_show_seq;
    uint64_t                    keyboard_reset_seq;
    // Snapshotted at AMOTION_EVENT_ACTION_DOWN; deliberately not reset by blood_android_reset_pointer (which runs right before EV_UP).
    uint64_t                    tap_keyboard_dismiss_seq;
    // Set solely around the EV_UP dispatch after a sideways slide; consumed in blood_android_dispatch_pinned.
    bool                        tap_was_sliding;
    // BLOOD_ANDROID_REQ_HANDLED from the latest BLOOD_ANDROID_EV_KEY.
    bool                        key_handled;
    // The app used the current Back press, so its repeats and UP stay away from Android too.
    bool                        back_captured;
#ifdef BLOOD_ANDROID_VIEW
    bool                        encoded, translucent;
    bool                        view_presented;
    // -2 = not reported on this event, -1 = no timer, 0 = immediate, > 0 = relative delay ns.
    int64_t                     next_wake_delay_ns;
    // -1 = not reported on this event; else (hz_milli << 32) | kind (kind 0..4, hz_milli 0..1000000).
    int64_t                     frame_rate_hint;
    // Local references borrowed only during the JNI tick call.
    JNIEnv                     *view_env;
    jbooleanArray               surface_live;
    bool                        a11y_enabled;
    BloodAndroidAnnouncements   announcements;
#endif
} BloodAndroidHost;

static void blood_android_pin(BloodAndroidHost *host);

typedef struct BloodAndroidBorrow {
    uint64_t          handle;
    BloodAndroidHost *host;
    pthread_t         thread;
} BloodAndroidBorrow;

typedef struct BloodAndroidHostSlot {
    BloodAndroidHost *host;
    uint32_t          gen;
    pthread_t         ui_thread;
} BloodAndroidHostSlot;

static pthread_mutex_t         g_ops_mu = PTHREAD_MUTEX_INITIALIZER;
static BloodAndroidRendererOps g_renderer_ops;
static bool                    g_has_renderer_ops = false;

static pthread_mutex_t    g_borrow_mu = PTHREAD_MUTEX_INITIALIZER;
static BloodAndroidBorrow g_borrows[UI_MAX_WINDOWS];

static pthread_mutex_t      g_slot_mu = PTHREAD_MUTEX_INITIALIZER;
static BloodAndroidHostSlot g_host_slots[UI_MAX_WINDOWS];
static uint32_t             g_host_next_gen = 1u;

BLOOD_ANDROID_EXPORT void blood_android_set_renderer_ops(const BloodAndroidRendererOps *ops) {
    pthread_mutex_lock(&g_ops_mu);
    if (ops != NULL) {
        g_renderer_ops = *ops;
        g_has_renderer_ops = true;
    } else {
        memset(&g_renderer_ops, 0, sizeof(g_renderer_ops));
        g_has_renderer_ops = false;
    }
    pthread_mutex_unlock(&g_ops_mu);
}

static bool blood_android_copy_renderer_ops(BloodAndroidRendererOps *out) {
    pthread_mutex_lock(&g_ops_mu);
    bool has = g_has_renderer_ops;
    if (has) {
        *out = g_renderer_ops;
    } else {
        memset(out, 0, sizeof(*out));
    }
    pthread_mutex_unlock(&g_ops_mu);
    return has;
}

static uint64_t blood_android_slot_alloc(BloodAndroidHost *host) {
    uint64_t token = 0uLL;
    pthread_mutex_lock(&g_slot_mu);
    for (uint32_t i = 0u; i < UI_MAX_WINDOWS; i++) {
        if (g_host_slots[i].host == NULL) {
            uint32_t gen = g_host_next_gen++;
            if (gen == 0u) gen = g_host_next_gen++;
            g_host_slots[i].host = host;
            g_host_slots[i].gen = gen;
            g_host_slots[i].ui_thread = pthread_self();
            token = ((uint64_t)gen << 32) | (uint64_t)(i + 1u);
            break;
        }
    }
    pthread_mutex_unlock(&g_slot_mu);
    return token;
}

static void blood_android_slot_release(uint64_t token) {
    uint32_t gen = (uint32_t)(token >> 32);
    uint32_t low = (uint32_t)(token & 0xFFFFFFFFuLL);
    if (gen == 0u || low == 0u || low > UI_MAX_WINDOWS) return;
    pthread_mutex_lock(&g_slot_mu);
    BloodAndroidHostSlot *slot = &g_host_slots[low - 1u];
    if (slot->gen == gen) {
        slot->host = NULL;
        slot->gen = 0u;
    }
    pthread_mutex_unlock(&g_slot_mu);
}

static BloodAndroidHost *blood_android_host_from_token(uint64_t token) {
    uint32_t gen = (uint32_t)(token >> 32);
    uint32_t low = (uint32_t)(token & 0xFFFFFFFFuLL);
    if (gen == 0u || low == 0u || low > UI_MAX_WINDOWS) return NULL;
    BloodAndroidHost *host = NULL;
    pthread_mutex_lock(&g_slot_mu);
    BloodAndroidHostSlot *slot = &g_host_slots[low - 1u];
    if (slot->host != NULL && slot->gen == gen && pthread_equal(slot->ui_thread, pthread_self()) != 0) {
        host = slot->host;
    }
    pthread_mutex_unlock(&g_slot_mu);
    return host;
}

static BloodAndroidHost *blood_android_borrow_lookup_pinned(uint64_t h) {
    if (h == 0uLL) return NULL;
    pthread_t self = pthread_self();
    BloodAndroidHost *found = NULL;
    pthread_mutex_lock(&g_borrow_mu);
    for (uint32_t i = 0u; i < UI_MAX_WINDOWS; i++) {
        if (g_borrows[i].handle == h &&
            g_borrows[i].host != NULL &&
            pthread_equal(g_borrows[i].thread, self) != 0) {
            BloodAndroidHost *cand = g_borrows[i].host;
            if (cand->event_in_flight && cand->handle == h && !cand->destroyed) {
                blood_android_pin(cand);
                found = cand;
            }
            break;
        }
    }
    pthread_mutex_unlock(&g_borrow_mu);
    return found;
}

static bool blood_android_borrow_insert(uint64_t h, BloodAndroidHost *host, pthread_t self, uint32_t *slot_out) {
    uint32_t free_idx = UI_MAX_WINDOWS;
    pthread_mutex_lock(&g_borrow_mu);
    for (uint32_t i = 0u; i < UI_MAX_WINDOWS; i++) {
        if (g_borrows[i].host == NULL) {
            if (free_idx == UI_MAX_WINDOWS) free_idx = i;
        } else if (g_borrows[i].handle == h || g_borrows[i].host == host) {
            pthread_mutex_unlock(&g_borrow_mu);
            return false;
        }
    }
    if (free_idx == UI_MAX_WINDOWS) {
        pthread_mutex_unlock(&g_borrow_mu);
        return false;
    }
    g_borrows[free_idx].handle = h;
    g_borrows[free_idx].host = host;
    g_borrows[free_idx].thread = self;
    pthread_mutex_unlock(&g_borrow_mu);
    *slot_out = free_idx;
    return true;
}

static void blood_android_borrow_remove(uint32_t slot, uint64_t h, BloodAndroidHost *host) {
    if (slot >= UI_MAX_WINDOWS) return;
    pthread_mutex_lock(&g_borrow_mu);
    if (g_borrows[slot].host == host && g_borrows[slot].handle == h) {
        g_borrows[slot].handle = 0uLL;
        g_borrows[slot].host = NULL;
    }
    pthread_mutex_unlock(&g_borrow_mu);
}

static void blood_android_borrow_purge_host(BloodAndroidHost *host) {
    pthread_mutex_lock(&g_borrow_mu);
    for (uint32_t i = 0u; i < UI_MAX_WINDOWS; i++) {
        if (g_borrows[i].host == host) {
            g_borrows[i].handle = 0uLL;
            g_borrows[i].host = NULL;
        }
    }
    pthread_mutex_unlock(&g_borrow_mu);
}

static uint64_t blood_android_mono_ns(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0 || ts.tv_sec < 0 || ts.tv_nsec < 0) {
        return 0uLL;
    }
    return (uint64_t)ts.tv_sec * 1000000000uLL + (uint64_t)ts.tv_nsec;
}

static uint64_t blood_android_event_ns(int64_t raw_ns) {
    return raw_ns > 0 ? (uint64_t)raw_ns : blood_android_mono_ns();
}

static float blood_android_read_scale(AConfiguration *config) {
    if (config == NULL) return 1.0f;
    int32_t density = AConfiguration_getDensity(config);
    if (density <= 0 ||
        density == ACONFIGURATION_DENSITY_DEFAULT ||
        density == ACONFIGURATION_DENSITY_ANY ||
        density == ACONFIGURATION_DENSITY_NONE) {
        return 1.0f;
    }
    float scale = (float)density / 160.0f;
    if (scale < BLOOD_ANDROID_MIN_SCALE) return BLOOD_ANDROID_MIN_SCALE;
    if (scale > BLOOD_ANDROID_MAX_SCALE) return BLOOD_ANDROID_MAX_SCALE;
    return scale;
}

static int32_t blood_android_fixed16_dp(float dp) {
    if (!isfinite(dp)) return 0;
    double scaled = (double)dp * 16.0;
    if (scaled >= (double)INT32_MAX) return INT32_MAX;
    if (scaled <= (double)INT32_MIN) return INT32_MIN;
    return (int32_t)llround(scaled);
}

static int32_t blood_android_fixed16_px(float px, float scale) {
    if (!isfinite(px) || !isfinite(scale) || scale <= 0.0f) return 0;
    return blood_android_fixed16_dp(px / scale);
}

static void blood_android_on_frame_ns(int64_t frame_time_ns, void *data);

#if defined(__ANDROID_API__) && __ANDROID_API__ >= 29
static void blood_android_frame_cb64(int64_t frame_time_ns, void *data) {
    blood_android_on_frame_ns(frame_time_ns, data);
}
#else
static void blood_android_frame_cb(long frame_time_ns, void *data) {
    blood_android_on_frame_ns((int64_t)frame_time_ns, data);
}
#endif

static void blood_android_post_frame(BloodAndroidHost *host) {
    if (!host || host->frame_posted || host->stopped || host->destroyed ||
        host->trapped || host->window == NULL || host->frame_token == 0uLL) {
        return;
    }
    if (host->choreographer == NULL) {
        host->choreographer = AChoreographer_getInstance();
        if (host->choreographer == NULL) return;
    }
    host->frame_posted = true;
    void *token_ptr = (void *)(uintptr_t)host->frame_token;
#if defined(__ANDROID_API__) && __ANDROID_API__ >= 29
    AChoreographer_postFrameCallback64(host->choreographer, blood_android_frame_cb64, token_ptr);
#else
    AChoreographer_postFrameCallback(host->choreographer, blood_android_frame_cb, token_ptr);
#endif
}

// Native reader gestures update their shared state without a Blood event; mark the
// host as wanting a frame before posting so the Choreographer tick actually runs.
static void blood_android_request_reader_frame(BloodAndroidHost *host) {
    if (!host || host->destroyed || host->stopped || host->trapped || host->paused) return;
    host->wants_frame = true;
    blood_android_post_frame(host);
}

static void blood_android_schedule_frame(BloodAndroidHost *host) {
    if (!host || !host->wants_frame || !host->configured || host->paused) {
        return;
    }
    blood_android_post_frame(host);
}

static uint64_t blood_android_next_gen(uint64_t *gen) {
    uint64_t next = *gen + 1uLL;
    if (next == 0uLL) next = 1uLL;
    *gen = next;
    return next;
}

static void blood_android_push_retired_node(
    BloodAndroidHost *host, BloodAndroidRetiredNode *node) {
    if (host == NULL || node == NULL) return;
    node->next = NULL;
    if (host->retired_tail != NULL) {
        host->retired_tail->next = node;
    } else {
        host->retired_head = node;
    }
    host->retired_tail = node;
}

static void blood_android_retire_renderer(BloodAndroidHost *host) {
    if (host == NULL || host->renderer == NULL) return;
    BloodAndroidRenderer *r = host->renderer;
    BloodAndroidRendererOps ops = host->renderer_ops;
    BloodAndroidRetiredNode *node = host->renderer_retire_node;
    host->renderer = NULL;
    host->has_renderer = false;
    host->renderer_retire_node = NULL;
    memset(&host->renderer_ops, 0, sizeof(host->renderer_ops));
    if (node == NULL) return;
    node->renderer = r;
    node->ops = ops;
    blood_android_push_retired_node(host, node);
}

static BloodAndroidRetiredNode *blood_android_pop_retired(BloodAndroidHost *host) {
    BloodAndroidRetiredNode *node = host->retired_head;
    if (node == NULL) return NULL;
    host->retired_head = node->next;
    if (host->retired_head == NULL) {
        host->retired_tail = NULL;
    }
    node->next = NULL;
    return node;
}

static void blood_android_configure_window_pinned(BloodAndroidHost *host, bool force_resize);
static bool blood_android_dispatch_pinned(
    BloodAndroidHost *host, uint32_t kind, uint32_t mods, int32_t a, int32_t b,
    uint64_t now_ns, const uint8_t *text, size_t text_len, bool allow_paused);
static bool blood_android_sync_keyboard(BloodAndroidHost *host);
static int blood_android_pending_keyboard_action(const BloodAndroidHost *host);

static void blood_android_pin(BloodAndroidHost *host) {
    host->pin_depth++;
}

// Releases one lifetime pin on `host`. Returns true if `host` is still alive and not
// destroyed after unpinning; returns false if `host` is destroyed (deferred under an
// outer pin) or was just freed by this outermost unpin. Callers must not touch `host`
// after this returns false.
static bool blood_android_unpin(BloodAndroidHost *host) {
    if (host == NULL) return false;
    if (host->pin_depth > 1u) {
        host->pin_depth--;
        return !host->destroyed;
    }
    // Keep pin_depth == 1 while draining so nested callbacks triggered by renderer
    // destruction, surface close, or deferred configure defer their own teardown.
    uint32_t configure_replays = 0u;
    uint32_t keyboard_sync_replays = 0u;
    bool blur_dispatched = false;
    for (;;) {
        BloodAndroidRetiredNode *node = blood_android_pop_retired(host);
        if (node != NULL) {
            BloodAndroidRenderer *r = node->renderer;
            ANativeWindow *win = node->window;
            BloodAndroidRendererOps ops = node->ops;
            free(node);
            host->draining_retired = true;
            if (ops.destroy != NULL && r != NULL) {
                ops.destroy(r);
            }
            if (win != NULL) {
                ANativeWindow_release(win);
            }
            host->draining_retired = false;
            continue;
        }
        if (host->destroy_pending) {
            if (host->renderer != NULL) {
                blood_android_retire_renderer(host);
                continue;
            }
            blood_android_borrow_purge_host(host);
            if (host->handle != 0uLL) {
                uint64_t h = host->handle;
                host->handle = 0uLL;
                (void)blood_android_close(h);
                continue;
            }
            if (host->config != NULL) {
                AConfiguration_delete(host->config);
                host->config = NULL;
            }
            free(host->saved_state);
            host->saved_state = NULL;
            host->saved_state_len = 0;
            free(host->a11y_payload);
            host->a11y_payload = NULL;
            host->a11y_payload_len = 0;
            free(host->editor_value);
            host->editor_value = NULL;
            host->editor_value_len = 0;
            host->editor_valid = false;
            host->editor_dirty = false;
#ifdef BLOOD_ANDROID_VIEW
            blood_android_announce_close(&host->announcements);
#endif
            for (uint32_t id = 1; id <= ANDROID_IMAGE_SLOTS; id++) android_image_release(&host->images, id);
            free(host);
            return false;
        }
        if (host->configure_pending && !host->stopped && !host->destroyed &&
            !host->event_in_flight && !host->configure_in_flight &&
            !host->draining_retired && !host->trapped && host->window != NULL) {
            if (configure_replays >= BLOOD_ANDROID_MAX_CONFIGURE_REPLAYS) {
                __android_log_print(
                    ANDROID_LOG_WARN,
                    BLOOD_ANDROID_LOG_TAG,
                    "Deferring window configure after %u consecutive replays",
                    configure_replays);
                blood_android_post_frame(host);
                break;
            }
            configure_replays++;
            bool force = host->configure_force_resize;
            host->configure_pending = false;
            host->configure_force_resize = false;
            blood_android_configure_window_pinned(host, force);
            continue;
        }
        if (host->blur_pending && !blur_dispatched && !host->stopped && !host->destroyed &&
            !host->trapped && host->configured && !host->event_in_flight &&
            !host->configure_in_flight && !host->draining_retired &&
            host->retired_head == NULL && host->window != NULL) {
            blur_dispatched = true;
            host->blur_pending = false;
            (void)blood_android_dispatch_pinned(
                host, BLOOD_ANDROID_EV_BLUR, 0u, 0, 0, blood_android_mono_ns(), NULL, 0, true);
            continue;
        }
        if (keyboard_sync_replays < BLOOD_ANDROID_MAX_CONFIGURE_REPLAYS &&
            blood_android_pending_keyboard_action(host) != 0) {
            if (blood_android_sync_keyboard(host)) {
                keyboard_sync_replays++;
                continue;
            }
            // A rejected showSoftInput returns false so a plain unpin exits without replaying
            // or posting frames, but re-entrant teardown, configure, or blur work it triggered
            // must still drain before pin_depth drops.
            if (host->destroyed || host->retired_head != NULL ||
                host->configure_pending || (host->blur_pending && !blur_dispatched)) {
                continue;
            }
        }
        break;
    }
    bool pending_keyboard = keyboard_sync_replays >= BLOOD_ANDROID_MAX_CONFIGURE_REPLAYS &&
                            blood_android_pending_keyboard_action(host) != 0;
    if (!host->paused && !host->stopped && !host->destroyed && !host->trapped &&
        host->configured && host->window != NULL &&
        ((host->blur_pending && blur_dispatched) || pending_keyboard)) {
        blood_android_post_frame(host);
    }
    host->pin_depth = 0u;
    return true;
}

static void blood_android_vel_reset(BloodAndroidHost *host) {
    host->vel_count = 0u;
    host->vel_head = 0u;
}

static void blood_android_vel_add(BloodAndroidHost *host, uint64_t t_ns, float y_dp) {
    if (!isfinite(y_dp) || host == NULL) return;
    if (host->vel_count > 0u) {
        uint32_t last = (host->vel_head + host->vel_count - 1u) % BLOOD_ANDROID_VEL_SAMPLES;
        if (t_ns == host->vel_t_ns[last]) {
            host->vel_y_dp[last] = y_dp;
            return;
        }
        if (t_ns < host->vel_t_ns[last]) return;
    }
    uint32_t idx;
    if (host->vel_count < BLOOD_ANDROID_VEL_SAMPLES) {
        idx = (host->vel_head + host->vel_count) % BLOOD_ANDROID_VEL_SAMPLES;
        host->vel_count++;
    } else {
        idx = host->vel_head;
        host->vel_head = (host->vel_head + 1u) % BLOOD_ANDROID_VEL_SAMPLES;
    }
    host->vel_t_ns[idx] = t_ns;
    host->vel_y_dp[idx] = y_dp;
}

// Least-squares vertical velocity over the last 100 ms, including the lift sample.
static float blood_android_vel_estimate(BloodAndroidHost *host, uint64_t now_ns, float y_now) {
    if (host == NULL || host->vel_count == 0u) return 0.0f;
    uint64_t ts[BLOOD_ANDROID_VEL_SAMPLES + 1u];
    float ys[BLOOD_ANDROID_VEL_SAMPLES + 1u];
    uint32_t n = 0u;
    uint64_t cutoff = now_ns > BLOOD_ANDROID_VEL_WINDOW_NS ? now_ns - BLOOD_ANDROID_VEL_WINDOW_NS : 0uLL;
    for (uint32_t i = 0u; i < host->vel_count; i++) {
        uint32_t idx = (host->vel_head + i) % BLOOD_ANDROID_VEL_SAMPLES;
        if (host->vel_t_ns[idx] >= cutoff) {
            ts[n] = host->vel_t_ns[idx];
            ys[n] = host->vel_y_dp[idx];
            n++;
        }
    }
    if (n == 0u || now_ns > ts[n - 1u]) {
        if (n < BLOOD_ANDROID_VEL_SAMPLES + 1u) {
            ts[n] = now_ns;
            ys[n] = y_now;
            n++;
        }
    } else if (now_ns == ts[n - 1u]) {
        ys[n - 1u] = y_now;
    }
    if (n < 2u || ts[n - 1u] <= ts[0u] ||
        ts[n - 1u] - ts[0u] < BLOOD_ANDROID_VEL_MIN_SPAN_NS) {
        return 0.0f;
    }
    double sx = 0.0, sy = 0.0, sxx = 0.0, sxy = 0.0;
    uint64_t t0 = ts[0u];
    for (uint32_t i = 0u; i < n; i++) {
        double t = (double)(ts[i] - t0) / 1000000000.0;
        double y = (double)ys[i];
        sx += t;
        sy += y;
        sxx += t * t;
        sxy += t * y;
    }
    double denom = (double)n * sxx - sx * sx;
    if (!isfinite(denom) || fabs(denom) < 1e-12) return 0.0f;
    double slope = (((double)n * sxy) - sx * sy) / denom;
    if (!isfinite(slope)) return 0.0f;
    if (slope > (double)BLOOD_ANDROID_FLING_MAX_VELOCITY_DP_S) slope = (double)BLOOD_ANDROID_FLING_MAX_VELOCITY_DP_S;
    if (slope < -(double)BLOOD_ANDROID_FLING_MAX_VELOCITY_DP_S) slope = -(double)BLOOD_ANDROID_FLING_MAX_VELOCITY_DP_S;
    return (float)slope;
}

static bool g_od_spline_ready = false;
static float g_od_spline_position[101];

static void blood_android_od_spline_init(void) {
    if (g_od_spline_ready) return;
    const float INFLEXION = 0.35f;
    const float START_TENSION = 0.5f;
    const float END_TENSION = 1.0f;
    const float P1 = START_TENSION * INFLEXION;
    const float P2 = 1.0f - END_TENSION * (1.0f - INFLEXION);
    const int NB_SAMPLES = 100;
    float x_min = 0.0f;
    for (int i = 0; i < NB_SAMPLES; i++) {
        const float alpha = (float)i / NB_SAMPLES;
        float x_max = 1.0f;
        float x = 0.0f, coef = 0.0f;
        while (true) {
            x = x_min + (x_max - x_min) / 2.0f;
            coef = 3.0f * x * (1.0f - x);
            float tx = coef * ((1.0f - x) * P1 + x * P2) + x * x * x;
            if (fabsf(tx - alpha) < 1E-5f) break;
            if (tx > alpha) x_max = x;
            else x_min = x;
        }
        g_od_spline_position[i] = coef * ((1.0f - x) * START_TENSION + x) + x * x * x;
    }
    g_od_spline_position[NB_SAMPLES] = 1.0f;
    g_od_spline_ready = true;
}

static void blood_android_fling_clear(BloodAndroidHost *host) {
    host->fling_active = false;
    host->fling_start_ns = 0uLL;
    host->fling_duration_ns = 0uLL;
    host->fling_distance_dp = 0.0;
    host->fling_sent_fixed16 = 0;
}

// Android OverScroller / SplineOverScroller fling: the same spline and friction RecyclerView uses.
static void blood_android_fling_start(BloodAndroidHost *host, float velocity_dp_s, uint64_t now_ns) {
    if (host == NULL || !isfinite(velocity_dp_s) ||
        fabsf(velocity_dp_s) < BLOOD_ANDROID_FLING_MIN_VELOCITY_DP_S) {
        if (host != NULL) blood_android_fling_clear(host);
        return;
    }
    if (velocity_dp_s > BLOOD_ANDROID_FLING_MAX_VELOCITY_DP_S) velocity_dp_s = BLOOD_ANDROID_FLING_MAX_VELOCITY_DP_S;
    if (velocity_dp_s < -BLOOD_ANDROID_FLING_MAX_VELOCITY_DP_S) velocity_dp_s = -BLOOD_ANDROID_FLING_MAX_VELOCITY_DP_S;
    blood_android_od_spline_init();
    const double DECELERATION_RATE = log(0.78) / log(0.9);
    const double INFLEXION = 0.35;
    const double friction = 0.015;
    // Physical coefficient in dp/s^2 (density cancels, as in ViewConfiguration/OverScroller).
    const double physical = 9.80665 * 39.37 * 160.0 * 0.84;
    double l = log(INFLEXION * fabs((double)velocity_dp_s) / (friction * physical));
    double decel_minus_one = DECELERATION_RATE - 1.0;
    double duration_ms = 1000.0 * exp(l / decel_minus_one);
    double distance_dp = friction * physical * exp(DECELERATION_RATE / decel_minus_one * l);
    if (!isfinite(duration_ms) || duration_ms < 1.0) duration_ms = 1.0;
    if (!isfinite(distance_dp)) distance_dp = 0.0;
    host->fling_active = true;
    host->fling_start_ns = now_ns;
    host->fling_duration_ns = (uint64_t)(duration_ms * 1000000.0);
    host->fling_distance_dp = velocity_dp_s < 0.0f ? -distance_dp : distance_dp;
    host->fling_sent_fixed16 = 0;
}

static int32_t blood_android_fling_step(BloodAndroidHost *host, uint64_t now_ns) {
    if (host == NULL || !host->fling_active) return 0;
    uint64_t elapsed_ns = now_ns > host->fling_start_ns ? now_ns - host->fling_start_ns : 0uLL;
    double pos_dp = 0.0;
    if (host->fling_duration_ns == 0uLL || elapsed_ns >= host->fling_duration_ns) {
        pos_dp = host->fling_distance_dp;
        host->fling_active = false;
    } else {
        float t = (float)elapsed_ns / (float)host->fling_duration_ns;
        int index = (int)(100.0f * t);
        float coef = 1.0f;
        if (index < 100) {
            float t_inf = (float)index / 100.0f;
            float t_sup = (float)(index + 1) / 100.0f;
            float d_inf = g_od_spline_position[index];
            float d_sup = g_od_spline_position[index + 1];
            float vel_coef = (d_sup - d_inf) / (t_sup - t_inf);
            coef = d_inf + (t - t_inf) * vel_coef;
        }
        pos_dp = host->fling_distance_dp * (double)coef;
    }
    int64_t target = llround(pos_dp * 16.0);
    int64_t delta = target - host->fling_sent_fixed16;
    host->fling_sent_fixed16 = target;
    if (delta > INT32_MAX) delta = INT32_MAX;
    if (delta < INT32_MIN) delta = INT32_MIN;
    return (int32_t)delta;
}

static void blood_android_reset_pointer(BloodAndroidHost *host) {
    host->active_pointer_id = -1;
    host->dragging = false;
    host->grabbed = false;
    host->sliding = false;
    blood_android_fling_clear(host);
    blood_android_vel_reset(host);
}

// Returns +1 to call showSoftInput, -1 to call hideSoftInput, or 0 for no-op.
// Defers showing until focused, resumed, and not user-dismissed; re-shows when
// keyboard_retry_show is set; always permits hide while keyboard_open is true.
// A rejected show attempt suppresses further shows through keyboard_show_rejected until it
// is cleared by focus gain, resume, an explicit tap, a wants_keyboard false-to-true
// transition, or a surface reset/replacement.
static inline int blood_android_keyboard_action(
    bool wants_keyboard,
    bool keyboard_open,
    bool keyboard_dismissed,
    bool keyboard_retry_show,
    bool keyboard_show_rejected,
    bool window_focused,
    bool paused,
    bool stopped) {
    if (wants_keyboard) {
        if (window_focused && !paused && !stopped && !keyboard_dismissed &&
            !keyboard_show_rejected && (!keyboard_open || keyboard_retry_show)) {
            return 1;
        }
        return 0;
    }
    return keyboard_open ? -1 : 0;
}

static inline bool blood_android_can_sync_keyboard(const BloodAndroidHost *host) {
    return !host->event_in_flight && !host->configure_in_flight &&
           !host->draining_retired && !host->configure_pending &&
           !host->blur_pending && host->retired_head == NULL &&
           !host->keyboard_sync_in_flight;
}

static inline void blood_android_bump_keyboard_show_seq(BloodAndroidHost *host) {
    host->keyboard_show_rejected = false;
    host->keyboard_show_seq++;
}

static void blood_android_reset_surface_keyboard(BloodAndroidHost *host) {
    host->wants_keyboard = false;
    host->keyboard_shown_in_tap = false;
    host->keyboard_retry_show = host->keyboard_open;
    host->keyboard_reset_seq++;
    blood_android_bump_keyboard_show_seq(host);
}

static void blood_android_note_back_dismiss(BloodAndroidHost *host) {
    if (host->window_focused && host->configured &&
        !host->paused && !host->stopped && !host->trapped &&
        host->keyboard_open) {
        host->keyboard_open = false;
        host->keyboard_retry_show = false;
        blood_android_bump_keyboard_show_seq(host);
        host->keyboard_dismissed = host->wants_keyboard;
        host->keyboard_shown_in_tap = false;
        host->keyboard_dismiss_seq++;
    }
}

static int blood_android_pending_keyboard_action(const BloodAndroidHost *host) {
    if (host == NULL || host->destroyed || host->trapped || host->activity == NULL) return 0;
    if (!host->configured || host->window == NULL) return 0;
    if (!blood_android_can_sync_keyboard(host)) return 0;
    return blood_android_keyboard_action(
        host->wants_keyboard,
        host->keyboard_open,
        host->keyboard_dismissed,
        host->keyboard_retry_show,
        host->keyboard_show_rejected,
        host->window_focused,
        host->paused,
        host->stopped);
}

static bool blood_android_jni_clear_exception(JNIEnv *env) {
    if (!(*env)->ExceptionCheck(env)) return false;
    (*env)->ExceptionClear(env);
    return true;
}

static void blood_android_jni_delete_local(JNIEnv *env, jobject object) {
    if (object != NULL) (*env)->DeleteLocalRef(env, object);
}

static jmethodID blood_android_jni_method(
    JNIEnv *env, jobject object, const char *name, const char *signature) {
    jclass clazz = (*env)->GetObjectClass(env, object);
    if (blood_android_jni_clear_exception(env) || clazz == NULL) {
        blood_android_jni_delete_local(env, clazz);
        return NULL;
    }
    jmethodID method = (*env)->GetMethodID(env, clazz, name, signature);
    bool failed = blood_android_jni_clear_exception(env) || method == NULL;
    blood_android_jni_delete_local(env, clazz);
    return failed ? NULL : method;
}

static JNIEnv *blood_android_jni_env(ANativeActivity *activity, bool *attached) {
    *attached = false;
    if (activity->env != NULL) return activity->env;
    JavaVM *vm = activity->vm;
    if (vm == NULL) return NULL;
    void *raw = NULL;
    jint rc = (*vm)->GetEnv(vm, &raw, JNI_VERSION_1_6);
    if (rc == JNI_OK) return (JNIEnv *)raw;
    if (rc != JNI_EDETACHED) return NULL;
    JNIEnv *env = NULL;
    if ((*vm)->AttachCurrentThread(vm, &env, NULL) != JNI_OK) return NULL;
    if (env == NULL) {
        (void)(*vm)->DetachCurrentThread(vm);
        return NULL;
    }
    *attached = true;
    return env;
}

static BloodAndroidHost *blood_android_host_for_handle(uint64_t handle) {
    if (handle == 0uLL) return NULL;
    BloodAndroidHost *found = NULL;
    pthread_mutex_lock(&g_slot_mu);
    for (uint32_t i = 0u; i < UI_MAX_WINDOWS; i++) {
        BloodAndroidHost *host = g_host_slots[i].host;
        if (host != NULL && g_host_slots[i].gen != 0u && host->handle == handle) {
            found = host;
            break;
        }
    }
    pthread_mutex_unlock(&g_slot_mu);
    return found;
}

static bool blood_android_jni_a11y_apply(ANativeActivity *activity, const uint8_t *payload, size_t len) {
    if (activity == NULL || activity->clazz == NULL || payload == NULL || len > (16u << 20)) return false;
    bool attached = false;
    JNIEnv *env = blood_android_jni_env(activity, &attached);
    if (env == NULL) return false;
    bool ok = false;
    jbyteArray arr = (*env)->NewByteArray(env, (jsize)len);
    if (arr != NULL) {
        (*env)->SetByteArrayRegion(env, arr, 0, (jsize)len, (const jbyte *)payload);
        if (!blood_android_jni_clear_exception(env)) {
            jmethodID mid = blood_android_jni_method(env, activity->clazz, "rpApplyA11yNodes", "([B)V");
            if (mid != NULL) {
                (*env)->CallVoidMethod(env, activity->clazz, mid, arr);
                ok = !blood_android_jni_clear_exception(env);
            }
        }
        (*env)->DeleteLocalRef(env, arr);
    }
    if (attached && activity->vm != NULL) (*activity->vm)->DetachCurrentThread(activity->vm);
    return ok;
}

static bool blood_android_jni_editor_state(
    BloodAndroidHost *h, uint64_t field_id, const uint8_t *value, size_t len,
    int32_t sel_start, int32_t sel_end) {
    if (h == NULL || h->activity == NULL || h->activity->clazz == NULL ||
        (len > 0u && value == NULL) || len > (16u << 20)) {
        return false;
    }
    ANativeActivity *activity = h->activity;
    bool attached = false;
    JNIEnv *env = blood_android_jni_env(activity, &attached);
    if (env == NULL) return false;
    bool ok = false;
    jbyteArray arr = (*env)->NewByteArray(env, (jsize)len);
    if (arr != NULL) {
        if (len > 0u) (*env)->SetByteArrayRegion(env, arr, 0, (jsize)len, (const jbyte *)value);
        if (!blood_android_jni_clear_exception(env)) {
            jmethodID mid = blood_android_jni_method(
                env, activity->clazz, "rpSetEditorState", "(J[BII)V");
            if (mid != NULL) {
                (*env)->CallVoidMethod(env, activity->clazz, mid,
                    (jlong)field_id, arr, (jint)sel_start, (jint)sel_end);
                ok = !blood_android_jni_clear_exception(env);
            }
        }
        (*env)->DeleteLocalRef(env, arr);
    }
    if (attached && activity->vm != NULL) (*activity->vm)->DetachCurrentThread(activity->vm);
    return ok;
}

static bool blood_android_jni_a11y_announce(ANativeActivity *activity, const uint8_t *text, size_t len) {
    if (activity == NULL || activity->clazz == NULL || text == NULL || len == 0u || len > 65536u) return false;
    bool attached = false;
    JNIEnv *env = blood_android_jni_env(activity, &attached);
    if (env == NULL) return false;
    bool ok = false;
    jbyteArray arr = (*env)->NewByteArray(env, (jsize)len);
    if (arr != NULL) {
        (*env)->SetByteArrayRegion(env, arr, 0, (jsize)len, (const jbyte *)text);
        if (!blood_android_jni_clear_exception(env)) {
            jmethodID mid = blood_android_jni_method(env, activity->clazz, "rpA11yAnnounceRaw", "([B)V");
            if (mid != NULL) {
                (*env)->CallVoidMethod(env, activity->clazz, mid, arr);
                ok = !blood_android_jni_clear_exception(env);
            }
        }
        (*env)->DeleteLocalRef(env, arr);
    }
    if (attached && activity->vm != NULL) (*activity->vm)->DetachCurrentThread(activity->vm);
    return ok;
}

static jboolean blood_android_jni_a11y_action(JNIEnv *env, jobject thiz, jlong node_id, jint action) {
    BloodAndroidHost *host = NULL;
    pthread_mutex_lock(&g_slot_mu);
    for (uint32_t i = 0u; i < UI_MAX_WINDOWS; i++) {
        BloodAndroidHost *h = g_host_slots[i].host;
        if (h != NULL && g_host_slots[i].gen != 0u && h->activity != NULL && h->activity->clazz != NULL &&
            (*env)->IsSameObject(env, h->activity->clazz, thiz)) {
            host = h;
            break;
        }
    }
    pthread_mutex_unlock(&g_slot_mu);
    if (host == NULL) return JNI_FALSE;
    blood_android_pin(host);
    bool dispatched = false;
    if (!host->destroyed && !host->stopped && !host->trapped && host->configured && host->window != NULL &&
        host->handle != 0uLL && !host->event_in_flight && !host->configure_in_flight && !host->draining_retired) {
        uint64_t id = (uint64_t)node_id;
        int32_t lo = (int32_t)(uint32_t)(id & 0xffffffffu);
        int32_t hi = (int32_t)(uint32_t)(id >> 32);
        dispatched = blood_android_dispatch_pinned(
            host, BLOOD_ANDROID_EV_A11Y_ACTION, (uint32_t)action, lo, hi,
            blood_android_mono_ns(), NULL, 0, false);
    }
    (void)blood_android_unpin(host);
    return dispatched ? JNI_TRUE : JNI_FALSE;
}

static bool blood_android_read_reduce_motion(BloodAndroidHost *host) {
    if (host == NULL || host->activity == NULL || host->activity->clazz == NULL) return false;
    bool attached = false;
    JNIEnv *env = blood_android_jni_env(host->activity, &attached);
    if (env == NULL) return false;
    bool reduced = false;
    jmethodID method = blood_android_jni_method(env, host->activity->clazz, "rpReduceMotion", "()Z");
    if (method != NULL) {
        jboolean enabled = (*env)->CallBooleanMethod(env, host->activity->clazz, method);
        if (!blood_android_jni_clear_exception(env)) reduced = (enabled == JNI_TRUE);
    }
    if (attached) (void)(*host->activity->vm)->DetachCurrentThread(host->activity->vm);
    return reduced;
}

// NativeActivity's content view is not the input method's served view. Request the IME
// on the window DecorView instead, and use its window token when hiding.
static bool blood_android_jni_keyboard(ANativeActivity *activity, JNIEnv *env, bool show) {
    bool ok = false;
    jmethodID toggle = blood_android_jni_method(
        env, activity->clazz, show ? "rpShowTextInput" : "rpHideTextInput", "()Z");
    if (toggle != NULL) {
        jboolean handled = (*env)->CallBooleanMethod(env, activity->clazz, toggle);
        if (!blood_android_jni_clear_exception(env)) return handled == JNI_TRUE;
    }
    jobject imm = NULL;
    jobject window = NULL;
    jobject decor = NULL;
    jobject token = NULL;
    jstring service = NULL;
    jmethodID method = blood_android_jni_method(
        env, activity->clazz, "getSystemService", "(Ljava/lang/String;)Ljava/lang/Object;");
    if (method == NULL) goto done;
    service = (*env)->NewStringUTF(env, "input_method");
    if (blood_android_jni_clear_exception(env) || service == NULL) goto done;
    imm = (*env)->CallObjectMethod(env, activity->clazz, method, service);
    if (blood_android_jni_clear_exception(env) || imm == NULL) goto done;

    method = blood_android_jni_method(
        env, activity->clazz, "getWindow", "()Landroid/view/Window;");
    if (method == NULL) goto done;
    window = (*env)->CallObjectMethod(env, activity->clazz, method);
    if (blood_android_jni_clear_exception(env) || window == NULL) goto done;
    method = blood_android_jni_method(env, window, "getDecorView", "()Landroid/view/View;");
    if (method == NULL) goto done;
    decor = (*env)->CallObjectMethod(env, window, method);
    if (blood_android_jni_clear_exception(env) || decor == NULL) goto done;

    if (show) {
        method = blood_android_jni_method(
            env, imm, "showSoftInput", "(Landroid/view/View;I)Z");
        if (method == NULL) goto done;
        jboolean shown = (*env)->CallBooleanMethod(env, imm, method, decor, (jint)0);
        if (blood_android_jni_clear_exception(env)) goto done;
        ok = shown == JNI_TRUE;
    } else {
        method = blood_android_jni_method(
            env, decor, "getWindowToken", "()Landroid/os/IBinder;");
        if (method == NULL) goto done;
        token = (*env)->CallObjectMethod(env, decor, method);
        if (blood_android_jni_clear_exception(env) || token == NULL) goto done;
        method = blood_android_jni_method(
            env, imm, "hideSoftInputFromWindow", "(Landroid/os/IBinder;I)Z");
        if (method == NULL) goto done;
        jboolean hidden = (*env)->CallBooleanMethod(env, imm, method, token, (jint)0);
        if (blood_android_jni_clear_exception(env)) goto done;
        ok = hidden == JNI_TRUE;
    }

done:
    blood_android_jni_delete_local(env, token);
    blood_android_jni_delete_local(env, decor);
    blood_android_jni_delete_local(env, window);
    blood_android_jni_delete_local(env, imm);
    blood_android_jni_delete_local(env, service);
    return ok;
}

// Caller must hold a pin on `host`. Returns true if hide ran, show succeeded, or a re-entrant
// keyboard lifecycle/trigger transition occurred during the call (`keyboard_show_seq` changed),
// or false if nothing ran or a show request was rejected with no newer transition.
static bool blood_android_sync_keyboard(BloodAndroidHost *host) {
    int act = blood_android_pending_keyboard_action(host);
    if (act == 0) return false;
    host->keyboard_retry_show = false;
    uint64_t show_seq = host->keyboard_show_seq;
    uint64_t wgen = host->window_gen;
    uint64_t reset_seq = host->keyboard_reset_seq;
    if (act > 0) {
        host->keyboard_shown_in_tap = true;
    }
    ANativeActivity *activity = host->activity;
    host->keyboard_sync_in_flight = true;
    bool attached = false;
    JNIEnv *env = activity->clazz != NULL ? blood_android_jni_env(activity, &attached) : NULL;
    bool shown = true;
    if (env != NULL) {
        shown = blood_android_jni_keyboard(activity, env, act > 0);
        if (attached) (void)(*activity->vm)->DetachCurrentThread(activity->vm);
    } else if (act > 0) {
        __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
            "ime show fallback reason=jni-env-unavailable");
        ANativeActivity_showSoftInput(activity, ANATIVEACTIVITY_SHOW_SOFT_INPUT_IMPLICIT);
    } else {
        __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
            "ime hide fallback reason=jni-env-unavailable");
        ANativeActivity_hideSoftInput(activity, ANATIVEACTIVITY_HIDE_SOFT_INPUT_IMPLICIT_ONLY);
    }
    bool seq_changed = host->keyboard_show_seq != show_seq;
    if (act > 0 && !shown) {
        __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
            "ime sync show rejected focused=%d wants=%d dismissed=%d",
            host->window_focused ? 1 : 0, host->wants_keyboard ? 1 : 0, host->keyboard_dismissed ? 1 : 0);
    } else if (act < 0 && !shown) {
        __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
            "ime sync hide failed focused=%d wants=%d",
            host->window_focused ? 1 : 0, host->wants_keyboard ? 1 : 0);
    }
    if (act < 0) {
        host->keyboard_open = false;
    } else if (shown) {
        if (!seq_changed) {
            host->keyboard_open = true;
        } else if (!host->paused && !host->stopped && !host->destroyed &&
                   !host->trapped && !host->keyboard_dismissed) {
            // Keep keyboard_open with keyboard_retry_show across a mid-call surface
            // replacement or focus/pause-resume reset so a replacement or resumed surface
            // re-shows when it still wants the keyboard (and still hides if it drops
            // wants_keyboard). The !trapped guard prevents a stale success from
            // restoring keyboard_open on a trapped host.
            host->keyboard_open = true;
            if ((host->window_gen != wgen || host->keyboard_reset_seq != reset_seq) &&
                (host->window_focused || host->window_gen != wgen)) {
                host->keyboard_retry_show = true;
            }
        }
    } else {
        host->keyboard_open = false;
        if (!seq_changed) {
            // A rejected showSoftInput must not spin: setting keyboard_retry_show would make
            // blood_android_unpin replay synchronously up to the configure replay cap and post
            // AChoreographer frames on every vsync. Latch keyboard_show_rejected instead and
            // return false so unpin drops the pin with no replay or frame. Guarding on
            // !seq_changed and live pending-action state avoids dropping re-entrant ABA
            // transitions (focus 0->1, pause->resume, wants 1->0->1, tap) or latching after
            // teardown, dismissal, or deconfiguration.
            host->keyboard_show_rejected =
                host->wants_keyboard && host->window_focused &&
                !host->paused && !host->stopped && !host->destroyed &&
                host->configured && host->window != NULL && !host->trapped &&
                !host->keyboard_dismissed;
        }
    }
    host->keyboard_sync_in_flight = false;
    return act < 0 || shown || seq_changed;
}

// Caller must hold a pin on `host`. Returns true if `host` is not destroyed after
// dispatch or skip, and false if `host` is NULL or was marked destroyed during dispatch.
static bool blood_android_is_input_kind(uint32_t kind) {
    return kind == BLOOD_ANDROID_EV_KEY || kind == BLOOD_ANDROID_EV_KEY_UP ||
        kind == BLOOD_ANDROID_EV_TEXT || kind == BLOOD_ANDROID_EV_SELECT;
}

static void blood_android_log_input_dropped(const char *reason, uint32_t kind, int32_t a) {
    __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
        "native input dropped reason=%s kind=%u a=%d", reason, (unsigned)kind, a);
}

static bool blood_android_dispatch_pinned(
    BloodAndroidHost *host,
    uint32_t kind,
    uint32_t mods,
    int32_t a,
    int32_t b,
    uint64_t now_ns,
    const uint8_t *text,
    size_t text_len,
    bool allow_paused) {
    if (host == NULL || host->destroyed) {
        if (host != NULL && blood_android_is_input_kind(kind)) {
            blood_android_log_input_dropped("destroyed", kind, a);
        }
        return false;
    }
    pthread_t self = pthread_self();
    if (host->stopped || host->trapped || !host->configured ||
        (host->paused && !allow_paused) || host->window == NULL ||
        host->handle == 0uLL || host->event_in_flight ||
        host->configure_in_flight || host->draining_retired ||
        pthread_equal(host->ui_thread, self) == 0) {
        if (blood_android_is_input_kind(kind)) {
            const char *reason = host->stopped ? "stopped" :
                host->trapped ? "trapped" :
                !host->configured ? "unconfigured" :
                (host->paused && !allow_paused) ? "paused" :
                host->window == NULL ? "no-window" :
                host->handle == 0uLL ? "no-handle" :
                host->event_in_flight ? "event-in-flight" :
                host->configure_in_flight ? "configure-in-flight" :
                host->draining_retired ? "draining-retired" : "wrong-thread";
            blood_android_log_input_dropped(reason, kind, a);
        }
        return true;
    }
    uint64_t handle = host->handle;
    uint64_t wgen = host->window_gen;
    uint32_t slot = 0u;
    if (!blood_android_borrow_insert(handle, host, self, &slot)) {
        return true;
    }
    if (now_ns < host->last_now_ns) {
        now_ns = host->last_now_ns;
    }
    host->last_now_ns = now_ns;
    uint64_t tap_dismiss_seq = host->tap_keyboard_dismiss_seq;
    bool tap_was_sliding = host->tap_was_sliding;
    host->tap_was_sliding = false;
    host->event_in_flight = true;
    uint32_t req = blood_android_event(handle, kind, mods, a, b, now_ns, host->reduce_motion, text, text_len);
    blood_android_borrow_remove(slot, handle, host);
    host->event_in_flight = false;

    if (host->destroyed) {
        return false;
    }

    if (blood_last_trap_code() != 0) {
        const char *msg = blood_last_trap_msg();
        __android_log_print(
            ANDROID_LOG_ERROR,
            BLOOD_ANDROID_LOG_TAG,
            "Blood frame failed: %s",
            msg != NULL ? msg : "");
        host->trapped = true;
        host->wants_frame = false;
        host->retry = false;
        host->grabbed = false;
        host->sliding = false;
        host->configure_pending = false;
        host->configure_force_resize = false;
        host->blur_pending = false;
        host->wants_keyboard = false;
        host->keyboard_open = false;
        host->keyboard_dismissed = false;
        host->keyboard_shown_in_tap = false;
        host->keyboard_retry_show = false;
        blood_android_bump_keyboard_show_seq(host);
        return true;
    }

    if (kind == BLOOD_ANDROID_EV_KEY) {
        host->key_handled = (req & BLOOD_ANDROID_REQ_HANDLED) != 0u;
    }

    if (host->stopped || !host->configured ||
        host->window == NULL || host->window_gen != wgen) {
        host->wants_frame = false;
        host->retry = false;
        host->grabbed = false;
        host->sliding = false;
        return true;
    }

    if (kind == BLOOD_ANDROID_EV_DOWN && host->active_pointer_id >= 0) {
        host->grabbed = (req & BLOOD_ANDROID_REQ_DRAGGING) != 0u;
        if (!host->grabbed) {
            host->sliding = false;
        }
    } else if (kind == BLOOD_ANDROID_EV_BLUR || kind == BLOOD_ANDROID_EV_UP ||
               kind == BLOOD_ANDROID_EV_RESIZE || kind == BLOOD_ANDROID_EV_SCROLL ||
               host->active_pointer_id < 0) {
        host->grabbed = false;
        host->sliding = false;
    }

    bool new_wants_keyboard = (req & BLOOD_ANDROID_REQ_WANTS_KEYBOARD) != 0u;
    host->wants_keyboard = new_wants_keyboard;
    if (!new_wants_keyboard) {
        host->keyboard_dismissed = false;
        blood_android_bump_keyboard_show_seq(host);
        if (!host->keyboard_open) {
            host->keyboard_retry_show = false;
        }
    } else if (kind == BLOOD_ANDROID_EV_UP && host->window_focused &&
               !host->paused && !host->stopped && !host->keyboard_shown_in_tap &&
               !tap_was_sliding && host->keyboard_dismiss_seq == tap_dismiss_seq) {
        // Explicit non-drag, non-slide tap while an editor still wants the keyboard retries
        // showSoftInput so Back (or API 33+ predictive back / IME collapse buttons
        // that never deliver AKEYCODE_BACK) cannot permanently latch it shut.
        // Keep keyboard_open intact until sync runs so a deferred/re-entrant
        // blur, resize, or Back dismiss still observes it.
        host->keyboard_dismissed = false;
        host->keyboard_retry_show = true;
        blood_android_bump_keyboard_show_seq(host);
    }
    if (kind == BLOOD_ANDROID_EV_UP) {
        host->keyboard_shown_in_tap = false;
    }

    if (host->paused) {
        host->wants_frame = false;
        host->retry = false;
        (void)blood_android_sync_keyboard(host);
        return !host->destroyed;
    }

    host->wants_frame = host->retry || ((req & BLOOD_ANDROID_REQ_WANTS_FRAME) != 0u);
    if (host->wants_frame && !host->frame_posted) {
        blood_android_schedule_frame(host);
        if (host->destroyed || host->stopped ||
            !host->configured || host->window_gen != wgen) {
            return !host->destroyed;
        }
        if (host->paused) {
            host->wants_frame = false;
            host->retry = false;
        }
    }

    (void)blood_android_sync_keyboard(host);
    // BLOOD_ANDROID_REQ_SNAPSHOT is fulfilled synchronously in onSaveInstanceState.
    return !host->destroyed;
}

static void blood_android_on_frame_ns(int64_t frame_time_ns, void *data) {
    BloodAndroidHost *host = blood_android_host_from_token((uint64_t)(uintptr_t)data);
    if (host == NULL) return;
    blood_android_pin(host);
    host->frame_posted = false;
    if (!host->configure_in_flight && !host->draining_retired && !host->trapped &&
        !host->event_in_flight && host->retired_head == NULL) {
        if (host->configure_pending && !host->stopped && !host->destroyed &&
            host->window != NULL && host->retired_head == NULL) {
            bool force = host->configure_force_resize;
            host->configure_pending = false;
            host->configure_force_resize = false;
            blood_android_configure_window_pinned(host, force);
        }
        bool ready = !host->paused && !host->stopped && !host->destroyed && !host->trapped &&
            host->configured && host->window != NULL && host->handle != 0uLL &&
            !host->event_in_flight && !host->configure_in_flight && !host->draining_retired;
        if (ready && host->fling_active) {
            uint64_t now_ns = blood_android_event_ns(frame_time_ns);
            int32_t dy = blood_android_fling_step(host, now_ns);
            if (dy != 0) {
                if (!blood_android_dispatch_pinned(
                        host, BLOOD_ANDROID_EV_SCROLL, BLOOD_ANDROID_EV_SCROLL_TOUCH, 0, dy, now_ns, NULL, 0, false)) {
                    (void)blood_android_unpin(host);
                    return;
                }
            }
            if (host->fling_active && !host->frame_posted && !host->paused && !host->stopped &&
                !host->destroyed && !host->trapped && host->configured && host->window != NULL) {
                blood_android_post_frame(host);
            }
        }
        if (ready && host->wants_frame) {
            bool retry = host->retry;
            host->retry = false;
            uint32_t kind = retry ? BLOOD_ANDROID_EV_RESIZE : BLOOD_ANDROID_EV_TICK;
            int32_t w = blood_android_fixed16_px((float)host->width_px, host->scale);
            int32_t h = blood_android_fixed16_px((float)host->height_px, host->scale);
            (void)blood_android_dispatch_pinned(
                host, kind, 0u, w, h, blood_android_event_ns(frame_time_ns), NULL, 0, false);
        }
    }
    (void)blood_android_unpin(host);
}

static void blood_android_configure_window_pinned(BloodAndroidHost *host, bool force_resize) {
    if (host == NULL) return;
    if (host->destroyed || host->window == NULL) {
        host->configured = false;
        host->wants_frame = false;
        host->retry = false;
        return;
    }
    if (host->trapped) {
        return;
    }
    if (host->stopped) {
        host->configure_pending = true;
        if (force_resize) host->configure_force_resize = true;
        return;
    }
    if (host->event_in_flight || host->configure_in_flight || host->draining_retired ||
        host->retired_head != NULL) {
        host->configure_pending = true;
        if (force_resize) host->configure_force_resize = true;
        return;
    }
    host->configure_in_flight = true;

    ANativeWindow *win = host->window;
    uint64_t wgen = host->window_gen;
    ANativeWindow_acquire(win);
    int32_t w_i = ANativeWindow_getWidth(win);
    int32_t h_i = ANativeWindow_getHeight(win);
    if (host->destroyed || host->window_gen != wgen || host->window != win) {
        goto done;
    }
    if (host->trapped) {
        host->configured = false;
        host->wants_frame = false;
        host->retry = false;
        host->configure_pending = false;
        host->configure_force_resize = false;
        goto done;
    }
    if (host->stopped) {
        host->configure_pending = true;
        if (force_resize) host->configure_force_resize = true;
        goto done;
    }
    if (w_i <= 0 || h_i <= 0) {
        host->configured = false;
        host->wants_frame = false;
        host->retry = false;
        goto done;
    }

    uint32_t w_px = (uint32_t)w_i;
    uint32_t h_px = (uint32_t)h_i;
    float scale = blood_android_read_scale(host->config);

    if (host->handle == 0uLL) {
        uint8_t *ss = host->saved_state;
        size_t ss_len = host->saved_state_len;
        host->saved_state = NULL;
        host->saved_state_len = 0;
        uint64_t h = blood_android_open(ss, ss_len);
        if (host->destroyed) {
            free(ss);
            if (h != 0uLL) {
                (void)blood_android_close(h);
            }
            goto done;
        }
        if (h == 0uLL || blood_last_trap_code() != 0) {
            const char *msg = blood_last_trap_msg();
            __android_log_print(
                ANDROID_LOG_ERROR,
                BLOOD_ANDROID_LOG_TAG,
                "Cannot open Blood surface: %s",
                msg != NULL ? msg : "");
            if (h != 0uLL) {
                (void)blood_android_close(h);
            }
            if (host->saved_state == NULL && ss != NULL) {
                host->saved_state = ss;
                host->saved_state_len = ss_len;
            } else {
                free(ss);
            }
            host->trapped = true;
            host->configured = false;
            host->wants_frame = false;
            host->retry = false;
            host->configure_pending = false;
            host->configure_force_resize = false;
            goto done;
        }
        free(ss);
        if (host->handle == 0uLL) {
            host->handle = h;
        } else {
            (void)blood_android_close(h);
        }
        if (host->trapped) {
            host->configured = false;
            host->wants_frame = false;
            host->retry = false;
            host->configure_pending = false;
            host->configure_force_resize = false;
            goto done;
        }
        if (host->window_gen != wgen || host->window != win) {
            if (host->window != NULL) {
                host->configure_pending = true;
                host->configure_force_resize = true;
            }
            goto done;
        }
        if (host->stopped) {
            host->configure_pending = true;
            if (force_resize) host->configure_force_resize = true;
            goto done;
        }
    }

    BloodAndroidRendererOps ops;
    bool has_ops = blood_android_copy_renderer_ops(&ops) && ops.create != NULL;

    if (has_ops && host->renderer == NULL) {
        BloodAndroidRetiredNode *node = (BloodAndroidRetiredNode *)calloc(1, sizeof(*node));
        if (node == NULL) {
            __android_log_print(
                ANDROID_LOG_ERROR,
                BLOOD_ANDROID_LOG_TAG,
                "Out of memory allocating Android renderer retirement node");
            host->configured = false;
            host->wants_frame = false;
            host->retry = false;
            goto done;
        }
        BloodAndroidRenderer *r = ops.create(win, w_px, h_px, scale);
        if (host->destroyed || host->trapped || host->window_gen != wgen || host->window != win ||
            host->renderer != NULL) {
            if (r != NULL) {
                ANativeWindow_acquire(win);
                node->renderer = r;
                node->window = win;
                node->ops = ops;
                blood_android_push_retired_node(host, node);
            } else {
                free(node);
            }
            if (host->trapped) {
                host->configured = false;
                host->wants_frame = false;
                host->retry = false;
                host->configure_pending = false;
                host->configure_force_resize = false;
            } else if (!host->destroyed && host->window != NULL && host->renderer == NULL) {
                host->configure_pending = true;
                host->configure_force_resize = true;
            }
            goto done;
        }
        if (r == NULL) {
            free(node);
            __android_log_print(
                ANDROID_LOG_ERROR,
                BLOOD_ANDROID_LOG_TAG,
                "Cannot initialize Android renderer (%ux%u, scale=%.2f)",
                w_px,
                h_px,
                (double)scale);
            host->configured = false;
            host->wants_frame = false;
            host->retry = false;
            goto done;
        }
        ANativeWindow_acquire(win);
        node->renderer = r;
        node->window = win;
        node->ops = ops;
        if (ops.set_fonts) ops.set_fonts(r, &host->fonts);
        if (ops.set_images) ops.set_images(r, &host->images);
        host->renderer = r;
        host->renderer_ops = ops;
        host->renderer_retire_node = node;
        host->has_renderer = true;
    } else if (host->renderer != NULL) {
        if (!host->configured || host->width_px != w_px || host->height_px != h_px ||
            host->scale != scale || force_resize) {
            BloodAndroidRenderer *r = host->renderer;
            BloodAndroidRendererOps r_ops = host->renderer_ops;
            if (r_ops.resize != NULL) {
                r_ops.resize(r, w_px, h_px, scale);
            }
            if (host->destroyed) {
                goto done;
            }
            if (host->trapped) {
                host->configured = false;
                host->wants_frame = false;
                host->retry = false;
                host->configure_pending = false;
                host->configure_force_resize = false;
                goto done;
            }
            if (host->window_gen != wgen || host->window != win ||
                host->renderer != r) {
                if (host->window != NULL) {
                    host->configure_pending = true;
                    host->configure_force_resize = true;
                }
                goto done;
            }
        }
    }

    if (host->destroyed || host->trapped || host->window_gen != wgen || host->window != win ||
        (has_ops && host->renderer == NULL)) {
        host->configured = false;
        host->wants_frame = false;
        host->retry = false;
        if (host->trapped) {
            host->configure_pending = false;
            host->configure_force_resize = false;
        }
        goto done;
    }
    if (host->stopped) {
        host->configured = false;
        host->wants_frame = false;
        host->retry = false;
        host->configure_pending = true;
        host->configure_force_resize = true;
        goto done;
    }

    bool changed = !host->configured ||
                   host->width_px != w_px ||
                   host->height_px != h_px ||
                   host->scale != scale;
    if (!changed && !force_resize) {
        goto done;
    }

    host->width_px = w_px;
    host->height_px = h_px;
    host->scale = scale;
    host->configured = true;
    blood_android_reset_pointer(host);
    host->configure_in_flight = false;
    if (!host->destroyed && !host->trapped && !host->stopped &&
        host->window_gen == wgen && host->window == win) {
        (void)blood_android_dispatch_pinned(
            host,
            BLOOD_ANDROID_EV_RESIZE,
            0u,
            blood_android_fixed16_px((float)w_px, scale),
            blood_android_fixed16_px((float)h_px, scale),
            blood_android_mono_ns(),
            NULL,
            0,
            true);
    }
    ANativeWindow_release(win);
    return;

done:
    host->configure_in_flight = false;
    ANativeWindow_release(win);
}

// --- WindowHost ABI bridge (matching pkg/ui/ios/BloodViewController.m) ---

BLOOD_ANDROID_EXPORT uint64_t blood_ui_font(
    uint64_t host, uint64_t face, const uint8_t *path, uint64_t len, uint64_t style) {
    BloodAndroidHost *s = blood_android_borrow_lookup_pinned(host);
    if (!s) return 0;
    jobject context = s->activity ? s->activity->clazz : s->fonts.context;
    bool ok = blood_android_font_asset(&s->fonts, context, face, path, len, style);
    (void)blood_android_unpin(s);
    return ok;
}

BLOOD_ANDROID_EXPORT float blood_ui_measure_text(
    uint64_t host,
    const uint8_t *text_ptr,
    uint64_t text_len,
    float size_pt,
    uint64_t weight,
    const uint8_t *family_ptr,
    uint64_t family_len) {
    BloodAndroidHost *s = blood_android_borrow_lookup_pinned(host);
    if (s == NULL) return 0.0f;
    float width = 0.0f;
    if (s->has_renderer && s->renderer != NULL && s->renderer_ops.measure_text != NULL &&
        weight <= UINT32_MAX &&
        (text_len == 0uLL || text_ptr != NULL) &&
        (family_len == 0uLL || family_ptr != NULL)) {
        BloodAndroidRenderer *r = s->renderer;
        BloodAndroidRendererOps r_ops = s->renderer_ops;
        width = r_ops.measure_text(
            r, text_ptr, text_len, size_pt, (uint32_t)weight, family_ptr, family_len);
    }
    (void)blood_android_unpin(s);
    return width;
}

BLOOD_ANDROID_EXPORT uint64_t blood_ui_image(uint64_t host, uint64_t id,
    const uint8_t *rgba, uint64_t len, uint64_t w, uint64_t h) {
    BloodAndroidHost *s = blood_android_borrow_lookup_pinned(host);
    if (!s) return 0;
    uint32_t result = android_image_put(&s->images, id, rgba, len, w, h);
    (void)blood_android_unpin(s);
    return result;
}

BLOOD_ANDROID_EXPORT uint64_t blood_ui_image_release(uint64_t host, uint64_t id) {
    BloodAndroidHost *s = blood_android_borrow_lookup_pinned(host);
    if (!s) return 0;
    uint64_t result = android_image_release(&s->images, id);
    (void)blood_android_unpin(s);
    return result;
}

// External texture slots (ui.ExternalSlot 1..64) are mapped onto reserved image-table
// slots 961..1024 so the existing Vulkan image upload path renders Web-compatible covers.
#define BLOOD_ANDROID_EXTERNAL_IMAGE_BASE 960u
#define BLOOD_ANDROID_EXTERNAL_IMAGE_SLOTS 64u

BLOOD_ANDROID_EXPORT uint64_t blood_ui_upload_external_pixels(
    uint64_t host, uint64_t slot, const uint8_t *pixels, uint64_t len,
    uint64_t w, uint64_t h, uint64_t row_bytes, uint64_t order) {
    BloodAndroidHost *s = blood_android_borrow_lookup_pinned(host);
    if (!s) return 0u;
    uint64_t ok = 0u;
    if (slot >= 1u && slot <= BLOOD_ANDROID_EXTERNAL_IMAGE_SLOTS && pixels != NULL &&
        w > 0u && h > 0u && w <= 16384u && h <= 16384u && row_bytes == w * 4u &&
        len == row_bytes * h && (order == 0u || order == 1u)) {
        uint32_t id = BLOOD_ANDROID_EXTERNAL_IMAGE_BASE + (uint32_t)slot;
        if (order == 0u) {
            ok = android_image_put_slot(&s->images, id, pixels, len, w, h) ? 1u : 0u;
        } else {
            uint8_t *swapped = malloc((size_t)len);
            if (swapped != NULL) {
                for (uint64_t i = 0u; i < len; i += 4u) {
                    swapped[i] = pixels[i + 2u];
                    swapped[i + 1u] = pixels[i + 1u];
                    swapped[i + 2u] = pixels[i];
                    swapped[i + 3u] = pixels[i + 3u];
                }
                ok = android_image_put_slot(&s->images, id, swapped, len, w, h) ? 1u : 0u;
                free(swapped);
            }
        }
    }
    (void)blood_android_unpin(s);
    return ok;
}

// Zero-copy variant used by the async image queue: adopts an already-decoded RGBA
// buffer instead of copying through a Blood byte buffer and a second C allocation.
BLOOD_ANDROID_EXPORT uint64_t blood_android_upload_external_owned(
    uint64_t host, uint64_t slot, uint8_t *pixels, uint64_t len,
    uint64_t w, uint64_t h, uint64_t order) {
    if (pixels == NULL) return 0u;
    BloodAndroidHost *s = blood_android_borrow_lookup_pinned(host);
    if (!s) {
        free(pixels);
        return 0u;
    }
    uint64_t ok = 0u;
    if (slot >= 1u && slot <= BLOOD_ANDROID_EXTERNAL_IMAGE_SLOTS &&
        w > 0u && h > 0u && w <= 16384u && h <= 16384u && len == w * h * 4u &&
        (order == 0u || order == 1u)) {
        if (order == 1u) {
            for (uint64_t i = 0u; i < len; i += 4u) {
                uint8_t b0 = pixels[i];
                pixels[i] = pixels[i + 2u];
                pixels[i + 2u] = b0;
            }
        }
        uint32_t id = BLOOD_ANDROID_EXTERNAL_IMAGE_BASE + (uint32_t)slot;
        ok = android_image_put_slot_owned(&s->images, id, pixels, len, w, h) ? 1u : 0u;
    } else {
        free(pixels);
    }
    (void)blood_android_unpin(s);
    return ok;
}

BLOOD_ANDROID_EXPORT uint64_t blood_ui_clear_external_texture(uint64_t host, uint64_t slot) {
    BloodAndroidHost *s = blood_android_borrow_lookup_pinned(host);
    if (!s) return 0u;
    uint64_t result = 0u;
    if (slot >= 1u && slot <= BLOOD_ANDROID_EXTERNAL_IMAGE_SLOTS) {
        result = android_image_release(&s->images, BLOOD_ANDROID_EXTERNAL_IMAGE_BASE + slot);
    }
    (void)blood_android_unpin(s);
    return result;
}


BLOOD_ANDROID_EXPORT uint64_t blood_ui_font_metrics(
    uint64_t host,
    float size_pt,
    uint64_t face,
    float *out_ptr,
    uint64_t out_len) {
    BloodAndroidHost *s = blood_android_borrow_lookup_pinned(host);
    if (s == NULL) return 0uLL;
    uint64_t written = 0uLL;
    if (s->has_renderer && s->renderer != NULL && s->renderer_ops.font_metrics != NULL &&
        out_ptr != NULL && out_len >= 4uLL && face <= UINT32_MAX) {
        BloodAndroidRenderer *r = s->renderer;
        BloodAndroidRendererOps r_ops = s->renderer_ops;
        float m[4] = { 0.0f, 0.0f, 0.0f, 0.0f };
        if (r_ops.font_metrics(r, size_pt, (uint32_t)face, m)) {
            memcpy(out_ptr, m, sizeof(m));
            written = 4uLL;
        }
    }
    (void)blood_android_unpin(s);
    return written;
}

// Return 0 so pkg/ui/field/offsets.blood falls back to bidi_offsets over blood_ui_measure_text.
BLOOD_ANDROID_EXPORT uint64_t blood_ui_field_offsets(
    uint64_t host,
    const uint8_t *text_ptr,
    uint64_t text_len,
    float size_pt,
    uint64_t face,
    const uint64_t *bytes_ptr,
    uint64_t bytes_len,
    float *out_ptr,
    uint64_t out_len) {
    (void)host; (void)text_ptr; (void)text_len; (void)size_pt; (void)face;
    (void)bytes_ptr; (void)bytes_len; (void)out_ptr; (void)out_len;
    return 0uLL;
}

BLOOD_ANDROID_EXPORT uint64_t blood_ui_window_display(
    uint64_t host,
    DisplayMetrics *out_ptr,
    uint64_t out_len) {
    BloodAndroidHost *s = blood_android_borrow_lookup_pinned(host);
    if (s == NULL) return 0uLL;
    uint64_t written = 0uLL;
    if (out_ptr != NULL && out_len >= 1uLL && s->configured &&
        !s->stopped && !s->trapped && isfinite(s->scale) && s->scale > 0.0f) {
        float w_dp = (float)s->width_px / s->scale;
        float h_dp = (float)s->height_px / s->scale;
        if (isfinite(w_dp) && isfinite(h_dp) && w_dp > 0.0f && h_dp > 0.0f) {
            DisplayMetrics dm;
            memset(&dm, 0, sizeof(dm));
            dm.frame = (blood_f32x4){ 0.0f, 0.0f, w_dp, h_dp };
            dm.visible = dm.frame;
            dm.scale = s->scale;
            dm.flags = UI_DISPLAY_IS_PRIMARY | UI_DISPLAY_TOP_LEFT_ORIGIN;
            memcpy(out_ptr, &dm, sizeof(dm));
            written = 1uLL;
        }
    }
    (void)blood_android_unpin(s);
    return written;
}

// Minimal WindowHost surface needed by `ui.Window.adopt` for image upload/release from the
// app: the Android NativeActivity host owns the window outside `pkg/ui`'s Window.open flow.
BLOOD_ANDROID_EXPORT uint64_t blood_ui_capabilities(void) { return (1uLL << 5); /* UI_CAP_EXTERNAL_TEX */ }

// Headless adopt path: no async GPU fence is retained by the Android renderer for external
// uploads; reporting 0 lets the render queue land retired slots immediately.
BLOOD_ANDROID_EXPORT uint64_t blood_ui_gpu_fence(uint64_t host, uint64_t token) {
    (void)host;
    (void)token;
    return 0uLL;
}

BLOOD_ANDROID_EXPORT uint64_t blood_ui_adopt(uint64_t host) {
    if (host == 0uLL) return 0uLL;
    BloodAndroidHost *s = blood_android_borrow_lookup_pinned(host);
    if (s == NULL) return 0uLL;
    (void)blood_android_unpin(s);
    return host;
}

BLOOD_ANDROID_EXPORT uint64_t blood_ui_panel_origin(uint64_t host, float *xy_out, uint64_t xy_out_len) {
    (void)host;
    (void)xy_out;
    (void)xy_out_len;
    return 0uLL;
}

BLOOD_ANDROID_EXPORT uint64_t blood_ui_set_theme(uint64_t host, uint64_t light) {
    (void)host;
    (void)light;
    return 1uLL;
}

BLOOD_ANDROID_EXPORT uint64_t blood_ui_set_min_size(uint64_t host, float min_w_pt, float min_h_pt) {
    (void)host;
    (void)min_w_pt;
    (void)min_h_pt;
    return 1uLL;
}

BLOOD_ANDROID_EXPORT void blood_android_set_wake_delay(uint64_t host, int64_t delay_ns) {
#ifdef BLOOD_ANDROID_VIEW
    BloodAndroidHost *s = blood_android_borrow_lookup_pinned(host);
    if (s == NULL) return;
    s->next_wake_delay_ns = delay_ns < -1 ? -1 : delay_ns;
    (void)blood_android_unpin(s);
#else
    (void)host;
    (void)delay_ns;
#endif
}

BLOOD_ANDROID_EXPORT void blood_android_set_frame_rate(uint64_t host, uint32_t kind, uint32_t hz_milli) {
#ifdef BLOOD_ANDROID_VIEW
    const uint32_t rate_auto = 0u;
    const uint32_t rate_fixed = 4u;
    const uint32_t max_milli_hz = 1000000u;
    BloodAndroidHost *s = blood_android_borrow_lookup_pinned(host);
    if (s == NULL) return;
    if (kind > rate_fixed) {
        kind = rate_auto;
        hz_milli = 0u;
    } else if (kind == rate_fixed) {
        if (hz_milli == 0u) {
            kind = rate_auto;
        } else if (hz_milli > max_milli_hz) {
            hz_milli = max_milli_hz;
        }
    } else {
        hz_milli = 0u;
    }
    s->frame_rate_hint = (int64_t)(((uint64_t)hz_milli << 32) | (uint64_t)kind);
    (void)blood_android_unpin(s);
#else
    (void)host;
    (void)kind;
    (void)hz_milli;
#endif
}

BLOOD_ANDROID_EXPORT uint64_t blood_ui_toggle_fullscreen(uint64_t host) {
    (void)host;
    return 0uLL;
}

BLOOD_ANDROID_EXPORT uint64_t blood_ui_present_frame(
    uint64_t host,
    const QuadInst *quads_ptr,
    uint64_t quads_len,
    const TriInst *tris_ptr,
    uint64_t tris_len,
    const IconRun *icons_ptr,
    uint64_t icons_len,
    const TextRun *runs_ptr,
    uint64_t runs_len,
    const uint8_t *text_bytes_ptr,
    uint64_t text_bytes_len,
    const StrokeInst *strokes_ptr,
    uint64_t strokes_len,
    const ImageInst *images_ptr,
    uint64_t images_len,
    const ClipRect *clips_ptr,
    uint64_t clips_len,
    uint64_t flags,
    uint64_t sidebar_w_milli) {
    BloodAndroidHost *s = blood_android_borrow_lookup_pinned(host);
    if (s == NULL) return 0uLL;
    uint64_t us = 0uLL;
    const uint64_t known_flags =
        1uLL | 6uLL | (uint64_t)UI_PRESENT_OFFSCREEN | (uint64_t)UI_PRESENT_SYNC_TX;
    if ((flags & ~known_flags) != 0uLL || sidebar_w_milli != 0uLL) goto done;
    if ((quads_len | tris_len | icons_len | runs_len | strokes_len | images_len | clips_len) >
        UINT32_MAX) {
        goto done;
    }
    if ((quads_len > 0uLL && quads_ptr == NULL) ||
        (tris_len > 0uLL && tris_ptr == NULL) ||
        (icons_len > 0uLL && icons_ptr == NULL) ||
        (runs_len > 0uLL && runs_ptr == NULL) ||
        (text_bytes_len > 0uLL && text_bytes_ptr == NULL) ||
        (strokes_len > 0uLL && strokes_ptr == NULL) ||
        (images_len > 0uLL && images_ptr == NULL) ||
        (clips_len > 0uLL && clips_ptr == NULL)) {
        goto done;
    }
    if (!s->has_renderer || s->renderer == NULL || s->renderer_ops.present == NULL ||
        s->stopped || s->trapped || !s->configured) {
        goto done;
    }

    uint64_t wgen = s->window_gen;
    BloodAndroidRenderer *r = s->renderer;
    BloodAndroidRendererOps r_ops = s->renderer_ops;
    bool offscreen = (flags & (uint64_t)UI_PRESENT_OFFSCREEN) != 0uLL;
    uint64_t dropped_before = 0uLL;
    if (r_ops.dropped_frames != NULL) {
        dropped_before = r_ops.dropped_frames(r);
        if (s->destroyed || s->stopped || s->trapped || !s->configured ||
            s->window_gen != wgen || s->renderer != r) {
            goto done;
        }
    }
#ifdef BLOOD_ANDROID_VIEW
    if (s->view_env && !s->surface_live) goto done;
    JNIEnv *env = s->view_env;
    if (s->surface_live) {
        if ((*env)->MonitorEnter(env, s->surface_live) != JNI_OK) goto done;
        jboolean live = JNI_FALSE;
        (*env)->GetBooleanArrayRegion(env, s->surface_live, 0, 1, &live);
        // BloodView clears BUSY after the enclosing tick returns.
        if (live) (*env)->SetBooleanArrayRegion(env, s->surface_live, 1, 1, &live);
        (*env)->MonitorExit(env, s->surface_live);
        if (!live) goto done;
    }
#endif
    us = r_ops.present(
        r,
        quads_ptr,
        (uint32_t)quads_len,
        tris_ptr,
        (uint32_t)tris_len,
        icons_ptr,
        (uint32_t)icons_len,
        runs_ptr,
        (uint32_t)runs_len,
        text_bytes_ptr,
        text_bytes_len,
        strokes_ptr,
        (uint32_t)strokes_len,
        images_ptr,
        (uint32_t)images_len,
        clips_ptr,
        (uint32_t)clips_len,
        offscreen);
#ifdef BLOOD_ANDROID_VIEW
    if (us > 0uLL && !offscreen) s->view_presented = true;
#endif
    if (!s->destroyed && !s->stopped && !s->trapped && s->configured &&
        s->window_gen == wgen && s->renderer == r &&
        r_ops.dropped_frames != NULL) {
        uint64_t dropped_after = r_ops.dropped_frames(r);
        if (!s->destroyed && !s->stopped && !s->trapped && s->configured &&
            s->window_gen == wgen && s->renderer == r) {
            s->retry = dropped_after != dropped_before;
        }
    }

done:
    (void)blood_android_unpin(s);
    return us;
}

BLOOD_ANDROID_EXPORT uint64_t blood_ui_a11y_update(
    uint64_t host,
    const A11yNode *nodes_ptr,
    uint64_t nodes_len,
    const uint64_t *removed_ptr,
    uint64_t removed_len,
    const uint8_t *text_bytes_ptr,
    uint64_t text_bytes_len,
    uint64_t focus_id,
    uint64_t focus_changed) {
    (void)removed_ptr;
    (void)removed_len;
    (void)focus_changed;
    if (nodes_len > 65536u || text_bytes_len > (16u << 20) ||
        (nodes_len > 0u && nodes_ptr == NULL) || (text_bytes_len > 0u && text_bytes_ptr == NULL)) {
        return 0uLL;
    }
    BloodAndroidHost *h = blood_android_host_for_handle(host);
    if (h == NULL || h->destroyed || h->activity == NULL) return 0uLL;
    // ui.ios.Surface.push_editor sends the focused single-line field as one zero-area
    // TextField node whose value points into the declaration bytes and whose
    // pos_in_set/set_size are the UTF-16 selection. Mirror it to the native EditText.
    if (nodes_len == 1u && nodes_ptr != NULL && focus_id != 0u &&
        (text_bytes_len == 0u || text_bytes_ptr != NULL)) {
        const A11yNode *en = &nodes_ptr[0];
        if (en->id == focus_id && en->role == 8u && en->label_len == 0u &&
            en->x == 0.0f && en->y == 0.0f && en->w == 0.0f && en->h == 0.0f &&
            (uint64_t)en->value_at <= text_bytes_len &&
            (uint64_t)en->value_len <= text_bytes_len - (uint64_t)en->value_at) {
            const uint8_t *value = text_bytes_len > 0u ? text_bytes_ptr + en->value_at : NULL;
            size_t vlen = (size_t)en->value_len;
            int32_t ss = (int32_t)en->pos_in_set;
            int32_t se = (int32_t)en->set_size;
            bool changed = !h->editor_valid || h->editor_field != focus_id ||
                h->editor_sel_start != ss || h->editor_sel_end != se ||
                h->editor_value_len != vlen ||
                (vlen > 0u && (h->editor_value == NULL || memcmp(h->editor_value, value, vlen) != 0));
            if (changed) {
                if (vlen > 0u) {
                    uint8_t *copy = (uint8_t *)realloc(h->editor_value, vlen);
                    if (copy != NULL) {
                        memcpy(copy, value, vlen);
                        h->editor_value = copy;
                        h->editor_value_len = vlen;
                    } else {
                        h->editor_value_len = 0u;
                    }
                } else {
                    free(h->editor_value);
                    h->editor_value = NULL;
                    h->editor_value_len = 0u;
                }
                h->editor_field = focus_id;
                h->editor_sel_start = ss;
                h->editor_sel_end = se;
                h->editor_valid = true;
                h->editor_dirty = true;
            }
            if (h->editor_dirty && h->editor_batch_depth == 0u) {
                if (blood_android_jni_editor_state(h, focus_id,
                        vlen > 0u ? value : NULL, vlen, ss, se)) {
                    h->editor_dirty = false;
                }
            }
        }
    }
    uint64_t payload_len = 16u + nodes_len * sizeof(A11yNode) + text_bytes_len;
    if (payload_len > (size_t)(16u << 20)) return 0uLL;
    if (h->a11y_payload_len != (size_t)payload_len) {
        uint8_t *grown = (uint8_t *)realloc(h->a11y_payload, (size_t)payload_len);
        if (grown == NULL) return 0uLL;
        h->a11y_payload = grown;
        h->a11y_payload_len = (size_t)payload_len;
    } else if (h->a11y_payload != NULL) {
        uint8_t *old = h->a11y_payload;
        uint64_t old_focus = 0u;
        uint32_t old_count = 0u, old_text = 0u;
        memcpy(&old_focus, old, 8u);
        memcpy(&old_count, old + 8u, 4u);
        memcpy(&old_text, old + 12u, 4u);
        if (old_focus == focus_id && (uint64_t)old_count == nodes_len && (uint64_t)old_text == text_bytes_len &&
            (nodes_len == 0u || memcmp(old + 16u, nodes_ptr, (size_t)nodes_len * sizeof(A11yNode)) == 0) &&
            (text_bytes_len == 0u || memcmp(old + 16u + (size_t)nodes_len * sizeof(A11yNode), text_bytes_ptr, (size_t)text_bytes_len) == 0)) {
            return 1uLL;
        }
    }
    memcpy(h->a11y_payload, &focus_id, 8u);
    uint32_t count32 = (uint32_t)nodes_len;
    uint32_t text32 = (uint32_t)text_bytes_len;
    memcpy(h->a11y_payload + 8u, &count32, 4u);
    memcpy(h->a11y_payload + 12u, &text32, 4u);
    if (nodes_len > 0u) memcpy(h->a11y_payload + 16u, nodes_ptr, (size_t)nodes_len * sizeof(A11yNode));
    if (text_bytes_len > 0u) memcpy(h->a11y_payload + 16u + (size_t)nodes_len * sizeof(A11yNode), text_bytes_ptr, (size_t)text_bytes_len);
    if (!blood_android_jni_a11y_apply(h->activity, h->a11y_payload, (size_t)payload_len)) return 0uLL;
    return 1uLL;
}

BLOOD_ANDROID_EXPORT uint64_t blood_ui_a11y_announce(
    uint64_t host,
    const uint8_t *text_ptr,
    uint64_t text_len,
    uint64_t polite) {
    (void)polite;
    if (text_ptr == NULL || text_len == 0u || text_len > 65536u) return 0uLL;
    BloodAndroidHost *h = blood_android_host_for_handle(host);
    if (h == NULL || h->destroyed || h->activity == NULL) return 0uLL;
    return blood_android_jni_a11y_announce(h->activity, text_ptr, (size_t)text_len) ? 1uLL : 0uLL;
}

// --- Input translation ---

static bool blood_android_find_pointer(
    const AInputEvent *ev, size_t count, int32_t pointer_id, size_t *idx_out) {
    for (size_t i = 0; i < count; i++) {
        if (AMotionEvent_getPointerId(ev, i) == pointer_id) {
            *idx_out = i;
            return true;
        }
    }
    return false;
}

static BloodAndroidHost *blood_android_input_valid(
    uint64_t token, AInputQueue *queue, uint64_t qgen) {
    BloodAndroidHost *host = blood_android_host_from_token(token);
    if (host == NULL || host->destroyed ||
        host->input_queue != queue || host->input_queue_gen != qgen) {
        return NULL;
    }
    return host;
}

static bool blood_android_track_touch(
    BloodAndroidHost *host,
    uint64_t token,
    AInputQueue *queue,
    uint64_t qgen,
    float x_dp,
    float y_dp,
    uint64_t now_ns,
    bool emit_move) {
    if (!isfinite(x_dp) || !isfinite(y_dp)) return true;
    if (emit_move || host->dragging) blood_android_vel_add(host, now_ns, y_dp);
    int32_t ptr_id = host->active_pointer_id;
    uint64_t wgen = host->window_gen;
    float dx_dp = x_dp - host->origin_x_dp;
    float dy_dp = y_dp - host->origin_y_dp;
    if (!host->dragging && !host->sliding &&
        hypotf(dx_dp, dy_dp) > BLOOD_ANDROID_DRAG_SLOP_DP) {
        // A sideways drag on a grabbed View.on_drag control belongs to the control;
        // a vertical drag (or any drag on a non-draggable control) scrolls the list.
        if (host->grabbed && fabsf(dx_dp) > fabsf(dy_dp)) {
            host->sliding = true;
        } else {
            host->dragging = true;
            host->grabbed = false;
            if (!blood_android_dispatch_pinned(
                    host,
                    BLOOD_ANDROID_EV_BLUR,
                    0u,
                    blood_android_fixed16_dp(host->origin_x_dp),
                    blood_android_fixed16_dp(host->origin_y_dp),
                    now_ns,
                    NULL,
                    0,
                    false)) {
                return false;
            }
            if (blood_android_input_valid(token, queue, qgen) == NULL ||
                host->active_pointer_id != ptr_id || host->window_gen != wgen) {
                return false;
            }
        }
    }
    if (host->dragging) {
        // EV_SCROLL uses content-motion sign (+b moves content down, matching BloodViewController.m).
        float dy_dp = y_dp - host->previous_y_dp;
        int32_t dy = blood_android_fixed16_dp(dy_dp);
        host->previous_y_dp = y_dp;
        if (emit_move) {
            host->last_move_ns = now_ns;
        }
        if (dy != 0) {
            if (!blood_android_dispatch_pinned(
                    host, BLOOD_ANDROID_EV_SCROLL, BLOOD_ANDROID_EV_SCROLL_TOUCH, 0, dy, now_ns, NULL, 0, false)) {
                return false;
            }
        }
    } else if (emit_move) {
        if (blood_android_input_valid(token, queue, qgen) == NULL ||
            host->active_pointer_id != ptr_id || host->window_gen != wgen) {
            return false;
        }
        if (!blood_android_dispatch_pinned(
                host,
                BLOOD_ANDROID_EV_MOVE,
                0u,
                blood_android_fixed16_dp(x_dp),
                blood_android_fixed16_dp(y_dp),
                now_ns,
                NULL,
                0,
                false)) {
            return false;
        }
    }
    return true;
}

static int blood_android_handle_scroll(
    BloodAndroidHost *host,
    uint64_t token,
    AInputQueue *queue,
    uint64_t qgen,
    const AInputEvent *ev,
    float scale,
    uint64_t now_ns) {
    float x_dp = AMotionEvent_getX(ev, 0) / scale;
    float y_dp = AMotionEvent_getY(ev, 0) / scale;
    float h = AMotionEvent_getAxisValue(ev, AMOTION_EVENT_AXIS_HSCROLL, 0);
    float v = AMotionEvent_getAxisValue(ev, AMOTION_EVENT_AXIS_VSCROLL, 0);
    uint64_t wgen = host->window_gen;
    if (!blood_android_dispatch_pinned(
            host,
            BLOOD_ANDROID_EV_MOVE,
            0u,
            blood_android_fixed16_dp(x_dp),
            blood_android_fixed16_dp(y_dp),
            now_ns,
            NULL,
            0,
            false)) {
        return 1;
    }
    if (blood_android_input_valid(token, queue, qgen) == NULL ||
        !host->configured || host->window_gen != wgen) {
        return 1;
    }
    // Android reports VSCROLL +1 up / -1 down and HSCROLL +1 right / -1 left.
    // EV_SCROLL uses content-motion sign (+a content right, +b content down).
    int32_t a = blood_android_fixed16_dp((isfinite(h) ? -h : 0.0f) * BLOOD_ANDROID_WHEEL_NOTCH_DP);
    int32_t b = blood_android_fixed16_dp((isfinite(v) ? v : 0.0f) * BLOOD_ANDROID_WHEEL_NOTCH_DP);
    if (a != 0 || b != 0) {
        (void)blood_android_dispatch_pinned(
            host, BLOOD_ANDROID_EV_SCROLL, 0u, a, b, now_ns, NULL, 0, false);
    }
    return 1;
}

static int blood_android_handle_motion(
    BloodAndroidHost *host,
    uint64_t token,
    AInputQueue *queue,
    uint64_t qgen,
    const AInputEvent *ev) {
    int32_t raw_action = AMotionEvent_getAction(ev);
    int32_t action = raw_action & AMOTION_EVENT_ACTION_MASK;
    size_t count = AMotionEvent_getPointerCount(ev);
    uint64_t now_ns = blood_android_event_ns(AMotionEvent_getEventTime(ev));
    float scale = host->scale > 0.0f ? host->scale : 1.0f;

    switch (action) {
        case AMOTION_EVENT_ACTION_DOWN: {
            if (count == 0) return 0;
            float x_dp = AMotionEvent_getX(ev, 0) / scale;
            float y_dp = AMotionEvent_getY(ev, 0) / scale;
            bool was_flinging = host->fling_active;
            if (redspine_android_reader_fullscreen_is_active()) {
                uint64_t dt = now_ns > g_rp_last_tap_ns ? (now_ns - g_rp_last_tap_ns) : 0uLL;
                float tap_dist = hypotf(x_dp - g_rp_last_tap_x, y_dp - g_rp_last_tap_y);
                if (!was_flinging && g_rp_last_tap_ns > 0uLL && dt > 0uLL &&
                    dt <= 220000000uLL && tap_dist <= 20.0f) {
                    // Wait to distinguish a double tap from a scroll starting right after a tap.
                    g_rp_dtap_pending = true;
                    g_rp_dtap_down_ns = now_ns;
                    g_rp_dtap_down_x = x_dp;
                    g_rp_dtap_down_y = y_dp;
                    g_rp_dtap_last_x = x_dp;
                    g_rp_dtap_last_y = y_dp;
                    g_rp_last_tap_ns = 0uLL;
                    g_rp_tap_candidate = false;
                    host->active_pointer_id = AMotionEvent_getPointerId(ev, 0);
                    host->origin_x_dp = x_dp;
                    host->origin_y_dp = y_dp;
                    host->previous_y_dp = y_dp;
                    blood_android_fling_clear(host);
                    blood_android_vel_reset(host);
                    blood_android_vel_add(host, now_ns, y_dp);
                    host->last_move_ns = now_ns;
                    host->dragging = false;
                    host->grabbed = false;
                    host->sliding = false;
                    host->keyboard_shown_in_tap = false;
                    host->tap_keyboard_dismiss_seq = host->keyboard_dismiss_seq;
                    return 1;
                }
                g_rp_last_tap_ns = 0uLL;
                g_rp_tap_candidate = true;
                g_rp_tap_was_fling = was_flinging;
                g_rp_tap_down_ns = now_ns;
                g_rp_tap_down_x = x_dp;
                g_rp_tap_down_y = y_dp;
            } else {
                g_rp_pinch_active = false;
                g_rp_dtap_drag = false;
                g_rp_zoom_f = 100.0f;
                g_rp_pan_x_dp = 0.0f;
                g_rp_pan_y_dp = 0.0f;
                g_rp_last_tap_ns = 0uLL;
                g_rp_tap_candidate = false;
                g_rp_tap_was_fling = false;
            }
            host->active_pointer_id = AMotionEvent_getPointerId(ev, 0);
            host->origin_x_dp = x_dp;
            host->origin_y_dp = y_dp;
            host->previous_y_dp = y_dp;
            blood_android_fling_clear(host);
            blood_android_vel_reset(host);
            blood_android_vel_add(host, now_ns, y_dp);
            host->last_move_ns = now_ns;
            host->dragging = false;
            host->grabbed = false;
            host->sliding = false;
            host->keyboard_shown_in_tap = false;
            host->tap_keyboard_dismiss_seq = host->keyboard_dismiss_seq;
            if (!blood_android_dispatch_pinned(
                    host,
                    BLOOD_ANDROID_EV_DOWN,
                    0u,
                    blood_android_fixed16_dp(x_dp),
                    blood_android_fixed16_dp(y_dp),
                    now_ns,
                    NULL,
                    0,
                    false)) {
                return 1;
            }
            return 1;
        }
        case AMOTION_EVENT_ACTION_POINTER_DOWN: {
            if (redspine_android_reader_fullscreen_is_active() && count >= 2) {
                float x0 = AMotionEvent_getX(ev, 0) / scale;
                float y0 = AMotionEvent_getY(ev, 0) / scale;
                float x1 = AMotionEvent_getX(ev, 1) / scale;
                float y1 = AMotionEvent_getY(ev, 1) / scale;
                g_rp_pinch_active = true;
                g_rp_dtap_drag = false;
                g_rp_dtap_pending = false;
                g_rp_last_tap_ns = 0uLL;
                g_rp_tap_candidate = false;
                g_rp_pinch_prev_dist = hypotf(x1 - x0, y1 - y0);
                g_rp_pinch_prev_cx = (x0 + x1) * 0.5f;
                g_rp_pinch_prev_cy = (y0 + y1) * 0.5f;
                int32_t ox = blood_android_fixed16_dp(host->origin_x_dp);
                int32_t oy = blood_android_fixed16_dp(host->origin_y_dp);
                host->fling_active = false;
                host->dragging = false;
                blood_android_reset_pointer(host);
                (void)blood_android_dispatch_pinned(
                    host, BLOOD_ANDROID_EV_BLUR, 0u, ox, oy, now_ns, NULL, 0, false);
                return 1;
            }
            return 0;
        }
        case AMOTION_EVENT_ACTION_MOVE: {
            if (g_rp_dtap_pending && count >= 1 && redspine_android_reader_fullscreen_is_active()) {
                float x_dp = AMotionEvent_getX(ev, 0) / scale;
                float y_dp = AMotionEvent_getY(ev, 0) / scale;
                float dist = hypotf(x_dp - g_rp_dtap_down_x, y_dp - g_rp_dtap_down_y);
                uint64_t elapsed = now_ns > g_rp_dtap_down_ns ? (now_ns - g_rp_dtap_down_ns) : 0uLL;
                if (dist > BLOOD_ANDROID_DRAG_SLOP_DP) {
                    if (elapsed >= 80000000uLL && elapsed <= 350000000uLL) {
                        g_rp_dtap_pending = false;
                        g_rp_dtap_drag = true;
                        g_rp_zoom_f = g_rp_zoom_f > 110.0f ? 100.0f : 175.0f;
                        if (g_rp_zoom_f <= 100.0f) { g_rp_pan_x_dp = 0.0f; g_rp_pan_y_dp = 0.0f; }
                        float dy0 = y_dp - g_rp_dtap_down_y;
                        float dx0 = x_dp - g_rp_dtap_down_x;
                        g_rp_dtap_last_x = x_dp;
                        g_rp_dtap_last_y = y_dp;
                        g_rp_zoom_f += dy0 * 1.0f;
                        if (g_rp_zoom_f < 50.0f) g_rp_zoom_f = 50.0f;
                        if (g_rp_zoom_f > 300.0f) g_rp_zoom_f = 300.0f;
                        if (g_rp_zoom_f > 105.0f) {
                            g_rp_pan_x_dp += dx0;
                            g_rp_pan_y_dp += dy0;
                            if (g_rp_pan_x_dp < -2000.0f) g_rp_pan_x_dp = -2000.0f;
                            if (g_rp_pan_x_dp > 2000.0f) g_rp_pan_x_dp = 2000.0f;
                            if (g_rp_pan_y_dp < -3000.0f) g_rp_pan_y_dp = -3000.0f;
                            if (g_rp_pan_y_dp > 3000.0f) g_rp_pan_y_dp = 3000.0f;
                        } else {
                            g_rp_pan_x_dp = 0.0f;
                            g_rp_pan_y_dp = 0.0f;
                        }
                        redspine_android_reader_gesture_set((int)lroundf(g_rp_zoom_f), (int)lroundf(g_rp_pan_x_dp), (int)lroundf(g_rp_pan_y_dp));
                        blood_android_request_reader_frame(host);
                        return 1;
                    }
                    // Second touch moved immediately (or after a long hold): treat it as the
                    // start of a normal scroll rather than a double-tap zoom.
                    g_rp_dtap_pending = false;
                    g_rp_last_tap_ns = 0uLL;
                    if (!blood_android_dispatch_pinned(
                            host, BLOOD_ANDROID_EV_DOWN, 0u,
                            blood_android_fixed16_dp(g_rp_dtap_down_x),
                            blood_android_fixed16_dp(g_rp_dtap_down_y),
                            g_rp_dtap_down_ns, NULL, 0, false)) {
                        return 1;
                    }
                    (void)blood_android_track_touch(host, token, queue, qgen, x_dp, y_dp, now_ns, true);
                    return 1;
                }
                if (elapsed <= 500000000uLL) return 1;
                g_rp_dtap_pending = false;
                g_rp_last_tap_ns = 0uLL;
                blood_android_reset_pointer(host);
                return 1;
            }
            if (g_rp_pinch_active && count >= 2 && redspine_android_reader_fullscreen_is_active()) {
                float x0 = AMotionEvent_getX(ev, 0) / scale;
                float y0 = AMotionEvent_getY(ev, 0) / scale;
                float x1 = AMotionEvent_getX(ev, 1) / scale;
                float y1 = AMotionEvent_getY(ev, 1) / scale;
                float dist = hypotf(x1 - x0, y1 - y0);
                float cx = (x0 + x1) * 0.5f;
                float cy = (y0 + y1) * 0.5f;
                if (g_rp_pinch_prev_dist > 8.0f && dist > 8.0f) {
                    g_rp_zoom_f *= (dist / g_rp_pinch_prev_dist);
                    if (g_rp_zoom_f < 50.0f) g_rp_zoom_f = 50.0f;
                    if (g_rp_zoom_f > 300.0f) g_rp_zoom_f = 300.0f;
                }
                if (g_rp_zoom_f > 105.0f) {
                    g_rp_pan_x_dp += (cx - g_rp_pinch_prev_cx);
                    g_rp_pan_y_dp += (cy - g_rp_pinch_prev_cy);
                    if (g_rp_pan_x_dp < -2000.0f) g_rp_pan_x_dp = -2000.0f;
                    if (g_rp_pan_x_dp > 2000.0f) g_rp_pan_x_dp = 2000.0f;
                    if (g_rp_pan_y_dp < -3000.0f) g_rp_pan_y_dp = -3000.0f;
                    if (g_rp_pan_y_dp > 3000.0f) g_rp_pan_y_dp = 3000.0f;
                } else {
                    g_rp_pan_x_dp = 0.0f;
                    g_rp_pan_y_dp = 0.0f;
                }
                g_rp_pinch_prev_dist = dist;
                g_rp_pinch_prev_cx = cx;
                g_rp_pinch_prev_cy = cy;
                g_rp_last_tap_ns = 0uLL;
                g_rp_tap_candidate = false;
                redspine_android_reader_gesture_set((int)lroundf(g_rp_zoom_f), (int)lroundf(g_rp_pan_x_dp), (int)lroundf(g_rp_pan_y_dp));
                blood_android_request_reader_frame(host);
                return 1;
            }
            if (g_rp_dtap_drag && count >= 1 && redspine_android_reader_fullscreen_is_active()) {
                float x_dp = AMotionEvent_getX(ev, 0) / scale;
                float y_dp = AMotionEvent_getY(ev, 0) / scale;
                float dx = x_dp - g_rp_dtap_last_x;
                float dy = y_dp - g_rp_dtap_last_y;
                g_rp_dtap_last_x = x_dp;
                g_rp_dtap_last_y = y_dp;
                g_rp_zoom_f += dy * 1.0f;
                if (g_rp_zoom_f < 50.0f) g_rp_zoom_f = 50.0f;
                if (g_rp_zoom_f > 300.0f) g_rp_zoom_f = 300.0f;
                if (g_rp_zoom_f > 105.0f) {
                    g_rp_pan_x_dp += dx;
                    g_rp_pan_y_dp += dy;
                    if (g_rp_pan_x_dp < -2000.0f) g_rp_pan_x_dp = -2000.0f;
                    if (g_rp_pan_x_dp > 2000.0f) g_rp_pan_x_dp = 2000.0f;
                    if (g_rp_pan_y_dp < -3000.0f) g_rp_pan_y_dp = -3000.0f;
                    if (g_rp_pan_y_dp > 3000.0f) g_rp_pan_y_dp = 3000.0f;
                } else {
                    g_rp_pan_x_dp = 0.0f;
                    g_rp_pan_y_dp = 0.0f;
                }
                redspine_android_reader_gesture_set((int)lroundf(g_rp_zoom_f), (int)lroundf(g_rp_pan_x_dp), (int)lroundf(g_rp_pan_y_dp));
                blood_android_request_reader_frame(host);
                return 1;
            }
            int32_t ptr_id = host->active_pointer_id;
            if (ptr_id < 0) return 0;
            size_t idx = 0;
            if (!blood_android_find_pointer(ev, count, ptr_id, &idx)) return 0;
            float x_dp = AMotionEvent_getX(ev, idx) / scale;
            float y_dp = AMotionEvent_getY(ev, idx) / scale;
            // Android batches high-rate touch samples into MotionEvent history; feed them to the
            // velocity tracker so the lift fling reflects the real swipe speed.
            size_t hist = AMotionEvent_getHistorySize(ev);
            for (size_t hi = 0u; hi < hist; hi++) {
                uint64_t ht = blood_android_event_ns(AMotionEvent_getHistoricalEventTime(ev, hi));
                float hy = AMotionEvent_getHistoricalY(ev, idx, hi) / scale;
                blood_android_vel_add(host, ht, hy);
            }
            if (g_rp_tap_candidate &&
                hypotf(x_dp - g_rp_tap_down_x, y_dp - g_rp_tap_down_y) > BLOOD_ANDROID_DRAG_SLOP_DP) {
                g_rp_tap_candidate = false;
                g_rp_last_tap_ns = 0uLL;
            }
            (void)blood_android_track_touch(host, token, queue, qgen, x_dp, y_dp, now_ns, true);
            if (host->dragging || host->sliding) {
                g_rp_tap_candidate = false;
                g_rp_last_tap_ns = 0uLL;
            }
            return 1;
        }
        case AMOTION_EVENT_ACTION_UP:
        case AMOTION_EVENT_ACTION_POINTER_UP: {
            if (g_rp_dtap_pending && action == AMOTION_EVENT_ACTION_UP) {
                g_rp_dtap_pending = false;
                uint64_t elapsed = now_ns > g_rp_dtap_down_ns ? (now_ns - g_rp_dtap_down_ns) : 0uLL;
                if (elapsed <= 400000000uLL) {
                    if (g_rp_zoom_f > 110.0f) {
                        g_rp_zoom_f = 100.0f;
                        g_rp_pan_x_dp = 0.0f;
                        g_rp_pan_y_dp = 0.0f;
                    } else {
                        g_rp_zoom_f = 175.0f;
                        float vw_dp = host->scale > 0.0f ? (float)host->width_px / host->scale : 360.0f;
                        float vh_dp = host->scale > 0.0f ? (float)host->height_px / host->scale : 720.0f;
                        float dx = g_rp_dtap_down_x - vw_dp * 0.5f;
                        float dy = g_rp_dtap_down_y - vh_dp * 0.5f;
                        g_rp_pan_x_dp = -dx * 0.75f;
                        g_rp_pan_y_dp = -dy * 0.75f;
                    }
                    redspine_android_reader_gesture_set((int)lroundf(g_rp_zoom_f), (int)lroundf(g_rp_pan_x_dp), (int)lroundf(g_rp_pan_y_dp));
                    redspine_android_platform_reader_gesture_idle();
                    blood_android_request_reader_frame(host);
                }
                blood_android_reset_pointer(host);
                return 1;
            }
            if (g_rp_pinch_active) {
                if (action == AMOTION_EVENT_ACTION_UP || count <= 2) {
                    g_rp_pinch_active = false;
                    g_rp_pinch_prev_dist = 0.0f;
                    blood_android_reset_pointer(host);
                    redspine_android_platform_reader_gesture_idle();
                    blood_android_request_reader_frame(host);
                }
                return 1;
            }
            if (g_rp_dtap_drag && action == AMOTION_EVENT_ACTION_UP) {
                g_rp_dtap_drag = false;
                blood_android_reset_pointer(host);
                redspine_android_platform_reader_gesture_idle();
                blood_android_request_reader_frame(host);
                return 1;
            }
            size_t idx = (size_t)((raw_action & AMOTION_EVENT_ACTION_POINTER_INDEX_MASK) >>
                                  AMOTION_EVENT_ACTION_POINTER_INDEX_SHIFT);
            if (idx >= count) {
                if (action == AMOTION_EVENT_ACTION_UP) blood_android_reset_pointer(host);
                return 0;
            }
            int32_t ptr_id = host->active_pointer_id;
            if (ptr_id < 0 || AMotionEvent_getPointerId(ev, idx) != ptr_id) {
                if (action == AMOTION_EVENT_ACTION_UP) blood_android_reset_pointer(host);
                return 0;
            }
            if ((AMotionEvent_getFlags(ev) & AMOTION_EVENT_FLAG_CANCELED) != 0) {
                int32_t ox = blood_android_fixed16_dp(host->origin_x_dp);
                int32_t oy = blood_android_fixed16_dp(host->origin_y_dp);
                g_rp_last_tap_ns = 0uLL;
                g_rp_tap_candidate = false;
                blood_android_reset_pointer(host);
                if (!blood_android_dispatch_pinned(
                        host, BLOOD_ANDROID_EV_BLUR, 0u, ox, oy, now_ns, NULL, 0, false)) {
                    return 1;
                }
                return 1;
            }
            uint64_t wgen = host->window_gen;
            float x_dp = AMotionEvent_getX(ev, idx) / scale;
            float y_dp = AMotionEvent_getY(ev, idx) / scale;
            if (!blood_android_track_touch(host, token, queue, qgen, x_dp, y_dp, now_ns, false)) {
                return 1;
            }
            if (blood_android_input_valid(token, queue, qgen) == NULL ||
                host->active_pointer_id != ptr_id || host->window_gen != wgen) {
                return 1;
            }
            bool was_dragging = host->dragging;
            bool was_sliding = host->sliding;
            uint64_t last_move_ns = host->last_move_ns;
            float fling_velocity = 0.0f;
            if (was_dragging && now_ns >= last_move_ns &&
                (now_ns == last_move_ns || now_ns - last_move_ns <= 150000000uLL)) {
                fling_velocity = blood_android_vel_estimate(host, now_ns, y_dp);
            }
            bool clean_tap = g_rp_tap_candidate && !g_rp_tap_was_fling &&
                redspine_android_reader_fullscreen_is_active() &&
                now_ns >= g_rp_tap_down_ns && now_ns - g_rp_tap_down_ns <= 260000000uLL &&
                hypotf(x_dp - g_rp_tap_down_x, y_dp - g_rp_tap_down_y) <= 12.0f;
            float tap_x = g_rp_tap_down_x;
            float tap_y = g_rp_tap_down_y;
            g_rp_tap_candidate = false;
            g_rp_tap_was_fling = false;
            blood_android_reset_pointer(host);
            if (was_dragging) {
                g_rp_last_tap_ns = 0uLL;
                if (fabsf(fling_velocity) >= BLOOD_ANDROID_FLING_MIN_VELOCITY_DP_S) {
                    blood_android_fling_start(host, fling_velocity, now_ns);
                    if (host->fling_active) blood_android_post_frame(host);
                }
                return 1;
            }
            if (!was_dragging) {
                host->tap_was_sliding = was_sliding;
                if (!blood_android_dispatch_pinned(
                        host,
                        BLOOD_ANDROID_EV_UP,
                        0u,
                        blood_android_fixed16_dp(x_dp),
                        blood_android_fixed16_dp(y_dp),
                        now_ns,
                        NULL,
                        0,
                        false)) {
                    return 1;
                }
                host->tap_was_sliding = false;
            }
            if (!was_dragging && !was_sliding && clean_tap) {
                g_rp_last_tap_ns = now_ns;
                g_rp_last_tap_x = tap_x;
                g_rp_last_tap_y = tap_y;
            } else {
                g_rp_last_tap_ns = 0uLL;
            }
            return 1;
        }
        case AMOTION_EVENT_ACTION_CANCEL: {
            int32_t ox = blood_android_fixed16_dp(host->origin_x_dp);
            int32_t oy = blood_android_fixed16_dp(host->origin_y_dp);
            g_rp_last_tap_ns = 0uLL;
            g_rp_tap_candidate = false;
            g_rp_pinch_active = false;
            g_rp_dtap_drag = false;
            g_rp_dtap_pending = false;
            redspine_android_platform_reader_gesture_idle();
            blood_android_reset_pointer(host);
            if (!blood_android_dispatch_pinned(
                    host, BLOOD_ANDROID_EV_BLUR, 0u, ox, oy, now_ns, NULL, 0, false)) {
                return 1;
            }
            return 1;
        }
        case AMOTION_EVENT_ACTION_SCROLL: {
            if (count == 0) return 0;
            return blood_android_handle_scroll(host, token, queue, qgen, ev, scale, now_ns);
        }
        case AMOTION_EVENT_ACTION_HOVER_MOVE: {
            if (host->active_pointer_id >= 0 || count == 0) return 0;
            float x_dp = AMotionEvent_getX(ev, 0) / scale;
            float y_dp = AMotionEvent_getY(ev, 0) / scale;
            if (!blood_android_dispatch_pinned(
                    host,
                    BLOOD_ANDROID_EV_MOVE,
                    0u,
                    blood_android_fixed16_dp(x_dp),
                    blood_android_fixed16_dp(y_dp),
                    now_ns,
                    NULL,
                    0,
                    false)) {
                return 1;
            }
            return 1;
        }
        case AMOTION_EVENT_ACTION_HOVER_EXIT: {
            if (host->active_pointer_id >= 0) return 0;
            if (!blood_android_dispatch_pinned(
                    host, BLOOD_ANDROID_EV_MOVE, 0u, -16, -16, now_ns, NULL, 0, false)) {
                return 1;
            }
            return 1;
        }
        default:
            return 0;
    }
}

static uint32_t blood_android_map_mods(int32_t meta);

// Android character key codes name the unshifted key. Keep this mapping ahead of the named-key
// switch so ordinary text, shortcut chords, and releases all share one lowercase base key.
static int32_t blood_android_base_character(int32_t key_code) {
    if (key_code >= AKEYCODE_A && key_code <= AKEYCODE_Z) {
        return 'a' + (key_code - AKEYCODE_A);
    }
    if (key_code >= AKEYCODE_0 && key_code <= AKEYCODE_9) {
        return '0' + (key_code - AKEYCODE_0);
    }
    switch (key_code) {
        case AKEYCODE_SPACE:         return UI_KEY_SPACE;
        case AKEYCODE_GRAVE:         return '`';
        case AKEYCODE_MINUS:         return '-';
        case AKEYCODE_EQUALS:        return '=';
        case AKEYCODE_LEFT_BRACKET:  return '[';
        case AKEYCODE_RIGHT_BRACKET: return ']';
        case AKEYCODE_BACKSLASH:     return '\\';
        case AKEYCODE_SEMICOLON:     return ';';
        case AKEYCODE_APOSTROPHE:    return '\'';
        case AKEYCODE_SLASH:         return '/';
        case AKEYCODE_COMMA:         return ',';
        case AKEYCODE_PERIOD:        return '.';
        case AKEYCODE_AT:            return '@';
        case AKEYCODE_PLUS:          return '+';
        case AKEYCODE_STAR:          return '*';
        case AKEYCODE_POUND:         return '#';
        default:                     return 0;
    }
}

static int32_t blood_android_text_character(int32_t key_code, int32_t meta, int32_t base) {
    bool shifted = (meta & AMETA_SHIFT_ON) != 0;
    if (key_code >= AKEYCODE_A && key_code <= AKEYCODE_Z) {
        bool caps = (meta & AMETA_CAPS_LOCK_ON) != 0;
        return shifted != caps ? base - ('a' - 'A') : base;
    }
    if (!shifted) return base;
    if (key_code >= AKEYCODE_0 && key_code <= AKEYCODE_9) {
        static const char shifted_digits[] = ")!@#$%^&*(";
        return shifted_digits[key_code - AKEYCODE_0];
    }
    switch (base) {
        case '`':  return '~';
        case '-':   return '_';
        case '=':   return '+';
        case '[':   return '{';
        case ']':   return '}';
        case '\\': return '|';
        case ';':   return ':';
        case '\'': return '"';
        case '/':   return '?';
        case ',':   return '<';
        case '.':   return '>';
        default:    return base;
    }
}

static int blood_android_handle_character_key(
    BloodAndroidHost *host, const AInputEvent *ev, uint32_t kind, int32_t base) {
    int32_t key_code = AKeyEvent_getKeyCode(ev);
    int32_t meta = AKeyEvent_getMetaState(ev);
    uint32_t mods = blood_android_map_mods(meta);
    if (kind == BLOOD_ANDROID_EV_KEY && AKeyEvent_getRepeatCount(ev) > 0) {
        mods |= UI_MOD_REPEAT;
    }
    int32_t scan_code = AKeyEvent_getScanCode(ev);
    uint64_t now_ns = blood_android_event_ns(AKeyEvent_getEventTime(ev));

    // Space is a named key on every host. Other Ctrl/Meta/Alt chords are shortcuts, never text;
    // their key is the lowercase unshifted character even when Shift is held.
    bool shortcut = (mods & (UI_MOD_CMD | UI_MOD_CTRL | UI_MOD_OPT)) != 0u;
    if (kind == BLOOD_ANDROID_EV_KEY_UP || base == UI_KEY_SPACE || shortcut) {
        (void)blood_android_dispatch_pinned(
            host, kind, mods, base, scan_code, now_ns, NULL, 0, false);
    } else {
        int32_t ch = blood_android_text_character(key_code, meta, base);
        (void)blood_android_dispatch_pinned(
            host, BLOOD_ANDROID_EV_TEXT, mods, 0, ch, now_ns, NULL, 0, false);
    }
    return 1;
}

static uint32_t blood_android_map_mods(int32_t meta) {
    uint32_t mods = 0u;
    // Match pkg/ui/window/core.blood (Ctrl -> UI_MOD_CMD, Meta -> UI_MOD_CTRL on non-Apple hosts).
    if ((meta & AMETA_CTRL_ON) != 0)  mods |= UI_MOD_CMD;
    if ((meta & AMETA_SHIFT_ON) != 0) mods |= UI_MOD_SHIFT;
    if ((meta & AMETA_ALT_ON) != 0)   mods |= UI_MOD_OPT;
    if ((meta & AMETA_META_ON) != 0)  mods |= UI_MOD_CTRL;
    return mods;
}

static void blood_android_dispatch_key(
    BloodAndroidHost *host, const AInputEvent *ev, uint32_t kind, int32_t wire_key) {
    uint32_t mods = blood_android_map_mods(AKeyEvent_getMetaState(ev));
    if (kind == BLOOD_ANDROID_EV_KEY && AKeyEvent_getRepeatCount(ev) > 0) {
        mods |= UI_MOD_REPEAT;
    }
    int32_t scan_code = AKeyEvent_getScanCode(ev);
    uint64_t now_ns = blood_android_event_ns(AKeyEvent_getEventTime(ev));
    (void)blood_android_dispatch_pinned(
        host, kind, mods, wire_key, scan_code, now_ns, NULL, 0, false);
}

// Back reaches the app as Escape on the first DOWN, and that reply settles the whole press:
// Android goes back on an UP whose DOWN it also got, so DOWN, repeats and UP finish alike.
// `deliver` is false when the host cannot dispatch; a new press is then left to Android.
static int blood_android_handle_back(BloodAndroidHost *host, const AInputEvent *ev, bool deliver) {
    int32_t action = AKeyEvent_getAction(ev);
    if (action == AKEY_EVENT_ACTION_DOWN) {
        if (AKeyEvent_getRepeatCount(ev) == 0) {
            uint64_t qgen = host->input_queue_gen;
            host->key_handled = false;
            host->back_captured = false;
            if (deliver) {
                blood_android_dispatch_key(host, ev, BLOOD_ANDROID_EV_KEY, UI_KEY_ESCAPE);
            }
            if (host->input_queue != NULL && host->input_queue_gen == qgen && !host->trapped) {
                host->back_captured = host->key_handled;
            }
        }
        return host->back_captured ? 1 : 0;
    }
    if (action != AKEY_EVENT_ACTION_UP) return 0;
    if (host->back_captured) {
        // The DOWN was handled before the engine saw an Escape press, so don't dispatch a
        // lone key-up (it would force a redundant repaint while the transition is animating).
        host->back_captured = false;
        return 1;
    }
    // System Back may dismiss the IME while focus remains (API 33+ predictive
    // back and the IME collapse button bypass AInputQueue without a JNI
    // WindowInsets.Type.ime() observer, and are recovered by tapping the editor).
    if ((AKeyEvent_getFlags(ev) & AKEY_EVENT_FLAG_CANCELED) == 0) {
        blood_android_note_back_dismiss(host);
    }
    return 0;
}

static int blood_android_handle_key(BloodAndroidHost *host, const AInputEvent *ev) {
    int32_t action = AKeyEvent_getAction(ev);
    uint32_t kind = 0u;
    if (action == AKEY_EVENT_ACTION_DOWN) {
        kind = BLOOD_ANDROID_EV_KEY;
    } else if (action == AKEY_EVENT_ACTION_UP) {
        kind = BLOOD_ANDROID_EV_KEY_UP;
    } else {
        return 0;
    }

    int32_t key_code = AKeyEvent_getKeyCode(ev);
    int32_t base = blood_android_base_character(key_code);
    if (base != 0) {
        return blood_android_handle_character_key(host, ev, kind, base);
    }

    int32_t wire_key = 0;
    switch (key_code) {
        case AKEYCODE_ENTER:
        case AKEYCODE_NUMPAD_ENTER:
        case AKEYCODE_DPAD_CENTER:
        case AKEYCODE_BUTTON_A:     wire_key = UI_KEY_ENTER; break;
        case AKEYCODE_TAB:          wire_key = UI_KEY_TAB; break;
        case AKEYCODE_ESCAPE:       wire_key = UI_KEY_ESCAPE; break;
        case AKEYCODE_DEL:          wire_key = UI_KEY_BACKSPACE; break;
        case AKEYCODE_FORWARD_DEL:  wire_key = UI_KEY_DELETE; break;
        case AKEYCODE_DPAD_UP:      wire_key = UI_KEY_UP; break;
        case AKEYCODE_DPAD_DOWN:    wire_key = UI_KEY_DOWN; break;
        case AKEYCODE_DPAD_LEFT:    wire_key = UI_KEY_LEFT; break;
        case AKEYCODE_DPAD_RIGHT:   wire_key = UI_KEY_RIGHT; break;
        case AKEYCODE_PAGE_UP:      wire_key = UI_KEY_PAGE_UP; break;
        case AKEYCODE_PAGE_DOWN:    wire_key = UI_KEY_PAGE_DOWN; break;
        case AKEYCODE_VOLUME_UP:
            if (!redspine_android_reader_fullscreen_is_active()) return 0;
            wire_key = UI_KEY_F11; break;
        case AKEYCODE_VOLUME_DOWN:
            if (!redspine_android_reader_fullscreen_is_active()) return 0;
            wire_key = UI_KEY_F12; break;
        case AKEYCODE_BACK:         return blood_android_handle_back(host, ev, true);
        default:
            // Leave system keys (Home, Volume, etc.) unhandled for Android.
            return 0;
    }

    blood_android_dispatch_key(host, ev, kind, wire_key);
    return 1;
}

static int blood_android_handle_input_pinned(
    BloodAndroidHost *host,
    uint64_t token,
    AInputQueue *queue,
    uint64_t qgen,
    const AInputEvent *ev) {
    int32_t type = AInputEvent_getType(ev);
    if (type == AINPUT_EVENT_TYPE_MOTION) {
        return blood_android_handle_motion(host, token, queue, qgen, ev);
    }
    if (type == AINPUT_EVENT_TYPE_KEY) {
        return blood_android_handle_key(host, ev);
    }
    return 0;
}

static int blood_android_on_input(int fd, int events, void *data) {
    (void)fd;
    (void)events;
    uint64_t token = (uint64_t)(uintptr_t)data;
    BloodAndroidHost *host = blood_android_host_from_token(token);
    if (host == NULL || host->destroyed || host->input_queue == NULL) return 0;

    AInputQueue *queue = host->input_queue;
    uint64_t qgen = host->input_queue_gen;
    AInputEvent *ev = NULL;
    while (AInputQueue_getEvent(queue, &ev) >= 0) {
        host = blood_android_input_valid(token, queue, qgen);
        if (host == NULL) return 0;
        if (ev == NULL) continue;

        bool is_back = AInputEvent_getType(ev) == AINPUT_EVENT_TYPE_KEY &&
                       AKeyEvent_getKeyCode(ev) == AKEYCODE_BACK;
        bool is_back_up = is_back &&
                          AKeyEvent_getAction(ev) == AKEY_EVENT_ACTION_UP &&
                          (AKeyEvent_getFlags(ev) & AKEY_EVENT_FLAG_CANCELED) == 0;

        int32_t pre = AInputQueue_preDispatchEvent(queue, ev);
        host = blood_android_input_valid(token, queue, qgen);
        if (host == NULL) return 0;
        if (pre != 0) {
            if (is_back_up && !host->back_captured) {
                blood_android_note_back_dismiss(host);
            }
            ev = NULL;
            continue;
        }

        if (host->paused || host->stopped || host->trapped ||
            host->event_in_flight || host->configure_in_flight ||
            host->draining_retired || !host->configured ||
            host->pending_input_event != NULL) {
            if (AInputEvent_getType(ev) == AINPUT_EVENT_TYPE_KEY) {
                const char *reason = host->paused ? "paused" :
                    host->stopped ? "stopped" :
                    host->trapped ? "trapped" :
                    host->event_in_flight ? "event-in-flight" :
                    host->configure_in_flight ? "configure-in-flight" :
                    host->draining_retired ? "draining-retired" :
                    !host->configured ? "unconfigured" : "pending-input";
                __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
                    "native key dropped reason=%s keyCode=%d action=%d",
                    reason, AKeyEvent_getKeyCode(ev), AKeyEvent_getAction(ev));
            }
            int back_handled = is_back ? blood_android_handle_back(host, ev, false) : 0;
            AInputQueue_finishEvent(queue, ev, back_handled);
            ev = NULL;
            if (blood_android_input_valid(token, queue, qgen) == NULL) return 0;
            continue;
        }

        host->pending_input_event = ev;
        blood_android_pin(host);
        int handled = blood_android_handle_input_pinned(host, token, queue, qgen, ev);
        bool alive = blood_android_unpin(host);
        if (!alive) return 0;
        host = blood_android_input_valid(token, queue, qgen);
        if (host == NULL) return 0;

        if (host->pending_input_event == ev) {
            host->pending_input_event = NULL;
            AInputQueue_finishEvent(queue, ev, handled);
        }
        ev = NULL;
        if (blood_android_input_valid(token, queue, qgen) == NULL) return 0;
    }
    return 1;
}

// --- ANativeActivity lifecycle callbacks ---

static void blood_android_finish_pending_input(BloodAndroidHost *host, AInputQueue *queue) {
    if (host != NULL && queue != NULL && host->pending_input_event != NULL) {
        AInputEvent *pev = host->pending_input_event;
        host->pending_input_event = NULL;
        if (AInputEvent_getType(pev) == AINPUT_EVENT_TYPE_KEY) {
            __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
                "native key dropped reason=queue-destroyed keyCode=%d action=%d",
                AKeyEvent_getKeyCode(pev), AKeyEvent_getAction(pev));
        }
        AInputQueue_finishEvent(queue, pev, 0);
    }
}

static BloodAndroidHost *blood_android_host(ANativeActivity *activity) {
    return activity != NULL ? (BloodAndroidHost *)activity->instance : NULL;
}

static void blood_android_on_start(ANativeActivity *activity) {
    BloodAndroidHost *host = blood_android_host(activity);
    if (host == NULL || host->destroyed) return;
    blood_android_pin(host);
    host->stopped = false;
    if (host->window != NULL) {
        bool force = host->configure_pending && host->configure_force_resize;
        host->configure_pending = false;
        host->configure_force_resize = false;
        blood_android_configure_window_pinned(host, force);
    }
    (void)blood_android_unpin(host);
}

static void blood_android_on_resume(ANativeActivity *activity) {
    BloodAndroidHost *host = blood_android_host(activity);
    if (host == NULL || host->destroyed) return;
    blood_android_pin(host);
    bool was_paused = host->paused;
    host->paused = false;
    host->reduce_motion = blood_android_read_reduce_motion(host);
    if (was_paused) {
        blood_android_bump_keyboard_show_seq(host);
    }
    if (!host->stopped && host->window != NULL) {
        blood_android_configure_window_pinned(host, true);
    }
    (void)blood_android_sync_keyboard(host);
    (void)blood_android_unpin(host);
}

static void *blood_android_on_save_instance_state(ANativeActivity *activity, size_t *out_size) {
    if (out_size != NULL) *out_size = 0;
    BloodAndroidHost *host = blood_android_host(activity);
    if (host == NULL || out_size == NULL ||
        pthread_equal(host->ui_thread, pthread_self()) == 0) {
        return NULL;
    }
    blood_android_pin(host);
    void *result = NULL;
    if (host->destroyed || host->event_in_flight) {
        goto done;
    }
    if (host->handle == 0uLL) {
        if (host->saved_state == NULL || host->saved_state_len == 0) {
            goto done;
        }
        if (host->saved_state_len > BLOOD_ANDROID_MAX_SNAPSHOT_BYTES) {
            __android_log_print(
                ANDROID_LOG_ERROR,
                BLOOD_ANDROID_LOG_TAG,
                "Saved state exceeds snapshot limit (%zu > %u bytes)",
                host->saved_state_len,
                BLOOD_ANDROID_MAX_SNAPSHOT_BYTES);
            goto done;
        }
        uint8_t *copy = (uint8_t *)malloc(host->saved_state_len);
        if (copy == NULL) {
            __android_log_print(
                ANDROID_LOG_ERROR,
                BLOOD_ANDROID_LOG_TAG,
                "Out of memory copying saved state (%zu bytes)",
                host->saved_state_len);
            goto done;
        }
        memcpy(copy, host->saved_state, host->saved_state_len);
        *out_size = host->saved_state_len;
        result = copy;
        goto done;
    }
    if (host->trapped) {
        goto done;
    }
    uint64_t h = host->handle;
    uint64_t n = blood_android_snapshot(h, NULL, 0);
    if (host->destroyed || host->trapped || host->handle != h) {
        goto done;
    }
    if (blood_last_trap_code() != 0) {
        const char *msg = blood_last_trap_msg();
        __android_log_print(
            ANDROID_LOG_ERROR,
            BLOOD_ANDROID_LOG_TAG,
            "Snapshot size query failed: %s",
            msg != NULL ? msg : "");
        goto done;
    }
    if (n == 0uLL) {
        goto done;
    }
    if (n > BLOOD_ANDROID_MAX_SNAPSHOT_BYTES) {
        __android_log_print(
            ANDROID_LOG_ERROR,
            BLOOD_ANDROID_LOG_TAG,
            "Snapshot exceeds Binder limit (%llu > %u bytes); store larger state externally",
            (unsigned long long)n,
            BLOOD_ANDROID_MAX_SNAPSHOT_BYTES);
        goto done;
    }
    uint8_t *buf = (uint8_t *)malloc((size_t)n);
    if (buf == NULL) {
        __android_log_print(
            ANDROID_LOG_ERROR,
            BLOOD_ANDROID_LOG_TAG,
            "Out of memory allocating snapshot (%llu bytes)",
            (unsigned long long)n);
        goto done;
    }
    uint64_t got = blood_android_snapshot(h, buf, (size_t)n);
    if (host->destroyed || host->trapped || host->handle != h) {
        free(buf);
        goto done;
    }
    if (blood_last_trap_code() != 0) {
        const char *msg = blood_last_trap_msg();
        __android_log_print(
            ANDROID_LOG_ERROR,
            BLOOD_ANDROID_LOG_TAG,
            "Snapshot serialization failed: %s",
            msg != NULL ? msg : "");
        free(buf);
        goto done;
    }
    if (got != n) {
        __android_log_print(
            ANDROID_LOG_ERROR,
            BLOOD_ANDROID_LOG_TAG,
            "Snapshot size mismatch (got %llu bytes, expected %llu)",
            (unsigned long long)got,
            (unsigned long long)n);
        free(buf);
        goto done;
    }
    *out_size = (size_t)got;
    result = buf;
done:
    (void)blood_android_unpin(host);
    return result;
}

static void blood_android_on_pause(ANativeActivity *activity) {
    BloodAndroidHost *host = blood_android_host(activity);
    if (host == NULL || host->destroyed) return;
    blood_android_pin(host);
    host->paused = true;
    host->wants_frame = false;
    host->retry = false;
    host->keyboard_open = false;
    host->keyboard_dismissed = false;
    host->keyboard_shown_in_tap = false;
    host->keyboard_retry_show = false;
    host->keyboard_reset_seq++;
    blood_android_bump_keyboard_show_seq(host);
    blood_android_reset_pointer(host);
    (void)blood_android_unpin(host);
}

static void blood_android_on_stop(ANativeActivity *activity) {
    BloodAndroidHost *host = blood_android_host(activity);
    if (host == NULL || host->destroyed) return;
    blood_android_pin(host);
    host->stopped = true;
    host->wants_frame = false;
    host->retry = false;
    host->blur_pending = false;
    host->window_focused = false;
    host->wants_keyboard = false;
    host->keyboard_open = false;
    host->keyboard_dismissed = false;
    host->keyboard_shown_in_tap = false;
    host->keyboard_retry_show = false;
    host->keyboard_reset_seq++;
    blood_android_bump_keyboard_show_seq(host);
    blood_android_reset_pointer(host);
    (void)blood_android_unpin(host);
}

extern void redspine_android_platform_clear_activity(JNIEnv *env);

static void blood_android_on_destroy(ANativeActivity *activity) {
    BloodAndroidHost *host = blood_android_host(activity);
    if (host == NULL) return;
    blood_android_pin(host);
    activity->instance = NULL;
    blood_android_fonts_close(&host->fonts, activity->env);
    host->activity = NULL;
    blood_android_slot_release(host->frame_token);
    host->frame_token = 0uLL;
    blood_android_borrow_purge_host(host);
    host->destroyed = true;
    host->destroy_pending = true;
    host->stopped = true;
    host->paused = true;
    host->wants_frame = false;
    host->retry = false;
    host->configured = false;
    host->configure_pending = false;
    host->configure_force_resize = false;
    host->blur_pending = false;
    host->window_focused = false;
    host->wants_keyboard = false;
    host->keyboard_open = false;
    host->keyboard_dismissed = false;
    host->keyboard_shown_in_tap = false;
    host->keyboard_retry_show = false;
    host->keyboard_reset_seq++;
    blood_android_bump_keyboard_show_seq(host);
    ANativeWindow *old_win = host->window;
    host->window = NULL;
    blood_android_next_gen(&host->window_gen);
    blood_android_reset_pointer(host);
    blood_android_retire_renderer(host);
    if (old_win != NULL) {
        ANativeWindow_release(old_win);
    }
    AInputQueue *queue = host->input_queue;
    host->back_captured = false;
    if (queue != NULL) {
        host->input_queue = NULL;
        blood_android_next_gen(&host->input_queue_gen);
        blood_android_finish_pending_input(host, queue);
        AInputQueue_detachLooper(queue);
    }
    (void)blood_android_unpin(host);
    redspine_android_platform_clear_activity(activity->env);
}

static void blood_android_on_window_focus_changed(ANativeActivity *activity, int has_focus) {
    BloodAndroidHost *host = blood_android_host(activity);
    if (host == NULL || host->destroyed) return;
    blood_android_pin(host);
    if (has_focus == 0) {
        host->window_focused = false;
        host->keyboard_dismissed = false;
        host->keyboard_retry_show = false;
        host->keyboard_reset_seq++;
        blood_android_bump_keyboard_show_seq(host);
        host->keyboard_shown_in_tap = false;
        blood_android_reset_pointer(host);
        if (host->event_in_flight || host->configure_in_flight || host->draining_retired) {
            host->blur_pending = true;
        } else {
            host->blur_pending = false;
            (void)blood_android_dispatch_pinned(
                host, BLOOD_ANDROID_EV_BLUR, 0u, 0, 0, blood_android_mono_ns(), NULL, 0, true);
        }
    } else {
        bool was_focused = host->window_focused;
        host->window_focused = true;
        host->reduce_motion = blood_android_read_reduce_motion(host);
        host->blur_pending = false;
        if (!was_focused) {
            host->keyboard_dismissed = false;
            blood_android_bump_keyboard_show_seq(host);
            if (host->keyboard_open) {
                host->keyboard_retry_show = true;
            }
        }
        (void)blood_android_dispatch_pinned(
            host, BLOOD_ANDROID_EV_FOCUS, 0u, 0, 0, blood_android_mono_ns(), NULL, 0, false);
        (void)blood_android_sync_keyboard(host);
    }
    (void)blood_android_unpin(host);
}

static void blood_android_on_native_window_created(ANativeActivity *activity, ANativeWindow *window) {
    BloodAndroidHost *host = blood_android_host(activity);
    if (host == NULL || host->destroyed || window == NULL) return;
    blood_android_pin(host);
    ANativeWindow *old_win = host->window;
    host->window = NULL;
    blood_android_next_gen(&host->window_gen);
    blood_android_retire_renderer(host);
    ANativeWindow_acquire(window);
    host->window = window;
    host->configured = false;
    host->wants_frame = false;
    host->retry = false;
    host->blur_pending = false;
    if (!host->trapped) {
        // Defer through unpin so any retired renderer for the previous window finishes
        // destroying before the new renderer is created.
        host->configure_pending = true;
        host->configure_force_resize = true;
    }
    if (old_win != NULL) {
        blood_android_reset_surface_keyboard(host);
        ANativeWindow_release(old_win);
    }
    (void)blood_android_unpin(host);
}

static void blood_android_on_native_window_resized(ANativeActivity *activity, ANativeWindow *window) {
    BloodAndroidHost *host = blood_android_host(activity);
    if (host == NULL || host->destroyed || host->window != window) return;
    blood_android_pin(host);
    blood_android_configure_window_pinned(host, false);
    (void)blood_android_unpin(host);
}

static void blood_android_on_native_window_redraw_needed(ANativeActivity *activity, ANativeWindow *window) {
    BloodAndroidHost *host = blood_android_host(activity);
    if (host == NULL || host->destroyed || host->window != window) return;
    blood_android_pin(host);
    blood_android_configure_window_pinned(host, true);
    (void)blood_android_unpin(host);
}

static void blood_android_on_native_window_destroyed(ANativeActivity *activity, ANativeWindow *window) {
    BloodAndroidHost *host = blood_android_host(activity);
    if (host == NULL || host->window != window || window == NULL) return;
    blood_android_pin(host);
    ANativeWindow *old_win = host->window;
    blood_android_next_gen(&host->window_gen);
    host->window = NULL;
    host->configured = false;
    host->blur_pending = false;
    host->configure_pending = false;
    host->configure_force_resize = false;
    host->wants_frame = false;
    host->retry = false;
    blood_android_reset_surface_keyboard(host);
    blood_android_reset_pointer(host);
    blood_android_retire_renderer(host);
    if (old_win != NULL) {
        ANativeWindow_release(old_win);
    }
    (void)blood_android_unpin(host);
}

static void blood_android_on_input_queue_created(ANativeActivity *activity, AInputQueue *queue) {
    BloodAndroidHost *host = blood_android_host(activity);
    if (host == NULL || host->destroyed || queue == NULL) return;
    if (host->input_queue == queue) return;
    blood_android_pin(host);
    if (host->input_queue != NULL && host->input_queue != queue) {
        AInputQueue *old_queue = host->input_queue;
        host->input_queue = NULL;
        host->back_captured = false;
        blood_android_next_gen(&host->input_queue_gen);
        blood_android_finish_pending_input(host, old_queue);
        AInputQueue_detachLooper(old_queue);
        if (host->destroyed || host->input_queue != NULL) {
            (void)blood_android_unpin(host);
            return;
        }
    }
    host->back_captured = false;
    blood_android_next_gen(&host->input_queue_gen);
    host->input_queue = queue;
    if (host->looper == NULL) {
        host->looper = ALooper_forThread();
    }
    if (host->looper != NULL) {
        ALooper *looper = host->looper;
        uint64_t token = host->frame_token;
        AInputQueue_attachLooper(
            queue,
            looper,
            ALOOPER_POLL_CALLBACK,
            blood_android_on_input,
            (void *)(uintptr_t)token);
    }
    (void)blood_android_unpin(host);
}

static void blood_android_on_input_queue_destroyed(ANativeActivity *activity, AInputQueue *queue) {
    BloodAndroidHost *host = blood_android_host(activity);
    if (host != NULL) {
        blood_android_pin(host);
        if (queue != NULL && host->input_queue == queue) {
            host->input_queue = NULL;
            host->back_captured = false;
            blood_android_next_gen(&host->input_queue_gen);
            blood_android_finish_pending_input(host, queue);
        }
    }
    if (queue != NULL) {
        AInputQueue_detachLooper(queue);
    }
    if (host != NULL) {
        (void)blood_android_unpin(host);
    }
}

static void blood_android_on_content_rect_changed(ANativeActivity *activity, const ARect *rect) {
    (void)activity;
    (void)rect;
}

static void blood_android_on_configuration_changed(ANativeActivity *activity) {
    BloodAndroidHost *host = blood_android_host(activity);
    if (host == NULL || host->destroyed) return;
    blood_android_pin(host);
    if (host->config != NULL && activity->assetManager != NULL) {
        AConfiguration_fromAssetManager(host->config, activity->assetManager);
    }
    if (!host->destroyed) {
        blood_android_configure_window_pinned(host, false);
    }
    (void)blood_android_unpin(host);
}

extern void redspine_android_imgq_clear(void);

static void blood_android_on_low_memory(ANativeActivity *activity) {
    (void)activity;
    redspine_android_imgq_clear();
}

// JNI bridge called from RedspineActivity's OnApplyWindowInsetsListener (after a view
// traversal) so Blood re-reads the cached insets even when the surface dimensions did not
// change: keyboard/IME, system bars, cutout and fold/split-screen inset updates.
static void blood_android_notify_insets_changed(void) {
    uint64_t tokens[UI_MAX_WINDOWS];
    uint32_t n = 0u;
    pthread_mutex_lock(&g_slot_mu);
    for (uint32_t i = 0u; i < UI_MAX_WINDOWS; i++) {
        if (g_host_slots[i].host != NULL && g_host_slots[i].gen != 0u) {
            tokens[n++] = ((uint64_t)g_host_slots[i].gen << 32) | (uint64_t)(i + 1u);
        }
    }
    pthread_mutex_unlock(&g_slot_mu);
    for (uint32_t i = 0u; i < n; i++) {
        BloodAndroidHost *host = blood_android_host_from_token(tokens[i]);
        if (host == NULL) continue;
        blood_android_pin(host);
        if (!host->destroyed && !host->stopped && !host->trapped && host->configured &&
            !host->paused && host->window != NULL && !host->event_in_flight) {
            (void)blood_android_dispatch_pinned(
                host,
                BLOOD_ANDROID_EV_TICK,
                0u,
                0,
                0,
                blood_android_mono_ns(),
                NULL,
                0,
                false);
        }
        (void)blood_android_unpin(host);
    }
}

static void blood_android_jni_insets_changed(JNIEnv *env, jobject thiz) {
    (void)env;
    (void)thiz;
    blood_android_notify_insets_changed();
}

// JNI fallback for Back delivered through Activity.onBackPressed(), e.g. when the native
// key path was busy during a resize/configuration or the raw key was not consumed. Dispatch
// it as the same Escape key press the native input path uses and report whether the app took it.
static jboolean blood_android_jni_back_pressed(JNIEnv *env, jobject thiz) {
    (void)env;
    (void)thiz;
    uint64_t tokens[UI_MAX_WINDOWS];
    uint32_t n = 0u;
    pthread_mutex_lock(&g_slot_mu);
    for (uint32_t i = 0u; i < UI_MAX_WINDOWS; i++) {
        if (g_host_slots[i].host != NULL && g_host_slots[i].gen != 0u) {
            tokens[n++] = ((uint64_t)g_host_slots[i].gen << 32) | (uint64_t)(i + 1u);
        }
    }
    pthread_mutex_unlock(&g_slot_mu);
    jboolean handled = JNI_FALSE;
    for (uint32_t i = 0u; i < n; i++) {
        BloodAndroidHost *host = blood_android_host_from_token(tokens[i]);
        if (host == NULL) continue;
        blood_android_pin(host);
        if (!host->destroyed && !host->stopped && !host->trapped && host->configured &&
            !host->paused && host->window != NULL && host->handle != 0uLL &&
            !host->event_in_flight && !host->configure_in_flight &&
            !host->draining_retired) {
            host->key_handled = false;
            bool alive = blood_android_dispatch_pinned(
                host,
                BLOOD_ANDROID_EV_KEY,
                0u,
                UI_KEY_ESCAPE,
                0,
                blood_android_mono_ns(),
                NULL,
                0,
                false);
            if (alive && host->key_handled && !host->trapped) {
                // Back navigation is handled on the key press; skip a synthetic key-up repaint.
                handled = JNI_TRUE;
                (void)blood_android_unpin(host);
                break;
            }
        }
        (void)blood_android_unpin(host);
    }
    return handled;
}

static BloodAndroidHost *blood_android_jni_editor_host(JNIEnv *env, jobject thiz) {
    (void)env;
    (void)thiz;
    uint64_t tokens[UI_MAX_WINDOWS];
    uint32_t n = 0u;
    pthread_mutex_lock(&g_slot_mu);
    for (uint32_t i = 0u; i < UI_MAX_WINDOWS; i++) {
        if (g_host_slots[i].host != NULL && g_host_slots[i].gen != 0u) {
            tokens[n++] = ((uint64_t)g_host_slots[i].gen << 32) | (uint64_t)(i + 1u);
        }
    }
    pthread_mutex_unlock(&g_slot_mu);
    for (uint32_t i = 0u; i < n; i++) {
        BloodAndroidHost *host = blood_android_host_from_token(tokens[i]);
        if (host == NULL) continue;
        blood_android_pin(host);
        bool live = !host->destroyed && !host->stopped && !host->trapped && host->configured &&
            !host->paused && host->window != NULL && host->handle != 0uLL &&
            !host->event_in_flight && !host->configure_in_flight && !host->draining_retired;
        if (live) return host;
        (void)blood_android_unpin(host);
    }
    return NULL;
}

static void blood_android_jni_editor_flush(BloodAndroidHost *host) {
    if (host == NULL || !host->editor_valid || !host->editor_dirty || host->editor_batch_depth != 0u) return;
    if (blood_android_jni_editor_state(host, host->editor_field,
            host->editor_value_len > 0u ? host->editor_value : NULL,
            host->editor_value_len, host->editor_sel_start, host->editor_sel_end)) {
        host->editor_dirty = false;
    }
}

static jint blood_android_utf8_next(const uint8_t *s, size_t len, size_t *pos) {
    size_t i = *pos;
    if (i >= len) return 0;
    uint8_t b0 = s[i++];
    uint32_t cp = 0xFFFDu;
    if (b0 < 0x80u) {
        cp = b0;
    } else if ((b0 & 0xE0u) == 0xC0u && i < len) {
        uint8_t b1 = s[i];
        if ((b1 & 0xC0u) == 0x80u) {
            cp = ((uint32_t)(b0 & 0x1Fu) << 6) | (uint32_t)(b1 & 0x3Fu);
            i += 1u;
            if (cp < 0x80u) cp = 0xFFFDu;
        }
    } else if ((b0 & 0xF0u) == 0xE0u && i + 1u < len) {
        uint8_t b1 = s[i], b2 = s[i + 1u];
        if ((b1 & 0xC0u) == 0x80u && (b2 & 0xC0u) == 0x80u) {
            cp = ((uint32_t)(b0 & 0x0Fu) << 12) | ((uint32_t)(b1 & 0x3Fu) << 6) | (uint32_t)(b2 & 0x3Fu);
            i += 2u;
            if (cp < 0x800u || (cp >= 0xD800u && cp <= 0xDFFFu)) cp = 0xFFFDu;
        }
    } else if ((b0 & 0xF8u) == 0xF0u && i + 2u < len) {
        uint8_t b1 = s[i], b2 = s[i + 1u], b3 = s[i + 2u];
        if ((b1 & 0xC0u) == 0x80u && (b2 & 0xC0u) == 0x80u && (b3 & 0xC0u) == 0x80u) {
            cp = ((uint32_t)(b0 & 0x07u) << 18) | ((uint32_t)(b1 & 0x3Fu) << 12) |
                 ((uint32_t)(b2 & 0x3Fu) << 6) | (uint32_t)(b3 & 0x3Fu);
            i += 3u;
            if (cp < 0x10000u || cp > 0x10FFFFu) cp = 0xFFFDu;
        }
    }
    *pos = i;
    return (jint)cp;
}

static void blood_android_jni_editor_select(JNIEnv *env, jobject thiz, jint anchor, jint caret) {
    BloodAndroidHost *host = blood_android_jni_editor_host(env, thiz);
    int32_t a = anchor < 0 ? 0 : anchor;
    int32_t c = caret < 0 ? 0 : caret;
    if (host == NULL) {
        __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
            "ime select dropped reason=no-host a=%d c=%d", a, c);
        return;
    }
    if (!host->destroyed && !host->stopped && !host->trapped && host->configured &&
        !host->paused && host->window != NULL && host->handle != 0uLL &&
        !host->event_in_flight && !host->configure_in_flight && !host->draining_retired) {
        host->editor_batch_depth++;
        (void)blood_android_dispatch_pinned(host, BLOOD_ANDROID_EV_SELECT, 0u, a, c,
            blood_android_mono_ns(), NULL, 0, false);
        if (host->editor_batch_depth > 0u) host->editor_batch_depth--;
        blood_android_jni_editor_flush(host);
    } else {
        __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
            "ime select dropped reason=host-unavailable a=%d c=%d", a, c);
    }
    (void)blood_android_unpin(host);
}

static void blood_android_jni_editor_replace(
    JNIEnv *env, jobject thiz, jint start, jint end, jbyteArray insert_utf8) {
    uint8_t *bytes = NULL;
    size_t len = 0u;
    if (insert_utf8 != NULL) {
        jsize n = (*env)->GetArrayLength(env, insert_utf8);
        if (n > 0) {
            if (n > (16 << 20)) {
                __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
                    "ime replace dropped reason=too-large len=%d", (int)n);
                return;
            }
            bytes = (uint8_t *)malloc((size_t)n);
            if (bytes == NULL) {
                __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
                    "ime replace dropped reason=alloc-failed len=%d", (int)n);
                return;
            }
            (*env)->GetByteArrayRegion(env, insert_utf8, 0, n, (jbyte *)bytes);
            if (blood_android_jni_clear_exception(env)) {
                __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
                    "ime replace dropped reason=jni-read-failed len=%d", (int)n);
                free(bytes);
                return;
            }
            len = (size_t)n;
        }
    }
    BloodAndroidHost *host = blood_android_jni_editor_host(env, thiz);
    if (host == NULL) {
        __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
            "ime replace dropped reason=no-host start=%d end=%d len=%zu",
            (int)start, (int)end, len);
        free(bytes);
        return;
    }
    int32_t a = start < 0 ? 0 : start;
    int32_t e = end < start ? a : end;
    if (!host->destroyed && !host->stopped && !host->trapped && host->configured &&
        !host->paused && host->window != NULL && host->handle != 0uLL &&
        !host->event_in_flight && !host->configure_in_flight && !host->draining_retired) {
        host->editor_batch_depth++;
        if (!host->editor_valid || host->editor_sel_start != a || host->editor_sel_end != e) {
            (void)blood_android_dispatch_pinned(host, BLOOD_ANDROID_EV_SELECT, 0u, a, e,
                blood_android_mono_ns(), NULL, 0, false);
        }
        if (len > 0u) {
            size_t pos = 0u;
            int guard = 0;
            while (pos < len && guard < 4096) {
                guard++;
                jint cp = blood_android_utf8_next(bytes, len, &pos);
                if (cp <= 0) continue;
                if (cp < 32 && cp != 9) continue;
                (void)blood_android_dispatch_pinned(host, BLOOD_ANDROID_EV_TEXT, 0u, 0, cp,
                    blood_android_mono_ns(), NULL, 0, false);
                if (host->destroyed || host->trapped) break;
            }
        } else if (e > a) {
            (void)blood_android_dispatch_pinned(host, BLOOD_ANDROID_EV_KEY, 0u, UI_KEY_BACKSPACE, 0,
                blood_android_mono_ns(), NULL, 0, false);
        }
        if (host->editor_batch_depth > 0u) host->editor_batch_depth--;
        blood_android_jni_editor_flush(host);
    } else {
        __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
            "ime replace dropped reason=host-unavailable start=%d end=%d len=%zu",
            a, e, len);
    }
    (void)blood_android_unpin(host);
    free(bytes);
}

static void blood_android_jni_editor_key(JNIEnv *env, jobject thiz, jint key_code) {
    BloodAndroidHost *host = blood_android_jni_editor_host(env, thiz);
    if (host == NULL) {
        __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
            "ime key dropped reason=no-host keyCode=%d", (int)key_code);
        return;
    }
    if (!host->destroyed && !host->stopped && !host->trapped && host->configured &&
        !host->paused && host->window != NULL && host->handle != 0uLL &&
        !host->event_in_flight && !host->configure_in_flight && !host->draining_retired) {
        host->editor_batch_depth++;
        if (key_code == 13) {
            (void)blood_android_dispatch_pinned(host, BLOOD_ANDROID_EV_KEY, 0u, UI_KEY_ENTER, 0,
                blood_android_mono_ns(), NULL, 0, false);
        }
        if (host->editor_batch_depth > 0u) host->editor_batch_depth--;
        blood_android_jni_editor_flush(host);
    } else {
        __android_log_print(ANDROID_LOG_DEBUG, REDSPINE_INPUT_LOG_TAG,
            "ime key dropped reason=host-unavailable keyCode=%d", (int)key_code);
    }
    (void)blood_android_unpin(host);
}

extern void redspine_android_platform_set_vm(JavaVM *vm);
extern void redspine_android_platform_set_activity(JNIEnv *env, jobject activity);
extern void redspine_android_platform_clear_activity(JNIEnv *env);

BLOOD_ANDROID_EXPORT void ANativeActivity_onCreate(
    ANativeActivity *activity, void *saved_state, size_t saved_state_size) {
    if (activity == NULL || activity->callbacks == NULL) return;
    if (activity->vm != NULL) redspine_android_platform_set_vm(activity->vm);
    if (activity->env != NULL && activity->clazz != NULL) {
        redspine_android_platform_set_activity(activity->env, activity->clazz);
        // NativeActivity loads the shared library outside our subclass's class loader, so
        // register the inset-listener callback explicitly against this Activity class.
        jclass activity_cls = (*activity->env)->GetObjectClass(activity->env, activity->clazz);
        if (activity_cls != NULL) {
            JNINativeMethod inset_methods[6] = {
                { (char *)"rpNativeInsetsChanged", (char *)"()V", (void *)blood_android_jni_insets_changed },
                { (char *)"rpNativeBackPressed", (char *)"()Z", (void *)blood_android_jni_back_pressed },
                { (char *)"rpNativeA11yAction", (char *)"(JI)Z", (void *)blood_android_jni_a11y_action },
                { (char *)"rpNativeEditorSelect", (char *)"(II)V", (void *)blood_android_jni_editor_select },
                { (char *)"rpNativeEditorReplace", (char *)"(II[B)V", (void *)blood_android_jni_editor_replace },
                { (char *)"rpNativeEditorKey", (char *)"(I)V", (void *)blood_android_jni_editor_key }
            };
            if ((*activity->env)->RegisterNatives(activity->env, activity_cls, inset_methods, 6) != JNI_OK) {
                __android_log_print(ANDROID_LOG_ERROR, BLOOD_ANDROID_LOG_TAG,
                    "RegisterNatives failed for RedspineActivity callbacks");
                (*activity->env)->ExceptionClear(activity->env);
            }
            (*activity->env)->DeleteLocalRef(activity->env, activity_cls);
        } else {
            (*activity->env)->ExceptionClear(activity->env);
        }
    }

    BloodAndroidHost *host = (BloodAndroidHost *)calloc(1, sizeof(*host));
    if (host == NULL) {
        __android_log_print(ANDROID_LOG_ERROR, BLOOD_ANDROID_LOG_TAG, "Out of memory allocating host");
        return;
    }

    host->frame_token = blood_android_slot_alloc(host);
    if (host->frame_token == 0uLL) {
        __android_log_print(ANDROID_LOG_ERROR, BLOOD_ANDROID_LOG_TAG, "Active host table full");
        free(host);
        return;
    }

    if (saved_state != NULL && saved_state_size > 0) {
        if (saved_state_size <= BLOOD_ANDROID_MAX_SNAPSHOT_BYTES) {
            host->saved_state = (uint8_t *)malloc(saved_state_size);
            if (host->saved_state != NULL) {
                memcpy(host->saved_state, saved_state, saved_state_size);
                host->saved_state_len = saved_state_size;
            } else {
                __android_log_print(
                    ANDROID_LOG_ERROR,
                    BLOOD_ANDROID_LOG_TAG,
                    "Out of memory copying initial saved state (%zu bytes)",
                    saved_state_size);
            }
        } else {
            __android_log_print(
                ANDROID_LOG_ERROR,
                BLOOD_ANDROID_LOG_TAG,
                "Ignoring oversized saved state (%zu > %u bytes)",
                saved_state_size,
                BLOOD_ANDROID_MAX_SNAPSHOT_BYTES);
        }
    }

    host->config = AConfiguration_new();
    if (host->config != NULL && activity->assetManager != NULL) {
        AConfiguration_fromAssetManager(host->config, activity->assetManager);
    }

    host->activity = activity;
    host->ui_thread = pthread_self();
    host->looper = ALooper_forThread();
    host->choreographer = AChoreographer_getInstance();
    host->window_gen = 1uLL;
    host->input_queue_gen = 1uLL;
    host->stopped = true;
    host->paused = true;
    host->active_pointer_id = -1;
    host->scale = blood_android_read_scale(host->config);

    activity->instance = host;
    host->reduce_motion = blood_android_read_reduce_motion(host);
    activity->callbacks->onStart = blood_android_on_start;
    activity->callbacks->onResume = blood_android_on_resume;
    activity->callbacks->onSaveInstanceState = blood_android_on_save_instance_state;
    activity->callbacks->onPause = blood_android_on_pause;
    activity->callbacks->onStop = blood_android_on_stop;
    activity->callbacks->onDestroy = blood_android_on_destroy;
    activity->callbacks->onWindowFocusChanged = blood_android_on_window_focus_changed;
    activity->callbacks->onNativeWindowCreated = blood_android_on_native_window_created;
    activity->callbacks->onNativeWindowResized = blood_android_on_native_window_resized;
    activity->callbacks->onNativeWindowRedrawNeeded = blood_android_on_native_window_redraw_needed;
    activity->callbacks->onNativeWindowDestroyed = blood_android_on_native_window_destroyed;
    activity->callbacks->onInputQueueCreated = blood_android_on_input_queue_created;
    activity->callbacks->onInputQueueDestroyed = blood_android_on_input_queue_destroyed;
    activity->callbacks->onContentRectChanged = blood_android_on_content_rect_changed;
    activity->callbacks->onConfigurationChanged = blood_android_on_configuration_changed;
    activity->callbacks->onLowMemory = blood_android_on_low_memory;

    BloodAndroidRendererOps ops;
    if (blood_android_copy_renderer_ops(&ops) &&
        ops.on_activity_create != NULL &&
        activity->vm != NULL) {
        ops.on_activity_create(activity->vm);
    }
}

#ifdef BLOOD_ANDROID_VIEW
#include "view_jni.inc"
#endif
