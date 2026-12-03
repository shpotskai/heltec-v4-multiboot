#!/usr/bin/env python3
"""
Multiboot for Heltec WiFi LoRa 32 V4 (16 MB): Meshtastic + MeshCore + RNode (Reticulum)
+ MeshCore Repeater.

Commands:
  python multiboot.py backup              full 16 MB flash dump (do this first!)
  python multiboot.py install             erase chip and install everything
  python multiboot.py switch 1|2|3|4      start firmware N
                                          (1=Meshtastic 2=MeshCore 3=RNode 4=MeshCore Repeater)
  python multiboot.py menu                reboot into the on-device menu
  python multiboot.py update N FILE.bin   replace firmware in slot N (settings kept)
  python multiboot.py names "A" "B" "C" "D"  change names shown in the menu
  python multiboot.py rnode               show rnodeconf commands to provision RNode
  python multiboot.py rnode-display SEC   RNode screen off after SEC seconds (0 = never, max 255)
  python multiboot.py restore FILE.bin    write a backup back to the board

Options:  -p PORT  (e.g. -p COM5 or -p /dev/ttyACM0; auto-detected if omitted)
Needs:    Python 3.8+ and esptool  (pip install esptool)
"""
import argparse
import binascii
import datetime
import hashlib
import os
import struct
import subprocess
import sys
import tempfile
import time

import rnode_eeprom
from bt_mac_patch import patch_bt_mac

HERE = os.path.dirname(os.path.abspath(__file__))
FW = os.path.join(HERE, "firmware")

FLASH_SIZE = 0x1000000
OTADATA = (0xE000, 0x2000)
NVS = (0x9000, 0x5000)
SLOTS = {  # slot: (label, offset, size)
    1: ("Meshtastic", 0x070000, 0x300000),
    2: ("MeshCore",   0x370000, 0x280000),
    3: ("RNode",      0x5F0000, 0x200000),
    4: ("MeshCore Repeater", 0xD50000, 0x200000),
}
MBNAMES = 0xD30000

FILES = [  # offset, file
    (0x000000, "bootloader.bin"),
    (0x008000, "partition-table.bin"),
    (0x00E000, "ota_data_initial.bin"),
    (0x010000, "menu.bin"),
    (0x070000, "meshtastic.bin"),
    (0x370000, "meshcore.bin"),
    (0x5F0000, "rnode.bin"),
    (0x7F0000, "rnode-console-spiffs.bin"),
    (0x9D0000, "meshtastic-littlefs.bin"),
    (0xD30000, "mbnames.bin"),
    (0xD50000, "meshcore-repeater.bin"),
]

# MeshCore companion and repeater both mount the shared SPIFFS and would use the
# same files (/identity/_main.id, /prefs.json). The repeater image is patched to
# use its own names, so it keeps a separate identity and settings.
REPEATER_PATCHES = [(b"/identity\x00", b"/idrepeat\x00"),
                    (b"/prefs.json\x00", b"/rprfs.json\x00")]


def die(msg):
    print("\nERROR: " + msg)
    sys.exit(1)


def esptool_major():
    try:
        out = subprocess.run([sys.executable, "-m", "esptool", "version"],
                             capture_output=True, text=True).stdout
        for tok in out.replace("v", " ").split():
            if tok[:1].isdigit():
                return int(tok.split(".")[0])
    except Exception:
        pass
    die("esptool not found. Install it:  pip install esptool")


def run_esptool(port, *args):
    new = esptool_major() >= 5
    args = list(args)
    if not new:
        args[0] = args[0].replace("-", "_")
    cmd = [sys.executable, "-m", "esptool", "--chip", "esp32s3", "-b", "921600"]
    if port:
        cmd += ["-p", port]
    cmd += args
    print(">", " ".join(cmd))
    r = subprocess.run(cmd)
    if r.returncode != 0:
        die("esptool failed. Check the cable/port. If it keeps failing: hold PRG, "
            "press and release RST, release PRG (download mode) and retry.")


def check_image(path, maxsize):
    data = open(path, "rb").read()
    if len(data) < 64 or data[0] != 0xE9:
        die(f"{path} is not an ESP32 app image (no 0xE9 magic). Use the 'update'/app-only .bin, "
            "not a merged/factory image.")
    if data[12:14] != b"\x09\x00":
        die(f"{path} is not built for ESP32-S3.")
    if len(data) > maxsize:
        die(f"{path} is {len(data)} bytes, slot holds only {maxsize}.")
    return data


def fix_image(data):
    """Recompute checksum and appended SHA-256 of an ESP32 app image."""
    d = bytearray(data)
    nseg = d[1]
    pos, chk = 24, 0xEF
    for _ in range(nseg):
        _, ln = struct.unpack("<II", d[pos:pos + 8])
        pos += 8
        for b in d[pos:pos + ln]:
            chk ^= b
        pos += ln
    pos += 15 - (pos % 16)
    d[pos] = chk
    pos += 1
    if d[23]:
        d[pos:pos + 32] = hashlib.sha256(bytes(d[:pos])).digest()
    return bytes(d)


def patch_repeater(data):
    if b"/idrepeat\x00" in data:
        return data  # already patched
    out = data
    for old, new in REPEATER_PATCHES:
        n = out.count(old)
        if n != 1:
            die(f"repeater image: expected one '{old[:-1].decode()}' string, found {n}. "
                "Is this a MeshCore repeater build?")
        out = out.replace(old, new)
    return fix_image(out)


def otadata_for(slot):
    seq = slot  # (seq - 1) % 4 == slot - 1
    entry = struct.pack("<I", seq) + b"\xff" * 20 + struct.pack("<I", 0xFFFFFFFF)
    crc = binascii.crc32(struct.pack("<I", seq), 0xFFFFFFFF) & 0xFFFFFFFF
    entry += struct.pack("<I", crc)
    blob = entry + b"\xff" * (OTADATA[1] - len(entry))
    return blob


def tmpfile(data):
    fd, p = tempfile.mkstemp(suffix=".bin")
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return p


def names_blob(names):
    txt = "".join(n.strip()[:19] + "\n" for n in names).encode("ascii", "replace")
    return txt + b"\xff" * (0x1000 - len(txt))


def cmd_backup(a):
    name = a.file or "backup-heltec-v4-%s.bin" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_esptool(a.port, "read-flash", "0", hex(FLASH_SIZE), name)
    print(f"\nBackup saved: {os.path.abspath(name)}")


def cmd_install(a):
    for off, f in FILES:
        if not os.path.exists(os.path.join(FW, f)):
            die(f"missing firmware/{f}")
    for n, (lbl, off, size) in SLOTS.items():
        fn = dict((o, f) for o, f in FILES)[off]
        check_image(os.path.join(FW, fn), size)
    if not a.yes:
        print("This ERASES the whole flash (all current firmware and settings).")
        print("Make a backup first:  python multiboot.py backup")
        if input("Type YES to continue: ").strip() != "YES":
            die("cancelled")
    # Own Bluetooth address per firmware, so the phone keeps a separate pairing for each
    slot_by_off = {off: n for n, (lbl, off, size) in SLOTS.items()}
    temps, args = [], ["write-flash"]
    rn = None
    for off, f in FILES:
        path = os.path.join(FW, f)
        if off in slot_by_off:
            n = slot_by_off[off]
            img, msg = patch_bt_mac(open(path, "rb").read(), n - 1)
            print(f"{SLOTS[n][0]}: {msg}")
            if n == 3:
                rn = img
            path = tmpfile(img)
            temps.append(path)
        args += [hex(off), path]
    # RNode EEPROM pre-provisioned in the shared NVS: no rnodeconf needed
    disp = 30 if a.yes else rnode_eeprom.ask_display_timeout(30)
    print("RNode: writing ready EEPROM (Heltec V4, model c8, Bluetooth on, screen off after "
          + (f"{disp} s)" if disp else "never)"))
    nvs = tmpfile(rnode_eeprom.nvs_image(rn, NVS[1], display_timeout=disp))
    temps.append(nvs)
    args[1:1] = [hex(NVS[0]), nvs]
    run_esptool(a.port, "erase-flash")
    try:
        run_esptool(a.port, *args)
    finally:
        for t in temps:
            os.remove(t)
    print("\nDone. The board starts the menu: PRG short = next, PRG long = start.")
    print("RNode is provisioned already (no rnodeconf needed).")


def cmd_restore(a):
    if not a.yes and input("Overwrite the whole flash with %s? Type YES: " % a.file).strip() != "YES":
        die("cancelled")
    run_esptool(a.port, "write-flash", "0x0", a.file)


def cmd_switch(a):
    if a.slot not in SLOTS:
        die("slot must be 1, 2, 3 or 4")
    p = tmpfile(otadata_for(a.slot))
    try:
        run_esptool(a.port, "write-flash", hex(OTADATA[0]), p)
    finally:
        os.remove(p)
    print(f"\nStarting {SLOTS[a.slot][0]}.")


def cmd_menu(a):
    run_esptool(a.port, "erase-region", hex(OTADATA[0]), hex(OTADATA[1]))
    print("\nThe board now shows the multiboot menu.")


def cmd_update(a):
    if a.slot not in SLOTS:
        die("slot must be 1, 2, 3 or 4")
    lbl, off, size = SLOTS[a.slot]
    data = check_image(a.file, size)
    if a.slot == 4:
        data = patch_repeater(data)
        print("repeater image patched for separate identity/settings")
    data, msg = patch_bt_mac(data, a.slot - 1)
    print(msg)
    path = tmpfile(data)
    extra = []
    if a.slot == 3 and rnode_eeprom.is_rnode(data):
        # new firmware = new hash. The NVS is shared, so rewriting it also resets
        # Bluetooth pairings of the other firmwares (their main settings live in
        # their own filesystems and are kept).
        print("RNode: rewriting EEPROM with the new firmware hash "
              "(Bluetooth pairings of all firmwares are reset)")
        extra = [hex(NVS[0]), tmpfile(rnode_eeprom.nvs_image(data, NVS[1], display_timeout=30))]
    try:
        run_esptool(a.port, "write-flash", hex(off), path, *extra)
    finally:
        if extra:
            os.remove(extra[1])
    print(f"\n{lbl} slot updated, settings kept.")


def cmd_names(a):
    if len(a.names) != 4:
        die("give exactly 4 names")
    p = tmpfile(names_blob(a.names))
    try:
        run_esptool(a.port, "write-flash", hex(MBNAMES), p)
    finally:
        os.remove(p)


def cmd_rnode_display(a):
    sec = max(0, min(255, a.seconds))
    print("Starting RNode (slot 3)...")
    p = tmpfile(otadata_for(3))
    try:
        run_esptool(a.port, "write-flash", hex(OTADATA[0]), p)
    finally:
        os.remove(p)
    time.sleep(6)
    port = a.port
    if not port:
        from serial.tools import list_ports
        ports = [x.device for x in list_ports.comports() if x.vid == 0x303A]
        if not ports:
            die("board not found, give the port with -p")
        port = ports[0]
    rnode_eeprom.set_display_timeout(port, sec)
    print(f"\nRNode screen turns off after {sec} s." if sec else "\nRNode screen stays on.")
    print("A short PRG press wakes the screen.")


def cmd_rnode(a):
    path = a.file or os.path.join(FW, "rnode.bin")
    data = check_image(path, SLOTS[3][2])
    h = data[-32:]
    if hashlib.sha256(data[:-32]).digest() != h:
        die("image has no appended SHA-256")
    port = a.port or "PORT"
    print("Only needed for boards installed with an older version of this package")
    print("(new installs write the RNode EEPROM automatically).")
    print("1) Start RNode on the board:   python multiboot.py switch 3")
    print("2) Then run:")
    if not a.hash_only:
        print("   rnodeconf --key            (only once per computer: creates a signing key)")
        print(f"   rnodeconf {port} --rom --product c3 --model c8 --hwrev 1")
    print(f"   rnodeconf {port} --firmware-hash {h.hex()}")
    print("3) Check:  rnodeconf %s --info" % port)


def main():
    ap = argparse.ArgumentParser(description="Heltec V4 multiboot tool")
    ap.add_argument("-p", "--port", help="serial port (auto if omitted)")
    sp = ap.add_subparsers(dest="cmd", required=True)

    s = sp.add_parser("backup"); s.add_argument("file", nargs="?"); s.set_defaults(f=cmd_backup)
    s = sp.add_parser("install"); s.add_argument("-y", "--yes", action="store_true"); s.set_defaults(f=cmd_install)
    s = sp.add_parser("restore"); s.add_argument("file"); s.add_argument("-y", "--yes", action="store_true"); s.set_defaults(f=cmd_restore)
    s = sp.add_parser("switch"); s.add_argument("slot", type=int); s.set_defaults(f=cmd_switch)
    s = sp.add_parser("menu"); s.set_defaults(f=cmd_menu)
    s = sp.add_parser("update"); s.add_argument("slot", type=int); s.add_argument("file"); s.set_defaults(f=cmd_update)
    s = sp.add_parser("names"); s.add_argument("names", nargs="+"); s.set_defaults(f=cmd_names)
    s = sp.add_parser("rnode-display"); s.add_argument("seconds", type=int); s.set_defaults(f=cmd_rnode_display)
    s = sp.add_parser("rnode"); s.add_argument("file", nargs="?"); s.add_argument("--hash-only", action="store_true"); s.set_defaults(f=cmd_rnode)

    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
