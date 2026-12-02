"""Tur 77 — tesis çekirdeği (docs/tesis/SEMA-YETKI-TASARIMI.md B, C).

Tesis kimliği (company_id, tesis_anahtari): çıplak tesis kodu tek başına kimlik DEĞİLDİR, iki firmada aynı `01` iki ayrı
tesistir. Değer kaleme yazılır, başlık kalemden türetilir, boş kalem doluya uydurulmaz. Ad önceliği görünümde kalır
(panel > döküm açıklaması > kod, `database.tesis_ad_gorunumu_sql`); içe aktarma `ad_panel`e ASLA yazmaz.

`importer`ı içe aktarmaz (döngü): `tesis_bak` sözlüğü, `aciklamalari_yaz` kalite sayacını parametre alır. Yazımlar `main.`
üstünden (aynı adlı geçici görünüm yazılamaz); `kapsama` yetki görünümlerinden OKUR, kısıtlı kullanıcıda süzülü sayar.
"""
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.services.kimlik import numara_anahtari

_TOPLU = 500   # SQLite değişken sınırına karşı parça boyu
KARISIK_ETIKET = "Karışık"    # karışık başlığın tek etiketi (S1=A): başlıkta tek tesis yok, kimlik NULL
ATANMAMIS_ETIKET = "Tesis atanmamış"   # kırılım kovası; liste ve kalem satırında atanmamış `tesis: None`dur
_TR_KATLA = str.maketrans("İŞĞÜÖÇ", "ISGUOC")


def _katla(deger: Any) -> str:
    """Karşılaştırma biçimi: `numara_anahtari` + Türkçe harf katlama. `Karisik`, `KARISIK`, `Karışık` aynı değerdir."""
    return (numara_anahtari(deger) or "").translate(_TR_KATLA)


# Denetim dönüşü (tasarım "KAPI kararları"): boş muamelesi gören değerler, `_katla` biçiminde.
# Kendi etiketlerimiz de: elle düzenlenmiş dökümde kod hücresine yazılsa tesis açmaz. `VERİ YOK`: panonun boş veri metni.
_YER_TUTUCU = frozenset(_katla(e) for e in ("N/A", "NA", "YOK", "NULL", "NONE", "NAN", "#N/A", "BOŞ", "TANIMSIZ",
                                            ATANMAMIS_ETIKET, "Atanmamış", KARISIK_ETIKET, "VERİ YOK"))


def tesis_etiket_sql(t: str = "t", c: str = "c") -> str:
    """Tek etiket: `<firma kodu> / <tesis kodu>`, ad koddan farklıysa ` - <ad>`. `t`: `tesisler` görünümü (name sütunu),
    `c`: `companies`. Ad yoksa `01 / 01`; boş ya da uydurma ad yok. Tek başına tesis kodu gösteren etiket yasak."""
    return (f"{c}.code || ' / ' || {t}.tesis_kodu || "
            f"CASE WHEN {t}.name <> {t}.tesis_kodu THEN ' - ' || {t}.name ELSE '' END")


def tesis_etiket_alt_sql(kimlik: str) -> str:
    """Kimlik ifadesinden etiket, korelasyonlu alt sorgu (`tesis_etiket_sql`). Atanmamışta NULL."""
    return (f"(SELECT {tesis_etiket_sql('t_e', 'c_e')} FROM tesisler t_e JOIN companies c_e ON c_e.id = t_e.company_id "
            f"WHERE t_e.id = {kimlik})")


def tesis_baslik_etiket_sql(b: str) -> str:
    """Başlık satırının etiketi: karışıksa `Karışık`, değilse kendi tesisi, atanmamışsa NULL. `b`: `tesis_id` ve
    `tesis_durumu` taşıyan başlık takma adı."""
    return f"CASE WHEN {b}.tesis_durumu = 'karisik' THEN '{KARISIK_ETIKET}' ELSE {tesis_etiket_alt_sql(b + '.tesis_id')} END"


def etiketler(conn, kimlikler: Iterable[Any]) -> Dict[int, str]:
    """{tesis id: etiket}; bağlantının gördüğü tesisler (kısıtlı kullanıcıda izinli firmalar)."""
    out: Dict[int, str] = {}
    for parca in _parcala({int(k) for k in kimlikler if k is not None}):
        out.update({r[0]: r[1] for r in conn.execute(
            f"SELECT t.id, {tesis_etiket_sql('t', 'c')} FROM tesisler t JOIN companies c ON c.id = t.company_id "
            f"WHERE t.id IN ({','.join('?' * len(parca))})", parca)})
    return out


def satir_etiketle(conn, satirlar: Iterable[dict]) -> Iterable[dict]:
    """Yanıt satırlarının son adımı, yerinde: `tesis_id` ve `tesis` firma alanlarının yanına. `tesis_durumu` karışıksa kimlik
    NULL, etiket `Karışık`; atanmamışta `tesis: None`. Kapı kapalıyken (`boyut_acik`) alanlar boştur: yanıt yalnız boş ek alan
    farkı taşır (KAPI kararı). `tesis_durumu` satırda yoksa eklenmez."""
    liste = list(satirlar)
    if not liste:
        return satirlar
    acik = boyut_acik(conn)
    harita = etiketler(conn, (s.get("tesis_id") for s in liste)) if acik else {}
    for s in liste:
        if not acik:
            s["tesis_id"] = s["tesis"] = None
            if "tesis_durumu" in s:
                s["tesis_durumu"] = None
        elif s.get("tesis_durumu") == "karisik":
            s["tesis_id"], s["tesis"] = None, KARISIK_ETIKET
        else:
            s["tesis"] = harita.get(s.get("tesis_id"))
    return satirlar


def yer_tutucu_mu(deger: Any) -> bool:
    """Sabit yer tutucu küme; büyük/küçük harf, boşluk ve Türkçe harf (`_katla`) duyarsız."""
    k = _katla(deger)
    return bool(k) and k in _YER_TUTUCU


def karisik_etiketi_mi(deger: Any) -> bool:
    """Hücre karışık başlık etiketi mi; büyük/küçük harf, boşluk ve Türkçe harf (`_katla`) duyarsız."""
    return _katla(deger) == _katla(KARISIK_ETIKET)


def etiket_bicimi_mi(kod: Any) -> bool:
    """Tesis etiketi biçimi (`<firma> / <kod>`): panel etiketi kod sanılmaz. Boşluksuz bölü (`A1/01`) gerçek kod olabilir."""
    return " / " in " ".join(str(kod).split())


def gecerli_anahtar(kod: Any) -> Optional[str]:
    """Kimlik anahtarı; boş, yalnız noktalama (harf/rakam yok), yer tutucu ya da tesis etiketi (`<firma> / <kod>`, ` - <ad>` ile
    de: "Tesis Kodu" sütunu silinmiş dökümde Tesis etiketi hayalet tesis açmaz) → None. Boş kolon koruması da aynı kümeyi
    kullanır."""
    k = numara_anahtari(kod)
    if etiket_bicimi_mi(kod):
        return None
    return k if k and any(ch.isalnum() for ch in k) and not yer_tutucu_mu(kod) else None


def sifir_kod_mu(kod: Any) -> bool:
    """`0`, `00`, `000`: geçerli kod (tesis açar) ama kaynakta "tesis yok" anlamına gelebilir; kalite raporuna düşer."""
    return gecerli_anahtar(kod) == "0"


def gecerli_aciklama(deger: Any) -> Optional[str]:
    """Boşluğu teklenmiş açıklama; en az bir harf taşımıyorsa (`-`, `0`, `123`) ya da yer tutucuysa None. `Fabrika 2` geçerli."""
    metin = " ".join(str(deger).split()) if deger is not None else ""
    return metin if any(ch.isalpha() for ch in metin) and not yer_tutucu_mu(metin) else None


def tesis_bak(conn, sozluk, company_id: int, kod: Any) -> Tuple[Optional[int], str]:
    """Bu firmanın `sozluk`ünde (AnahtarliSozluk, numara_anahtari; ham yazım → tesis id) kodu bulur, yoksa açar.
    Dönüş (id, durum): `mevcut` · `yazim_farki` ("1" = "01") · `yeni` · `gecersiz` (id None, tesis açılmaz).
    Tesis yükleme damgası taşımaz: firma gibi kullanıcı alanıdır, sıfırlamada kalır (veri_yonetimi)."""
    anahtar = gecerli_anahtar(kod)
    if anahtar is None:
        return None, "gecersiz"
    if kod in sozluk:
        tid = sozluk[kod]
        return tid, ("mevcut" if kod in sozluk.birebir else "yazim_farki")
    tid = conn.execute("INSERT INTO main.tesisler(company_id, tesis_kodu, tesis_anahtari) VALUES(?, ?, ?)",
                       (company_id, kod, anahtar)).lastrowid
    sozluk.setdefault(kod, tid)
    return tid, "yeni"


def _parcala(kimlikler: Iterable[int]) -> Iterable[List[int]]:
    liste = sorted(kimlikler)
    for i in range(0, len(liste), _TOPLU):
        yield liste[i:i + _TOPLU]


def baslik_kurali(kalem: int, dolu: int, farkli: int, tek: Optional[int]) -> Tuple[Optional[int], Optional[str]]:
    """Tasarım B başlık kuralı (tesis_id, tesis_durumu): hepsi aynı dolu → (o, tek) · iki farklı ya da dolu + boş →
    (NULL, karisik) · hepsi boş ya da kalemsiz → (NULL, NULL)."""
    if not kalem or not dolu:
        return None, None
    if farkli == 1 and dolu == kalem:
        return tek, "tek"
    return None, "karisik"


def basliklari_turet(conn, kimlikler: Iterable[int], tur: str = "siparis", temizle: bool = False) -> int:
    """Dokunulan başlıkları kalemlerinden türetir (aynı transaction). `tur`: `siparis` | `talep`. Yalnız değişen satır
    yazılır (tesissiz veride sıfır yazım). Dönen: güncellenen başlık sayısı. Talepte kaynak: dolu ya da karışıksa `dosya`;
    kalemi boş ve kaynağı `bagli_siparis` olan başlığa dokunulmaz (o türetme kalemden gelmez, `bagli_turet` hesaplar).
    Kalemi boş ve kaynağı `dosya` olan başlık `dosya` kalır (dosyada kolon vardı, değer boştu); `temizle` yalnız yeniden
    eşlemede: kolon eşlemeden çıkarıldıysa işaret de kalkar, talep yeniden türetilebilir olur."""
    if tur == "siparis":
        ust, alt, bag = "purchase_orders", "order_items", "order_id"
    else:
        ust, alt, bag = "requisitions", "requisition_items", "requisition_id"
    talep = tur != "siparis"
    say = 0
    for parca in _parcala(kimlikler):
        yer = ",".join("?" * len(parca))
        ek = ", b.tesis_kaynak" if talep else ""
        for r in conn.execute(
                f"SELECT b.id, b.tesis_id, b.tesis_durumu{ek}, COUNT(k.rowid), COUNT(k.tesis_id), "
                f"COUNT(DISTINCT k.tesis_id), MIN(k.tesis_id) FROM main.{ust} b "
                f"LEFT JOIN main.{alt} k ON k.{bag} = b.id WHERE b.id IN ({yer}) GROUP BY b.id", parca).fetchall():
            r = tuple(r)
            kaynak = r[3] if talep else None
            kalem, dolu, farkli, tek = r[-4:]
            tid, durum = baslik_kurali(kalem, dolu, farkli, tek)
            if talep:
                if durum is None and kaynak == "bagli_siparis":
                    continue
                yeni_kaynak = "dosya" if durum or (kaynak == "dosya" and not temizle) else None
                if (tid, durum, yeni_kaynak) != (r[1], r[2], kaynak):
                    conn.execute(f"UPDATE main.{ust} SET tesis_id=?, tesis_durumu=?, tesis_kaynak=? WHERE id=?",
                                 (tid, durum, yeni_kaynak, r[0]))
                    say += 1
            elif (tid, durum) != (r[1], r[2]):
                conn.execute(f"UPDATE main.{ust} SET tesis_id=?, tesis_durumu=? WHERE id=?", (tid, durum, r[0]))
                say += 1
    return say


def talep_kolon_isaretle(conn, kimlikler: Iterable[int], kolonsuz_firmalar: Iterable[int] = ()) -> int:
    """Kendi dökümünde Tesis Kodu kolonu olan talep `dosya` kaynaklıdır, hücre boş olsa da (tasarım C: dosya doğruluk
    kaynağı, boş hücre atanmamış kalır, bağlı siparişten doldurulmaz). `basliklari_turet` sonrası çağrılır; kalan satırların
    kalemleri boştur. Kolonu tamamen boş firma eşlenmemiş sayılır, işaretlenmez."""
    disla = ",".join(str(int(c)) for c in kolonsuz_firmalar)
    say = 0
    for parca in _parcala(kimlikler):
        say += conn.execute(
            "UPDATE main.requisitions SET tesis_id = NULL, tesis_durumu = NULL, tesis_kaynak = 'dosya' "
            f"WHERE id IN ({','.join('?' * len(parca))}) AND tesis_kaynak IS NOT 'dosya' AND company_id NOT IN ({disla})",
            parca).rowcount
    return say


def _bag_sql(anahtar: str) -> str:
    """Firma + bağ anahtarı başına tek tesis: bağlı kalemlerin HEPSİ aynı dolu tesisteyse o, aksi NULL (çok tesisli ya da
    dolu + boş karışık uydurulmaz). Firma grubun parçası: bağ firma sınırını geçmez."""
    return (f"SELECT po.company_id AS company_id, {anahtar} AS anahtar, "
            "CASE WHEN COUNT(*) = COUNT(oi.tesis_id) AND COUNT(DISTINCT oi.tesis_id) = 1 THEN MIN(oi.tesis_id) END AS tesis "
            "FROM main.order_items oi JOIN main.purchase_orders po ON po.id = oi.order_id "
            f"WHERE {anahtar} <> '' GROUP BY po.company_id, {anahtar}")


def bagli_turet(conn) -> Dict[str, int]:
    """Tasarım C "Hangi dökümde gelirse", TEK fonksiyon. Yalnız `tesis_kaynak` `dosya` OLMAYAN talep ve teklif satırları baştan
    hesaplanır, dosya kaynaklı değer asla ezilmez; dosya sırası sonucu değiştirmez. Bağ: talep (firma, req_key) ↔ kalem
    req_key; teklif (firma, internal_req_key) ↔ kalem talep anahtarı (`teklif_talep_anahtar_sql`, teklif bağıyla aynı kural),
    o anahtarla bağlı kalem yoksa ya da bağlı grup çok tesisliyse atanmamış
    kalır. Sonuç NULL ise kaynak da NULL. Talepte yalnız başlık yazılır, kalemler boş kalır.

    Tablo başına tek toplu UPDATE, yalnız değişen satıra yazar; çağıranın işleminde çalışır, kuru çalıştırmada onunla geri
    sarılır. Tesis yoksa hiçbir şey yazmaz. Dönen: güncellenen satır sayısı {talep, teklif}."""
    if conn.execute("SELECT 1 FROM main.tesisler LIMIT 1").fetchone() is None:
        return {"talep": 0, "teklif": 0}
    from app.services.analytics.tasarruf import teklif_talep_anahtar_sql     # döngü: analytics, filters üstünden tesis'e iner

    def hedef(deger: str) -> str:
        return f"CASE WHEN x.yeni IS NULL THEN NULL ELSE '{deger}' END"

    talep = conn.execute(
        f"UPDATE main.requisitions AS b SET tesis_id = x.yeni, tesis_durumu = {hedef('tek')}, "
        f"tesis_kaynak = {hedef('bagli_siparis')} "
        "FROM (SELECT r.id AS kimlik, g.tesis AS yeni FROM main.requisitions r "
        f"LEFT JOIN ({_bag_sql('oi.req_key')}) g ON g.company_id = r.company_id AND g.anahtar = r.req_key "
        "WHERE r.tesis_kaynak IS NOT 'dosya') AS x "
        f"WHERE b.id = x.kimlik AND (b.tesis_id IS NOT x.yeni OR b.tesis_durumu IS NOT {hedef('tek')} "
        f"OR b.tesis_kaynak IS NOT {hedef('bagli_siparis')})").rowcount
    teklif = conn.execute(
        f"UPDATE main.quotes AS b SET tesis_id = x.yeni, tesis_kaynak = {hedef('bagli_siparis')} "
        "FROM (SELECT q.id AS kimlik, i.tesis AS yeni "
        "FROM main.quotes q "
        f"LEFT JOIN ({_bag_sql(teklif_talep_anahtar_sql())}) i "
        "ON i.company_id = q.company_id AND i.anahtar = q.internal_req_key "
        "WHERE q.tesis_kaynak IS NOT 'dosya') AS x "
        f"WHERE b.id = x.kimlik AND (b.tesis_id IS NOT x.yeni OR b.tesis_kaynak IS NOT {hedef('bagli_siparis')})").rowcount
    return {"talep": talep, "teklif": teklif}


def turetilmis_sayilari(conn) -> Dict[str, int]:
    """Basis için: bağlı siparişten türetilmiş talep ve teklif sayısı, dosyadan gelenden ayrı. Yetki görünümlerinden okur."""
    return {"talep": conn.execute("SELECT COUNT(*) FROM requisitions WHERE tesis_kaynak = 'bagli_siparis'").fetchone()[0],
            "teklif": conn.execute("SELECT COUNT(*) FROM quotes WHERE tesis_kaynak = 'bagli_siparis'").fetchone()[0]}


class AciklamaToplayici:
    """Bir yüklemede varlık başına (firma ya da tesis kimliği) görülen geçerli açıklamalar. Boş ya da geçersiz değer
    (`gecerli_aciklama`) sayılmaz, üzerine yazmaz, çelişki de üretmez; yazım farkı
    yalnız boşluktur (kırpılır, iç boşluk teklenir), büyük/küçük harf farkı farklı değerdir."""

    def __init__(self) -> None:
        self.gorulen: Dict[Any, Dict[str, None]] = {}

    def ekle(self, varlik: Any, deger: Any) -> None:
        metin = gecerli_aciklama(deger)
        if metin:
            self.gorulen.setdefault(varlik, {})[metin] = None

    def tek(self) -> Dict[Any, str]:
        return {v: next(iter(d)) for v, d in self.gorulen.items() if len(d) == 1}

    def celiskili(self) -> Dict[Any, List[str]]:
        return {v: list(d) for v, d in self.gorulen.items() if len(d) > 1}


def aciklama_toplayici() -> AciklamaToplayici:
    return AciklamaToplayici()


def aciklamalari_yaz(conn, firma: Optional[AciklamaToplayici], tesis: Optional[AciklamaToplayici],
                     yeni_firmalar: Iterable[int] = (), kalite: Any = None) -> None:
    """Yükleme sonunda BİR kez (tasarım C). Dosyada tek farklı dolu açıklama → `main.companies.name` /
    `main.tesisler.aciklama` onunla güncellenir. İki farklı açıklama → hiçbiri yazılmaz, eski kalır, `aciklama_celiskili`
    uyarısı; sessiz seçim yok. Bu yüklemede açılan firma çelişkide kod adıyla kalır (satır başı ilk değer kalmaz).
    Boş açıklama hiçbir zaman ezmez; panel katmanına (`ad_panel`, `code_dictionary`) dokunulmaz."""
    yeni = set(yeni_firmalar)

    def kaydet(kategori, alan, deger):
        if kalite is not None:
            kalite.record(kategori, alan, None, deger)

    if firma is not None:
        for cid, ad in firma.tek().items():
            r = conn.execute("SELECT code, name FROM main.companies WHERE id=?", (cid,)).fetchone()
            if r is not None and r[1] != ad:
                conn.execute("UPDATE main.companies SET name=? WHERE id=?", (ad, cid))
                if cid not in yeni:
                    kaydet("aciklama_degisti", "company_name", f"{r[0]}: {ad}")
        for cid, degerler in firma.celiskili().items():
            r = conn.execute("SELECT code FROM main.companies WHERE id=?", (cid,)).fetchone()
            if r is None:
                continue
            if cid in yeni:
                conn.execute("UPDATE main.companies SET name=? WHERE id=?", (r[0], cid))
            kaydet("aciklama_celiskili", "company_name", f"{r[0]}: " + " | ".join(degerler)[:200])
    if tesis is not None:
        etiket = ("SELECT c.code, t.tesis_kodu, t.aciklama FROM main.tesisler t "
                  "JOIN main.companies c ON c.id = t.company_id WHERE t.id=?")
        for tid, ad in tesis.tek().items():
            r = conn.execute(etiket, (tid,)).fetchone()
            if r is not None and r[2] != ad:
                conn.execute("UPDATE main.tesisler SET aciklama=? WHERE id=?", (ad, tid))
                if r[2] is not None:
                    kaydet("aciklama_degisti", "tesis_aciklamasi", f"{r[0]} / {r[1]}: {ad}")
        for tid, degerler in tesis.celiskili().items():
            r = conn.execute(etiket, (tid,)).fetchone()
            if r is not None:
                kaydet("aciklama_celiskili", "tesis_aciklamasi", f"{r[0]} / {r[1]}: " + " | ".join(degerler)[:200])


def kapsama(conn) -> Dict[str, int]:
    """Atanmış / atanmamış kalem ve sipariş sayısı. Yetki görünümlerinden okur (kısıtlı kullanıcıda süzülü)."""
    k = tuple(conn.execute("SELECT COUNT(*), COUNT(tesis_id) FROM order_items").fetchone())
    s = tuple(conn.execute("SELECT COUNT(*), COALESCE(SUM(tesis_durumu = 'tek'), 0), "
                           "COALESCE(SUM(tesis_durumu = 'karisik'), 0) FROM purchase_orders").fetchone())
    return {"kalem_atanmis": k[1], "kalem_atanmamis": k[0] - k[1], "siparis_tek": s[1], "siparis_karisik": s[2],
            "siparis_atanmamis": s[0] - s[1] - s[2]}


def boyut_acik(conn) -> bool:
    """Tesis görünürlük kapısı, TEK okuyan (tasarım F 5, 8): `settings.tesis_boyutu` `kapali` değil (satır yoksa açık) VE bu bağlantının gördüğü
    veride atanmış kalem var. Yalnız görünürlüğü yönetir (alan listesi, `dim=tesis`, tesis listesi); yetki bayraktan
    bağımsızdır. Süzgeci kapatmaz: kayıtlı `?f=tesis:` kapıdan bağımsız uygulanır, tüm veriyi "süzülü" diye göstermez."""
    r = conn.execute("SELECT value FROM settings WHERE key = 'tesis_boyutu'").fetchone()
    if r is not None and r[0] != "acik":     # satır yoksa (fabrika ayarı) açık: yalnız açıkça "kapali" kapatır, atanmış kalem yine şart
        return False
    return conn.execute("SELECT 1 FROM order_items WHERE tesis_id IS NOT NULL LIMIT 1").fetchone() is not None


def etiket_sozlugu(conn) -> Dict[int, str]:
    """Kapı açıkken `{tesis_id: etiket}` (yetki görünümünden, kısıtlıda süzülü); kapalıyken boş: yanıt yalnız boş alan taşır.
    Tesis kısıtlı kullanıcı atanmış kalem görmüyorsa (yalnız atanmamış kapsam) `boyut_acik` onun için kapalıdır ama ayar açık:
    sözlük tek atanmamış kovayı taşır, kırılım `[]` dönüp Σ'yı bozmaz."""
    if not boyut_acik(conn):
        from app.database import aktif_tesis
        r = conn.execute("SELECT value FROM settings WHERE key = 'tesis_boyutu'").fetchone()
        return {None: ATANMAMIS_ETIKET} if (r is None or r[0] == "acik") and aktif_tesis() is not None else {}
    return {r[0]: r[1] for r in conn.execute(f"SELECT t.id, {tesis_etiket_sql('t', 'c')} FROM tesisler t "
                                             "JOIN companies c ON c.id = t.company_id")}


def tesis_alanlari(sozluk: Dict[int, str], tesis_id: Optional[int]) -> Dict[str, Any]:
    """Satıra eklenen iki alan; etiketi burada birleştirilmez, `etiket_sozlugu`nden gelir."""
    return {"tesis_id": tesis_id, "tesis": sozluk.get(tesis_id) if tesis_id is not None else None}


def baslik_alanlari(sozluk: Dict[int, str], tesis_id: Optional[int], durum: Optional[str]) -> Dict[str, Any]:
    """Sipariş başlığından gelen satırın iki alanı: karışık başlığın kimliği yok, etiketi `Karışık`. Kapı kapalıyken (`sozluk`
    boş) alan da yok: yanıt bugünküyle aynı kalır."""
    if not sozluk:
        return {}
    return {"tesis_id": None, "tesis": KARISIK_ETIKET} if durum == "karisik" else tesis_alanlari(sozluk, tesis_id)


def kalem_satirlarina_ekle(conn, satirlar: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Kalem satırlarına (`item_id`) kalemin kendi tesisi, yerinde. Kaynak kalemi başka modülde okuyorsa tek sorguyla bağlanır;
    kapı kapalıyken satıra dokunulmaz. Görünmeyen kalem bağlantının yetki görünümünden dönmez, atanmamış gibi `None` kalır."""
    sozluk = etiket_sozlugu(conn)
    if not sozluk or not satirlar:
        return satirlar
    harita: Dict[int, Any] = {}
    for parca in _parcala({s["item_id"] for s in satirlar if s.get("item_id") is not None}):
        harita.update({r[0]: r[1] for r in conn.execute(
            f"SELECT id, tesis_id FROM order_items WHERE id IN ({','.join('?' * len(parca))})", parca)})
    for s in satirlar:
        s.update(tesis_alanlari(sozluk, harita.get(s.get("item_id"))))
    return satirlar


def kirilim_satiri(sozluk: Dict[int, str], tesis_id: Optional[int], olcu: Dict[str, Any]) -> Dict[str, Any]:
    """Satır içi `tesis_kirilimi` elemanı: etiket + ölçüler; atanmamış kova `tesis_id: None`, `tesis: ATANMAMIS_ETIKET`."""
    return {"tesis_id": tesis_id, "tesis": sozluk.get(tesis_id) if tesis_id is not None else ATANMAMIS_ETIKET, **olcu}


def kirilim_sirala(satirlar: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Kararlı sıra: etikete göre, atanmamış kova sonda."""
    return sorted(satirlar, key=lambda s: (s["tesis_id"] is None, s["tesis"] or "", s["tesis_id"] or 0))


def duzey_olcumu(conn) -> Dict[str, Any]:
    """Tasarım B ölçümü, firma + sipariş anahtarıyla: `m1` iki ya da çok farklı dolu tesisli sipariş · `m2` dolu ve boş
    karışık sipariş · `m3` boş kalem oranı (kalem yoksa None). `durum`: A | B; hiç atanmış kalem yoksa None (ölçülemedi,
    A sayılmaz)."""
    r = tuple(conn.execute(
        "SELECT COALESCE(SUM(f >= 2), 0), COALESCE(SUM(d > 0 AND d < n), 0), COALESCE(SUM(n), 0), COALESCE(SUM(d), 0) "
        "FROM (SELECT COUNT(*) AS n, COUNT(tesis_id) AS d, COUNT(DISTINCT tesis_id) AS f FROM main.order_items "
        "GROUP BY order_id)").fetchone())
    m1, m2, kalem, dolu = r
    return {"m1": m1, "m2": m2, "m3": round((kalem - dolu) / kalem, 4) if kalem else None,
            "durum": None if not dolu else ("B" if m1 or m2 else "A")}
