# 📦 Barcode Scanner for Termux - Android USB Barcode Scanner

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Termux](https://img.shields.io/badge/Termux-Android-brightgreen.svg)](https://termux.com/)

A powerful barcode scanner application for Android using Termux and Python. Connect a USB barcode scanner via OTG cable to transform your Android phone into a professional inventory tracking system.

## 🎯 Features

- **USB Barcode Scanner Support** - Works with any USB barcode scanner via OTG cable
- **Serial Number Tracking** - Scan, validate, and track SN against master list
- **Duplicate Prevention** - Automatically prevents duplicate scans
- **Session Management** - Separate session counters per Box ID
- **Daily Log Files** - Automatic CSV logs with timestamps (`scan_results_YYYYMMDD.csv`)
- **Excel Support** - Load master list from `.txt`, `.csv`, or `.xlsx` files
- **Memory Efficient** - Optimized caching and garbage collection
- **Termux Integration** - Vibrate, toast notifications, and text-to-speech feedback
- **File Browser** - Built-in file picker (Midnight Commander style)

## 📋 Requirements

- Android device (Android 7.0 or higher)
- [Termux](https://f-droid.org/en/packages/com.termux/) from F-Droid (NOT Play Store)
- USB OTG cable
- USB Barcode Scanner
- Internet connection (for initial setup)

## 🚀 Quick Installation

### Step 1: Install Termux

Download Termux from [F-Droid](https://f-droid.org/en/packages/com.termux/)

### Step 2: Run Installation Script

```bash
# Download the installer
curl -O https://raw.githubusercontent.com/bangunsanai/barcode-scanner-termux/main/install.sh

# Make it executable
chmod +x install.sh

# Run installation
./install.sh

 Usage

First Time Setup

1. Run python barcode_scanner.py
2. Select Pilih File Master List to load your SN reference file
3. Select Pilih Folder Log for output directory
4. Set Box ID (e.g., "BOX001")

Main Menu

Menu Function
1 Start Scan Mode
2 Change Master List
3 Change Box ID
4 Scan Box ID
5 Change Log Folder
6 View Scan Results
7 Reset Session Counter
8 Exit

Scan Mode Shortcuts

Key Function
k Change Box ID
s Scan Box ID
r Reset Session Counter
f Change Log Folder
q Back to Menu

📁 File Formats

Master List Examples

Text file (.txt)

```
SN001234
SN005678
SN009999
```

Excel file (.xlsx)

SN Model
SN001234 SM-P610
SN005678 SM-P610

📊 Output Files

```
/sdcard/Download/
├── scan_results_20250503.csv
└── backup/
    └── scan_results_BOX001_20250503_143025.csv
```

Log Format

Column Description
no_global Global sequential number
no_session Session number per Box ID
timestamp Scan timestamp
barcode Scanned barcode
status DUPLICATE_FOUND / NOT_FOUND
box_id Box ID

🛠️ Hardware Setup

1. Connect USB OTG cable to your Android phone
2. Plug the barcode scanner into the OTG cable
3. Open Termux and run the program

❗ Troubleshooting

Issue Solution
openpyxl not found pip install openpyxl
Storage permission termux-setup-storage
Scanner not working Check OTG connection

📝 License

MIT License - See LICENSE file

---

Made with ❤️ by bangunsanai

```

---
