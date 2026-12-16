#include "hw_revision_store.h"

#include <Arduino.h>
#include <LittleFS.h>
#include <string.h>

#include "ab_files.h"

const char* const HW_REVISION_FILE_A = "data/hw_revision.txt";
const char* const HW_REVISION_FILE_B = "data/hw_revision_b.txt";

/**
 * @brief Read one copy into buf (HW_REVISION_FILE_MAX bytes)
 * @return buf, or nullptr if the file is missing or too long to be a code
 */
static const char* readCopy(const char* path, char* buf) {
    bool tooBig = false;
    if (!LittleFS.exists(path) || !abReadFile(path, buf, HW_REVISION_FILE_MAX, tooBig)) return nullptr;
    return tooBig ? "" : buf;  // too long: invalid, but the file is there
}

bool HwRevisionStore::writeCopy(const char* path, const HwRevisionInfo& rev) {
    char data[HW_REVISION_FILE_MAX];
    size_t len = strlen(rev.code);
    memcpy(data, rev.code, len);
    data[len++] = '\n';
    if (!abWriteFile("Hardware revision", path, data, len)) return false;
    char check[HW_REVISION_FILE_MAX];
    if (hwRevisionFind(readCopy(path, check)) != &rev) {
        Serial.printf("Hardware revision %s: verification failed\r\n", path);
        return false;
    }
    return true;
}

HwRevisionChoice HwRevisionStore::load(bool vsysDivider, bool& repaired) {
    char a[HW_REVISION_FILE_MAX], b[HW_REVISION_FILE_MAX];
    HwRevisionChoice c = chooseHwRevision(readCopy(_pathA, a), readCopy(_pathB, b), vsysDivider);
    repaired = true;
    if (c.writeA && !writeCopy(_pathA, *c.revision)) repaired = false;
    if (c.writeB && !writeCopy(_pathB, *c.revision)) repaired = false;
    return c;
}

bool HwRevisionStore::save(const char* code) {
    const HwRevisionInfo* rev = hwRevisionFind(code);
    if (rev == nullptr) return false;
    return writeCopy(_pathA, *rev) && writeCopy(_pathB, *rev);
}

bool HwRevisionStore::clear() {
    bool ok = true;
    const char* paths[] = {_pathA, _pathB};
    for (const char* path : paths) {
        if (LittleFS.exists(path) && !LittleFS.remove(path)) ok = false;
    }
    return ok;
}
