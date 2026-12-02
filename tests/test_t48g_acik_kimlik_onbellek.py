"""Tur 48-G — Açık siparişler kalem kimlik kümesi (tablo filtresi kataloğu / değer listesi): tek hesap + önbellek.

Kilitleri sabitler:
  1. KORUMA: kuyruk hesaplanmadıysa (kilitli / veri yok / kural kapalı) küme BOŞ — gövde satır döndürse bile (fiyatsız
     faturalı: fatura br sütunu hiç yüklenmemiş ama fatura durumu 'OK' → gövde eşleşir, liste 'veri-yok' der).
  2. Önbellek yetki kümesini PAYLAŞMAZ (firma yetkisi farklı iki kullanıcı, sıra fark etmeksizin).
  3. Önbellek veri değişince yenilenir (veri sürümü).
  4. Sonuç, liste ucunun TÜM satırlarıyla birebir aynı (tüm kuyruk / alt / kural + kuyruk tf'si).
Fikstür t47f (UYDURMA; elle).
"""
import pytest

from tests.test_t47f_acik_siparis import TOHUM, _x
from tests.test_t48e_acik_tablo_katalog import DEG, KAT, _degerler, _oturum


@pytest.fixture
def tohum(db_path, admin_client):
    _x(db_path, TOHUM)
    return db_path


def _eski_kume(conn, kuyruk, alt=None, kural=None, kuyruk_tf=()):
    """Kehanet: listenin TÜMÜ (durum hesaplandıysa) — Tur 48-E tanımı."""
    from app.services.analytics import acik_siparis as A
    d = A.liste(conn, None, None, kuyruk, alt, kural, False, None, limit=10 ** 9, offset=0, kuyruk_tf=kuyruk_tf)
    if d["durum"] != "hesaplandi":
        return set()
    return {r["item_id"] for r in d["satirlar"] if r.get("item_id") is not None}


def test_hesaplanmamis_kuyruk_bos_kume_govde_eslesse_bile(tohum, admin_client):
    from app.database import get_db
    from app.services.analytics import acik_siparis as A
    _x(tohum, "UPDATE order_items SET invoice_unit_price = NULL;")     # fatura br sütunu kapsamda HİÇ yok
    d = admin_client.get("/api/acik-siparisler/liste", params={"kuyruk": "fatura", "alt": "fiyatsiz"}).json()
    assert d["durum"] == "veri-yok" and d["toplam"] is None
    conn = get_db()
    try:
        k = A.kapsam(conn, None, None)
        govde, params = A._liste_sql(k, "fatura", "fiyatsiz", None)[:2]
        ham = {r[0] for r in conn.execute(f"SELECT item_id FROM ({govde})", params)}
        assert ham, "ön koşul: gövde kilit olmadan satır döndürür (koruma gerçekten bir şey korur)"
        assert A.kuyruk_kalem_kimlikleri(conn, None, None, "fatura", "fiyatsiz") == set()
        for kural in (None, "d", "e", "f"):                     # fatura br'ye dayanan kurallar kapalı
            assert A.kuyruk_kalem_kimlikleri(conn, None, None, "baglanti", None, kural) == \
                _eski_kume(conn, "baglanti", None, kural), kural
        assert A.kuyruk_kalem_kimlikleri(conn, None, None, "baglanti", None, "d") == set()
    finally:
        conn.close()
    # uçlar: değer listesi boş, katalogda her kaynak sütun "veri yok" (sızıntı yok)
    for sutun in ("buyer", "order_no", "invoice_no"):
        v, dd = _degerler(admin_client, sutun, kuyruk="fatura", alt="fiyatsiz")
        assert v == set() and not dd.get("bos"), sutun
    kat = admin_client.get(KAT, params={"kuyruk": "fatura", "alt": "fiyatsiz"}).json()["sutunlar"]
    assert {"buyer", "order_no", "supplier_name"} <= {s["anahtar"] for s in kat if s["veri_yok"]}


def test_onbellek_firma_yetkisi_paylasilmaz(tohum, admin_client):
    c1 = _oturum(admin_client, "g48firma", firmalar=[1])
    c2 = _oturum(admin_client, "g48firma2", firmalar=[2])
    for _ in range(2):                                   # admin önce / kısıtlı sonra — ve ikinci turda önbellekten
        assert _degerler(admin_client, "order_no", kuyruk="gecikmis")[0] == {"S-1", "S-3", "S-4"}
        assert _degerler(c1, "order_no", kuyruk="gecikmis")[0] == {"S-1"}
        assert _degerler(c2, "order_no", kuyruk="gecikmis")[0] == set()          # firma 2 veri tarihi 01.05 → yok
        fs = {"kuyruk": "fatura", "alt": "faturasiz"}                             # 102 S-2 (firma 1) · 207 S-3 (firma 2)
        assert _degerler(admin_client, "order_no", **fs)[0] == {"S-2", "S-3"}
        assert _degerler(c1, "order_no", **fs)[0] == {"S-2"}
        assert _degerler(c2, "order_no", **fs)[0] == {"S-3"}
        # bağlanma: kalem isabetleri yalnız firma 1'de (210 S-3 yapısal → kalem yok)
        assert _degerler(admin_client, "order_no", kuyruk="baglanti")[0] == {"S-1", "S-2"}
        assert _degerler(c2, "order_no", kuyruk="baglanti")[0] == set()
    for c in (c2, c1, admin_client):                     # ters sıra: kısıtlı önce
        assert _degerler(c, "buyer", kuyruk="fatura", alt="faturasiz")[0] == \
            {c1: {"HCAKIR"}, c2: {"EKAYA"}, admin_client: {"EKAYA", "HCAKIR"}}[c]
    vy = {s["anahtar"] for s in c1.get(KAT, params={"kuyruk": "gecikmis"}).json()["sutunlar"] if s["veri_yok"]}
    assert "buyer" not in vy and "invoice_no" in vy


def test_onbellek_veri_degisince_yenilenir(tohum, admin_client):
    assert _degerler(admin_client, "buyer", kuyruk="gecikmis")[0] == {"EKAYA", "MDEMIR"}
    _x(tohum, """INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type,
                     currency, exchange_rate, buyer) VALUES (9, 'S-9', 1, 2, '2026-06-01', '2026-06-01', 'PO001', 'TL',
                     NULL, 'YENIAD');
                 INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status,
                     received_qty, promised_date, unit) VALUES (901, 9, 1, 1, 10, 10, 'Hiç', 0, '2026-06-15', 'AD');""")
    assert _degerler(admin_client, "buyer", kuyruk="gecikmis")[0] == {"EKAYA", "MDEMIR", "YENIAD"}


def test_kume_liste_ile_birebir(tohum, admin_client):
    from app.database import get_db
    from app.services.analytics import acik_siparis as A
    conn = get_db()
    try:
        durumlar = [("gelecek", None, None), ("gecikmis", None, None)] + \
                   [("fatura", a, None) for a in A.FATURA_ALT] + [("baglanti", None, x) for x in (None,) + A.KURALLAR]
        for kuyruk, alt, kural in durumlar:
            for _ in range(2):                           # soğuk + önbellekten
                assert A.kuyruk_kalem_kimlikleri(conn, None, None, kuyruk, alt, kural) == \
                    _eski_kume(conn, kuyruk, alt, kural), (kuyruk, alt, kural)
        for kuyruk, tf in (("gecikmis", "kuyruk_gecikme:ge:20"), ("baglanti", "kuyruk_kural:in:c")):
            kk = A.kuyruk_kosullari(kuyruk, None, [tf])
            yeni = A.kuyruk_kalem_kimlikleri(conn, None, None, kuyruk, None, None, kk)
            assert yeni == _eski_kume(conn, kuyruk, None, None, kk), tf
            assert yeni != A.kuyruk_kalem_kimlikleri(conn, None, None, kuyruk), tf     # tf anahtarda: ayrı girdi
    finally:
        conn.close()
    r = admin_client.get(DEG, params={"sutun": "order_no", "kuyruk": "baglanti", "kural": "c"})
    assert r.status_code == 200, r.text


# ─── Tur 48-G2 (DOĞRULAMA-48B SARI-1): AYNI kullanıcı + AYNI veri sürümü — yalnız süzgeç/yetki boyutu değişir ──────────
# Yukarıdaki yetki testi iki AYRI kullanıcıyla koşar: kullanıcı kimliği (_ISTEYEN) ve oturum yazımı anahtarı zaten
# ayırdığından firma boyutu anahtardan çıksa da yeşil kalıyordu. Aşağıdakiler kullanıcıyı ve veri sürümünü SABİT tutar.

def _surum():
    """Etkin veri sürümü. Tohumdan sonraki İLK bağlantı açılışı sürümü bir kez ilerletir (ölçüldü: 8 → 9, sonraki
    açılışlar ilerletmez) — ön koşul ölçümü o ilk açılıştan SONRA alınır."""
    from app.database import get_db
    from app.services.analytics import icgoru as I
    get_db().close()
    return I.veri_surumu()


def test_onbellek_ayni_kullanici_ayni_surum_firma_yetkisi_daralinca_bayat_donmez(tohum, admin_client):
    """Yönetici önizlemesi (gecici_kapsam) gibi DB'ye yazmayan yolla firma yetkisi daralır/değişir: önbellekten önceki
    (geniş) küme dönmemeli. Her adım kendi bağlantısını açar (istek gibi: gölge görünümler o anki yetkiyle kurulur)."""
    from app.database import gecici_kapsam, get_db
    from app.services.analytics import acik_siparis as A

    def kume(izinli, kuyruk, alt=None):
        with gecici_kapsam(izinli):
            conn = get_db()
            try:
                return A.kuyruk_kalem_kimlikleri(conn, None, None, kuyruk, alt), _eski_kume(conn, kuyruk, alt)
            finally:
                conn.close()

    s0 = _surum()
    for sira in ((None, [1], [2], None), ([2], [1], None, [1])):        # geniş → dar ve dar → geniş / dar → dar
        sonuc = {}
        for izinli in sira:
            for kuyruk, alt in (("gecikmis", None), ("fatura", "faturasiz"), ("baglanti", None)):
                yeni, kehanet = kume(izinli, kuyruk, alt)
                assert yeni == kehanet, (sira, izinli, kuyruk)
                sonuc[(None if izinli is None else tuple(izinli), kuyruk)] = yeni
        # ön koşul: daraltma gerçekten kümeyi değiştirir (aksi hâlde test bir şey kilitlemez)
        assert sonuc[((1,), "gecikmis")] < sonuc[(None, "gecikmis")]
        assert sonuc[((1,), "fatura")] != sonuc[((2,), "fatura")] and sonuc[((1,), "fatura")] and sonuc[((2,), "fatura")]
    assert _surum() == s0, "ön koşul: veri sürümü test boyunca değişmedi (ayrımı yalnız firma boyutu yapıyor)"


def test_onbellek_ayni_kullanici_alan_suzgeci_satinalmaci_ayrilir(tohum, admin_client):
    """`?f=satinalmaci:` (Benim verilerim bandının süzgeç biçimi) — aynı kullanıcı, aynı veri sürümü, aynı kuyruk:
    süzgeç değişince önbellek önceki kümeyi dönmez; ikinci tur önbellekten aynı sonucu verir."""
    beklenen = {None: {"S-1", "S-3", "S-4"}, "satinalmaci:EKAYA": {"S-1", "S-3"}, "satinalmaci:MDEMIR": {"S-4"},
                "satinalmaci:HCAKIR": set()}                    # S-2 (HCAKIR) gecikmiş değil
    s0 = _surum()
    for _ in range(2):
        for f, kume in beklenen.items():
            q = {"kuyruk": "gecikmis", **({"f": f} if f else {})}
            assert _degerler(admin_client, "order_no", **q)[0] == kume, f
    fs = {"kuyruk": "fatura", "alt": "faturasiz"}                  # 102 S-2 (HCAKIR) · 207 S-3 (EKAYA)
    for f, kume in (("satinalmaci:HCAKIR", {"S-2"}), ("satinalmaci:EKAYA", {"S-3"}), (None, {"S-2", "S-3"})):
        assert _degerler(admin_client, "order_no", **fs, **({"f": f} if f else {}))[0] == kume, f
    assert _surum() == s0, "ön koşul: veri sürümü değişmedi"


def test_onbellek_ayni_kullanici_secim_ayrilir(tohum, admin_client):
    """`?secim=` — aynı kullanıcı, aynı veri sürümü: seçim değişince önbellek önceki kümeyi dönmez."""
    beklenen = {None: {"S-1", "S-3", "S-4"}, "siparis:1": {"S-1"}, "siparis:3|4": {"S-3", "S-4"},
                "siparis:2": set()}
    s0 = _surum()
    for _ in range(2):
        for secim, kume in beklenen.items():
            q = {"kuyruk": "gecikmis", **({"secim": secim} if secim else {})}
            assert _degerler(admin_client, "order_no", **q)[0] == kume, secim
    # Uçta kalem gövdesi (orders.kalem_sorgusu) seçimi İKİNCİ kez uygular → bayat küme uçtan görünmeyebilir (ölçüldü:
    # süzgeç SQL'i anahtardan çıkınca uç bölümü yeşil kaldı). Anahtarın kendisini kümenin kendisiyle kilitle.
    import contextvars
    from app.database import get_db
    from app.filters import secim_ayarla, secim_ayristir
    from app.services.analytics import acik_siparis as A

    def kume(ham, kuyruk, alt=None):
        def calis():
            secim_ayarla(secim_ayristir(ham) if ham else None)
            conn = get_db()
            try:
                return A.kuyruk_kalem_kimlikleri(conn, None, None, kuyruk, alt), _eski_kume(conn, kuyruk, alt)
            finally:
                conn.close()
        return contextvars.copy_context().run(calis)          # seçim bağlamı testin bağlamına sızmaz

    sonuc = {}
    for _ in range(2):
        for ham in (None, "siparis:1", "siparis:3|4", "siparis:2"):
            for kuyruk, alt in (("gecikmis", None), ("fatura", "faturasiz")):
                yeni, kehanet = kume(ham, kuyruk, alt)
                assert yeni == kehanet, (ham, kuyruk)
                sonuc[(ham, kuyruk)] = yeni
    assert sonuc[("siparis:1", "gecikmis")] < sonuc[(None, "gecikmis")], "ön koşul: seçim kümeyi daraltır"
    assert sonuc[("siparis:2", "gecikmis")] == set() and sonuc[("siparis:2", "fatura")]
    assert _surum() == s0, "ön koşul: veri sürümü değişmedi"
