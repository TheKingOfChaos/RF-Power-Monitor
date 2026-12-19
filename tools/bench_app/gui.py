"""The bench program's window for the production worker (Tkinter): pick the batch's profile,
set up a new board or update a connected one, see each step, open or print the label, and
find boards set up before.

Runs happen on a worker thread; everything they report goes through a queue that the window
reads every 100 ms, so only the window's thread touches widgets. Questions a run asks
(confirm, which port) are put on the same queue and answered here.
"""

import argparse
import os
import queue
import subprocess
import sys
import threading
import time
import traceback
import tkinter as tk
from tkinter import messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bench_device import HW_REVISIONS, BenchError  # noqa: E402
from bench_app import paths  # noqa: E402
from bench_app.checks import run_checks  # noqa: E402

TITLE = "RF Power Bench"
OK, FAIL, BUSY = "\u2713", "\u2717", "\u25cf"


def open_with_os(path: str) -> None:
    """Open a file or folder with the program the OS uses for it."""
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 - a local file the program wrote
    else:
        subprocess.Popen(["xdg-open", path])


class WorkerView(ttk.Frame):
    """The worker's screen. bench: ops.Bench (its progress is set here); db: the Database."""

    def __init__(self, master, bench, db, open_file=open_with_os):
        super().__init__(master, padding=10)
        self.bench, self.db, self.open_file = bench, db, open_file
        self.events = queue.Queue()
        self.bench.progress = lambda kind, text: self.events.put(("progress", kind, text))
        self.result = None
        self.busy = False
        self._step_lines = []
        self._build()
        self.reload_profiles()
        self.refresh_devices()
        self._after = self.after(100, self._poll)
        self.bind("<Destroy>", lambda e: e.widget is self and self.after_cancel(self._after))

    # ---- layout ----
    def _build(self):
        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, text="Profile").grid(row=0, column=0, sticky="w")
        self.profile_var = tk.StringVar()
        self.profile_box = ttk.Combobox(top, textvariable=self.profile_var, state="readonly", width=30)
        self.profile_box.grid(row=0, column=1, padx=(4, 16))
        self.profile_box.bind("<<ComboboxSelected>>", lambda e: self._profile_changed())
        ttk.Label(top, text="Board revision").grid(row=0, column=2, sticky="w")
        self.revision_var = tk.StringVar()
        ttk.Combobox(top, textvariable=self.revision_var, values=HW_REVISIONS, state="readonly",
                     width=5).grid(row=0, column=3, padx=(4, 16))
        self.firmware_var = tk.StringVar()
        ttk.Label(top, textvariable=self.firmware_var).grid(row=0, column=4, sticky="w")

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=8)
        self.new_btn = ttk.Button(buttons, text="New board", command=self.start_new)
        self.new_btn.pack(side="left")
        self.update_btn = ttk.Button(buttons, text="Update connected board", command=self.start_update)
        self.update_btn.pack(side="left", padx=(16, 4))
        self.fw_var, self.prof_var = tk.BooleanVar(value=True), tk.BooleanVar(value=True)
        ttk.Checkbutton(buttons, text="Firmware", variable=self.fw_var).pack(side="left")
        ttk.Checkbutton(buttons, text="Profile", variable=self.prof_var).pack(side="left")

        self.steps = tk.Text(self, height=8, width=80, state="disabled", relief="flat", background="#f4f4f4")
        self.steps.pack(fill="x")
        self.error_var = tk.StringVar()
        ttk.Label(self, textvariable=self.error_var, foreground="#b00020", wraplength=640).pack(fill="x", pady=4)
        self.details = tk.Text(self, height=3, width=80, state="disabled", foreground="#555")
        self.details_btn = ttk.Button(self, text="Details", command=self._toggle_details)

        result = ttk.Frame(self)
        result.pack(fill="x", pady=4)
        self.result_var = tk.StringVar()
        ttk.Label(result, textvariable=self.result_var).pack(side="left")
        self.print_btn = ttk.Button(result, text="Print PNG", command=self._print_png, state="disabled")
        self.print_btn.pack(side="right")
        self.folder_btn = ttk.Button(result, text="Open label folder", command=self._open_folder, state="disabled")
        self.folder_btn.pack(side="right", padx=4)

        devices = ttk.LabelFrame(self, text="Devices", padding=6)
        devices.pack(fill="both", expand=True, pady=(8, 0))
        bar = ttk.Frame(devices)
        bar.pack(fill="x")
        ttk.Label(bar, text="Search").pack(side="left")
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *a: self.refresh_devices())
        ttk.Entry(bar, textvariable=self.search_var, width=24).pack(side="left", padx=4)
        ttk.Button(bar, text="History", command=self._history).pack(side="right")
        self.reprint_btn = ttk.Button(bar, text="Reprint", command=self.start_reprint)
        self.reprint_btn.pack(side="right", padx=4)
        cols = ("time", "hostname", "mac", "serial", "firmware", "profile")
        self.tree = ttk.Treeview(devices, columns=cols, show="headings", height=8)
        for c, w in zip(cols, (140, 150, 130, 140, 70, 140)):
            self.tree.heading(c, text=c.capitalize() if c != "mac" else "MAC")
            self.tree.column(c, width=w)
        self.tree.pack(fill="both", expand=True)

    # ---- profiles ----
    def reload_profiles(self):
        """Fill the profile list; select the last used profile (or the first)."""
        self._profiles = self.db.profiles()
        self.profile_box["values"] = [p.name for p in self._profiles]
        last = self.db.get_meta("last_profile_id")
        chosen = next((p for p in self._profiles if str(p.id) == last), self._profiles[0] if self._profiles else None)
        self.profile_var.set(chosen.name if chosen else "")
        self._profile_changed(initial=True)

    def _profile(self):
        return next((p for p in self._profiles if p.name == self.profile_var.get()), None)

    def _profile_changed(self, initial=False):
        p = self._profile()
        rev = (p.revision if p and p.revision else None) or (self.db.get_meta("last_revision") if initial else None)
        if rev:
            self.revision_var.set(rev)
        fw = [r["version"] for r in self.db.releases()]
        if p and p.release:
            self.firmware_var.set("Firmware: %s (pinned)" % p.release)
        else:
            self.firmware_var.set("Firmware: %s" % (max(fw, key=lambda v: tuple(map(int, v.split(".")))) if fw
                                                   else "none imported"))

    # ---- runs ----
    def _set_busy(self, busy):
        self.busy = busy
        for b in (self.new_btn, self.update_btn, self.reprint_btn):
            b.state(["disabled"] if busy else ["!disabled"])

    def on_close(self, ask=None) -> bool:
        """The window's close button: during a run ask first, and record the run as interrupted.
        True when the window may close."""
        if not self.busy:
            return True
        ask = ask or (lambda q: messagebox.askyesno(TITLE, q, icon="warning", parent=self))
        if not ask("A board is being set up. Closing now leaves it half done (use Update connected "
                   "board on it afterwards).\n\nClose anyway?"):
            return False
        self.bench.interrupted()
        return True

    def _clear(self):
        self._step_lines = []
        self._render_steps()
        self.error_var.set("")
        self.result_var.set("")
        self._set_details("")
        self.details.pack_forget()
        self.details_btn.pack_forget()

    def _run(self, fn):
        if self.busy:  # one run at a time (the buttons are disabled; this covers anything else)
            return
        self._clear()
        self._set_busy(True)

        def work():
            try:
                self.events.put(("ok", fn()))
            except BenchError as e:
                self.events.put(("error", str(e), getattr(e, "detail", "")))
            except Exception as e:  # a bug must not leave the buttons disabled
                self.events.put(("error", "Something went wrong: %s" % e, repr(e)))
        threading.Thread(target=work, daemon=True).start()

    def start_new(self):
        """New board: the worker holds BOOTSEL and plugs it in."""
        p = self._profile()
        if p is None:
            self.error_var.set("Choose a profile first (the owner makes them in Admin).")
            return
        revision = self.revision_var.get() or None
        self._run(lambda: self.bench.new_board(p.id, revision, confirm=self._ask_confirm))
        self._say("note", "Hold BOOTSEL and plug in the board")

    def start_update(self):
        """Update connected board: firmware and/or the profile, as ticked."""
        p = self._profile() if self.prof_var.get() else None
        if self.prof_var.get() and p is None:
            self.error_var.set("Choose a profile first, or untick Profile.")
            return
        if not self.fw_var.get() and p is None:
            self.error_var.set("Tick Firmware, Profile or both.")
            return
        revision = self.revision_var.get() or None
        self._run(lambda: self.bench.update_board(self.fw_var.get(), p.id if p else None, revision,
                                                  choose_port=self._ask_port, confirm=self._ask_confirm))

    def start_reprint(self):
        sel = self.tree.selection()
        if not sel:
            self.error_var.set("Select a board in the list first.")
            return
        mac = self.tree.item(sel[0], "values")[2]
        self._run(lambda: {"labels": self.bench.reprint(mac)})

    # Questions from the run's thread: asked here, answered through an Event
    def _ask(self, kind, payload):
        done, holder = threading.Event(), []
        self.events.put((kind, payload, done, holder))
        done.wait()
        return holder[0] if holder else None

    def _ask_confirm(self, question):
        return bool(self._ask("confirm", question))

    def _ask_port(self, ports):
        return self._ask("port", ports)

    def _choose_port_dialog(self, ports):
        win = tk.Toplevel(self)
        win.title("Which board?")
        ttk.Label(win, text="Several boards are connected. Which one?", padding=8).pack()
        lb = tk.Listbox(win, height=len(ports))
        for p in ports:
            lb.insert("end", p)
        lb.pack(padx=8)
        chosen = []
        ttk.Button(win, text="OK", command=lambda: (chosen.append(lb.get(lb.curselection()[0]))
                                                     if lb.curselection() else None, win.destroy())).pack(pady=8)
        win.grab_set()
        self.wait_window(win)
        return chosen[0] if chosen else None

    # ---- the queue ----
    def _poll(self):
        try:
            while True:
                self._handle(self.events.get_nowait())
        except queue.Empty:
            pass
        self._after = self.after(100, self._poll)

    def _handle(self, ev):
        kind = ev[0]
        if kind == "progress":
            self._say(ev[1], ev[2])
        elif kind == "confirm":
            ev[3].append(messagebox.askyesno(TITLE, ev[1], parent=self))
            ev[2].set()
        elif kind == "port":
            ev[3].append(self._choose_port_dialog(ev[1]))
            ev[2].set()
        elif kind == "ok":
            self._finished(ev[1])
        elif kind == "error":
            self._failed(ev[1], ev[2])

    def _say(self, kind, text):
        if kind == "step":
            self._step_lines.append([BUSY, text])
        elif kind == "done":
            for line in reversed(self._step_lines):
                if line[1] == text:
                    line[0] = OK
                    break
        else:
            self._step_lines.append(["\u2022", text])
        self._render_steps()

    def _render_steps(self):
        self.steps.configure(state="normal")
        self.steps.delete("1.0", "end")
        self.steps.insert("end", "\n".join("%s %s" % (m, t) for m, t in self._step_lines))
        self.steps.configure(state="disabled")

    def steps_text(self) -> str:
        return self.steps.get("1.0", "end")

    def details_text(self) -> str:
        return self.details.get("1.0", "end")

    def _set_details(self, text):
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("end", text)
        self.details.configure(state="disabled")

    def _toggle_details(self):
        if self.details.winfo_ismapped():
            self.details.pack_forget()
        else:
            self.details.pack(fill="x", after=self.details_btn)

    def _finished(self, result):
        self._set_busy(False)
        if isinstance(result, dict):  # reprint
            self.result = result["labels"]
            self.result_var.set("Label made again")
        else:
            self.result = result.labels
            self.result_var.set("%s  MAC %s  firmware %s  %s  done" % (result.hostname, result.mac, result.firmware,
                                                                         result.revision))
        for b in (self.print_btn, self.folder_btn):
            b.state(["!disabled"])
        self.refresh_devices()
        self._profile_changed()

    def _failed(self, message, detail):
        self._set_busy(False)
        for line in self._step_lines:
            if line[0] == BUSY:
                line[0] = FAIL
        self._render_steps()
        self.error_var.set(message)
        self._set_details(detail or message)
        self.details_btn.pack(anchor="w")
        self.refresh_devices()

    def _print_png(self):
        if self.result and self.result.get("png"):
            self.open_file(self.result["png"])

    def _open_folder(self):
        if self.result and self.result.get("png"):
            self.open_file(os.path.dirname(self.result["png"]))

    # ---- devices ----
    def refresh_devices(self):
        """The device list for the search text (never the passwords)."""
        self.tree.delete(*self.tree.get_children())
        for r in self.db.search(self.search_var.get() if hasattr(self, "search_var") else ""):
            self.tree.insert("", "end", values=((r["last_seen"] or "").replace("T", " "), r["hostname"], r["mac"],
                                                r["serial"], r["firmware"] or "", r["profile"] or ""))

    def _history(self):
        sel = self.tree.selection()
        if not sel:
            self.error_var.set("Select a board in the list first.")
            return
        mac = self.tree.item(sel[0], "values")[2]
        win = tk.Toplevel(self)
        win.title("History of %s" % mac)
        cols = ("time", "action", "result", "firmware", "profile", "error")
        tree = ttk.Treeview(win, columns=cols, show="headings", height=12)
        for c in cols:
            tree.heading(c, text=c.capitalize())
        for e in self.db.history(mac):
            fw = "%s \u2192 %s" % (e["firmware_before"], e["firmware_after"]) if e["firmware_before"] \
                else e["firmware_after"]
            tree.insert("", "end", values=(e["time"].replace("T", " "), e["action"], e["result"], fw,
                                           e["profile"] or "", e["error"] or ""))
        tree.pack(fill="both", expand=True)


def write_error(text: str) -> str:
    """Append text to logs/error.txt (the Windows program has no console); return the file's path."""
    path = os.path.join(paths.logs_dir(), "error.txt")
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write("%s\n%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
    except OSError:
        pass  # nowhere to write: the dialog still shows it
    return path


def show_error(message: str, parent=None) -> None:
    """An error dialog, also when the window is not (or no longer) there."""
    own = None
    try:
        if parent is None:
            own = parent = tk.Tk()
            own.withdraw()
        messagebox.showerror(TITLE, message, parent=parent)
    except tk.TclError:
        pass  # no display: error.txt has it
    finally:
        if own is not None:
            own.destroy()


def install_error_handler(root) -> None:
    """Show an error raised in a button or menu handler instead of losing it."""
    def report(exc, value, tb):
        path = write_error("".join(traceback.format_exception(exc, value, tb)))
        show_error("Something went wrong: %s\n\nDetails are in %s. Tell the owner." % (value, path), root)
    root.report_callback_exception = report


def main(argv=None) -> int:
    """Start the bench program; --self-test prints the PC checks and exits (0 all ok, 1 otherwise).
    An error that stops the program is shown in a dialog and written to logs/error.txt (1)."""
    ap = argparse.ArgumentParser(prog="rf-power-bench", description=TITLE)
    ap.add_argument("--self-test", action="store_true", help="check this PC and exit")
    ap.add_argument("--dev", action="store_true", help="accept development-signed releases (testing)")
    args = ap.parse_args(argv)
    try:
        return _main(args)
    except Exception as e:  # noqa: BLE001 - the last place to tell the worker
        path = write_error(traceback.format_exc())
        if sys.stderr is not None:  # None in the windowed Windows program
            print("%s: %s" % (TITLE, e), file=sys.stderr)
        if not args.self_test:
            show_error("The bench program stopped: %s\n\nDetails are in %s. Tell the owner." % (e, path))
        return 1


def _main(args) -> int:
    from bench_app.db import Database
    from bench_app.ops import Bench
    db = Database(paths.db_path())
    bench = Bench(db, dev=args.dev)
    try:
        results = run_checks(bench.io)
        if args.self_test:
            # Also to a file: the Windows program has no console to print to
            report = "".join("%-24s %s%s\n" % (c.name, "ok" if c.ok else "MISSING", "" if c.ok else "\n    " + c.fix)
                             for c in results)
            print(report, end="")
            with open(os.path.join(paths.logs_dir(), "self-test.txt"), "w", encoding="utf-8") as f:
                f.write(report)
            return 0 if all(c.ok for c in results) else 1
        root = tk.Tk()
        root.title(TITLE)
        install_error_handler(root)
        view = WorkerView(root, bench, db)
        view.pack(fill="both", expand=True)
        root.protocol("WM_DELETE_WINDOW", lambda: view.on_close() and root.destroy())
        try:
            from bench_app.gui_admin import install_admin_menu
            install_admin_menu(root, db, view, dev=args.dev)
        except ImportError:
            pass
        failed = [c for c in results if not c.ok]
        if failed:
            messagebox.showwarning(TITLE, "This PC is not ready yet:\n\n" +
                                   "\n\n".join("%s: %s" % (c.name, c.fix) for c in failed), parent=root)
        root.mainloop()
        return 0
    finally:
        bench.close()
        db.close()


if __name__ == "__main__":
    sys.exit(main())
