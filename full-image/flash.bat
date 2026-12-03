@echo off
cd /d "%~dp0"
python -m pip install --quiet esptool
echo This ERASES the whole board and writes the multiboot image.
pause
python -m esptool --chip esp32s3 -b 921600 erase_flash
python -m esptool --chip esp32s3 -b 921600 write_flash 0x0 heltec-v4-multiboot-full.bin
pause
