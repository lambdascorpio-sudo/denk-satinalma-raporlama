"""Tur 21-C — toplu içe aktarma küçük düzeltmeleri. Uydurma fixture; gerçek firma/ürün adı YOK.

1) Mükerrer olarak BİLEREK tamamı atlanan dosya "0 kayıt yazıldı — eşlemeyi kontrol edin" uyarısı ALMAZ (yanlış alarm).
   Gerçek 0-kayıt eşleme sorunu (satırlar kayda dönmüyor) uyarıyı KORUR — mükerrer atlama bir kısmı açıklasa bile.
"""
from tests.test_t21a_toplu_tur import _kitap, _on_yukle, _paket, _s, _say, _tur_karari, _uygula


def test_tamami_mukerrer_atlanan_dosya_uyari_almaz(admin_client, db_path):
    _on_yukle(admin_client, db_path)                                  # UYD-V-0..2 veritabanında
    tekrar = _kitap([_s(f"UYD-V-{i}", i) for i in range(3)])         # hepsi veritabanında → hepsi atlanır
    yeni = _kitap([_s("UYD-N-0", 0)])
    for kuru in (True, False):
        pj = _paket(admin_client, ("tekrar.xlsx", tekrar), ("yeni.xlsx", yeni))
        j = _uygula(admin_client, pj, {"turler": [_tur_karari(pj, "orders", mukerrer_secim="atla")], "dry_run": kuru})
        assert j["ok"] is True, j
        k = {x["dosya"]: x for x in j["kaynaklar"]}
        assert k["tekrar.xlsx"]["mukerrer_atlandi"] == 3, k
        assert k["tekrar.xlsx"]["uyari"] is None, k["tekrar.xlsx"]
        assert j["durum"] == "tamam" and j["uyarilar"] == [], j
        assert "eşlemeyi" not in j["metin"], j["metin"]
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 3 + 1


def test_mukerrer_atlama_gercek_sifir_kaydi_gizlemez(admin_client, db_path):
    _on_yukle(admin_client, db_path)
    # 1 satır mükerrer (atlanır) + 2 satır zorunlu alanları boş (kayda dönemez) → yine 0 kayıt: uyarı KALIR
    bozuk = [[None, None] + _s(f"UYD-X-{i}", i)[2:] for i in range(2)]
    pj = _paket(admin_client, ("tekrar.xlsx", _kitap([_s("UYD-V-0", 0)] + bozuk)))
    j = _uygula(admin_client, pj, {"turler": [_tur_karari(pj, "orders", mukerrer_secim="atla")]})
    x = j["kaynaklar"][0]
    assert x["mukerrer_atlandi"] == 1, x
    assert x["uyari"] and x["uyari"].startswith("uyarı: 0 kayıt yazıldı"), x
    assert j["durum"] == "tamam_uyarili", j
