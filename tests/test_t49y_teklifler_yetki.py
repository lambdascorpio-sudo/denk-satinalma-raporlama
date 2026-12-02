"""Tur 49-Y — karar 2026-10-13: "Atadığım yetkide Teklifler ekranına yetki verdiğim kullanıcı teklifleri yine de göremiyor."

Ekran anahtarı zinciri doğrulanır: yalnız `teklifler` (ve tipik izleyici: teklifler + özet) açık profil → Teklifler
sayfasının açılışta çağırdığı her uç 200 ve VERİ DOLU (firma süzgeci teklifi düşürmüyor); başka ekranın tam listesi
(sipariş / ürün / tedarikçi) hâlâ 403 — yetki genişletilmedi. Kök neden (sipariş tipi kuralı → teklif kapsam dışı) bu
dosyada değil RAPOR-49Y'de; sınırı test_t47l_sayfa_ekran_detektor.py::test_d3 tutar. Veriler uydurma (D._seed)."""
import pytest

from tests import test_firma_yetki_detektor as D
from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil

_Q = "?page=1&page_size=50"
SAYFA = ["/api/quotes/summary?tasarruf=true", f"/api/quotes/comparisons{_Q}&sort_by=fark&sort_dir=desc",
         "/api/quotes/savings?limit=50&offset=0", "/api/quotes/donem-ozeti",
         "/api/tablolar/teklifler/sutunlar", "/api/tablolar/tasarruf/sutunlar",
         "/api/tablolar/teklifler/varsayilan-gorunum", "/api/tablolar/tasarruf/varsayilan-gorunum"]
BASKA_EKRAN = [f"/api/orders/{_Q}", "/api/orders/items", f"/api/products/{_Q}", f"/api/suppliers/{_Q}",
               f"/api/talepler/{_Q}", "/api/tablolar/siparisler/sutunlar", "/api/tablolar/urunler/sutunlar"]


@pytest.mark.parametrize("ekranlar", [["teklifler"], ["teklifler", "ozet"]], ids=["yalniz-teklifler", "izleyici"])
@pytest.mark.parametrize("firmalar", [None, [D.A]], ids=["tum-firmalar", "firma-A"])
def test_teklifler_ekrani_kendi_verisini_acar_baska_liste_sizmaz(admin_client, db_path, ekranlar, firmalar):
    D._seed(db_path)
    ad = "t49y-" + "-".join(ekranlar) + ("-a" if firmalar else "")
    _kullanici(admin_client, ad, _profil(admin_client, ad, firmalar=firmalar, ekranlar=ekranlar))
    c = _istemci(ad)
    for u in SAYFA:
        r = c.get(u)
        assert r.status_code == 200, (u, r.status_code, r.text[:200])
        assert "kapsam_disi" not in r.json() or not r.json()["kapsam_disi"], u
    gruplar = c.get(SAYFA[1]).json()
    assert gruplar["total"] >= 1 and gruplar["data"], "teklif grupları boş"
    assert c.get(SAYFA[2]).json()["total"] >= 1, "tasarruf satırları boş"
    assert c.get(SAYFA[0]).json()["total_groups"] >= 1
    # firma kapsamı: A profilinde B'nin teklif grubu yok, tüm firmalarda var
    firmalar_gorunen = {g["company_id"] for g in gruplar["data"]}
    assert firmalar_gorunen == ({D.A} if firmalar else {D.A, D.B})
    # grup çekmecesi (yalnız teklifler ekranı)
    anahtar = gruplar["data"][0]["key"]
    assert c.get(f"/api/quotes/comparisons/{anahtar}").status_code == 200
    for u in BASKA_EKRAN:   # tablo kataloğu: başka ekranın tablosu 404 (yetki = yokluk, tablolar.py); liste uçları 403
        assert c.get(u).status_code == (404 if u.startswith("/api/tablolar/") else 403), \
            f"{u}: Teklifler ekranı başka ekranın listesini açmamalı"
