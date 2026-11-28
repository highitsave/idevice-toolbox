# iDevice Toolbox

A cautious Python/Tk desktop interface for separately installed libimobiledevice tools. **Not affiliated with Apple.**

## Read this before trying to repair a phone with memories

A restore can permanently erase all data. Do not restore until you have independently verified a usable backup. If the iPhone is bootlooping, unresponsive, locked, or in recovery/DFU, a backup normally cannot be made; ask a reputable data-recovery specialist about preservation before restoring. The backup/rescue feature does not bypass the passcode or individually extract photos and messages. iCloud content and items not stored locally may not be present. Don't share logs: they contain device identifiers.

## Prerequisites

Python 3.10 or newer with Tkinter, and working `idevice_id`, `ideviceinfo`, `idevicebackup2`, `irecovery` and `idevicerestore` executables on PATH. The executables and necessary USB drivers are **not bundled** in the PyInstaller artifacts. They must be installed separately. USB detection, pairing and restore support depend on compatible versions and OS drivers.

### Linux (Debian/Ubuntu)

```
sudo apt update
sudo apt install python3 python3-tk libimobiledevice-utils libirecovery-utils idevicerestore usbmuxd
python3 downgrade.py
```

Package availability varies by distribution; use your distribution's package manager or compile the official projects if unavailable. Make sure usbmuxd and appropriate USB permissions work. Check each tool with `command -v idevice_id ideviceinfo idevicebackup2 irecovery idevicerestore`.

### macOS

Install Python 3 with Tk support and Homebrew; then:

```
brew install python-tk libimobiledevice libirecovery idevicerestore
python3 downgrade.py
```

Python and Tk package names may vary by Homebrew version; verify with `python3 -m tkinter`. Homebrew can also install a version-specific `python-tk` formula. Ensure the five tools listed above run from Terminal. The app includes common Homebrew binary paths.

### Windows

Install Python 3 from python.org with Tcl/Tk selected and install Apple's official Apple Devices/iTunes USB drivers. Separately install or build compatible Windows versions of [libimobiledevice](https://github.com/libimobiledevice/libimobiledevice), [libirecovery](https://github.com/libimobiledevice/libirecovery) and [idevicerestore](https://github.com/libimobiledevice/idevicerestore) plus their dependencies, then add the folder containing the five executables to PATH. Follow the upstream build instructions and driver requirements. Reopen your terminal and check with `where idevice_id` (and the other tool names). Then:

```
py -3 downgrade.py
```

## Use

Connect via USB; unlock and trust the computer for normal-mode backup and details. Detection starts on launch and polls every few seconds; missing tools, unsupported devices, drivers, cable, or trust issues can prevent detection. Recovery and DFU depend on `irecovery`; in those modes the installed iOS version is unknown. Select the correct device in the selector. The recovery/DFU tab provides button sequences and live status.

Use Backup / rescue to create a new timestamped folder. The log shows command output and exit status. A successful command is not proof that a backup contains every memory; verify it independently and keep encrypted-backup passwords safe.

Restore allows a selected IPSW or latest signed helper. Firmware must match the exact model and still be accepted by Apple. The iPhone 11 picker in Restore and Downgrade gets reported signing status from the third-party ipsw.me API, not directly from Apple. It prefers iOS 26 only if reported signed; status may change. Signed installs download from an Apple HTTPS address, verify the API-provided checksum, recheck signing, and invoke idevicerestore after an explicit erase warning. Even a signed restore can fail or erase data. Unsigned selection is blocked. Search local SHSH2 files by ECID; matching files are **candidates**, not validated blobs. A13 lacks a public nonce exploit for the unsigned futurerestore path. Saved blobs alone never establish that a downgrade will work: nonce, SEP/baseband and other compatibility constraints matter.

Jailbreak output is an offline, non-exhaustive compatibility guide, not a guarantee. TrollStore is not a jailbreak. There is no practical third-party iPhone 11 ROM. Customization through iOS itself or compatible tools such as Nugget is different from installing a ROM; check the tool's actual supported versions and back up first.

## Build

```
python -m pip install -r requirements.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --name iDevice-Toolbox downgrade.py
```

The output is in `dist/`. GitHub Actions builds separate Windows, macOS and Linux artifacts from the Actions tab; executable builds do not bundle device tools or prove hardware functionality. macOS artifacts may be unsigned; system security prompts can apply. Do not run untrusted binaries. This project offers no guarantee of recovery or data preservation.
