# MeshCore 1.18 companion with Bluetooth + USB at the same time (Heltec V4)

The official companion builds support either BLE or USB. This one was built from
MeshCore `companion-v1.18.0` (commit 81dbae5), the `heltec_v4_companion_radio_ble`
environment, with `-D ENABLE_USB_INTERFACE` added and `BLE_DEBUG_LOGGING` removed,
because debug prints on the USB port would break the companion protocol. See
`platformio-env.ini`. MeshCore's `MultiSerialInterface` then serves Bluetooth, USB
and Wi-Fi (if configured) at once.

Install over the MeshCore slot. Identity, contacts and channels are kept:

    python multiboot.py update 2 heltec_v4_companion_radio_ble_usb-v1.18.0-81dbae5.bin

(universal multiboot: use the number of your MeshCore slot)

Use one app at a time: replies are sent to every connected interface.
License: MIT (MeshCore).

---

Компаньон MeshCore 1.18, который работает и по Bluetooth, и по USB одновременно.
Ставь его поверх слота MeshCore командой `update`. Ключ узла, контакты и каналы сохранятся.
Лучше подключать одно приложение за раз: ответы платы уходят во все подключения сразу.
