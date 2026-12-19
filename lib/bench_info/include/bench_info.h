#pragma once

/**
 * @file bench_info.h
 * @brief The device data block printed by the hidden menu command `benchinfo`
 *        for the bench tool (tools/bench_device.py). Pure C++, host tested.
 *
 * One key=value per line between fixed markers, lines ending in CRLF:
 *
 *     BENCHINFO BEGIN
 *     hostname=RF-Power-A1B2C3
 *     mac=2C:CF:67:A1:B2:C3
 *     serial=E6614103E7A1B2C3
 *     firmware=3.5.0
 *     fwkey=0123456789abcdef
 *     password=k7mq2xr9tp
 *     locked=1
 *     lost=0
 *     updatedefault=http://10.132.0.45:8074
 *     updatedefaultkey=1
 *     hwrev=3
 *     hwrevsource=stored
 *     snmpfp=1687a70717a59a39
 *     snmpdefault=42baf062bad85691
 *     BENCHINFO END
 *
 * hwrev and hwrevsource came with 3.8.0 (the bench tool treats them as optional): the board
 * revision code and whether it is stored (hwrev) or detected from GP29.
 * snmpfp and snmpdefault came with 3.9.0: snmpFingerprint() of the SNMP settings in use and of
 * the SNMP bench default (hidden command snmpdefault), or "none"; never the community itself.
 */

#include <stddef.h>
#include <stdint.h>
#include <settings_codec.h>

/// Room for the whole block with the longest values (32-character hostname, 16-character
/// version, 127-character update URL, 15-character revision code, two 16-character fingerprints)
static const size_t BENCH_INFO_MAX = 512;

/// What the bench tool needs from the device; nullptr strings print as empty values
struct BenchInfo {
    const char* hostname;  // name in use (DHCP, mDNS, sysName)
    uint8_t mac[6];
    const char* serial;    // board serial number (hex)
    const char* firmware;  // running firmware version
    const char* fwKey;     // fingerprint of the key the firmware trusts (16 hex)
    const char* password;  // device default web password
    bool locked;           // default password locked (on the label)
    bool passwordLost;     // no valid copy was found at boot while locked
    const char* updateDefault;  // update server kept through a factory reset: URL or "dhcp"; nullptr prints "none"
    bool updateDefaultKey;      // that default has the shared key (the key itself is never printed)
    const char* hwRevision;     // board revision code ("1.1", "2", "3", "2/3" when detected)
    bool hwRevisionStored;      // stored with hwrev (true) or detected from GP29 (false)
    const char* snmpFp;         // snmpFingerprint of the SNMP settings in use
    const char* snmpDefaultFp;  // snmpFingerprint of the SNMP bench default; nullptr prints "none"
};

/**
 * @brief Write the block into out
 * @return Its length, or 0 if it does not fit in size bytes (out[0] is then
 *         '\0' when size > 0)
 */
size_t formatBenchInfo(const BenchInfo& info, char* out, size_t size);

/// Length of an SNMP settings fingerprint in hex characters (8 bytes)
static const size_t SNMP_FINGERPRINT_HEX = 16;

/**
 * @brief Fingerprint of the SNMP settings, so the bench tool can check what a board holds
 *        without the community being printed: lowercase hex of an 8-byte BLAKE2b (not keyed)
 *        over community "\n" sysContact "\n" sysLocation "\n" trap "\n" version, where trap
 *        is "dhcp" when trapFromDhcp, else trapTarget, and version is "1" or "2c".
 *        tools/bench_device.py snmp_fingerprint() computes the same.
 * @param s   Settings (only the SNMP fields are used)
 * @param out Receives SNMP_FINGERPRINT_HEX characters and a terminator
 */
void snmpFingerprint(const Settings& s, char out[SNMP_FINGERPRINT_HEX + 1]);
