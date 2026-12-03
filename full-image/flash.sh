#!/bin/sh
cd "$(dirname "$0")"
python3 -m esptool --chip esp32s3 -b 921600 erase_flash && python3 -m esptool --chip esp32s3 -b 921600 write_flash 0x0 heltec-v4-multiboot-full.bin
