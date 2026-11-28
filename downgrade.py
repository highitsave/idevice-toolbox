"""Launcher and firmware picker for iDevice Toolbox."""
import hashlib
import json
import os
import plistlib
import queue
import re
import shutil
import subprocess
import threading
import urllib.parse
import urllib.request
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import tkinter as tk
from idevice_toolbox import App, CHIPS, NAMES, kv

API = 'https://api.ipsw.me/v4/device/iPhone12,1?type=ipsw'


def firmware_list():
    request = urllib.request.Request(API, headers={'User-Agent': 'iDevice-Toolbox/1.0'})
    with urllib.request.urlopen(request, timeout=25) as response:
        data = json.load(response)
    if data.get('identifier') != 'iPhone12,1':
        raise ValueError('Unexpected device identifier in signing response')
    return data['firmwares']


def ecid_number(value):
    value = str(value or '').strip()
    try:
        return int(value, 16 if value.lower().startswith('0x') or re.search('[a-f]', value, re.I) else 10)
    except ValueError:
        return None


def file_mentions_ecid(path, ecid):
    n = ecid_number(ecid)
    if n is None:
        return False
    # Filename matching identifies candidates only, not validity.
    name = path.name.lower()
    hexid = format(n, 'x')
    if str(n) in name or (len(hexid) >= 6 and hexid in name):
        return True
    try:
        if path.stat().st_size > 4_000_000:
            return False
        obj = plistlib.loads(path.read_bytes())
        def walk(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    if 'ecid' in str(k).lower() and ecid_number(v) == n:
                        return True
                    if walk(v):
                        return True
            elif isinstance(x, list):
                return any(walk(v) for v in x)
            return False
        return walk(obj)
    except (OSError, ValueError, plistlib.InvalidFileException, TypeError):
        return False


class Toolbox(App):
    def __init__(self):
        self.detecting = False
        self.last_signature = None
        self.warned_tools = False
        self.firmwares = []
        self.pickers = []
        super().__init__()
        self.banner = tk.Label(self, text='Checking devices…', bg='#777777', fg='white', font=('Arial', 15, 'bold'), pady=8)
        self.banner.pack(before=self.tabs, fill='x', padx=8, pady=4)
        self.downgrade = self.tab('Downgrade')
        self.label(self.downgrade, 'iPhone 11 (A13) firmware picker. Green = reported signed; grey = unsigned. Signing can change at any time. The status comes from ipsw.me, not directly from Apple; Apple makes the final decision. iOS 26 is preferred only if it is actually reported signed.\n\nUnsigned versions normally cannot be installed. Saved SHSH2 blobs and a compatible nonce are necessary but not sufficient: modern SEP/baseband and restore compatibility also matter. There is no publicly available A13 nonce exploit for this path, so blobs alone do not enable an iPhone 11 downgrade. Error 3194 or another signing error may occur.\n\nFor a bootlooping iPhone 11, the usual software repair is the latest signed iOS via Restore, NOT a downgrade. Restore may erase irreplaceable memories; get data-recovery advice first.')
        self.add_picker(self.downgrade)
        row = ttk.Frame(self.downgrade); row.pack(anchor='w', pady=4)
        ttk.Button(row, text='Check default blob folders', command=lambda: self.blobs(None)).pack(side='left')
        ttk.Button(row, text='Choose blob folder…', command=self.choose_blobs).pack(side='left', padx=5)
        self.label(self.downgrade, 'Searches ~/.shsh2, ~/blobs and ~/blobsaver, or a selected local TSS Saver/blobsaver backup folder. Only ECID-matching candidates are listed; this cannot validate their signatures, build, nonce, SEP or compatibility.')
        ttk.Separator(self.restore).pack(fill='x', pady=5)
        self.label(self.restore, 'iPhone 11 version picker (live status; iOS 26 preferred if signed):')
        self.add_picker(self.restore)
        self.after(500, self.load_firmware)

    def add_picker(self, parent):
        frame = ttk.Frame(parent); frame.pack(fill='x', pady=5)
        tree = ttk.Treeview(frame, columns=('version', 'build', 'status'), show='headings', height=4, selectmode='browse')
        for col, width in [('version', 120), ('build', 120), ('status', 220)]:
            tree.heading(col, text=col.title()); tree.column(col, width=width)
        tree.tag_configure('signed', foreground='#16822e')
        tree.tag_configure('unsigned', foreground='#888888')
        tree.pack(side='left', fill='x', expand=True)
        scroll = ttk.Scrollbar(frame, orient='vertical', command=tree.yview)
        tree.configure(yscrollcommand=scroll.set); scroll.pack(side='left', fill='y')
        buttons = ttk.Frame(frame); buttons.pack(side='left', padx=6)
        ttk.Button(buttons, text='Refresh signing', command=self.load_firmware).pack(fill='x')
        ttk.Button(buttons, text='Download & restore selected…', command=lambda: self.install(tree)).pack(fill='x', pady=3)
        tree.bind('<<TreeviewSelect>>', lambda e: self.selection_note(tree))
        self.pickers.append(tree)

    def selection_note(self, tree):
        selected = tree.selection()
        if selected and not self.firmwares[int(selected[0])].get('signed'):
            self.emit('Unsigned: Apple is not signing this version. Install will fail with error 3194 or another signing error. SHSH2 blobs and a compatible nonce are required but not sufficient; no public A13 nonce exploit exists for this restore path.')

    def load_firmware(self):
        def worker():
            try:
                data = firmware_list()
                self.events.put(('firmware', data))
            except Exception as exc:
                self.events.put(('firmware_error', str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def show_firmware(self, data):
        # Prefer 26 only if the live service confirms it is signed.
        self.firmwares = sorted(data, key=lambda x: (not (x.get('signed') and str(x.get('version', '')).startswith('26.')), not bool(x.get('signed'))))
        for tree in self.pickers:
            tree.delete(*tree.get_children())
            for i, f in enumerate(self.firmwares):
                signed = f.get('signed') is True
                tree.insert('', 'end', iid=str(i), values=(f.get('version', '?'), f.get('buildid', '?'), '● SIGNED' if signed else '● unsigned — Apple signing closed'), tags=('signed' if signed else 'unsigned',))
            if self.firmwares and self.firmwares[0].get('signed') is True:
                tree.selection_set('0')
        self.emit('Firmware list refreshed from ipsw.me. Signing is time-sensitive; verify before restore.')

    def refresh(self):
        if self.detecting:
            return
        self.detecting = True
        def query(args):
            exe = shutil.which(args[0])
            if not exe:
                return None, ''
            try:
                p = subprocess.run([exe, *args[1:]], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors='replace', timeout=8)
                return p.returncode, p.stdout
            except (OSError, subprocess.TimeoutExpired):
                return -1, ''
        def worker():
            devices = []
            missing = [x for x in ('idevice_id', 'ideviceinfo', 'irecovery') if not shutil.which(x)]
            rc, ids = query(['idevice_id', '-l'])
            if rc == 0:
                for uid in ids.splitlines():
                    uid = uid.strip()
                    if not re.fullmatch(r'[0-9a-fA-F-]{8,}', uid):
                        continue
                    status, output = query(['ideviceinfo', '-u', uid])
                    info = kv(output) if status == 0 else {}
                    prod, ver = info.get('ProductType', ''), info.get('ProductVersion', '')
                    devices.append({'mode':'normal', 'udid':uid, 'ecid':info.get('UniqueChipID', ''), 'product':prod, 'version':ver, 'label':f"{NAMES.get(prod, prod or 'Apple device')} | iOS {ver or 'unknown'} | normal | {uid}"})
            rc, output = query(['irecovery', '-q'])
            if rc == 0:
                info = kv(output); mode = info.get('MODE', '').lower().strip()
                if mode in ('recovery', 'dfu'):
                    prod, ecid = info.get('PRODUCT', ''), info.get('ECID', '')
                    devices.append({'mode':mode, 'ecid':ecid, 'product':prod, 'version':'', 'label':f"{NAMES.get(prod, prod or 'Apple device')} | iOS unknown | {mode.upper()} | ECID {ecid or 'unknown'}"})
            self.events.put(('detected', (devices, missing)))
        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == 'log':
                    self.log.configure(state='normal'); self.log.insert('end', value+'\n'); self.log.see('end'); self.log.configure(state='disabled')
                elif kind == 'detected':
                    self.detecting = False
                    devices, missing = value
                    if missing and not self.warned_tools:
                        self.warned_tools = True
                        self.emit('Missing device tools: ' + ', '.join(missing) + '. Install them and put them on PATH; see README. A missing tool can prevent detection.')
                    old = self.selected()
                    oldid = (old or {}).get('udid') or (old or {}).get('ecid')
                    self.devices = devices
                    self.choice['values'] = [d['label'] for d in devices]
                    if devices:
                        index = next((i for i, d in enumerate(devices) if oldid and oldid in (d.get('udid'), d.get('ecid'))), 0)
                        self.choice.current(index)
                    else:
                        self.choice.set('No devices detected')
                    self.update_status()
                    signature = tuple(d['label'] for d in devices)
                    if signature != self.last_signature:
                        self.emit('Device detection: ' + ('; '.join(signature) if signature else 'No device detected'))
                        self.last_signature = signature
                elif kind == 'firmware':
                    self.show_firmware(value)
                elif kind == 'firmware_error':
                    for tree in self.pickers:
                        tree.delete(*tree.get_children())
                    self.firmwares = []
                    self.emit('Signing status unavailable: ' + value + '. No version is assumed signed.')
                elif kind == 'done':
                    self.busy = False
                    if value: messagebox.showinfo('iDevice Toolbox', value, parent=self)
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def update_status(self):
        super().update_status()
        d = self.selected()
        mode = d.get('mode') if d else None
        text, color = {'normal':('Normal', '#16822e'), 'recovery':('Recovery mode', '#d5a800'), 'dfu':('DFU mode', '#2563b5'), None:('No device detected', '#bd2525')}.get(mode, ('Mode unknown', '#777777'))
        self.banner.configure(text=text + (' — ' + d['label'] if d else ''), bg=color, fg='black' if mode == 'recovery' else 'white')

    def choose_blobs(self):
        folder = filedialog.askdirectory(title='Select your local blob folder')
        if folder: self.blobs(folder)

    def blobs(self, folder):
        d = self.selected()
        if not d or ecid_number(d.get('ecid')) is None:
            messagebox.showwarning('ECID unavailable', 'Connect and select a device whose ECID can be read. A trusted normal-mode connection or recovery mode may expose it.', parent=self); return
        ecid = d['ecid']
        paths = [Path(folder)] if folder else [Path.home()/'.shsh2', Path.home()/'blobs', Path.home()/'blobsaver']
        def work():
            matches = []
            for root in paths:
                self.emit('Searching: ' + str(root))
                if root.is_dir():
                    for path in root.rglob('*.shsh2'):
                        if path.is_file() and file_mentions_ecid(path, ecid): matches.append(str(path))
            self.emit('ECID-matching blob candidates (NOT validated):\n' + ('\n'.join(matches) if matches else 'None found in searched folders.'))
            return f'Found {len(matches)} candidate blob(s). See log. Matching names/ECIDs do not prove validity or enable an A13 downgrade.'
        self.start(work)

    def install(self, tree):
        selection = tree.selection()
        if not selection:
            messagebox.showwarning('Choose a version', 'Select a version first.', parent=self); return
        f = self.firmwares[int(selection[0])]
        if f.get('signed') is not True:
            messagebox.showwarning('Unsigned — cannot install', 'Not signed: install will fail with error 3194 or another signing error. Blobs plus a compatible nonce are necessary but not sufficient, and there is no public A13 nonce exploit for this restore path.', parent=self); return
        d = self.selected()
        if not d or d.get('product') != 'iPhone12,1':
            messagebox.showerror('iPhone 11 required', 'Select the detected iPhone 11 (iPhone12,1). If its model is unknown, do not guess.', parent=self); return
        uid, ecid = d.get('udid'), d.get('ecid')
        if uid and d['mode'] == 'normal': target = ['-u', uid]
        elif ecid_number(ecid) is not None: target = ['-i', str(ecid)]
        else:
            messagebox.showerror('Device identifier needed', 'Cannot safely target the selected device.', parent=self); return
        url = f.get('url', '')
        host = (urllib.parse.urlparse(url).hostname or '').lower()
        if not url.startswith('https://') or not (host == 'apple.com' or host.endswith('.apple.com')):
            messagebox.showerror('Untrusted firmware URL', 'The signing service did not return an Apple HTTPS firmware URL.', parent=self); return
        digest = f.get('sha256sum') or f.get('sha1sum')
        if not digest:
            messagebox.showerror('No checksum', 'No firmware checksum was supplied; download and restore aborted.', parent=self); return
        path = filedialog.asksaveasfilename(title='Save Apple IPSW', defaultextension='.ipsw', initialfile=Path(urllib.parse.urlparse(url).path).name, filetypes=[('IPSW', '*.ipsw')])
        if not path: return
        if os.path.exists(path):
            messagebox.showerror('File exists', 'Choose a new filename to avoid overwriting a file.', parent=self); return
        if not messagebox.askyesno('DANGER: possible data loss', f"{d['label']}\niOS {f.get('version')} build {f.get('buildid')}\n\nDownload and restore? This may permanently erase ALL memories. Verify a backup first; signing can change and recovery is not guaranteed.", icon='warning', parent=self): return
        def work():
            current = firmware_list()
            if not any(x.get('buildid') == f.get('buildid') and x.get('signed') is True for x in current):
                return 'This build is no longer reported signed. No download or restore was attempted.'
            temp = path + '.part'
            if os.path.exists(temp): return 'Partial file already exists. Choose another filename.'
            algo = 'sha256' if f.get('sha256sum') else 'sha1'
            h = hashlib.new(algo)
            try:
                self.emit('Downloading firmware from Apple: ' + url)
                with urllib.request.urlopen(url, timeout=60) as response, open(temp, 'xb') as output:
                    while True:
                        chunk = response.read(1024*1024)
                        if not chunk: break
                        output.write(chunk); h.update(chunk)
                if h.hexdigest().lower() != str(digest).lower():
                    return 'Checksum mismatch. Restore aborted; partial download retained as ' + temp
                os.rename(temp, path)
                self.emit('Firmware checksum verified: ' + path)
                current = firmware_list()
                if not any(x.get('buildid') == f.get('buildid') and x.get('signed') is True for x in current):
                    return 'Signing changed after download. Restore aborted; file saved at ' + path
                code = self.stream(['idevicerestore', *target, path])
                return 'Restore command completed; check the device.' if code == 0 else f'Restore failed (exit {code}). See log. Do not assume the device was repaired.'
            except Exception as exc:
                self.emit('Download/restore error: ' + str(exc))
                return 'Download or restore failed. See the log; partial files may remain.'
        self.start(work)

    def run_polling(self):
        self.refresh()
        self.after(3000, self.run_polling)


if __name__ == '__main__':
    app = Toolbox()
    app.after(3000, app.run_polling)
    app.mainloop()
