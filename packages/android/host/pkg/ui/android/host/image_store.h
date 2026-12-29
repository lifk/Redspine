#pragma once

#include <stdint.h>
#include <stdlib.h>
#include <string.h>

// The activity owns the pixels, not the swapchain. Only its event thread accesses
// this table. Bound both the number of IDs and the packed copy per frame slot.
#define ANDROID_IMAGE_SLOTS 1024u
#define ANDROID_IMAGE_BYTES (160u * 1024u * 1024u)

typedef struct AndroidImage {
    uint8_t *rgba;
    uint32_t width, height;
} AndroidImage;

typedef struct AndroidImages {
    AndroidImage slots[ANDROID_IMAGE_SLOTS];
    uint64_t slot_gen[ANDROID_IMAGE_SLOTS];
    uint32_t bytes;
    uint64_t generation;
} AndroidImages;

static inline uint32_t android_image_bytes(AndroidImage image) {
    return image.width * image.height * 4u;
}

static inline uint32_t android_image_put(AndroidImages *images, uint64_t id,
    const uint8_t *rgba, uint64_t len, uint64_t w, uint64_t h) {
    if (!rgba || !w || !h || w > 16384 || h > 16384 || len != w * h * 4 || id > ANDROID_IMAGE_SLOTS) return 0;
    if (!id) {
        for (id = 1; id <= ANDROID_IMAGE_SLOTS; id++) {
            if (!images->slots[id - 1].rgba) break;
        }
        if (id > ANDROID_IMAGE_SLOTS) return 0;
    } else if (!images->slots[id - 1].rgba) return 0;
    AndroidImage *slot = &images->slots[id - 1];
    uint32_t other = images->bytes - android_image_bytes(*slot);
    if (len > ANDROID_IMAGE_BYTES - other) return 0;
    uint8_t *copy = malloc(len);
    if (!copy) return 0;
    memcpy(copy, rgba, len);
    free(slot->rgba);
    *slot = (AndroidImage){ copy, (uint32_t)w, (uint32_t)h };
    images->bytes = other + (uint32_t)len;
    images->generation++;
    images->slot_gen[id - 1] = images->generation;
    return (uint32_t)id;
}

// Store/replace pixels at an explicit slot id, including an initially empty slot.
// Used for external texture slots reserved at the high end of the image table.
static inline uint32_t android_image_put_slot(AndroidImages *images, uint64_t id,
    const uint8_t *rgba, uint64_t len, uint64_t w, uint64_t h) {
    if (!images || !rgba || !w || !h || w > 16384 || h > 16384 || len != w * h * 4 ||
        id == 0 || id > ANDROID_IMAGE_SLOTS) return 0;
    AndroidImage *slot = &images->slots[id - 1];
    uint32_t other = images->bytes - android_image_bytes(*slot);
    if (len > ANDROID_IMAGE_BYTES - other) return 0;
    uint8_t *copy = malloc((size_t)len);
    if (!copy) return 0;
    memcpy(copy, rgba, (size_t)len);
    free(slot->rgba);
    *slot = (AndroidImage){ copy, (uint32_t)w, (uint32_t)h };
    images->bytes = other + (uint32_t)len;
    images->generation++;
    images->slot_gen[id - 1] = images->generation;
    return (uint32_t)id;
}

// Adopt an already-allocated RGBA buffer (from the async image worker). Takes
// ownership of rgba in every case, including validation failure.
static inline uint32_t android_image_put_slot_owned(AndroidImages *images, uint64_t id,
    uint8_t *rgba, uint64_t len, uint64_t w, uint64_t h) {
    if (!images || !rgba || !w || !h || w > 16384 || h > 16384 || len != w * h * 4 ||
        id == 0 || id > ANDROID_IMAGE_SLOTS) {
        free(rgba);
        return 0;
    }
    AndroidImage *slot = &images->slots[id - 1];
    uint32_t other = images->bytes - android_image_bytes(*slot);
    if (len > ANDROID_IMAGE_BYTES - other) {
        free(rgba);
        return 0;
    }
    free(slot->rgba);
    *slot = (AndroidImage){ rgba, (uint32_t)w, (uint32_t)h };
    images->bytes = other + (uint32_t)len;
    images->generation++;
    images->slot_gen[id - 1] = images->generation;
    return (uint32_t)id;
}

static inline uint64_t android_image_release(AndroidImages *images, uint64_t id) {
    if (!id || id > ANDROID_IMAGE_SLOTS) return 0;
    AndroidImage *slot = &images->slots[id - 1];
    if (!slot->rgba) return 0;
    images->bytes -= android_image_bytes(*slot);
    free(slot->rgba);
    *slot = (AndroidImage){0};
    images->generation++;
    images->slot_gen[id - 1] = images->generation;
    return 1;
}
