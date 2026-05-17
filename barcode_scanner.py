#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BARCODE SCANNER OPTIMIZED - Hemat memory & efisien
Fitur:
- Penomoran session tidak lompat
- SN duplikat tidak menambah counter
- Log file dengan timestamp (scan_results_YYYYMMDD.csv)
- Cache terbatas untuk prevent memory leak
"""

import csv
import os
import sys
import time
import subprocess
import json
import shutil
import threading
import gc
from datetime import datetime
from collections import OrderedDict

# ==================== KONFIGURASI ====================
CONFIG_FILE = "/data/data/com.termux/files/home/.barcode_scanner_config.json"
LOG_FOLDER = "/sdcard/Download"
BACKUP_FOLDER = "/sdcard/Download/backup"
DEFAULT_START_PATH = "/sdcard"

# Cache untuk master list (fixed size)
MASTER_CACHE = {
    "filepath": "",
    "data": set(),
    "count": 0,
    "loaded_at": None
}

# Cache untuk scanned SN (mencegah duplikasi)
SCANNED_CACHE = set()
SCANNED_CACHE_MAX_SIZE = 5000  # Limit cache size

# Global session counter
session_counter = 0
session_counter_updated = False

# ==================== FUNGSI TERMUX ====================
def run_silent(cmd):
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        return True
    except:
        return False

def vibrate(ms=180):
    run_silent(["termux-vibrate", "-d", str(ms)])

def vibrate_once():
    vibrate(180)

def vibrate_twice():
    vibrate(140)
    time.sleep(0.2)
    vibrate(140)

def vibrate_triple():
    for _ in range(3):
        vibrate(120)
        time.sleep(0.15)

def toast(msg):
    run_silent(["termux-toast", msg])

def speak(text):
    def _speak():
        subprocess.run(["termux-tts-speak", text], capture_output=True)
    threading.Thread(target=_speak, daemon=True).start()

# ==================== WARNA ====================
def red(text): return f"\033[91m{text}\033[0m"
def green(text): return f"\033[92m{text}\033[0m"
def yellow(text): return f"\033[93m{text}\033[0m"
def cyan(text): return f"\033[96m{text}\033[0m"
def white(text): return f"\033[97m{text}\033[0m"
def bold(text): return f"\033[1m{text}\033[0m"
def clear_screen(): os.system('clear')

# ==================== MASTER LIST ====================
def load_sn_txt(path):
    sn_set = set()
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            value = line.strip()
            if value:
                sn_set.add(value.upper())
    return sn_set

def load_sn_csv(path):
    sn_set = set()
    with open(path, "r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        for row in reader:
            if row and str(row[0]).strip():
                sn_set.add(str(row[0]).strip().upper())
    return sn_set

def load_sn_xlsx(path):
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise RuntimeError("Install openpyxl: pip install openpyxl")
    
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    sn_set = set()
    
    for row in ws.iter_rows(values_only=True):
        if row and row[0] is not None:
            value = str(row[0]).strip().upper()
            if value and value not in ["SN", "SERIAL", "NO", "NUMBER"]:
                sn_set.add(value)
    wb.close()
    return sn_set

def load_master_list(filepath=None, force_reload=False):
    global MASTER_CACHE
    
    if not filepath:
        config = load_config()
        filepath = config.get('master_file', '')
    
    if not filepath or not os.path.exists(filepath):
        return None, set()
    
    current_mtime = os.path.getmtime(filepath)
    
    if not force_reload and MASTER_CACHE['filepath'] == filepath and MASTER_CACHE['loaded_at'] == current_mtime:
        return filepath, MASTER_CACHE['data']
    
    low = filepath.lower()
    if low.endswith(".txt"):
        sn_set = load_sn_txt(filepath)
    elif low.endswith(".csv"):
        sn_set = load_sn_csv(filepath)
    elif low.endswith(".xlsx"):
        sn_set = load_sn_xlsx(filepath)
    else:
        raise RuntimeError("Format tidak didukung")
    
    MASTER_CACHE = {
        'filepath': filepath,
        'data': sn_set,
        'count': len(sn_set),
        'loaded_at': current_mtime
    }
    
    return filepath, sn_set

# ==================== LOGGING ====================
def get_log_filename():
    """Generate log filename dengan timestamp"""
    today = datetime.now().strftime("%Y%m%d")
    return f"scan_results_{today}.csv"

def ensure_log_folder(log_folder):
    """Pastikan folder log dan backup ada"""
    os.makedirs(log_folder, exist_ok=True)
    backup_folder = os.path.join(log_folder, "backup")
    os.makedirs(backup_folder, exist_ok=True)
    return backup_folder

def get_log_path(log_folder):
    """Dapatkan path lengkap log file"""
    return os.path.join(log_folder, get_log_filename())

def ensure_log_file(log_path):
    if not os.path.exists(log_path):
        with open(log_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["no_global", "no_session", "timestamp", "barcode", "status", "box_id", "note"])

def get_last_global_counter(log_path):
    """Ambil nomor global terakhir (efisien - hanya baca baris terakhir)"""
    if not os.path.exists(log_path):
        return 0
    
    try:
        # Baca hanya baris terakhir untuk efisiensi
        with open(log_path, 'rb') as f:
            f.seek(-2, os.SEEK_END)
            while f.tell() > 0:
                try:
                    f.seek(-2, 1)
                except:
                    break
                if f.read(1) == b'\n':
                    break
            last_line = f.readline().decode()
        
        if last_line:
            parts = last_line.strip().split(',')
            if parts and parts[0].isdigit():
                return int(parts[0])
    except:
        pass
    
    # Fallback: baca seluruh file (hanya sekali)
    with open(log_path, 'r') as f:
        rows = list(csv.reader(f))
        if len(rows) > 1:
            last_row = rows[-1]
            if last_row and last_row[0].isdigit():
                return int(last_row[0])
    return 0

def get_session_counter_from_log(log_path, box_id):
    """Ambil nomor session terakhir untuk box ID tertentu (efisien)"""
    if not os.path.exists(log_path):
        return 0
    
    max_session = 0
    # Baca dari akhir file (lebih efisien)
    try:
        with open(log_path, 'r') as f:
            # Baca semua baris, tapi batasi
            rows = list(csv.reader(f))
            # Hanya cek 100 baris terakhir untuk efisiensi
            for row in rows[-100:]:
                if len(row) >= 6 and row[5] == box_id:
                    if row[1].isdigit():
                        max_session = max(max_session, int(row[1]))
    except:
        pass
    
    return max_session

def load_scanned_cache(log_path, box_id):
    """Load scanned SN untuk box ID tertentu ke cache (hanya sekali)"""
    global SCANNED_CACHE
    
    if SCANNED_CACHE:
        return  # Sudah loaded
    
    if not os.path.exists(log_path):
        return
    
    try:
        with open(log_path, 'r') as f:
            rows = list(csv.reader(f))
            for row in rows[1:]:  # Skip header
                if len(row) >= 6 and row[5] == box_id:
                    sn = row[3].upper()
                    if len(SCANNED_CACHE) < SCANNED_CACHE_MAX_SIZE:
                        SCANNED_CACHE.add(sn)
    except Exception as e:
        print(f"Warning: Gagal load cache: {e}")

def is_already_scanned(sn, box_id):
    """Cek apakah SN sudah pernah discan untuk box ID ini"""
    key = f"{sn}|{box_id}"
    return key in SCANNED_CACHE

def add_to_scanned_cache(sn, box_id):
    """Tambah ke cache scanned SN"""
    global SCANNED_CACHE
    key = f"{sn}|{box_id}"
    SCANNED_CACHE.add(key)
    
    # Limit cache size
    if len(SCANNED_CACHE) > SCANNED_CACHE_MAX_SIZE:
        # Hapus 20% tertua
        to_remove = list(SCANNED_CACHE)[:SCANNED_CACHE_MAX_SIZE // 5]
        for item in to_remove:
            SCANNED_CACHE.discard(item)
        gc.collect()

def write_log(log_path, barcode, status, box_id, note=""):
    """Tulis log dengan 2 nomor urut (optimized)"""
    global session_counter
    
    # Nomor global
    global_no = get_last_global_counter(log_path) + 1
    
    # Nomor session
    session_no = get_session_counter_from_log(log_path, box_id) + 1
    session_counter = session_no
    
    with open(log_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            global_no,
            session_no,
            datetime.now().isoformat(timespec="seconds"),
            barcode,
            status,
            box_id,
            note
        ])
        f.flush()  # Force write to disk
    
    return global_no, session_no

def backup_log_file(log_path, box_id):
    """Backup log file sebelum reset"""
    if not os.path.exists(log_path):
        return
    
    backup_folder = os.path.join(os.path.dirname(log_path), "backup")
    os.makedirs(backup_folder, exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(backup_folder, f"scan_results_{box_id}_{timestamp}.csv")
    shutil.copy2(log_path, backup_path)
    print(f"\n 💾 Backup: {backup_path}")

def reset_session_counter(log_path, box_id):
    """Reset session counter untuk box ID tertentu (optimized)"""
    global session_counter, SCANNED_CACHE
    
    if not os.path.exists(log_path):
        return False
    
    # Backup dulu
    backup_log_file(log_path, box_id)
    
    # Baca semua data
    rows = []
    with open(log_path, 'r') as f:
        reader = csv.reader(f)
        header = next(reader)
        for row in reader:
            rows.append(row)
    
    # Tulis ulang dengan session number direset
    with open(log_path, 'w', newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        
        new_session_no = 1
        for row in rows:
            if len(row) >= 6 and row[5] == box_id:
                row[1] = str(new_session_no)
                new_session_no += 1
            writer.writerow(row)
        f.flush()
    
    # Reset cache
    SCANNED_CACHE.clear()
    gc.collect()
    
    session_counter = get_session_counter_from_log(log_path, box_id)
    print(f" ✅ Session counter direset! Mulai dari 1")
    return True

def get_stats_from_log(log_path, box_id=None):
    """Ambil statistik dari file log (optimized - baca sekali)"""
    if not os.path.exists(log_path):
        return 0, 0, 0, 0, 0
    
    total = 0
    found = 0
    not_found = 0
    global_max = 0
    session_max = 0
    
    try:
        with open(log_path, 'r') as f:
            rows = list(csv.reader(f))
            for row in rows[1:]:  # Skip header
                if len(row) >= 5:
                    total += 1
                    if row[0].isdigit():
                        global_max = max(global_max, int(row[0]))
                    if box_id and len(row) >= 6 and row[5] == box_id:
                        if row[1].isdigit():
                            session_max = max(session_max, int(row[1]))
                    if row[4] == 'DUPLICATE_FOUND':
                        found += 1
                    elif row[4] == 'NOT_FOUND':
                        not_found += 1
    except Exception as e:
        print(f"Warning: Error reading stats: {e}")
    
    return total, global_max, session_max, found, not_found

# ==================== KONFIGURASI ====================
def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    return {"master_file": "", "log_folder": "/sdcard/Download", "box_id": ""}

def save_config(config):
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f)

# ==================== SCAN BOX ID ====================
def scan_box_id():
    """Scan barcode untuk mendapatkan Box ID"""
    print("\n" + "=" * 50)
    print(" 📷 SCAN BOX ID")
    print("=" * 50)
    print(" Silakan scan barcode Box ID...")
    print(" (atau ketik manual, 'q' untuk batal)")
    print("-" * 50)
    
    try:
        code = input(" Scan: ").strip()
    except KeyboardInterrupt:
        return None
    
    if not code or code.lower() == 'q':
        return None
    
    return code.upper()

# ==================== GET KEY ====================
def get_key():
    import tty
    import termios
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        key = sys.stdin.read(1)
        if key == '\x1b':
            next1 = sys.stdin.read(1)
            if next1 == '[':
                next2 = sys.stdin.read(1)
                if next2 == 'A': return 'UP'
                elif next2 == 'B': return 'DOWN'
        return key
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)

# ==================== FILE & FOLDER BROWSER ====================
def file_browser(start_path="/sdcard", title="Pilih File"):
    current_path = os.path.abspath(start_path)
    selected_idx = 0
    scroll = 0
    
    while True:
        clear_screen()
        print("=" * 60)
        print(f" {bold(title)}")
        print(f" Lokasi: {cyan(current_path)}")
        print("=" * 60)
        print(" ↑/↓=gerak  Enter=pilih  ..=naik  q=batal")
        print("-" * 60)
        
        items = []
        parent = os.path.dirname(current_path)
        if parent != current_path:
            items.append(("..", "DIR", parent))
        
        try:
            for name in sorted(os.listdir(current_path)):
                full = os.path.join(current_path, name)
                if os.path.isdir(full):
                    items.append((name, "DIR", full))
                elif name.endswith(('.txt', '.csv', '.xlsx')):
                    items.append((name, "FILE", full))
        except PermissionError:
            pass
        
        if not items:
            print("\n Tidak ada file/folder")
            input("\n Tekan Enter...")
            continue
        
        visible = 20
        if selected_idx >= len(items):
            selected_idx = len(items) - 1
        if selected_idx < scroll:
            scroll = selected_idx
        if selected_idx >= scroll + visible:
            scroll = selected_idx - visible + 1
        
        for i in range(scroll, min(scroll + visible, len(items))):
            name, ftype, full = items[i]
            cursor = "👉" if i == selected_idx else "  "
            icon = "📁" if ftype == "DIR" else "📄"
            print(f"{cursor} {icon} {name}")
        
        print("-" * 60)
        
        key = get_key()
        if key == 'q':
            return None
        elif key == 'UP':
            selected_idx = max(0, selected_idx - 1)
        elif key == 'DOWN':
            selected_idx = min(len(items) - 1, selected_idx + 1)
        elif key == '\r':
            name, ftype, full = items[selected_idx]
            if ftype == "DIR":
                current_path = full
                selected_idx = 0
                scroll = 0
            else:
                return full

def folder_browser(start_path="/sdcard", title="Pilih Folder"):
    """Folder browser - tekan 'f' untuk memilih folder yang sedang aktif"""
    current_path = os.path.abspath(start_path)
    selected_idx = 0
    scroll = 0
    
    while True:
        clear_screen()
        print("=" * 60)
        print(f" {bold(title)}")
        print(f" Lokasi: {cyan(current_path)}")
        print("=" * 60)
        print(" ↑/↓=gerak  Enter=masuk folder  [f] Pilih folder ini  ..=naik  q=batal")
        print("-" * 60)
        
        items = []
        parent = os.path.dirname(current_path)
        if parent != current_path:
            items.append(("..", parent))
        
        try:
            for name in sorted(os.listdir(current_path)):
                full = os.path.join(current_path, name)
                if os.path.isdir(full):
                    items.append((name, full))
        except PermissionError:
            pass
        
        for i in range(scroll, min(scroll + 20, len(items))):
            name, full = items[i]
            cursor = "👉" if i == selected_idx else "  "
            print(f"{cursor} 📁 {name}")
        
        print("-" * 60)
        print(f" 📌 Folder saat ini: {cyan(current_path)}")
        print(" [↑/↓] gerak  [Enter] masuk folder  [f] Pilih folder ini  [q] batal")
        
        key = get_key()
        
        if key == 'q':
            return None
        elif key == 'f':
            return current_path
        elif key == 'UP':
            if items:
                selected_idx = max(0, selected_idx - 1)
        elif key == 'DOWN':
            if items:
                selected_idx = min(len(items) - 1, selected_idx + 1)
        elif key == '\r':
            if items and selected_idx < len(items):
                name, full = items[selected_idx]
                if name == "..":
                    current_path = full
                    selected_idx = 0
                    scroll = 0
                else:
                    current_path = full
                    selected_idx = 0
                    scroll = 0

# ==================== SETTING AWAL ====================
def setting_menu():
    clear_screen()
    print("=" * 60)
    print(f" {bold('⚙️ SETTING AWAL')}")
    print("=" * 60)
    
    config = load_config()
    
    print("\n1. Pilih File Master List (SN)")
    filepath = file_browser(DEFAULT_START_PATH, "PILIH FILE MASTER LIST")
    if filepath:
        config['master_file'] = filepath
        _, sn_set = load_master_list(filepath, force_reload=True)
        print(f"\n ✅ Loaded {len(sn_set)} SN")
    
    print("\n2. Pilih Folder Log")
    folder = folder_browser(config.get('log_folder', DEFAULT_START_PATH), "PILIH FOLDER LOG")
    if folder and os.path.isdir(folder):
        config['log_folder'] = folder
        print(f" ✅ Folder: {folder}")
    
    print("\n3. Set Box ID (bisa scan atau ketik manual)")
    print("   [s] Scan barcode   [k] Ketik manual")
    choice = input(" Pilih (s/k): ").strip().lower()
    
    if choice == 's':
        box_id = scan_box_id()
        if box_id:
            config['box_id'] = box_id
            print(f" ✅ Box ID: {box_id}")
    else:
        box_id = input(" Box ID: ").strip()
        if box_id:
            config['box_id'] = box_id
            print(f" ✅ Box ID: {box_id}")
    
    save_config(config)
    
    print("\n" + "=" * 60)
    input(" Tekan Enter untuk mulai scan...")
    return config

# ==================== SCAN MODE DENGAN SHORTCUT ====================
def scan_mode(config):
    """Mode scan dengan shortcut: q, k, s, r, f (optimized)"""
    global session_counter, SCANNED_CACHE
    
    master_file = config.get('master_file', '')
    box_id = config.get('box_id', '')
    log_folder = config.get('log_folder', '/sdcard/Download')
    
    if not master_file or not box_id:
        print("\n ❌ Konfigurasi belum lengkap!")
        input("\n Tekan Enter...")
        return False
    
    # Load master list
    _, master_set = load_master_list(master_file)
    
    if not master_set:
        print("\n ❌ Master list kosong!")
        input("\n Tekan Enter...")
        return False
    
    # Setup log file
    ensure_log_folder(log_folder)
    log_path = get_log_path(log_folder)
    ensure_log_file(log_path)
    
    # Load scanned cache untuk box ID ini (hanya sekali)
    SCANNED_CACHE.clear()
    load_scanned_cache(log_path, box_id)
    
    # Ambil session terakhir dari log
    session_counter = get_session_counter_from_log(log_path, box_id)
    
    # Header
    clear_screen()
    print("=" * 80)
    print(f" {bold('BARCODE SCANNER OPTIMIZED')} - {cyan(os.path.basename(master_file))} ({len(master_set)} SN)")
    print("=" * 80)
    print(f" 📦 Box ID: {cyan(box_id)}")
    print(f" 📁 Log Folder: {cyan(log_folder)}")
    print(f" 📄 Log File: {cyan(get_log_filename())}")
    print("-" * 80)
    print(f" {'Global':<8} {'Session':<8} {'Serial Number':<35} {'Status':<15}")
    print("-" * 80)
    
    # Statistik awal
    total, global_max, session_max, found, not_found = get_stats_from_log(log_path, box_id)
    print(f"\n 📊 Counter: {green(f'FOUND: {found}')} | {red(f'NOT FOUND: {not_found}')} | Total: {total}")
    print(f" 🔢 Nomor: Global={global_max+1} | Session={session_counter+1}")
    print(f" 💾 Cache: {len(SCANNED_CACHE)} SN unik tersimpan")
    print("-" * 80)
    print(" Shortcut: [q] Keluar  [k] Ganti Box ID  [s] Scan Box ID  [r] Reset Session  [f] Ganti Folder Log")
    print("=" * 80)
    
    while True:
        print()
        code = input(" Scan: ").strip()
        
        if not code:
            continue
        
        # SHORTCUTS
        if code.lower() == 'q':
            print(f"\n {cyan('Kembali ke menu utama...')}")
            # Bersihkan memory
            SCANNED_CACHE.clear()
            gc.collect()
            return True
        
        if code.lower() == 'k':
            print("\n" + "-" * 40)
            new_box_id = input(" Masukkan Box ID baru: ").strip()
            if new_box_id:
                box_id = new_box_id
                config['box_id'] = box_id
                save_config(config)
                # Reset cache untuk box baru
                SCANNED_CACHE.clear()
                load_scanned_cache(log_path, box_id)
                session_counter = get_session_counter_from_log(log_path, box_id)
                print(f" ✅ Box ID berubah: {cyan(box_id)}")
                print(f" 🔢 Session counter: {session_counter + 1}")
            else:
                print(" ❌ Box ID tidak berubah")
            print("-" * 40)
            continue
        
        if code.lower() == 's':
            new_box_id = scan_box_id()
            if new_box_id:
                box_id = new_box_id
                config['box_id'] = box_id
                save_config(config)
                SCANNED_CACHE.clear()
                load_scanned_cache(log_path, box_id)
                session_counter = get_session_counter_from_log(log_path, box_id)
                print(f" ✅ Box ID berubah: {cyan(box_id)}")
                print(f" 🔢 Session counter: {session_counter + 1}")
            continue
        
        if code.lower() == 'r':
            confirm = input("\n ⚠️ Reset session counter? Data akan di-backup (y/n): ").strip().lower()
            if confirm == 'y':
                reset_session_counter(log_path, box_id)
                SCANNED_CACHE.clear()
                load_scanned_cache(log_path, box_id)
                session_counter = 0
                print(f" 🔢 Session counter direset! Mulai dari 1")
                total, global_max, session_max, found, not_found = get_stats_from_log(log_path, box_id)
                print(f" 📊 {green(f'FOUND: {found}')} | {red(f'NOT FOUND: {not_found}')} | Total: {total}")
            continue
        
        if code.lower() == 'f':
            print("\n" + "-" * 40)
            print(" 📁 PILIH FOLDER LOG")
            print(" (Navigasi ke folder yang diinginkan, lalu tekan 'f' untuk memilih)")
            new_folder = folder_browser(log_folder, "PILIH FOLDER LOG")
            if new_folder and os.path.isdir(new_folder):
                log_folder = new_folder
                config['log_folder'] = log_folder
                save_config(config)
                ensure_log_folder(log_folder)
                log_path = get_log_path(log_folder)
                ensure_log_file(log_path)
                SCANNED_CACHE.clear()
                load_scanned_cache(log_path, box_id)
                session_counter = get_session_counter_from_log(log_path, box_id)
                print(f" ✅ Folder log berubah: {cyan(log_folder)}")
                print(f" 🔢 Session counter: {session_counter + 1}")
                # Refresh tampilan
                clear_screen()
                print("=" * 80)
                print(f" {bold('BARCODE SCANNER OPTIMIZED')} - {cyan(os.path.basename(master_file))} ({len(master_set)} SN)")
                print("=" * 80)
                print(f" 📦 Box ID: {cyan(box_id)}")
                print(f" 📁 Log Folder: {cyan(log_folder)}")
                print(f" 📄 Log File: {cyan(get_log_filename())}")
                print("-" * 80)
                print(f" {'Global':<8} {'Session':<8} {'Serial Number':<35} {'Status':<15}")
                print("-" * 80)
                total, global_max, session_max, found, not_found = get_stats_from_log(log_path, box_id)
                print(f"\n 📊 Counter: {green(f'FOUND: {found}')} | {red(f'NOT FOUND: {not_found}')} | Total: {total}")
                print(f" 🔢 Nomor: Global={global_max+1} | Session={session_counter+1}")
                print(f" 💾 Cache: {len(SCANNED_CACHE)} SN unik tersimpan")
                print("-" * 80)
                print(" Shortcut: [q] Keluar  [k] Ganti Box ID  [s] Scan Box ID  [r] Reset Session  [f] Ganti Folder Log")
                print("=" * 80)
            else:
                print(" ❌ Folder tidak berubah")
            print("-" * 40)
            continue
        
        # Proses barcode normal
        normalized = code.upper()
        
        # CEK DUPLIKAT - JIKA SUDAH PERNAH SCAN, SKIP
        if is_already_scanned(normalized, box_id):
            print(f" {yellow('⚠️ DUPLICATE SKIPPED:')} {code} {yellow('(sudah pernah discan)')}")
            vibrate_once()
            toast(f"Skip: {code} sudah discan")
            continue
        
        # Dapatkan nomor urut
        global_no = get_last_global_counter(log_path) + 1
        session_no = session_counter + 1
        
        if normalized in master_set:
            status = "DUPLICATE_FOUND"
            status_display = green("FOUND")
            vibrate_twice()
            toast(f"Found {code}")
            speak("Found")
        else:
            status = "NOT_FOUND"
            status_display = red("NOT FOUND")
            vibrate_once()
            toast(f"Not found {code}")
            speak("Not found")
        
        # Simpan ke log
        write_log(log_path, code, status, box_id, f"Master: {os.path.basename(master_file)}")
        
        # Tambah ke cache scanned
        add_to_scanned_cache(normalized, box_id)
        session_counter += 1
        
        # Tampilkan hasil
        print(f" {global_no:<8} {session_no:<8} {code:<35} {status_display}")
        
        # Update statistik (baca ulang untuk akurasi)
        total, global_max, session_max, found, not_found = get_stats_from_log(log_path, box_id)
        print(f"\r 📊 Counter: {green(f'FOUND: {found}')} | {red(f'NOT FOUND: {not_found}')} | Total: {total} | Cache: {len(SCANNED_CACHE)}", end='', flush=True)
        
        # Periodic garbage collection (setiap 50 scan)
        if global_no % 50 == 0:
            gc.collect()

# ==================== MENU UTAMA ====================
def main():
    config = load_config()
    
    # Setting awal jika belum ada konfigurasi
    if not config.get('master_file') or not config.get('box_id'):
        config = setting_menu()
    
    while True:
        clear_screen()
        print("=" * 60)
        print(f" {bold('📷 BANGUNSAN BARCODE SCANNER V2 OPTIMIZED')}")
        print("=" * 60)
        
        master_name = os.path.basename(config.get('master_file', '')) if config.get('master_file') else '(belum)'
        master_count = MASTER_CACHE['count'] if MASTER_CACHE['data'] else 0
        box_id = config.get('box_id', '(belum)')
        log_folder = config.get('log_folder', '/sdcard/Download')
        
        # Tampilkan statistik
        log_path = get_log_path(log_folder)
        total, global_max, session_max, found, not_found = get_stats_from_log(log_path, box_id)
        
        print(f"\n 📁 Master : {cyan(master_name)} ({master_count} SN)")
        print(f" 📂 Log Folder: {cyan(log_folder)}")
        print(f" 📄 Log File: {cyan(get_log_filename())}")
        print(f" 📦 Box ID : {cyan(box_id)}")
        print(f"\n 📊 Statistik:")
        print(f"    {green(f'FOUND: {found}')} | {red(f'NOT FOUND: {not_found}')} | Total: {total}")
        print(f"    Nomor Global terakhir: {global_max}")
        print(f"    Nomor Session terakhir: {session_max}")
        print("\n" + "-" * 60)
        print(" 1. Mulai Scan")
        print(" 2. Ganti Master List")
        print(" 3. Ganti Box ID (manual)")
        print(" 4. Scan Box ID")
        print(" 5. Ganti Folder Log")
        print(" 6. Lihat Hasil Scan")
        print(" 7. Reset Session Counter")
        print(" 8. Keluar")
        print("-" * 60)
        
        choice = input(" Pilih (1-8): ").strip()
        
        if choice == '1':
            scan_mode(config)
        elif choice == '2':
            filepath = file_browser(DEFAULT_START_PATH, "PILIH FILE MASTER LIST")
            if filepath:
                config['master_file'] = filepath
                save_config(config)
                _, sn_set = load_master_list(filepath, force_reload=True)
                print(f"\n ✅ Loaded {len(sn_set)} SN")
                input("\n Tekan Enter...")
        elif choice == '3':
            clear_screen()
            print("\n" + "=" * 40)
            print(" SET BOX ID (MANUAL)")
            print("=" * 40)
            new_box_id = input("\n Box ID: ").strip()
            if new_box_id:
                config['box_id'] = new_box_id
                save_config(config)
                print(f"\n ✅ Box ID: {new_box_id}")
            input("\n Tekan Enter...")
        elif choice == '4':
            new_box_id = scan_box_id()
            if new_box_id:
                config['box_id'] = new_box_id
                save_config(config)
                print(f"\n ✅ Box ID: {new_box_id}")
            input("\n Tekan Enter...")
        elif choice == '5':
            print("\n 📁 PILIH FOLDER LOG")
            print(" (Navigasi ke folder yang diinginkan, lalu tekan 'f' untuk memilih)")
            new_folder = folder_browser(log_folder, "PILIH FOLDER LOG")
            if new_folder and os.path.isdir(new_folder):
                config['log_folder'] = new_folder
                save_config(config)
                print(f"\n ✅ Folder log: {new_folder}")
            input("\n Tekan Enter...")
        elif choice == '6':
            log_path = get_log_path(log_folder)
            if os.path.exists(log_path):
                clear_screen()
                print("=" * 80)
                print(f" {bold('HASIL SCAN')}")
                print("=" * 80)
                print(f" {'Global':<8} {'Session':<8} {'SN':<35} {'Status':<15} {'Waktu':<20}")
                print("-" * 80)
                with open(log_path, 'r') as f:
                    rows = list(csv.reader(f))
                for row in rows[1:]:
                    if len(row) >= 6:
                        global_no = row[0]
                        session_no = row[1]
                        sn = row[3]
                        status = row[4]
                        waktu = row[2][11:19] if len(row[2]) > 10 else row[2]
                        status_display = green("FOUND") if status == "DUPLICATE_FOUND" else red("NOT FOUND") if status == "NOT_FOUND" else yellow(status)
                        print(f" {global_no:<8} {session_no:<8} {sn:<35} {status_display:<15} {waktu:<20}")
                print("-" * 80)
                total, global_max, session_max, found, not_found = get_stats_from_log(log_path, box_id)
                print(f"\n 📊 Total: {green(f'FOUND: {found}')} | {red(f'NOT FOUND: {not_found}')} | ALL: {total}")
            else:
                print("\n 📭 Belum ada data scan")
            input("\n Tekan Enter...")
        elif choice == '7':
            log_path = get_log_path(log_folder)
            confirm = input("\n ⚠️ Reset session counter? Data akan di-backup (y/n): ").strip().lower()
            if confirm == 'y':
                reset_session_counter(log_path, box_id)
                input("\n Tekan Enter...")
        elif choice == '8':
            # Bersihkan memory sebelum keluar
            SCANNED_CACHE.clear()
            gc.collect()
            clear_screen()
            print("\n 👋 Sampai jumpa!\n")
            break
        else:
            print("\n ❌ Pilihan tidak valid")
            input(" Tekan Enter...")

if __name__ == "__main__":
    main()