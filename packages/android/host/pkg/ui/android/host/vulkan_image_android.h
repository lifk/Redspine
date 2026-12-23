// Internal Vulkan 1.1 RGBA8 texture upload and sampled image-pass module for
// `vulkan_android.c`. All functions are hidden (`BLOOD_VK_INTERNAL`); callers must
// define `VK_NO_PROTOTYPES` before including this header.
//
// Ownership and synchronization contract:
// - Not internally synchronized; serialize all calls on the owning renderer thread.
// - `blood_vk_image_upload` / `blood_vk_image_release` only mutate CPU state; GPU
//   resources are created, resized, uploaded and destroyed in `blood_vk_image_prepare`.
// - The caller must wait for every frame slot's in-flight fence before `prepare` when
//   `blood_vk_image_has_work` is true, so no in-flight frame samples a texture that is
//   being recreated or cleared.
// - `blood_vk_image_record_upload` must be recorded outside any active render pass
//   (before `vkCmdBeginRenderPass`).
// - `blood_vk_image_commit_submit` must be called only after `vkQueueSubmit` returns
//   `VK_SUCCESS`; on acquire/record/submit failure, pending CPU pixels remain queued for
//   the next attempt.
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <vulkan/vulkan.h>

#include "../../ui_host_abi.h"

#ifdef __cplusplus
extern "C" {
#endif

#define BLOOD_VK_IMAGE_FRAMES      2u
#define BLOOD_VK_IMAGE_BUCKETS     512u
#define BLOOD_VK_IMAGE_MAX         32u
#define BLOOD_VK_IMAGE_MAX_INSTS   4096u
#define BLOOD_VK_IMAGE_MAX_PIXELS  8388608u
#ifndef BLOOD_VK_LOG_TAG
#define BLOOD_VK_LOG_TAG           "BloodAndroid"
#endif

#if defined(__GNUC__) || defined(__clang__)
#define BLOOD_VK_INTERNAL __attribute__((visibility("hidden")))
#else
#define BLOOD_VK_INTERNAL
#endif

#define BLOOD_VK_IMAGE_FNS(X)                                                     \
    X(CreateImage) X(DestroyImage) X(GetImageMemoryRequirements) X(BindImageMemory) \
    X(CreateImageView) X(DestroyImageView) X(CreateSampler) X(DestroySampler)     \
    X(CreateBuffer) X(DestroyBuffer) X(GetBufferMemoryRequirements)               \
    X(AllocateMemory) X(FreeMemory) X(BindBufferMemory) X(MapMemory) X(UnmapMemory) \
    X(CreateDescriptorSetLayout) X(DestroyDescriptorSetLayout)                    \
    X(CreateDescriptorPool) X(DestroyDescriptorPool)                              \
    X(AllocateDescriptorSets) X(UpdateDescriptorSets)                             \
    X(CreatePipelineLayout) X(DestroyPipelineLayout)                              \
    X(CreateShaderModule) X(DestroyShaderModule)                                  \
    X(CreateGraphicsPipelines) X(DestroyPipeline)                                 \
    X(CmdPipelineBarrier) X(CmdCopyBufferToImage)                                 \
    X(CmdBindPipeline) X(CmdPushConstants)                                        \
    X(CmdBindDescriptorSets) X(CmdBindVertexBuffers) X(CmdDraw)

typedef struct BloodVkImage BloodVkImage;

typedef struct BloodVkImageVk {
    VkDevice device;
    VkPhysicalDeviceMemoryProperties mem_props;
#define BLOOD_VK_IMAGE_FIELD(s) PFN_vk##s s;
    BLOOD_VK_IMAGE_FNS(BLOOD_VK_IMAGE_FIELD)
#undef BLOOD_VK_IMAGE_FIELD
} BloodVkImageVk;

typedef struct BloodVkImagePush {
    float viewport_dp[2];
    float scale;
    uint32_t flags;
} BloodVkImagePush;

_Static_assert(sizeof(BloodVkImagePush) == 16u, "BloodVkImagePush must be 16 bytes");

typedef struct BloodVkImageFramePrep {
    uint32_t total_images;
    uint32_t band_counts[BLOOD_VK_IMAGE_BUCKETS];
    bool has_upload;
    bool device_lost;
} BloodVkImageFramePrep;

BLOOD_VK_INTERNAL BloodVkImage *blood_vk_image_create(
    const BloodVkImageVk *vk,
    uint32_t max_image_dim_2d,
    VkRenderPass render_pass,
    bool *out_device_lost);

BLOOD_VK_INTERNAL void blood_vk_image_destroy(BloodVkImage *vi, bool safe_to_destroy_gpu);

BLOOD_VK_INTERNAL bool blood_vk_image_rebuild_pipeline(
    BloodVkImage *vi,
    VkRenderPass render_pass,
    bool *out_device_lost);

// Queue (or replace) straight-alpha sRGB RGBA8 texels under `id` (0 allocates a new id).
// Returns the image id (never 0 on success) or 0 when rejected.
BLOOD_VK_INTERNAL uint32_t blood_vk_image_upload(
    BloodVkImage *vi,
    uint32_t id,
    const uint8_t *rgba,
    uint32_t w,
    uint32_t h);

BLOOD_VK_INTERNAL bool blood_vk_image_release(BloodVkImage *vi, uint32_t id);

// True when pending CPU pixels or deferred GPU destruction require the caller to wait for
// all in-flight frame fences before `blood_vk_image_prepare`.
BLOOD_VK_INTERNAL bool blood_vk_image_has_work(const BloodVkImage *vi);

BLOOD_VK_INTERNAL bool blood_vk_image_prepare(
    BloodVkImage *vi,
    uint32_t frame_idx,
    const ImageInst *images,
    uint32_t count,
    const ClipRect *clips,
    uint32_t clip_count,
    BloodVkImageFramePrep *out);

BLOOD_VK_INTERNAL void blood_vk_image_record_upload(
    BloodVkImage *vi,
    VkCommandBuffer cmd,
    uint32_t frame_idx);

BLOOD_VK_INTERNAL void blood_vk_image_bind(
    const BloodVkImage *vi,
    VkCommandBuffer cmd,
    uint32_t frame_idx,
    const BloodVkImagePush *pc);

BLOOD_VK_INTERNAL void blood_vk_image_draw_band(
    const BloodVkImage *vi,
    VkCommandBuffer cmd,
    uint32_t first,
    uint32_t count);

BLOOD_VK_INTERNAL void blood_vk_image_commit_submit(BloodVkImage *vi, uint32_t frame_idx);

#ifdef __cplusplus
}
#endif
