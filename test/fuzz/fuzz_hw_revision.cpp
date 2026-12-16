/**
 * @file fuzz_hw_revision.cpp
 * @brief Fuzz the stored board revision copies (lib/hw_revision): the flash input read at boot
 *
 * Input: [byte 0: bit 0 = GP29 shows the divider][copy A][0x00][copy B]; a copy is missing
 * (nullptr) when the input ends before it. Checks the documented promises: the choice always has
 * a revision; a copy is used only if hwRevisionFind() accepts it, and then its revision is the
 * one stored; a copy is rewritten only from the other, valid copy and never when both agree;
 * with no valid copy the revision is GP29's and nothing is written.
 */
#include <string>

#include <hw_revision.h>

#include "fuzz_common.h"

extern "C" int LLVMFuzzerTestOneInput(const uint8_t* data, size_t size) {
    FuzzInput in(data, size);
    bool divider = (in.byte() & 1) != 0;
    size_t len = 0;
    const uint8_t* rest = in.rest(len);
    std::string all((const char*)rest, len);
    size_t sep = all.find('\0');
    bool haveA = len > 0;
    bool haveB = sep != std::string::npos;
    std::vector<char> a = fuzzString((const uint8_t*)all.data(), haveB ? sep : all.size());
    std::vector<char> b = haveB ? fuzzString((const uint8_t*)all.data() + sep + 1, all.size() - sep - 1)
                                : std::vector<char>(1, '\0');
    const char* pa = haveA ? a.data() : nullptr;
    const char* pb = haveB ? b.data() : nullptr;

    const HwRevisionInfo* ra = hwRevisionFind(pa);
    const HwRevisionInfo* rb = hwRevisionFind(pb);
    // Found revisions are known boards, never the detected-only one
    for (const HwRevisionInfo* r : {ra, rb}) {
        if (r == nullptr) continue;
        if (r < &HW_REVISIONS[0] || r >= &HW_REVISIONS[HW_REVISION_COUNT]) __builtin_trap();
    }

    HwRevisionChoice c = chooseHwRevision(pa, pb, divider);
    if (c.revision == nullptr) __builtin_trap();
    switch (c.source) {
    case HwRevisionSource::CopyA:
        if (ra == nullptr || c.revision != ra || c.writeA || c.writeB != (rb != ra)) __builtin_trap();
        break;
    case HwRevisionSource::CopyB:
        if (ra != nullptr || rb == nullptr || c.revision != rb || !c.writeA || c.writeB) __builtin_trap();
        break;
    case HwRevisionSource::Detected:
        if (ra != nullptr || rb != nullptr || c.writeA || c.writeB) __builtin_trap();
        if (c.revision != &hwRevisionDetected(divider)) __builtin_trap();
        break;
    default:
        __builtin_trap();
    }
    return 0;
}
