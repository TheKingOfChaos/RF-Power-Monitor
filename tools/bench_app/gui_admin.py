"""The owner's admin view of the bench program (behind the admin password): profiles (new,
edit while unused, copy, retire), release import, downgrades, the labels folder, importing
the command-line tool's devices.csv and backing up the database.

The update key is write-only: after saving, the form says "key set" and an empty key field
keeps the stored key.
"""

import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bench_device import HW_REVISIONS, BenchError  # noqa: E402
from bench_app import paths, releases  # noqa: E402
from bench_app.profiles import Profile, validate_profile  # noqa: E402

TITLE = "RF Power Bench: Admin"
PASSWORD_MIN = 8
FIELDS = (("name", "Profile name"), ("community", "SNMP community"), ("sys_contact", "sysContact"),
          ("sys_location", "sysLocation"), ("trap", "Trap destination (address, dhcp or empty)"),
          ("trap_version", "Trap version"), ("update_url", "Update server URL (empty: none)"),
          ("revision", "Board revision (empty: worker picks)"), ("release", "Pinned release (empty: newest)"))


def ensure_admin_password(root, db, ask=simpledialog.askstring, warn=messagebox.showwarning) -> bool:
    """At first start: have the owner set the admin password (twice, at least 8 characters).
    True once one is set; False if the owner cancels."""
    while not db.has_admin_password():
        first = ask(TITLE, "Set the admin password (at least %d characters).\nThe worker must not know it."
                    % PASSWORD_MIN, show="*", parent=root)
        if first is None:
            return False
        second = ask(TITLE, "The admin password again:", show="*", parent=root)
        if second is None:
            return False
        if len(first) < PASSWORD_MIN or first != second:
            warn(TITLE, "The passwords differ or are shorter than %d characters." % PASSWORD_MIN, parent=root)
            continue
        db.set_admin_password(first)
    return True


def open_admin(root, db, view, dev=False, ask=simpledialog.askstring, error=messagebox.showerror):
    """Ask the admin password and open the admin view; None when cancelled or wrong. With no
    admin password yet (the first start's question was cancelled), set one first."""
    if not db.has_admin_password():
        if not ensure_admin_password(root, db, ask=ask, warn=error):
            return None
        return AdminView(root, db, view, dev=dev)
    pw = ask(TITLE, "Admin password:", show="*", parent=root)
    if not pw or not db.check_admin_password(pw):
        if pw:
            error(TITLE, "Wrong password.", parent=root)
        return None
    return AdminView(root, db, view, dev=dev)


def install_admin_menu(root, db, view, dev=False) -> None:
    """The window's Admin menu; at first start the owner sets the admin password."""
    menu = tk.Menu(root)
    menu.add_command(label="Admin\u2026", command=lambda: open_admin(root, db, view, dev))
    root.config(menu=menu)
    root.after(200, lambda: ensure_admin_password(root, db))


class AdminView(tk.Toplevel):
    """Profiles, releases and settings. view: the WorkerView to refresh after changes (or None)."""

    def __init__(self, master, db, view=None, dev=False):
        super().__init__(master)
        self.title(TITLE)
        self.db, self.view, self.dev = db, view, dev
        self.current = None  # id of the profile in the form, None for a new one
        tabs = ttk.Notebook(self)
        tabs.pack(fill="both", expand=True)
        tabs.add(self._profiles_tab(tabs), text="Profiles")
        tabs.add(self._releases_tab(tabs), text="Releases")
        tabs.add(self._settings_tab(tabs), text="Settings")
        self.reload()
        self.new_profile()

    # ---- profiles ----
    def _profiles_tab(self, parent):
        f = ttk.Frame(parent, padding=8)
        left = ttk.Frame(f)
        left.pack(side="left", fill="y")
        self.tree = ttk.Treeview(left, columns=("name", "state"), show="headings", height=14)
        self.tree.heading("name", text="Profile")
        self.tree.heading("state", text="State")
        self.tree.column("state", width=80)
        self.tree.pack(fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._tree_selected())
        row = ttk.Frame(left)
        row.pack(fill="x", pady=4)
        ttk.Button(row, text="New", command=self.new_profile).pack(side="left")
        ttk.Button(row, text="Copy", command=self.copy_profile).pack(side="left", padx=4)
        ttk.Button(row, text="Retire", command=self.retire_profile).pack(side="left")

        form = ttk.Frame(f, padding=(12, 0))
        form.pack(side="left", fill="both", expand=True)
        self.vars = {}
        for i, (key, label) in enumerate(FIELDS):
            ttk.Label(form, text=label).grid(row=i, column=0, sticky="w", pady=2)
            var = tk.StringVar()
            self.vars[key] = var
            if key == "trap_version":
                w = ttk.Combobox(form, textvariable=var, values=("1", "2c"), state="readonly", width=6)
            elif key == "revision":
                w = ttk.Combobox(form, textvariable=var, values=("",) + HW_REVISIONS, state="readonly", width=6)
            else:
                w = ttk.Entry(form, textvariable=var, width=40)
            w.grid(row=i, column=1, sticky="w")
        r = len(FIELDS)
        ttk.Label(form, text="Update server key").grid(row=r, column=0, sticky="w")
        self.key_entry = ttk.Entry(form, show="*", width=40)
        self.key_entry.grid(row=r, column=1, sticky="w")
        self.key_state_var = tk.StringVar()
        ttk.Label(form, textvariable=self.key_state_var, foreground="#555").grid(row=r + 1, column=1, sticky="w")
        self.save_btn = ttk.Button(form, text="Save", command=self.save_profile)
        self.save_btn.grid(row=r + 2, column=1, sticky="w", pady=6)
        self.msg_var = tk.StringVar()
        ttk.Label(form, textvariable=self.msg_var, foreground="#b00020", wraplength=380,
                  justify="left").grid(row=r + 3, column=0, columnspan=2, sticky="w")
        return f

    def reload(self):
        self.tree.delete(*self.tree.get_children())
        for p in self.db.profiles(active_only=False):
            state = "retired" if p.retired else ("used" if self.db.profile_used(p.id) else "unused")
            self.tree.insert("", "end", iid=str(p.id), values=(p.name, state))
        self.release_tree.delete(*self.release_tree.get_children())
        for r in sorted(self.db.releases(), key=lambda r: releases.version_tuple(r["version"]), reverse=True):
            self.release_tree.insert("", "end", values=(r["version"], r["key_id"], r["imported"].replace("T", " ")))
        if self.view is not None:
            self.view.reload_profiles()

    def _tree_selected(self):
        sel = self.tree.selection()
        if sel:
            self.select_profile(int(sel[0]))

    def new_profile(self):
        """An empty form for a new profile."""
        self.current = None
        for key, var in self.vars.items():
            var.set("2c" if key == "trap_version" else "")
        self.key_entry.delete(0, "end")
        self.key_state_var.set("no key")
        self.save_btn.state(["!disabled"])
        self.msg_var.set("")

    def select_profile(self, pid: int):
        """Show a profile in the form; a used or retired one cannot be saved (copy it instead)."""
        p = self.db.profile(pid)
        self.current = pid
        for key, var in self.vars.items():
            var.set(getattr(p, key) or "")
        self.key_entry.delete(0, "end")
        self.key_state_var.set("key set" if p.update_key else "no key")
        if p.retired or self.db.profile_used(pid):
            self.save_btn.state(["disabled"])
            self.msg_var.set("This profile has been used on boards (or is retired), so it cannot change: "
                             "Copy it, change the copy, then Retire this one.")
        else:
            self.save_btn.state(["!disabled"])
            self.msg_var.set("")

    def _form_profile(self) -> Profile:
        v = {k: var.get().strip() for k, var in self.vars.items()}
        key = self.key_entry.get().strip().lower()
        if not key and self.current is not None and v["update_url"]:
            key = self.db.profile(self.current).update_key  # empty keeps the stored key
        return Profile(name=v["name"], community=v["community"], sys_contact=v["sys_contact"],
                       sys_location=v["sys_location"], trap=v["trap"], trap_version=v["trap_version"] or "2c",
                       update_url=v["update_url"], update_key=key if v["update_url"] else "",
                       revision=v["revision"] or None, release=v["release"] or None, id=self.current)

    def save_profile(self) -> bool:
        """Check and save the form; False (messages shown) when refused."""
        p = self._form_profile()
        msgs = validate_profile(p)
        if msgs:
            self.msg_var.set("\n".join(msgs))
            return False
        try:
            if self.current is None:
                self.current = self.db.add_profile(p)
            else:
                self.db.update_profile(p)
        except BenchError as e:
            self.msg_var.set(str(e))
            return False
        self.reload()
        self.select_profile(self.current)
        self.msg_var.set("Saved.")
        return True

    def copy_profile(self, new_name=None):
        if self.current is None:
            return
        name = new_name or simpledialog.askstring(TITLE, "Name of the copy:", parent=self)
        if not name:
            return
        try:
            self.current = self.db.copy_profile(self.current, name)
        except BenchError as e:
            self.msg_var.set(str(e))
            return
        self.reload()
        self.select_profile(self.current)

    def retire_profile(self, confirm=None):
        if self.current is None:
            return
        confirm = confirm or (lambda q: messagebox.askyesno(TITLE, q, parent=self))
        if confirm("Retire this profile? The worker no longer sees it; boards keep their history."):
            self.db.retire_profile(self.current)
            self.reload()
            self.new_profile()

    # ---- releases ----
    def _releases_tab(self, parent):
        f = ttk.Frame(parent, padding=8)
        self.release_tree = ttk.Treeview(f, columns=("version", "key", "imported"), show="headings", height=10)
        for c, t in (("version", "Version"), ("key", "Key id"), ("imported", "Imported")):
            self.release_tree.heading(c, text=t)
        self.release_tree.pack(fill="both", expand=True)
        ttk.Button(f, text="Import release\u2026", command=self.import_release).pack(anchor="w", pady=6)
        self.release_msg = tk.StringVar()
        ttk.Label(f, textvariable=self.release_msg, wraplength=500).pack(anchor="w")
        return f

    def import_release(self, path=None):
        path = path or filedialog.askopenfilename(parent=self, title="Release -usb.uf2",
                                                  filetypes=(("Release", "*-usb.uf2"),))
        if not path:
            return
        try:
            row = releases.import_release(self.db, path, dev=self.dev)
            self.release_msg.set("Imported %s." % row["version"])
        except BenchError as e:
            self.release_msg.set(str(e))
        self.reload()

    # ---- settings ----
    def _settings_tab(self, parent):
        f = ttk.Frame(parent, padding=8)
        self.downgrade_var = tk.BooleanVar(value=self.db.get_meta("allow_downgrade", "0") == "1")
        ttk.Checkbutton(f, text="Allow firmware downgrades", variable=self.downgrade_var,
                        command=lambda: self.db.set_meta("allow_downgrade",
                                                         "1" if self.downgrade_var.get() else "0")).pack(anchor="w")
        self.labels_dir_var = tk.StringVar()
        self._show_labels_dir()
        row = ttk.Frame(f)
        row.pack(anchor="w", fill="x", pady=3)
        ttk.Label(row, textvariable=self.labels_dir_var).pack(side="left")
        ttk.Button(row, text="Change\u2026", command=self.choose_labels_dir).pack(side="left", padx=6)
        for text, cmd in (("Import devices.csv\u2026", self.import_csv), ("Back up database\u2026", self.backup),
                          ("Change admin password\u2026", self.change_password)):
            ttk.Button(f, text=text, command=cmd).pack(anchor="w", pady=3)
        ttk.Label(f, foreground="#555", wraplength=460, justify="left",
                  text="The database holds the boards' default web passwords and the update server keys. "
                       "Keep this PC and its backups safe.").pack(anchor="w", pady=(10, 0))
        self.settings_msg = tk.StringVar()
        ttk.Label(f, textvariable=self.settings_msg).pack(anchor="w")
        return f

    def _show_labels_dir(self):
        self.labels_dir_var.set("Labels folder: %s" % (self.db.get_meta("labels_dir") or paths.labels_dir()))

    def choose_labels_dir(self):
        """Ask for the folder new labels are saved in (cancel keeps the setting)."""
        path = filedialog.askdirectory(parent=self, title="Labels folder", mustexist=True)
        if path:
            self.db.set_meta("labels_dir", os.path.normpath(path))
            self._show_labels_dir()

    def import_csv(self):
        path = filedialog.askopenfilename(parent=self, title="devices.csv", filetypes=(("CSV", "*.csv"),))
        if path:
            try:
                self.settings_msg.set("%d boards imported." % self.db.import_devices_csv(path))
            except BenchError as e:
                self.settings_msg.set(str(e))
            if self.view is not None:
                self.view.refresh_devices()

    def backup(self):
        path = filedialog.asksaveasfilename(parent=self, title="Back up the database", defaultextension=".sqlite3")
        if path:
            self.db.backup(path)
            self.settings_msg.set("Backed up to %s." % path)

    def change_password(self):
        old = simpledialog.askstring(TITLE, "Current admin password:", show="*", parent=self)
        if not old or not self.db.check_admin_password(old):
            self.settings_msg.set("Wrong password." if old else "")
            return
        new = simpledialog.askstring(TITLE, "New admin password (at least %d characters):" % PASSWORD_MIN,
                                     show="*", parent=self)
        again = simpledialog.askstring(TITLE, "The new password again:", show="*", parent=self) if new else None
        if new and new == again and len(new) >= PASSWORD_MIN:
            self.db.set_admin_password(new)
            self.settings_msg.set("Admin password changed.")
        elif new:
            self.settings_msg.set("The passwords differ or are too short; nothing changed.")
