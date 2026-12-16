#pragma once

/**
 * @file hw_revision_service.h
 * @brief The board revision in use (ENTITY-MIB entPhysicalHardwareRev, status screen, benchinfo):
 *        the stored one (hidden menu command hwrev), else what GP29 shows. Core 0 only.
 *        The rules are lib/hw_revision, the files lib/settings hw_revision_store.h.
 */

#include <stdint.h>

/// Read GP29 and the stored revision (LittleFS mounted, before hostStatsBegin). The ADC is
/// shared with cpu_temp on the same core; each reading selects its own input
void hwRevisionBegin();

/// What SNMP reports, e.g. "RF-Power-Monitor rev 3"
const char* hwRevisionDescription();

/// The code: "1.1", "2", "3", or "2/3" when detected without a divider
const char* hwRevisionCode();

/// true if the revision comes from the stored copies, false if from GP29
bool hwRevisionStored();

/// The GP29 reading at boot (average ADC counts with the pull-down on)
uint16_t hwRevisionVsysCounts();

/**
 * @brief Store a revision and use it from now on
 * @param code "1.1", "2" or "3"
 * @return false for an unknown code or a failed write (the revision in use is unchanged)
 */
bool hwRevisionSet(const char* code);

/// Remove the stored revision and use GP29's again
bool hwRevisionClear();
