# T8C (Ş1 sınıfı, detektör İ2): tedarikçi zenginlik uçlarının "alım yok" nedeni sütun kuralı altında
# "veri yetkinizde ... (sütun kuralı)" der; kuralsız yönetici eski metni görür. Web detektörü sabit veriyle
# çalıştığı için sunucu metni burada ölçülür.
from tests.test_firma_yetki_detektor import sutun_tum_firma  # noqa: F401


def test_t8c_zenginlik_alim_yok_nedeni_kurala_bagli(sutun_tum_firma):
    admin, izleyici = sutun_tum_firma
    goruldu = []
    for sid in (1, 2):
        a = admin.get(f"/api/suppliers/{sid}/zenginlik", params={"year": 1999})
        i = izleyici.get(f"/api/suppliers/{sid}/zenginlik", params={"year": 1999})
        assert a.status_code == 200 and i.status_code == 200
        a, i = a.json(), i.json()
        for blok in ("kardes", "cuzdan_payi"):
            an, inn = a[blok].get("neden"), i[blok].get("neden")
            if inn and "alım yok" in inn:
                goruldu.append(blok)
                assert inn.startswith("veri yetkinizde dönemde") and inn.endswith("(sütun kuralı)"), inn
            if an and "alım yok" in an:
                assert not an.startswith("veri yetkinizde"), an
    assert "kardes" in goruldu and "cuzdan_payi" in goruldu, goruldu
