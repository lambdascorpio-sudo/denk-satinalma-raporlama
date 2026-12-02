"""
Tur 21-A — toplu içe aktarma YÜK ölçümü (100 dosya). pytest bunu TOPLAMAZ (ad test_ ile başlamıyor).
Tüm veri UYDURMA ve tohumlu; dosyalar ve veritabanı GEÇİCİ dizinde (%TEMP%) — gerçek veriye dokunmaz, sunucu açmaz
(süreç içi TestClient).

Kullanım (proje kökünden):
  python tests/perf_toplu_21a.py [--kucuk 97] [--buyuk 30000,60000,149281] [--uygula] [--out X.json]

Ölçülen: paket önizlemesi (POST /paket — dosya başı önizleme + tür kümeleme + birleşik sağlama + mükerrer), bunun içinde
kümeleme (`_turler`) ve tür hesabı (`_tur_hesabi`) süresi; önbellekten yeniden getirme; isteğe bağlı gerçek uygulama
(tür kararı, mukerrer_secim=atla). Bellek: süreç tepe çalışma kümesi (Windows PeakWorkingSetSize) — mutlak değer.
"""
import argparse
import ctypes
import io
import json
import os
import random
import sys
import tempfile
import time

KOK = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if KOK not in sys.path:
    sys.path.insert(0, KOK)

H = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Malzeme Kodu", "Onay Tarihi", "Miktar",
     "Birim Fiyat", "Net Tutar", "Para Birimi"]


def _tepe_mb() -> float:
    if os.name != "nt":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0

    class PMC(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
    c = PMC()
    c.cb = ctypes.sizeof(PMC)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    k32.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(PMC), ctypes.c_ulong]
    k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return c.PeakWorkingSetSize / 1048576.0


def _satir(rnd, no, i):
    m = rnd.randint(1, 50)
    f = round(rnd.uniform(1, 500), 2)
    return [no, f"{rnd.randint(1, 3):02d}", f"Uyd Tedarik {i % 40} Ltd. Şti.", f"Uyd Parça {i % 900}",
            f"UP-{i % 900:04d}", "05.01.2026", m, f, round(m * f, 2), "TRY"]


def _xlsx(satirlar):
    import openpyxl
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet("Sayfa1")
    ws.append(H)
    for r in satirlar:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def uret(kucuk: int, buyukler, tohum: int = 21):
    """Küçük dosyalar (1–400 satır; %10'u bir öncekiyle çakışır — kümülatif hafta) + büyükler (her biri bir öncekinin
    son %20'sini yineler). Sipariş başına 1–3 kalem."""
    rnd = random.Random(tohum)
    dosyalar, sayac = [], 0

    def siparisler(n, onek):
        nonlocal sayac
        out = []
        while len(out) < n:
            sayac += 1
            for _ in range(rnd.randint(1, 3)):
                out.append(_satir(rnd, f"{onek}-{sayac}", sayac))
        return out[:n]
    onceki = []
    for i in range(kucuk):
        n = 1 if i == 0 else rnd.randint(1, 400)
        s = siparisler(n, "UYD-K")
        if onceki and rnd.random() < 0.1:
            s = onceki[-min(len(onceki), 20):] + s
        dosyalar.append((f"kucuk-{i + 1:03d}.xlsx", _xlsx(s), len(s)))
        onceki = s
    onceki = []
    for j, n in enumerate(buyukler):
        s = siparisler(n, "UYD-B")
        if onceki:
            s = onceki[-len(onceki) // 5:] + s[: n - len(onceki) // 5]
        dosyalar.append((f"buyuk-{j + 1}.xlsx", _xlsx(s), len(s)))
        onceki = s
    return dosyalar


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kucuk", type=int, default=97)
    ap.add_argument("--buyuk", default="30000,60000,149281")
    ap.add_argument("--uygula", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()
    buyukler = [int(x) for x in a.buyuk.split(",") if x.strip()]
    gecici = tempfile.mkdtemp(prefix="denk21a-")
    import app.database as database
    database.DB_PATH = os.path.join(gecici, "yuk.db")
    import app.routers.import_ as imp
    imp.ANALIZ_ISITMA = False
    import app.routers.import_paket as ip
    sure = {"_turler": 0.0, "_tur_hesabi": 0.0}

    def olc(ad, f):
        def sar(*x, **k):
            t = time.perf_counter()
            try:
                return f(*x, **k)
            finally:
                sure[ad] += time.perf_counter() - t
        return sar
    ip._turler = olc("_turler", ip._turler)
    ip._tur_hesabi = olc("_tur_hesabi", ip._tur_hesabi)

    t0 = time.perf_counter()
    dosyalar = uret(a.kucuk, buyukler)
    uretim = time.perf_counter() - t0
    from fastapi.testclient import TestClient
    from app.main import app
    sonuc = {"dosya": len(dosyalar), "satir": sum(d[2] for d in dosyalar),
             "bayt_mb": round(sum(len(d[1]) for d in dosyalar) / 1048576, 1), "uretim_sn": round(uretim, 1)}
    with TestClient(app) as c:
        # Tur 94-C: kurulum yapılmış sayılır (TestClient yerel istek değil → kurulum öncesi varsayılan hesap girişi 403)
        k = database.get_db()
        k.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('kurulum', '{\"perf\": true}')")
        k.commit()
        k.close()
        c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        c.post("/api/auth/change-password", json={"old_password": "admin123", "new_password": "Perf-Sifre-2026"})
        tepe0 = _tepe_mb()
        t = time.perf_counter()
        r = c.post("/api/import/paket", files=[("files", (ad, v, "application/octet-stream")) for ad, v, _n in dosyalar])
        sonuc["onizleme_sn"] = round(time.perf_counter() - t, 2)
        assert r.status_code == 200, r.text[:500]
        pj = r.json()
        sonuc["kumeleme_sn"] = round(sure["_turler"] - sure["_tur_hesabi"], 2)
        sonuc["tur_hesabi_sn"] = round(sure["_tur_hesabi"], 2)
        sonuc["tepe_mb_once"] = round(tepe0, 0)
        sonuc["tepe_mb_onizleme"] = round(_tepe_mb(), 0)
        t = time.perf_counter()
        c.get(f"/api/import/paket/{pj['paket']}")
        sonuc["yeniden_getir_sn"] = round(time.perf_counter() - t, 2)
        sonuc["turler"] = [{"veri_turu": x["veri_turu"], "dosya": x["dosya_sayisi"], "farkli": x["farkli_dosya"],
                            "toplam_satir": x["toplam_satir"], "mukerrer": {k: v for k, v in x["mukerrer"].items()
                                                                           if k != "ornekler"},
                            "carpim": {k: x["saglama"]["carpim"].get(k) for k in ("tutan", "toplam")}}
                           for x in pj["turler"]]
        sonuc["kaynak_durum"] = {d: pj["ozet"][d] for d in ("hazir", "onay_bekler", "atlandi", "hata")}
        if a.uygula:
            t = time.perf_counter()
            karar = [{"veri_turu": x["veri_turu"], "mapping": x["esleme"]["mapping"], "gerekce": "yuk testi"}
                     for x in pj["turler"]]
            u = c.post(f"/api/import/paket/{pj['paket']}/uygula", json={"turler": karar})
            sonuc["uygula_sn"] = round(time.perf_counter() - t, 1)
            uj = u.json()
            sonuc["uygula"] = {"http": u.status_code, "durum": uj.get("durum"), "turler": uj.get("turler")}
            sonuc["tepe_mb_uygula"] = round(_tepe_mb(), 0)
    print(json.dumps(sonuc, ensure_ascii=False, indent=1))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(sonuc, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
