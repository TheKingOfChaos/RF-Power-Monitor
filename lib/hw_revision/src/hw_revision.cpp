#include "hw_revision.h"

#include <string.h>

// The rev 1.1 text is what every firmware before 3.8.0 reported (HARDWARE_REVISION), so a rev 1.1
// board reports the same as before
const HwRevisionInfo HW_REVISIONS[] = {
    {"1.1", "W5500-EVB-Pico-PoE + carrier rev 1.1"},
    {"2", "RF-Power-Monitor rev 2"},
    {"3", "RF-Power-Monitor rev 3"},
};
const size_t HW_REVISION_COUNT = sizeof(HW_REVISIONS) / sizeof(HW_REVISIONS[0]);

const HwRevisionInfo HW_REVISION_DETECTED_REV2_OR_3 = {"2/3", "RF-Power-Monitor rev 2 or 3"};

const HwRevisionInfo* hwRevisionFind(const char* text) {
    if (text == nullptr) return nullptr;
    size_t len = strnlen(text, HW_REVISION_FILE_MAX);
    if (len >= HW_REVISION_FILE_MAX) return nullptr;
    size_t end = len;
    while (end > 0 && (text[end - 1] == ' ' || text[end - 1] == '\r' || text[end - 1] == '\n')) end--;
    if (end == 0) return nullptr;
    for (size_t i = 0; i < HW_REVISION_COUNT; i++) {
        const char* code = HW_REVISIONS[i].code;
        if (strlen(code) == end && memcmp(code, text, end) == 0) return &HW_REVISIONS[i];
    }
    return nullptr;
}

bool hwVsysDividerPresent(uint16_t adcCounts) {
    return adcCounts >= HW_VSYS_DIVIDER_MIN_COUNTS;
}

const HwRevisionInfo& hwRevisionDetected(bool vsysDivider) {
    return vsysDivider ? HW_REVISIONS[0] : HW_REVISION_DETECTED_REV2_OR_3;
}

HwRevisionChoice chooseHwRevision(const char* a, const char* b, bool vsysDivider) {
    const HwRevisionInfo* ra = hwRevisionFind(a);
    const HwRevisionInfo* rb = hwRevisionFind(b);
    if (ra != nullptr) return {HwRevisionSource::CopyA, ra, false, rb != ra};
    if (rb != nullptr) return {HwRevisionSource::CopyB, rb, true, false};
    return {HwRevisionSource::Detected, &hwRevisionDetected(vsysDivider), false, false};
}
