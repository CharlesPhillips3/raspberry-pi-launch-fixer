# Launch Fixer for Raspberry Pi OS

**Version 1.1.0**

Double-clicking an app on the Raspberry Pi desktop keeps asking:

> *This text file seems to be an executable script. What do you want to do with it?*
> **Execute · Execute in Terminal · Open · Cancel**

Launch Fixer makes that prompt go away. It's a small GUI app that finds the desktop shortcuts that will prompt and fixes them in one click. It can also make new shortcuts that open straight away.

![Fix shortcuts tab](screenshots/fix-before.png)

## Why the prompt shows up

On Raspberry Pi OS the desktop is drawn by the PCManFM file manager. PCManFM treats every desktop shortcut (a `.desktop` file) as something it is about to execute, and it asks first unless its **`quick_exec`** setting is on. The execute mark and trust status of the shortcut don't change this.

The catch is that `quick_exec` lives in **two** files, and the second one wins:

1. `~/.config/libfm/libfm.conf`: the file manager's general settings
2. `~/.config/pcmanfm/<profile>/pcmanfm.conf`: the desktop profile's settings (for example `default` or `LXDE-pi`), loaded after the first

If the profile file says `quick_exec=0`, turning it on in `libfm.conf` does nothing. Launch Fixer sets it in both.

PCManFM also has to be **fully** restarted. It reads settings only at startup, and `pcmanfm --desktop-off` doesn't restart the process. A normal shutdown can also save its old in-memory settings back over your change, so Launch Fixer stops it with `SIGKILL` and lets it start fresh.

## Features

**Fix shortcuts**
- Lists every shortcut on `~/Desktop` with its Executable and Trusted state
- ⚠ marks the ones that will prompt; ✓ marks the ones that open directly
- **Fix all** / **Fix selected**: turns on `quick_exec` in `libfm.conf` and in every PCManFM profile, then tidies each shortcut (`chmod -x` and `gio set … metadata::trust true`)
- **Restart desktop**: fully restarts PCManFM so it picks up the changes. It brings the desktop back with the same profile it had before (for example `LXDE-pi`). Any open File Manager windows will close.
- Checkbox for the *"Don't ask before running executable scripts"* setting (`quick_exec`). It's ticked only when every config file has it on.

![After Fix all](screenshots/fix-after.png)

**New shortcut**
- Pick a program or script, then set a name, an optional icon and an optional working folder
- Choose whether it opens in a terminal (for scripts that print output or ask questions)
- Put it on the Desktop, in the applications menu, or both
- The shortcuts it creates are non-executable and trusted
- Python scripts launch as `python3 script.py`, so the script itself doesn't need to be executable

![New shortcut tab](screenshots/new-shortcut.png)

## Updating

The version number is in the bottom-right corner of the window (and the title bar). Click **Check for update** to compare it with the latest version on GitHub. If a newer one exists, Launch Fixer downloads it, checks that it's a valid Python file, keeps a `.bak` copy of your current version, and restarts itself.

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/CharlesPhillips3/raspberry-pi-launch-fixer/main/install.sh | bash
```

Or clone it:

```bash
git clone https://github.com/CharlesPhillips3/raspberry-pi-launch-fixer.git
cd raspberry-pi-launch-fixer && ./install.sh
```

The installer puts the app in `~/.local/bin`, adds **Launch Fixer** to the menu under **Accessories**, and puts a shortcut on your Desktop. If `python3-tk` is missing, it installs it.

The first time you open the Launch Fixer shortcut it may still show the prompt. If it does, click **Execute**, then **Fix all**, then **Restart desktop**.

## Run without installing

```bash
python3 launch-fixer.py
```

## Doing it by hand

```bash
# turn quick_exec on in libfm.conf and in every PCManFM profile
mkdir -p ~/.config/libfm
grep -q '^quick_exec=' ~/.config/libfm/libfm.conf 2>/dev/null \
  && sed -i 's/^quick_exec=.*/quick_exec=1/' ~/.config/libfm/libfm.conf \
  || printf '[config]\nquick_exec=1\n' >> ~/.config/libfm/libfm.conf
sed -i 's/^quick_exec=.*/quick_exec=1/' ~/.config/pcmanfm/*/pcmanfm.conf

# full restart (SIGKILL so it can't save the old setting back)
pkill -KILL -x pcmanfm; sleep 2; pgrep -a pcmanfm || (pcmanfm --desktop &)
```

## Requirements

- Raspberry Pi OS (Bookworm or later), tested on a Raspberry Pi 5
- Python 3 with Tkinter (`python3-tk`)
- `gio` (part of the default desktop install)

## Changelog

- **1.1.0**: Fixes the real cause: `quick_exec` is set in the PCManFM profile config too. Full desktop restart. Version number and **Check for update** button.
- **1.0.0**: First release
