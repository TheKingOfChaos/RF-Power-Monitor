// Host unit tests for lib/bench_info: the device data block the bench tool reads (tools/bench_device.py).
// Run: pio test -e native -f native/test_bench_info

#include <unity.h>
#include <string.h>
#include <bench_info.h>
#include <settings_codec.h>

void setUp() {}
void tearDown() {}

static const char EXPECTED[] =
    "BENCHINFO BEGIN\r\n"
    "hostname=RF-Power-A1B2C3\r\n"
    "mac=2C:CF:67:A1:B2:C3\r\n"
    "serial=E6614103E7A1B2C3\r\n"
    "firmware=3.5.0\r\n"
    "fwkey=0123456789abcdef\r\n"
    "password=k7mq2xr9tp\r\n"
    "locked=1\r\n"
    "lost=0\r\n"
    "updatedefault=http://10.132.0.45:8074\r\n"
    "updatedefaultkey=1\r\n"
    "hwrev=3\r\n"
    "hwrevsource=stored\r\n"
    "snmpfp=1687a70717a59a39\r\n"
    "snmpdefault=42baf062bad85691\r\n"
    "BENCHINFO END\r\n";

static BenchInfo sample() {
    BenchInfo info{};
    info.hostname = "RF-Power-A1B2C3";
    const uint8_t mac[6] = {0x2C, 0xCF, 0x67, 0xA1, 0xB2, 0xC3};
    memcpy(info.mac, mac, sizeof(mac));
    info.serial = "E6614103E7A1B2C3";
    info.firmware = "3.5.0";
    info.fwKey = "0123456789abcdef";
    info.password = "k7mq2xr9tp";
    info.locked = true;
    info.passwordLost = false;
    info.updateDefault = "http://10.132.0.45:8074";
    info.updateDefaultKey = true;
    info.hwRevision = "3";
    info.hwRevisionStored = true;
    info.snmpFp = "1687a70717a59a39";
    info.snmpDefaultFp = "42baf062bad85691";
    return info;
}

static void test_format_bench_info_exact_block() {
    char out[BENCH_INFO_MAX];
    size_t n = formatBenchInfo(sample(), out, sizeof(out));
    TEST_ASSERT_EQUAL_STRING(EXPECTED, out);
    TEST_ASSERT_EQUAL(strlen(EXPECTED), n);
}

static void test_format_bench_info_flags_print_as_digits() {
    BenchInfo info = sample();
    info.locked = false;
    info.passwordLost = true;
    char out[BENCH_INFO_MAX];
    TEST_ASSERT_TRUE(formatBenchInfo(info, out, sizeof(out)) > 0);
    TEST_ASSERT_NOT_NULL(strstr(out, "\r\nlocked=0\r\nlost=1\r\n"));
}

static void test_format_bench_info_too_small_returns_zero() {
    size_t len = strlen(EXPECTED);
    char out[BENCH_INFO_MAX];
    memset(out, 'x', sizeof(out));
    TEST_ASSERT_EQUAL(0, formatBenchInfo(sample(), out, len));  // no room for the NUL
    TEST_ASSERT_EQUAL_CHAR('\0', out[0]);
    TEST_ASSERT_EQUAL(len, formatBenchInfo(sample(), out, len + 1));
}

static void test_format_bench_info_zero_size_writes_nothing() {
    char out[1] = {'x'};
    TEST_ASSERT_EQUAL(0, formatBenchInfo(sample(), out, 0));
    TEST_ASSERT_EQUAL_CHAR('x', out[0]);
}

static void test_format_bench_info_null_fields_print_empty() {
    BenchInfo info = sample();
    info.serial = nullptr;
    info.password = nullptr;
    char out[BENCH_INFO_MAX];
    TEST_ASSERT_TRUE(formatBenchInfo(info, out, sizeof(out)) > 0);
    TEST_ASSERT_NOT_NULL(strstr(out, "\r\nserial=\r\n"));
    TEST_ASSERT_NOT_NULL(strstr(out, "\r\npassword=\r\n"));
}

static void test_format_bench_info_no_update_default_prints_none() {
    BenchInfo info = sample();
    info.updateDefault = nullptr;
    info.updateDefaultKey = false;
    char out[BENCH_INFO_MAX];
    TEST_ASSERT_TRUE(formatBenchInfo(info, out, sizeof(out)) > 0);
    TEST_ASSERT_NOT_NULL(strstr(out, "\r\nupdatedefault=none\r\nupdatedefaultkey=0\r\n"));
}

static void test_format_bench_info_longest_values_fit() {
    static char url[128];
    memset(url, 'u', 127);  // UPDATE_URL_MAX characters
    url[127] = '\0';
    BenchInfo info = sample();
    info.hostname = "abcdefghijklmnopqrstuvwxyz012345";
    info.firmware = "3.5.0-rc.12345678";
    info.updateDefault = url;
    info.hwRevision = "123456789012345";  // HW_REVISION_FILE_MAX - 1 characters
    info.snmpFp = "0123456789abcdef";
    info.snmpDefaultFp = "fedcba9876543210";
    char out[BENCH_INFO_MAX];
    TEST_ASSERT_TRUE(formatBenchInfo(info, out, sizeof(out)) > 0);
    TEST_ASSERT_NOT_NULL(strstr(out, "snmpdefault=fedcba9876543210\r\nBENCHINFO END\r\n"));
}

static void test_format_bench_info_detected_revision_prints_source_detected() {
    BenchInfo info = sample();
    info.hwRevision = "2/3";
    info.hwRevisionStored = false;
    char out[BENCH_INFO_MAX];
    TEST_ASSERT_TRUE(formatBenchInfo(info, out, sizeof(out)) > 0);
    TEST_ASSERT_NOT_NULL(strstr(out, "\r\nhwrev=2/3\r\nhwrevsource=detected\r\n"));
}

static void test_format_bench_info_null_revision_prints_empty() {
    BenchInfo info = sample();
    info.hwRevision = nullptr;
    char out[BENCH_INFO_MAX];
    TEST_ASSERT_TRUE(formatBenchInfo(info, out, sizeof(out)) > 0);
    TEST_ASSERT_NOT_NULL(strstr(out, "\r\nhwrev=\r\n"));
}

static void test_format_bench_info_longest_hostname_fits() {
    BenchInfo info = sample();
    info.hostname = "abcdefghijklmnopqrstuvwxyz012345";  // 32, HOSTNAME_MAX_LENGTH
    info.firmware = "3.5.0-rc.12345678";                   // 16, the slot header's version field
    char out[BENCH_INFO_MAX];
    TEST_ASSERT_TRUE(formatBenchInfo(info, out, sizeof(out)) > 0);
    TEST_ASSERT_NOT_NULL(strstr(out, "hostname=abcdefghijklmnopqrstuvwxyz012345\r\n"));
}

static void test_format_bench_info_prints_snmp_fingerprints() {
    BenchInfo info = sample();
    char out[BENCH_INFO_MAX];
    TEST_ASSERT_TRUE(formatBenchInfo(info, out, sizeof(out)) > 0);
    TEST_ASSERT_NOT_NULL(strstr(out, "\r\nhwrevsource=stored\r\nsnmpfp=1687a70717a59a39\r\n"
                                     "snmpdefault=42baf062bad85691\r\nBENCHINFO END\r\n"));
}

static void test_format_bench_info_snmp_default_none_when_null() {
    BenchInfo info = sample();
    info.snmpDefaultFp = nullptr;
    char out[BENCH_INFO_MAX];
    TEST_ASSERT_TRUE(formatBenchInfo(info, out, sizeof(out)) > 0);
    TEST_ASSERT_NOT_NULL(strstr(out, "\r\nsnmpdefault=none\r\n"));
}

// snmpFingerprint: vectors from Python hashlib.blake2b(text, digest_size=8), also in test/tools
static Settings snmpSample() {
    Settings s;
    settingsDefaults(s);
    strcpy(s.community, "rfit");
    strcpy(s.sysContact, "ops@example.com");
    strcpy(s.sysLocation, "Rack 4");
    strcpy(s.trapTarget, "10.0.0.9");  // kept for switching back; the fingerprint says dhcp
    s.trapFromDhcp = true;
    s.trapVersion = TRAP_VERSION_V2C;
    return s;
}

static void test_snmp_fingerprint_factory_defaults_matches_python_vector() {
    Settings s;
    settingsDefaults(s);
    char fp[SNMP_FINGERPRINT_HEX + 1];
    snmpFingerprint(s, fp);
    TEST_ASSERT_EQUAL_STRING("42baf062bad85691", fp);
}

static void test_snmp_fingerprint_trap_from_dhcp_uses_dhcp_text() {
    Settings s = snmpSample();
    char fp[SNMP_FINGERPRINT_HEX + 1];
    snmpFingerprint(s, fp);
    TEST_ASSERT_EQUAL_STRING("1687a70717a59a39", fp);
}

static void test_snmp_fingerprint_ipv6_trap_target() {
    Settings s = snmpSample();
    strcpy(s.trapTarget, "2001:db8::162");
    s.trapFromDhcp = false;
    char fp[SNMP_FINGERPRINT_HEX + 1];
    snmpFingerprint(s, fp);
    TEST_ASSERT_EQUAL_STRING("14579425df9c3cc7", fp);
}

static void test_snmp_fingerprint_community_case_matters() {
    Settings s = snmpSample();
    strcpy(s.community, "Rfit");
    char fp[SNMP_FINGERPRINT_HEX + 1];
    snmpFingerprint(s, fp);
    TEST_ASSERT_EQUAL_STRING("a162cded0d296e62", fp);
}

static void test_snmp_fingerprint_longest_values_terminated() {
    Settings s = snmpSample();
    memset(s.community, 'c', COMMUNITY_MAX_LENGTH);
    s.community[COMMUNITY_MAX_LENGTH] = '\0';
    memset(s.sysContact, 'o', SYS_TEXT_MAX_LENGTH);
    s.sysContact[SYS_TEXT_MAX_LENGTH] = '\0';
    memset(s.sysLocation, 'l', SYS_TEXT_MAX_LENGTH);
    s.sysLocation[SYS_TEXT_MAX_LENGTH] = '\0';
    char fp[SNMP_FINGERPRINT_HEX + 2];
    memset(fp, 'X', sizeof(fp));
    snmpFingerprint(s, fp);
    TEST_ASSERT_EQUAL_size_t(SNMP_FINGERPRINT_HEX, strlen(fp));
    TEST_ASSERT_EQUAL_STRING("07a0b64f14aaf9fc", fp);
    TEST_ASSERT_EQUAL_CHAR('X', fp[SNMP_FINGERPRINT_HEX + 1]);
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_format_bench_info_exact_block);
    RUN_TEST(test_format_bench_info_flags_print_as_digits);
    RUN_TEST(test_format_bench_info_too_small_returns_zero);
    RUN_TEST(test_format_bench_info_zero_size_writes_nothing);
    RUN_TEST(test_format_bench_info_null_fields_print_empty);
    RUN_TEST(test_format_bench_info_longest_hostname_fits);
    RUN_TEST(test_format_bench_info_no_update_default_prints_none);
    RUN_TEST(test_format_bench_info_longest_values_fit);
    RUN_TEST(test_format_bench_info_detected_revision_prints_source_detected);
    RUN_TEST(test_format_bench_info_null_revision_prints_empty);
    RUN_TEST(test_format_bench_info_prints_snmp_fingerprints);
    RUN_TEST(test_format_bench_info_snmp_default_none_when_null);
    RUN_TEST(test_snmp_fingerprint_factory_defaults_matches_python_vector);
    RUN_TEST(test_snmp_fingerprint_trap_from_dhcp_uses_dhcp_text);
    RUN_TEST(test_snmp_fingerprint_ipv6_trap_target);
    RUN_TEST(test_snmp_fingerprint_community_case_matters);
    RUN_TEST(test_snmp_fingerprint_longest_values_terminated);
    return UNITY_END();
}
