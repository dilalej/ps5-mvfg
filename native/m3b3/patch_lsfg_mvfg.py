#!/usr/bin/env python3
"""patch_lsfg_mvfg.py - the game motion-vector frame generation (2026-11-28, MVFG-DESIGN.md phase 3, HANDOFF item 51).

The motion-vector generator (mvfg.inc) records its own passes in place of LSFG's chain but keeps everything around it:
the frame ring the worker copies the game's frames into, and the output images the present thread shows. It needs
from the backend:
    u64 Advance();                                  // what Record does to the frame count, without LSFG's passes
    VkImageView FrameView(u64 count) const;          // the ring image of frame `count` (sampled)
    VkImageView OutputView(u32 g, u32 target) const; // generation g's output in set `target` (storage)
    void* FrameMappedAt(u64 count) const;            // the ring image of frame `count`: its CPU mapping = GPU address
                                                     // (lsfg_hdr.inc builds its raw 2_10_10_10 descriptors from it)
    bool CreateMvfgOnly(...);                        // standalone MVFG-only backend (no Lossless.dll, ~450-500 MiB less)
    bool IsMvfgOnly() const;
Switching back to LSFG calls Reset() (its history images are stale by then).
Run on the /tmp work copy after patch_lsfg_multigen.py (setup.sh, G6_MVFG=1). Anchors must match exactly once.
"""
import sys

TAG = "the game MVFG"
S = "/tmp/lsfg-src/"


def patch(name, subs):
    path = S + name
    text = open(path).read()
    if TAG in text:
        print(f"{path}: already patched")
        return
    for old, new in subs:
        n = text.count(old)
        if n != 1:
            sys.exit(f"FAIL {path}: anchor matched {n}x:\n{old[:200]}")
        text = text.replace(old, new)
    open(path, "w").write(text)
    print(f"patched {path} ({len(subs)} edits)")


patch("lsfg_backend.h", [
    ("\tbool Create(VkPhysicalDevice physical, VkDevice device, VmaAllocator allocator, const ShaderModules& modules, u32 width,\n"
     "\t\tu32 height, VkFormat frame_format, f32 flow_scale, std::string& error, int wide_flow = -1);",
     "\tbool Create(VkPhysicalDevice physical, VkDevice device, VmaAllocator allocator, const ShaderModules& modules, u32 width,\n"
     "\t\tu32 height, VkFormat frame_format, f32 flow_scale, std::string& error, int wide_flow = -1);\n"
     "\t/* " + TAG + ": standalone MVFG-only backend (zero Lossless.dll, saves ~450-500 MiB direct memory) */\n"
     "\tbool CreateMvfgOnly(VkPhysicalDevice physical, VkDevice device, VmaAllocator allocator, u32 width, u32 height,\n"
     "\t\tVkFormat frame_format, std::string& error);\n"
     "\tbool IsMvfgOnly() const { return m_mvfg_only; }"),
    ("\tbool Ready() const { return m_chain != nullptr; }",
     "\tbool Ready() const { return m_chain != nullptr || m_mvfg_only; }"),
    ("\tu64 Frames() const { return m_frames; }",
     "\t/* " + TAG + ": the frame count moved on without LSFG's passes (the motion-vector generator records its own) */\n"
     "\tu64 Advance() { m_frames++; return m_count++; }\n"
     "\tVkImageView FrameView(u64 count) const;\n"
     "\tVkImageView OutputView(u32 g, u32 target = 0) const;\n"
     "\tvoid* FrameMappedAt(u64 count) const;\n"
     "\tu64 Frames() const { return m_frames; }"),
    ("\tstd::unique_ptr<LsfgChain> m_chain;",
     "\tstd::unique_ptr<LsfgChain> m_chain;\n"
     "\tbool m_mvfg_only = false;\n"
     "\tstd::unique_ptr<LsfgImage> m_mvfg_frames[3];"),
])
patch("lsfg_backend.cpp", [
    ("void Backend::Destroy()\n{\n\tm_chain.reset();\n\tm_output.reset();\n"
     "\tfor (auto& set : m_outs)\n\t\tfor (auto& o : set)\n\t\t\to.reset();",
     "bool Backend::CreateMvfgOnly(VkPhysicalDevice physical, VkDevice device, VmaAllocator allocator, u32 width,\n"
     "\tu32 height, VkFormat frame_format, std::string& error)\n"
     "{\n"
     "\tDestroy();\n"
     "\tm_device.physical = physical;\n"
     "\tm_device.device = device;\n"
     "\tm_device.allocator = allocator;\n"
     "\tm_device.error.clear();\n"
     "\tm_notes.clear();\n"
     "\tconst auto storage = [&](VkFormat f) {\n"
     "\t\tVkFormatProperties props = {};\n"
     "\t\tvkGetPhysicalDeviceFormatProperties(physical, f, &props);\n"
     "\t\treturn (props.optimalTilingFeatures & VK_FORMAT_FEATURE_STORAGE_IMAGE_BIT) != 0;\n"
     "\t};\n"
     "\tconst auto sampled = [&](VkFormat f) {\n"
     "\t\tVkFormatProperties props = {};\n"
     "\t\tvkGetPhysicalDeviceFormatProperties(physical, f, &props);\n"
     "\t\treturn (props.optimalTilingFeatures & VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT) != 0;\n"
     "\t};\n"
     "\tif (!storage(kOutputFormat))\n"
     "\t{\n"
     "\t\terror = \"the driver takes no storage image in format \" + std::to_string(static_cast<int>(kOutputFormat));\n"
     "\t\treturn false;\n"
     "\t}\n"
     "\tif (!sampled(frame_format))\n"
     "\t{\n"
     "\t\terror = \"the driver cannot sample the frames' format \" + std::to_string(static_cast<int>(frame_format));\n"
     "\t\treturn false;\n"
     "\t}\n"
     "\tconst VkExtent2D extent{width, height};\n"
     "\tfor (int i = 0; i < 3 && m_device.Ok(); ++i)\n"
     "\t\tm_mvfg_frames[i] = std::make_unique<LsfgImage>(m_device, extent, frame_format,\n"
     "\t\t\tVK_IMAGE_USAGE_SAMPLED_BIT | VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT |\n"
     "\t\t\t\tVK_IMAGE_USAGE_TRANSFER_SRC_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT,\n"
     "\t\t\ttrue);\n"
     "\tm_output = std::make_unique<LsfgImage>(m_device, extent, kOutputFormat,\n"
     "\t\tVK_IMAGE_USAGE_STORAGE_BIT | VK_IMAGE_USAGE_SAMPLED_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT |\n"
     "\t\t\tVK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT,\n"
     "\t\ttrue);\n"
     "\tfor (u32 t = 0; t < 2 && m_device.Ok(); ++t)\n"
     "\t\tfor (u32 g = 0; g < 2 && m_device.Ok(); ++g)\n"
     "\t\t\tif (t != 0 || g != 0)\n"
     "\t\t\t\tm_outs[t][g] = std::make_unique<LsfgImage>(m_device, extent, kOutputFormat,\n"
     "\t\t\t\t\tVK_IMAGE_USAGE_STORAGE_BIT | VK_IMAGE_USAGE_SAMPLED_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT |\n"
     "\t\t\t\t\t\tVK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT,\n"
     "\t\t\t\t\ttrue);\n"
     "\tif (!m_device.Ok())\n"
     "\t{\n"
     "\t\terror = m_device.error.empty() ? std::string(\"mvfg-only image allocation failed\") : m_device.error;\n"
     "\t\tDestroy();\n"
     "\t\treturn false;\n"
     "\t}\n"
     "\tm_width = width;\n"
     "\tm_height = height;\n"
     "\tm_flow_scale = 1.0f;\n"
     "\tm_count = 0;\n"
     "\tm_frames = 0;\n"
     "\tm_generated = 0;\n"
     "\tm_mvfg_only = true;\n"
     "\tm_notes = \"standalone MVFG-only backend (no Lossless.dll)\";\n"
     "\treturn true;\n"
     "}\n\n"
     "void Backend::Destroy()\n{\n\tm_chain.reset();\n\tm_output.reset();\n"
     "\tfor (auto& set : m_outs)\n\t\tfor (auto& o : set)\n\t\t\to.reset();\n"
     "\tfor (auto& f : m_mvfg_frames)\n\t\tf.reset();\n"
     "\tm_mvfg_only = false;"),
    ("VkImage Backend::FrameImage() const\n{\n\treturn m_chain ? m_chain->Input(m_count).Handle() : VK_NULL_HANDLE;\n}\n\n"
     "VkImage Backend::FrameImage(u32 index) const\n{\n\treturn m_chain ? m_chain->Input(index).Handle() : VK_NULL_HANDLE;\n}",
     "VkImage Backend::FrameImage() const\n{\n"
     "\tif (m_mvfg_only)\n\t\treturn m_mvfg_frames[m_count % 3] ? m_mvfg_frames[m_count % 3]->Handle() : VK_NULL_HANDLE;\n"
     "\treturn m_chain ? m_chain->Input(m_count).Handle() : VK_NULL_HANDLE;\n}\n\n"
     "VkImage Backend::FrameImage(u32 index) const\n{\n"
     "\tif (m_mvfg_only)\n\t\treturn m_mvfg_frames[index % 3] ? m_mvfg_frames[index % 3]->Handle() : VK_NULL_HANDLE;\n"
     "\treturn m_chain ? m_chain->Input(index).Handle() : VK_NULL_HANDLE;\n}"),
    ("void* Backend::FrameMapped() const\n{\n\treturn m_chain ? m_chain->Input(m_count).Mapped() : nullptr;\n}",
     "void* Backend::FrameMapped() const\n{\n"
     "\tif (m_mvfg_only)\n\t\treturn m_mvfg_frames[m_count % 3] ? m_mvfg_frames[m_count % 3]->Mapped() : nullptr;\n"
     "\treturn m_chain ? m_chain->Input(m_count).Mapped() : nullptr;\n}"),
    ("bool Backend::Record(VkCommandBuffer cmd)\n{",
     "/* " + TAG + " */\n"
     "VkImageView Backend::FrameView(u64 count) const\n"
     "{\n"
     "\tif (m_mvfg_only)\n\t\treturn m_mvfg_frames[count % 3] ? m_mvfg_frames[count % 3]->View() : VK_NULL_HANDLE;\n"
     "\treturn m_chain ? m_chain->Input(count).View() : VK_NULL_HANDLE;\n"
     "}\n\n"
     "VkImageView Backend::OutputView(u32 g, u32 target) const\n"
     "{\n"
     "\tconst LsfgImage* const o = Out(g, target);\n"
     "\treturn o ? o->View() : VK_NULL_HANDLE;\n"
     "}\n\n"
     "void* Backend::FrameMappedAt(u64 count) const\n"
     "{\n"
     "\tif (m_mvfg_only)\n\t\treturn m_mvfg_frames[count % 3] ? m_mvfg_frames[count % 3]->Mapped() : nullptr;\n"
     "\treturn m_chain ? m_chain->Input(count).Mapped() : nullptr;\n"
     "}\n\n"
     "bool Backend::Record(VkCommandBuffer cmd)\n{"),
])
