// Internal Vulkan 1.1 RGBA8 sampled-image module for the Android renderer.
//
// Every Vulkan create/allocate/map writes into a local temporary and publishes into
// renderer state only after VK_SUCCESS. Uploads are staged into a per-frame host-visible
// transfer buffer and copied into a device-local R8G8B8A8_SRGB image before the render
// pass; the caller waits for all frame fences before a frame that has uploads or deferred
// image destruction.
#ifndef VK_NO_PROTOTYPES
#define VK_NO_PROTOTYPES
#endif
#include "vulkan_image_android.h"

#include <limits.h>
#include <math.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#if defined(__ANDROID__)
#include <android/log.h>
#endif

#include "../../ui_clips.h"
#include "shaders_image_spv.h"

#define BLOOD_VK_IMAGE_INITIAL_INSTS  96u
#define BLOOD_VK_IMAGE_INITIAL_STAGING 65536u

typedef struct VkImageGpu {
    float rect[4], uv[4], tint[4], clip[4], clip_radii[4];
} VkImageGpu;

_Static_assert(sizeof(VkImageGpu) == 80u, "VkImageGpu stride must be 80 bytes");
_Static_assert(offsetof(VkImageGpu, rect) == 0u, "VkImageGpu.rect offset");
_Static_assert(offsetof(VkImageGpu, uv) == 16u, "VkImageGpu.uv offset");
_Static_assert(offsetof(VkImageGpu, tint) == 32u, "VkImageGpu.tint offset");
_Static_assert(offsetof(VkImageGpu, clip) == 48u, "VkImageGpu.clip offset");
_Static_assert(offsetof(VkImageGpu, clip_radii) == 64u, "VkImageGpu.clip_radii offset");
_Static_assert(BLOOD_VK_IMAGE_FRAMES == 2u, "BLOOD_VK_IMAGE_FRAMES must be 2");

typedef struct ViMappedBuf {
    VkBuffer buf;
    VkDeviceMemory mem;
    void *mapped;
    size_t cap;
} ViMappedBuf;

typedef struct ViImageSlot {
    uint32_t id;
    uint32_t width, height;
    uint32_t gpu_w, gpu_h;
    uint8_t *pending;
    size_t pending_len;
    bool has_pending;
    bool released;
    bool gpu_ready;
    VkImage image;
    VkDeviceMemory mem;
    VkImageView view;
} ViImageSlot;

struct BloodVkImage {
    BloodVkImageVk vk;
    uint32_t max_dim;
    uint32_t next_id;
    ViImageSlot slots[BLOOD_VK_IMAGE_MAX];
    VkSampler sampler;
    VkDescriptorSetLayout desc_layout;
    VkDescriptorPool desc_pool;
    VkDescriptorSet desc_sets[BLOOD_VK_IMAGE_MAX];
    VkPipelineLayout pipeline_layout;
    VkPipeline pipeline;
    ViMappedBuf vb[BLOOD_VK_IMAGE_FRAMES];
    ViMappedBuf staging[BLOOD_VK_IMAGE_FRAMES];
    ImageInst *sorted;
    uint32_t *slot_order;
    uint32_t upload_slots[BLOOD_VK_IMAGE_FRAMES][BLOOD_VK_IMAGE_MAX];
    size_t upload_offsets[BLOOD_VK_IMAGE_FRAMES][BLOOD_VK_IMAGE_MAX];
    uint32_t upload_count[BLOOD_VK_IMAGE_FRAMES];
};

static bool vi_dispatch_complete(const BloodVkImageVk *vk) {
    if (vk == NULL || vk->device == VK_NULL_HANDLE) return false;
#define BLOOD_VK_IMAGE_CHECK(s) if (vk->s == NULL) return false;
    BLOOD_VK_IMAGE_FNS(BLOOD_VK_IMAGE_CHECK)
#undef BLOOD_VK_IMAGE_CHECK
    return true;
}

static bool vi_ok(VkResult rc, bool *out_device_lost) {
    if (rc == VK_SUCCESS) return true;
    if (rc == VK_ERROR_DEVICE_LOST && out_device_lost != NULL) *out_device_lost = true;
    return false;
}

static uint32_t vi_find_memory_type(
    const VkPhysicalDeviceMemoryProperties *mp, uint32_t type_bits, VkMemoryPropertyFlags want) {
    uint32_t count = mp->memoryTypeCount < VK_MAX_MEMORY_TYPES
        ? mp->memoryTypeCount : VK_MAX_MEMORY_TYPES;
    for (uint32_t i = 0u; i < count; i++) {
        if ((type_bits & (1u << i)) != 0u &&
            (mp->memoryTypes[i].propertyFlags & want) == want) {
            return i;
        }
    }
    return UINT32_MAX;
}

static void vi_destroy_buf(const BloodVkImageVk *vk, ViMappedBuf *b) {
    if (b->mem != VK_NULL_HANDLE) {
        if (b->mapped != NULL) { vk->UnmapMemory(vk->device, b->mem); b->mapped = NULL; }
        vk->FreeMemory(vk->device, b->mem, NULL);
        b->mem = VK_NULL_HANDLE;
    }
    if (b->buf != VK_NULL_HANDLE) {
        vk->DestroyBuffer(vk->device, b->buf, NULL);
        b->buf = VK_NULL_HANDLE;
    }
    b->cap = 0u;
}

static bool vi_ensure_buf(
    const BloodVkImageVk *vk, ViMappedBuf *b, size_t needed, size_t init_cap,
    size_t max_bytes, VkBufferUsageFlags usage, bool *out_device_lost) {
    if (out_device_lost != NULL) *out_device_lost = false;
    if (needed == 0u || needed <= b->cap) return true;
    if (needed > max_bytes || max_bytes == 0u) return false;

    size_t cap = b->cap == 0u ? (init_cap > max_bytes ? max_bytes : init_cap) : b->cap;
    if (cap == 0u) cap = 1u;
    while (cap < needed) cap = cap > max_bytes / 2u ? max_bytes : cap * 2u;

    const VkBufferCreateInfo bci = {
        .sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, .size = (VkDeviceSize)cap,
        .usage = usage, .sharingMode = VK_SHARING_MODE_EXCLUSIVE,
    };
    VkBuffer buf_tmp = VK_NULL_HANDLE;
    VkResult rc = vk->CreateBuffer(vk->device, &bci, NULL, &buf_tmp);
    if (rc != VK_SUCCESS) {
        if (out_device_lost != NULL && rc == VK_ERROR_DEVICE_LOST) *out_device_lost = true;
        return false;
    }
    VkBuffer buf = buf_tmp;

    VkMemoryRequirements req;
    vk->GetBufferMemoryRequirements(vk->device, buf, &req);
    const VkMemoryPropertyFlags want =
        VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    uint32_t mt = vi_find_memory_type(&vk->mem_props, req.memoryTypeBits, want);
    if (req.size == 0u || mt == UINT32_MAX) {
        vk->DestroyBuffer(vk->device, buf, NULL);
        return false;
    }

    const VkMemoryAllocateInfo mai = {
        .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
        .allocationSize = req.size, .memoryTypeIndex = mt,
    };
    VkDeviceMemory mem_tmp = VK_NULL_HANDLE;
    rc = vk->AllocateMemory(vk->device, &mai, NULL, &mem_tmp);
    if (rc != VK_SUCCESS) {
        if (out_device_lost != NULL && rc == VK_ERROR_DEVICE_LOST) *out_device_lost = true;
        vk->DestroyBuffer(vk->device, buf, NULL);
        return false;
    }
    VkDeviceMemory mem = mem_tmp;

    rc = vk->BindBufferMemory(vk->device, buf, mem, 0u);
    if (rc != VK_SUCCESS) {
        if (out_device_lost != NULL && rc == VK_ERROR_DEVICE_LOST) *out_device_lost = true;
        vk->FreeMemory(vk->device, mem, NULL);
        vk->DestroyBuffer(vk->device, buf, NULL);
        return false;
    }

    void *mapped_tmp = NULL;
    VkResult map_rc = vk->MapMemory(vk->device, mem, 0u, bci.size, 0u, &mapped_tmp);
    if (map_rc != VK_SUCCESS || mapped_tmp == NULL) {
        if (out_device_lost != NULL && map_rc == VK_ERROR_DEVICE_LOST) *out_device_lost = true;
        if (map_rc == VK_SUCCESS) vk->UnmapMemory(vk->device, mem);
        vk->FreeMemory(vk->device, mem, NULL);
        vk->DestroyBuffer(vk->device, buf, NULL);
        return false;
    }

    vi_destroy_buf(vk, b);
    b->buf = buf;
    b->mem = mem;
    b->mapped = mapped_tmp;
    b->cap = cap;
    return true;
}

static void vi_destroy_slot_gpu(BloodVkImage *vi, ViImageSlot *s) {
    const BloodVkImageVk *vk = &vi->vk;
    if (s->view != VK_NULL_HANDLE) { vk->DestroyImageView(vk->device, s->view, NULL); s->view = VK_NULL_HANDLE; }
    if (s->image != VK_NULL_HANDLE) { vk->DestroyImage(vk->device, s->image, NULL); s->image = VK_NULL_HANDLE; }
    if (s->mem != VK_NULL_HANDLE) { vk->FreeMemory(vk->device, s->mem, NULL); s->mem = VK_NULL_HANDLE; }
    s->gpu_w = 0u;
    s->gpu_h = 0u;
    s->gpu_ready = false;
}

static bool vi_ensure_sampler(BloodVkImage *vi, bool *out_device_lost) {
    const BloodVkImageVk *vk = &vi->vk;
    const VkSamplerCreateInfo sci = {
        .sType = VK_STRUCTURE_TYPE_SAMPLER_CREATE_INFO,
        .magFilter = VK_FILTER_LINEAR, .minFilter = VK_FILTER_LINEAR,
        .mipmapMode = VK_SAMPLER_MIPMAP_MODE_NEAREST,
        .addressModeU = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE,
        .addressModeV = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE,
        .addressModeW = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE,
        .anisotropyEnable = VK_FALSE, .maxAnisotropy = 1.0f,
        .compareEnable = VK_FALSE, .minLod = 0.0f, .maxLod = 0.0f,
        .borderColor = VK_BORDER_COLOR_FLOAT_TRANSPARENT_BLACK,
        .unnormalizedCoordinates = VK_FALSE,
    };
    VkSampler samp_tmp = VK_NULL_HANDLE;
    if (!vi_ok(vk->CreateSampler(vk->device, &sci, NULL, &samp_tmp), out_device_lost)) return false;
    vi->sampler = samp_tmp;
    return true;
}

static bool vi_create_descriptor_sets(BloodVkImage *vi, bool *out_device_lost) {
    const BloodVkImageVk *vk = &vi->vk;
    const VkDescriptorSetLayoutBinding binding = {
        0u, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, 1u, VK_SHADER_STAGE_FRAGMENT_BIT, NULL,
    };
    const VkDescriptorSetLayoutCreateInfo dsl_ci = {
        .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
        .bindingCount = 1u, .pBindings = &binding,
    };
    VkDescriptorSetLayout dsl_tmp = VK_NULL_HANDLE;
    if (!vi_ok(vk->CreateDescriptorSetLayout(vk->device, &dsl_ci, NULL, &dsl_tmp), out_device_lost)) return false;
    vi->desc_layout = dsl_tmp;

    const VkDescriptorPoolSize pool_size = {
        VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, BLOOD_VK_IMAGE_MAX,
    };
    const VkDescriptorPoolCreateInfo dp_ci = {
        .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
        .maxSets = BLOOD_VK_IMAGE_MAX, .poolSizeCount = 1u, .pPoolSizes = &pool_size,
    };
    VkDescriptorPool dp_tmp = VK_NULL_HANDLE;
    if (!vi_ok(vk->CreateDescriptorPool(vk->device, &dp_ci, NULL, &dp_tmp), out_device_lost)) return false;
    vi->desc_pool = dp_tmp;
    for (uint32_t i = 0u; i < BLOOD_VK_IMAGE_MAX; i++) {
        const VkDescriptorSetAllocateInfo ds_ai = {
            .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
            .descriptorPool = vi->desc_pool, .descriptorSetCount = 1u, .pSetLayouts = &vi->desc_layout,
        };
        VkDescriptorSet ds_tmp = VK_NULL_HANDLE;
        if (!vi_ok(vk->AllocateDescriptorSets(vk->device, &ds_ai, &ds_tmp), out_device_lost)) return false;
        vi->desc_sets[i] = ds_tmp;
    }
    return true;
}

static bool vi_create_pipeline_layout(BloodVkImage *vi, bool *out_device_lost) {
    const BloodVkImageVk *vk = &vi->vk;
    const VkPushConstantRange pcr = {
        VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0u, sizeof(BloodVkImagePush),
    };
    const VkPipelineLayoutCreateInfo pl_ci = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,
        .setLayoutCount = 1u, .pSetLayouts = &vi->desc_layout,
        .pushConstantRangeCount = 1u, .pPushConstantRanges = &pcr,
    };
    VkPipelineLayout pl_tmp = VK_NULL_HANDLE;
    if (!vi_ok(vk->CreatePipelineLayout(vk->device, &pl_ci, NULL, &pl_tmp), out_device_lost)) return false;
    vi->pipeline_layout = pl_tmp;
    return true;
}

BLOOD_VK_INTERNAL bool blood_vk_image_rebuild_pipeline(
    BloodVkImage *vi, VkRenderPass render_pass, bool *out_device_lost) {
    if (out_device_lost != NULL) *out_device_lost = false;
    if (vi == NULL || vi->vk.device == VK_NULL_HANDLE) return false;
    const BloodVkImageVk *vk = &vi->vk;
    if (vi->pipeline != VK_NULL_HANDLE) {
        vk->DestroyPipeline(vk->device, vi->pipeline, NULL);
        vi->pipeline = VK_NULL_HANDLE;
    }
    if (render_pass == VK_NULL_HANDLE || vi->pipeline_layout == VK_NULL_HANDLE) return false;

    const VkShaderModuleCreateInfo vci = {
        .sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
        .codeSize = sizeof(k_blood_android_image_vert_spv), .pCode = k_blood_android_image_vert_spv,
    };
    const VkShaderModuleCreateInfo fci = {
        .sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
        .codeSize = sizeof(k_blood_android_image_frag_spv), .pCode = k_blood_android_image_frag_spv,
    };
    VkShaderModule vert = VK_NULL_HANDLE, frag = VK_NULL_HANDLE;
    VkShaderModule mod_tmp = VK_NULL_HANDLE;
    if (!vi_ok(vk->CreateShaderModule(vk->device, &vci, NULL, &mod_tmp), out_device_lost)) return false;
    vert = mod_tmp;
    mod_tmp = VK_NULL_HANDLE;
    if (!vi_ok(vk->CreateShaderModule(vk->device, &fci, NULL, &mod_tmp), out_device_lost)) {
        vk->DestroyShaderModule(vk->device, vert, NULL);
        return false;
    }
    frag = mod_tmp;

    const VkPipelineShaderStageCreateInfo stages[2] = {
        { .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_VERTEX_BIT, .module = vert, .pName = "main" },
        { .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_FRAGMENT_BIT, .module = frag, .pName = "main" },
    };
    const VkVertexInputBindingDescription binding = {
        0u, sizeof(VkImageGpu), VK_VERTEX_INPUT_RATE_INSTANCE,
    };
    const VkVertexInputAttributeDescription attrs[5] = {
        { 0u, 0u, VK_FORMAT_R32G32B32A32_SFLOAT, (uint32_t)offsetof(VkImageGpu, rect) },
        { 1u, 0u, VK_FORMAT_R32G32B32A32_SFLOAT, (uint32_t)offsetof(VkImageGpu, uv) },
        { 2u, 0u, VK_FORMAT_R32G32B32A32_SFLOAT, (uint32_t)offsetof(VkImageGpu, tint) },
        { 3u, 0u, VK_FORMAT_R32G32B32A32_SFLOAT, (uint32_t)offsetof(VkImageGpu, clip) },
        { 4u, 0u, VK_FORMAT_R32G32B32A32_SFLOAT, (uint32_t)offsetof(VkImageGpu, clip_radii) },
    };
    const VkDynamicState dyn_states[2] = { VK_DYNAMIC_STATE_VIEWPORT, VK_DYNAMIC_STATE_SCISSOR };
    const VkPipelineVertexInputStateCreateInfo vi_ci = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO,
        .vertexBindingDescriptionCount = 1u, .pVertexBindingDescriptions = &binding,
        .vertexAttributeDescriptionCount = 5u, .pVertexAttributeDescriptions = attrs,
    };
    const VkPipelineInputAssemblyStateCreateInfo ia = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,
        .topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST,
    };
    const VkPipelineViewportStateCreateInfo vp = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO,
        .viewportCount = 1u, .scissorCount = 1u,
    };
    const VkPipelineDynamicStateCreateInfo dyn = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO,
        .dynamicStateCount = 2u, .pDynamicStates = dyn_states,
    };
    const VkPipelineRasterizationStateCreateInfo rast = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO,
        .polygonMode = VK_POLYGON_MODE_FILL, .cullMode = VK_CULL_MODE_NONE,
        .frontFace = VK_FRONT_FACE_CLOCKWISE, .lineWidth = 1.0f,
    };
    const VkPipelineMultisampleStateCreateInfo ms = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO,
        .rasterizationSamples = VK_SAMPLE_COUNT_1_BIT,
    };
    const VkPipelineColorBlendAttachmentState batt = {
        .blendEnable = VK_TRUE,
        .srcColorBlendFactor = VK_BLEND_FACTOR_ONE, .dstColorBlendFactor = VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA,
        .colorBlendOp = VK_BLEND_OP_ADD,
        .srcAlphaBlendFactor = VK_BLEND_FACTOR_ONE, .dstAlphaBlendFactor = VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA,
        .alphaBlendOp = VK_BLEND_OP_ADD,
        .colorWriteMask = VK_COLOR_COMPONENT_R_BIT | VK_COLOR_COMPONENT_G_BIT |
                          VK_COLOR_COMPONENT_B_BIT | VK_COLOR_COMPONENT_A_BIT,
    };
    const VkPipelineColorBlendStateCreateInfo blend = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO,
        .attachmentCount = 1u, .pAttachments = &batt,
    };
    const VkGraphicsPipelineCreateInfo pci = {
        .sType = VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO,
        .stageCount = 2u, .pStages = stages, .pVertexInputState = &vi_ci,
        .pInputAssemblyState = &ia, .pViewportState = &vp, .pRasterizationState = &rast,
        .pMultisampleState = &ms, .pColorBlendState = &blend, .pDynamicState = &dyn,
        .layout = vi->pipeline_layout, .renderPass = render_pass,
    };
    VkPipeline pipe_tmp = VK_NULL_HANDLE;
    VkResult rc = vk->CreateGraphicsPipelines(vk->device, VK_NULL_HANDLE, 1u, &pci, NULL, &pipe_tmp);
    vk->DestroyShaderModule(vk->device, frag, NULL);
    vk->DestroyShaderModule(vk->device, vert, NULL);
    if (rc != VK_SUCCESS) {
        if (out_device_lost != NULL && rc == VK_ERROR_DEVICE_LOST) *out_device_lost = true;
        return false;
    }
    vi->pipeline = pipe_tmp;
    return true;
}

BLOOD_VK_INTERNAL BloodVkImage *blood_vk_image_create(
    const BloodVkImageVk *vk, uint32_t max_image_dim_2d,
    VkRenderPass render_pass, bool *out_device_lost) {
    if (out_device_lost != NULL) *out_device_lost = false;
    if (!vi_dispatch_complete(vk) || max_image_dim_2d == 0u) return NULL;
    BloodVkImage *vi = calloc(1u, sizeof(*vi));
    if (vi == NULL) return NULL;
    vi->vk = *vk;
    vi->max_dim = max_image_dim_2d;
    vi->next_id = 1u;
    vi->sorted = calloc(BLOOD_VK_IMAGE_MAX_INSTS, sizeof(*vi->sorted));
    vi->slot_order = calloc(BLOOD_VK_IMAGE_MAX_INSTS, sizeof(*vi->slot_order));
    if (vi->sorted == NULL || vi->slot_order == NULL) goto fail;
    if (!vi_ensure_sampler(vi, out_device_lost) ||
        !vi_create_descriptor_sets(vi, out_device_lost) ||
        !vi_create_pipeline_layout(vi, out_device_lost)) {
        goto fail;
    }
    if (render_pass != VK_NULL_HANDLE &&
        !blood_vk_image_rebuild_pipeline(vi, render_pass, out_device_lost)) {
        goto fail;
    }
    return vi;
fail:
    blood_vk_image_destroy(vi, true);
    return NULL;
}

BLOOD_VK_INTERNAL void blood_vk_image_destroy(BloodVkImage *vi, bool safe_to_destroy_gpu) {
    if (vi == NULL) return;
    for (uint32_t i = 0u; i < BLOOD_VK_IMAGE_MAX; i++) {
        free(vi->slots[i].pending);
        vi->slots[i].pending = NULL;
        vi->slots[i].pending_len = 0u;
        vi->slots[i].has_pending = false;
    }
    free(vi->sorted);
    free(vi->slot_order);
    vi->sorted = NULL;
    vi->slot_order = NULL;
    if (safe_to_destroy_gpu && vi->vk.device != VK_NULL_HANDLE) {
        const BloodVkImageVk *vk = &vi->vk;
        for (uint32_t i = 0u; i < BLOOD_VK_IMAGE_MAX; i++) {
            vi_destroy_slot_gpu(vi, &vi->slots[i]);
        }
        if (vi->pipeline != VK_NULL_HANDLE) vk->DestroyPipeline(vk->device, vi->pipeline, NULL);
        if (vi->pipeline_layout != VK_NULL_HANDLE) vk->DestroyPipelineLayout(vk->device, vi->pipeline_layout, NULL);
        if (vi->desc_pool != VK_NULL_HANDLE) vk->DestroyDescriptorPool(vk->device, vi->desc_pool, NULL);
        if (vi->desc_layout != VK_NULL_HANDLE) vk->DestroyDescriptorSetLayout(vk->device, vi->desc_layout, NULL);
        if (vi->sampler != VK_NULL_HANDLE) vk->DestroySampler(vk->device, vi->sampler, NULL);
        for (uint32_t i = 0u; i < BLOOD_VK_IMAGE_FRAMES; i++) {
            vi_destroy_buf(vk, &vi->vb[i]);
            vi_destroy_buf(vk, &vi->staging[i]);
        }
    }
    free(vi);
}

static int vi_find_slot(const BloodVkImage *vi, uint32_t id) {
    if (id == 0u) return -1;
    for (uint32_t i = 0u; i < BLOOD_VK_IMAGE_MAX; i++) {
        if (!vi->slots[i].released && vi->slots[i].id == id) return (int)i;
    }
    return -1;
}

static int vi_alloc_slot(BloodVkImage *vi) {
    for (uint32_t i = 0u; i < BLOOD_VK_IMAGE_MAX; i++) {
        if (vi->slots[i].id == 0u && !vi->slots[i].released) return (int)i;
    }
    return -1;
}

BLOOD_VK_INTERNAL uint32_t blood_vk_image_upload(
    BloodVkImage *vi, uint32_t id, const uint8_t *rgba, uint32_t w, uint32_t h) {
    if (vi == NULL || rgba == NULL || w == 0u || h == 0u ||
        w > vi->max_dim || h > vi->max_dim) {
        return 0u;
    }
    if ((uint64_t)w * (uint64_t)h > (uint64_t)BLOOD_VK_IMAGE_MAX_PIXELS) return 0u;
    const size_t bytes = (size_t)w * (size_t)h * 4u;
    int found = id != 0u ? vi_find_slot(vi, id) : -1;
    if (found < 0) {
        // Replacing an unknown id allocates a fresh id instead of failing.
        int free_idx = vi_alloc_slot(vi);
        if (free_idx < 0) return 0u;
        uint32_t new_id = 0u;
        for (uint32_t attempt = 0u; attempt < BLOOD_VK_IMAGE_MAX + 16u; attempt++) {
            uint32_t cand = vi->next_id++;
            if (cand == 0u || cand >= 0x80000000u) {
                vi->next_id = 2u;
                cand = 1u;
            }
            if (vi_find_slot(vi, cand) < 0) { new_id = cand; break; }
        }
        if (new_id == 0u) return 0u;
        ViImageSlot *s = &vi->slots[free_idx];
        memset(s, 0, sizeof(*s));
        s->id = new_id;
        found = free_idx;
    }
    ViImageSlot *s = &vi->slots[found];
    uint8_t *copy = realloc(s->pending, bytes);
    if (copy == NULL) return 0u;
    s->pending = copy;
    memcpy(s->pending, rgba, bytes);
    s->pending_len = bytes;
    s->width = w;
    s->height = h;
    s->has_pending = true;
    return s->id;
}

BLOOD_VK_INTERNAL bool blood_vk_image_release(BloodVkImage *vi, uint32_t id) {
    if (vi == NULL || id == 0u) return false;
    int idx = vi_find_slot(vi, id);
    if (idx < 0) return false;
    ViImageSlot *s = &vi->slots[idx];
    free(s->pending);
    s->pending = NULL;
    s->pending_len = 0u;
    s->has_pending = false;
    s->gpu_ready = false;
    s->id = 0u;
    s->released = true;
    return true;
}

BLOOD_VK_INTERNAL bool blood_vk_image_has_work(const BloodVkImage *vi) {
    if (vi == NULL) return false;
    for (uint32_t i = 0u; i < BLOOD_VK_IMAGE_MAX; i++) {
        if (vi->slots[i].released || vi->slots[i].has_pending) return true;
    }
    return false;
}

static bool vi_ensure_gpu_image(BloodVkImage *vi, uint32_t slot_idx, bool *out_device_lost) {
    ViImageSlot *s = &vi->slots[slot_idx];
    if (s->has_pending && s->width > 0u && s->height > 0u &&
        s->image != VK_NULL_HANDLE && s->gpu_w == s->width && s->gpu_h == s->height) {
        s->gpu_ready = true;
        return true;
    }
    if (!s->has_pending || s->width == 0u || s->height == 0u) return false;
    const BloodVkImageVk *vk = &vi->vk;
    vi_destroy_slot_gpu(vi, s);

    const VkImageCreateInfo ici = {
        .sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO, .imageType = VK_IMAGE_TYPE_2D,
        .format = VK_FORMAT_R8G8B8A8_SRGB,
        .extent = { s->width, s->height, 1u },
        .mipLevels = 1u, .arrayLayers = 1u, .samples = VK_SAMPLE_COUNT_1_BIT,
        .tiling = VK_IMAGE_TILING_OPTIMAL,
        .usage = VK_IMAGE_USAGE_TRANSFER_DST_BIT | VK_IMAGE_USAGE_SAMPLED_BIT,
        .sharingMode = VK_SHARING_MODE_EXCLUSIVE,
        .initialLayout = VK_IMAGE_LAYOUT_UNDEFINED,
    };
    VkImage img_tmp = VK_NULL_HANDLE;
    if (!vi_ok(vk->CreateImage(vk->device, &ici, NULL, &img_tmp), out_device_lost)) return false;
    VkImage img = img_tmp;

    VkMemoryRequirements req;
    vk->GetImageMemoryRequirements(vk->device, img, &req);
    uint32_t mt = vi_find_memory_type(
        &vk->mem_props, req.memoryTypeBits, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);
    if (mt == UINT32_MAX) mt = vi_find_memory_type(&vk->mem_props, req.memoryTypeBits, 0u);
    if (req.size == 0u || mt == UINT32_MAX) {
        vk->DestroyImage(vk->device, img, NULL);
        return false;
    }
    const VkMemoryAllocateInfo mai = {
        .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
        .allocationSize = req.size, .memoryTypeIndex = mt,
    };
    VkDeviceMemory mem_tmp = VK_NULL_HANDLE;
    if (!vi_ok(vk->AllocateMemory(vk->device, &mai, NULL, &mem_tmp), out_device_lost)) {
        vk->DestroyImage(vk->device, img, NULL);
        return false;
    }
    VkDeviceMemory mem = mem_tmp;
    if (!vi_ok(vk->BindImageMemory(vk->device, img, mem, 0u), out_device_lost)) {
        vk->FreeMemory(vk->device, mem, NULL);
        vk->DestroyImage(vk->device, img, NULL);
        return false;
    }
    const VkImageViewCreateInfo ivci = {
        .sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO, .image = img,
        .viewType = VK_IMAGE_VIEW_TYPE_2D, .format = VK_FORMAT_R8G8B8A8_SRGB,
        .subresourceRange = { VK_IMAGE_ASPECT_COLOR_BIT, 0u, 1u, 0u, 1u },
    };
    VkImageView view_tmp = VK_NULL_HANDLE;
    if (!vi_ok(vk->CreateImageView(vk->device, &ivci, NULL, &view_tmp), out_device_lost)) {
        vk->FreeMemory(vk->device, mem, NULL);
        vk->DestroyImage(vk->device, img, NULL);
        return false;
    }
    VkImageView view = view_tmp;
    const VkDescriptorImageInfo img_info = {
        vi->sampler, view, VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL,
    };
    const VkWriteDescriptorSet write = {
        .sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = vi->desc_sets[slot_idx],
        .dstBinding = 0u, .dstArrayElement = 0u, .descriptorCount = 1u,
        .descriptorType = VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, .pImageInfo = &img_info,
    };
    vk->UpdateDescriptorSets(vk->device, 1u, &write, 0u, NULL);

    s->image = img;
    s->mem = mem;
    s->view = view;
    s->gpu_w = s->width;
    s->gpu_h = s->height;
    s->gpu_ready = true;
    return true;
}

static float vi_f16_to_f32(uint16_t hf) {
    uint32_t sign = (uint32_t)(hf & 0x8000u) << 16u;
    uint32_t exp = (uint32_t)(hf >> 10u) & 0x1Fu;
    uint32_t mant = (uint32_t)(hf & 0x03FFu);
    uint32_t bits;
    if (exp == 0u) {
        if (mant == 0u) {
            bits = sign;
        } else {
            uint32_t fexp = 127u - 14u;
            while ((mant & 0x0400u) == 0u) { mant <<= 1u; fexp--; }
            bits = sign | (fexp << 23u) | ((mant & 0x03FFu) << 13u);
        }
    } else if (exp == 0x1Fu) {
        bits = sign | 0x7F800000u | (mant << 13u);
    } else {
        bits = sign | ((exp + (127u - 15u)) << 23u) | (mant << 13u);
    }
    float out;
    memcpy(&out, &bits, sizeof(out));
    return out;
}

static void vi_unpack_f16x4(float out[4], const blood_f16x4 *src) {
    uint16_t raw[4];
    memcpy(raw, src, sizeof(raw));
    for (uint32_t i = 0u; i < 4u; i++) {
        float v = vi_f16_to_f32(raw[i]);
        out[i] = isfinite(v) ? v : 0.0f;
    }
}

static bool vi_finite4(const float v[4]) {
    return isfinite(v[0]) && isfinite(v[1]) && isfinite(v[2]) && isfinite(v[3]);
}

BLOOD_VK_INTERNAL bool blood_vk_image_prepare(
    BloodVkImage *vi, uint32_t frame_idx,
    const ImageInst *images, uint32_t count,
    const ClipRect *clips, uint32_t clip_count,
    BloodVkImageFramePrep *out) {
    if (out == NULL) return false;
    memset(out, 0, sizeof(*out));
    if (vi == NULL) return true;
    if (frame_idx >= BLOOD_VK_IMAGE_FRAMES) return false;
    BloodVkImageFramePrep prep;
    memset(&prep, 0, sizeof(prep));
    vi->upload_count[frame_idx] = 0u;

    // Caller waited all in-flight fences when blood_vk_image_has_work() was true.
    for (uint32_t i = 0u; i < BLOOD_VK_IMAGE_MAX; i++) {
        ViImageSlot *s = &vi->slots[i];
        if (s->released) {
            vi_destroy_slot_gpu(vi, s);
            s->released = false;
            s->width = 0u;
            s->height = 0u;
            s->pending_len = 0u;
        }
    }

    size_t total_upload = 0u;
    for (uint32_t i = 0u; i < BLOOD_VK_IMAGE_MAX; i++) {
        ViImageSlot *s = &vi->slots[i];
        if (!s->has_pending) continue;
        if (!vi_ensure_gpu_image(vi, i, &out->device_lost)) {
            if (out->device_lost) return false;
            return false;
        }
        total_upload += s->pending_len;
    }
    if (total_upload > 0u) {
        if (!vi_ensure_buf(
                &vi->vk, &vi->staging[frame_idx], total_upload,
                BLOOD_VK_IMAGE_INITIAL_STAGING, (size_t)BLOOD_VK_IMAGE_MAX_PIXELS * 4u,
                VK_BUFFER_USAGE_TRANSFER_SRC_BIT, &out->device_lost)) {
            return false;
        }
        ViMappedBuf *stg = &vi->staging[frame_idx];
        size_t off = 0u;
        uint32_t n = 0u;
        for (uint32_t i = 0u; i < BLOOD_VK_IMAGE_MAX; i++) {
            ViImageSlot *s = &vi->slots[i];
            if (!s->has_pending || s->pending == NULL || s->pending_len == 0u) continue;
            if (n >= BLOOD_VK_IMAGE_MAX || off + s->pending_len > stg->cap) break;
            memcpy((uint8_t *)stg->mapped + off, s->pending, s->pending_len);
            vi->upload_slots[frame_idx][n] = i;
            vi->upload_offsets[frame_idx][n] = off;
            off += s->pending_len;
            n++;
        }
        vi->upload_count[frame_idx] = n;
        prep.has_upload = n > 0u;
    }

    uint32_t fb_cn = (clips == NULL) ? 0u : (clip_count > UI_CLIP_CAP ? UI_CLIP_CAP : clip_count);
    if (images != NULL && count > 0u) {
        uint32_t in_n = count > BLOOD_VK_IMAGE_MAX_INSTS ? BLOOD_VK_IMAGE_MAX_INSTS : count;
        uint32_t base_n = 0u, ov_n = 0u;
        ui_partition_images_banded(
            images, in_n, fb_cn, vi->sorted, BLOOD_VK_IMAGE_MAX_INSTS,
            &base_n, NULL, NULL, &ov_n, NULL, NULL);
        uint32_t sorted_n = base_n + ov_n;
        if (sorted_n > 0u) {
            size_t vb_needed = (size_t)sorted_n * sizeof(VkImageGpu);
            if (!vi_ensure_buf(
                    &vi->vk, &vi->vb[frame_idx], vb_needed,
                    (size_t)BLOOD_VK_IMAGE_INITIAL_INSTS * sizeof(VkImageGpu),
                    (size_t)BLOOD_VK_IMAGE_MAX_INSTS * sizeof(VkImageGpu),
                    VK_BUFFER_USAGE_VERTEX_BUFFER_BIT, &out->device_lost)) {
                return false;
            }
        }
        static const float k_hidden_clip[4] = { -1.0f, -1.0f, 0.0f, 0.0f };
        static const float k_zero_radii[4] = { 0.0f, 0.0f, 0.0f, 0.0f };
        VkImageGpu *dst = (VkImageGpu *)vi->vb[frame_idx].mapped;
        uint32_t valid = 0u;
        for (uint32_t i = 0u; i < sorted_n; i++) {
            const ImageInst *im = &vi->sorted[i];
            float rect[4];
            memcpy(rect, &im->rect, sizeof(rect));
            if (!vi_finite4(rect) || !(rect[2] > 0.0f && rect[3] > 0.0f)) continue;
            if ((im->image & 0x80000000u) != 0u) continue;
            int slot_idx = vi_find_slot(vi, im->image);
            if (slot_idx < 0) continue;
            const ViImageSlot *slot = &vi->slots[slot_idx];
            if (!slot->gpu_ready || slot->image == VK_NULL_HANDLE) continue;

            float uv[4] = { 0.0f, 0.0f, 1.0f, 1.0f };
            memcpy(uv, &im->uv, sizeof(uv));
            if (!vi_finite4(uv)) { uv[0] = 0.0f; uv[1] = 0.0f; uv[2] = 1.0f; uv[3] = 1.0f; }
            float tint[4];
            vi_unpack_f16x4(tint, &im->tint);

            float clip[4], clip_radii[4];
            memcpy(clip_radii, k_zero_radii, sizeof(clip_radii));
            uint32_t flags = im->flags;
            if ((flags & UI_FLAG_CLIP_INDEX) != 0u) {
                uint32_t ci = flags >> 16u;
                if (clips != NULL && ci < fb_cn) {
                    memcpy(clip, &clips[ci].rect, sizeof(clip));
                    bool all_zero = (clip[0] == 0.0f && clip[1] == 0.0f &&
                                     clip[2] == 0.0f && clip[3] == 0.0f);
                    if (!all_zero && (!vi_finite4(clip) || !(clip[2] > 0.0f && clip[3] > 0.0f))) {
                        memcpy(clip, k_hidden_clip, sizeof(clip));
                    } else if (!all_zero) {
                        float raw_r[4];
                        memcpy(raw_r, &clips[ci].radii, sizeof(raw_r));
                        for (uint32_t k = 0u; k < 4u; k++) {
                            clip_radii[k] = (isfinite(raw_r[k]) && raw_r[k] > 0.0f) ? raw_r[k] : 0.0f;
                        }
                    }
                } else {
                    memcpy(clip, k_hidden_clip, sizeof(clip));
                }
            } else {
                memcpy(clip, &im->clip, sizeof(clip));
                if (!vi_finite4(clip)) memcpy(clip, k_hidden_clip, sizeof(clip));
            }

            VkImageGpu *g = &dst[valid];
            memcpy(g->rect, rect, sizeof(rect));
            memcpy(g->uv, uv, sizeof(uv));
            memcpy(g->tint, tint, sizeof(tint));
            memcpy(g->clip, clip, sizeof(clip));
            memcpy(g->clip_radii, clip_radii, sizeof(clip_radii));
            vi->slot_order[valid] = (uint32_t)slot_idx;
            valid++;
            uint32_t band = (flags >> UI_FLAG_DRAW_BAND_SHIFT) & UI_MAX_DRAW_BAND;
            uint32_t bucket = (((flags & UI_FLAG_OVERLAY) != 0u) ? 256u : 0u) | band;
            prep.band_counts[bucket]++;
        }
        prep.total_images = valid;
    }
    if (!prep.has_upload) vi->upload_count[frame_idx] = 0u;
    *out = prep;
    return true;
}

BLOOD_VK_INTERNAL void blood_vk_image_record_upload(
    BloodVkImage *vi, VkCommandBuffer cmd, uint32_t frame_idx) {
    if (vi == NULL || cmd == VK_NULL_HANDLE || frame_idx >= BLOOD_VK_IMAGE_FRAMES) return;
    const uint32_t n = vi->upload_count[frame_idx];
    if (n == 0u) return;
    const BloodVkImageVk *vk = &vi->vk;
    VkBuffer staging = vi->staging[frame_idx].buf;
    if (staging == VK_NULL_HANDLE) return;
    for (uint32_t i = 0u; i < n && i < BLOOD_VK_IMAGE_MAX; i++) {
        uint32_t slot_idx = vi->upload_slots[frame_idx][i];
        if (slot_idx >= BLOOD_VK_IMAGE_MAX) continue;
        ViImageSlot *s = &vi->slots[slot_idx];
        if (s->image == VK_NULL_HANDLE || s->gpu_w == 0u || s->gpu_h == 0u) continue;
        VkImageMemoryBarrier bar = {
            .sType = VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER,
            .srcAccessMask = 0u,
            .dstAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT,
            .oldLayout = VK_IMAGE_LAYOUT_UNDEFINED,
            .newLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,
            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
            .image = s->image,
            .subresourceRange = { VK_IMAGE_ASPECT_COLOR_BIT, 0u, 1u, 0u, 1u },
        };
        vk->CmdPipelineBarrier(
            cmd, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT,
            0u, 0u, NULL, 0u, NULL, 1u, &bar);
        const VkBufferImageCopy region = {
            .bufferOffset = (VkDeviceSize)vi->upload_offsets[frame_idx][i],
            .imageSubresource = { VK_IMAGE_ASPECT_COLOR_BIT, 0u, 0u, 1u },
            .imageOffset = { 0, 0, 0 },
            .imageExtent = { s->gpu_w, s->gpu_h, 1u },
        };
        vk->CmdCopyBufferToImage(
            cmd, staging, s->image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1u, &region);
        bar.srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
        bar.dstAccessMask = VK_ACCESS_SHADER_READ_BIT;
        bar.oldLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL;
        bar.newLayout = VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL;
        vk->CmdPipelineBarrier(
            cmd, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT,
            0u, 0u, NULL, 0u, NULL, 1u, &bar);
    }
}

BLOOD_VK_INTERNAL void blood_vk_image_bind(
    const BloodVkImage *vi, VkCommandBuffer cmd, uint32_t frame_idx, const BloodVkImagePush *pc) {
    if (vi == NULL || cmd == VK_NULL_HANDLE || pc == NULL ||
        frame_idx >= BLOOD_VK_IMAGE_FRAMES || vi->pipeline == VK_NULL_HANDLE ||
        vi->vb[frame_idx].buf == VK_NULL_HANDLE) {
        return;
    }
    const BloodVkImageVk *vk = &vi->vk;
    const VkDeviceSize off = 0u;
    vk->CmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, vi->pipeline);
    vk->CmdPushConstants(
        cmd, vi->pipeline_layout, VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT,
        0u, sizeof(*pc), pc);
    vk->CmdBindVertexBuffers(cmd, 0u, 1u, &vi->vb[frame_idx].buf, &off);
}

BLOOD_VK_INTERNAL void blood_vk_image_draw_band(
    const BloodVkImage *vi, VkCommandBuffer cmd, uint32_t first, uint32_t count) {
    if (vi == NULL || cmd == VK_NULL_HANDLE || count == 0u || vi->pipeline == VK_NULL_HANDLE) return;
    const BloodVkImageVk *vk = &vi->vk;
    uint32_t i = 0u;
    while (i < count) {
        uint32_t slot_idx = vi->slot_order[first + i];
        uint32_t j = i + 1u;
        while (j < count && vi->slot_order[first + j] == slot_idx) j++;
        if (slot_idx < BLOOD_VK_IMAGE_MAX && vi->slots[slot_idx].image != VK_NULL_HANDLE) {
            VkDescriptorSet ds = vi->desc_sets[slot_idx];
            vk->CmdBindDescriptorSets(
                cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, vi->pipeline_layout,
                0u, 1u, &ds, 0u, NULL);
            vk->CmdDraw(cmd, 6u, j - i, 0u, first + i);
        }
        i = j;
    }
}

BLOOD_VK_INTERNAL void blood_vk_image_commit_submit(BloodVkImage *vi, uint32_t frame_idx) {
    if (vi == NULL || frame_idx >= BLOOD_VK_IMAGE_FRAMES) return;
    const uint32_t n = vi->upload_count[frame_idx];
    for (uint32_t i = 0u; i < n && i < BLOOD_VK_IMAGE_MAX; i++) {
        uint32_t slot_idx = vi->upload_slots[frame_idx][i];
        if (slot_idx >= BLOOD_VK_IMAGE_MAX) continue;
        ViImageSlot *s = &vi->slots[slot_idx];
        if (s->has_pending) {
            free(s->pending);
            s->pending = NULL;
            s->pending_len = 0u;
            s->has_pending = false;
        }
    }
    vi->upload_count[frame_idx] = 0u;
}
