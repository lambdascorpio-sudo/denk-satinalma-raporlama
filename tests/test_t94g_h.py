"""Tur 94-G H paketi: H1 IP hata kovası + PBKDF2 eşzamanlılık sınırı · H2 fabrika sıfırlama parolası giriş kilidine
bağlı · H3 varsayılan şifre denetimi özet anahtarlı önbellekten · H4 bozuk zip üyesi 500 değil 400.
Tüm adlar/şifreler/dosyalar UYDURMADIR (kırmızı çizgi 2)."""
import io
import json
import secrets
import struct
import threading
import time
import zipfile

import openpyxl
import pytest

from app import auth, config
from app.services.sources.excel import ZIP_BOMBA_METNI

XLSX = "application/octet-stream"
SAYFA = "xl/worksheets/sheet1.xml"


def _giris(c, ad, sifre):
    return c.post("/api/auth/login", json={"username": ad, "password": sifre})


# ── H1: IP hata kovası ───────────────────────────────────────────────────────

def test_rastgele_adlarla_hatali_giris_ip_kovasina_takilir(client, monkeypatch):
    from app.routers import auth as rauth
    sayac = []
    gercek = rauth.verify_password
    monkeypatch.setattr(rauth, "verify_password", lambda *a: sayac.append(1) or gercek(*a))
    kodlar = [_giris(client, f"uyd-{secrets.token_hex(4)}", "Uyd-Yanlis-2026") for _ in range(auth.IP_HAK + 10)]
    assert [r.status_code for r in kodlar[:auth.IP_HAK - 1]] == [401] * (auth.IP_HAK - 1)
    assert all(r.status_code == 429 for r in kodlar[auth.IP_HAK - 1:])
    assert "bu cihazdan" in kodlar[-1].json()["detail"]
    assert len(sayac) == auth.IP_HAK                 # kova dolunca özet hesaplanmaz
    assert _giris(client, "admin", "admin123").status_code == 429     # ada bakmaz: doğru şifre de bekler
    assert len(sayac) == auth.IP_HAK


def test_basarili_giris_ip_kovasini_doldurmaz(client):
    for _ in range(auth.IP_HAK + 2):
        assert _giris(client, "admin", "admin123").status_code == 200
    assert _giris(client, "admin", "Uyd-Yanlis-2026").status_code == 401


# ── H1: PBKDF2 eşzamanlılık sınırı ───────────────────────────────────────────

def test_ayni_anda_en_cok_iki_ozet_hesabi(monkeypatch):
    durum = {"simdi": 0, "en_cok": 0}
    kilit = threading.Lock()

    def sahte(*a, **k):
        with kilit:
            durum["simdi"] += 1
            durum["en_cok"] = max(durum["en_cok"], durum["simdi"])
        time.sleep(0.3)
        with kilit:
            durum["simdi"] -= 1
        return b"\0" * 32
    monkeypatch.setattr(auth.hashlib, "pbkdf2_hmac", sahte)
    sonuc = []
    ts = [threading.Thread(target=lambda: sonuc.append(auth.hash_password("Uyd-Sifre-2026"))) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(sonuc) == 3
    assert durum["en_cok"] == auth.OZET_ESZAMANLI == 2


def test_bekleme_asilinca_429_ve_hak_geri_verilir(client, monkeypatch):
    monkeypatch.setattr(auth, "OZET_BEKLEME_SANIYE", 0.2)
    for _ in range(auth.OZET_ESZAMANLI):
        assert auth._ozet_siniri.acquire(timeout=5)
    try:
        with pytest.raises(auth.OzetMesgul):
            auth.verify_password("x", "tuz", auth.SAHTE_OZET)
        r = _giris(client, "admin", "admin123")
        assert r.status_code == 429 and r.json()["detail"] == auth.OZET_MESGUL_METNI
        assert not auth._ip_hata.get("testclient")       # denetlenemeyen deneme hata sayılmaz
    finally:
        for _ in range(auth.OZET_ESZAMANLI):
            auth._ozet_siniri.release()
    assert _giris(client, "admin", "admin123").status_code == 200


# ── H2: fabrika sıfırlama parolası giriş kilidine bağlı ──────────────────────

def test_fabrika_yanlis_parola_bes_kez_kilitler(admin_client, monkeypatch):
    from app.routers import settings_
    from tests.test_t14f_veri_yonetimi import PAROLA, _seed, _uygula
    _seed(admin_client)
    sayac = []
    gercek = settings_.verify_password
    monkeypatch.setattr(settings_, "verify_password", lambda *a: sayac.append(1) or gercek(*a))
    kodlar = [_uygula(admin_client, {"islem": "fabrika"}, parola=f"Uyd-Yanlis-{i}")[1].status_code
              for i in range(auth.GIRIS_HAK)]
    assert kodlar == [403] * (auth.GIRIS_HAK - 1) + [429]
    _sj, r = _uygula(admin_client, {"islem": "fabrika"}, parola=PAROLA)
    assert r.status_code == 429 and "dakika kilitli" in r.json()["detail"]
    assert len(sayac) == auth.GIRIS_HAK                  # kilitliyken parola denetlenmez
    assert _giris(admin_client, "admin", PAROLA).status_code == 429     # giriş ile aynı sayaç


# ── H3: varsayılan şifre denetimi önbellekli ─────────────────────────────────

def test_varsayilan_sifre_denetimi_ayni_ozette_hesap_yapmaz(admin_client, monkeypatch):
    sayac = []
    gercek = auth.verify_password
    monkeypatch.setattr(auth, "verify_password", lambda *a: sayac.append(1) or gercek(*a))
    tuz, ozet = auth.hash_password("admin123")
    assert auth.varsayilan_sifre_mi(tuz, ozet) is True
    assert auth.varsayilan_sifre_mi(tuz, ozet) is True
    assert len(sayac) == 1
    tuz2, ozet2 = auth.hash_password("Uyd-Baska-2026")
    assert auth.varsayilan_sifre_mi(tuz2, ozet2) is False
    assert len(sayac) == 2
    config.varsayilan_sifreli_hesaplar()
    n = len(sayac)
    assert config.varsayilan_sifreli_hesaplar() == []
    assert len(sayac) == n                               # ikinci çağrı hesap yapmaz


# ── H4: bozuk zip üyesi 400 ──────────────────────────────────────────────────

def _xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Sipariş No", "Tutar"])
    for i in range(30):
        ws.append([f"UYD-{i}", 10 + i])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _yalan_boyut(veri: bytes) -> bytes:
    """Merkez dizinde sayfa üyesinin açılmış boyutu 10 bayt yazılır (CRC tutmaz → BadZipFile)."""
    v = bytearray(veri)
    i = v.find(b"PK\x01\x02")
    while i >= 0:
        ad_uz = struct.unpack_from("<H", v, i + 28)[0]
        if bytes(v[i + 46:i + 46 + ad_uz]) == SAYFA.encode():
            struct.pack_into("<I", v, i + 24, 10)
            return bytes(v)
        i = v.find(b"PK\x01\x02", i + 4)
    raise AssertionError("sayfa üyesi yok")


def _bozuk_deflate(veri: bytes) -> bytes:
    """Sayfa üyesinin sıkıştırılmış verisi 0xFF ile doldurulur (geçersiz blok türü → zlib.error)."""
    v = bytearray(veri)
    with zipfile.ZipFile(io.BytesIO(veri)) as z:
        bilgi = z.getinfo(SAYFA)
    o = bilgi.header_offset
    ad_uz, ek_uz = struct.unpack_from("<HH", v, o + 26)
    bas = o + 30 + ad_uz + ek_uz
    v[bas:bas + bilgi.compress_size] = b"\xff" * bilgi.compress_size
    return bytes(v)


BOZUKLAR = {"yalan_boyut": _yalan_boyut, "bozuk_deflate": _bozuk_deflate}


@pytest.mark.parametrize("tur", list(BOZUKLAR))
def test_bozuk_zip_onizleme_400(admin_client, tur):
    r = admin_client.post("/api/import/preview", files={"file": ("bozuk.xlsx", BOZUKLAR[tur](_xlsx()), XLSX)},
                          data={"otomatik_baslik": "true"})
    assert r.status_code == 400, r.text[:300]
    assert r.json()["detail"] == ZIP_BOMBA_METNI


@pytest.mark.parametrize("tur", list(BOZUKLAR))
def test_bozuk_zip_uygula_400(admin_client, tur):
    r = admin_client.post("/api/import/apply", files={"file": ("bozuk.xlsx", BOZUKLAR[tur](_xlsx()), XLSX)},
                          data={"mapping_json": json.dumps({"order_no": 0, "amount_excl_tax": 1}),
                                "data_type": "orders", "mode": "merge", "replace_onay": "false", "dry_run": "false"})
    assert r.status_code == 400, r.text[:300]
    assert r.json()["detail"] == ZIP_BOMBA_METNI


def test_bozuk_zip_paket_hata_kaynagi(admin_client):
    r = admin_client.post("/api/import/paket", files=[("files", ("bozuk.xlsx", _yalan_boyut(_xlsx()), XLSX))])
    assert r.status_code == 200, r.text[:300]
    k = r.json()["kaynaklar"][0]
    assert k["durum"] == "hata" and k["nedenler"] == [ZIP_BOMBA_METNI]
