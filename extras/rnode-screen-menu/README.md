# RNode 1.86 with an on-device screen timeout menu (Heltec V4)

RNode_Firmware 1.86 (`heltec32v4pa`, BOARD_MODEL 0x3F) plus `rnode-screen-menu.patch`.

**Double-click PRG** opens the *Screen off* menu. Each click picks the next value:
Never, 10 s, 30 s, 1 min, 2 min or 4 min. After 4 s without a click the value is saved
(the same EEPROM setting as `rnodeconf -t`) and "Saved" is shown.
A single click still toggles Bluetooth. It now runs 0.4 s later, so that a double
click can be detected. When the screen is off, the first click only wakes it.

Build: `pio run` with `platformio.ini` (espressif32@6.11.0 = Arduino core 2.0.17, the same core as
the official release; `CORE_DEBUG_LEVEL=0` so no logs go to the KISS serial port). The RNode
sources go in `src/`. The patch also adds one prototype line that PlatformIO needs.

License: GPL-3.0 (RNode_Firmware). Source: https://github.com/markqvist/RNode_Firmware/tree/1.86 + this patch.

---

## Меню времени экрана прямо в прошивке RNode

**Двойное нажатие PRG** открывает меню «Screen off». Каждое следующее нажатие выбирает следующее время: Never (не гаснет), 10 с, 30 с, 1 мин, 2 мин, 4 мин. Через 4 секунды без нажатий значение сохраняется, и на экране появляется «Saved».

Одиночное нажатие по-прежнему включает и выключает Bluetooth, но срабатывает на 0,4 секунды позже: прошивке нужно понять, не двойное ли это нажатие. Если экран погас, первое нажатие только будит его.
