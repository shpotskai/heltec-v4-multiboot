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

Extra changes (`meshcore-ble-usb-pairing.patch`):
- The home screen shows the Bluetooth state and PIN. The stock code showed "< Connected >"
  forever, because the USB interface always reports "connected".
- New menu page **Pairing** (after Bluetooth) shows the PIN; a long PRG press forgets all
  bonded phones and drops the current link, so a new phone can pair.
License: MIT (MeshCore).

---

Компаньон MeshCore 1.18, который работает и по Bluetooth, и по USB одновременно.
Ставь его поверх слота MeshCore командой `update`. Ключ узла, контакты и каналы сохранятся.
Лучше подключать одно приложение за раз: ответы платы уходят во все подключения сразу.

Ещё в сборке:
- **На главном экране показывается состояние Bluetooth и PIN.** В обычной прошивке там всегда висело «< Connected >»: USB-подключение всегда считается подключённым.
- **Новая страница меню «Pairing»** идёт после Bluetooth и показывает PIN. Долгое нажатие PRG на ней удаляет все сохранённые телефоны и разрывает текущее подключение, после чего можно спарить новый телефон.
