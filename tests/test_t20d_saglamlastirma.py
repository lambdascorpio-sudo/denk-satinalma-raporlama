"""Tur 20-D — gece sağlamlaştırma (DURUM.md "Sonraki tura", Tur 19 sonu). Her madde önce KIRMIZI yazıldı.
Fixture UYDURMA (gerçek firma/ürün yok)."""
import sqlite3

from tests.test_t14e_veri_duzeltme import TOHUM, _q, _x


# ─── 1. Tamsayı listede birleştirme geri alma: `dusen` yalnız birleşik kayıt hâlâ listedeyse geri gelir ──────────

def _liste(db_path, lid):
    return [r[0] for r in _q(db_path, "SELECT kayit_id FROM kayitli_liste_kalemleri WHERE liste_id=? ORDER BY kayit_id",
                             (lid,))]


def test_tamsayi_liste_geri_alma_kullanicinin_cikardigi_kaydi_geri_getirmez(db_path, admin_client):
    """Liste 1 = {1,2,3}; 1←2,3 birleşince 2 ve 3 düşer (kalan zaten listede). Kullanıcı sonra kalanı (1) listeden
    çıkarırsa geri alma 2 ve 3'ü DİRİLTMEZ — kullanıcının çıkardığı grup sessizce listeye dönmez."""
    _x(db_path, TOHUM)
    r = admin_client.post("/api/veri-duzeltme/benzer/birlestir", json={"varlik": "tedarikci", "kalan_id": 1, "ids": [2, 3]})
    assert r.status_code == 200, r.text
    assert _liste(db_path, 1) == [1]
    c = admin_client.post("/api/listeler/1/cikar", json={"kayit_ids": [1]})
    assert c.status_code == 200 and c.json()["cikarilan"] == 1, c.text
    assert _liste(db_path, 1) == []
    g = admin_client.post("/api/veri-duzeltme/geri-al", json={"degisiklik_id": r.json()["degisiklik_id"]})
    assert g.status_code == 200, g.text
    assert _liste(db_path, 1) == []


def test_tamsayi_liste_geri_alma_iki_birlesen_tek_kaleme_ikisini_de_dondurur(db_path, admin_client):
    """Sınır: listede kalan YOK, iki birleşen var → biri taşınır, öteki düşer. Geri alma ikisini de döndürür (düşenin
    koşulu taşınanın geri dönüşünden ÖNCE sınanır)."""
    _x(db_path, TOHUM + "INSERT INTO kayitli_listeler(id, ad, tur, sahip_kullanici) VALUES(3, 'Iki', 'tedarikci', 1);"
                        "INSERT INTO kayitli_liste_kalemleri(liste_id, kayit_id) VALUES(3, 2), (3, 3);")
    r = admin_client.post("/api/veri-duzeltme/benzer/birlestir", json={"varlik": "tedarikci", "kalan_id": 1, "ids": [2, 3]})
    assert r.status_code == 200, r.text
    assert _liste(db_path, 3) == [1]
    g = admin_client.post("/api/veri-duzeltme/geri-al", json={"degisiklik_id": r.json()["degisiklik_id"]})
    assert g.status_code == 200, g.text
    assert _liste(db_path, 3) == [2, 3]
    assert _liste(db_path, 1) == [1, 2, 3]                 # kalan listede kaldıysa düşenler geri gelir (eski davranış)


# ─── 2. Yükleme geri alma: grubu değiştiren güncelleme geri dönünce liste anahtarı da eski gruba döner ─────────────

def test_yukleme_geri_alma_grubu_degistiren_guncellemede_liste_anahtari_eski_gruba_doner(admin_client, db_path):
    """Yükleme bir teklif satırını YERİNDE güncelleyip grubunu değiştirdi (ör. yeniden eşleme ürünü değiştirdi; burada
    aynı etki doğrudan SQL ile kurulur: satır kimliği aynı, damga bu yüklemenin). Kullanıcı yeni grubu listeye kaydetti.
    Geri alma satırı yedekteki gruba döndürür → listedeki anahtar da eski gruba döner (yetim/silinen kalmaz)."""
    from tests.test_t14f_veri_yonetimi import QH, QM, _yukle
    from tests.test_t19b_teklif_liste import _anahtarlar, _etiketler, _k, _kaydet, _liste_durumu, _veri_uygula
    _yukle(admin_client, QH, [["TG-1", "A1", "Uyd Ted", "Uyd Vida", 10, "01.03.2024"]], QM, "quotes")
    r2 = _yukle(admin_client, QH, [["TG-7", "A1", "Uyd Ted", "Uyd Vida", 30, "03.03.2024"]], QM,
                "quotes")["import_run_id"]                    # r2 öncesi yedek: TG-1 satırı (eski grup)
    qid, cid, pid = _q(db_path, "SELECT id, company_id, product_id FROM quotes WHERE internal_req_no='TG-1'")[0]
    c = sqlite3.connect(db_path)
    yeni_pid = c.execute("INSERT INTO products(code, name) VALUES ('UYD-2', 'Uyd Somun')").lastrowid
    c.execute("UPDATE quotes SET product_id=?, import_run_id=? WHERE id=?", (yeni_pid, r2, qid))
    c.commit()
    c.close()
    k_eski, k_yeni = _k(cid, "TG-1", pid), _k(cid, "TG-1", yeni_pid)
    lid = _kaydet(admin_client, "G", [k_yeni]).json()["id"]
    assert _anahtarlar(db_path, lid) == [k_yeni]
    sj, _uj = _veri_uygula(admin_client, {"islem": "geri_al", "run_id": r2})
    assert _q(db_path, "SELECT product_id FROM quotes WHERE id=?", (qid,)) == [(pid,)]     # satır eski gruba döndü
    assert _anahtarlar(db_path, lid) == [k_eski]
    assert _liste_durumu(admin_client, lid) == (1, 0, [k_eski])
    assert _etiketler(sj).get("liste teklif grubu") is None, sj["tablolar"]   # silinmedi, taşındı


def test_yukleme_geri_alma_eski_grup_listede_zaten_varsa_yeni_anahtar_duser(admin_client, db_path):
    """Liste hem eski hem yeni grubu tutuyorsa geri almadan sonra yeni anahtar düşer (aynı grup iki kez olmaz)."""
    from tests.test_t14f_veri_yonetimi import QH, QM, _yukle
    from tests.test_t19b_teklif_liste import _anahtarlar, _k, _kaydet
    _yukle(admin_client, QH, [["TG-1", "A1", "Uyd Ted", "Uyd Vida", 10, "01.03.2024"],
                              ["TG-1", "A1", "Uyd Ted", "Uyd Vida", 11, "01.03.2024"]], QM, "quotes")
    r2 = _yukle(admin_client, QH, [["TG-7", "A1", "Uyd Ted", "Uyd Vida", 30, "03.03.2024"]], QM,
                "quotes")["import_run_id"]
    (qid, cid, pid), _ikinci = _q(db_path, "SELECT id, company_id, product_id FROM quotes WHERE internal_req_no='TG-1' "
                                           "ORDER BY id")
    c = sqlite3.connect(db_path)
    yeni_pid = c.execute("INSERT INTO products(code, name) VALUES ('UYD-2', 'Uyd Somun')").lastrowid
    c.execute("UPDATE quotes SET product_id=?, import_run_id=? WHERE id=?", (yeni_pid, r2, qid))
    c.commit()
    c.close()
    k_eski, k_yeni = _k(cid, "TG-1", pid), _k(cid, "TG-1", yeni_pid)
    lid = _kaydet(admin_client, "G", [k_eski, k_yeni]).json()["id"]
    from tests.test_t19b_teklif_liste import _veri_uygula
    _veri_uygula(admin_client, {"islem": "geri_al", "run_id": r2})
    assert _anahtarlar(db_path, lid) == [k_eski]


# ─── 3. Büyük CSV: okuma ek belleği (tepe − sonuç) dosya boyutunun 3 katını geçmez; sonuç eski okuyucuyla aynı ───────

def _eski_csv_oku(icerik: bytes):
    """Tur 19 okuyucusunun birebir davranışı (karşılaştırma için): tüm metin StringIO + splitlines ile sezgi."""
    import csv
    import io
    from app.services.sources.excel import csv_metni, csv_ayraci
    metin = csv_metni(icerik)
    return [list(r) for r in csv.reader(io.StringIO(metin, newline=None), delimiter=csv_ayraci(metin))]


def _buyuk_csv(tmp_path, satir=25000):
    yol = tmp_path / "buyuk.csv"
    with open(yol, "w", encoding="utf-8-sig", newline="") as f:
        f.write("Sipariş No;Firma Kodu;Tedarikçi Adı;Malzeme Adı;Miktar;Fiyat;Tutar (TL, KDV dahil);Açıklama\r\n")
        for i in range(satir):
            f.write(f"S-{i};F{i % 14:02d};Uyd Tedarikçi {i % 300} Şti.;Uyd Vida M{i % 40};{i % 17 + 1};{i % 977},50;"
                    f"{i % 977 * 3},75;\"Açıklama, satır {i};\r\nikinci satır ığüşöç\"\r\n")
    return yol


def test_buyuk_csv_ek_bellek_dosyanin_uc_katini_gecmez(tmp_path):
    import os
    import tracemalloc
    from app.services.sources.excel import ExcelKaynak
    yol = _buyuk_csv(tmp_path)
    boyut = os.path.getsize(yol)
    tracemalloc.start()
    try:
        rows = ExcelKaynak(str(yol), ".csv", "buyuk.csv")._ham({})
        kalan, tepe = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(rows) == 25001 and rows[1][7] == "Açıklama, satır 0;\nikinci satır ığüşöç"
    assert (tepe - kalan) <= 3 * boyut, f"ek bellek {(tepe - kalan) / 1e6:.1f} MB, dosya {boyut / 1e6:.1f} MB"


def test_csv_okuyucu_eski_okuyucuyla_ayni_sonucu_verir(tmp_path):
    from app.services.sources.excel import csv_oku
    ornekler = [
        (_buyuk_csv(tmp_path, 300)).read_bytes(),
        b"a,b,c\n1,2,3\r\n4,5,6\r7,8,9",                       # karışık satır sonu
        "Kod;Ad\r\n\r\n1;\"x\ry\"\r\n2;ş\n".encode("cp1254"),    # boş satır, tırnak içi \r, ANSI
        b"\xef\xbb\xbfa\tb\n1\t2\n",                            # BOM + sekme
        b"", b"\n\n", b"tek\n",
        ("x;y\n" + "\n".join(f"{i};{i}" for i in range(5000))).encode(),     # sezgi örneği öneki aşar
    ]
    ornekler += [("Kod;Ad\r\n" + "\r\n" * 70000 + "".join(f"A{i};Şti “{i}”\r" for i in range(80))).encode("cp1254"),
                 "﻿a;b\r\n1;2\r\n".encode("utf-16"),
                 b"x,y\r\n" + b"1,2\r\n" * 40000]                 # 64 KB öneki aşan boş/ANSI/utf-16/büyük
    from app.services.sources.excel import csv_oku_dosya
    for n, b in enumerate(ornekler):
        assert csv_oku(b) == _eski_csv_oku(b), b[:40]
        yol = tmp_path / f"o{n}.csv"
        yol.write_bytes(b)
        assert csv_oku_dosya(str(yol)) == _eski_csv_oku(b), b[:40]
    import pytest
    bozuk = "Kod;Ad\r\nA1;Şti\r\n".encode("utf-8") + "A2;Şti\r\n".encode("cp1254")
    (tmp_path / "bozuk.csv").write_bytes(bozuk)
    with pytest.raises(UnicodeDecodeError):
        csv_oku_dosya(str(tmp_path / "bozuk.csv"))


# ─── 4 (sunucu yarısı). Yükleme kaydı `kalan_satir`: geri alınan yüklemenin damgalı satırı kalmaz ───────────────────

def test_run_detay_kalan_satir_geri_almadan_sonra_sifir(admin_client, db_path):
    from tests.test_t14f_veri_yonetimi import QH, QM, _yukle
    from tests.test_t19b_teklif_liste import _veri_uygula
    _yukle(admin_client, QH, [["TG-1", "A1", "Uyd Ted", "Uyd Vida", 10, "01.03.2024"]], QM, "quotes")
    r2 = _yukle(admin_client, QH, [["TG-2", "A1", "Uyd Ted", "Uyd Vida", 30, "03.03.2024"]], QM, "quotes")["import_run_id"]
    d = admin_client.get(f"/api/import/runs/{r2}", params={"ozet": "true"})
    assert d.status_code == 200, d.text
    assert d.json()["kalan_satir"] == 1 and d.json()["basliklar"] is None
    _veri_uygula(admin_client, {"islem": "geri_al", "run_id": r2})
    assert admin_client.get(f"/api/import/runs/{r2}", params={"ozet": "true"}).json()["kalan_satir"] == 0


# ─── 5. Sunucu aynı paketi (aynı kaynağı) ikinci kez yazmaz ──────────────────────────────────────────────────────

def test_paket_ayni_kaynak_ikinci_kez_uygulanmaz(admin_client, db_path):
    from tests.test_t18c_toplu_ice_aktarma import H_SIP, _kitap, _onayli, _paket, _sip, _uygula
    pj = _paket(admin_client, ("uyd.xlsx", _kitap([("Siparisler", [H_SIP] + _sip())])))
    kid = pj["kaynaklar"][0]["kaynak"]
    govde = _onayli(pj, kid)
    ilk = _uygula(admin_client, pj, govde)
    assert ilk["durum"] == "tamam", ilk
    run1 = ilk["kaynaklar"][0]["import_run_id"]
    once = _q(db_path, "SELECT COUNT(*) FROM import_runs WHERE dry_run=0")[0][0]
    ikinci = admin_client.post(f"/api/import/paket/{pj['paket']}/uygula", json={"kaynaklar": govde, "dry_run": False})
    assert ikinci.status_code == 409, ikinci.text[:400]
    det = ikinci.json()["detail"]
    assert det["kaynak"] == kid and det["import_run_id"] == run1 and "zaten uygulandı" in det["mesaj"]
    assert _q(db_path, "SELECT COUNT(*) FROM import_runs WHERE dry_run=0")[0][0] == once      # yeni yazım yok
    # kuru deneme (yazmaz) engellenmez
    assert _uygula(admin_client, pj, govde, dry_run=True)["dry_run"] is True


# ─── 8. Özet ek (ve içindeki `kilitli` listesi) seçim modunda yıl/firma süzgecinden bağımsız (18G kuralı) ───────────

from tests.test_t18g_secim_suzgec import _al, veri  # noqa: E402,F401  (fixture)


def test_ozet_ek_secimde_yil_firma_suzgeci_sonucu_degistirmez(veri):
    c, ted, firma = veri
    q = {"secim": "tedarikci:" + "|".join(map(str, ted))}
    tek = _al(c, "/api/analiz/ozet-ek", q)
    farklar = []
    for suzgec in ({"year": 2024}, {"year": 2025}, {"company_id": firma["02"]}, {"year": 2024, "company_id": firma["01"]}):
        o = _al(c, "/api/analiz/ozet-ek", {**q, **suzgec})
        farklar += [(str(suzgec), k) for k in tek if o.get(k) != tek.get(k)]
    assert farklar == [], farklar
    # kontrol: seçimsiz süzgeç sonucu değiştirir (eşitlik boş geçmiyor)
    assert _al(c, "/api/analiz/ozet-ek", {"year": 2024}) != _al(c, "/api/analiz/ozet-ek", {})
