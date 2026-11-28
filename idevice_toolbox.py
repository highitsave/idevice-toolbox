#!/usr/bin/env python3
"""iDevice Toolbox: a cautious GUI around separately installed Apple-device tools."""
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

# Finder-launched apps often lack Homebrew in PATH.
if sys.platform == 'darwin':
    os.environ['PATH'] = os.environ.get('PATH', '') + ':/opt/homebrew/bin:/usr/local/bin'

CHIPS = {
    'iPhone10,1': 'A11', 'iPhone10,2': 'A11', 'iPhone10,3': 'A11',
    'iPhone10,4': 'A11', 'iPhone10,5': 'A11', 'iPhone10,6': 'A11',
    'iPhone11,2': 'A12', 'iPhone11,4': 'A12', 'iPhone11,6': 'A12',
    'iPhone11,8': 'A12', 'iPhone12,1': 'A13', 'iPhone12,3': 'A13',
    'iPhone12,5': 'A13', 'iPhone12,8': 'A13', 'iPhone13,1': 'A14',
    'iPhone13,2': 'A14', 'iPhone13,3': 'A14', 'iPhone13,4': 'A14',
    'iPhone14,2': 'A15', 'iPhone14,3': 'A15', 'iPhone14,4': 'A15',
    'iPhone14,5': 'A15', 'iPhone14,6': 'A15', 'iPhone14,7': 'A15',
    'iPhone14,8': 'A15', 'iPhone15,2': 'A16', 'iPhone15,3': 'A16',
    'iPhone15,4': 'A16', 'iPhone15,5': 'A16',
}
NAMES = {'iPhone12,1': 'iPhone 11', 'iPhone12,3': 'iPhone 11 Pro',
         'iPhone12,5': 'iPhone 11 Pro Max'}


def kv(text):
    result = {}
    for line in text.splitlines():
        if ':' in line:
            k, v = line.split(':', 1)
            result[k.strip()] = v.strip()
    return result


def jailbreak_info(device):
    product, version = device.get('product', ''), device.get('version', '')
    chip = CHIPS.get(product, 'Unknown')
    lines = [f'Model: {product or "unknown"}; chip: {chip}; iOS: {version or "unknown"}',
             'This is an offline, non-exhaustive guide, not a guarantee. Check the current official project compatibility and instructions before proceeding.']
    match = re.match(r'^(\d+)\.(\d+)(?:\.(\d+))?$', version)
    if chip in ('A12', 'A13', 'A14') and match:
        v = tuple(int(x or 0) for x in match.groups())
        if (15, 0, 0) <= v <= (16, 5, 1):
            lines.append('Dopamine 2 lists this chip and iOS range as supported; verify your exact build and prerequisites at the official project. Not tested here.')
        else:
            lines.append('No matching jailbreak is established by this app for this model/version. This is not proof none exists.')
    elif chip == 'A11':
        lines.append('A11 hardware is in the checkm8 family; OS and device restrictions apply. Check official checkra1n/palera1n compatibility.')
    else:
        lines.append('Compatibility unknown; this app does not assert a jailbreak exists for this device.')
    lines.append('\nReference: checkra1n and palera1n target checkm8-era hardware (A11 and older), NOT iPhone 11/A13. Dopamine 2 has limited device/version support through iOS 16.x. TrollStore is a persistent app installer, not a jailbreak; its exploit covers certain versions up to iOS 17.0, but installation methods vary. No iOS 26 or 27 jailbreak is verified by this app; status can change.')
    return '\n'.join(lines)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('iDevice Toolbox')
        self.geometry('950x780')
        self.minsize(700, 580)
        self.events = queue.Queue()
        self.devices = []
        self.busy = False
        top = ttk.Frame(self, padding=8)
        top.pack(fill='x')
        ttk.Label(top, text='Connected device:').pack(side='left')
        self.choice = ttk.Combobox(top, state='readonly', width=65)
        self.choice.pack(side='left', padx=8, fill='x', expand=True)
        self.choice.bind('<<ComboboxSelected>>', lambda _e: self.update_status())
        ttk.Button(top, text='Refresh / live check', command=self.refresh).pack(side='left')
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill='both', expand=True, padx=8)
        self.info = self.tab('Device')
        self.guide = self.tab('Recovery / DFU')
        self.back = self.tab('Backup / rescue')
        self.restore = self.tab('Restore')
        self.jb = self.tab('Jailbreak status')
        self.rom = self.tab('Custom ROM')
        self.device_text = self.label(self.info, 'Press Refresh. Unlock and trust this computer for full normal-mode details. Recovery and DFU devices cannot reveal their installed iOS through these tools.')
        self.label(self.guide, 'iPhone 11 recovery mode (connect by USB first):\n1. Briefly press and release Volume Up.\n2. Briefly press and release Volume Down.\n3. Hold the Side button through the Apple logo until the cable/computer recovery screen appears.\n\niPhone 11 DFU (advanced; timing is tricky):\n1. Connect by USB. Press and release Volume Up, then Volume Down.\n2. Hold Side until the screen turns black.\n3. Hold Side and Volume Down together for 5 seconds.\n4. Release Side; keep holding Volume Down for about 10 seconds. The screen should stay black. If the Apple logo or recovery screen appears, retry.\n\nPress Live check to query the connected device. A black screen alone is not confirmation; a dead phone can also have a black screen. This does not restore or erase the phone.')
        ttk.Button(self.guide, text='Live check now', command=self.refresh).pack(anchor='w', pady=8)
        self.label(self.back, 'MEMORIES FIRST: do not restore until you have an independently verified backup. A backup requires a working normal-mode iPhone, unlocked and trusted. An iPhone stuck in recovery/DFU, or one that cannot power on, cannot be backed up with this tool. Consult a reputable data-recovery specialist before any erase.\n\nBoth buttons create a NEW timestamped backup folder. The rescue button performs the same full backup and shows its location; it does not extract individual photos/messages or bypass a passcode. Backups may be encrypted or incomplete; iCloud and photos not stored locally may not be included. Keep the backup and its password safe, and verify it independently.')
        row = ttk.Frame(self.back); row.pack(anchor='w', pady=8)
        ttk.Button(row, text='Full backup…', command=lambda: self.backup(False)).pack(side='left', padx=4)
        ttk.Button(row, text='Rescue photos / messages…', command=lambda: self.backup(True)).pack(side='left', padx=4)
        self.label(self.restore, 'DANGER: Firmware restore can ERASE your iPhone and its memories. Update/restore may fail or require an erase; data preservation is NOT guaranteed. Back up and verify first. Apple signing, compatible firmware, a stable cable and sufficient battery are required. The latest helper asks idevicerestore to download the latest signed firmware; it may still fail.\n\nNever continue if irreplaceable data is not safely backed up. This app cannot bypass a passcode, Activation Lock, or Apple signing.')
        row = ttk.Frame(self.restore); row.pack(anchor='w', pady=8)
        ttk.Button(row, text='Select IPSW and restore…', command=lambda: self.do_restore(False)).pack(side='left', padx=4)
        ttk.Button(row, text='Restore latest signed iOS…', command=lambda: self.do_restore(True)).pack(side='left', padx=4)
        self.jb_text = self.label(self.jb, 'Refresh and select a normal-mode device to check model and iOS.')
        self.label(self.rom, 'There is no general custom-ROM or third-party OS installation path for an iPhone 11 or 17e. Apple locks the boot chain. Experimental boot exploits exist on a few older models; they are not a practical iPhone 11 ROM.\n\nDowngrades require firmware Apple will accept and are generally blocked when Apple stops signing; saved blobs alone are not a guarantee on modern devices.\n\nReal alternatives: use iOS wallpapers, widgets, icons and Focus customization. Nugget can alter certain settings on some iOS versions, but support and risks vary by exact device/build; check its official compatibility and back up first. This toolbox does not install a ROM or Nugget.')
        ttk.Label(self, text='Tool output (may include device identifiers; keep it private):').pack(anchor='w', padx=8)
        self.log = ScrolledText(self, height=12, state='disabled', wrap='word')
        self.log.pack(fill='both', expand=True, padx=8, pady=(0, 8))
        self.after(100, self.poll)
        self.after(300, self.refresh)

    def tab(self, name):
        frame = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(frame, text=name)
        return frame

    def label(self, parent, text):
        widget = ttk.Label(parent, text=text, wraplength=860, justify='left')
        widget.pack(anchor='w', fill='x')
        return widget

    def emit(self, text):
        self.events.put(('log', str(text)))

    def poll(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == 'log':
                self.log.configure(state='normal')
                self.log.insert('end', value + '\n')
                self.log.see('end')
                self.log.configure(state='disabled')
            elif kind == 'devices':
                self.devices = value
                labels = [d['label'] for d in value]
                self.choice['values'] = labels
                if labels:
                    self.choice.current(0)
                else:
                    self.choice.set('No devices detected')
                self.update_status()
            elif kind == 'done':
                self.busy = False
                if value:
                    messagebox.showinfo('iDevice Toolbox', value, parent=self)
        self.after(100, self.poll)

    def selected(self):
        i = self.choice.current()
        return self.devices[i] if 0 <= i < len(self.devices) else None

    def update_status(self):
        d = self.selected()
        if not d:
            self.device_text.configure(text='No device detected. Check USB connection, power, drivers and trust. Missing tools are reported in the log. Recovery/DFU detection requires irecovery.')
            self.jb_text.configure(text='No device selected; jailbreak compatibility cannot be determined.')
            return
        self.device_text.configure(text=f"{d['label']}\nModel identifier: {d.get('product') or 'unknown'}\niOS: {d.get('version') or 'unknown'}\nChip: {CHIPS.get(d.get('product', ''), 'unknown')}\nMode: {d['mode']}")
        self.jb_text.configure(text=jailbreak_info(d))

    def start(self, job):
        if self.busy:
            messagebox.showwarning('Busy', 'Wait for the current operation to finish.', parent=self)
            return False
        self.busy = True
        def run():
            result = None
            try:
                result = job()
            except Exception as exc:
                self.emit('ERROR: ' + str(exc))
                result = 'Operation failed. See the log.'
            finally:
                self.events.put(('done', result))
        threading.Thread(target=run, daemon=True).start()
        return True

    def command(self, args, timeout=None):
        executable = shutil.which(args[0])
        if not executable:
            self.emit(f'MISSING: {args[0]}. Install the relevant libimobiledevice / libirecovery / idevicerestore tool and put it on PATH. See README.')
            return 127, ''
        self.emit('$ ' + subprocess.list2cmdline(args))
        try:
            completed = subprocess.run([executable, *args[1:]], stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True, errors='replace', timeout=timeout)
            output = completed.stdout or ''
            if output:
                self.emit(output.rstrip())
            self.emit(f'Exit code: {completed.returncode}')
            return completed.returncode, output
        except subprocess.TimeoutExpired:
            self.emit('Command timed out. Check the connection and try again.')
            return 124, ''

    def stream(self, args):
        executable = shutil.which(args[0])
        if not executable:
            self.emit(f'MISSING: {args[0]}. Install it and add it to PATH; see README.')
            return 127
        self.emit('$ ' + subprocess.list2cmdline(args))
        p = subprocess.Popen([executable, *args[1:]], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, errors='replace', bufsize=1)
        for line in p.stdout:
            self.emit(line.rstrip())
        code = p.wait()
        self.emit(f'Exit code: {code}')
        return code

    def refresh(self):
        def work():
            found = []
            code, ids = self.command(['idevice_id', '-l'], timeout=20)
            if code == 0:
                for udid in ids.splitlines():
                    udid = udid.strip()
                    if not re.fullmatch(r'[0-9A-Fa-f-]{8,}', udid):
                        continue
                    rc, text = self.command(['ideviceinfo', '-u', udid], timeout=30)
                    info = kv(text) if rc == 0 else {}
                    product = info.get('ProductType', '')
                    ver = info.get('ProductVersion', '')
                    found.append({'mode': 'normal', 'udid': udid, 'product': product,
                                  'version': ver, 'label': f"{NAMES.get(product, product or 'iPhone / Apple device')} | iOS {ver or 'unknown'} | normal | {udid}"})
            rc, text = self.command(['irecovery', '-q'], timeout=20)
            if rc == 0:
                info = kv(text)
                mode = info.get('MODE', '').strip().lower()
                if mode in ('recovery', 'dfu'):
                    product = info.get('PRODUCT', '')
                    ecid = info.get('ECID', '')
                    found.append({'mode': mode, 'ecid': ecid, 'product': product, 'version': '',
                                  'label': f"{NAMES.get(product, product or 'Apple device')} | iOS unknown | {mode.upper()} | ECID {ecid or 'unknown'}"})
                else:
                    self.emit('irecovery did not report Recovery or DFU; mode is not confirmed.')
            self.events.put(('devices', found))
        self.start(work)

    def backup(self, rescue):
        d = self.selected()
        if not d or d['mode'] != 'normal' or not d.get('udid'):
            messagebox.showwarning('Normal mode required', 'Select an unlocked, trusted device in normal mode first.', parent=self)
            return
        base = filedialog.askdirectory(title='Choose a parent folder for a new backup')
        if not base:
            return
        folder = Path(base) / ('iDevice-backup-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        if not messagebox.askyesno('Start backup?', f'Create a new backup at:\n{folder}\n\nThe phone must stay connected, unlocked and trusted. No data will be erased by this backup operation. Continue?', parent=self):
            return
        def work():
            folder.mkdir(parents=True, exist_ok=False)
            code = self.stream(['idevicebackup2', '-u', d['udid'], 'backup', str(folder)])
            if code == 0:
                return f'Backup command completed. Folder: {folder}\nVerify the backup independently. Photos/messages are not individually extracted.'
            return f'Backup failed or was incomplete (exit {code}). Partial files may remain at {folder}. See the log.'
        self.start(work)

    def do_restore(self, latest):
        d = self.selected()
        if not d:
            messagebox.showwarning('Select device', 'Refresh and select the device to restore.', parent=self)
            return
        if d['mode'] == 'normal' and d.get('udid'):
            target = ['-u', d['udid']]
        elif d.get('ecid') and re.fullmatch(r'(?:0x)?[0-9a-fA-F]+', d['ecid']):
            target = ['-i', d['ecid']]
        else:
            messagebox.showerror('Device identifier needed', 'Cannot safely target this device. Refresh and verify its ECID.', parent=self)
            return
        path = None if latest else filedialog.askopenfilename(title='Choose compatible IPSW', filetypes=[('IPSW firmware', '*.ipsw')])
        if not latest and not path:
            return
        selection = 'latest signed firmware' if latest else path
        warning = f"Selected: {d['label']}\nFirmware: {selection}\n\nA firmware restore can permanently ERASE ALL DATA. There is no guarantee your memories will survive. Have you independently verified a backup and do you want to proceed?"
        if not messagebox.askyesno('DANGER: possible data loss', warning, icon='warning', parent=self):
            return
        args = ['idevicerestore', *target] + (['-l'] if latest else [path])
        def work():
            code = self.stream(args)
            return 'Restore command finished successfully; check the device.' if code == 0 else f'Restore failed or was interrupted (exit {code}). See the log; do not assume the device is repaired.'
        self.start(work)


if __name__ == '__main__':
    App().mainloop()
