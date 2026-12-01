# Launch Fixer

Double-clicking an app on the Raspberry Pi desktop keeps asking:

> *This text file seems to be an executable script. What do you want to do with it?*
> **Execute · Execute in Terminal · Open · Cancel**

Launch Fixer makes that prompt go away. It's a small GUI app that finds the desktop shortcuts that will prompt and fixes them in one click. It can also make new shortcuts that open straight away.

![Fix shortcuts tab](screenshots/fix-before.png)

## Why the prompt shows up

On Raspberry Pi OS the desktop is drawn by the PCManFM file manager. When a desktop shortcut (a `.desktop` file) is marked **executable** and isn't **trusted**, PCManFM treats it like a script and asks what to do. The file manager setting *"Don't ask options on launch executable file"* covers scripts, but not these shortcuts.

The fix is to remove the execute mark from the shortcut and mark it trusted. A `.desktop` launcher doesn't need to be executable to start its app.

**PCManFM has to be fully restarted afterward.** The running desktop caches file info and reads its settings only at startup, and `pcmanfm --desktop-off` doesn't restart the process. Launch Fixer's **Restart desktop** button stops the process so it starts fresh.

## Features

**Fix shortcuts**
- Lists every shortcut on `~/Desktop` with its Executable and Trusted state
- ⚠ marks the ones that will prompt; ✓ marks the ones that open directly
- **Fix all** / **Fix selected**: runs `chmod -x` and `gio set … metadata::trust true` on each shortcut
- **Restart desktop**: fully restarts PCManFM so it picks up the changes. It brings the desktop back with the same profile it had before (for example `LXDE-pi`). Any open File Manager windows will close.
- Checkbox for the file manager's *"Don't ask before running executable scripts"* setting (`quick_exec` in `~/.config/libfm/libfm.conf`)

![After Fix all](screenshots/fix-after.png)

**New shortcut**
- Pick a program or script, then set a name, an optional icon and an optional working folder
- Choose whether it opens in a terminal (for scripts that print output or ask questions)
- Put it on the Desktop, in the applications menu, or both
- The shortcuts it creates are already non-executable and trusted, so they never prompt
- Python scripts launch as `python3 script.py`, so the script itself doesn't need to be executable

![New shortcut tab](screenshots/new-shortcut.png)

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/CharlesPhillips3/launch-fixer/main/install.sh | bash
```

Or clone it:

```bash
git clone https://github.com/CharlesPhillips3/launch-fixer.git
cd launch-fixer && ./install.sh
```

The installer puts the app in `~/.local/bin`, adds **Launch Fixer** to the menu under **Accessories**, and puts a shortcut on your Desktop. If `python3-tk` is missing, it installs it.

The first time you open the Launch Fixer shortcut it may still show the prompt. If it does, click **Execute**, then **Fix all**.

## Run without installing

```bash
python3 launch-fixer.py
```

## Doing it by hand

```bash
chmod -x ~/Desktop/*.desktop
for f in ~/Desktop/*.desktop; do gio set "$f" metadata::trust true; done
pkill -x pcmanfm; sleep 2; pgrep -a pcmanfm || (pcmanfm --desktop --profile LXDE-pi &)
```

## Requirements

- Raspberry Pi OS (Bookworm or later), tested on a Raspberry Pi 5
- Python 3 with Tkinter (`python3-tk`)
- `gio` (part of the default desktop install)
