// On-device tests for lib/settings: A/B storage on LittleFS, fallback and recovery.
// Uses its own paths under /test so the device's real settings are never touched.
// Run: pio test -e pico -f embedded/test_settings_store

#include <Arduino.h>
#include <hardware/watchdog.h>
#include <LittleFS.h>
#include <unity.h>
#include <settings.h>
#include <update_settings_store.h>
#include <log_settings_store.h>
#include <hw_revision_store.h>
#include <bench_info.h>

static const char* const PATH_A = "test/settings_a.json";
static const char* const PATH_B = "test/settings_b.json";

static const char* const UPDATE_PATH_A = "test/update_a.json";
static const char* const UPDATE_PATH_B = "test/update_b.json";
static const char* const UPDATE_DEFAULT_PATH_A = "test/update_default_a.json";
static const char* const UPDATE_DEFAULT_PATH_B = "test/update_default_b.json";
static const char* const LOG_PATH_A = "test/timelog_a.json";
static const char* const LOG_PATH_B = "test/timelog_b.json";
static const char* const HWREV_PATH_A = "test/hw_revision.txt";
static const char* const HWREV_PATH_B = "test/hw_revision_b.txt";
static const char* const SNMP_DEFAULT_PATH_A = "test/snmp_default_a.json";
static const char* const SNMP_DEFAULT_PATH_B = "test/snmp_default_b.json";

static void removeTestFiles() {
    LittleFS.remove(PATH_A);
    LittleFS.remove(PATH_B);
    LittleFS.remove(UPDATE_PATH_A);
    LittleFS.remove(UPDATE_PATH_B);
    LittleFS.remove(UPDATE_DEFAULT_PATH_A);
    LittleFS.remove(UPDATE_DEFAULT_PATH_B);
    LittleFS.remove(LOG_PATH_A);
    LittleFS.remove(LOG_PATH_B);
    LittleFS.remove(HWREV_PATH_A);
    LittleFS.remove(HWREV_PATH_B);
    LittleFS.remove(SNMP_DEFAULT_PATH_A);
    LittleFS.remove(SNMP_DEFAULT_PATH_B);
}

/// Whole contents of a test file ("" if missing), for checking what a store wrote
static String readRaw(const char* path) {
    File f = LittleFS.open(path, "r");
    if (!f) return String();
    String s = f.readString();
    f.close();
    return s;
}

static void writeRaw(const char* path, const char* content) {
    File f = LittleFS.open(path, "w");
    TEST_ASSERT_TRUE_MESSAGE((bool)f, "cannot open test file for writing");
    f.print(content);
    f.close();
}

/// Fill s with valid static settings in place (no Settings copy on the stack)
static void fillStaticSettings(Settings& s, const char* ip) {
    settingsDefaults(s);
    s.dhcpEnabled = false;
    strcpy(s.staticIP, ip);
    strcpy(s.subnetMask, "255.255.255.0");
    strcpy(s.gateway, "192.168.50.1");
}

static Settings staticSettings(const char* ip) {
    Settings s;
    fillStaticSettings(s, ip);
    return s;
}

void setUp() {
    removeTestFiles();
}

void tearDown() {
    removeTestFiles();
}

static void test_empty_store_loads_defaults() {
    SettingsStore store(PATH_A, PATH_B);
    Settings s;
    TEST_ASSERT_EQUAL(SettingsSlot::None, store.load(s));
    TEST_ASSERT_TRUE(s.dhcpEnabled);
    TEST_ASSERT_EQUAL_STRING("public", s.community);
}

static void test_first_save_goes_to_slot_a_and_survives_reload() {
    SettingsStore store(PATH_A, PATH_B);
    Settings s = staticSettings("192.168.50.10");
    store.load(s);
    s = staticSettings("192.168.50.10");
    TEST_ASSERT_TRUE(store.save(s));
    TEST_ASSERT_EQUAL(SettingsSlot::A, store.activeSlot());
    TEST_ASSERT_EQUAL_UINT32(1, s.sequence);

    SettingsStore fresh(PATH_A, PATH_B);
    Settings loaded;
    TEST_ASSERT_EQUAL(SettingsSlot::A, fresh.load(loaded));
    TEST_ASSERT_TRUE(settingsEqual(s, loaded));
}

static void test_saves_alternate_slots_and_newest_wins() {
    SettingsStore store(PATH_A, PATH_B);
    Settings s;
    store.load(s);

    s = staticSettings("192.168.50.11");
    TEST_ASSERT_TRUE(store.save(s));
    s = staticSettings("192.168.50.12");
    TEST_ASSERT_TRUE(store.save(s));
    TEST_ASSERT_EQUAL(SettingsSlot::B, store.activeSlot());
    TEST_ASSERT_EQUAL_UINT32(2, s.sequence);
    s = staticSettings("192.168.50.13");
    TEST_ASSERT_TRUE(store.save(s));
    TEST_ASSERT_EQUAL(SettingsSlot::A, store.activeSlot());

    SettingsStore fresh(PATH_A, PATH_B);
    Settings loaded;
    TEST_ASSERT_EQUAL(SettingsSlot::A, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("192.168.50.13", loaded.staticIP);
    TEST_ASSERT_EQUAL_UINT32(3, loaded.sequence);
}

static void test_corrupt_newest_copy_falls_back_to_previous() {
    SettingsStore store(PATH_A, PATH_B);
    Settings s;
    store.load(s);
    s = staticSettings("192.168.50.21");
    TEST_ASSERT_TRUE(store.save(s));   // A, sequence 1
    s = staticSettings("192.168.50.22");
    TEST_ASSERT_TRUE(store.save(s));   // B, sequence 2

    // Simulate a power cut halfway through writing B
    writeRaw(PATH_B, "{\"community\":\"public\",\"dhcpEn");

    SettingsStore fresh(PATH_A, PATH_B);
    Settings loaded;
    TEST_ASSERT_EQUAL(SettingsSlot::A, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("192.168.50.21", loaded.staticIP);

    // The next save must overwrite the corrupt copy, not the good one
    loaded = staticSettings("192.168.50.23");
    TEST_ASSERT_TRUE(fresh.save(loaded));
    TEST_ASSERT_EQUAL(SettingsSlot::B, fresh.activeSlot());
    TEST_ASSERT_EQUAL_UINT32(2, loaded.sequence);
}

static void test_both_copies_corrupt_loads_defaults() {
    writeRaw(PATH_A, "garbage");
    writeRaw(PATH_B, "");
    SettingsStore store(PATH_A, PATH_B);
    Settings s;
    TEST_ASSERT_EQUAL(SettingsSlot::None, store.load(s));
    TEST_ASSERT_TRUE(s.dhcpEnabled);
}

static void test_oversized_file_is_ignored() {
    String big = "{\"community\":\"";
    for (size_t i = 0; i < SETTINGS_JSON_MAX + 100; i++) big += 'x';
    big += "\"}";
    writeRaw(PATH_A, big.c_str());
    SettingsStore store(PATH_A, PATH_B);
    Settings s;
    TEST_ASSERT_EQUAL(SettingsSlot::None, store.load(s));
}

static void test_legacy_file_without_sequence_is_loaded_and_superseded() {
    writeRaw(PATH_A,
             "{\"community\":\"legacy\",\"dhcpEnabled\":true,\"staticIP\":\"192.168.1.100\","
             "\"subnetMask\":\"255.255.255.0\",\"gateway\":\"192.168.1.1\",\"version\":1}");
    SettingsStore store(PATH_A, PATH_B);
    Settings s;
    TEST_ASSERT_EQUAL(SettingsSlot::A, store.load(s));
    TEST_ASSERT_EQUAL_STRING("legacy", s.community);

    TEST_ASSERT_TRUE(store.save(s));
    SettingsStore fresh(PATH_A, PATH_B);
    Settings loaded;
    TEST_ASSERT_EQUAL(SettingsSlot::B, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("legacy", loaded.community);
}

static void test_saving_defaults_is_newer_than_stored_copy() {
    // Factory reset saves settingsDefaults(), whose sequence is 0. It must still win.
    SettingsStore store(PATH_A, PATH_B);
    Settings s;
    store.load(s);
    for (int i = 0; i < 3; i++) {
        s = staticSettings("192.168.50.30");
        TEST_ASSERT_TRUE(store.save(s));
    }
    settingsDefaults(s);
    TEST_ASSERT_TRUE(store.save(s));

    SettingsStore fresh(PATH_A, PATH_B);
    Settings loaded;
    fresh.load(loaded);
    TEST_ASSERT_TRUE(loaded.dhcpEnabled);
    TEST_ASSERT_EQUAL_UINT32(4, loaded.sequence);
}

static void test_maximum_size_settings_survive_save_and_reload() {
    // All text fields at maximum length with characters JSON escapes: the largest file possible
    Settings s = staticSettings("192.168.50.40");
    memset(s.community, '"', COMMUNITY_MAX_LENGTH);
    s.community[COMMUNITY_MAX_LENGTH] = '\0';
    memset(s.sysName, '\\', SYS_TEXT_MAX_LENGTH);
    s.sysName[SYS_TEXT_MAX_LENGTH] = '\0';
    memset(s.sysContact, '"', SYS_TEXT_MAX_LENGTH);
    s.sysContact[SYS_TEXT_MAX_LENGTH] = '\0';
    memset(s.sysLocation, 'L', SYS_TEXT_MAX_LENGTH);
    s.sysLocation[SYS_TEXT_MAX_LENGTH] = '\0';

    SettingsStore store(PATH_A, PATH_B);
    Settings tmp;
    store.load(tmp);
    TEST_ASSERT_TRUE(store.save(s));

    File f = LittleFS.open(PATH_A, "r");
    size_t size = f.size();
    f.close();
    TEST_ASSERT_GREATER_THAN(256, size);   // bigger than the old 256-byte limit
    TEST_ASSERT_LESS_THAN(SETTINGS_JSON_MAX, size);

    SettingsStore fresh(PATH_A, PATH_B);
    Settings loaded;
    TEST_ASSERT_EQUAL(SettingsSlot::A, fresh.load(loaded));
    TEST_ASSERT_TRUE(settingsEqual(s, loaded));
}

static void test_legacy_files_are_removed_and_settings_kept() {
    // Files written by older firmware; the real settings copies must survive
    writeRaw("config.bak", "{}");
    writeRaw("config.schema.json", "{}");
    writeRaw("data/active_file", "data/settings_a.json");
    bool hadA = LittleFS.exists(SETTINGS_FILE_A);
    bool hadB = LittleFS.exists(SETTINGS_FILE_B);

    TEST_ASSERT_EQUAL_UINT8(3, removeLegacyFiles());
    TEST_ASSERT_FALSE(LittleFS.exists("config.bak"));
    TEST_ASSERT_FALSE(LittleFS.exists("config.schema.json"));
    TEST_ASSERT_FALSE(LittleFS.exists("data/active_file"));
    TEST_ASSERT_EQUAL(hadA, LittleFS.exists(SETTINGS_FILE_A));
    TEST_ASSERT_EQUAL(hadB, LittleFS.exists(SETTINGS_FILE_B));

    TEST_ASSERT_EQUAL_UINT8(0, removeLegacyFiles());  // nothing left, nothing to do
}

// ---- stack usage ----
// Core 0 has a 4 KB stack shared with USB, lwIP and W5500 interrupts. Saving
// from the serial menu happens several calls deep, so save/load must stay small.

static const size_t STACK_PROBE_SPAN = 3072;  // bytes below the caller that are painted and checked
static const size_t SAVE_LOAD_STACK_BUDGET = 1536;
// Measured 512 with the hash state static (728 with it on the stack): the rest is Monocypher's
// BLAKE2b compression, which core 0 also runs to check firmware signatures
static const size_t FINGERPRINT_STACK_BUDGET = 640;
static const uint8_t STACK_PAINT = 0xA5;

static void saveAndLoadOnce() {
    static SettingsStore store(PATH_A, PATH_B);
    static Settings s;
    store.load(s);
    fillStaticSettings(s, "192.168.50.60");  // in place: measure save/load, not a test temporary
    memset(s.sysLocation, 'S', SYS_TEXT_MAX_LENGTH);
    s.sysLocation[SYS_TEXT_MAX_LENGTH] = '\0';
    TEST_ASSERT_TRUE(store.save(s));
    static SettingsStore fresh(PATH_A, PATH_B);
    static Settings loaded;
    TEST_ASSERT_EQUAL(SettingsSlot::A, fresh.load(loaded));
}

/**
 * @brief Bytes of stack fn() uses below this function's frame (high-water mark)
 *
 * Paints the free stack with a pattern, runs fn, and finds the lowest byte
 * that was overwritten.
 */
static size_t __attribute__((noinline)) measureStackUse(void (*fn)()) {
    volatile uint8_t* top = (volatile uint8_t*)__builtin_frame_address(0) - 64;  // margin for this frame
    volatile uint8_t* bottom = top - STACK_PROBE_SPAN;
    for (volatile uint8_t* p = bottom; p < top; p++) *p = STACK_PAINT;
    fn();
    volatile uint8_t* p = bottom;
    while (p < top && *p == STACK_PAINT) p++;
    return (size_t)(top - p);
}

static void test_save_and_load_use_little_stack() {
    if ((size_t)rp2040.getFreeStack() < STACK_PROBE_SPAN + 512) {
        TEST_IGNORE_MESSAGE("not enough free stack to probe");
    }
    size_t used = measureStackUse(saveAndLoadOnce);
    char msg[64];
    snprintf(msg, sizeof(msg), "save+load used %u bytes of stack", (unsigned)used);
    Serial.println(msg);
    TEST_ASSERT_LESS_THAN_MESSAGE(STACK_PROBE_SPAN, used, "probe span exhausted, usage unknown");
    TEST_ASSERT_LESS_OR_EQUAL_MESSAGE(SAVE_LOAD_STACK_BUDGET, used, msg);
}

// ---- update server settings (UpdateSettingsStore) ----

/// Update settings with a URL and a key whose bytes start at first
static void fillUpdateSettings(UpdateSettings& s, const char* url, uint8_t first) {
    updateSettingsDefaults(s);
    strcpy(s.url, url);
    s.hasKey = true;
    for (size_t i = 0; i < UPDATE_KEY_LEN; i++) s.key[i] = (uint8_t)(first + i);
}

static void test_update_store_empty_loads_defaults() {
    UpdateSettingsStore store(UPDATE_PATH_A, UPDATE_PATH_B);
    static UpdateSettings s;
    TEST_ASSERT_EQUAL(SettingsSlot::None, store.load(s));
    TEST_ASSERT_EQUAL_STRING("", s.url);
    TEST_ASSERT_FALSE(s.hasKey);
}

static void test_update_store_newest_copy_wins() {
    static UpdateSettings s, loaded;
    UpdateSettingsStore store(UPDATE_PATH_A, UPDATE_PATH_B);
    store.load(s);
    fillUpdateSettings(s, "http://10.0.0.1:8071", 1);
    TEST_ASSERT_TRUE(store.save(s));
    fillUpdateSettings(s, "http://10.0.0.2:8071", 2);
    TEST_ASSERT_TRUE(store.save(s));
    TEST_ASSERT_TRUE(LittleFS.exists(UPDATE_PATH_A));
    TEST_ASSERT_TRUE(LittleFS.exists(UPDATE_PATH_B));

    UpdateSettingsStore fresh(UPDATE_PATH_A, UPDATE_PATH_B);
    TEST_ASSERT_EQUAL(SettingsSlot::B, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("http://10.0.0.2:8071", loaded.url);
    TEST_ASSERT_EQUAL_UINT8(2, loaded.key[0]);
}

static void test_update_store_corrupt_copy_falls_back() {
    static UpdateSettings s, loaded;
    UpdateSettingsStore store(UPDATE_PATH_A, UPDATE_PATH_B);
    store.load(s);
    fillUpdateSettings(s, "http://10.0.0.1:8071", 1);
    TEST_ASSERT_TRUE(store.save(s));  // A
    fillUpdateSettings(s, "http://10.0.0.2:8071", 2);
    TEST_ASSERT_TRUE(store.save(s));  // B, newest
    writeRaw(UPDATE_PATH_B, "{\"version\":1,\"sequence\":99,\"url\":\"http://half");  // a torn write

    UpdateSettingsStore fresh(UPDATE_PATH_A, UPDATE_PATH_B);
    TEST_ASSERT_EQUAL(SettingsSlot::A, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("http://10.0.0.1:8071", loaded.url);
}

// ---- NTP and syslog server settings (LogSettingsStore) ----

static void fillLogSettings(LogSettings& s, const char* ntp, const char* syslog) {
    logSettingsDefaults(s);
    s.ntpMode = ServerMode::Typed;
    strcpy(s.ntpServer, ntp);
    s.syslogMode = ServerMode::Typed;
    strcpy(s.syslogServer, syslog);
}

static void test_log_settings_save_load_round_trip() {
    static LogSettings s, loaded;
    LogSettingsStore store(LOG_PATH_A, LOG_PATH_B);
    TEST_ASSERT_EQUAL(SettingsSlot::None, store.load(s));
    TEST_ASSERT_TRUE(s.ntpMode == ServerMode::Dhcp);
    fillLogSettings(s, "pool.ntp.org", "10.132.0.45:5514");
    TEST_ASSERT_TRUE(store.save(s));
    fillLogSettings(s, "dk.pool.ntp.org", "[2001:db8::5]");
    TEST_ASSERT_TRUE(store.save(s));

    LogSettingsStore fresh(LOG_PATH_A, LOG_PATH_B);
    TEST_ASSERT_EQUAL(SettingsSlot::B, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("dk.pool.ntp.org", loaded.ntpServer);
    TEST_ASSERT_EQUAL_STRING("[2001:db8::5]", loaded.syslogServer);
}

static void test_log_settings_corrupt_copy_uses_other() {
    static LogSettings s, loaded;
    LogSettingsStore store(LOG_PATH_A, LOG_PATH_B);
    store.load(s);
    fillLogSettings(s, "pool.ntp.org", "10.132.0.45");
    TEST_ASSERT_TRUE(store.save(s));  // A
    fillLogSettings(s, "other.ntp.org", "10.132.0.46");
    TEST_ASSERT_TRUE(store.save(s));  // B, newest
    writeRaw(LOG_PATH_B, "{\"version\":1,\"sequence\":99,\"ntpMode\":\"ty");  // a torn write

    LogSettingsStore fresh(LOG_PATH_A, LOG_PATH_B);
    TEST_ASSERT_EQUAL(SettingsSlot::A, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("pool.ntp.org", loaded.ntpServer);
}

static void test_factory_reset_sets_log_settings_to_dhcp() {
    static LogSettings s, loaded;
    LogSettingsStore store(LOG_PATH_A, LOG_PATH_B);
    store.load(s);
    fillLogSettings(s, "pool.ntp.org", "10.132.0.45");
    TEST_ASSERT_TRUE(store.save(s));
    TEST_ASSERT_TRUE(resetLogSettings(store, s));
    TEST_ASSERT_TRUE(s.ntpMode == ServerMode::Dhcp);
    TEST_ASSERT_TRUE(s.syslogMode == ServerMode::Dhcp);
    TEST_ASSERT_FALSE(LittleFS.exists(LOG_PATH_A));
    LogSettingsStore fresh(LOG_PATH_A, LOG_PATH_B);
    TEST_ASSERT_EQUAL(SettingsSlot::None, fresh.load(loaded));
    TEST_ASSERT_TRUE(loaded.ntpMode == ServerMode::Dhcp);
}

static void test_log_settings_leave_main_settings_file_unchanged() {
    SettingsStore main(PATH_A, PATH_B);
    static Settings ms;
    main.load(ms);
    fillStaticSettings(ms, "192.168.50.78");
    TEST_ASSERT_TRUE(main.save(ms));
    static char before[SETTINGS_JSON_MAX], after[SETTINGS_JSON_MAX];
    File f = LittleFS.open(PATH_A, "r");
    size_t n1 = f.readBytes(before, sizeof(before));
    f.close();

    static LogSettings s;
    LogSettingsStore store(LOG_PATH_A, LOG_PATH_B);
    store.load(s);
    fillLogSettings(s, "pool.ntp.org", "10.132.0.45");
    TEST_ASSERT_TRUE(store.save(s));
    TEST_ASSERT_TRUE(store.save(s));

    f = LittleFS.open(PATH_A, "r");
    size_t n2 = f.readBytes(after, sizeof(after));
    f.close();
    TEST_ASSERT_EQUAL(n1, n2);
    TEST_ASSERT_EQUAL_MEMORY(before, after, n1);
    TEST_ASSERT_FALSE(LittleFS.exists(PATH_B));
}

static void test_main_settings_file_unchanged_by_update_settings_save() {
    SettingsStore main(PATH_A, PATH_B);
    static Settings ms;
    main.load(ms);
    fillStaticSettings(ms, "192.168.50.77");
    TEST_ASSERT_TRUE(main.save(ms));
    static char before[SETTINGS_JSON_MAX], after[SETTINGS_JSON_MAX];
    File f = LittleFS.open(PATH_A, "r");
    size_t n1 = f.readBytes(before, sizeof(before));
    f.close();

    static UpdateSettings s;
    UpdateSettingsStore store(UPDATE_PATH_A, UPDATE_PATH_B);
    store.load(s);
    fillUpdateSettings(s, "http://10.0.0.1:8071", 1);
    TEST_ASSERT_TRUE(store.save(s));
    TEST_ASSERT_TRUE(store.save(s));

    f = LittleFS.open(PATH_A, "r");
    size_t n2 = f.readBytes(after, sizeof(after));
    f.close();
    TEST_ASSERT_EQUAL(n1, n2);
    TEST_ASSERT_EQUAL_MEMORY(before, after, n1);
    TEST_ASSERT_FALSE(LittleFS.exists(PATH_B));  // the main store was saved once: B never written
}

static void test_factory_reset_clears_update_settings() {
    static UpdateSettings s, loaded;
    UpdateSettingsStore store(UPDATE_PATH_A, UPDATE_PATH_B);
    store.load(s);
    fillUpdateSettings(s, "http://10.0.0.1:8071", 1);
    TEST_ASSERT_TRUE(store.save(s));
    TEST_ASSERT_TRUE(store.save(s));
    TEST_ASSERT_TRUE(store.clear());
    // Both copies are gone, so the key is not left behind in flash
    TEST_ASSERT_FALSE(LittleFS.exists(UPDATE_PATH_A));
    TEST_ASSERT_FALSE(LittleFS.exists(UPDATE_PATH_B));
    UpdateSettingsStore fresh(UPDATE_PATH_A, UPDATE_PATH_B);
    TEST_ASSERT_EQUAL(SettingsSlot::None, fresh.load(loaded));
    TEST_ASSERT_FALSE(loaded.hasKey);
    TEST_ASSERT_EQUAL_STRING("", loaded.url);
}

static void test_update_store_save_after_clear_starts_over() {
    static UpdateSettings s, loaded;
    UpdateSettingsStore store(UPDATE_PATH_A, UPDATE_PATH_B);
    store.load(s);
    fillUpdateSettings(s, "http://10.0.0.1:8071", 1);
    TEST_ASSERT_TRUE(store.save(s));
    TEST_ASSERT_TRUE(store.clear());
    fillUpdateSettings(s, "http://10.0.0.3:8071", 3);
    TEST_ASSERT_TRUE(store.save(s));
    UpdateSettingsStore fresh(UPDATE_PATH_A, UPDATE_PATH_B);
    TEST_ASSERT_NOT_EQUAL(SettingsSlot::None, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("http://10.0.0.3:8071", loaded.url);
}

// ---- bench defaults for the update server (kept through a factory reset) ----

static void test_factory_reset_restores_bench_update_defaults() {
    static UpdateSettings s, out, loaded;
    UpdateSettingsStore current(UPDATE_PATH_A, UPDATE_PATH_B);
    UpdateSettingsStore defaults(UPDATE_DEFAULT_PATH_A, UPDATE_DEFAULT_PATH_B);
    current.load(s);
    defaults.load(s);
    fillUpdateSettings(s, "http://10.132.0.45:8074", 7);
    TEST_ASSERT_TRUE(defaults.save(s));
    fillUpdateSettings(s, "http://10.0.0.9:8071", 1);  // changed later in the field
    TEST_ASSERT_TRUE(current.save(s));

    TEST_ASSERT_TRUE(factoryResetUpdateSettings(current, defaults, out));
    TEST_ASSERT_EQUAL_STRING("http://10.132.0.45:8074", out.url);
    TEST_ASSERT_TRUE(out.hasKey);
    TEST_ASSERT_EQUAL_UINT8(7, out.key[0]);
    UpdateSettingsStore fresh(UPDATE_PATH_A, UPDATE_PATH_B);
    TEST_ASSERT_NOT_EQUAL(SettingsSlot::None, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("http://10.132.0.45:8074", loaded.url);
    TEST_ASSERT_EQUAL_UINT8(7, loaded.key[0]);
}

static void test_factory_reset_without_bench_defaults_clears_update_settings() {
    static UpdateSettings s, out, loaded;
    UpdateSettingsStore current(UPDATE_PATH_A, UPDATE_PATH_B);
    UpdateSettingsStore defaults(UPDATE_DEFAULT_PATH_A, UPDATE_DEFAULT_PATH_B);
    current.load(s);
    fillUpdateSettings(s, "http://10.0.0.9:8071", 1);
    TEST_ASSERT_TRUE(current.save(s));

    TEST_ASSERT_TRUE(factoryResetUpdateSettings(current, defaults, out));
    TEST_ASSERT_EQUAL_STRING("", out.url);
    TEST_ASSERT_FALSE(out.hasKey);
    TEST_ASSERT_FALSE(LittleFS.exists(UPDATE_PATH_A));  // the field key does not stay in flash
    TEST_ASSERT_FALSE(LittleFS.exists(UPDATE_PATH_B));
    UpdateSettingsStore fresh(UPDATE_PATH_A, UPDATE_PATH_B);
    TEST_ASSERT_EQUAL(SettingsSlot::None, fresh.load(loaded));
}

static void test_bench_update_defaults_survive_factory_reset() {
    static UpdateSettings s, out, loaded;
    UpdateSettingsStore current(UPDATE_PATH_A, UPDATE_PATH_B);
    UpdateSettingsStore defaults(UPDATE_DEFAULT_PATH_A, UPDATE_DEFAULT_PATH_B);
    defaults.load(s);
    fillUpdateSettings(s, "http://10.132.0.45:8074", 7);
    TEST_ASSERT_TRUE(defaults.save(s));
    TEST_ASSERT_TRUE(factoryResetUpdateSettings(current, defaults, out));
    TEST_ASSERT_TRUE(factoryResetUpdateSettings(current, defaults, out));  // a second reset too
    UpdateSettingsStore fresh(UPDATE_DEFAULT_PATH_A, UPDATE_DEFAULT_PATH_B);
    TEST_ASSERT_NOT_EQUAL(SettingsSlot::None, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("http://10.132.0.45:8074", loaded.url);
}

static void updateSaveAndLoadOnce() {
    static UpdateSettingsStore store(UPDATE_PATH_A, UPDATE_PATH_B);
    static UpdateSettings s;
    store.load(s);
    fillUpdateSettings(s, "http://10.132.0.45:8071/a/long/path/for/the/update/server", 9);
    store.save(s);
    store.load(s);
}

static void test_update_save_and_load_use_little_stack() {
    if ((size_t)rp2040.getFreeStack() < STACK_PROBE_SPAN + 512) {
        TEST_IGNORE_MESSAGE("not enough free stack to probe");
    }
    size_t used = measureStackUse(updateSaveAndLoadOnce);
    char msg[64];
    snprintf(msg, sizeof(msg), "update save+load used %u bytes of stack", (unsigned)used);
    Serial.println(msg);
    TEST_ASSERT_LESS_THAN_MESSAGE(STACK_PROBE_SPAN, used, "probe span exhausted, usage unknown");
    TEST_ASSERT_LESS_OR_EQUAL_MESSAGE(SAVE_LOAD_STACK_BUDGET, used, msg);
}

// --- board revision (lib/settings hw_revision_store.h) ---

static void test_hw_revision_store_empty_detects_from_gp29_and_writes_nothing() {
    HwRevisionStore store(HWREV_PATH_A, HWREV_PATH_B);
    bool repaired = false;
    HwRevisionChoice c = store.load(true, repaired);
    TEST_ASSERT_EQUAL(HwRevisionSource::Detected, c.source);
    TEST_ASSERT_EQUAL_STRING("1.1", c.revision->code);
    TEST_ASSERT_TRUE(repaired);
    TEST_ASSERT_EQUAL_STRING("2/3", store.load(false, repaired).revision->code);
    TEST_ASSERT_FALSE(LittleFS.exists(HWREV_PATH_A));
    TEST_ASSERT_FALSE(LittleFS.exists(HWREV_PATH_B));
}

static void test_hw_revision_store_save_writes_both_copies_and_reloads() {
    HwRevisionStore store(HWREV_PATH_A, HWREV_PATH_B);
    TEST_ASSERT_TRUE(store.save("3"));
    TEST_ASSERT_EQUAL_STRING("3\n", readRaw(HWREV_PATH_A).c_str());
    TEST_ASSERT_EQUAL_STRING("3\n", readRaw(HWREV_PATH_B).c_str());
    HwRevisionStore again(HWREV_PATH_A, HWREV_PATH_B);
    bool repaired = false;
    HwRevisionChoice c = again.load(true, repaired);  // GP29 says rev 1.1, the stored rev 3 wins
    TEST_ASSERT_EQUAL(HwRevisionSource::CopyA, c.source);
    TEST_ASSERT_EQUAL_STRING("RF-Power-Monitor rev 3", c.revision->description);
}

static void test_hw_revision_store_rejects_unknown_code_and_writes_nothing() {
    HwRevisionStore store(HWREV_PATH_A, HWREV_PATH_B);
    TEST_ASSERT_FALSE(store.save("4"));
    TEST_ASSERT_FALSE(store.save("2/3"));
    TEST_ASSERT_FALSE(store.save(""));
    TEST_ASSERT_FALSE(store.save(nullptr));
    TEST_ASSERT_FALSE(LittleFS.exists(HWREV_PATH_A));
    TEST_ASSERT_FALSE(LittleFS.exists(HWREV_PATH_B));
}

static void test_hw_revision_store_save_replaces_an_earlier_revision() {
    HwRevisionStore store(HWREV_PATH_A, HWREV_PATH_B);
    TEST_ASSERT_TRUE(store.save("1.1"));
    TEST_ASSERT_TRUE(store.save("2"));
    bool repaired = false;
    TEST_ASSERT_EQUAL_STRING("2", store.load(true, repaired).revision->code);
    TEST_ASSERT_EQUAL_STRING("2\n", readRaw(HWREV_PATH_B).c_str());
}

static void test_hw_revision_store_missing_copy_a_is_rewritten_from_b() {
    writeRaw(HWREV_PATH_B, "2\n");
    HwRevisionStore store(HWREV_PATH_A, HWREV_PATH_B);
    bool repaired = false;
    HwRevisionChoice c = store.load(false, repaired);
    TEST_ASSERT_EQUAL(HwRevisionSource::CopyB, c.source);
    TEST_ASSERT_EQUAL_STRING("2", c.revision->code);
    TEST_ASSERT_TRUE(repaired);
    TEST_ASSERT_EQUAL_STRING("2\n", readRaw(HWREV_PATH_A).c_str());
}

static void test_hw_revision_store_corrupt_copy_b_is_rewritten_from_a() {
    writeRaw(HWREV_PATH_A, "3\n");
    writeRaw(HWREV_PATH_B, "\xff\xfe");
    HwRevisionStore store(HWREV_PATH_A, HWREV_PATH_B);
    bool repaired = false;
    HwRevisionChoice c = store.load(false, repaired);
    TEST_ASSERT_EQUAL(HwRevisionSource::CopyA, c.source);
    TEST_ASSERT_TRUE(repaired);
    TEST_ASSERT_EQUAL_STRING("3\n", readRaw(HWREV_PATH_B).c_str());
}

static void test_hw_revision_store_oversized_copy_is_invalid() {
    writeRaw(HWREV_PATH_A, "3                                        ");  // valid start, too long
    writeRaw(HWREV_PATH_B, "1.1\n");
    HwRevisionStore store(HWREV_PATH_A, HWREV_PATH_B);
    bool repaired = false;
    HwRevisionChoice c = store.load(false, repaired);
    TEST_ASSERT_EQUAL(HwRevisionSource::CopyB, c.source);
    TEST_ASSERT_EQUAL_STRING("1.1", c.revision->code);
    TEST_ASSERT_EQUAL_STRING("1.1\n", readRaw(HWREV_PATH_A).c_str());
}

static void test_hw_revision_store_both_copies_corrupt_detects_and_leaves_them() {
    writeRaw(HWREV_PATH_A, "rev 3");
    writeRaw(HWREV_PATH_B, "");
    HwRevisionStore store(HWREV_PATH_A, HWREV_PATH_B);
    bool repaired = false;
    HwRevisionChoice c = store.load(false, repaired);
    TEST_ASSERT_EQUAL(HwRevisionSource::Detected, c.source);
    TEST_ASSERT_EQUAL_STRING("rev 3", readRaw(HWREV_PATH_A).c_str());
}

static void test_hw_revision_store_clear_removes_both_copies() {
    HwRevisionStore store(HWREV_PATH_A, HWREV_PATH_B);
    TEST_ASSERT_TRUE(store.save("3"));
    TEST_ASSERT_TRUE(store.clear());
    TEST_ASSERT_FALSE(LittleFS.exists(HWREV_PATH_A));
    TEST_ASSERT_FALSE(LittleFS.exists(HWREV_PATH_B));
    bool repaired = false;
    TEST_ASSERT_EQUAL(HwRevisionSource::Detected, store.load(true, repaired).source);
    TEST_ASSERT_TRUE(store.clear());  // nothing to remove: still fine
}

static void test_hw_revision_store_unchanged_by_settings_and_update_factory_reset() {
    // The factory reset (src/factory_reset.cpp) resets these stores; the revision files stay
    HwRevisionStore hw(HWREV_PATH_A, HWREV_PATH_B);
    TEST_ASSERT_TRUE(hw.save("3"));
    UpdateSettingsStore current(UPDATE_PATH_A, UPDATE_PATH_B);
    UpdateSettingsStore defaults(UPDATE_DEFAULT_PATH_A, UPDATE_DEFAULT_PATH_B);
    UpdateSettings out;
    TEST_ASSERT_TRUE(factoryResetUpdateSettings(current, defaults, out));
    TEST_ASSERT_EQUAL_STRING("3\n", readRaw(HWREV_PATH_A).c_str());
    TEST_ASSERT_EQUAL_STRING("3\n", readRaw(HWREV_PATH_B).c_str());
}

// ---- SNMP bench default (hidden command snmpdefault) ----

/// Fill s with factory defaults plus the bench's SNMP settings
static void fillSnmpBench(Settings& s, const char* community) {
    settingsDefaults(s);
    strcpy(s.community, community);
    strcpy(s.sysContact, "ops@example.com");
    strcpy(s.sysLocation, "Rack 4");
    s.trapFromDhcp = true;
    s.trapVersion = TRAP_VERSION_V1;
}

static void test_snmp_bench_defaults_round_trip() {
    static Settings s, loaded;
    SettingsStore bench(SNMP_DEFAULT_PATH_A, SNMP_DEFAULT_PATH_B);
    bench.load(s);
    fillSnmpBench(s, "rfit");
    TEST_ASSERT_TRUE(bench.save(s));
    SettingsStore fresh(SNMP_DEFAULT_PATH_A, SNMP_DEFAULT_PATH_B);
    TEST_ASSERT_NOT_EQUAL(SettingsSlot::None, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("rfit", loaded.community);
    TEST_ASSERT_EQUAL_STRING("Rack 4", loaded.sysLocation);
    TEST_ASSERT_TRUE(loaded.trapFromDhcp);
}

static void test_snmp_bench_defaults_corrupt_copy_uses_other() {
    static Settings s, loaded;
    SettingsStore bench(SNMP_DEFAULT_PATH_A, SNMP_DEFAULT_PATH_B);
    bench.load(s);
    fillSnmpBench(s, "first");
    TEST_ASSERT_TRUE(bench.save(s));   // slot A
    fillSnmpBench(s, "second");
    TEST_ASSERT_TRUE(bench.save(s));   // slot B, newest
    writeRaw(SNMP_DEFAULT_PATH_B, "{\"community\":\"sec");  // half-written
    SettingsStore fresh(SNMP_DEFAULT_PATH_A, SNMP_DEFAULT_PATH_B);
    TEST_ASSERT_EQUAL(SettingsSlot::A, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("first", loaded.community);
}

static void test_snmp_bench_defaults_none_when_cleared() {
    static Settings s, loaded;
    SettingsStore bench(SNMP_DEFAULT_PATH_A, SNMP_DEFAULT_PATH_B);
    bench.load(s);
    fillSnmpBench(s, "rfit");
    TEST_ASSERT_TRUE(bench.save(s));
    TEST_ASSERT_TRUE(bench.save(s));
    TEST_ASSERT_TRUE(bench.clear());
    TEST_ASSERT_FALSE(LittleFS.exists(SNMP_DEFAULT_PATH_A));
    TEST_ASSERT_FALSE(LittleFS.exists(SNMP_DEFAULT_PATH_B));
    SettingsStore fresh(SNMP_DEFAULT_PATH_A, SNMP_DEFAULT_PATH_B);
    TEST_ASSERT_EQUAL(SettingsSlot::None, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("public", loaded.community);
}

static void test_factory_reset_overlay_restores_profile_community() {
    static Settings s, out, loaded;
    SettingsStore current(PATH_A, PATH_B);
    SettingsStore bench(SNMP_DEFAULT_PATH_A, SNMP_DEFAULT_PATH_B);
    bench.load(s);
    fillSnmpBench(s, "rfit");
    TEST_ASSERT_TRUE(bench.save(s));
    current.load(s);
    fillStaticSettings(s, "192.168.50.20");
    strcpy(s.community, "changed-in-field");
    strcpy(s.sysName, "field-name");
    TEST_ASSERT_TRUE(current.save(s));

    TEST_ASSERT_TRUE(factoryResetSettings(current, bench, out));
    TEST_ASSERT_EQUAL_STRING("rfit", out.community);
    TEST_ASSERT_EQUAL_STRING("ops@example.com", out.sysContact);
    TEST_ASSERT_TRUE(out.trapFromDhcp);
    TEST_ASSERT_EQUAL_UINT8(TRAP_VERSION_V1, out.trapVersion);
    TEST_ASSERT_TRUE(out.dhcpEnabled);           // network back to factory defaults
    TEST_ASSERT_EQUAL_STRING("", out.sysName);  // sysName is per board, not in the default
    SettingsStore fresh(PATH_A, PATH_B);
    TEST_ASSERT_NOT_EQUAL(SettingsSlot::None, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("rfit", loaded.community);
    TEST_ASSERT_TRUE(loaded.dhcpEnabled);
}

static void test_factory_reset_without_default_is_public() {
    static Settings s, out;
    SettingsStore current(PATH_A, PATH_B);
    SettingsStore bench(SNMP_DEFAULT_PATH_A, SNMP_DEFAULT_PATH_B);
    current.load(s);
    fillStaticSettings(s, "192.168.50.21");
    strcpy(s.community, "changed-in-field");
    TEST_ASSERT_TRUE(current.save(s));
    TEST_ASSERT_TRUE(factoryResetSettings(current, bench, out));
    TEST_ASSERT_EQUAL_STRING("public", out.community);
    TEST_ASSERT_TRUE(out.dhcpEnabled);
}

static void test_clear_stopped_after_first_removal_keeps_newest_copy() {
    // Power lost in the middle of clear(): what is left must be the newest copy, never an older
    // one coming back. Three saves make A the newest (A 1, B 2, A 3)
    static Settings s, loaded;
    SettingsStore store(SNMP_DEFAULT_PATH_A, SNMP_DEFAULT_PATH_B);
    store.load(s);
    static const char* const communities[] = {"one", "two", "three"};
    for (const char* c : communities) {
        fillSnmpBench(s, c);
        TEST_ASSERT_TRUE(store.save(s));
    }
    TEST_ASSERT_TRUE(store.clearOlderCopy());  // clear()'s first step
    SettingsStore fresh(SNMP_DEFAULT_PATH_A, SNMP_DEFAULT_PATH_B);
    TEST_ASSERT_NOT_EQUAL(SettingsSlot::None, fresh.load(loaded));
    TEST_ASSERT_EQUAL_STRING("three", loaded.community);
    TEST_ASSERT_TRUE(store.clear());
    TEST_ASSERT_EQUAL(SettingsSlot::None, fresh.load(loaded));
}

static void test_factory_reset_without_memory_still_applies_defaults() {
    static Settings s, out, loaded;
    SettingsStore current(PATH_A, PATH_B);
    SettingsStore bench(SNMP_DEFAULT_PATH_A, SNMP_DEFAULT_PATH_B);
    current.load(s);
    fillStaticSettings(s, "192.168.50.22");
    strcpy(s.community, "changed-in-field");
    TEST_ASSERT_TRUE(current.save(s));
    strcpy(out.community, "stale");
    TEST_ASSERT_TRUE(factoryResetSettings(current, bench, out, nullptr));  // nullptr: no memory for the default
    TEST_ASSERT_EQUAL_STRING("public", out.community);
    TEST_ASSERT_TRUE(out.dhcpEnabled);
    SettingsStore fresh(PATH_A, PATH_B);
    fresh.load(loaded);
    TEST_ASSERT_EQUAL_STRING("public", loaded.community);
    TEST_ASSERT_TRUE(loaded.dhcpEnabled);
}

static void fingerprintOnce() {
    static Settings s;
    static char hex[SNMP_FINGERPRINT_HEX + 1];
    settingsDefaults(s);
    snmpFingerprint(s, hex);
}

static void test_snmp_fingerprint_uses_little_stack() {
    // benchinfo hashes on core 0 (its BLAKE2b state is ~220 bytes)
    if ((size_t)rp2040.getFreeStack() < STACK_PROBE_SPAN + 512) {
        TEST_IGNORE_MESSAGE("not enough free stack to probe");
    }
    size_t used = measureStackUse(fingerprintOnce);
    char msg[64];
    snprintf(msg, sizeof(msg), "SNMP fingerprint used %u bytes of stack", (unsigned)used);
    Serial.println(msg);
    TEST_ASSERT_LESS_THAN_MESSAGE(STACK_PROBE_SPAN, used, "probe span exhausted, usage unknown");
    TEST_ASSERT_LESS_OR_EQUAL_MESSAGE(FINGERPRINT_STACK_BUDGET, used, msg);
}

static void factoryResetOnce() {
    static SettingsStore current(PATH_A, PATH_B);
    static SettingsStore bench(SNMP_DEFAULT_PATH_A, SNMP_DEFAULT_PATH_B);
    static Settings s;
    bench.load(s);
    fillSnmpBench(s, "rfit");
    bench.save(s);
    current.load(s);
    factoryResetSettings(current, bench, s);
}

static void test_factory_reset_settings_uses_little_stack() {
    if ((size_t)rp2040.getFreeStack() < STACK_PROBE_SPAN + 512) {
        TEST_IGNORE_MESSAGE("not enough free stack to probe");
    }
    size_t used = measureStackUse(factoryResetOnce);
    char msg[64];
    snprintf(msg, sizeof(msg), "factory reset used %u bytes of stack", (unsigned)used);
    Serial.println(msg);
    TEST_ASSERT_LESS_THAN_MESSAGE(STACK_PROBE_SPAN, used, "probe span exhausted, usage unknown");
    TEST_ASSERT_LESS_OR_EQUAL_MESSAGE(SAVE_LOAD_STACK_BUDGET, used, msg);
}

void setup() {
    // The boot program starts every image with the watchdog armed (~8.3 s);
    // these tests run longer than that in setup() and do not feed it
    watchdog_disable();
    Serial.begin(115200);
    uint32_t start = millis();
    while (!Serial && millis() - start < 10000) delay(10);
    delay(500);

    UNITY_BEGIN();
    if (!LittleFS.begin()) {
        TEST_FAIL_MESSAGE("LittleFS mount failed");
    }
    LittleFS.mkdir("test");

    RUN_TEST(test_empty_store_loads_defaults);
    RUN_TEST(test_snmp_bench_defaults_round_trip);
    RUN_TEST(test_snmp_bench_defaults_corrupt_copy_uses_other);
    RUN_TEST(test_snmp_bench_defaults_none_when_cleared);
    RUN_TEST(test_factory_reset_overlay_restores_profile_community);
    RUN_TEST(test_factory_reset_without_default_is_public);
    RUN_TEST(test_factory_reset_settings_uses_little_stack);
    RUN_TEST(test_clear_stopped_after_first_removal_keeps_newest_copy);
    RUN_TEST(test_factory_reset_without_memory_still_applies_defaults);
    RUN_TEST(test_snmp_fingerprint_uses_little_stack);
    RUN_TEST(test_first_save_goes_to_slot_a_and_survives_reload);
    RUN_TEST(test_saves_alternate_slots_and_newest_wins);
    RUN_TEST(test_corrupt_newest_copy_falls_back_to_previous);
    RUN_TEST(test_both_copies_corrupt_loads_defaults);
    RUN_TEST(test_oversized_file_is_ignored);
    RUN_TEST(test_legacy_file_without_sequence_is_loaded_and_superseded);
    RUN_TEST(test_saving_defaults_is_newer_than_stored_copy);
    RUN_TEST(test_maximum_size_settings_survive_save_and_reload);
    RUN_TEST(test_save_and_load_use_little_stack);
    RUN_TEST(test_legacy_files_are_removed_and_settings_kept);
    RUN_TEST(test_update_store_empty_loads_defaults);
    RUN_TEST(test_update_store_newest_copy_wins);
    RUN_TEST(test_update_store_corrupt_copy_falls_back);
    RUN_TEST(test_main_settings_file_unchanged_by_update_settings_save);
    RUN_TEST(test_factory_reset_clears_update_settings);
    RUN_TEST(test_update_store_save_after_clear_starts_over);
    RUN_TEST(test_update_save_and_load_use_little_stack);
    RUN_TEST(test_factory_reset_restores_bench_update_defaults);
    RUN_TEST(test_factory_reset_without_bench_defaults_clears_update_settings);
    RUN_TEST(test_bench_update_defaults_survive_factory_reset);
    RUN_TEST(test_log_settings_save_load_round_trip);
    RUN_TEST(test_log_settings_corrupt_copy_uses_other);
    RUN_TEST(test_factory_reset_sets_log_settings_to_dhcp);
    RUN_TEST(test_log_settings_leave_main_settings_file_unchanged);
    RUN_TEST(test_hw_revision_store_empty_detects_from_gp29_and_writes_nothing);
    RUN_TEST(test_hw_revision_store_save_writes_both_copies_and_reloads);
    RUN_TEST(test_hw_revision_store_rejects_unknown_code_and_writes_nothing);
    RUN_TEST(test_hw_revision_store_save_replaces_an_earlier_revision);
    RUN_TEST(test_hw_revision_store_missing_copy_a_is_rewritten_from_b);
    RUN_TEST(test_hw_revision_store_corrupt_copy_b_is_rewritten_from_a);
    RUN_TEST(test_hw_revision_store_oversized_copy_is_invalid);
    RUN_TEST(test_hw_revision_store_both_copies_corrupt_detects_and_leaves_them);
    RUN_TEST(test_hw_revision_store_clear_removes_both_copies);
    RUN_TEST(test_hw_revision_store_unchanged_by_settings_and_update_factory_reset);

    LittleFS.rmdir("test");
    UNITY_END();
}

void loop() {}
