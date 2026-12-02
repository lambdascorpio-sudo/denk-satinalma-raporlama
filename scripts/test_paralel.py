"""Tam pytest'i paralel koşar (~12 dk; sıralı ~50 dk). xdist kullanmaz: tests/conftest.py süreç başına tek anyio
portalı paylaşır, her parça AYRI süreçtir ve kendi --basetemp'ini alır.

  python scripts/test_paralel.py [--dosya-parca 8] [--detektor-parca 8] [--log <dizin>]

Firma yetki detektörü (tek dosya, test başına ~60 sn) TEST bazında bölünür; kalan dosyalar boyuta göre dengelenir.
Çıkış kodu: herhangi bir parça kırmızıysa kırmızı. Parça logları --log dizininde (varsayılan: %TEMP%/denk-pytest)."""
import argparse
import glob
import os
import subprocess
import sys
import tempfile
import time

DEPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YAVAS = ("detektor",)   # test bazında bölünecek dosya adı parçaları


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dosya-parca", type=int, default=8)
    ap.add_argument("--detektor-parca", type=int, default=8)
    # Tur 47 E: log + --basetemp kökü çalışma kopyasına özel — eşzamanlı iki çalışma kopyası aynı tmpN dizinini
    # paylaşıp birbirinin basetemp'ini silmesin (pytest basetemp'i oturum başında temizler).
    ap.add_argument("--log", default=os.path.join(tempfile.gettempdir(), "denk-pytest-" + os.path.basename(DEPO)))
    a = ap.parse_args()
    os.makedirs(a.log, exist_ok=True)

    dosyalar = sorted(glob.glob(os.path.join(DEPO, "tests", "test_*.py")), key=os.path.getsize, reverse=True)
    yavas = [f for f in dosyalar if any(y in os.path.basename(f) for y in YAVAS)]
    kalan = [f for f in dosyalar if f not in yavas]

    dugumler = []
    for f in yavas:
        out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", f],
                             cwd=DEPO, capture_output=True, text=True).stdout.splitlines()
        dugumler += [s.strip() for s in out if "::" in s]
    d = max(1, a.detektor_parca)
    parcalar = [dugumler[k::d] for k in range(d)] if dugumler else []
    ilk_dosya = len(parcalar)
    parcalar += [[] for _ in range(max(1, a.dosya_parca))]
    yuk = [0] * len(parcalar)
    for f in kalan:
        i = min(range(ilk_dosya, len(parcalar)), key=lambda k: yuk[k])
        parcalar[i].append(f)
        yuk[i] += os.path.getsize(f)

    t0 = time.time()
    surecler = []
    for i, p in enumerate(parcalar):
        if not p:
            continue
        log = open(os.path.join(a.log, f"parca-{i}.log"), "w", encoding="utf-8")
        cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--durations=5",
               f"--basetemp={os.path.join(a.log, f'tmp{i}')}"] + p
        surecler.append((i, subprocess.Popen(cmd, cwd=DEPO, stdout=log, stderr=subprocess.STDOUT), log, len(p)))
    kod = 0
    for i, pr, log, n in surecler:
        r = pr.wait()
        log.close()
        with open(os.path.join(a.log, f"parca-{i}.log"), encoding="utf-8", errors="replace") as fh:
            son = fh.read().strip().splitlines()[-1:]
        print(f"parça {i} ({n} öğe) çıkış={r} {son[0] if son else ''} [{int(time.time() - t0)} sn]", flush=True)
        kod = kod or r
    print(f"TOPLAM {int(time.time() - t0)} sn, çıkış={kod} · loglar: {a.log}")
    return kod


if __name__ == "__main__":
    sys.exit(main())
