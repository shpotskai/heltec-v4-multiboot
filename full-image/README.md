# Ready-to-flash image (one file)

`heltec-v4-multiboot-full.bin` is the whole Heltec V4 flash in one file: bootloader,
menu, Meshtastic 2.8.2, MeshCore 1.18 companion (Bluetooth + USB), RNode 1.86 (EEPROM
already provisioned, screen off after 30 s, double-click PRG to change it) and MeshCore repeater 1.18. Every firmware has its own Bluetooth
address. Flash it at address **0x0** after a full erase. No Python is needed when you
use the browser.

**In the browser (Chrome or Edge):**
1. Open https://espressif.github.io/esptool-js/ and click **Connect**, then pick the board's port.
2. Click **Erase Flash** and wait until it finishes.
3. Set Flash Address to `0x0`, choose `heltec-v4-multiboot-full.bin`, and click **Program**.
4. Press RST. The multiboot menu appears.

**From the command line:** run `flash.bat` (Windows) or `./flash.sh`.

---

## Готовый образ: один файл

`heltec-v4-multiboot-full.bin` — вся память платы в одном файле: загрузчик, меню, Meshtastic 2.8.2, MeshCore 1.18 (Bluetooth и USB одновременно), RNode 1.86 (уже настроен, `rnodeconf` не нужен; экран гаснет через 30 с; поменять время можно двойным нажатием PRG на плате) и MeshCore-репитер 1.18. У каждой прошивки свой Bluetooth-адрес. Шьётся по адресу **0x0** после полного стирания.

**В браузере (Chrome или Edge), без Python:**
1. Открой https://espressif.github.io/esptool-js/, нажми **Connect** и выбери порт платы.
2. Нажми **Erase Flash** и дождись окончания.
3. В поле Flash Address впиши `0x0`, выбери `heltec-v4-multiboot-full.bin`, нажми **Program**.
4. Нажми RST, и на экране появится меню мультибута.

**С компьютера:** запусти `flash.bat`.

Перед прошивкой можно сохранить то, что стоит на плате сейчас: `python ../multiboot.py backup`.
