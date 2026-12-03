@echo off
cd /d "%~dp0"
python -m pip install --quiet esptool pyserial esp-idf-nvs-partition-gen
python multiboot.py wizard
pause
