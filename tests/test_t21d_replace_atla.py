"""Tur 21D — DENETIM-22 K1 / O1: aynı pakette 'tümünü yaz' (replace) + 'atla' bir arada.

K1: replace kaynağı firmanın kayıtlarını siler; sonra aynı türdeki atla kaynağı, paketin BAŞINDAKİ veritabanında var
diye kaydı atlıyordu → kayıt ne eski ne yeni hâliyle kalıyordu (yanıt 'tamam'). Kural: "veritabanında" atlaması
UYGULAMA ANINDAKİ duruma göre — önceki replace kaynağının silme kapsamındaki (tür + firma; teklifte talep no + firma)
kayıtlar artık veritabanında sayılmaz. O1: replace kaynağının KENDİ satırları da veritabanında diye atlanmaz.
Tüm veri uydurmadır (UYD-*)."""
import io
import sqlite3

import openpyxl
import pytest

H_SIP = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Malzeme Kodu", "Onay Tarihi", "Miktar",
         "Birim Fiyat", "Tutar", "Para Birimi", "Not Alani"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _s(no, i, firma="01", notu="n"):
    m = i + 1
    return [no, firma, "Uyd Tedarik A Ltd. Şti.", f"Uyd Parça {i}", f"UP-{i:03d}", "05.01.2026", m, 10.0,
            10.0 * m, "TRY", notu]


def _kitap(satirlar, basliklar=H_SIP):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in [basliklar] + satirlar:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _paket(c, *dosyalar):
    r = c.post("/api/import/paket", files=[("files", (ad, v, XLSX)) for ad, v in dosyalar])
    assert r.status_code == 200, r.text[:600]
    return r.json()


def _tur(pj, vt="orders"):
    return next(t for t in pj["turler"] if t["veri_turu"] == vt)


def _karar(pj, vt="orders", **ek):
    return {"veri_turu": vt, "mapping": _tur(pj, vt)["esleme"]["mapping"], "gerekce": "uydurma", **ek}


def _ap(c, pj, govde, **ek):
    return c.post(f"/api/import/paket/{pj['paket']}/uygula", json={**govde, **ek})


def _siparisler(db_path):
    con = sqlite3.connect(db_path)
    try:
        return sorted(r[0] for r in con.execute("SELECT order_no FROM purchase_orders"))
    finally:
        con.close()


def _ekler(db_path, no):
    """Sipariş başlığı + kalemlerindeki serbest alanlar (eşlenmemiş 'Not Alani' burada saklanır)."""
    con = sqlite3.connect(db_path)
    try:
        return " ".join(str(r[0] or "") + " " + str(r[1] or "") for r in con.execute(
            "SELECT po.extra, oi.extra FROM purchase_orders po LEFT JOIN order_items oi ON oi.order_id = po.id "
            "WHERE po.order_no = ?", (no,)))
    finally:
        con.close()


def _sayim(j):
    """Kaynak başına yazılan (eklenen + güncellenen), mükerrer atlanan ve mükerrer sınıfları. Eklenen/güncellenen
    AYRIMI kıyaslanmaz: kuru çalıştırmada her kaynak ayrı geri alınır, replace'in silmesi sonraki kaynağın kurusuna
    yansımaz (o kayıt kuruda 'güncellenecek', gerçekte 'eklendi' görünür) — toplam ve atlanan aynıdır."""
    return {x["dosya"]: (int(x.get("inserted") or 0) + int(x.get("updated") or 0), x.get("mukerrer_atlandi"),
                         x.get("mukerrer")) for x in j["kaynaklar"]}


def _on_yukle(c, *satirlar):
    pj0 = _paket(c, ("onceki.xlsx", _kitap(list(satirlar))))
    j0 = _ap(c, pj0, {"turler": [_karar(pj0)]}).json()
    assert j0["ok"], j0


def _ayri_replace(pj, dosya):
    """'Ayrı eşle' kartında 'Tümünü yaz' seçilmiş kaynak kararı (arayüzün gönderdiği biçim)."""
    ck = next(d for d in _tur(pj)["dosyalar"] if d["ad"] == dosya)
    kc = next(k for k in pj["kaynaklar"] if k["dosya"] == dosya)
    return {"kaynak": ck["kaynak"], "veri_turu": "orders", "mapping": kc["esleme"]["mapping"], "mode": "replace",
            "replace_onay": True, "gerekce": "uydurma"}


def test_k1_replace_sonrasi_atla_kayit_kaybolmaz(admin_client, db_path):
    """DENETIM-22 K1 yeniden üretimi: DB'de UYD-Y-0 (firma 01); b.xlsx (tür kartı, atla) Y-0'ı içerir; c.xlsx (farklı
    sütunlu, ayrı eşle, tümünü yaz, firma 01) önce çalışır ve firmanın kayıtlarını siler. Eskiden: b'deki Y-0
    'veritabanında' sayılıp atlanıyordu → DB'de yok. Şimdi: Y-0 yeni hâliyle yazılır; kuru = gerçek."""
    c = admin_client
    _on_yukle(c, _s("UYD-Y-0", 0), _s("UYD-Z-0", 1))
    pj = _paket(c, ("a.xlsx", _kitap([_s("UYD-A-0", 0)])),
                ("b.xlsx", _kitap([_s("UYD-Y-0", 0), _s("UYD-B-0", 2)])),
                ("c.xlsx", _kitap([_s("UYD-R-0", 0)[:-1]], H_SIP[:-1])))
    govde = {"turler": [_karar(pj, mukerrer_secim="atla")], "kaynaklar": [_ayri_replace(pj, "c.xlsx")]}
    kuru = _ap(c, pj, govde, dry_run=True)
    assert kuru.status_code == 200, kuru.text[:500]
    kj = kuru.json()
    assert _siparisler(db_path) == ["UYD-Y-0", "UYD-Z-0"]          # kuru çalıştırma hiçbir şey yazmaz
    j = _ap(c, pj, govde).json()
    assert j["ok"] and j["durum"] == "tamam", j
    assert "UYD-Y-0" in _siparisler(db_path), "replace sonrası atla: kayıt ne eski ne yeni hâliyle kaldı (K1)"
    assert _siparisler(db_path) == ["UYD-A-0", "UYD-B-0", "UYD-R-0", "UYD-Y-0"]
    b = next(x for x in j["kaynaklar"] if x["dosya"] == "b.xlsx")
    assert b["mukerrer_atlandi"] == 0 and b["mukerrer"]["veritabaninda"] == 0
    assert b["inserted"] == 2
    assert _sayim(kj) == _sayim(j)                                    # kuru = gerçek (kaynak kaynak)
    assert kj["turler"] == j["turler"]


def test_k1_replace_kapsami_disindaki_firma_atlanmaya_devam_eder(admin_client, db_path):
    """Kural daraltılmış: replace yalnız kendi firmasının (01) kayıtlarını siler; başka firmanın (02) veritabanındaki
    kaydı atla'da atlanmaya devam eder (yeniden yazılmaz, tutarı değişmez)."""
    c = admin_client
    _on_yukle(c, _s("UYD-Y-0", 0), _s("UYD-W-0", 0, firma="02", notu="eski"))
    pj = _paket(c, ("b.xlsx", _kitap([_s("UYD-Y-0", 0), _s("UYD-W-0", 0, firma="02", notu="yeni")])),
                ("c.xlsx", _kitap([_s("UYD-R-0", 0)[:-1]], H_SIP[:-1])))
    govde = {"turler": [_karar(pj, mukerrer_secim="atla")], "kaynaklar": [_ayri_replace(pj, "c.xlsx")]}
    kj = _ap(c, pj, govde, dry_run=True).json()
    j = _ap(c, pj, govde).json()
    assert j["ok"], j
    b = next(x for x in j["kaynaklar"] if x["dosya"] == "b.xlsx")
    assert b["mukerrer"]["veritabaninda"] == 1 and b["mukerrer_atlandi"] == 1     # yalnız firma 02'deki W-0
    assert b["inserted"] == 1                                                     # Y-0 yeni hâliyle yazıldı
    assert _siparisler(db_path) == ["UYD-R-0", "UYD-W-0", "UYD-Y-0"]
    ext = _ekler(db_path, "UYD-W-0")
    assert "eski" in ext and "yeni" not in ext                                                       # atlandı: dokunulmadı
    assert _sayim(kj) == _sayim(j)


def test_o1_replace_kendi_satirini_veritabaninda_diye_atlamaz(admin_client, db_path):
    """O1 (import_paket._atlanir istisnası): tür kartı 'tümünü yaz' + 'atla'. Replace firmanın kayıtlarını siler;
    dosyadaki UYD-Y-0 veritabanında olsa da atlanmaz — atlansaydı silinip yazılmazdı. İstisna bozulursa kırmızı."""
    c = admin_client
    _on_yukle(c, _s("UYD-Y-0", 0, notu="eski"), _s("UYD-Z-0", 1))
    pj = _paket(c, ("r.xlsx", _kitap([_s("UYD-Y-0", 0, notu="yeni"), _s("UYD-N-0", 2)])))
    govde = {"turler": [_karar(pj, mode="replace", replace_onay=True, mukerrer_secim="atla")]}
    kj = _ap(c, pj, govde, dry_run=True).json()
    j = _ap(c, pj, govde).json()
    assert j["ok"], j
    r = j["kaynaklar"][0]
    assert r["mukerrer"]["veritabaninda"] == 1 and r["mukerrer_atlandi"] == 0
    assert _siparisler(db_path) == ["UYD-N-0", "UYD-Y-0"]                          # Z-0 replace ile gitti, Y-0 yeni
    ext = _ekler(db_path, "UYD-Y-0")
    assert "yeni" in ext and "eski" not in ext
    assert _sayim(kj) == _sayim(j)


def test_o1_atlanir_kurali_birim():
    from app.routers.import_paket import _atlanir
    assert _atlanir("veritabaninda", "atla", "replace", True) is False
    assert _atlanir("veritabaninda", "atla", "merge", True) is True
    assert _atlanir("dosyalar_arasi", "atla", "replace", True) is True
    assert _atlanir("dosyalar_arasi", "guncelle", "merge", False) is True       # kimliksiz birebir: ikinci kopya yok


# ── Ş2 (KAPI kararı 2026-10-02): dosya İÇİ birebir özdeş satır ATLANMAZ — yalnız sayılır, uyarı olarak gösterilir ──

def test_s2_atlanir_dosya_ici_hicbir_secimde_atlamaz():
    from app.routers.import_paket import _atlanir
    for secim in ("atla", "guncelle", "hepsi", None):
        for mode in ("merge", "replace"):
            for kimlik in (True, False):
                assert _atlanir("dosya_ici", secim, mode, kimlik) is False, (secim, mode, kimlik)


def _kalem_miktar(db_path, no):
    con = sqlite3.connect(db_path)
    try:
        return tuple(con.execute("SELECT count(*), sum(oi.quantity) FROM order_items oi JOIN purchase_orders po "
                                 "ON po.id = oi.order_id WHERE po.order_no = ?", (no,)).fetchone())
    finally:
        con.close()


def test_s2_dosya_ici_ozdes_kalem_yariya_inmez(admin_client, db_path):
    """DENETIM-22 Ş2: aynı siparişte birebir aynı iki kalem (kalem no sütunu yok). Eskiden atla/güncelle'de 1 kalem /
    miktar 1 kalıyordu; şimdi her seçimde 2 kalem / miktar 2 — dosya içi tekrar sayılır (dosya_ici 1), atlanmaz."""
    c = admin_client
    for secim in ("atla", "guncelle", "hepsi"):
        no = f"UYD-S2{secim[0].upper()}-0"
        pj = _paket(c, (f"s2-{secim}.xlsx", _kitap([_s(no, 0), _s(no, 0), _s(no + "X", 1)])))
        assert _tur(pj)["mukerrer"]["dosya_ici"] == 1 if _tur(pj).get("mukerrer") else True
        govde = {"turler": [_karar(pj, mukerrer_secim=secim)]}
        kj = _ap(c, pj, govde, dry_run=True).json()
        j = _ap(c, pj, govde).json()
        assert j["ok"], j
        r = j["kaynaklar"][0]
        assert r["mukerrer_atlandi"] == (None if secim == "hepsi" and r["mukerrer_atlandi"] is None else 0), r
        if r.get("mukerrer"):
            assert r["mukerrer"]["dosya_ici"] == 1
        assert _kalem_miktar(db_path, no) == (2, 2), secim
        assert _sayim(kj) == _sayim(j)


@pytest.mark.parametrize("secim", ["atla", "guncelle"])
def test_onizleme_kuru_gercek_ayni_sayim(admin_client, db_path, secim):
    """Replace olmayan pakette: tür kartı önizlemesindeki mükerrer sayıları = kuru çalıştırma = gerçek uygulama.
    Tur 21-E: varsayılan Güncelle ile de (DENETIM-22B O1). Kuru her kaynağı ayrı dener: eklenen/güncellenen AYRIMI
    tutmayabilir (arayüz bu yüzden türde 2+ kaynakta ayrımı göstermez), toplam yazılan + mükerrer sayıları tutar."""
    c = admin_client
    _on_yukle(c, _s("UYD-Y-0", 0))
    pj = _paket(c, ("a.xlsx", _kitap([_s("UYD-Y-0", 0), _s("UYD-A-0", 1), _s("UYD-A-0", 1)])),
                ("b.xlsx", _kitap([_s("UYD-A-0", 1), _s("UYD-B-0", 2)])))
    on = _tur(pj)["mukerrer"]
    govde = {"turler": [_karar(pj, mukerrer_secim=secim)]}
    kj = _ap(c, pj, govde, dry_run=True).json()
    j = _ap(c, pj, govde).json()
    assert j["ok"], j
    assert on["dosya_ici"] == 1                                       # a.xlsx'te A-0 birebir iki kez (Ş2: atlanmaz)
    for x in (kj, j):
        top = {a: sum(k["mukerrer"][a] for k in x["kaynaklar"]) for a in ("dosyalar_arasi", "veritabaninda",
                                                                         "dosya_ici")}
        assert top == {a: on[a] for a in top}, (top, on)
        beklenen = on["toplam"] - on["dosya_ici"] if secim == "atla" else 0      # güncelle: kimlikli satır atlanmaz
        assert sum(k["mukerrer_atlandi"] for k in x["kaynaklar"]) == beklenen
        for k in x["kaynaklar"]:                      # 'Atlanan' (skipped) mükerrer atlananı içerir (boşaltılan satır)
            assert (k["skipped"] or 0) >= k["mukerrer_atlandi"], k
    assert _sayim(kj) == _sayim(j)
    if secim == "guncelle":                           # b'deki A-0'ı kuru "eklenecek" sayar, gerçekte a yazdığı için
        b_k = next(k for k in kj["kaynaklar"] if k["dosya"] == "b.xlsx")       # güncellenir — ayrım tutmaz (bilinen)
        b_g = next(k for k in j["kaynaklar"] if k["dosya"] == "b.xlsx")
        assert (b_k["inserted"], b_k["updated"]) != (b_g["inserted"], b_g["updated"])


# ── Ş1 (KAPI kararı 2026-10-02): tür kararında seçim gönderilmezse sunucu varsayılanı da 'guncelle' ──────────────

def test_s1_tur_karari_secimsiz_varsayilan_guncelle(admin_client, db_path):
    """Tür kararı mukerrer_secim'siz: güncelle (son kazanır, veritabanındaki kayıt güncellenir — sessiz atla yok).
    Tek kaynak çağrısında (kaynaklar[]) seçim yoksa atlama yok: alan null kalır."""
    c = admin_client
    _on_yukle(c, _s("UYD-G-0", 0, notu="eski"))
    pj = _paket(c, ("a.xlsx", _kitap([_s("UYD-G-0", 0, notu="yeni"), _s("UYD-G-1", 1)])),
                ("b.xlsx", _kitap([_s("UYD-G-1", 1, notu="son")])))
    j = _ap(c, pj, {"turler": [_karar(pj)]}).json()
    assert j["ok"], j
    assert all(x["mukerrer_secim"] == "guncelle" for x in j["kaynaklar"]), j["kaynaklar"]
    assert sum(x["mukerrer_atlandi"] for x in j["kaynaklar"]) == 0
    assert "yeni" in _ekler(db_path, "UYD-G-0")                       # veritabanındaki kayıt güncellendi
    assert "son" in _ekler(db_path, "UYD-G-1")                        # son dosya kazandı
    pj2 = _paket(c, ("k.xlsx", _kitap([_s("UYD-G-0", 0), _s("UYD-G-0", 0)])))
    tk = _tur(pj2)
    kd = next(k for k in pj2["kaynaklar"] if k["dosya"] == "k.xlsx")
    j2 = _ap(c, pj2, {"kaynaklar": [{"kaynak": kd["kaynak"], "veri_turu": "orders", "mapping": tk["esleme"]["mapping"]
                                     if tk else kd["esleme"]["mapping"], "gerekce": "uydurma"}]}).json()
    assert j2["ok"] and j2["kaynaklar"][0]["mukerrer_secim"] is None and j2["kaynaklar"][0]["mukerrer_atlandi"] is None


# ── Tur 21-E D1 (DENETIM-22B): K1'in TEKLİF dalı — replace silme kapsamı talep no + firma ─────────────────────────

H_TK = ["Dahili Sipariş No", "RFQ No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Malzeme Kodu", "Fiyat",
        "Miktar", "Para Birimi", "Teklif Tarihi"]


def _q(talep, rfq, ted, urun, fiyat=100.0, firma="01"):
    return [talep, rfq, firma, ted, f"Uyd Malz {urun}", f"UM-{urun}", fiyat, 5, "TRY", "10.01.2026"]


def _teklifler(db_path):
    con = sqlite3.connect(db_path)
    try:
        return sorted(tuple(r) for r in con.execute(
            "SELECT q.internal_req_no, s.name FROM quotes q LEFT JOIN suppliers s ON s.id = q.supplier_id"))
    finally:
        con.close()


def test_d1_teklif_replace_sonrasi_atla_kayit_kaybolmaz(admin_client, db_path):
    """DB'de UYD-T-1/Ted A ve UYD-T-9/Ted A. r.xlsx (ayrı eşle, tümünü yaz) T-1 grubunu (talep no + firma) siler ve
    yalnız Ted C yazar; a.xlsx (tür kartı, atla) T-1/Ted A'yı içerir. Kapsam anahtarı teklif dalında yanlışsa
    T-1/Ted A 'veritabanında' sayılıp atlanır → silinmiş ve yazılmamış olur (DENETIM-22B D1 yeniden üretimi)."""
    c = admin_client
    pj0 = _paket(c, ("q0.xlsx", _kitap([_q("UYD-T-1", "UYD-R-1", "Uyd Ted A", "X"),
                                        _q("UYD-T-9", "UYD-R-9", "Uyd Ted A", "X")], H_TK)))
    assert _ap(c, pj0, {"turler": [_karar(pj0, "quotes")]}).json()["ok"]
    pj = _paket(c, ("a.xlsx", _kitap([_q("UYD-T-1", "UYD-R-1", "Uyd Ted A", "X"),
                                      _q("UYD-T-9", "UYD-R-9", "Uyd Ted A", "X")], H_TK)),
                ("b.xlsx", _kitap([_q("UYD-T-5", "UYD-R-5", "Uyd Ted A", "X")], H_TK)),
                ("r.xlsx", _kitap([_q("UYD-T-1", "UYD-R-1", "Uyd Ted C", "X")[:-1]], H_TK[:-1])))
    t = _tur(pj, "quotes")
    rk = next(d for d in t["dosyalar"] if d["ad"] == "r.xlsx")
    kr = next(k for k in pj["kaynaklar"] if k["dosya"] == "r.xlsx")
    govde = {"turler": [_karar(pj, "quotes", mukerrer_secim="atla")],
             "kaynaklar": [{"kaynak": rk["kaynak"], "veri_turu": "quotes", "mapping": kr["esleme"]["mapping"],
                            "mode": "replace", "replace_onay": True, "gerekce": "uydurma"}]}
    kj = _ap(c, pj, govde, dry_run=True).json()
    j = _ap(c, pj, govde).json()
    assert j["ok"], j
    q = _teklifler(db_path)
    assert ("UYD-T-1", "Uyd Ted A") in q, ("T-1/Ted A kayboldu", q)
    assert ("UYD-T-1", "Uyd Ted C") in q and ("UYD-T-9", "Uyd Ted A") in q and ("UYD-T-5", "Uyd Ted A") in q
    a = next(x for x in j["kaynaklar"] if x["dosya"] == "a.xlsx")
    assert a["mukerrer"]["veritabaninda"] == 1 and a["mukerrer_atlandi"] == 1     # yalnız T-9 (kapsam dışı talep)
    assert {x["dosya"]: x["mukerrer_atlandi"] for x in kj["kaynaklar"]} ==         {x["dosya"]: x["mukerrer_atlandi"] for x in j["kaynaklar"]}
