"""
Give every multiboot slot its own Bluetooth address.

All firmwares on one board read the same factory MAC, and ESP-IDF derives the
Bluetooth address as  base_mac[5] + 1  inside esp_read_mac() (case ESP_MAC_BT).
The phone therefore sees one device and keeps only one pairing for it, so every
switch between firmwares breaks the pairing. This module finds that single
`addi.n aX, aX, 1` in the ESP_MAC_BT branch of the app image and changes the
constant per slot, then fixes the image checksum and SHA-256.

The location is found without symbols:
  1. the log string "mac type is incorrect" (only used by esp_read_mac),
  2. the literal-pool word pointing at it and the l32r instructions loading it,
  3. within that function, the only  l8ui aX,aY,5 / addi.n aX,aX,K / s8i aX,aY,5
     sequence on a non-stack pointer (the BT case; the Ethernet case works on
     the stack copy).
If anything is ambiguous, the image is left unchanged.
"""
import hashlib
import re
import struct

MARK = b"mac type is incorrect"


def _segs(d):
    out, pos = [], 24
    for _ in range(d[1]):
        va, ln = struct.unpack("<II", d[pos:pos + 8])
        out.append((pos + 8, va, ln))
        pos += 8 + ln
    return out


def _f2v(S, off):
    for fo, va, ln in S:
        if fo <= off < fo + ln:
            return va + off - fo
    return None


def _code(S):
    return [(fo, va, ln) for fo, va, ln in S if 0x42000000 <= va < 0x44000000]


def _l32r_refs(d, S, lit_va, span=0x80000):
    out = []
    for fo, va, ln in _code(S):
        lo, hi = max(lit_va, va), min(va + ln, lit_va + span)
        for pc in range(lo, hi - 2):
            b = d[fo + pc - va: fo + pc - va + 3]
            if b[0] & 0x0F != 1:
                continue
            imm = b[1] | (b[2] << 8)
            tgt = (((pc + 3) & ~3) + ((0xFFFF0000 | imm) << 2)) & 0xFFFFFFFF
            if tgt == lit_va:
                out.append(pc)
    return out


def _mac5_sites(d, S, lo, hi):
    """l8ui aT,aS,5 ; addi.n aT,aT,K ; s8i aT,aS,5  with aS != a1."""
    out = []
    for fo, va, ln in _code(S):
        a, b = max(lo, va), min(hi, va + ln - 8)
        for pc in range(a, b):
            i = fo + pc - va
            x = d[i:i + 8]
            if x[0] & 0xF != 2 or x[1] >> 4 != 0 or x[2] != 5:
                continue
            t, s = x[0] >> 4, x[1] & 0xF
            if s == 1:
                continue
            if x[3] & 0xF != 0xB or (x[4] & 0xF) != t or (x[4] >> 4) != t:
                continue
            if x[5] & 0xF != 2 or x[5] >> 4 != t or x[6] >> 4 != 4 or (x[6] & 0xF) != s or x[7] != 5:
                continue
            k = x[3] >> 4
            out.append((i + 3, -1 if k == 0 else k))
    return out


def find_bt_offset_site(app):
    """Return (file_offset_of_addi_n, current_increment) or None."""
    d = app
    S = _segs(d)
    p = d.find(MARK)
    if p < 0 or d.find(MARK, p + 1) >= 0:
        return None
    while p > 0 and d[p - 1] != 0:
        p -= 1
    sva = _f2v(S, p)
    if sva is None:
        return None
    lits = [m.start() for m in re.finditer(re.escape(struct.pack("<I", sva)), d)]
    sites = set()
    for lf in lits:
        lva = _f2v(S, lf)
        if lva is None:
            continue
        for ref in _l32r_refs(d, S, lva):
            sites.update(_mac5_sites(d, S, ref - 0x300, ref + 0x400))
    sites = sorted(sites)
    if len(sites) != 1:
        return None
    return sites[0]


def fix_image(d):
    d = bytearray(d)
    pos, chk = 24, 0xEF
    for _ in range(d[1]):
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


def patch_bt_mac(app, slot_index):
    """Bluetooth address = factory MAC + 1 + slot_index (slot_index 0..5).
    Returns (image, message). Slot 0 keeps the stock address."""
    site = find_bt_offset_site(app)
    if site is None:
        return app, "Bluetooth address: not changed (pattern not found)"
    off, cur = site
    want = 1 + slot_index
    if cur == want:
        return app, f"Bluetooth address: factory MAC +{want}"
    if not 1 <= want <= 15 or cur not in range(1, 16):
        return app, "Bluetooth address: not changed (unexpected value)"
    d = bytearray(app)
    d[off] = (want << 4) | (d[off] & 0x0F)
    return fix_image(bytes(d)), f"Bluetooth address: factory MAC +{want}"
