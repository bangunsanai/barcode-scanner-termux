#!/bin/bash
echo "Installing Barcode Scanner for Termux..."
pkg update -y
pkg install python termux-api -y
pip install -r requirements.txt
echo "Installation complete! Run: python barcode_scanner.py"
