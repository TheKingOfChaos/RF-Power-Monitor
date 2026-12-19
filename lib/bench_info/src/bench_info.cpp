#include "bench_info.h"

#include <stdio.h>
#include <string.h>
#include <monocypher.h>

/// The value, or "" for nullptr
static const char* text(const char* s) { return s != nullptr ? s : ""; }

size_t formatBenchInfo(const BenchInfo& info, char* out, size_t size) {
    if (size == 0) return 0;
    const uint8_t* m = info.mac;
    int n = snprintf(out, size,
                     "BENCHINFO BEGIN\r\n"
                     "hostname=%s\r\n"
                     "mac=%02X:%02X:%02X:%02X:%02X:%02X\r\n"
                     "serial=%s\r\n"
                     "firmware=%s\r\n"
                     "fwkey=%s\r\n"
                     "password=%s\r\n"
                     "locked=%d\r\n"
                     "lost=%d\r\n"
                     "updatedefault=%s\r\n"
                     "updatedefaultkey=%d\r\n"
                     "hwrev=%s\r\n"
                     "hwrevsource=%s\r\n"
                     "snmpfp=%s\r\n"
                     "snmpdefault=%s\r\n"
                     "BENCHINFO END\r\n",
                     text(info.hostname), m[0], m[1], m[2], m[3], m[4], m[5], text(info.serial),
                     text(info.firmware), text(info.fwKey), text(info.password), info.locked ? 1 : 0,
                     info.passwordLost ? 1 : 0, info.updateDefault != nullptr ? info.updateDefault : "none",
                     info.updateDefaultKey ? 1 : 0, text(info.hwRevision),
                     info.hwRevisionStored ? "stored" : "detected", text(info.snmpFp),
                     info.snmpDefaultFp != nullptr ? info.snmpDefaultFp : "none");
    if (n < 0 || (size_t)n >= size) {
        out[0] = '\0';
        return 0;
    }
    return (size_t)n;
}

/// Add text and, unless last, the "\n" separator to the hash
static void hashField(crypto_blake2b_ctx* ctx, const char* text, bool last) {
    crypto_blake2b_update(ctx, (const uint8_t*)text, strlen(text));
    if (!last) crypto_blake2b_update(ctx, (const uint8_t*)"\n", 1);
}

void snmpFingerprint(const Settings& s, char out[SNMP_FINGERPRINT_HEX + 1]) {
    // Static, not on core 0's small stack (~224 bytes); benchinfo runs on core 0 only
    static crypto_blake2b_ctx ctx;
    crypto_blake2b_init(&ctx, SNMP_FINGERPRINT_HEX / 2);
    hashField(&ctx, s.community, false);
    hashField(&ctx, s.sysContact, false);
    hashField(&ctx, s.sysLocation, false);
    hashField(&ctx, s.trapFromDhcp ? "dhcp" : s.trapTarget, false);
    hashField(&ctx, s.trapVersion == TRAP_VERSION_V1 ? "1" : "2c", true);
    uint8_t hash[SNMP_FINGERPRINT_HEX / 2];
    crypto_blake2b_final(&ctx, hash);
    static const char HEX[] = "0123456789abcdef";
    for (size_t i = 0; i < sizeof(hash); i++) {
        out[2 * i] = HEX[hash[i] >> 4];
        out[2 * i + 1] = HEX[hash[i] & 0x0f];
    }
    out[SNMP_FINGERPRINT_HEX] = '\0';
}
