"""
Pre-provisioned NVS image for RNode firmware (markqvist/RNode_Firmware, ESP32).

RNode keeps its "EEPROM" in NVS (Arduino EEPROM library: namespace "eeprom",
blob "eeprom", 1024 bytes). Writing a ready EEPROM at install time replaces
`rnodeconf --rom` + `--firmware-hash`, so the board never shows
"Missing config" or "Firmware corrupt".

Layout (RNode_Firmware ROM.h / Device.h, ESP32: EEPROM_SIZE 1024, EEPROM_RESERVED 200):
  info area at 824 (=1024-200): product, model, hwrev, serial[4], made[4],
      md5 checksum[16] @0x0B, signature[128] @0x1B (left blank),
      info lock 0x73 @0x9B, Bluetooth enable 0x73 @0xB0,
      display blanking timeout (s) @0xB4 + "config set" 0x73 @0xB7
  firmware hash target at 728 (=1024-200-64-32)
"""
import hashlib
import os
import struct
import subprocess
import sys
import tempfile
import time

EEPROM_SIZE = 1024
EEPROM_OFFSET = EEPROM_SIZE - 200
FWHASH_OFFSET = EEPROM_SIZE - 200 - 64 - 32
LOCK_BYTE = 0x73
RNODE_MARK = b"RNode %02X%02X"


def is_rnode(app):
    return RNODE_MARK in app


def firmware_hash(app):
    """RNode compares against esp_partition_get_sha256(), i.e. the image's appended SHA-256."""
    if not app[23]:
        raise ValueError("RNode image has no appended SHA-256")
    return bytes(app[-32:])


CMD_DISP_BLNK = 0x64


def eeprom_bytes(app, product=0xC3, model=0xC8, hwrev=0x01, bluetooth=True, display_timeout=None):
    ee = bytearray(b"\xff" * EEPROM_SIZE)
    serial = int.from_bytes(hashlib.sha256(app[-32:] + os.urandom(8)).digest()[:4], "big")
    info = bytes([product, model, hwrev]) + struct.pack(">I", serial) + struct.pack(">I", int(time.time()))
    o = EEPROM_OFFSET
    ee[o:o + 11] = info
    ee[o + 0x0B:o + 0x0B + 16] = hashlib.md5(info).digest()
    ee[o + 0x9B] = LOCK_BYTE
    if bluetooth:
        ee[o + 0xB0] = LOCK_BYTE
    if display_timeout is not None:          # 0 = never, 1..255 s
        ee[o + 0xB4] = max(0, min(255, int(display_timeout)))
        ee[o + 0xB7] = LOCK_BYTE
    ee[FWHASH_OFFSET:FWHASH_OFFSET + 32] = firmware_hash(app)
    return bytes(ee)


def _ensure_gen():
    try:
        import esp_idf_nvs_partition_gen  # noqa: F401
    except ImportError:
        print("  installing esp-idf-nvs-partition-gen (one time)...")
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "esp-idf-nvs-partition-gen"],
                       check=True)


def nvs_image(app, size, **kw):
    """Complete NVS partition image of `size` bytes holding the RNode EEPROM."""
    _ensure_gen()
    with tempfile.TemporaryDirectory() as td:
        ee = os.path.join(td, "eeprom.bin")
        csv = os.path.join(td, "nvs.csv")
        out = os.path.join(td, "nvs.bin")
        open(ee, "wb").write(eeprom_bytes(app, **kw))
        with open(csv, "w") as f:
            f.write("key,type,encoding,value\n")
            f.write("eeprom,namespace,,\n")
            f.write(f"eeprom,file,binary,{ee}\n")
        r = subprocess.run([sys.executable, "-m", "esp_idf_nvs_partition_gen", "generate",
                            csv, out, hex(size)], capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(out):
            raise RuntimeError("NVS generation failed: " + (r.stderr or r.stdout))
        data = open(out, "rb").read()
    if len(data) != size:
        raise RuntimeError("NVS image has wrong size")
    return data


def set_display_timeout(port, seconds):
    """Change the screen-off timeout on a running RNode (same command as rnodeconf -t)."""
    import serial
    v = max(0, min(255, int(seconds)))
    ser = serial.Serial(port=port, baudrate=115200, timeout=0, rtscts=False, dsrdtr=False)
    time.sleep(2.5)
    ser.reset_input_buffer()
    frame = bytes([0xC0, CMD_DISP_BLNK]) + (bytes([0xDB, 0xDC]) if v == 0xC0 else
                                           bytes([0xDB, 0xDD]) if v == 0xDB else bytes([v])) + bytes([0xC0])
    ser.write(frame)
    ser.flush()
    time.sleep(3)          # let the board store it before the port closes
    try:
        ser.close()
    except Exception:
        pass


def ask_display_timeout(default=30):
    try:
        ans = input(f"RNode: turn the screen off after how many seconds? (0 = never, max 255) [{default}]: ").strip()
    except EOFError:
        ans = ""
    if not ans:
        return default
    try:
        return max(0, min(255, int(ans)))
    except ValueError:
        return default
