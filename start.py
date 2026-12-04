#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ScoutTR — Tek tikla baslatici
=============================
Ne yapar:
  1. Python surumunu kontrol eder
  2. Eksik paketleri kurar (sorarsan)
  3. Bos bir port bulur
  4. Sunucuyu baslatir
  5. Tarayiciyi otomatik acar
  6. Telefondan erismek icin adresi yazar

Kullanim:  python start.py
"""
import os
import sys
import time
import socket
import subprocess
import webbrowser
import threading

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)

# Windows konsolunda Turkce karakter sorunu olmasin
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def line(char="=", n=58):
    print(char * n)


def title(txt):
    print()
    line()
    print("  " + txt)
    line()


def check_python():
    v = sys.version_info
    print(f"  Python: {v.major}.{v.minor}.{v.micro}")
    if v < (3, 8):
        print("\n  [!] Python 3.8 veya uzeri gerekiyor.")
        print("      https://python.org/downloads adresinden indir.")
        input("\n  Kapatmak icin Enter'a bas...")
        sys.exit(1)


def have(mod):
    try:
        __import__(mod)
        return True
    except Exception:
        return False


def install(mods, label):
    print(f"\n  {label} icin gerekli: {', '.join(mods)}")
    cevap = input("  Simdi kurulsun mu? (E/h): ").strip().lower()
    if cevap not in ("", "e", "evet", "y", "yes"):
        print("  Atlandi — bu ozellik kapali kalacak, program yine calisir.")
        return False
    for m in mods:
        print(f"    kuruluyor: {m} ...")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", m],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print(f"    [!] {m} kurulamadi. Internet baglantisini kontrol et.")
            print(f"        Elle denemek icin: pip install {m}")
            return False
    print("    tamam.")
    return True


def free_port(start=8000):
    for p in range(start, start + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", p))
                return p
            except OSError:
                continue
    return start


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return None


def main():
    title("ScoutTR — Futbol Analiz Programi")
    print("  Bu pencere ACIK KALMALI. Kapatirsan program durur.")
    check_python()

    # --- zorunlu degil ama onerilir
    eksik = []
    if not have("bs4"):
        eksik.append("beautifulsoup4")
    if not have("pywebpush") or not have("cryptography"):
        eksik += [m for m in ("pywebpush", "cryptography") if not have(m)]

    if eksik:
        title("Eksik paketler (opsiyonel)")
        print("  Program paketsiz de calisir.")
        print("  Ama su ozellikler kapali olur:")
        if not have("bs4"):
            print("    - Premier Lig sakatlik tablosu")
        if not have("pywebpush"):
            print("    - Telefon bildirimleri (push)")
        install(sorted(set(eksik)), "Bu ozellikler")

    # --- port bul
    port = free_port(int(os.environ.get("PORT", "8000")))

    # --- sunucuyu baslat
    title("Sunucu baslatiliyor")
    os.environ["PORT"] = str(port)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"

    log_path = os.path.join(BASE, "sunucu.log")
    log = open(log_path, "w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen([sys.executable, "server.py"], env=env,
                            stdout=log, stderr=subprocess.STDOUT)

    # hazir olana kadar bekle
    url = f"http://localhost:{port}"
    hazir = False
    for _ in range(60):
        if proc.poll() is not None:
            break
        try:
            import urllib.request
            with urllib.request.urlopen(url + "/api/status", timeout=2) as r:
                if r.status == 200:
                    hazir = True
                    break
        except Exception:
            time.sleep(0.5)

    if not hazir:
        print("\n  [!] Sunucu baslatilamadi.")
        print(f"      Hata kaydi: {log_path}")
        try:
            print("\n  --- son satirlar ---")
            print(open(log_path, encoding="utf-8", errors="replace").read()[-1200:])
        except Exception:
            pass
        input("\n  Enter'a bas...")
        sys.exit(1)

    print(f"  [OK] Calisiyor: {url}")

    ip = lan_ip()
    if ip:
        print(f"  [OK] Telefondan (ayni Wi-Fi): http://{ip}:{port}")

    print("\n  Ilk tarama 30-60 saniye surer (veriler indiriliyor).")
    print("  Sonrasi saniyeler icinde.")

    # tarayiciyi ac
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    title("HAZIR")
    print("  Tarayici acilmadiysa elle gir: " + url)
    print()
    print("  Kapatmak icin: Ctrl + C  (veya bu pencereyi kapat)")
    print()
    try:
        while proc.poll() is None:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        print("\n  Program durduruldu.")


if __name__ == "__main__":
    main()
