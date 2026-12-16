// Host unit tests for lib/hw_revision: the board revision (entPhysicalHardwareRev) from the
// stored copies or GP29. Run: pio test -e native -f native/test_hw_revision

#include <unity.h>
#include <string.h>
#include <hw_revision.h>

void setUp() {}
void tearDown() {}

// --- known boards ---

static void test_known_boards_are_rev_1_1_2_and_3() {
    TEST_ASSERT_EQUAL(3, HW_REVISION_COUNT);
    TEST_ASSERT_EQUAL_STRING("1.1", HW_REVISIONS[0].code);
    TEST_ASSERT_EQUAL_STRING("2", HW_REVISIONS[1].code);
    TEST_ASSERT_EQUAL_STRING("3", HW_REVISIONS[2].code);
}

static void test_rev_1_1_description_is_the_one_firmware_before_3_8_reported() {
    // LibreNMS and other managers keep seeing the same text on the boards in use
    TEST_ASSERT_EQUAL_STRING("W5500-EVB-Pico-PoE + carrier rev 1.1", HW_REVISIONS[0].description);
}

static void test_rev_3_description_names_the_board() {
    TEST_ASSERT_EQUAL_STRING("RF-Power-Monitor rev 3", hwRevisionFind("3")->description);
    TEST_ASSERT_EQUAL_STRING("RF-Power-Monitor rev 2", hwRevisionFind("2")->description);
}

static void test_descriptions_fit_an_snmp_display_string_of_64() {
    for (size_t i = 0; i < HW_REVISION_COUNT; i++) TEST_ASSERT_TRUE(strlen(HW_REVISIONS[i].description) <= 64);
    TEST_ASSERT_TRUE(strlen(HW_REVISION_DETECTED_REV2_OR_3.description) <= 64);
}

static void test_codes_fit_a_copy_file_with_a_line_ending() {
    for (size_t i = 0; i < HW_REVISION_COUNT; i++) TEST_ASSERT_TRUE(strlen(HW_REVISIONS[i].code) + 2 < HW_REVISION_FILE_MAX);
}

// --- hwRevisionFind ---

static void test_find_returns_the_board_for_each_code() {
    for (size_t i = 0; i < HW_REVISION_COUNT; i++) {
        TEST_ASSERT_EQUAL_PTR(&HW_REVISIONS[i], hwRevisionFind(HW_REVISIONS[i].code));
    }
}

static void test_find_accepts_trailing_line_ending_and_spaces() {
    TEST_ASSERT_EQUAL_PTR(&HW_REVISIONS[2], hwRevisionFind("3\n"));
    TEST_ASSERT_EQUAL_PTR(&HW_REVISIONS[2], hwRevisionFind("3\r\n"));
    TEST_ASSERT_EQUAL_PTR(&HW_REVISIONS[0], hwRevisionFind("1.1 \r\n"));
}

static void test_find_rejects_null_and_empty() {
    TEST_ASSERT_NULL(hwRevisionFind(nullptr));
    TEST_ASSERT_NULL(hwRevisionFind(""));
    TEST_ASSERT_NULL(hwRevisionFind("\r\n"));
    TEST_ASSERT_NULL(hwRevisionFind("   "));
}

static void test_find_rejects_unknown_codes() {
    TEST_ASSERT_NULL(hwRevisionFind("1"));
    TEST_ASSERT_NULL(hwRevisionFind("4"));
    TEST_ASSERT_NULL(hwRevisionFind("1.2"));
    TEST_ASSERT_NULL(hwRevisionFind("rev 3"));
}

static void test_find_rejects_detected_code_which_cannot_be_stored() {
    TEST_ASSERT_NULL(hwRevisionFind(HW_REVISION_DETECTED_REV2_OR_3.code));
}

static void test_find_rejects_a_known_code_with_more_after_it() {
    TEST_ASSERT_NULL(hwRevisionFind("1.10"));
    TEST_ASSERT_NULL(hwRevisionFind("33"));
    TEST_ASSERT_NULL(hwRevisionFind("3x"));
    TEST_ASSERT_NULL(hwRevisionFind("3\nx"));
}

static void test_find_rejects_leading_space() {
    TEST_ASSERT_NULL(hwRevisionFind(" 3"));
}

static void test_find_rejects_text_of_file_max_or_longer() {
    char text[HW_REVISION_FILE_MAX + 1];
    memset(text, ' ', sizeof(text) - 1);
    text[0] = '3';
    text[HW_REVISION_FILE_MAX - 1] = '\0';  // "3" + spaces, HW_REVISION_FILE_MAX - 1 long: accepted
    TEST_ASSERT_EQUAL_PTR(&HW_REVISIONS[2], hwRevisionFind(text));
    text[HW_REVISION_FILE_MAX - 1] = ' ';
    text[HW_REVISION_FILE_MAX] = '\0';  // HW_REVISION_FILE_MAX long: too long for the read buffer
    TEST_ASSERT_NULL(hwRevisionFind(text));
}

static void test_find_reads_no_further_than_file_max() {
    // Not NUL terminated within HW_REVISION_FILE_MAX: rejected without reading past it
    char text[HW_REVISION_FILE_MAX];
    memset(text, '3', sizeof(text));
    TEST_ASSERT_NULL(hwRevisionFind(text));
}

// --- GP29 ---

static void test_vsys_divider_threshold_boundary() {
    TEST_ASSERT_FALSE(hwVsysDividerPresent(HW_VSYS_DIVIDER_MIN_COUNTS - 1));
    TEST_ASSERT_TRUE(hwVsysDividerPresent(HW_VSYS_DIVIDER_MIN_COUNTS));
}

static void test_vsys_divider_extremes() {
    TEST_ASSERT_FALSE(hwVsysDividerPresent(0));
    TEST_ASSERT_TRUE(hwVsysDividerPresent(4095));
    TEST_ASSERT_TRUE(hwVsysDividerPresent(UINT16_MAX));
}

static void test_vsys_divider_typical_rev_1_1_reading_counts_as_present() {
    // VSYS 4.7 V through 200k / (100k || 80k pull-down, weakest case): 0.71 V = 880 counts
    TEST_ASSERT_TRUE(hwVsysDividerPresent(880));
}

static void test_detected_with_divider_is_rev_1_1() {
    TEST_ASSERT_EQUAL_PTR(&HW_REVISIONS[0], &hwRevisionDetected(true));
}

static void test_detected_without_divider_is_rev_2_or_3() {
    TEST_ASSERT_EQUAL_PTR(&HW_REVISION_DETECTED_REV2_OR_3, &hwRevisionDetected(false));
    TEST_ASSERT_EQUAL_STRING("RF-Power-Monitor rev 2 or 3", hwRevisionDetected(false).description);
}

// --- chooseHwRevision ---

static void test_choose_both_copies_equal_uses_a_writes_nothing() {
    HwRevisionChoice c = chooseHwRevision("3\n", "3\n", true);
    TEST_ASSERT_EQUAL(HwRevisionSource::CopyA, c.source);
    TEST_ASSERT_EQUAL_PTR(&HW_REVISIONS[2], c.revision);
    TEST_ASSERT_FALSE(c.writeA);
    TEST_ASSERT_FALSE(c.writeB);
}

static void test_choose_stored_revision_wins_over_gp29() {
    // A rev 2 board that reads a divider (e.g. a wire on GP29) still reports what is stored
    TEST_ASSERT_EQUAL_PTR(&HW_REVISIONS[1], chooseHwRevision("2", "2", true).revision);
    TEST_ASSERT_EQUAL_PTR(&HW_REVISIONS[0], chooseHwRevision("1.1", "1.1", false).revision);
}

static void test_choose_equal_copies_with_different_line_endings_need_no_rewrite() {
    HwRevisionChoice c = chooseHwRevision("3\n", "3\r\n", false);
    TEST_ASSERT_FALSE(c.writeB);
}

static void test_choose_a_valid_b_missing_rewrites_b() {
    HwRevisionChoice c = chooseHwRevision("3", nullptr, false);
    TEST_ASSERT_EQUAL(HwRevisionSource::CopyA, c.source);
    TEST_ASSERT_EQUAL_PTR(&HW_REVISIONS[2], c.revision);
    TEST_ASSERT_FALSE(c.writeA);
    TEST_ASSERT_TRUE(c.writeB);
}

static void test_choose_a_valid_b_corrupt_rewrites_b() {
    HwRevisionChoice c = chooseHwRevision("3", "\xff\xff", false);
    TEST_ASSERT_EQUAL(HwRevisionSource::CopyA, c.source);
    TEST_ASSERT_TRUE(c.writeB);
}

static void test_choose_copies_differ_a_wins_and_b_is_rewritten() {
    // A save was cut between A and B: A is the newer one
    HwRevisionChoice c = chooseHwRevision("3", "2", false);
    TEST_ASSERT_EQUAL(HwRevisionSource::CopyA, c.source);
    TEST_ASSERT_EQUAL_PTR(&HW_REVISIONS[2], c.revision);
    TEST_ASSERT_FALSE(c.writeA);
    TEST_ASSERT_TRUE(c.writeB);
}

static void test_choose_a_missing_b_valid_uses_b_rewrites_a() {
    HwRevisionChoice c = chooseHwRevision(nullptr, "2\n", true);
    TEST_ASSERT_EQUAL(HwRevisionSource::CopyB, c.source);
    TEST_ASSERT_EQUAL_PTR(&HW_REVISIONS[1], c.revision);
    TEST_ASSERT_TRUE(c.writeA);
    TEST_ASSERT_FALSE(c.writeB);
}

static void test_choose_a_truncated_b_valid_uses_b() {
    HwRevisionChoice c = chooseHwRevision("", "1.1\n", false);
    TEST_ASSERT_EQUAL(HwRevisionSource::CopyB, c.source);
    TEST_ASSERT_EQUAL_PTR(&HW_REVISIONS[0], c.revision);
    TEST_ASSERT_TRUE(c.writeA);
}

static void test_choose_a_cut_short_mid_code_is_invalid() {
    // "1.1" cut to "1." while written
    HwRevisionChoice c = chooseHwRevision("1.", "1.1", false);
    TEST_ASSERT_EQUAL(HwRevisionSource::CopyB, c.source);
}

static void test_choose_no_copies_with_divider_detects_rev_1_1_writes_nothing() {
    HwRevisionChoice c = chooseHwRevision(nullptr, nullptr, true);
    TEST_ASSERT_EQUAL(HwRevisionSource::Detected, c.source);
    TEST_ASSERT_EQUAL_PTR(&HW_REVISIONS[0], c.revision);
    TEST_ASSERT_FALSE(c.writeA);
    TEST_ASSERT_FALSE(c.writeB);
}

static void test_choose_no_copies_without_divider_detects_rev_2_or_3() {
    HwRevisionChoice c = chooseHwRevision(nullptr, nullptr, false);
    TEST_ASSERT_EQUAL(HwRevisionSource::Detected, c.source);
    TEST_ASSERT_EQUAL_PTR(&HW_REVISION_DETECTED_REV2_OR_3, c.revision);
}

static void test_choose_both_copies_corrupt_detects_and_writes_nothing() {
    HwRevisionChoice c = chooseHwRevision("x", "9", false);
    TEST_ASSERT_EQUAL(HwRevisionSource::Detected, c.source);
    TEST_ASSERT_NOT_NULL(c.revision);
    TEST_ASSERT_FALSE(c.writeA);
    TEST_ASSERT_FALSE(c.writeB);
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_known_boards_are_rev_1_1_2_and_3);
    RUN_TEST(test_rev_1_1_description_is_the_one_firmware_before_3_8_reported);
    RUN_TEST(test_rev_3_description_names_the_board);
    RUN_TEST(test_descriptions_fit_an_snmp_display_string_of_64);
    RUN_TEST(test_codes_fit_a_copy_file_with_a_line_ending);
    RUN_TEST(test_find_returns_the_board_for_each_code);
    RUN_TEST(test_find_accepts_trailing_line_ending_and_spaces);
    RUN_TEST(test_find_rejects_null_and_empty);
    RUN_TEST(test_find_rejects_unknown_codes);
    RUN_TEST(test_find_rejects_detected_code_which_cannot_be_stored);
    RUN_TEST(test_find_rejects_a_known_code_with_more_after_it);
    RUN_TEST(test_find_rejects_leading_space);
    RUN_TEST(test_find_rejects_text_of_file_max_or_longer);
    RUN_TEST(test_find_reads_no_further_than_file_max);
    RUN_TEST(test_vsys_divider_threshold_boundary);
    RUN_TEST(test_vsys_divider_extremes);
    RUN_TEST(test_vsys_divider_typical_rev_1_1_reading_counts_as_present);
    RUN_TEST(test_detected_with_divider_is_rev_1_1);
    RUN_TEST(test_detected_without_divider_is_rev_2_or_3);
    RUN_TEST(test_choose_both_copies_equal_uses_a_writes_nothing);
    RUN_TEST(test_choose_stored_revision_wins_over_gp29);
    RUN_TEST(test_choose_equal_copies_with_different_line_endings_need_no_rewrite);
    RUN_TEST(test_choose_a_valid_b_missing_rewrites_b);
    RUN_TEST(test_choose_a_valid_b_corrupt_rewrites_b);
    RUN_TEST(test_choose_copies_differ_a_wins_and_b_is_rewritten);
    RUN_TEST(test_choose_a_missing_b_valid_uses_b_rewrites_a);
    RUN_TEST(test_choose_a_truncated_b_valid_uses_b);
    RUN_TEST(test_choose_a_cut_short_mid_code_is_invalid);
    RUN_TEST(test_choose_no_copies_with_divider_detects_rev_1_1_writes_nothing);
    RUN_TEST(test_choose_no_copies_without_divider_detects_rev_2_or_3);
    RUN_TEST(test_choose_both_copies_corrupt_detects_and_writes_nothing);
    return UNITY_END();
}
