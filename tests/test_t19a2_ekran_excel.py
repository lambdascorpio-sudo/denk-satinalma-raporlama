"""Tur 19A2 — ekran tablosu Excel'i (Harcama/Analiz, Fiyat, Tedarikçi portföyü, Keşfet). 19A1 ile aynı kural
(karar: "her ekranda görünen tablo, ekrandaki sütunlarla iner"): satır = ekranın API'si (aynı fonksiyon) · başlıklar =
ekrandaki sütunlar · süzgeç (yıl/firma) ekrandakiyle aynı ve Dayanak'ta yazılı · izleyici başka firmayı görmez ·
ekranda kilitli analiz Excel'de boş + kilit notu · boş = hücre boş, sayısı Dayanak'ta. Ek: Mali İşler (`/api/analiz/nakit`) seçim modunda
yıl/firma süzgecinden bağımsız (18G kuralı). Uydurma tohumlar: test_firma_yetki_detektor (A/B) + test_t18g (iki yıl/firma).
"""
import json
from datetime import date

import pytest

from tests import excel_yardim as EY
from tests.test_firma_yetki_detektor import A, B, ISARETLER
from tests.test_t18g_secim_suzgec import _al, veri  # noqa: F401  (fixture)
from tests.test_t19a1_ekran_excel import _dayanak, _dayanak_notlari, _metin, _veri, _wb, ortam  # noqa: F401

T19A2_UCLARI = {"/api/export/harcama.xlsx", "/api/export/fiyat.xlsx", "/api/export/portfoy.xlsx",
                "/api/export/kesfet.xlsx"}
SUZGECLER = ({}, {"year": 2025}, {"year": 2024}, {"company_id": A})


def _basis(r):
    return json.loads(r.headers.get("X-Basis") or "{}")


def _kilitle(monkeypatch, *anahtarlar):
    """Ekranın AnalysisLock'u /api/capabilities'ten okur — aynı kaynak 'kapali' dönerse ekranda kart çizilmez."""
    import app.routers.capabilities as CAP
    asil = CAP.get_capabilities

    def sahte(year=None, company_id=None):
        d = asil(year, company_id)
        d["analyses"] = [{**a, "status": "kapali", "requires": [{"label": "Uydurma alan", "status": "kapali"}]}
                         if a.get("key") in anahtarlar else a for a in d.get("analyses") or []]
        return d
    monkeypatch.setattr(CAP, "get_capabilities", sahte)


# ── Harcama (Analiz) ─────────────────────────────────────────────────────────────────────────────────────
def test_harcama_sayfalar_satir_ve_suzgec(ortam):
    admin, iz = ortam
    for c in (admin, iz):
        for q in SUZGECLER:
            pr = c.get("/api/analytics/pareto", params=q)
            pareto, pb = pr.json(), _basis(pr)
            tek = {x["product_id"] for x in c.get("/api/analytics/risk", params={**q, "limit": 500}).json()
                   ["single_source_products"]}
            wb = _wb(c.get("/api/export/harcama.xlsx", params=q))
            assert wb.sheetnames == ["Ürünler", "ABC sınıfları", "Kraljic matrisi", "Paranın yolu", "Dayanak",
                                     "Açıklamalar"]                    # Tur 65-A: kısa başlık sözlüğü
            baslik, satir = _veri(wb)
            assert baslik == ["Ürün / hizmet", "Tedarikçi", "Harcama"]
            assert [s[0] for s in satir] == [p["product_name"] for p in pareto], q
            assert [s[2] for s in satir] == [p["total_spend"] for p in pareto]     # değer yoksa boş, 0 değil
            EY.bos_hucre_denetle(wb, wb["Ürünler"])
            assert [s[1] for s in satir] == [f"{p['supplier_count']} · tek kaynak" if p["product_id"] in tek
                                             else p["supplier_count"] for p in pareto]
            abc_b, abc = _veri(wb, "ABC sınıfları")
            assert abc_b == ["Sınıf", "Ürün", "Harcama", "Pay", "Tek kaynak"]
            cs = pb.get("class_summary")
            if pareto and pb.get("spend_total"):
                assert [(s[0], s[1], s[2], s[4]) for s in abc] == [
                    (k, cs[k]["products"], cs[k]["spend"], cs[k]["single_source_products"]) for k in "ABC"]
            kr = c.get("/api/analytics/kraljic", params=q).json()
            k_b, k_s = _veri(wb, "Kraljic matrisi")
            assert k_b == ["Ürün / hizmet", "Harcama", "Tedarikçi", "Bölge", "Tek kaynak (Risk tanımı)"]
            assert len(k_s) == len([x for x in kr if x.get("spend_score") is not None and x.get("risk_score") is not None])
            sk = c.get("/api/analytics/sankey", params=q).json()
            y_b, y_s = _veri(wb, "Paranın yolu")
            assert y_b == ["Firma", "Kategori", "Tedarikçi", "Tutar (TRY)"]
            assert len(y_s) == len([x for x in sk if (x.get("value") or 0) > 0])
            d = _dayanak(wb)
            if "year" in q:
                assert d["Filtre: yıl"] == q["year"]
    assert pareto, "tohumda ürün harcaması yok — karşılaştırma kör"
    assert f"harcama-{date.today().isoformat()}.xlsx" in c.get("/api/export/harcama.xlsx").headers["content-disposition"]


def test_harcama_firma_suzgeci_daraltir_ve_70_90_abc_notu(ortam):
    admin, _ = ortam
    hepsi = _veri(_wb(admin.get("/api/export/harcama.xlsx")))[1]
    a = _veri(_wb(admin.get("/api/export/harcama.xlsx", params={"company_id": A})))[1]
    assert 0 < len(a) < len(hepsi), "firma süzgeci ürün listesini daraltmalı"
    wb = _wb(admin.get("/api/export/harcama.xlsx", params={"esik": "70/90"}))
    # Tur 20-D: 70/90 sınıfları artık ekrandaki gibi listelenen ürünlerden hesaplanır (eskiden boş sayfa)
    assert [s[0] for s in _veri(wb, "ABC sınıfları")[1]] == ["A", "B", "C"]
    assert any("70/90" in n and "listelenen" in n for n in _dayanak_notlari(wb))
    assert len(_veri(wb)[1]) == len(hepsi)
    assert admin.get("/api/export/harcama.xlsx", params={"esik": "60/80"}).status_code == 400


def _ekran_abc(pareto, toplam, gruplar, a, b, tek):
    """Ekranın buildAbc'ı (AnalizPage.tsx) test tarafında bağımsız yazım — (sınıf, ürün, harcama, tek kaynak)."""
    sirali = sorted([p for p in pareto if (p["total_spend"] or 0) > 0], key=lambda p: -p["total_spend"])
    s = {k: [k, 0, 0.0, 0] for k in "ABC"}
    cum = 0.0
    for p in sirali:
        before = cum / toplam * 100
        cum += p["total_spend"]
        c = s["A"] if before < a else s["B"] if before < b else s["C"]
        c[1] += 1
        c[2] += p["total_spend"]
        c[3] += p["product_id"] in tek
    yok = max(0, (gruplar if gruplar is not None else len(sirali)) - len(sirali))
    if yok and cum / toplam * 100 >= b:
        s["C"][1] += yok
        s["C"][2] += max(0.0, toplam - cum)
    return [tuple(s[k]) for k in "ABC"]


def test_harcama_70_90_abc_excelde_dolu_ve_ekranla_ayni(ortam):
    """Tur 20-D: 70/90 seçiliyken Excel'in ABC sayfası boş değil; ekranın kuralıyla (listelenen ürünler) aynı sayılar.
    Bağımsız yazımın doğruluğu 80/95'te sunucunun tüm ürün özetiyle çapraz denetlenir (liste kesilmediyse)."""
    admin, _ = ortam
    for q in SUZGECLER:
        pr = admin.get("/api/analytics/pareto", params=q)
        pareto, pb = pr.json(), _basis(pr)
        if not pareto or not (pb.get("spend_total") or 0) > 0:
            continue
        tek = {x["product_id"] for x in admin.get("/api/analytics/risk", params={**q, "limit": 500}).json()
               ["single_source_products"]}
        if not pb.get("truncated_groups"):
            cs = pb["class_summary"]
            assert [x[:3] for x in _ekran_abc(pareto, pb["spend_total"], pb.get("product_groups"), 80, 95, tek)] == \
                [(k, cs[k]["products"], pytest.approx(cs[k]["spend"])) for k in "ABC"], q
        wb = _wb(admin.get("/api/export/harcama.xlsx", params={**q, "esik": "70/90"}))
        abc = _veri(wb, "ABC sınıfları")[1]
        bek = _ekran_abc(pareto, pb["spend_total"], pb.get("product_groups"), 70, 90, tek)
        assert [(s[0], s[1], s[2], s[4]) for s in abc] == [(k, n, pytest.approx(h), t) for k, n, h, t in bek], q
        assert [s[3] for s in abc] == [pytest.approx(h / pb["spend_total"] * 100, abs=1e-4) for _k, _n, h, _t in bek]


def test_harcama_kilitli_analiz_excelde_bos(ortam, monkeypatch):
    admin, _ = ortam
    _kilitle(monkeypatch, "pareto_abc", "kraljic")
    wb = _wb(admin.get("/api/export/harcama.xlsx"))
    assert _veri(wb)[1] == [] and _veri(wb, "ABC sınıfları")[1] == [] and _veri(wb, "Kraljic matrisi")[1] == []
    assert len(_veri(wb, "Paranın yolu")[1]) > 0, "kilitsiz kart etkilenmez"
    assert sum("Kilitli: Uydurma alan" in n for n in _dayanak_notlari(wb)) >= 3


# ── Fiyat ───────────────────────────────────────────────────────────────────────────────────────────────
def _fiyat_bekle(f):
    kd, k, e, h = f["kardes"], f["konsolidasyon"], f["endeks"], f["isi_haritasi"]
    seri = [s for s in e.get("seriler") or [] if (s.get("urun") or 0) > 0]
    kons = 0 if k.get("neden") in ("kur_yok", "fark_yok") or k.get("toplam_try") is None else \
        len(k.get("satirlar") or []) + (1 if k.get("diger") else 0)
    return {"Kardeş firma fiyat farkı": 0 if kd.get("neden") == "kur_yok" else len(kd.get("satirlar") or []),
            "Konsolidasyon fırsatı": kons,
            "Fiyat endeksi": len(e.get("etiketler") or []) if seri else 0,
            "İlk alıma göre değişim": len(h.get("satirlar") or [])}


def _fiyat_kontrol(c, q):
    f = c.get("/api/analiz/fiyat", params=q).json()
    wb = _wb(c.get("/api/export/fiyat.xlsx", params=q))
    assert wb.sheetnames == ["Kardeş firma fiyat farkı", "Konsolidasyon fırsatı", "Fiyat endeksi",
                             "İlk alıma göre değişim", "Dayanak"]
    assert _veri(wb)[0] == ["Ürün", "Pahalı alan", "Ucuz alan", "Fark"]
    for sayfa, n in _fiyat_bekle(f).items():
        assert len(_veri(wb, sayfa)[1]) == n, (sayfa, q)
    seri = sorted([s for s in f["endeks"].get("seriler") or [] if (s.get("urun") or 0) > 0],
                  key=lambda s: (s["currency"] != "TL", -s["urun"], s["currency"]))
    assert _veri(wb, "Fiyat endeksi")[0] == ["Ay"] + [("TRY" if s["currency"] == "TL" else s["currency"]) for s in seri]
    assert _veri(wb, "İlk alıma göre değişim")[0] == ["Ürün", "Para birimi"] + list(f["endeks"].get("etiketler") or [])
    for liste, sayfa, anahtar in (("suphe", "Birim-kayıt şüphesi kalemleri", "suphe"),
                                  ("anomali", "Fiyat anomalisi kalemleri", "anomali")):
        wl = _wb(c.get("/api/export/fiyat.xlsx", params={**q, "liste": liste}))
        assert EY.veri_sayfa_adlari(wl)[-1] == sayfa and wl.sheetnames[-1] == "Dayanak"
        b, s = _veri(wl, sayfa)
        assert b == ["Ürün", "Firma", "Birim fiyat", "Para birimi", "Medyan", "Oran"]
        assert len(s) == len(f[anahtar].get("liste") or [])
    return f, wb


def test_fiyat_sayfalar_satir_ve_suzgec(veri):  # noqa: F811
    c, _, firma = veri
    dolu = 0
    for q in ({}, {"year": 2025}, {"company_id": firma["02"]}):
        f, wb = _fiyat_kontrol(c, q)
        dolu += sum(len(_veri(wb, s)[1]) for s in EY.veri_sayfa_adlari(wb))
    assert dolu > 0, "uydurma veride fiyat tablosu yok — karşılaştırma kör"
    assert c.get("/api/export/fiyat.xlsx", params={"liste": "hepsi"}).status_code == 400


def test_fiyat_izleyici_ve_admin_ayni_kural(ortam):
    admin, iz = ortam
    for c in (admin, iz):
        for q in SUZGECLER:
            _fiyat_kontrol(c, q)


# ── Tedarikçi portföyü ────────────────────────────────────────────────────────────────────────────────────
PORTFOY_SAYFA = ["Segmentler", "Yoğunlaşma (HHI)", "Kazanım oranı", "Fiyat artış hızı", "Kuyruk harcama",
                 "Ortak tedarikçi", "Dayanak"]


def _portfoy_kontrol(c, q):
    p = c.get("/api/analiz/portfoy", params=q).json()
    wb = _wb(c.get("/api/export/portfoy.xlsx", params=q))
    assert wb.sheetnames == PORTFOY_SAYFA
    assert _veri(wb)[0] == ["Segment", "Pay", "Tedarikçi", "Harcama (TRY)", "Tek kaynaklı"]
    assert len(_veri(wb)[1]) == len(p["segmentler"]["satirlar"])
    assert [s[2] for s in _veri(wb)[1]] == [r["tedarikci"] for r in p["segmentler"]["satirlar"]]
    assert len(_veri(wb, "Yoğunlaşma (HHI)")[1]) == len(p["hhi"]["satirlar"])
    kz = p["kazanim"]
    assert len(_veri(wb, "Kazanım oranı")[1]) == (0 if kz.get("kapsam_disi") else len(kz["satirlar"]))
    assert len(_veri(wb, "Fiyat artış hızı")[1]) == len(p["artis"]["satirlar"])
    assert len(_veri(wb, "Kuyruk harcama")[1]) == (0 if p["kuyruk"].get("bas_pay_pct") is None else 2)
    assert len(_veri(wb, "Ortak tedarikçi")[1]) == sum(len(r["firmalar"]) for r in p["ortak"]["satirlar"])
    return p, wb


def test_portfoy_sayfalar_satir_ve_suzgec(ortam, veri):  # noqa: F811
    admin, iz = ortam
    for c in (admin, iz):
        for q in SUZGECLER:
            _portfoy_kontrol(c, q)
    c, _, firma = veri
    dolu = 0
    for q in ({}, {"year": 2024}, {"company_id": firma["01"]}):
        _, wb = _portfoy_kontrol(c, q)
        dolu += sum(len(_veri(wb, s)[1]) for s in EY.veri_sayfa_adlari(wb)[1:])
    assert dolu > 0


# ── Keşfet ──────────────────────────────────────────────────────────────────────────────────────────────
KESFET_GORUNUM = [{"dim": "firma", "measure": "harcama"}, {"dim": "tedarikci", "measure": "siparis_sayisi"},
                  {"dim": "firma", "measure": "otif"}, {"dim": "firma", "measure": "harcama", "dim2": "tedarikci"}]


def _etiket(r):
    return "(boş)" if r["kind"] == "bos" else f"Diğer {r.get('groups')} değer" if r["kind"] == "diger" else r["label"]


@pytest.mark.parametrize("g", KESFET_GORUNUM)
def test_kesfet_kirilim_ekranla_ayni(ortam, g):
    admin, iz = ortam
    for c in (admin, iz):
        for q in SUZGECLER:
            api = c.get("/api/analytics/breakdown", params={**g, **q, "limit": 50}).json()
            wb = _wb(c.get("/api/export/kesfet.xlsx", params={**g, **q}))
            assert wb.sheetnames[:2] == ["Kırılım", "Dayanak"] and set(wb.sheetnames[2:]) <= {"Açıklamalar"}
            baslik, satir = _veri(wb)
            if "dim2" in g:
                kol = ["(boş)" if k["kind"] == "bos" else f"Diğer {k.get('groups')}" if k["kind"] == "diger"
                       else k["label"] for k in api["columns"]]
                assert baslik == [api["dim"]["title"]] + kol + ["Toplam"]
            else:
                bek = [api["dim"]["title"], api["measure"]["title"], "Pay", "Kayıt"]
                if g["measure"] == "harcama" and (api.get("basis") or {}).get("kur_yok"):
                    bek.append("Kur yok")
                assert baslik == bek
                bek_deger = [r["value"] for r in api["rows"]]     # değer yoksa boş hücre, 0 değil
                assert [s[1] for s in satir] == [pytest.approx(v) if isinstance(v, float) else v for v in bek_deger]
                EY.bos_hucre_denetle(wb, wb["Kırılım"])
            assert [s[0] for s in satir] == [_etiket(r) for r in api["rows"]], (g, q)
            assert any(f"Ölçü: {api['measure']['title']}" in n for n in _dayanak_notlari(wb))


def test_kesfet_kur_yok_sutunu_kilit_ve_hatali_boyut(ortam, db_path, monkeypatch):
    import sqlite3
    admin, _ = ortam
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET currency='EUR', exchange_rate=NULL WHERE id=2")
    c.commit()
    c.close()
    wb = _wb(admin.get("/api/export/kesfet.xlsx", params={"dim": "firma", "measure": "harcama"}))
    assert _veri(wb)[0][-1] == "Kur yok"
    assert any("kur yok" in n.lower() for n in _dayanak_notlari(wb))
    assert admin.get("/api/export/kesfet.xlsx", params={"measure": "uydurma"}).status_code == 400
    _kilitle(monkeypatch, "serbest_kirilim")
    wb = _wb(admin.get("/api/export/kesfet.xlsx"))
    assert _veri(wb)[1] == [] and any("Kilitli" in n for n in _dayanak_notlari(wb))


def test_portfoy_ve_fiyat_kur_yok_notu(ortam, db_path):
    import sqlite3
    admin, _ = ortam
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET currency='EUR', exchange_rate=NULL WHERE id=2")
    c.commit()
    c.close()
    p = admin.get("/api/analiz/portfoy").json()
    notlar = _dayanak_notlari(_wb(admin.get("/api/export/portfoy.xlsx")))
    if p["segmentler"].get("kur_yok"):
        assert any("kur yok" in n.lower() for n in notlar), notlar
    assert any("kur çevrimli" in n for n in notlar)


# ── Yetki ───────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("uc,params", [("/api/export/harcama.xlsx", {}), ("/api/export/harcama.xlsx", {"esik": "70/90"}),
                                       ("/api/export/fiyat.xlsx", {"liste": "suphe"}),
                                       ("/api/export/fiyat.xlsx", {"liste": "anomali"}),
                                       ("/api/export/portfoy.xlsx", {}),
                                       ("/api/export/kesfet.xlsx", {}),
                                       ("/api/export/kesfet.xlsx", {"dim": "tedarikci", "dim2": "firma"}),
                                       ("/api/export/kesfet.xlsx", {"dim": "kategori", "measure": "kalem_sayisi"})])
def test_izleyici_baska_firmanin_verisini_gormez(ortam, uc, params):
    admin, iz = ortam
    metin = _metin(_wb(iz.get(uc, params=params)))
    assert not [i for i in ISARETLER if i in metin], "B verisi Excel'e sızdı"
    assert iz.get(uc, params={**params, "company_id": B}).status_code == 403
    assert admin.get(uc, params=params).status_code == 200


# ── Mali İşler: seçim süzgeçten bağımsız (19A1 notu; 18G kuralı) ──────────────────────────────────────────────
def test_nakit_secimde_yil_firma_suzgeci_sonucu_degistirmez(veri):  # noqa: F811
    c, ted, firma = veri
    q = {"secim": "tedarikci:" + "|".join(map(str, ted))}
    tek = _al(c, "/api/analiz/nakit", q)
    for s in ({"year": 2024}, {"year": 2025}, {"company_id": firma["02"]}, {"year": 2024, "company_id": firma["01"]}):
        assert _al(c, "/api/analiz/nakit", {**q, **s}) == tek, s
    # kontrol: seçimsiz süzgeç sonucu değiştirir (eşitlik boş geçmiyor)
    assert any(_al(c, "/api/analiz/nakit", s) != _al(c, "/api/analiz/nakit", {})
               for s in ({"year": 2024}, {"company_id": firma["02"]}))


def test_kayit_19a2_uclarini_icerir():
    from app.routers.export import EKRAN_EXCEL_UCLARI
    assert T19A2_UCLARI <= set(EKRAN_EXCEL_UCLARI)
    assert all(EKRAN_EXCEL_UCLARI[u] == () for u in T19A2_UCLARI), "sekmesiz panolar"


# ── Tur 19D (denetim T2): formül enjeksiyonu — zehirli hücre formül olarak yazılmaz ──────────────────────────────

@pytest.mark.parametrize("uc,params,beklenen", [
    ("/api/export/harcama.xlsx", {}, ("HYPERLINK",)),
    ("/api/export/kesfet.xlsx", {"dim": "tedarikci", "dim2": "firma"}, ("HYPERLINK", "@SUM(1)")),
    ("/api/export/portfoy.xlsx", {}, ("HYPERLINK",))])
def test_ekran_excel_zehirli_hucre_formul_olarak_yazilmaz(ortam, db_path, uc, params, beklenen):  # noqa: F811
    from tests.test_t19a1_ekran_excel import _zehirle, zehir_denetle
    admin, _ = ortam
    _zehirle(db_path)
    zehir_denetle(admin.get(uc, params=params), beklenen)
