"""Tests for tools/bench_app/gui_admin.py (the owner's admin view). Skipped without a display."""

import os
import sys
import tempfile
import tkinter as tk
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from bench_app import gui_admin  # noqa: E402
from bench_app.db import Database  # noqa: E402
from bench_app.profiles import Profile  # noqa: E402

KEY = "ab" * 32


class AdminTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("no display")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Database(os.path.join(self.tmp.name, "bench.sqlite3"))
        self.addCleanup(self.db.close)
        self.db.set_admin_password("owner pw")

    def admin(self):
        a = gui_admin.AdminView(self.root, self.db)
        self.root.update()
        return a

    def fill(self, a, **kw):
        values = dict(name="Customer X", community="rfit", sys_contact="ops@example.com", sys_location="Rack 4",
                      trap="dhcp", trap_version="2c", update_url="http://10.132.0.135:8074", revision="",
                      release="")
        values.update(kw)
        for k, v in values.items():
            a.vars[k].set(v)

    def test_key_never_shown_after_save(self):
        a = self.admin()
        a.new_profile()
        self.fill(a)
        a.key_entry.insert(0, KEY)
        self.assertTrue(a.save_profile())
        pid = self.db.profiles()[0].id
        self.assertEqual(KEY, self.db.profile(pid).update_key)
        a.select_profile(pid)
        self.assertEqual("", a.key_entry.get())
        self.assertEqual("key set", a.key_state_var.get())

    def test_empty_key_keeps_stored_key_on_edit(self):
        pid = self.db.add_profile(Profile(name="X", community="rfit", update_url="http://h:1", update_key=KEY))
        a = self.admin()
        a.select_profile(pid)
        a.vars["community"].set("other")
        self.assertTrue(a.save_profile())
        self.assertEqual((KEY, "other"), (self.db.profile(pid).update_key, self.db.profile(pid).community))

    def test_edit_disabled_for_used_profile(self):
        pid = self.db.add_profile(Profile(name="X", community="rfit"))
        self.db.record(dict(time="2026-12-19T10:00:00", mac="M", action="new", result="ok", profile_id=pid), None)
        a = self.admin()
        a.select_profile(pid)
        self.assertTrue(a.save_btn.instate(["disabled"]))
        self.assertIn("Copy", a.msg_var.get())

    def test_invalid_profile_shows_messages_not_saved(self):
        a = self.admin()
        a.new_profile()
        self.fill(a, community="")
        self.assertFalse(a.save_profile())
        self.assertIn("community", a.msg_var.get())
        self.assertEqual([], self.db.profiles())

    def test_copy_and_retire(self):
        pid = self.db.add_profile(Profile(name="X", community="rfit"))
        a = self.admin()
        a.select_profile(pid)
        a.copy_profile(new_name="X v2")
        a.select_profile(pid)
        a.retire_profile(confirm=lambda q: True)
        self.assertEqual(["X v2"], [p.name for p in self.db.profiles()])

    def test_labels_folder_chosen_in_settings_is_stored(self):
        folder = os.path.join(self.tmp.name, "my labels")
        os.makedirs(folder)
        with mock.patch.object(gui_admin.filedialog, "askdirectory", return_value=folder):
            a = self.admin()
            a.choose_labels_dir()
        self.assertEqual(folder, self.db.get_meta("labels_dir"))
        self.assertIn(folder, a.labels_dir_var.get())

    def test_labels_folder_cancel_keeps_the_setting(self):
        self.db.set_meta("labels_dir", self.tmp.name)
        with mock.patch.object(gui_admin.filedialog, "askdirectory", return_value=""):
            self.admin().choose_labels_dir()
        self.assertEqual(self.tmp.name, self.db.get_meta("labels_dir"))

    def test_admin_without_password_asks_to_set_it_instead_of_wrong_password(self):
        db = Database(os.path.join(self.tmp.name, "fresh.sqlite3"))
        self.addCleanup(db.close)
        answers = iter(["new owner pw", "new owner pw"])
        errors = []
        a = gui_admin.open_admin(self.root, db, None, ask=lambda *x, **k: next(answers),
                                 error=lambda *x, **k: errors.append(x))
        self.assertIsNotNone(a)
        a.destroy()
        self.assertTrue(db.check_admin_password("new owner pw"))
        self.assertEqual([], errors)

    def test_wrong_password_does_not_open(self):
        errors = []
        self.assertIsNone(gui_admin.open_admin(self.root, self.db, None, ask=lambda *a, **k: "wrong",
                                               error=lambda *a, **k: errors.append(a)))
        self.assertEqual(1, len(errors))
        self.assertIsNone(gui_admin.open_admin(self.root, self.db, None, ask=lambda *a, **k: None))

    def test_right_password_opens(self):
        a = gui_admin.open_admin(self.root, self.db, None, ask=lambda *a, **k: "owner pw")
        self.assertIsInstance(a, gui_admin.AdminView)

    def test_first_start_requires_password(self):
        db = Database(os.path.join(self.tmp.name, "new.sqlite3"))
        self.addCleanup(db.close)
        answers = iter(["short", "short", "a good one", "a good one"])
        self.assertTrue(gui_admin.ensure_admin_password(self.root, db, ask=lambda *a, **k: next(answers),
                                                        warn=lambda *a, **k: None))
        self.assertTrue(db.check_admin_password("a good one"))

    def test_first_start_cancel_leaves_no_password(self):
        db = Database(os.path.join(self.tmp.name, "new2.sqlite3"))
        self.addCleanup(db.close)
        self.assertFalse(gui_admin.ensure_admin_password(self.root, db, ask=lambda *a, **k: None,
                                                         warn=lambda *a, **k: None))
        self.assertFalse(db.has_admin_password())


if __name__ == "__main__":
    unittest.main()
