"""Tur 89-G (karar: "kendime rapor gönderemiyorum" · "gelen PDF'in nasıl göründüğünü bilmiyorum"). Yüzey: YETKİ + gelen.
Kapsar: Paylaş'ta kendini kişi olarak seçen kendi kutusuna alır (profil yoluyla almaz) · paylaşamayan rol başkasına
gönderemez · hazır rapor KAYDI (Paylaş = Raporlarım'a kopya) alıcıya hazır rapor olarak gider (önceden herkese "boş")
ve görüntü hazır rapor yanıtı biçiminde (aynı sayılar/sıra, sütun grupları, yönetici özeti adayları) · 50 satırda kesilen
görüntü "kesildi" + toplam satır der · eski görüntü (alan yok) okunur · ad gizli okuyanda görüntü tablosundan ad sütunu
düşer. Veriler uydurma."""
import json
import sqlite3

from app.routers import raporlar as RR
from app.services import rapor_paylasim as P
from tests.test_r3_paylasim_zamanlama import _rapor, kur  # noqa: F401  (kur = pytest fikstürü)
from tests.test_t60b_gozuyle_bak import _istemci, _profil, _r3_kullanici
from tests import test_firma_yetki_detektor as D
from app import yetki_profili as YP


def _kutu(c):
    r = c.get("/api/raporlar/gelen")
    assert r.status_code == 200, r.text
    return r.json()["kayitlar"]


def _ben(ids):
    return {"tur": "kullanici", "id": ids["admin"]}


def test_kendine_paylas_kendi_kutusuna_duser(kur):
    a, ids = kur["admin"], kur["ids"]
    rid = _rapor(a, "Kendime 89G")
    r = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [_ben(ids), {"tur": "kullanici", "id": ids["ayse"]}]})
    assert r.status_code == 200, r.text
    t = r.json()["teslim"]
    assert (t["gonderilen"], t["bos_yetki"], t["hata"]) == (2, 0, 0)
    assert {k["id"] for k in t["kisiler"] if k["durum"] == "gitti"} == {ids["admin"], ids["ayse"]}
    benim = _kutu(a)
    assert len(benim) == 1 and benim[0]["rapor_id"] == rid
    assert a.get(f"/api/raporlar/gelen/{benim[0]['id']}").json()["ozet"]["tur"] == "kayitli"
    # aynı paylaşım yeniden kaydedilince kendine ikinci kayıt yok
    r = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [_ben(ids), {"tur": "kullanici", "id": ids["ayse"]}]})
    assert r.json()["teslim"]["gonderilen"] == 0 and len(_kutu(a)) == 1


def test_profil_yoluyla_paylasana_kayit_yazilmaz(kur):
    a, ids = kur["admin"], kur["ids"]
    rid = _rapor(a, "Herkese 89G")
    r = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "profil", "id": P.TUM_KULLANICILAR}]})
    assert r.status_code == 200, r.text
    assert ids["admin"] not in {k["id"] for k in r.json()["teslim"]["kisiler"]}
    assert _kutu(a) == []


def test_paylasamaz_rol_baskasina_gonderemez(kur):
    a, ids = kur["admin"], kur["ids"]
    ekranlar = sorted((set(YP.IZLEYICI_EKRANLARI) | {"rapor.kur", "rapor.zamanla"}) - {"rapor.paylas"})
    pid = _profil(a, "Paylasamaz 89G", None, ekranlar)
    uid = _r3_kullanici(a, "k_paylasamaz", pid)
    c = _istemci("k_paylasamaz", "Yeni-Sifre-2026")
    rid = _rapor(c, "Paylaşamaz rapor")
    for hedef in ({"tur": "kullanici", "id": ids["ayse"]}, {"tur": "profil", "id": kur["p_a"]}):
        r = c.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [hedef]})
        assert r.status_code == 403, r.text
    assert _kutu(kur["ayse"]) == []
    db = sqlite3.connect(kur["db"])
    assert db.execute("SELECT COUNT(*) FROM rapor_paylasim WHERE rapor_id = ?", (rid,)).fetchone()[0] == 0
    # alıcı listesi yine yalnız kendisi (Zamanla'da kendine gönderir)
    d = c.get("/api/raporlar/alicilar").json()
    assert [k["id"] for k in d["kullanicilar"]] == [uid] and d.get("yalniz_kendi") is True


def test_hazir_kaydi_paylasimi_hazir_gorunumle_gider(kur):
    a, ids = kur["admin"], kur["ids"]
    r = a.post("/api/raporlar", json={"name": "Dönem özeti (paylaşım)", "hazir": {"id": "donem-ozeti"}})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    r = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [_ben(ids), {"tur": "kullanici", "id": ids["ayse"]}]})
    t = r.json()["teslim"]
    assert (t["gonderilen"], t["bos_yetki"], t["hata"]) == (2, 0, 0), t
    g = _kutu(a)[0]
    assert g["baslik"] == "Dönem özeti (paylaşım)"
    d = a.get(f"/api/raporlar/gelen/{g['id']}").json()
    assert d["yetki_degisti"] is False, d.get("yetki_mesaji")   # hazır kaydı motor tanımı taşımaz; kapalı sayılmaz
    oz = d["ozet"]
    assert oz["tur"] == "hazir"
    hg = oz["hazir_gorunum"]
    canli = a.get("/api/raporlar/hazir/donem-ozeti").json()
    assert hg["id"] == "donem-ozeti" and hg["cevap"] == canli["cevap"]
    assert [s["anahtar"] for s in hg["sayilar"]] == [s["anahtar"] for s in canli["sayilar"]]
    assert len(hg["sayilar"]) > 4 or len(canli["sayilar"]) <= 4          # eski görüntünün 4 sınırı yok
    if canli.get("tablo"):
        assert [(c["anahtar"], c.get("grup")) for c in hg["tablo"]["sutunlar"]] == \
               [(c["anahtar"], c.get("grup")) for c in canli["tablo"]["sutunlar"]]
        assert all("kayit" not in s for s in hg["tablo"]["satirlar"])
        assert hg["yonetici"]["listelenen"] == len(canli["tablo"]["satirlar"])
    assert hg["dayanak"]["kayit"] == canli["dayanak"]["kayit"]
    # alıcı (ayşe) kendi yetkisiyle hazır rapor olarak alır — "boş olduğu için gitmedi" değil
    assert _kutu(kur["ayse"])[0]["tur"] == "hazir"


def test_hazir_kaydi_alici_yalniz_yetkili_firmalarini_gorur(kur):
    """YETKİ: hazır kaydı alıcının KENDİ firma kapsamıyla üretilir (ayşe = yalnız A); B firmasına süzülmüş kayıt alıcıda
    süzgeç düşünce GENİŞLEMEZ (A'nın tamamı gönderilmez) → 'yetki' ile gitmez."""
    a, ids = kur["admin"], kur["ids"]
    rid = a.post("/api/raporlar", json={"name": "Tedarikçi 89G", "hazir": {"id": "tedarikci-harcama"}}).json()["id"]
    t = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [_ben(ids), {"tur": "kullanici", "id": ids["ayse"]}]}
              ).json()["teslim"]
    assert (t["gonderilen"], t["bos_yetki"], t["hata"]) == (2, 0, 0), t
    benim = a.get(f"/api/raporlar/gelen/{_kutu(a)[0]['id']}").text
    assert "GIZLI-B" in benim                                   # pozitif kontrol: tüm firmalı paylaşan B'yi görür
    ayse = kur["ayse"]
    k = _kutu(ayse)
    assert len(k) == 1 and k[0]["tur"] == "hazir"
    r = ayse.get(f"/api/raporlar/gelen/{k[0]['id']}")
    assert r.json()["yetki_degisti"] is False and r.json()["cevap"], r.text[:400]
    metin = r.text
    for i in D.ISARETLER:
        assert i not in metin, (i, metin[:400])
    # B'ye süzülmüş kayıt: alıcıda süzgeç tamamen düşer → gönderilmez (A'ya genişlemez)
    r = a.post("/api/raporlar", json={"name": "Yalnız B 89G", "hazir": {"id": "tedarikci-harcama", "firma": D.B}})
    assert r.status_code == 200, r.text
    t = a.put(f"/api/raporlar/{r.json()['id']}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": ids["ayse"]}]}
              ).json()["teslim"]
    assert (t["gonderilen"], t["bos_yetki"]) == (0, 1), t
    assert len(_kutu(ayse)) == 1


def test_hazir_kaydi_satinalmaci_adi_ad_gizli_aliciya_gitmez(kur):
    """YETKİ: ad anahtarı kapalı alıcı — satınalmacı sütunlu hazır kayıt hiç gitmez; dönem özeti gider ama içinde
    satınalmacı adı yok. Ad açık alıcı aynı raporda adı görür (pozitif kontrol)."""
    from tests.test_t53_yetki_devri import _kullanici
    a, ids = kur["admin"], kur["ids"]
    gizli, guid, _ = _kullanici(a, "adgizli89", cikar={"kisi.satinalmaci_adi"})
    acik, auid, _ = _kullanici(a, "adacik89")
    adlar = (D.ALICI_ORTAK, "Uyd Alici A", "GIZLI-B-ALICI")
    rid = a.post("/api/raporlar", json={"name": "Satınalmacı 89G", "hazir": {"id": "satinalmaci"}}).json()["id"]
    t = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": guid},
                                                                  {"tur": "kullanici", "id": auid}]}).json()["teslim"]
    assert (t["gonderilen"], t["bos_yetki"]) == (1, 1), t
    assert _kutu(gizli) == []
    k = _kutu(acik)
    assert len(k) == 1 and "Uyd Alici A" in acik.get(f"/api/raporlar/gelen/{k[0]['id']}").text
    rid = a.post("/api/raporlar", json={"name": "Dönem 89G", "hazir": {"id": "donem-ozeti"}}).json()["id"]
    t = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": guid}]}).json()["teslim"]
    assert t["gonderilen"] == 1, t
    metin = gizli.get(f"/api/raporlar/gelen/{_kutu(gizli)[0]['id']}").text + gizli.get("/api/raporlar/gelen").text
    for ad in adlar:
        assert ad not in metin, (ad, metin[:400])


def _tablo(n):
    return {"id": "donem-ozeti", "soru": "Dönem özeti", "cevap": "c", "sayilar": [{"anahtar": f"s{i}"} for i in range(6)],
            "dayanak": {"kayit": 5}, "kilit": None, "grafik": None,
            "tablo": {"sutunlar": [{"anahtar": "urun", "baslik": "Ürün", "grup": ""},
                                   {"anahtar": "buyer", "baslik": "Satınalmacı", "grup": "Kişi"}],
                      "satirlar": [{"urun": f"U{i}", "buyer": "Ali", "tasarruf": (500 if i == n - 1 else i % 3 - 1),
                                    "teklifli": 0 if i == n - 2 else 1, "harcama": 10.0 + i, "kayit": {"tur": "urun", "id": i}}
                                   for i in range(n)],
                      "toplam": {"harcama": 1.0}, "satir_sayisi": n, "kesildi": False}}


def test_gorunum_50_satirda_kesilir_sessiz_degil_ve_adaylar_tum_listeden():
    g = P.hazir_gorunumu(_tablo(120))
    t = g["tablo"]
    assert len(t["satirlar"]) == P.GORUNTU_SATIR and t["satir_sayisi"] == 120 and t["kesildi"] is True
    assert len(g["sayilar"]) == 6 and t["kayit_sutun"] is None
    adlar = [s["urun"] for s in g["yonetici"]["satirlar"]]
    assert "U119" in adlar and "U118" in adlar                      # 50'nin dışındaki en yüksek tasarruf ve kıyassız
    assert g["yonetici"]["listelenen"] == 120
    assert all("kayit" not in s for s in t["satirlar"] + g["yonetici"]["satirlar"])
    kisa = P.hazir_gorunumu(_tablo(10))
    assert kisa["tablo"]["kesildi"] is False and len(kisa["tablo"]["satirlar"]) == 10
    assert "yonetici" not in P.hazir_gorunumu(dict(_tablo(10), id="tedarikci-harcama"))


def test_eski_goruntu_okunur_ve_ad_gizli_okuyanda_gorunum_tablosundan_ad_duser(kur):
    a, ids = kur["admin"], kur["ids"]
    eski = {"tur": "hazir", "soru": "S", "cevap": "Eski", "sayilar": [], "sutunlar": [], "satirlar": [],
            "satir_sayisi": 0, "dayanak": None, "veri_yok": False}
    db = sqlite3.connect(kur["db"])
    cur = db.execute("INSERT INTO gelen_raporlar(kullanici_id, hazir_id, olusma, kapsam, baslik, ozet_json) "
                     "VALUES (?,?,?,?,?,?)", (ids["admin"], "donem-ozeti", "2026-11-01 08:00", "{}", "Eski", json.dumps(eski)))
    db.commit()
    r = a.get(f"/api/raporlar/gelen/{cur.lastrowid}")
    assert r.status_code == 200, r.text
    assert r.json()["ozet"]["cevap"] == "Eski" and "hazir_gorunum" not in r.json()["ozet"]
    oz = dict(eski, hazir_gorunum=P.hazir_gorunumu(_tablo(60)))
    yeni, cikti = RR.gelen_ad_ayikla(oz)
    t = yeni["hazir_gorunum"]["tablo"]
    assert cikti and [c["anahtar"] for c in t["sutunlar"]] == ["urun"]
    assert "Ali" not in json.dumps(yeni["hazir_gorunum"], ensure_ascii=False)


def _gelen_ac(c):
    k = _kutu(c)
    assert len(k) == 1, k
    r = c.get(f"/api/raporlar/gelen/{k[0]['id']}")
    assert r.status_code == 200, r.text
    return k[0], r.json()


def test_hazir_kaydi_kismi_dusus_uyarisi_gorunumde_ve_kapsamda(kur):
    """Denetim KIRMIZI: kişi izni olmayan alıcıda satınalmacı süzgeci düşer, rapor GENİŞLER — sessiz kalmaz: görüntüde
    sayılı uyarı (düşen değerin adı yok), kapsam metni "kendi süzgeci" demez. Tüm süzgeci uygulanan alıcıda uyarı yok."""
    from tests.test_t53_yetki_devri import _kullanici
    a, ids = kur["admin"], kur["ids"]
    kisisiz, kuid, _ = _kullanici(a, "kisisiz89d", cikar={"ekip.kisi"})
    kisili, kiuid, _ = _kullanici(a, "kisili89d")
    r = a.post("/api/raporlar", json={"name": "Yalniz Uyd Alici A", "hazir": {
        "id": "tedarikci-harcama", "f": ["satinalmaci:Uyd Alici A", "evrak_tipi:SA|SD|PO001"]}})
    assert r.status_code == 200, r.text
    t = a.put(f"/api/raporlar/{r.json()['id']}/paylasim", json={"hedefler": [
        {"tur": "kullanici", "id": kuid}, {"tur": "kullanici", "id": kiuid}]}).json()["teslim"]
    assert (t["gonderilen"], t["bos_yetki"]) == (2, 0), t
    satir, d = _gelen_ac(kisisiz)
    hg = d["ozet"]["hazir_gorunum"]
    # satınalmacı (kişi izni yok) + evrak tipinin alıcı kapsamında bulunmayan 2 değeri = 3; tek uyarı, sayı doğru
    assert hg["uyarilar"] == [P.kismi_dusus_uyarisi(3)]
    assert "Raporun 3 süzgeci yetkiniz ya da kapsamınız dışında kaldığı için uygulanamadı" in hg["uyarilar"][0]
    assert "daha geniş kapsamla" in hg["uyarilar"][0]
    assert "Uyd Alici A" not in json.dumps(hg["uyarilar"], ensure_ascii=False)
    assert satir["kapsam"]["donem"] == P.paylasim_kapsam_donemi(3) and "ve süzgeci" not in satir["kapsam"]["donem"]
    satir, d = _gelen_ac(kisili)          # kişi izni var: yalnız evrak tipinin 2 bulunmayan değeri düşer
    assert d["ozet"]["hazir_gorunum"]["uyarilar"] == [P.kismi_dusus_uyarisi(2)]
    # tüm süzgeci uygulanan alıcı: uyarı yok, kapsam "kendi dönemi ve süzgeci"
    tam, tuid, _ = _kullanici(a, "kisitam89d")
    r = a.post("/api/raporlar", json={"name": "Yalniz Uyd Alici A tam", "hazir": {
        "id": "tedarikci-harcama", "f": ["satinalmaci:Uyd Alici A"]}})
    t = a.put(f"/api/raporlar/{r.json()['id']}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": tuid}]}).json()
    assert t["teslim"]["gonderilen"] == 1, t
    satir, d = _gelen_ac(tam)
    assert d["ozet"]["hazir_gorunum"]["uyarilar"] == []
    assert satir["kapsam"]["donem"] == "Raporun kendi dönemi ve süzgeci"


def _excel_dayanak(uid, rid):
    """Alıcının yetkisiyle (zamanlanmış gönderimin yolu) hazır rapor kaydının Excel eki → Dayanak satırları (A, B)."""
    import io
    import openpyxl
    from app.database import get_db
    conn = get_db()
    try:
        e = YP.kullanici_etkin(conn, uid)
        user = P.kullanici_sozlugu(conn, uid, e, zamanlama={"eylemler": []})
        s = P.hesapla({"rapor_id": rid}, e, user, None, None, [], yil_ez=False)
    finally:
        conn.close()
    assert s["tur"] == "hazir", s["tur"]
    ws = openpyxl.load_workbook(io.BytesIO(P._xlsx_uret(s, user)))["Dayanak"]
    return [(r[0], r[1]) for r in ws.iter_rows(min_col=1, max_col=2, values_only=True)]


def test_hazir_kaydi_excel_eki_kismi_dusus_notu_tasir(kur):
    """Görüntüdeki kısmi düşüş uyarısı Excel ekinde de yazar (pano yalan söylemez: dar kapsam adlı dosya genişlediğini
    söyler) — kayıtlı raporun Excel'i gibi Dayanak'ta "Not" satırı, Kapsam'ın hemen altında. Düşüş yoksa satır yok."""
    from tests.test_t53_yetki_devri import _kullanici
    a = kur["admin"]
    _, kuid, _ = _kullanici(a, "kisisiz89x", cikar={"ekip.kisi"})
    _, tuid, _ = _kullanici(a, "kisitam89x")
    r = a.post("/api/raporlar", json={"name": "Yalniz Uyd Alici A x", "hazir": {
        "id": "tedarikci-harcama", "f": ["satinalmaci:Uyd Alici A", "evrak_tipi:SA|SD|PO001"]}})
    assert r.status_code == 200, r.text
    satirlar = _excel_dayanak(kuid, r.json()["id"])
    notlar = [b for k, b in satirlar if k == "Not" and "süzgeci" in str(b)]
    assert notlar == [P.kismi_dusus_uyarisi(3)], satirlar
    anahtar = [k for k, _ in satirlar]
    assert anahtar[anahtar.index("Kapsam") + 1] == "Not"
    assert "Uyd Alici A" not in " ".join(str(b) for _, b in satirlar if b is not None)
    r = a.post("/api/raporlar", json={"name": "Yalniz Uyd Alici A x tam", "hazir": {
        "id": "tedarikci-harcama", "f": ["satinalmaci:Uyd Alici A"]}})
    assert r.status_code == 200, r.text
    satirlar = _excel_dayanak(tuid, r.json()["id"])
    assert not [b for _, b in satirlar if "daha geniş kapsamla" in str(b)], satirlar
    anahtar = [k for k, _ in satirlar]
    assert anahtar[anahtar.index("Kapsam") + 1] == "Dayanak"


def test_kismi_dusus_metni_kayitli_ve_hazirda_ayni():
    assert P.kismi_dusus_uyarisi(2) == ("Raporun 2 süzgeci yetkiniz ya da kapsamınız dışında kaldığı için uygulanamadı; "
                                        "sonuç kalan süzgeçlerle, daha geniş kapsamla hesaplandı")
    assert P.paylasim_kapsam_donemi(0) == "Raporun kendi dönemi ve süzgeci"
    assert P.paylasim_kapsam_donemi(2) == ("Raporun kendi dönemi; 2 süzgeci yetki ya da kapsam dışında kaldığı için "
                                           "uygulanamadı, kalan süzgeçleriyle (daha geniş kapsam)")
    assert P.hazir_gorunumu({"id": "x", "uyarilar": ["u", 3]})["uyarilar"] == ["u"]
    assert P.hazir_gorunumu({"id": "x"})["uyarilar"] == []
