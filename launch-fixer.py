#!/usr/bin/env python3
"""Launch Fixer - stop the "Execute File" prompt on Raspberry Pi desktop shortcuts.

- Lists .desktop shortcuts on ~/Desktop and shows which ones will prompt
- Fixes them (removes the execute mark + marks them trusted)
- Toggles libfm's "don't ask on launch" setting (quick_exec)
- Restarts the desktop so changes take effect
- Creates new shortcuts that open with no prompt
"""
import os
import re
import sys
import threading
import urllib.request
import shlex
import stat
import subprocess
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

__version__ = "1.1.1"
REPO = "CharlesPhillips3/raspberry-pi-launch-fixer"
UPDATE_URL = f"https://raw.githubusercontent.com/{REPO}/main/launch-fixer.py"

HOME = Path.home()
DESKTOP = HOME / "Desktop"
LIBFM_CONF = HOME / ".config" / "libfm" / "libfm.conf"
APP_DIRS = [DESKTOP, HOME / ".local" / "share" / "applications"]

BG = "#1e1f22"
PANEL = "#2b2d31"
FG = "#e6e6e6"
MUTED = "#9aa0a6"
ACCENT = "#e8743b"
OK = "#4caf50"
WARN = "#f0b429"


# ---------------------------------------------------------------- helpers
def run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except Exception as e:  # noqa: BLE001
        return 1, "", str(e)


def is_exec(p: Path) -> bool:
    try:
        return bool(p.stat().st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))
    except OSError:
        return False


def is_trusted(p: Path) -> bool:
    code, out, _ = run(["gio", "info", "-a", "metadata::trust", str(p)])
    return code == 0 and "metadata::trust: true" in out


def desktop_name(p: Path) -> str:
    try:
        for line in p.read_text(errors="ignore").splitlines():
            if line.startswith("Name="):
                return line[5:].strip()
    except OSError:
        pass
    return p.stem


def fix_shortcut(p: Path) -> str:
    errors = []
    try:
        mode = p.stat().st_mode
        p.chmod(mode & ~(stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))
    except OSError as e:
        errors.append(f"chmod: {e}")
    code, _, err = run(["gio", "set", str(p), "metadata::trust", "true"])
    if code != 0:
        errors.append(f"trust: {err}")
    return "; ".join(errors)


SYSTEM_DIRS = [Path(d) for d in
               os.environ.get("XDG_CONFIG_DIRS", "/etc/xdg").split(":") if d]


def running_profile():
    args = pcmanfm_desktop_args()
    if "--profile" in args:
        i = args.index("--profile")
        if i + 1 < len(args):
            return args[i + 1]
    for a in args:
        if a.startswith("--profile="):
            return a.split("=", 1)[1]
    return "default"


def profiles():
    """Every PCManFM profile that exists for this user, system-wide, or is running."""
    names = {running_profile()}
    for base in [HOME / ".config"] + SYSTEM_DIRS:
        names.update(p.parent.name for p in (base / "pcmanfm").glob("*/pcmanfm.conf"))
    return sorted(names)


def config_files():
    """The user's libfm.conf plus a user pcmanfm.conf for every profile.

    PCManFM loads libfm.conf (system, then user), then the profile's pcmanfm.conf
    (system, then user), so the last quick_exec line it sees wins. If the user
    has no profile file, the system one in /etc/xdg/pcmanfm/<profile>/ decides,
    so we create a user file for each profile rather than only editing ones
    that already exist.
    """
    return [LIBFM_CONF] + [HOME / ".config" / "pcmanfm" / n / "pcmanfm.conf"
                           for n in profiles()]


def _file_quick_exec(path: Path):
    try:
        m = re.search(r"^\s*quick_exec\s*=\s*(\d)\s*$", path.read_text(), re.M)
    except OSError:
        return None
    return None if not m else m.group(1) == "1"


def _effective(rel: str):
    """Value PCManFM ends up with for one file: user copy, else system copy."""
    v = _file_quick_exec(HOME / ".config" / rel)
    if v is None:
        for d in SYSTEM_DIRS:
            v = _file_quick_exec(d / rel)
            if v is not None:
                break
    return v


def read_quick_exec() -> bool:
    """True only if quick_exec ends up on for every profile."""
    base = _effective("libfm/libfm.conf")
    vals = []
    for n in profiles():
        v = _effective(f"pcmanfm/{n}/pcmanfm.conf")
        vals.append(base if v is None else v)
    return bool(vals) and all(bool(v) for v in vals)


def write_quick_exec(on: bool):
    for path in config_files():
        _write_quick_exec_file(path, on)


def _write_quick_exec_file(path: Path, on: bool):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        lines = path.read_text().splitlines()
    except OSError:
        lines = []
    val = "1" if on else "0"
    out, in_config, seen_config, done = [], False, False, False
    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            if in_config and not done:
                out.append(f"quick_exec={val}")
                done = True
            in_config = s == "[config]"
            seen_config = seen_config or in_config
        elif in_config and re.match(r"quick_exec\s*=", s):
            if not done:
                out.append(f"quick_exec={val}")
                done = True
            continue
        out.append(line)
    if not done:
        if not seen_config:
            out.append("[config]")
        out.append(f"quick_exec={val}")
    path.write_text("\n".join(out) + "\n")


def pcmanfm_desktop_args():
    """Return the args the running desktop pcmanfm was started with."""
    code, out, _ = run(["ps", "-o", "args=", "-C", "pcmanfm"])
    if code == 0:
        for line in out.splitlines():
            if "--desktop" in line:
                parts = shlex.split(line)
                # drop any wrapper before pcmanfm (e.g. lwrespawn)
                for i, part in enumerate(parts):
                    if part.endswith("pcmanfm"):
                        return parts[i:]
    return ["pcmanfm", "--desktop", "--profile", "LXDE-pi"]


def restart_desktop():
    args = pcmanfm_desktop_args()
    # "pcmanfm --desktop-off" only hides the desktop; the same process keeps its
    # cached file info and old settings. Stop the process for a real restart.
    # SIGKILL so it can't save its old in-memory settings over the new ones.
    run(["pkill", "-KILL", "-x", "pcmanfm"])
    # On labwc the desktop is respawned automatically (lwrespawn); wait for it.
    for _ in range(6):
        time.sleep(0.5)
        _, out, _ = run(["ps", "-o", "args=", "-C", "pcmanfm"])
        if "--desktop" in out:
            return
    # Nothing respawned it: start it ourselves with the original arguments.
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def safe_filename(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", name.strip()).strip("-")
    return s or "shortcut"


def parse_version(text: str):
    m = re.search(r'^__version__\s*=\s*["\']([\d.]+)["\']', text, re.M)
    return m.group(1) if m else None


def vtuple(v: str):
    return tuple(int(x) for x in v.split(".") if x.isdigit())


def fetch_latest():
    req = urllib.request.Request(UPDATE_URL, headers={"Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode("utf-8")


# ---------------------------------------------------------------- app
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Launch Fixer v{__version__}")
        self.geometry("760x560")
        self.minsize(640, 440)
        self.configure(bg=BG)
        self._style()

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=10, pady=10)
        self.tab_fix = ttk.Frame(nb, padding=10)
        self.tab_new = ttk.Frame(nb, padding=10)
        nb.add(self.tab_fix, text="  Fix shortcuts  ")
        nb.add(self.tab_new, text="  New shortcut  ")
        self._build_fix()
        self._build_new()

        foot = ttk.Frame(self)
        foot.pack(fill="x", padx=14, pady=(0, 8))
        # pack the right-hand items first so long status text can't hide them
        self.update_btn = ttk.Button(foot, text="Check for update",
                                     command=self.check_update)
        self.update_btn.pack(side="right")
        ttk.Label(foot, text=f"v{__version__}", style="Muted.TLabel").pack(
            side="right", padx=(8, 8))
        self.status = tk.StringVar(value="Ready.")
        ttk.Label(foot, textvariable=self.status, style="Muted.TLabel",
                  wraplength=520).pack(side="left", fill="x", expand=True)
        self.refresh()

    # ---- style
    def _style(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=FG, fieldbackground=PANEL,
                     bordercolor=PANEL, font=("DejaVu Sans", 10))
        st.configure("TFrame", background=BG)
        st.configure("TLabel", background=BG, foreground=FG)
        st.configure("Muted.TLabel", foreground=MUTED)
        st.configure("H.TLabel", font=("DejaVu Sans", 12, "bold"))
        st.configure("TNotebook", background=BG, borderwidth=0)
        st.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(10, 5))
        st.map("TNotebook.Tab", background=[("selected", BG)],
               foreground=[("selected", FG)])
        st.configure("TButton", background=PANEL, foreground=FG, padding=(10, 5),
                     borderwidth=0)
        st.map("TButton", background=[("active", "#3a3d43")])
        st.configure("Accent.TButton", background=ACCENT, foreground="#ffffff")
        st.map("Accent.TButton", background=[("active", "#f08a55")])
        st.configure("TCheckbutton", background=BG, foreground=FG)
        st.map("TCheckbutton", background=[("active", BG)])
        st.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                     foreground=FG, rowheight=26, borderwidth=0)
        st.configure("Treeview.Heading", background="#33363b", foreground=FG,
                     borderwidth=0)
        st.map("Treeview", background=[("selected", "#44474e")])
        st.configure("TEntry", foreground=FG, insertcolor=FG)

    # ---- updates
    def check_update(self):
        self.update_btn.state(["disabled"])
        self.status.set("Checking for updates\u2026")

        def work():
            try:
                text = fetch_latest()
                err = None
            except Exception as e:  # noqa: BLE001
                text, err = None, str(e)
            self.after(0, lambda: self._update_result(text, err))

        threading.Thread(target=work, daemon=True).start()

    def _update_result(self, text, err):
        self.update_btn.state(["!disabled"])
        if err:
            self.status.set("Couldn't check for updates.")
            messagebox.showerror("Update", f"Couldn't reach GitHub:\n{err}")
            return
        latest = parse_version(text or "")
        if not latest:
            self.status.set("Update check failed: no version found.")
            return
        if vtuple(latest) <= vtuple(__version__):
            self.status.set(f"You're up to date (v{__version__}).")
            return
        if not messagebox.askyesno(
                "Update available",
                f"Launch Fixer v{latest} is available (you have v{__version__}).\n\n"
                "Update and restart now?"):
            self.status.set(f"v{latest} is available.")
            return
        try:
            compile(text, "launch-fixer.py", "exec")  # don't install a broken file
            me = Path(os.path.realpath(__file__))
            tmp = me.with_name(me.name + ".new")
            tmp.write_text(text)
            try:
                me.with_name(me.name + ".bak").write_text(me.read_text())
            except OSError:
                pass
            os.replace(tmp, me)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Update failed", str(e))
            return
        self.destroy()
        os.execv(sys.executable, [sys.executable, str(me)])

    # ---- fix tab
    def _build_fix(self):
        f = self.tab_fix
        ttk.Label(f, text="Desktop shortcuts", style="H.TLabel").pack(anchor="w")
        ttk.Label(f, text="Shortcuts marked \u26a0 will show the \u201cExecute File\u201d prompt. "
                          "Fix all turns on the file manager's \u201cdon't ask\u201d setting in every "
                          "config file and tidies each shortcut (no execute mark, trusted).",
                  style="Muted.TLabel", wraplength=700).pack(anchor="w", pady=(2, 8))

        cols = ("name", "file", "exec", "trust", "state")
        self.tree = ttk.Treeview(f, columns=cols, show="headings", selectmode="extended")
        for c, label, w in [("name", "Name", 170), ("file", "File", 220),
                            ("exec", "Executable", 90), ("trust", "Trusted", 80),
                            ("state", "Status", 120)]:
            self.tree.heading(c, text=label)
            self.tree.column(c, width=w, anchor="w")
        self.tree.tag_configure("bad", foreground=WARN)
        self.tree.tag_configure("good", foreground=OK)
        self.tree.pack(fill="both", expand=True)

        row = ttk.Frame(f)
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text="Fix all", style="Accent.TButton",
                   command=self.fix_all).pack(side="left")
        ttk.Button(row, text="Fix selected", command=self.fix_selected).pack(
            side="left", padx=6)
        ttk.Button(row, text="Refresh", command=self.refresh).pack(side="left")
        ttk.Button(row, text="Restart desktop", command=self.do_restart).pack(side="right")

        self.quick = tk.BooleanVar(value=read_quick_exec())
        ttk.Checkbutton(f, text="Don't ask before running executable scripts "
                                "(file manager setting)",
                        variable=self.quick, command=self.toggle_quick).pack(
            anchor="w", pady=(10, 0))

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        files = sorted(DESKTOP.glob("*.desktop")) if DESKTOP.is_dir() else []
        quick = read_quick_exec()
        bad = 0
        for p in files:
            ex, tr = is_exec(p), is_trusted(p)
            # PCManFM asks about every shortcut unless quick_exec is on
            prompts = not quick
            bad += prompts
            self.tree.insert("", "end", iid=str(p), values=(
                desktop_name(p), p.name, "yes" if ex else "no",
                "yes" if tr else "no",
                "⚠ will prompt" if prompts else "✓ opens directly"),
                tags=("bad" if prompts else "good",))
        self.quick.set(read_quick_exec())
        if not files:
            self.status.set(f"No .desktop shortcuts found in {DESKTOP}.")
        else:
            self.status.set(f"{len(files)} shortcuts, {bad} will prompt.")

    def _fix(self, paths):
        errs = []
        try:
            write_quick_exec(True)
        except OSError as e:
            errs.append(f"setting: {e}")
        for p in paths:
            e = fix_shortcut(Path(p))
            if e:
                errs.append(f"{Path(p).name}: {e}")
        self.refresh()
        if errs:
            messagebox.showwarning("Some fixes failed", "\n".join(errs))
        else:
            self.status.set(f"Fixed {len(paths)} shortcut(s). Now click "
                            "Restart desktop so the desktop picks up the change.")

    def fix_all(self):
        self._fix(self.tree.get_children())

    def fix_selected(self):
        sel = self.tree.selection()
        if not sel:
            self.status.set("Select one or more shortcuts first.")
            return
        self._fix(sel)

    def toggle_quick(self):
        try:
            write_quick_exec(self.quick.get())
            self.status.set("Setting saved. Restart desktop to apply.")
        except OSError as e:
            messagebox.showerror("Couldn't save", str(e))
            self.quick.set(read_quick_exec())

    def do_restart(self):
        self.status.set("Restarting desktop…")
        self.update_idletasks()
        restart_desktop()
        self.after(1500, lambda: self.status.set("Desktop restarted."))

    # ---- new shortcut tab
    def _build_new(self):
        f = self.tab_new
        ttk.Label(f, text="Make a shortcut that opens with no prompt",
                  style="H.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        f.columnconfigure(1, weight=1)

        self.n_name = tk.StringVar()
        self.n_cmd = tk.StringVar()
        self.n_icon = tk.StringVar()
        self.n_dir = tk.StringVar()
        self.n_term = tk.BooleanVar(value=False)
        self.n_desk = tk.BooleanVar(value=True)
        self.n_menu = tk.BooleanVar(value=False)

        def row(r, label, var, browse=None):
            ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", pady=6, padx=(0, 10))
            ttk.Entry(f, textvariable=var).grid(row=r, column=1, sticky="ew", pady=6)
            if browse:
                ttk.Button(f, text="Browse…", command=browse).grid(
                    row=r, column=2, padx=(6, 0))

        row(1, "Name", self.n_name)
        row(2, "Program / script", self.n_cmd, self.pick_cmd)
        row(3, "Icon (optional)", self.n_icon, self.pick_icon)
        row(4, "Run in folder (optional)", self.n_dir, self.pick_dir)

        ttk.Checkbutton(f, text="Open in a terminal (for scripts that print output "
                                "or ask questions)", variable=self.n_term).grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(10, 2))
        ttk.Checkbutton(f, text="Put it on the Desktop", variable=self.n_desk).grid(
            row=6, column=0, columnspan=3, sticky="w", pady=2)
        ttk.Checkbutton(f, text="Add it to the applications menu",
                        variable=self.n_menu).grid(
            row=7, column=0, columnspan=3, sticky="w", pady=2)

        ttk.Label(f, text="Tip: a Python script is run as “python3 script.py”, "
                          "so it doesn't need to be executable.",
                  style="Muted.TLabel").grid(row=8, column=0, columnspan=3,
                                             sticky="w", pady=(10, 0))
        ttk.Button(f, text="Create shortcut", style="Accent.TButton",
                   command=self.create).grid(row=9, column=0, columnspan=3,
                                             sticky="w", pady=(14, 0))

    def pick_cmd(self):
        p = filedialog.askopenfilename(initialdir=str(HOME), title="Choose program")
        if p:
            self.n_cmd.set(p)
            if not self.n_name.get():
                self.n_name.set(Path(p).stem.replace("-", " ").replace("_", " ").title())
            if not self.n_dir.get():
                self.n_dir.set(str(Path(p).parent))

    def pick_icon(self):
        p = filedialog.askopenfilename(
            initialdir=str(HOME), title="Choose icon",
            filetypes=[("Images", "*.png *.svg *.xpm *.ico"), ("All files", "*")])
        if p:
            self.n_icon.set(p)

    def pick_dir(self):
        p = filedialog.askdirectory(initialdir=str(HOME))
        if p:
            self.n_dir.set(p)

    def create(self):
        name = self.n_name.get().strip()
        cmd = self.n_cmd.get().strip()
        if not name or not cmd:
            messagebox.showwarning("Missing info", "Name and program are required.")
            return
        if not (self.n_desk.get() or self.n_menu.get()):
            messagebox.showwarning("Nowhere to put it",
                                   "Tick Desktop and/or applications menu.")
            return

        target = Path(cmd).expanduser()
        if target.exists():
            if target.suffix == ".py":
                exec_line = f"python3 {shlex.quote(str(target))}"
            elif target.suffix == ".sh" and not is_exec(target):
                exec_line = f"bash {shlex.quote(str(target))}"
            else:
                exec_line = shlex.quote(str(target))
                if not is_exec(target):
                    try:
                        target.chmod(target.stat().st_mode | stat.S_IXUSR)
                    except OSError:
                        pass
        else:
            exec_line = cmd  # treat as a command, e.g. "chromium --kiosk ..."

        lines = ["[Desktop Entry]", "Type=Application", f"Name={name}",
                 f"Exec={exec_line}",
                 f"Terminal={'true' if self.n_term.get() else 'false'}"]
        if self.n_icon.get().strip():
            lines.append(f"Icon={self.n_icon.get().strip()}")
        if self.n_dir.get().strip():
            lines.append(f"Path={self.n_dir.get().strip()}")
        lines.append("Categories=Utility;")
        content = "\n".join(lines) + "\n"

        made = []
        fname = safe_filename(name) + ".desktop"
        dests = []
        if self.n_desk.get():
            dests.append(DESKTOP)
        if self.n_menu.get():
            dests.append(HOME / ".local" / "share" / "applications")
        for d in dests:
            try:
                d.mkdir(parents=True, exist_ok=True)
                p = d / fname
                if p.exists() and not messagebox.askyesno(
                        "Replace?", f"{p} already exists. Replace it?"):
                    continue
                p.write_text(content)
                p.chmod(0o644)
                run(["gio", "set", str(p), "metadata::trust", "true"])
                made.append(str(p))
            except OSError as e:
                messagebox.showerror("Couldn't create", f"{d}: {e}")
        if made:
            self.status.set("Created " + ", ".join(made))
            self.refresh()


if __name__ == "__main__":
    App().mainloop()
