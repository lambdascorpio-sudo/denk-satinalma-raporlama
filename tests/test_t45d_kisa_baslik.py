"""Tur 45 (karar 2026-10-08): hazır rapor sütun başlığı kısa — açıklama başlığa değil ipucuna (`aciklama`)."""
from collections import Counter

from app.routers.raporlar import toplam_isaretle
from app.services import hazir_raporlar as H

TAVAN = 15


def _kelime(b: str) -> int:
    """Birim işareti (TL, %) kelime sayılmaz: "Önceki tam %" = 2 kelime. Tur 63-E (karar 2026-10-18: "≤2 kısa kelime
    ya da yerleşik kısaltma"): sözlükteki kısaltmalar (app/services/kisaltmalar.KELIMELER — tklf, ort., ted.…) da
    sayılmaz: "En düşük tklf" = 2 kelime."""
    from app.services.kisaltmalar import KELIMELER
    kisa = {v.lower() for v in KELIMELER.values()}
    return len([w for w in b.split() if w not in ("TL", "%") and w.lower() not in kisa])


def _tablolar():
    return [(r.id, r.tablo) for r in H.RAPORLAR if r.tablo is not None]


def test_baslik_kisa_ve_tablo_icinde_tekil():
    uzun, cift = [], []
    for rid, t in _tablolar():
        bs = [c.baslik for c in t.sutunlar]
        uzun += [f"{rid}: {b}" for b in bs if len(b) > TAVAN or "(" in b or _kelime(b) > 2]
        cift += [f"{rid}: {b}" for b, n in Counter(bs).items() if n > 1]
    assert not uzun, uzun
    assert not cift, cift


def test_kisaltma_tl_birimini_dusurmez():
    # Doğrulama bulgusu (Tur 45): "(TL)" taşıyan uzun başlığın kısası da TL der — aynı tabloda Para birimi sütunu
    # varken kullanıcı tutarı satırın para birimi sanmasın
    for uzun, kisa in H.KISA_BASLIK.items():
        if "TL" in uzun:
            assert "TL" in kisa, (uzun, kisa)


def test_kisaltilan_baslik_aciklamayi_tasir():
    for _rid, t in _tablolar():
        for c in t.sutunlar:
            if c.aciklama:
                assert c.aciklama != c.baslik and len(c.aciklama) > len(c.baslik)
    s = H.Sutun("tasarruf", "Ortalamaya göre tasarruf (TL)", "money", None)
    assert (s.baslik, s.aciklama) == ("Tasarruf TL", "Ortalamaya göre tasarruf (TL)")


def test_toplam_kurali_aciklamayi_okur():
    # "toplama girmez" artık açıklamada: kısa başlıkla da toplanmaz; TL açıklamada → para birimi ayracı yok
    s = [{"anahtar": "pb", "tur": "text", "baslik": "PB"},
         {"anahtar": "olasi", "tur": "money", "baslik": "Olası nakliye", "aciklama": "Olası nakliye (TL, toplama girmez)"},
         {"anahtar": "tl", "tur": "money", "baslik": "Kesin nakliye", "aciklama": "Kesin nakliye (TL)"},
         {"anahtar": "tutar", "tur": "money", "baslik": "Tutar", "aciklama": "Tutar (kendi para biriminde)"}]
    toplam_isaretle(s)
    assert s[1]["toplanir"] is False
    assert s[2]["toplanir"] is True and s[2]["toplam_ayrac"] is None
    assert s[3]["toplanir"] is True and s[3]["toplam_ayrac"] == "pb"
