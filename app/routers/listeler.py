"""
Kayıtlı listeler (Tur 14B, Mesaj 12 R3; şema onaylı — database._kayitli_liste_migrate).

Liste = seçimin adlandırılmış KAYIT KÜMESİ (süzgeç değil). KİŞİSEL (PUAN karar 2): yalnız sahibi listeler, açar, siler;
başkasının listesi var olmayanla AYNI yanıtı alır (404 — varlığı sızmaz). YETKİ TAŞIMAZ: açılışta kayıtlar okuyanın
firma/veri yetkisiyle (gölge görünümler) süzülür; yetki dışı kayıt görünmez ve sayılmaz. Kayıt sonradan SİLİNMİŞSE
(ana tabloda yok) bildirilir: `silinen`. Kaydederken yalnız kullanıcının GÖREBİLDİĞİ kimlikler yazılır; görünmeyen ya da
olmayan kimlik `eklenemeyen` sayılır (ikisi ayrılmaz).

Tur 19B (şema onaylı 2026-10-01 — database.goc_t19b_liste_anahtar): `teklif` listesi teklif GRUP ANAHTARI
(metin, routers/quotes.make_key) tutar; kalemleri `kayitli_liste_anahtarlari`nda, diğer türler eski tamsayı tablosunda.
Görünürlük aynı kural: grup okuyanın gölge `quotes` görünümünde (firma yetkisi) varsa görünür; ana tabloda hiç teklifi
kalmamış grup `silinen` sayılır. Girdi/çıktı: `anahtarlar` (teklif) ↔ `kayit_ids` (diğerleri); biri dolu, öteki boş.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, constr, field_validator, model_validator

from app.auth import get_current_user, okuyan_uid, yonetim_denetimi
from app.database import get_db
from app.services.analytics.icgoru import veri_disi_yazim
from app.filters import SECIM_EN_COK, SECIM_TURLERI
from app.routers.quotes import make_key, parse_key
from app.routers.secim import TUR, gorunenler

router = APIRouter()

AD_EN_COK = 80
LISTE_EN_COK = 200          # kullanıcı başına
TEKLIF = "teklif"           # Tur 19B: metin anahtarlı tür (teklif grubu)
LISTE_TURLERI = SECIM_TURLERI + (TEKLIF,)
ANAHTAR_EN_UZUN = 300
Anahtar = constr(min_length=1, max_length=ANAHTAR_EN_UZUN)
KIMLIK_YANLIS = "teklif listesi `anahtarlar` (teklif grup anahtarı) taşır; diğer türler `kayit_ids`"


class ListeGirdi(BaseModel):
    model_config = {"extra": "forbid"}
    ad: str = Field(..., min_length=1, max_length=AD_EN_COK)
    tur: str
    kayit_ids: Optional[List[int]] = Field(None, min_length=1, max_length=SECIM_EN_COK)
    anahtarlar: Optional[List[Anahtar]] = Field(None, min_length=1, max_length=SECIM_EN_COK)

    @field_validator("ad")
    @classmethod
    def _ad(cls, v):
        v = v.strip()
        if not v or any(ord(c) < 32 for c in v):
            raise ValueError("ad boş ya da geçersiz karakterli")
        return v

    @field_validator("tur")
    @classmethod
    def _tur(cls, v):
        if v not in LISTE_TURLERI:
            raise ValueError("tur şunlardan biri olmalı: " + ", ".join(LISTE_TURLERI))
        return v

    @model_validator(mode="after")
    def _kalem_alani(self):
        if not _kalem_alani_dogru(self.tur, self.kayit_ids, self.anahtarlar):
            raise ValueError(KIMLIK_YANLIS)
        return self


def _kalem_alani_dogru(tur: str, kayit_ids, anahtarlar) -> bool:
    if tur == TEKLIF:
        return anahtarlar is not None and kayit_ids is None
    return kayit_ids is not None and anahtarlar is None


def _ad_temizle(v: str) -> str:
    v = v.strip()
    if not v or any(ord(c) < 32 for c in v):
        raise ValueError("ad boş ya da geçersiz karakterli")
    return v


class ListeAdGirdi(BaseModel):
    """Yeniden adlandırma (Tur 18E4). Fazla alan yok sayılır: sahiplik denetimi (404) doğrulamadan önce gelmeli ki
    başkasının listesine yazma denemesi her gövdeyle AYNI yanıtı alsın (detektör)."""
    ad: str = Field(..., min_length=1, max_length=AD_EN_COK)

    @field_validator("ad")
    @classmethod
    def _ad(cls, v):
        return _ad_temizle(v)


class KayitCikarGirdi(BaseModel):
    """Hangi alanın dolu olacağı listenin türüne bağlı: sahiplik (404) denetiminden SONRA sınanır (422)."""
    kayit_ids: Optional[List[int]] = Field(None, min_length=1, max_length=SECIM_EN_COK)
    anahtarlar: Optional[List[Anahtar]] = Field(None, min_length=1, max_length=SECIM_EN_COK)


def _anahtar_cozumle(anahtarlar: List[str]) -> dict:
    """anahtar → (firma, talep anahtarı, ürün). Çözülemeyen anahtar düşer (bulunmayan grupla aynı sayılır)."""
    out = {}
    for k in anahtarlar:
        try:
            out[k] = parse_key(k)
        except HTTPException:
            continue
    return out


def _urunsuz(k: str) -> bool:
    """Ürünü boş (NULL) teklif grubunun anahtarı (`…_None`): gruplama bu grubu kurar ama anahtar kimliğe çözülmez
    (quotes.parse_key, Excel ?keys= de 400). Listeye EKLENMEZ ve ayrıca sayılır (`urunsuz`) — sessiz düşmez."""
    return isinstance(k, str) and k.rsplit("_", 1)[-1] == "None"


def _normal(anahtarlar: List[str]) -> List[str]:
    """Girdi anahtarları tek yazıma (make_key∘parse_key: ham talep no → saklı anahtar); çözülemeyen aynen kalır."""
    out = []
    for k in anahtarlar:
        try:
            out.append(make_key(*parse_key(k)))
        except HTTPException:
            out.append(k)
    return list(dict.fromkeys(out))


def _teklif_gruplari(conn, anahtarlar: List[str], ana: bool = False) -> dict:
    """Var olan teklif grupları: anahtar → ilk teklifinin satırı (talep no, firma kodu, ürün adı).
    ana=False: okuyanın gölge `quotes` görünümü (firma/sütun yetkisi); ana=True: ana tablo (yalnız varlık)."""
    parca = _anahtar_cozumle(anahtarlar)
    hedef = {v: k for k, v in parca.items()}
    pids = sorted({v[2] for v in parca.values()})
    tablo = "main.quotes" if ana else "quotes"
    ek = ("NULL AS req_no, NULL AS firma, NULL AS urun" if ana else
          "q.internal_req_no AS req_no, (SELECT c.code FROM companies c WHERE c.id = q.company_id) AS firma, "
          "(SELECT p.name FROM products p WHERE p.id = q.product_id) AS urun")
    out = {}
    for i in range(0, len(pids), 900):
        part = pids[i:i + 900]
        for r in conn.execute(f"SELECT q.company_id, q.internal_req_key, q.product_id, {ek} FROM {tablo} q "
                              f"WHERE q.internal_req_key IS NOT NULL AND q.product_id IN ({','.join('?' * len(part))}) "
                              f"ORDER BY q.id", part):
            k = hedef.get((r[0], r[1], r[2]))
            if k is not None and k not in out:
                out[k] = dict(r)
    return out


def _etiketler(conn, tur: str, ids: List[int]) -> dict:
    """Görünen kayıtların adı (gölge görünümlerden)."""
    if not ids:
        return {}
    ph = ",".join("?" * len(ids))
    sql = {"urun": f"SELECT id, name AS ad, code AS alt FROM products WHERE id IN ({ph})",
           "tedarikci": f"SELECT id, name AS ad, vkn AS alt FROM suppliers WHERE id IN ({ph})",
           "siparis": f"SELECT id, order_no AS ad, NULL AS alt FROM purchase_orders WHERE id IN ({ph})",
           "kalem": (f"SELECT oi.id, po.order_no AS ad, p.name AS alt FROM order_items oi "
                     f"JOIN purchase_orders po ON po.id = oi.order_id LEFT JOIN products p ON p.id = oi.product_id "
                     f"WHERE oi.id IN ({ph})")}[tur]
    return {r["id"]: {"ad": r["ad"], "alt": r["alt"]} for r in conn.execute(sql, ids)}


def _gorunenler(conn, tur: str, kayitlar: list) -> set:
    return set(_teklif_gruplari(conn, kayitlar)) if tur == TEKLIF else gorunenler(conn, tur, kayitlar)


def _durum(conn, tur: str, kayitlar: list) -> dict:
    """(görünen kimlikler, silinen sayısı). Silinen = ana tabloda yok; yetki dışı = görünmez, sayılmaz."""
    if tur == TEKLIF:
        gor = set(_teklif_gruplari(conn, kayitlar))
        kalan = [k for k in kayitlar if k not in gor]
        return {"gorunen": [k for k in kayitlar if k in gor],
                "silinen": len(kalan) - len(_teklif_gruplari(conn, kalan, ana=True))}
    gor = gorunenler(conn, tur, kayitlar)
    tablo = TUR[tur][0]
    kalan = [i for i in kayitlar if i not in gor]
    var = set()
    for i in range(0, len(kalan), 900):
        part = kalan[i:i + 900]
        var |= {r[0] for r in conn.execute(f"SELECT id FROM main.{tablo} WHERE id IN ({','.join('?' * len(part))})",
                                           part)}
    return {"gorunen": sorted(gor), "silinen": len(kalan) - len(var)}


def _liste(conn, liste_id: int, user: dict):
    r = conn.execute("SELECT id, ad, tur, olusturma FROM kayitli_listeler WHERE id = ? AND sahip_kullanici = ?",
                     (liste_id, okuyan_uid(user))).fetchone()      # 60-B2: önizlemede kişinin listesi
    if r is None:
        raise HTTPException(404, "Kayıt bulunamadı")
    return dict(r)


def _kalemler(conn, liste_id: int, tur: str) -> list:
    """Listenin kalemleri kayıt sırasıyla: teklif → grup anahtarları (metin), diğerleri → kimlikler."""
    sql = ("SELECT anahtar FROM kayitli_liste_anahtarlari" if tur == TEKLIF else
           "SELECT kayit_id FROM kayitli_liste_kalemleri")
    return [r[0] for r in conn.execute(sql + " WHERE liste_id = ? ORDER BY rowid", (liste_id,))]


@router.get("/")
def listeleri_getir(tur: Optional[str] = None, user: dict = Depends(get_current_user)):
    """Kullanıcının kendi listeleri (yeniden eskiye). `kayit` = okuyanın bugün görebildiği kayıt sayısı."""
    if tur is not None and tur not in LISTE_TURLERI:
        raise HTTPException(400, "tur şunlardan biri olmalı: " + ", ".join(LISTE_TURLERI))
    conn = get_db()
    try:
        sql = "SELECT id, ad, tur, olusturma FROM kayitli_listeler WHERE sahip_kullanici = ?"
        uid = okuyan_uid(user)      # Tur 60-B2: kişi önizlemesinde kişinin listeleri
        params: list = [uid]
        sahip = user.get("username") if uid == user["id"] else (
            conn.execute("SELECT username FROM users WHERE id = ?", (uid,)).fetchone() or [None])[0]
        if tur:
            sql += " AND tur = ?"
            params.append(tur)
        out = []
        for r in conn.execute(sql + " ORDER BY olusturma DESC, id DESC", params).fetchall():
            d = _durum(conn, r["tur"], _kalemler(conn, r["id"], r["tur"]))
            out.append({**dict(r), "kayit": len(d["gorunen"]), "silinen": d["silinen"],
                        "sahip": sahip})
    finally:
        conn.close()
    return {"data": out, "basis": {"kapsam": "yalnız sizin listeleriniz (kişisel)",
                                   "kayit": "bugün görebildiğiniz kayıt; yetki dışı kayıt sayılmaz",
                                   "silinen": "listeye eklendikten sonra silinmiş kayıt"}}


@router.post("/")
def liste_olustur(girdi: ListeGirdi, request: Request, user: dict = Depends(get_current_user)):
    ids = _normal(girdi.anahtarlar) if girdi.tur == TEKLIF else list(dict.fromkeys(girdi.kayit_ids))
    urunsuz = sum(1 for k in ids if _urunsuz(k)) if girdi.tur == TEKLIF else 0
    if urunsuz and urunsuz == len(ids):
        raise HTTPException(400, f"Seçilen {urunsuz} teklif grubunun ürünü yok — ürünsüz teklif grubu listeye eklenemez")
    with yonetim_denetimi(request, "liste_olustur", user=user, target=girdi.ad,
                          detail={"tur": girdi.tur, "istenen": len(ids)}) as kayit:
        out = _liste_olustur(girdi, ids, user)
        kayit.target = out["id"]
        kayit.detail |= {"kayit": out["kayit"], "eklenemeyen": out["eklenemeyen"], "urunsuz": urunsuz}
    return {**out, "urunsuz": urunsuz}


def _liste_olustur(girdi: ListeGirdi, ids: list, user: dict) -> dict:
    conn = get_db()
    try:
        # Tur 63-C: kayıtlı liste hiçbir analiz hesabının girdisi değil — içgörü önbelleği düşmez (T17G)
        with veri_disi_yazim(conn):
            n = conn.execute("SELECT COUNT(*) FROM kayitli_listeler WHERE sahip_kullanici = ?", (user["id"],)).fetchone()[0]
            if n >= LISTE_EN_COK:
                raise HTTPException(400, f"En çok {LISTE_EN_COK} liste kaydedilebilir")
            gor = _gorunenler(conn, girdi.tur, ids)
            yaz = [i for i in ids if i in gor]
            if not yaz:
                raise HTTPException(400, "Listeye eklenebilecek kayıt yok")
            cur = conn.execute("INSERT INTO kayitli_listeler(ad, tur, sahip_kullanici) VALUES (?,?,?)",
                               (girdi.ad, girdi.tur, user["id"]))
            lid = cur.lastrowid
            conn.executemany("INSERT INTO kayitli_liste_anahtarlari(liste_id, anahtar) VALUES (?,?)"
                             if girdi.tur == TEKLIF else
                             "INSERT INTO kayitli_liste_kalemleri(liste_id, kayit_id) VALUES (?,?)",
                             [(lid, i) for i in yaz])
            conn.commit()
            r = _liste(conn, lid, user)
    finally:
        conn.close()
    return {**r, "kayit": len(yaz), "eklenemeyen": len(ids) - len(yaz)}


@router.get("/{liste_id}")
def liste_ac(liste_id: int, user: dict = Depends(get_current_user)):
    """Listeyi aç: görünen kayıtlar (ad + alt bilgi, kayıt sırasıyla) + silinen sayısı. Toplu analiz / karşılaştırma
    için `kayit_ids` doğrudan /api/secim/analiz ve /api/karsilastir/* uçlarına verilir. Teklif listesi (Tur 19B):
    `anahtarlar` (grup anahtarları) /api/export/quotes.xlsx?keys= ve /api/karsilastir/teklif uçlarına verilir;
    `kayitlar[].anahtar` taşır (ad = talep no, alt = ürün · firma kodu)."""
    conn = get_db()
    try:
        r = _liste(conn, liste_id, user)
        kayitlar = _kalemler(conn, liste_id, r["tur"])
        d = _durum(conn, r["tur"], kayitlar)
        if r["tur"] == TEKLIF:
            gruplar = _teklif_gruplari(conn, d["gorunen"])
        else:
            et = _etiketler(conn, r["tur"], d["gorunen"])
    finally:
        conn.close()
    if r["tur"] == TEKLIF:
        sirali_a = [k for k in kayitlar if k in gruplar]
        kalemler = [{"anahtar": k, "ad": gruplar[k]["req_no"],
                     "alt": " · ".join(x for x in (gruplar[k]["urun"], gruplar[k]["firma"]) if x) or None}
                    for k in sirali_a]
        sirali: list = []
    else:
        sirali = [i for i in kayitlar if i in et]
        sirali_a, kalemler = [], [{"id": i, **et[i]} for i in sirali]
    return {**r, "kayit_ids": sirali, "anahtarlar": sirali_a, "kayitlar": kalemler,
            "kayit": len(sirali) + len(sirali_a), "silinen": d["silinen"],
            "basis": {"yetki": "kayıtlar sizin bugünkü yetkinizle süzülür; yetki dışı kayıt görünmez",
                      "silinen": "listede duran ama kaydı artık bulunmayan kalem (sayılır, gösterilmez). Veri Yönetimi ile "
                                 "silinen kayıt (teklif listesinde: bütün teklifleri ya da firması/ürünü silinen grup; "
                                 "yükleme geri almada da) listeden çıkarılır; kaç kalemin düştüğünü silme sayımı ve "
                                 "özeti söyler"}}


@router.delete("/{liste_id}")
def liste_sil(liste_id: int, request: Request, user: dict = Depends(get_current_user)):
    with yonetim_denetimi(request, "liste_sil", user=user, target=liste_id) as kayit:
        conn = get_db()
        try:
            # Tur 63-C: kayıtlı liste hiçbir analiz hesabının girdisi değil — içgörü önbelleği düşmez (T17G)
            with veri_disi_yazim(conn):
                r = _liste(conn, liste_id, user)
                kayit.detail |= {"ad": r["ad"], "tur": r["tur"], "kalem": len(_kalemler(conn, liste_id, r["tur"]))}
                conn.execute("DELETE FROM kayitli_liste_kalemleri WHERE liste_id = ?", (liste_id,))
                conn.execute("DELETE FROM kayitli_liste_anahtarlari WHERE liste_id = ?", (liste_id,))
                conn.execute("DELETE FROM kayitli_listeler WHERE id = ? AND sahip_kullanici = ?", (liste_id, user["id"]))
                conn.commit()
        finally:
            conn.close()
    return {"ok": True}


@router.put("/{liste_id}")
def liste_adlandir(liste_id: int, girdi: ListeAdGirdi, request: Request, user: dict = Depends(get_current_user)):
    """Yeniden adlandır (Tur 18E4). Yalnız sahibi; başkasının listesi 404 (varlığı sızmaz)."""
    with yonetim_denetimi(request, "liste_yeniden_adlandir", user=user, target=liste_id,
                          detail={"yeni_ad": girdi.ad}) as kayit:
        conn = get_db()
        try:
            r = _liste(conn, liste_id, user)
            kayit.detail["eski_ad"] = r["ad"]
            # Tur 63-C: kayıtlı liste hiçbir analiz hesabının girdisi değil — içgörü önbelleği düşmez (T17G)
            with veri_disi_yazim(conn):
                conn.execute("UPDATE kayitli_listeler SET ad = ? WHERE id = ? AND sahip_kullanici = ?",
                             (girdi.ad, liste_id, user["id"]))
                conn.commit()
            r = _liste(conn, liste_id, user)
        finally:
            conn.close()
    return r


@router.post("/{liste_id}/cikar")
def liste_kayit_cikar(liste_id: int, girdi: KayitCikarGirdi, request: Request,
                      user: dict = Depends(get_current_user)):
    """Listeden kayıt çıkar (Tur 18E4). Yalnız okuyanın BUGÜN görebildiği kayıt çıkarılır; listede olmayan ya da yetki
    dışı kimlik `cikarilamayan` sayılır (ikisi ayrılmaz — yetki dışı kaydın listede olduğu sızmaz). Kaydın kendisine
    dokunulmaz. Teklif listesinde `anahtarlar`, diğerlerinde `kayit_ids` (yanlış alan 422 — sahiplikten SONRA)."""
    ham: list = girdi.anahtarlar or girdi.kayit_ids or []
    with yonetim_denetimi(request, "liste_kayit_cikar", user=user, target=liste_id,
                          detail={"istenen": len(ham)}) as kayit:
        conn = get_db()
        try:
            r = _liste(conn, liste_id, user)
            if not _kalem_alani_dogru(r["tur"], girdi.kayit_ids, girdi.anahtarlar):
                raise HTTPException(422, KIMLIK_YANLIS)
            ids = _normal(ham) if r["tur"] == TEKLIF else list(dict.fromkeys(ham))
            mevcut = set(_kalemler(conn, liste_id, r["tur"]))
            gor = _gorunenler(conn, r["tur"], [i for i in ids if i in mevcut])
            sil = [i for i in ids if i in gor]
            # Tur 63-C: kayıtlı liste hiçbir analiz hesabının girdisi değil — içgörü önbelleği düşmez (T17G)
            with veri_disi_yazim(conn):
                conn.executemany("DELETE FROM kayitli_liste_anahtarlari WHERE liste_id = ? AND anahtar = ?"
                                 if r["tur"] == TEKLIF else
                                 "DELETE FROM kayitli_liste_kalemleri WHERE liste_id = ? AND kayit_id = ?",
                                 [(liste_id, i) for i in sil])
                conn.commit()
            kalan = len(_durum(conn, r["tur"], _kalemler(conn, liste_id, r["tur"]))["gorunen"])
        finally:
            conn.close()
        kayit.detail |= {"cikarilan": len(sil), "cikarilamayan": len(ids) - len(sil)}
    return {**r, "cikarilan": len(sil), "cikarilamayan": len(ids) - len(sil), "kayit": kalan}
