#!/usr/bin/env python3
"""
One-click RNode provisioning for Heltec WiFi LoRa 32 V4 in the multiboot.
Fixes "Missing config" / "Firmware corrupt" on boards installed with an older
multiboot package, without reflashing (no --autoinstall). New installs write the
RNode EEPROM automatically and do not need this.

  python rnode_setup.py                 auto: find the board, provision, set hash
  python rnode_setup.py -p COM7         use this port
  python rnode_setup.py --slot 3        first switch the multiboot to slot 3 (RNode)
  python rnode_setup.py --model c9      another model code (default c8 = V4 with PA, 868 MHz)

Steps: installs rns if needed -> creates rnodeconf signing keys (once) ->
writes the device identity to EEPROM (--rom) -> reads the real firmware hash
from the board and stores it as the expected hash -> shows --info.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
KEYDIR = os.path.expanduser("~/.config/rnodeconf/firmware")
HASH_RE = re.compile(r"hash is:\s*([0-9a-f]{64})")


def say(msg):
    print("\n=== " + msg)


def die(msg):
    print("\nОШИБКА: " + msg)
    if os.name == "nt":
        input("\nНажми Enter, чтобы закрыть...")
    sys.exit(1)


def pip_install(*pkgs):
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", *pkgs])


def ensure_tools():
    try:
        import RNS  # noqa: F401
    except ImportError:
        say("Устанавливаю Reticulum (pip install rns)...")
        pip_install("rns")
    try:
        import serial  # noqa: F401
    except ImportError:
        pip_install("pyserial")


def rnodeconf_cmd():
    exe = shutil.which("rnodeconf")
    if exe:
        return [exe]
    return [sys.executable, "-m", "RNS.Utilities.rnodeconf"]


def run(args, check=True, timeout=120):
    cmd = rnodeconf_cmd() + args
    print("> rnodeconf " + " ".join(args))
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        die("rnodeconf не ответил вовремя. Проверь, что на плате запущен RNode.")
    out = (r.stdout or "") + (r.stderr or "")
    for ln in out.strip().splitlines():
        print("  " + ln)
    if check and r.returncode not in (0,):
        return out, r.returncode
    return out, r.returncode


def find_port(port):
    if port:
        return port
    from serial.tools import list_ports
    ports = list(list_ports.comports())
    esp = [p.device for p in ports if p.vid == 0x303A]
    if len(esp) == 1:
        return esp[0]
    cand = esp or [p.device for p in ports if p.vid is not None]
    if len(cand) == 1:
        return cand[0]
    if not cand:
        die("плата не найдена. Подключи её USB-кабелем с данными и запусти снова.")
    print("Найдено несколько портов:")
    for i, p in enumerate(cand, 1):
        print(f"  [{i}] {p}")
    sel = input("Номер порта платы: ").strip()
    try:
        return cand[int(sel) - 1]
    except (ValueError, IndexError):
        die("неверный выбор порта")


def switch_slot(port, slot):
    mb = os.path.join(HERE, "multiboot.py")
    if not os.path.exists(mb):
        die("--slot работает, только если скрипт лежит в папке мультибута рядом с multiboot.py")
    say(f"Переключаю мультибут на слот {slot}...")
    args = [sys.executable, mb]
    if port:
        args += ["-p", port]
    if subprocess.run(args + ["switch", str(slot)]).returncode != 0:
        die("не получилось переключить слот")
    time.sleep(6)


def wait_for_rnode(port, tries=6):
    for i in range(tries):
        out, rc = run([port, "--info"], check=False, timeout=60)
        low = out.lower()
        if "device connected" in low or "firmware version" in low or "eeprom" in low \
                or "device info" in low:
            return out
        time.sleep(3)
    die("RNode не отвечает на этом порту. Убедись, что на плате запущена прошивка RNode "
        "(для мультибута: --slot N).")


def write_hash_serial(port, hx):
    """Send the hash like rnodeconf does, but keep the port open long enough
    for the board to store all 32 bytes (rnodeconf closes it too early)."""
    import serial
    h = bytes.fromhex(hx)
    esc = h.replace(b"\xdb", b"\xdb\xdd").replace(b"\xc0", b"\xdb\xdc")
    ser = serial.Serial(port=port, baudrate=115200, bytesize=8, parity=serial.PARITY_NONE,
                        stopbits=1, xonxoff=False, rtscts=False, dsrdtr=False, timeout=0)
    time.sleep(2.5)
    ser.reset_input_buffer()
    ser.write(b"\xc0\x58" + esc + b"\xc0")
    ser.flush()
    for i in range(20, 0, -1):
        print(f"  сохраняю хеш... {i:2d} с ", end="\r", flush=True)
        try:
            ser.read(256)
        except Exception:
            pass
        time.sleep(1)
    print()
    try:
        ser.close()
    except Exception:
        pass


def common_prefix(a, b):
    n = 0
    for x, y in zip(a or "", b or ""):
        if x != y:
            break
        n += 1
    return n


def provisioned(info):
    low = info.lower()
    if "eeprom is invalid" in low or "not been provisioned" in low or "unprovisioned" in low:
        return False
    return "device info" in low


def main():
    ap = argparse.ArgumentParser(description="RNode provisioning for Heltec V4 multiboot")
    ap.add_argument("-p", "--port")
    ap.add_argument("--slot", type=int, help="multiboot slot with RNode (switches to it first)")
    ap.add_argument("--product", default="c3", help="product code (c3 = Heltec LoRa32 V4)")
    ap.add_argument("--model", default="c8", help="model code (c8 = V4 with PA, 868/915 MHz)")
    ap.add_argument("--hwrev", default="1")
    a = ap.parse_args()

    print("Настройка RNode для Heltec V4 (исправляет «Missing config»)")
    ensure_tools()

    if a.slot:
        switch_slot(a.port, a.slot)
    port = find_port(a.port)
    print(f"Порт: {port}")

    say("1/4 Ключи подписи rnodeconf")
    if os.path.isfile(os.path.join(KEYDIR, "signing.key")) and \
            os.path.isfile(os.path.join(KEYDIR, "device.key")):
        print("  ключи уже есть, пропускаю")
    else:
        run(["--key"], check=False)

    say("2/4 Проверяю плату")
    info = wait_for_rnode(port)

    if provisioned(info):
        print("  модель уже записана в EEPROM, пропускаю")
    else:
        say(f"3/4 Записываю модель в EEPROM (product {a.product}, model {a.model})")
        out, rc = run([port, "--rom", "--product", a.product, "--model", a.model,
                       "--hwrev", a.hwrev], check=False, timeout=180)
        if "already present" not in out.lower() and rc != 0:
            die("rnodeconf --rom завершился с ошибкой (вывод выше).")
        print("  жду перезапуска платы...")
        time.sleep(8)
        info = wait_for_rnode(port)
        if not provisioned(info):
            die("после --rom плата всё ещё не настроена. Пришли вывод выше.")

    say("4/4 Хеш прошивки")
    out, _ = run([port, "-L"], check=False)
    m = HASH_RE.search(out.lower())
    if not m:
        die("не удалось прочитать хеш прошивки с платы.")
    actual = m.group(1)
    out, _ = run([port, "-K"], check=False)
    m = HASH_RE.search(out.lower())
    target = m.group(1) if m else None
    # The board stores the hash byte by byte (one flash commit per byte). When
    # rnodeconf closes the USB port, the board can reset before all 32 bytes are
    # written. Repeat until the stored hash equals the real one: each run
    # continues where the previous one stopped.
    for attempt in range(1, 16):
        if target == actual:
            print("  хеш записан правильно")
            break
        print(f"  запись хеша, попытка {attempt} (записано {common_prefix(target, actual)}/64 символов)")
        write_hash_serial(port, actual)
        time.sleep(4)
        out, _ = run([port, "-K"], check=False)
        m = HASH_RE.search(out.lower())
        target = m.group(1) if m else None
    else:
        die("хеш так и не записался полностью. Пришли вывод выше.")

    say("Готово. Текущее состояние:")
    run([port, "--info"], check=False)
    print("\nНажми RST на плате. Надпись «Missing config» должна пропасть.")
    print("Частоту и мощность задаст Sideband / MeshChat при подключении.")
    if os.name == "nt":
        input("\nНажми Enter, чтобы закрыть...")


if __name__ == "__main__":
    main()
