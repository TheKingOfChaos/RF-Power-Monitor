#pragma once

/**
 * @file hw_revision.h
 * @brief Which board the firmware runs on (ENTITY-MIB entPhysicalHardwareRev): the boards it
 *        knows, the stored revision's two copies, and the GP29 fallback. Pure C++, host tested.
 *
 * One firmware image runs on every board, and the pin map is the same, so the board cannot be
 * read from the pins alone. The bench tool stores the revision (hidden menu command hwrev) in two
 * copies, A (data/hw_revision.txt) and B (data/hw_revision_b.txt), each holding one code ("1.1",
 * "2" or "3"). Every save writes A first, then B, so a valid A is the newer one. A factory reset
 * keeps them: the revision belongs to the board, not to its settings.
 *
 * Without a stored revision the firmware reads GP29 with its pull-down on: the Raspberry Pi Pico
 * (and the W5500-EVB-Pico-PoE of rev 1.1) has a VSYS/3 divider there, the rev 2 and rev 3 boards
 * leave GP29 unconnected. That tells rev 1.1 from "rev 2 or 3", not rev 2 from rev 3.
 */

#include <stddef.h>
#include <stdint.h>

/// A board the firmware knows
struct HwRevisionInfo {
    const char* code;         ///< What is stored and typed (hwrev 3): "1.1", "2", "3"
    const char* description;  ///< What SNMP reports (entPhysicalHardwareRev), at most 64 characters
};

/// The boards that can be stored, oldest first
extern const HwRevisionInfo HW_REVISIONS[];
extern const size_t HW_REVISION_COUNT;

/// Code and description when GP29 shows no divider and nothing is stored (it cannot be stored)
extern const HwRevisionInfo HW_REVISION_DETECTED_REV2_OR_3;

/// Largest copy file read (a code and a line ending fit with room to spare; anything longer is invalid)
static const size_t HW_REVISION_FILE_MAX = 16;

/// GP29 at or above this many ADC counts (12 bit, 3.3 V full scale: about 0.25 V) with the
/// pull-down on means the Pico's VSYS/3 divider is there. Rev 1.1 reads about 0.5-1 V (VSYS 4.7-5 V
/// through 200k/100k against the ~50 kohm pull-down); an unconnected pin reads a few counts.
static const uint16_t HW_VSYS_DIVIDER_MIN_COUNTS = 310;

/**
 * @brief The known board with this code: text, optionally followed by spaces, CR or LF (a
 *        stored copy or a typed command); nothing else around it, case sensitive
 * @return The board, or nullptr (nullptr text, empty, unknown code, longer than
 *         HW_REVISION_FILE_MAX - 1 characters)
 */
const HwRevisionInfo* hwRevisionFind(const char* text);

/// true if a GP29 reading (average ADC counts, pull-down on) shows the Pico's VSYS/3 divider
bool hwVsysDividerPresent(uint16_t adcCounts);

/// The board GP29 points to: rev 1.1 with the divider, else HW_REVISION_DETECTED_REV2_OR_3
const HwRevisionInfo& hwRevisionDetected(bool vsysDivider);

/// Where the revision in use comes from
enum class HwRevisionSource : uint8_t {
    CopyA,     ///< copy A is valid
    CopyB,     ///< copy A is not, copy B is
    Detected,  ///< neither copy is valid: GP29
};

/// What to do with the two copies at boot
struct HwRevisionChoice {
    HwRevisionSource source;
    const HwRevisionInfo* revision;  ///< never nullptr
    bool writeA;                     ///< copy A must be rewritten (copy B holds the revision)
    bool writeB;                     ///< copy B must be rewritten (missing, invalid or different)
};

/**
 * @brief Decide which revision to use and which copy to repair
 *
 * A valid copy A wins, and copy B is rewritten when it is invalid or differs. With only copy B
 * valid, copy A is rewritten from it. With neither valid nothing is written: the revision comes
 * from GP29, and the copies stay as they are (the bench tool stores a revision again).
 * @param a           Contents of copy A, nullptr if the file is missing
 * @param b           Contents of copy B, nullptr if the file is missing
 * @param vsysDivider hwVsysDividerPresent() of the GP29 reading
 */
HwRevisionChoice chooseHwRevision(const char* a, const char* b, bool vsysDivider);
