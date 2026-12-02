"""Tur 19C ek — Türkçe Excel'in CSV çıktısı (noktalı virgül ayraç, BOM, ondalık virgül, gg.aa.yyyy tarih).

Kök neden: TEK CSV okuyucusu (`ExcelKaynak._ham`) ayracı virgüle sabitlemişti — önizleme, paket ve uygulama aynı
okuyucudan geçtiği için noktalı virgüllü dosya her yolda tek sütun okunuyor, tür puanı 0 çıkıyordu (paket: atlandı).
Düzeltme: `csv_oku` ayraç sezgisi (virgül / noktalı virgül / sekme; sütun tutarlılığı) + BOM'suz geçersiz utf-8'de cp1254.
Ayrıca 19C ek 2: tür kanıtında alan Türkçe etiketiyle (ham anahtar yok). Uydurma fixture; gerçek firma/ürün adı YOK.
"""
import csv
import io
import sqlite3

from app.services.sources.excel import csv_ayraci, csv_oku

H = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Onay Tarihi", "Miktar", "Birim Fiyat", "Tutar",
     "Para Birimi"]
SATIR = [[f"UYD-NV-{i}", "01", f"Uyd Tedarik {i % 2} Ltd. Şti.", f"Uyd Parça {i}", f"0{i + 1}.03.2026", str(i + 2),
          f"{i + 10},50", f"{(i + 2) * (i + 10.5):.2f}".replace(".", ","), "TRY"] for i in range(3)]


def _metin(rows, ayrac):
    s = io.StringIO()
    csv.writer(s, delimiter=ayrac, lineterminator="\r\n").writerows(rows)
    return s.getvalue()


def turk_excel_csv(rows=None):
    """Türkçe Excel "CSV UTF-8": noktalı virgül, BOM, CRLF, ondalık virgül."""
    return _metin([H] + (rows or SATIR), ";").encode("utf-8-sig")


def _eski_okuyucu(icerik: bytes):
    """Düzeltme öncesi okuyucunun birebiri (utf-8-sig, virgül) — virgüllü dosyada davranış değişmemeli."""
    with io.TextIOWrapper(io.BytesIO(icerik), encoding="utf-8-sig") as f:
        return [list(r) for r in csv.reader(f)]


def test_ayrac_sezgisi_noktali_virgul_bom_ondalik_virgul():
    rows = csv_oku(turk_excel_csv())
    assert rows[0] == H                                      # BOM başlığa yapışmadı, 9 sütun
    assert rows[1][6] == "10,50" and rows[1][4] == "01.03.2026"
    assert all(len(r) == len(H) for r in rows)
    assert csv_ayraci(_metin([H] + SATIR, ";")) == ";"
    assert csv_ayraci(_metin([H] + SATIR, "\t")) == "\t"


def test_virgullu_dosyada_eski_davranis_aynen():
    rows = [H] + [[*r[:6], r[6].replace(",", "."), r[7], r[8]] for r in SATIR] + [["UYD-X", "01", "Uyd; Noktalı", "çok\nsatırlı", "", "", "", "", ""]]
    for bom in ("utf-8-sig", "utf-8"):
        icerik = _metin(rows, ",").encode(bom)
        assert csv_oku(icerik) == _eski_okuyucu(icerik)
    # ondalık virgüllü değer tırnaklı (virgüllü dosya) — ayraç virgül kalır
    assert csv_ayraci(_metin([H] + SATIR, ",")) == ","


def test_turkce_windows_kod_sayfasi_bomsuz():
    icerik = _metin([H] + SATIR, ";").encode("cp1254")
    rows = csv_oku(icerik)
    assert rows[0] == H and rows[1][2] == "Uyd Tedarik 0 Ltd. Şti."


def test_tek_dosya_onizleme_turu_tanir(admin_client):
    r = admin_client.post("/api/import/preview", files={"file": ("uyd-tr.csv", turk_excel_csv(), "text/csv")},
                          data={"sheet": "", "otomatik_baslik": "true"})
    assert r.status_code == 200, r.text[:300]
    j = r.json()
    assert j["headers"] == H
    assert j["total_rows"] == 3
    assert j["suggested_mappings"]["orders"]["order_no"] == 0


def test_paket_tanir_uygular_ondalik_virgul_ve_tarih(admin_client, db_path):
    r = admin_client.post("/api/import/paket", files=[("files", ("uyd-tr.csv", turk_excel_csv(), "text/csv"))])
    assert r.status_code == 200
    k = r.json()["kaynaklar"][0]
    assert k["durum"] == "hazir", k["nedenler"]
    assert k["tur"]["veri_turu"] == "orders" and k["tur"]["puan"] > 0
    # 19C ek 2: kanıt satırı Türkçe alan etiketi taşır, ham alan anahtarı değil
    kanit = " ".join(k["tur"]["kanit"])
    assert "Sipariş No → Sipariş No" in kanit and "order_no" not in kanit
    j = admin_client.post(f"/api/import/paket/{r.json()['paket']}/uygula", json={
        "dry_run": False, "kaynaklar": [{"kaynak": k["kaynak"], "veri_turu": "orders", "mapping": k["esleme"]["mapping"]}]}).json()
    assert j["durum"] == "tamam", j
    assert j["kaynaklar"][0]["inserted"] == 3
    with sqlite3.connect(db_path) as c:
        po = c.execute("SELECT approval_date FROM purchase_orders WHERE order_no = 'UYD-NV-0'").fetchone()
        fiyat = c.execute("SELECT unit_price FROM order_items oi JOIN purchase_orders p ON p.id = oi.order_id "
                          "WHERE p.order_no = 'UYD-NV-0'").fetchone()
    assert po[0].startswith("2026-03-01")
    assert fiyat[0] == 10.5


def test_kanit_turkce_etiket_her_aday_turde(admin_client):
    """Virgüllü dosya (okuyucudan bağımsız): her aday türün kanıtında "başlık → Türkçe alan etiketi"."""
    icerik = _metin([H] + [[*r[:6], r[6].replace(",", "."), r[7].replace(",", "."), r[8]] for r in SATIR], ",").encode()
    r = admin_client.post("/api/import/preview", files={"file": ("uyd.csv", icerik, "text/csv")},
                          data={"sheet": "", "otomatik_baslik": "true"})
    oneri = r.json().get("tur_onerisi") or {}
    oklu = [m for a in oneri.get("adaylar", []) for m in a.get("kanit", []) if " → " in m]
    assert oklu, oneri
    for m in oklu:
        alan = m.split(" → ", 1)[1].rsplit(" (", 1)[0]
        assert "_" not in alan and alan[:1].isupper(), m


# ─── Tur 19E: DENETIM-19C bulguları B2 · B5 · B6 ─────────────────────────────────────────────────────────────────────
import pytest  # noqa: E402

UTF8_GOVDE = _metin([H] + SATIR, ";").encode("utf-8")           # "Ltd. Şti." → geçerli utf-8 çok baytlı dizi var
CP_SATIR = "UYD-NV-9;01;Uyd Tedarik Ltd. Şti.;Uyd Parça 9;01.03.2026;2;10,50;21,00;TRY\r\n".encode("cp1254")


def test_b2_karisik_kodlama_cp1254e_dusmez_okuma_hatasi():
    """utf-8 dosyanın sonuna tek cp1254 satır (birleştirilmiş dışa aktarım): eskiden tüm dosya cp1254 çözülüp
    'Å\x9eti' mojibake'i sessizce yazılıyordu. Geçerli utf-8 çok baytlı dizi varken cp1254'e düşülmez → okuma hatası."""
    for icerik in (UTF8_GOVDE + CP_SATIR, b"\xef\xbb\xbf" + UTF8_GOVDE + CP_SATIR):
        with pytest.raises(UnicodeDecodeError):
            csv_oku(icerik)
    # ASCII başlık (ERP çıktısı) — denetimdeki sessiz yol
    ascii_h = ";".join(["Siparis No", "Firma Kodu", "Tedarikci Adi"]).encode() + b"\r\n"
    with pytest.raises(UnicodeDecodeError):
        csv_oku(ascii_h + "A1;01;Uyd Ltd. Şti.\r\n".encode("utf-8") + "A2;01;Uyd Ltd. Şti.\r\n".encode("cp1254"))


def test_b2_saf_cp1254_okunur_tanimsiz_bayt_hata():
    rows = csv_oku(_metin([H] + SATIR, ";").encode("cp1254"))
    assert rows[1][2] == "Uyd Tedarik 0 Ltd. Şti."
    with pytest.raises(UnicodeDecodeError):                     # 0x81 cp1254'te tanımsız → 'replace' ile sessiz '?' değil
        csv_oku("Kod;Ad\r\nA1;Şti\r\n".encode("cp1254") + b"A2;x\x81y\r\n")


def test_b2_karisik_kodlama_paket_kaynagi_okunamadi(admin_client, db_path):
    r = admin_client.post("/api/import/paket", files=[("files", ("uyd-karisik.csv", UTF8_GOVDE + CP_SATIR, "text/csv"))])
    assert r.status_code == 200, r.text[:300]
    k = r.json()["kaynaklar"][0]
    assert k["durum"] == "hata" and "okunamadı" in k["nedenler"][0], k
    with sqlite3.connect(db_path) as c:
        assert c.execute("SELECT count(*) FROM suppliers WHERE name LIKE '%Å%'").fetchone()[0] == 0


def test_b6_utf16_bomlu_unicode_metin():
    metin = "Sipariş No\tFirma\tTutar\r\nA1\t01\t10,50\r\n"
    for kod in ("utf-16", "utf-16-be"):
        icerik = metin.encode(kod) if kod == "utf-16" else b"\xfe\xff" + metin.encode(kod)
        rows = csv_oku(icerik)
        assert rows == [["Sipariş No", "Firma", "Tutar"], ["A1", "01", "10,50"]], (kod, rows)


def test_b5_tek_eksik_alanli_satir_noktali_virgulu_bozmaz():
    """';' dosyası, başlıkta 'Tutar (TL, KDV dahil)', her satırda tek ondalık virgül, bir satırda son alan eksik:
    virgül her satırda 2 sütun verip 'tam tutarlı' görünüyordu → tüm dosya çöp sütun. Çoğunluk tutarlıysa çok sütunlu kazanır."""
    b = ("Kod;Firma;Tutar (TL, KDV dahil);Not\r\nA1;01;10,50;x\r\nA2;01;11,75;y\r\nA3;01;12,25\r\n").encode("utf-8")
    assert csv_ayraci(b.decode()) == ";"
    rows = csv_oku(b)
    assert rows[0] == ["Kod", "Firma", "Tutar (TL, KDV dahil)", "Not"] and rows[3] == ["A3", "01", "12,25"]


def test_denetim19e_o1_ansi_tirnakli_buyuk_harf_okunur():
    """DENETIM-19E O1: saf cp1254 dosyada büyük Türkçe harf + ” ’ ° tesadüfen geçerli utf-8 dizisi olur; dosya yine ANSI okunur."""
    from app.services.sources.excel import csv_metni
    metin = "Tedarikçi;Not\r\n“GÜVENÇ” A.Ş.;ÖZGÜR’ÜN 5° şişe\r\nDeğirmen Ltd. Şti.;ığüşöç\r\n"
    assert csv_metni(metin.encode("cp1254")) == metin


def test_denetim19e_o1_bozuk_utf8_hala_hata():
    """O1 düzeltmesi B2'yi geri açmaz: çoğu geçerli utf-8, tek bozuk bayt → okuma hatası (mojibake sessiz yazılmaz)."""
    import pytest
    from app.services.sources.excel import csv_metni
    icerik = "Tedarikçi;Şehir\r\nGüneş Ltd. Şti.;İzmir\r\n".encode("utf-8") + b"Bozuk\xfe;Ankara\r\n"
    with pytest.raises(UnicodeDecodeError):
        csv_metni(icerik)


def test_denetim19e_o2_baslik_orana_girmez():
    """DENETIM-19E O2: başlıkta virgül geçen ';' dosyası, başlık + 1 satırda virgülle bölünmez."""
    assert csv_ayraci("Kod;Açıklama (renk, beden, sezon)\r\nA1;Mavi\r\n") == ";"
    assert csv_ayraci("a,b,c\r\n1,2,3\r\n") == ","
