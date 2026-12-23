/* Bridge for the Blood cdylib version script: native_activity.c is compiled with
 * -DANativeActivity_onCreate=blood_redspine_native_activity_on_create so the host
 * entry stays internal while the Blood @export owns the public APK symbol. */
#include <stddef.h>
#include <stdint.h>

extern void blood_redspine_native_activity_on_create(void *activity, void *saved_state,
                                                     size_t saved_state_size);

void blood_redspine_activity_entry(uint64_t activity, uint64_t saved_state,
                                   uint64_t saved_state_size) {
    blood_redspine_native_activity_on_create((void *)(uintptr_t)activity,
                                             (void *)(uintptr_t)saved_state,
                                             (size_t)saved_state_size);
}
