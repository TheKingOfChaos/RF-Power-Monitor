#pragma once

/**
 * @file settings.h
 * @brief Settings persistence on the Pico's internal flash (LittleFS).
 *
 * Two copies are stored (slot A and slot B). See settings_codec.h for the
 * storage model and validation rules. This layer only does file I/O; all
 * logic that can run on the host lives in settings_codec.
 */

#include <Arduino.h>
#include "settings_codec.h"

/// Default slot paths, kept from v1 so existing devices keep their settings
extern const char* const SETTINGS_FILE_A;
extern const char* const SETTINGS_FILE_B;

/**
 * @brief Reads and writes the two settings copies at a pair of paths
 *
 * Production code uses the default paths; tests use their own paths so they
 * never touch the device's real settings.
 */
class SettingsStore {
public:
    SettingsStore(const char* pathA, const char* pathB) : _pathA(pathA), _pathB(pathB) {}

    /**
     * @brief Load the newest valid copy
     *
     * LittleFS must already be mounted. Invalid copies are logged and ignored.
     *
     * @param out Receives the loaded settings, or factory defaults if no copy is valid
     * @return The slot loaded from, or SettingsSlot::None if defaults were used
     */
    SettingsSlot load(Settings& out);

    /**
     * @brief Save settings to the inactive slot and make it active
     *
     * The sequence number is assigned here (active sequence + 1), so callers
     * cannot make a save older than the copy already stored. The file is read
     * back and parsed before it is considered saved.
     *
     * @param s Settings to save; s.sequence and s.version are updated on success
     * @return true if the new copy was written and verified
     */
    bool save(Settings& s);

    /// Remove both copies (the next load gives defaults, the next save starts at slot A).
    /// The older copy goes first: power lost in between leaves the newest, never an older one
    bool clear();

    /// clear()'s first step: remove the older copy (none to remove is fine); public for its test
    bool clearOlderCopy();

    /// Slot that the last load() or save() selected
    SettingsSlot activeSlot() const { return _active; }

    /// Sequence of the active copy
    uint32_t activeSequence() const { return _activeSequence; }

    /// Path of a slot
    const char* pathFor(SettingsSlot slot) const { return slot == SettingsSlot::B ? _pathB : _pathA; }

private:
    bool readSlot(const char* path, Settings& out);

    const char* _pathA;
    const char* _pathB;
    SettingsSlot _active = SettingsSlot::None;
    uint32_t _activeSequence = 0;
};

/// Settings in use by the firmware
extern Settings currentSettings;

/// true once loadSettings() has run
extern bool settingsLoaded;

/**
 * @brief Load currentSettings from the default store, saving defaults if no copy is valid
 * @return true if valid settings were loaded or defaults were saved
 */
bool loadSettings();

/**
 * @brief Delete files left behind by older firmware
 *
 * Removes /config.bak, /config.schema.json (pre-v3 firmware) and
 * data/active_file (v3.0 pointer file). Missing files are ignored.
 *
 * @return Number of files removed
 */
uint8_t removeLegacyFiles();

/**
 * @brief Save currentSettings to the default store
 * @return true if saved and verified
 */
bool saveSettings();

/// Paths of the SNMP bench default (hidden command snmpdefault): kept through a factory reset.
/// The files use the settings layout (settingsToJson): a firmware that changes SETTINGS_VERSION
/// must keep these loadable too (migration, or the old layout's files kept), as for SETTINGS_FILE_A/B
extern const char* const SNMP_BENCH_DEFAULTS_FILE_A;
extern const char* const SNMP_BENCH_DEFAULTS_FILE_B;

/**
 * @brief Settings after a factory reset: factory defaults, with the SNMP bench default's
 *        SNMP settings (applySnmpBenchDefaults) when one is stored, saved to current
 * @param current      Store of the settings in use (loaded before, so it knows its slots)
 * @param snmpDefaults Store of the SNMP bench default (left unchanged)
 * @param out          Receives the settings now in use
 * @return false if saving failed
 *
 * Without memory to read the default, the plain factory defaults are applied and saved.
 */
bool factoryResetSettings(SettingsStore& current, SettingsStore& snmpDefaults, Settings& out);

/// factoryResetSettings with the caller's scratch copy for the default (nullptr: none, as when
/// out of memory: the plain factory defaults are applied)
bool factoryResetSettings(SettingsStore& current, SettingsStore& snmpDefaults, Settings& out, Settings* scratch);

/// factoryResetSettings on the default stores, into currentSettings (factory reset button)
bool resetSettingsToFactory();

/**
 * @brief Keep the SNMP settings of currentSettings as the SNMP bench default (snmpdefault)
 *
 * Only the SNMP fields are stored (community, sysContact, sysLocation, trap destination,
 * trap from DHCP, trap version) over factory defaults; sysName and the network are not.
 */
bool saveSnmpBenchDefaults();

/// Remove the SNMP bench default (snmpdefault clear): a factory reset then sets community public
bool clearSnmpBenchDefaults();

/// The SNMP bench default into out; false (out = factory defaults) if none is stored
bool loadSnmpBenchDefaults(Settings& out);
