"""Tests for tools/bench_app/profiles.py: the rules a profile must meet (the firmware's own). No hardware."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from bench_app.profiles import Profile, snmp_fingerprint_of, validate_profile  # noqa: E402

KEY = "ab" * 32


def good(**kw):
    p = Profile(name="Customer X 2027", community="rfit", sys_contact="ops@example.com", sys_location="Rack 4",
                trap="dhcp", trap_version="2c", update_url="http://10.132.0.135:8074", update_key=KEY)
    for k, v in kw.items():
        setattr(p, k, v)
    return p


class ProfileRuleTests(unittest.TestCase):
    def test_profile_repr_hides_community_and_key(self):
        text = repr(Profile(name="Customer X", community="s3cret-community", update_key="ab" * 32))
        self.assertIn("Customer X", text)
        self.assertNotIn("s3cret-community", text)
        self.assertNotIn("ab" * 32, text)

    def assertRefused(self, p, word):
        msgs = validate_profile(p)
        self.assertTrue(any(word in m for m in msgs), msgs)

    def test_valid_profile_no_messages(self):
        self.assertEqual([], validate_profile(good()))

    def test_name_empty_refused(self):
        self.assertRefused(good(name=""), "Name")

    def test_name_41_chars_refused(self):
        self.assertRefused(good(name="n" * 41), "Name")

    def test_community_31_chars_valid(self):
        self.assertEqual([], validate_profile(good(community="c" * 31)))

    def test_community_32_chars_refused(self):
        self.assertRefused(good(community="c" * 32), "community")

    def test_community_empty_refused(self):
        self.assertRefused(good(community=""), "community")

    def test_community_non_ascii_refused(self):
        self.assertRefused(good(community="r\u00f8d"), "community")

    def test_location_63_valid_64_refused(self):
        self.assertEqual([], validate_profile(good(sys_location="l" * 63)))
        self.assertRefused(good(sys_location="l" * 64), "sysLocation")

    def test_contact_control_char_refused(self):
        self.assertRefused(good(sys_contact="a\tb"), "sysContact")

    def test_ipv6_trap_with_v1_refused(self):
        self.assertRefused(good(trap="2001:db8::162", trap_version="1"), "2c")

    def test_trap_dhcp_valid(self):
        self.assertEqual([], validate_profile(good(trap="dhcp")))

    def test_trap_empty_valid(self):
        self.assertEqual([], validate_profile(good(trap="")))

    def test_trap_garbage_refused(self):
        self.assertRefused(good(trap="10.0.0"), "trap")

    def test_trap_version_3_refused(self):
        self.assertRefused(good(trap_version="3"), "trap version")

    def test_url_without_key_refused(self):
        self.assertRefused(good(update_key=""), "key")

    def test_key_without_url_refused(self):
        self.assertRefused(good(update_url=""), "key")

    def test_no_update_server_valid(self):
        self.assertEqual([], validate_profile(good(update_url="", update_key="")))

    def test_url_https_refused(self):
        self.assertRefused(good(update_url="https://x"), "URL")

    def test_url_128_chars_refused(self):
        self.assertRefused(good(update_url="http://" + "h" * 121), "URL")

    def test_bad_key_message_has_no_key(self):
        msgs = validate_profile(good(update_key="zz" + KEY[2:]))
        self.assertTrue(msgs)
        self.assertFalse(any(KEY[2:20] in m for m in msgs))

    def test_unknown_revision_refused(self):
        self.assertRefused(good(revision="4"), "revision")

    def test_pinned_release_must_be_version(self):
        self.assertEqual([], validate_profile(good(release="3.9.0")))
        self.assertRefused(good(release="latest"), "release")

    def test_fingerprint_of_profile_matches_vector(self):
        self.assertEqual("1687a70717a59a39", snmp_fingerprint_of(good()))


if __name__ == "__main__":
    unittest.main()
