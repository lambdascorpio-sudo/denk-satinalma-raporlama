"""Tur 67-C: Açık siparişler özeti (`ozet`) ve kırılımı (`kirilim`) bağlantı kurallarını artık süreç önbelleğinden okur
(`baglanti_kurallari_onbellekli`) — önceden her istek iki kez önbelleksiz hesaplıyordu (açık sipariş hazır raporları).

Kalkan: firma / yıl / alan süzgeci (?f=) kapsamları AYNI veri sürümünde art arda doldurulur; her yanıt, önbellek
temizlenip tek başına alınan yanıtla birebir olmalı (iki doldurma sırası). Kasten kırmızı: önbellek anahtarından kapsam
düşürülünce aynı karşılaştırma sızıntıyı YAKALAMALI (yoksa kalkan boştur).
"""
import pytest

from tests.test_t47f_acik_siparis import TOHUM, _x
from tests.test_t48d_acik_kuyruk_filtre import EK

UCLAR = ("/api/acik-siparisler/", "/api/acik-siparisler/kirilim")
KAPSAMLAR = [{}, {"company_id": 1}, {"company_id": 2}, {"year": 2026}, {"year": 2025},
             {"f": "evrak_tipi:PO001"}, {"f": "evrak_tipi:PO006"}, {"company_id": 1, "f": "evrak_tipi:PO001"}]


@pytest.fixture
def tohum(db_path, admin_client):
    _x(db_path, TOHUM)
    _x(db_path, EK)
    admin_client.get(UCLAR[0])          # ilk açılış tohumdan sonra sürümü bir kez taşır; ölçüm bundan sonra
    return db_path


def _al(client, uc, q):
    r = client.get(uc, params=q)
    assert r.status_code == 200, (uc, q, r.text[:300])
    return r.json()


def _sizintilar(client) -> list:
    """Önbellek dolu iken alınan yanıtın, temiz önbellekle tek başına alınanla farkı (uç, kapsam, sıra) listesi."""
    from app.services.analytics import icgoru as I
    beklenen = {}
    for uc in UCLAR:
        for i, q in enumerate(KAPSAMLAR):
            I.onbellek_temizle()
            beklenen[uc, i] = _al(client, uc, q)
    assert len({repr(beklenen[UCLAR[0], i]["kuyruklar"]["baglanti"]) for i in range(len(KAPSAMLAR))}) >= 3, \
        "ön koşul: kapsamlar farklı bağlantı sonucu vermeli"
    fark = []
    for sira in (list(range(len(KAPSAMLAR))), list(reversed(range(len(KAPSAMLAR))))):
        I.onbellek_temizle()
        surum = I.veri_surumu()
        for i in sira:
            for uc in UCLAR:
                if _al(client, uc, KAPSAMLAR[i]) != beklenen[uc, i]:
                    fark.append((uc, KAPSAMLAR[i], sira[0]))
        assert I.veri_surumu() == surum, "ön koşul: kapsamlar aynı veri sürümünde doldurulmalı"
    return fark


def test_ozet_kirilim_onbellegi_firma_yil_suzgec_arasi_sizmaz(tohum, admin_client):
    assert _sizintilar(admin_client) == []


def test_kasten_kirmizi_kapsamsiz_anahtar_sizintiyi_yakalar(tohum, admin_client, monkeypatch):
    from app.services.analytics import acik_siparis as A
    monkeypatch.setattr(A, "_kapsam_anahtari", lambda k: ("sabit",))       # kasten bozuk anahtar: kapsam yok
    assert _sizintilar(admin_client), "kalkan boş: kapsamsız anahtarda sızıntı yakalanmadı"


def test_ozet_ve_kirilim_ayni_kapsamda_tek_hesap(tohum, admin_client, monkeypatch):
    from app.services.analytics import acik_siparis as A
    from app.services.analytics import icgoru as I
    sayac = []
    gercek = A.baglanti_kurallari
    monkeypatch.setattr(A, "baglanti_kurallari", lambda *a, **k: sayac.append(1) or gercek(*a, **k))
    I.onbellek_temizle()
    for q in ({"company_id": 2}, {"f": "evrak_tipi:PO006"}):
        sayac.clear()
        for uc in UCLAR:
            _al(admin_client, uc, q)
        _al(admin_client, "/api/raporlar/hazir/acik-tedarikci", q)
        assert len(sayac) == 1, (q, len(sayac))
