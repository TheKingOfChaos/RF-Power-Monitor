#pragma once

/**
 * @file hw_revision_store.h
 * @brief The stored board revision (hidden menu command hwrev) on LittleFS: two copies,
 *        written A then B, read and repaired at boot. The pure rules are lib/hw_revision.
 *
 * A factory reset does not touch these files: the revision belongs to the board.
 */

#include <hw_revision.h>

/// Default paths of the two copies
extern const char* const HW_REVISION_FILE_A;
extern const char* const HW_REVISION_FILE_B;

/**
 * @brief Reads and writes the two copies at a pair of paths
 *
 * Production code uses the default paths; tests use their own.
 */
class HwRevisionStore {
public:
    HwRevisionStore(const char* pathA, const char* pathB) : _pathA(pathA), _pathB(pathB) {}

    /**
     * @brief Read both copies, choose the revision and rewrite a copy that needs it
     *        (LittleFS must be mounted)
     * @param vsysDivider GP29 shows the Pico's VSYS/3 divider (used when no copy is valid)
     * @param repaired    Set to false if a copy needed rewriting and the write failed
     */
    HwRevisionChoice load(bool vsysDivider, bool& repaired);

    /**
     * @brief Store a revision: copy A, then copy B, each read back
     * @param code A code hwRevisionFind() knows ("1.1", "2", "3")
     * @return false for an unknown code (nothing written) or a failed write
     */
    bool save(const char* code);

    /// Remove both copies: the revision comes from GP29 again
    bool clear();

private:
    bool writeCopy(const char* path, const HwRevisionInfo& rev);
    const char* _pathA;
    const char* _pathB;
};
