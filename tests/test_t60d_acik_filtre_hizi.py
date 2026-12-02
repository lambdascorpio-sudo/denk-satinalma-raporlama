"""Tur 60-D — Açık siparişler filtre değer / katalog hızı: sonuç BİREBİR aynı kalır.

Kilitleri sabitler:
  1. EŞDEĞERLİK: yeni `kuyruk_degerleri` (liste() çağırmaz; kilit + gövde doğrudan) eski tanımla (liste(limit=1) / kuyruk
     4'te liste(tümü) → durum + satırlar) her kuyruk / alt / kural / kuyruk sütunu / tedarikçi / tf bileşiminde AYNI.
  2. KORUMA (`durum != 'hesaplandi'`): kuyruk hesaplanmadıysa (veri yok / kural kapalı / termin kilidi) değer listesi
     BOŞ — gövde satır döndürse bile.
  3. Bağlanma kuralları önbelleği: eski hesapla aynı; her çağrı taze kopya (dönen nesneyi değiştirmek önbelleği
     kirletmez); veri değişince yenilenir.
  4. Katalog 'veri yok' önbelleği: önbellekten gelen yanıt hesapla aynı; veri değişince yenilenir.
Fikstür t47f + t48d'nin ek kalemi (UYDURMA; elle).
"""
import pytest

from app.services import tablo_filtre as TF
from tests.test_t47f_acik_siparis import TOHUM, _x
from tests.test_t48d_acik_kuyruk_filtre import EK
from tests.test_t48e_acik_tablo_katalog import KAT


@pytest.fixture
def tohum(db_path, admin_client):
    _x(db_path, TOHUM)
    _x(db_path, EK)
    return db_path


def _eski_degerler(conn, year, company_id, kuyruk, alt, kural, supplier_id, sutun, ara, item_ids=None, kuyruk_tf=()):
    """Kehanet: Tur 60-D ÖNCESİ kuyruk_degerleri gövdesi (liste() üzerinden) — aynen."""
    from app.services.analytics import acik_siparis as A
    sut = A.kuyruk_sutunlari(kuyruk, alt)
    s, ifade, py = sut[sutun]
    diger = [x for x in kuyruk_tf if x.anahtar != sutun]
    python_mu = kuyruk == "baglanti"
    d = A.liste(conn, year, company_id, kuyruk, alt, kural, False, supplier_id, limit=10 ** 9 if python_mu else 1,
                offset=0, item_ids=item_ids, kuyruk_tf=diger)
    if d.get("durum") != "hesaplandi":
        return TF.deger_listesi(s, (), ara)
    if python_mu:
        return TF.deger_listesi(s, ((py(r), None) for r in d["satirlar"]), ara)
    k = A.kapsam(conn, year, company_id)
    govde, params = A._liste_sql(k, kuyruk, d.get("alt"), supplier_id, item_ids, diger)[:2]
    return TF.deger_listesi(s, ((r[0], None) for r in conn.execute(f"SELECT {ifade} FROM ({govde}) q", params)), ara)


def _durumlar(A):
    return ([("gelecek", a, None) for a in (None,) + A.GELECEK_ALT] + [("gecikmis", None, None)]
            + [("fatura", a, None) for a in (None,) + A.FATURA_ALT]
            + [("baglanti", None, x) for x in (None, "zz") + A.KURALLAR])


def _hepsi_esit(conn, A, **ek):
    n = 0
    for kuyruk, alt, kural in _durumlar(A):
        for sutun in A.kuyruk_sutunlari(kuyruk, alt):
            for ara in (None, "a"):
                for _ in range(2):                                   # soğuk + önbellekten
                    yeni = A.kuyruk_degerleri(conn, None, None, kuyruk, alt, kural, ek.get("supplier_id"), sutun, ara,
                                              item_ids=ek.get("item_ids"), kuyruk_tf=ek.get("kuyruk_tf", ()))
                    eski = _eski_degerler(conn, None, None, kuyruk, alt, kural, ek.get("supplier_id"), sutun, ara,
                                          item_ids=ek.get("item_ids"), kuyruk_tf=ek.get("kuyruk_tf", ()))
                    assert yeni == eski, (kuyruk, alt, kural, sutun, ara, ek)
                    n += 1
    return n


def test_degerler_eski_tanimla_birebir(tohum, admin_client):
    from app.database import get_db
    from app.services.analytics import acik_siparis as A
    conn = get_db()
    try:
        assert _hepsi_esit(conn, A) > 100
        dolu = [(k, a, x) for k, a, x in _durumlar(A) for s in A.kuyruk_sutunlari(k, a)
                if A.kuyruk_degerleri(conn, None, None, k, a, x, None, s, None)["degerler"]]
        assert {"gelecek", "gecikmis", "fatura", "baglanti"} <= {d[0] for d in dolu}, "ön koşul: boş olmayan listeler"
        _hepsi_esit(conn, A, supplier_id=1)
        _hepsi_esit(conn, A, item_ids={101, 104, 105, 201, 212})
        _hepsi_esit(conn, A, item_ids=set())
    finally:
        conn.close()


def test_degerler_kuyruk_tf_ile_birebir(tohum, admin_client):
    from app.database import get_db
    from app.services.analytics import acik_siparis as A
    conn = get_db()
    try:
        for kuyruk, alt, tf in (("gecikmis", None, "kuyruk_gecikme:ge:20"), ("baglanti", None, "kuyruk_kural:in:c"),
                                ("fatura", "fiyat", "kuyruk_tutar:ge:0"), ("gelecek", "tumu", "kuyruk_kalan:ge:4")):
            kk = A.kuyruk_kosullari(kuyruk, alt, [tf])
            for sutun in A.kuyruk_sutunlari(kuyruk, alt):
                for kural in ((None,) + A.KURALLAR if kuyruk == "baglanti" else (None,)):
                    assert A.kuyruk_degerleri(conn, None, None, kuyruk, alt, kural, None, sutun, None, kuyruk_tf=kk) == \
                        _eski_degerler(conn, None, None, kuyruk, alt, kural, None, sutun, None, kuyruk_tf=kk), \
                        (kuyruk, tf, sutun, kural)
    finally:
        conn.close()


def test_hesaplanmamis_kuyruk_deger_listesi_bos(tohum, admin_client):
    """Koruma: `durum != 'hesaplandi'` → değer listesi BOŞ, gövde satır döndürse bile (eski liste() kapısının yerine
    gelen _sql_kilidi / _baglanti_kilidi aynı şeyi korur)."""
    from app.database import get_db
    from app.services.analytics import acik_siparis as A
    _x(tohum, "UPDATE order_items SET invoice_unit_price = NULL;")     # fatura br sütunu kapsamda HİÇ yok
    conn = get_db()
    try:
        k = A.kapsam(conn, None, None)
        govde, params = A._liste_sql(k, "fatura", "fiyatsiz", None)[:2]
        assert conn.execute(f"SELECT COUNT(*) FROM ({govde})", params).fetchone()[0], \
            "ön koşul: gövde kilit olmadan satır döndürür (koruma gerçekten bir şey korur)"
        assert A.liste(conn, None, None, "fatura", "fiyatsiz")["durum"] == "veri-yok"
        for sutun in A.kuyruk_sutunlari("fatura", "fiyatsiz"):
            v = A.kuyruk_degerleri(conn, None, None, "fatura", "fiyatsiz", None, None, sutun, None)
            assert v["degerler"] == [] and not v["bos"], sutun
        kurallar = A.baglanti_kurallari(conn, k)
        assert kurallar["d"]["durum"] == "kapali" and kurallar["d"]["satirlar"] == []
        for sutun in A.kuyruk_sutunlari("baglanti"):                  # kapalı kural seçili → boş (açık kuralın satırı sızmaz)
            assert A.kuyruk_degerleri(conn, None, None, "baglanti", None, "d", None, sutun, None)["degerler"] == [], sutun
    finally:
        conn.close()
    # uç: liste ucunun deger_sutun yanıtı da boş
    d = admin_client.get("/api/acik-siparisler/liste", params={"kuyruk": "fatura", "alt": "fiyatsiz", "limit": 1,
                                                               "deger_sutun": "kuyruk_tutar"}).json()
    assert d["durum"] == "veri-yok" and d["degerler"]["degerler"] == []


def test_termin_kilidi_deger_listesi_bos(tohum, admin_client):
    from app.database import get_db
    from app.services.analytics import acik_siparis as A
    _x(tohum, "UPDATE order_items SET promised_date = NULL;")
    conn = get_db()
    try:
        assert A.liste(conn, None, None, "gecikmis")["durum"] != "hesaplandi"
        for kuyruk in ("gecikmis", "gelecek"):
            for sutun in A.kuyruk_sutunlari(kuyruk):
                assert A.kuyruk_degerleri(conn, None, None, kuyruk, None, None, None, sutun, None) == \
                    _eski_degerler(conn, None, None, kuyruk, None, None, None, sutun, None), (kuyruk, sutun)
                assert A.kuyruk_degerleri(conn, None, None, kuyruk, None, None, None, sutun, None)["degerler"] == []
    finally:
        conn.close()


def test_baglanti_kurallari_onbellegi_taze_kopya_ve_surum(tohum, admin_client):
    from app.database import get_db
    from app.services.analytics import acik_siparis as A
    conn = get_db()
    try:
        k = A.kapsam(conn, None, None)
        ilk = A.baglanti_kurallari_onbellekli(conn, k)
        assert ilk == A.baglanti_kurallari(conn, k)
        ikinci = A.baglanti_kurallari_onbellekli(conn, k)            # önbellekten
        assert ikinci == ilk and ikinci is not ilk
        acik = [x for x in A.KURALLAR if ikinci[x]["satirlar"]]
        assert acik, "ön koşul: en az bir kuralın satırı var"
        ikinci[acik[0]]["satirlar"][0]["ham"] = {"kirli": 1}         # ham_ekle gibi değiştir
        ikinci[acik[0]]["satirlar"].clear()
        assert A.baglanti_kurallari_onbellekli(conn, k) == ilk          # önbellek kirlenmedi
    finally:
        conn.close()
    _x(tohum, "UPDATE order_items SET invoice_unit_price = NULL;")     # veri değişti → d/f kapanır
    conn = get_db()
    try:
        k = A.kapsam(conn, None, None)
        yeni = A.baglanti_kurallari_onbellekli(conn, k)
        assert yeni == A.baglanti_kurallari(conn, k) and yeni["d"]["durum"] == "kapali"
    finally:
        conn.close()


def test_katalog_onbellegi_hesapla_ayni_ve_veriyle_yenilenir(tohum, admin_client):
    from app.services.analytics import icgoru as I
    for kuyruk, alt in (("fatura", "fiyatsiz"), ("baglanti", None), ("gecikmis", None)):
        I.onbellek_temizle()
        soguk = admin_client.get(KAT, params={"kuyruk": kuyruk, **({"alt": alt} if alt else {})}).json()
        sicak = admin_client.get(KAT, params={"kuyruk": kuyruk, **({"alt": alt} if alt else {})}).json()
        assert soguk == sicak, kuyruk
    once = {s["anahtar"] for s in admin_client.get(KAT, params={"kuyruk": "fatura", "alt": "fiyatsiz"}).json()["sutunlar"]
            if s["veri_yok"]}
    assert "order_no" not in once
    _x(tohum, "UPDATE order_items SET invoice_unit_price = NULL;")     # kuyruk 'veri-yok' → küme boş → hepsi veri yok
    sonra = {s["anahtar"] for s in admin_client.get(KAT, params={"kuyruk": "fatura", "alt": "fiyatsiz"}).json()["sutunlar"]
             if s["veri_yok"]}
    assert "order_no" in sonra
