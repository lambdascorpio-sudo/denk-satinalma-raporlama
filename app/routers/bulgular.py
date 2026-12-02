"""
Bulgular uçları (Tur 5 Dalga 3). Hesap: app.services.bulgular (kurallar tek kaynaklarından). Durum: finding_state +
finding_history (şema onaylı, Tur 5). Okuma herkes (firma/sütun/alan yetkisiyle, main._auth); durum değiştirme
YALNIZ yönetici (izleyici 403). ERP'ye hiçbir şey yazılmaz.

KISITLI görünüm (firma kısıtlı izleyici YA DA sütun kuralı olan kullanıcı; KAPI kararı, denetim D3a B2 — takip kararı 3
GERİ ALINDI): yalnız kendi kapsamının hesaplanmış bulguları döner. Durum, kapanış nedeni, atanan ve geçmiş YANITA
GİRMEZ; kısıtsız hesap yapılmaz, yeniden açma sınanmaz (kısıtlı istek durumu ne okur ne yazar). Böylece yanıt, görmediği
veride ya da bulgu durumunda olan değişiklikten BAĞIMSIZDIR (çıkarım kanalı yok).
Excel (/excel, Tur 5 G3): ekranın bu uçtaki yanıtıyla AYNI satırlar; kısıtlı görünümde durum sütunları ve Geçmiş yok.
Liste dışa aktarımı değildir (/api/export/*.xlsx liste = Excel eşlemesi ve içe aktarma gidiş-dönüşü kapsamı dışında);
Excel = ekran eşitliği tests/test_bulgular.py'de sınanır.
"""
import json
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from app.auth import etkin_yetki, get_current_user, okuyan_uid, require_admin, yonetici_mi
from app.database import aktif_izinli, aktif_tesis, get_db
from app.filters import alan_suzgec_ozeti
from app.routers.export import Column, _build, _xlsx, aciklamalar_sayfasi
from app.services import kisaltmalar as K
from app.services import bulgular as B
from app.services.analytics.icgoru import veri_disi_yazim

router = APIRouter()

Eylem = Literal["isaretle", "isareti_kaldir", "ata", "kapat", "yeniden_ac"]
Neden = Literal["beklenen", "veri_hatasi", "incelendi_islem_yok"]

# Geçiş tablosu: eylem → (izinli önceki durumlar, yeni durum; None = durum değişmez)
GECIS = {
    "isaretle":       (("acik", "yeniden_acildi"), "isaretli"),
    "isareti_kaldir": (("isaretli",), "acik"),
    "ata":            (("acik", "isaretli", "yeniden_acildi"), None),
    "kapat":          (("acik", "isaretli", "yeniden_acildi"), "kapatildi"),
    "yeniden_ac":     (("kapatildi",), "yeniden_acildi"),
}
EYLEM_METNI = {"isaretle": "işaretledi", "isareti_kaldir": "işareti kaldırdı", "ata": "atadı", "kapat": "kapattı",
               "yeniden_ac": "yeniden açtı", "yeni_veri": "yeni veride tekrar oluştu — yeniden açıldı"}
DURUM_METNI = {"acik": "açık", "isaretli": "işaretli", "kapatildi": "kapatıldı", "yeniden_acildi": "yeniden açıldı"}
DURUM_NOTU = "Bulgu durumu yönetici görünümünde izlenir"


KISITLI_ATAMA = "Kısıtlı kullanıcı bulgu durumunu göremez — bulgu ona atanamaz"


def _kisitsiz_kullanici(uid: int) -> bool:
    """Kullanıcı tüm veriyi mi görüyor (firma kısıtı, sütun kuralı, tesis kısıtı ve "yalnız kendi" yok)? Tek kaynak app.auth:
    etkin_yetki (yönetici her zaman kısıtsız). İsteğin değil hedef kullanıcının ölçütü."""
    e = etkin_yetki({"id": uid})
    return e.firmalar is None and not e.kurallar and e.tesisler is None and not e.siparis_kendi


class EylemGovdesi(BaseModel):
    kural: str
    eylem: Eylem
    atanan_id: Optional[int] = None
    neden: Optional[Neden] = None


def _durumlar(conn, kimlikler) -> dict:
    if not kimlikler:
        return {}
    ph = ",".join("?" * len(kimlikler))
    return {r["kimlik"]: dict(r) for r in conn.execute(
        f"SELECT fs.kimlik, fs.durum, fs.atanan_id, u.username AS atanan_ad, fs.neden, fs.zaman "
        f"FROM finding_state fs LEFT JOIN users u ON u.id = fs.atanan_id WHERE fs.kimlik IN ({ph})", list(kimlikler))}


def _son_kapanis_imzasi(conn, kimlik) -> Optional[str]:
    r = conn.execute("SELECT detail FROM finding_history WHERE kimlik=? AND yeni_durum='kapatildi' "
                     "ORDER BY id DESC LIMIT 1", (kimlik,)).fetchone()
    try:
        return json.loads(r["detail"]).get("imza") if r and r["detail"] else None
    except (TypeError, ValueError):
        return None


def _gecmis_yaz(conn, kimlik, kural, user, eylem, onceki, yeni, detail):
    conn.execute(
        "INSERT INTO finding_history (kimlik, kural, user_id, username, eylem, onceki_durum, yeni_durum, detail) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (kimlik, kural, user["id"] if user else None, user["username"] if user else None, eylem, onceki, yeni,
         json.dumps(detail, ensure_ascii=False)))


def _yeni_veride_ac(conn, items, durum, yaz: bool = True):
    """Kapatılmış bulgu yeni veride farklı içerikle yeniden oluştuysa 'yeniden açıldı' (sistem kaydı). YALNIZ kısıtsız
    istekte (yönetici ya da tüm firma yetkili, kuralsız): kapanış imzası da o görünümde alındı, `items` o görünümün
    kendi sonucudur. Kısıtlı istek buraya gelmez (denetim D3a B2); gelse de hiçbir şey yapmaz.
    Tur 61-D (BORC B9): `yaz=False` (profil / kişi önizlemesi — salt okur) → yanıt aynı ('yeniden açıldı' görünür) ama
    finding_state / finding_history YAZILMAZ; kayıt, önizleme dışındaki ilk okumada düşer."""
    if not B.kisitsiz_gorunum():
        return
    for b in items:
        if b["hesap"] != "bulgu" or (durum.get(b["kimlik"]) or {}).get("durum") != "kapatildi":
            continue
        if _son_kapanis_imzasi(conn, b["kimlik"]) == B.imza(b):
            continue
        if not yaz:
            durum[b["kimlik"]].update(durum="yeniden_acildi", neden=None)
            continue
        with veri_disi_yazim(conn):          # Tur 63-C: bulgu durumu hesap girdisi değil — önbellek düşmez
            conn.execute("BEGIN IMMEDIATE")
            try:
                cur = conn.execute("UPDATE finding_state SET durum='yeniden_acildi', neden=NULL, zaman=datetime('now') "
                                   "WHERE kimlik=? AND durum='kapatildi'", (b["kimlik"],))
                if cur.rowcount:
                    _gecmis_yaz(conn, b["kimlik"], b["kural"], None, "yeni_veri", "kapatildi", "yeniden_acildi",
                                {"not": "yeni veride tekrar oluştu"})
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        durum[b["kimlik"]].update(durum="yeniden_acildi", neden=None)


def _birlestir(items, durum, kapsam):
    for b in items:
        d = durum.get(b["kimlik"]) or {}
        b["durum"] = d.get("durum", "acik")
        b["atanan"] = {"id": d["atanan_id"], "ad": d["atanan_ad"]} if d.get("atanan_id") else None
        b["kapanis_nedeni"] = d.get("neden")
        b["durum_zamani"] = d.get("zaman")
    return items


def _liste(conn, year, company_id, user):
    k = B.kapsam(year, company_id)
    items = B.hesapla(conn, year, company_id)
    for b in items:
        b["kimlik"] = B.kimlik(b["kural"], k)
        b["baglanti"] = f"?bulgu={b['kural']}"
    bulgu = [b for b in items if b["hesap"] == "bulgu"]
    if not B.kisitsiz_gorunum():
        # Kısıtlı görünüm: durum tablosu OKUNMAZ, yeniden açma sınanmaz, sayaçta yalnız kendi hesaplanmış bulguları
        return k, items, {"bulgu": len(bulgu)}
    durum = _durumlar(conn, [b["kimlik"] for b in items])
    _yeni_veride_ac(conn, items, durum, yaz=user.get("onizleme_profil_id") is None)   # 61-D B9: önizleme yazmaz
    items = _birlestir(items, durum, k)
    acik = [b for b in bulgu if b["durum"] != "kapatildi"]
    return k, items, {
        "bulgu": len(bulgu), "acik": len(acik),
        "bana_atanan": sum(1 for b in acik if b["atanan"] and b["atanan"]["id"] == okuyan_uid(user)),   # 60-B2: önizlemede kişinin
        "isaretli": sum(1 for b in acik if b["durum"] == "isaretli"),
        "kapatilan": sum(1 for b in items if b["durum"] == "kapatildi"),
    }


@router.get("/")
def bulgular(year: Optional[int] = None, company_id: Optional[int] = None, user: dict = Depends(get_current_user)):
    """Kural başına bir bulgu (11 kural): hesap durumu (bulgu | temiz = gerçek sıfır | veri_yok | kilitli |
    kapsam_disi), sayı, TRY tutarı (kur çevrimli, kur yok hariç + sayaç), kanıt satırları (ilk 20) ve durum
    (açık | işaretli | kapatıldı | yeniden açıldı, atanan) — durum YALNIZ kısıtsız görünümde; kısıtlı görünümde
    (firma kısıtı ya da sütun kuralı) durum alanları ve durum sayaçları yoktur, `basis.kisitli` + `durum_notu`.
    Sıra X3 (basis.sira)."""
    conn = get_db()
    conn.isolation_level = None          # yeniden açma yazımı açık BEGIN IMMEDIATE ile
    try:
        k, items, sayac = _liste(conn, year, company_id, user)
    finally:
        conn.close()
    kisitli = not B.kisitsiz_gorunum()
    kk = B.kural_ozeti(items)           # F4: kural gereği gösterilmeyen bulgu sayısı (kural etkisi yoksa alan yok)
    return {
        "items": items, "sayac": sayac, "kapsam": k,
        "basis": {**({"kalici_kural": kk} if kk else {}),
                  "sira": B.SIRA_KURALI, "kur_kurali": "TRY = tutar × kalemin kendi kuru; kuru olmayan döviz kalemi "
                  "tutara girmez, 'kur yok' sayılır", "erp": B.ERP_NOTU, "nedenler": B.NEDENLER,
                  "hesap": {"bulgu": "kural tetiklendi", "temiz": "hesaplandı, bulgu yok (gerçek sıfır)",
                            "veri_yok": "hesap için veri yok — 0 değil", "kilitli": "sütun ya da ayar eksik",
                            "kapsam_disi": "veri yetkiniz bu kayıtları kapsamıyor (sütun kuralı)"},
                  "kural_sayisi": len(items), "yazabilir": yonetici_mi(user),
                  "kisitli": kisitli, "durum_notu": DURUM_NOTU if kisitli else None},
    }


@router.get("/kanit")
def bulgu_kaniti(kural: str, year: Optional[int] = None, company_id: Optional[int] = None,
                 sayfa: int = Query(1, ge=1), sayfa_boyu: int = Query(20, ge=1, le=B.KANIT_SAYFA_EN_COK)):
    """Tur 36-D: tek kuralın kanıt kayıtları, sayfalı (`/` yalnız ilk 20'yi verir; Bulgu çekmecesi "Kayıtlar"
    sekmesi kalanını buradan 20'şer okur). Kapsam ve yetki `/` ile AYNI (aynı önbellek anahtarı: dönem + firma +
    alan süzgeci + firma/sütun yetkisi). Durum bilgisi içermez — kısıtlı görünümde de aynı yanıt."""
    if kural not in B.KURALLAR:
        raise HTTPException(400, "Bilinmeyen bulgu kuralı")
    conn = get_db()
    try:
        return B.kanit_sayfasi(conn, year, company_id, kural, sayfa, sayfa_boyu)
    finally:
        conn.close()


@router.get("/gecmis")
def bulgu_gecmisi(year: Optional[int] = None, company_id: Optional[int] = None, kural: Optional[str] = None):
    """Bu kapsamdaki bulguların durum geçmişi (yeniden eskiye). `kural` verilirse yalnız o kural. Kullanıcı silinse de
    kayıt ve adı kalır. Kapanış imzası (iç karma) döndürülmez. Kısıtlı görünümde (firma kısıtı ya da sütun kuralı)
    geçmiş DÖNMEZ: satır listesi boş, `kisitli` + not (denetim D3a B2)."""
    if kural is not None and kural not in B.KURALLAR:
        raise HTTPException(400, "Bilinmeyen bulgu kuralı")
    k = B.kapsam(year, company_id)
    if not B.kisitsiz_gorunum():
        return {"rows": [], "kapsam": k, "kisitli": True, "not": DURUM_NOTU}
    kurallar = [kural] if kural else list(B.KURALLAR)
    kim = {B.kimlik(x, k): x for x in kurallar}
    ph = ",".join("?" * len(kim))
    conn = get_db()
    try:
        rows = conn.execute(f"SELECT id, ts, kural, username, eylem, onceki_durum, yeni_durum, detail "
                            f"FROM finding_history WHERE kimlik IN ({ph}) ORDER BY id DESC LIMIT 200",
                            list(kim)).fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        try:
            d = json.loads(r["detail"] or "{}")
        except ValueError:
            d = {}
        out.append({"id": r["id"], "ts": r["ts"], "kural": r["kural"], "kullanici": r["username"],
                     "sistem": r["username"] is None, "eylem": r["eylem"], "eylem_metni": EYLEM_METNI.get(r["eylem"]),
                     "onceki_durum": r["onceki_durum"], "yeni_durum": r["yeni_durum"],
                     "neden": d.get("neden"), "neden_metni": B.NEDENLER.get(d.get("neden")),
                     "atanan_ad": d.get("atanan_ad")})
    return {"rows": out, "kapsam": k, "kisitli": False, "not": None}


# ─── Excel (Tur 5 G3 — tasarımdaki "Excel'e aktar") — / ile AYNI yanıt ────────────────────────────
# Ekran = Excel: satırlar ekranın kendi uç fonksiyonundan (bulgular.bulgular / bulgu_gecmisi) gelir, hesap kopyalanmaz.
# KISITLI görünüm (firma kısıtı ya da sütun kuralı): durum, atanan, kapanış nedeni sütunları ve Geçmiş sayfası YOK —
# ekranla aynı kural (denetim D3a B2); Dayanak durum notunu yazar.
# Tur 63-G: başlık ≤ 15 (kısaltmalar sözlüğü kuralı) — eşiği aşan dört başlık açık tanımla kısa; tam ad + kural
# "Açıklamalar" sayfasında (diğer Excel'ler gibi). Değer sütunları ve sırası DEĞİŞMEDİ.
BASLIK_TUTAR = K.baslik("Tutar TRY", "Tutar TRY (kur çevrimli)",
                        "döviz kayıtlar kur ile TRY'ye çevrilir; kuru olmayan kayıt toplama girmez (Kur yok sütunu)")
BASLIK_PARA_DISI = K.baslik("Para dışı değer", "Para dışı değer (TL-yıl / kayıt)",
                            "para olmayan bulguların değeri: nakit ailesinde TL-yıl, veri kalitesinde kayıt sayısı")
BASLIK_KANIT_GOSTERILEN = K.baslik("Gösterilen", "Kanıt gösterilen",
                                   "bu dosyadaki kanıt satırı sayısı (Kanıt sayfası); toplamdan azsa liste kesiktir")
BASLIK_KANIT_BASLIKLARI = K.baslik("Kanıt sütunları", "Kanıt başlıkları",
                                   "kanıt listesinin ekrandaki sütun adları, / ile")
EXCEL_ACIKLAMALARI = [BASLIK_TUTAR, BASLIK_PARA_DISI, BASLIK_KANIT_GOSTERILEN, BASLIK_KANIT_BASLIKLARI]
EXCEL_SUTUNLARI: List[Column] = [
    ("Alan", "text", 10), ("Bulgu", "text", 40), ("Hesap", "text", 26), ("Sayı", "num", 10), ("Birim", "text", 10),
    ("Açıklama", "text", 40), ("Ölçü", "text", 22), (BASLIK_TUTAR["kisa"], "money", 18),
    ("Kur yok", "int", 9), ("Aralık alt TRY", "money", 16), ("Aralık üst TRY", "money", 16),
    (BASLIK_PARA_DISI["kisa"], "num", 16), ("Değer birimi", "text", 10), ("Hariç tutulan", "text", 36), ("Neden", "text", 40), ("Tanım", "text", 60), ("Not", "text", 36),
    ("Kanıt toplam", "int", 12), (BASLIK_KANIT_GOSTERILEN["kisa"], "int", 14), ("Kanıt notu", "text", 36),
]
EXCEL_DURUM_SUTUNLARI: List[Column] = [("Durum", "text", 14), ("Atanan", "text", 16), ("Kapanış nedeni", "text", 26),
                                     ("Durum zamanı", "text", 18)]
KANIT_SUTUNLARI: List[Column] = [("Bulgu", "text", 40), ("Sıra", "int", 6), (BASLIK_KANIT_BASLIKLARI["kisa"], "text", 36),
                               ("Kayıt", "text", 40), ("Ayrıntı", "text", 32), ("Değer", "text", 32),
                               ("TRY", "money", 16)]
GECMIS_SUTUNLARI: List[Column] = [("Zaman", "text", 18), ("Bulgu", "text", 40), ("Kullanıcı", "text", 16),
                                ("Eylem", "text", 30), ("Önceki durum", "text", 14), ("Yeni durum", "text", 14),
                                ("Neden", "text", 24), ("Atanan", "text", 16)]


@router.get("/excel")
def bulgular_exceli(year: Optional[int] = None, company_id: Optional[int] = None, request: Request = None,
                    user: dict = Depends(get_current_user)):
    """Bulgular ekranının Excel'i: kural başına bir satır (ekrandaki sayı, TRY tutarı, kur yok, hariç tutulanlar,
    neden ve tanım), kanıt listeleri ("Kanıt" sayfası, ekrandaki ilk satırlar + tam sayı) ve yalnız kısıtsız
    görünümde durum sütunları + "Geçmiş" sayfası. Dayanak: süzgeç, veri yetkisi ve kapsam dışı notu."""
    ekran = bulgular(year, company_id, user)
    basis = ekran["basis"]
    kisitli = basis["kisitli"]
    hesap_metni = basis["hesap"]
    items = ekran["items"]
    baslik = {b["kural"]: b["baslik"] for b in items}

    def satirlar():
        for b in items:
            k = b["kanit"]
            aralik = b.get("aralik") or {}
            satir = [b["alan"], b["baslik"], hesap_metni.get(b["hesap"], b["hesap"]), b["sayi"], b["birim"], b["alt"],
                     b["olcu"], b["tutar_try"], b["kur_yok"], aralik.get("alt"), aralik.get("ust"),
                     b.get("deger"), b.get("deger_birim"), "; ".join(f"{h['metin']}: {h['sayi']}" for h in b["haric"]) or None, b["neden"], b["tanim"],
                     b["not"], k["toplam"], len(k["satirlar"]),
                     k.get("kesik") or (f"ilk {len(k['satirlar'])} / {k['toplam']} kayıt gösterildi"
                                        if k["toplam"] > len(k["satirlar"]) else None)]
            if not kisitli:
                satir += [DURUM_METNI.get(b["durum"], b["durum"]), (b["atanan"] or {}).get("ad"),
                          B.NEDENLER.get(b["kapanis_nedeni"]), b["durum_zamani"]]
            yield satir

    def kanitlar():
        for b in items:
            for i, r in enumerate(b["kanit"]["satirlar"], start=1):
                yield (b["baslik"], i, " / ".join(b["kanit"]["sutunlar"]) or None, r["ad"], r["alt"], r["deger"],
                       r["tutar_try"])

    ek = [("Kanıt", KANIT_SUTUNLARI, kanitlar())]
    if not kisitli:
        gecmis = bulgu_gecmisi(year, company_id, None)["rows"]
        ek.append(("Geçmiş", GECMIS_SUTUNLARI, (
            (r["ts"], baslik.get(r["kural"], r["kural"]), "sistem" if r["sistem"] else r["kullanici"],
             r["eylem_metni"] or r["eylem"], DURUM_METNI.get(r["onceki_durum"], r["onceki_durum"]),
             DURUM_METNI.get(r["yeni_durum"], r["yeni_durum"]), r["neden_metni"], r["atanan_ad"]) for r in gecmis)))
    ek.append(aciklamalar_sayfasi(EXCEL_ACIKLAMALARI))

    say = ekran["sayac"]
    notlar = [f"Bulgu sayısı: {say['bulgu']} (kural sayısı {basis['kural_sayisi']})"]
    if not kisitli:
        notlar.append(f"Açık {say['acik']} · işaretli {say['isaretli']} · kapatılan {say['kapatilan']} · "
                      f"bana atanan {say['bana_atanan']}")
    else:
        notlar.append(f"{basis['durum_notu']} — bu dosyada durum, atanan ve geçmiş yok (kısıtlı görünüm)")
    kd = [b for b in items if b["hesap"] == "kapsam_disi"]
    if kd:
        notlar.append(f"Kapsam dışı {len(kd)} kural ({', '.join(b['baslik'] for b in kd)}): {kd[0]['neden']} — "
                      f"\"bulgu yok\" demek değildir, hesaplanmadı (0 değil)")
    kk = basis.get("kalici_kural")
    if kk:      # EK-H4: ekranın kapsam satırıyla aynı not (Excel kural etkisini sessiz geçmez)
        notlar.append("Kalıcı kural: " + (kk["metin"] or "kural gereği gösterilmeyen bulgu yok") + " · "
                      + "; ".join(f"{baslik.get(k, k)}: {n} kalem hesaba girmedi" for k, n in kk["kurallar"].items())
                      + f" ({kk['kural']})")
    if aktif_izinli() is not None:
        notlar.append("Firma yetkisi: yalnız yetkili olduğunuz firmaların verisi")
    tesis = aktif_tesis()
    if tesis is not None:      # Tur 77: ad değil sayı; "pano yalan söylemez" (dosya kısmi veriyi söyler)
        notlar.append(f"Tesis yetkisi: yalnız yetkili olduğunuz {len(tesis.ids)} tesisin verisi"
                      + (" ve tesisi atanmamış kayıtlar" if tesis.atanmamis_firmalar else ""))
    notlar += ["Hesap: " + "; ".join(f"{v} = {hesap_metni[v]}" for v in hesap_metni),
               "Sıra: " + basis["sira"], "Kur: " + basis["kur_kurali"], basis["erp"]]
    content = _build("Bulgular", "Bulgular", EXCEL_SUTUNLARI + ([] if kisitli else EXCEL_DURUM_SUTUNLARI), satirlar(),
                     {"yıl": year, "firma_id": company_id, **alan_suzgec_ozeti()}, notlar, ek)
    return _xlsx(content, "bulgular.xlsx", request, user)


@router.post("/eylem")
def bulgu_eylemi(g: EylemGovdesi, year: Optional[int] = None, company_id: Optional[int] = None,
                 admin: dict = Depends(require_admin)):
    """Yalnız yönetici: işaretle / işareti kaldır / ata / kapat (neden zorunlu) / yeniden aç. Kapsam sorgu
    parametrelerinden (GET ile aynı). Bulgu şu an tetiklenmiyorsa (temiz / veri yok) işaretle-ata-kapat 409."""
    if g.kural not in B.KURALLAR:
        raise HTTPException(400, "Bilinmeyen bulgu kuralı")
    if g.eylem == "kapat" and g.neden is None:
        raise HTTPException(400, "Kapatırken neden seçilmeli: beklenen, veri hatası ya da incelendi, işlem yok")
    if g.eylem != "kapat" and g.neden is not None:
        raise HTTPException(400, "Neden yalnız kapatırken verilir")
    if g.eylem != "ata" and g.atanan_id is not None:
        raise HTTPException(400, "Atanan kişi yalnız atama eyleminde verilir")
    k = B.kapsam(year, company_id)
    kim = B.kimlik(g.kural, k)
    conn = get_db()
    conn.isolation_level = None
    try:
        items = B.hesapla(conn, year, company_id)
        b = next(x for x in items if x["kural"] == g.kural)
        if g.eylem in ("isaretle", "ata", "kapat") and b["hesap"] != "bulgu":
            raise HTTPException(409, "Bu kapsamda bu kural şu an bulgu üretmiyor — işlem yapılmadı")
        atanan_ad = None
        if g.eylem == "ata" and g.atanan_id is not None:
            r = conn.execute("SELECT username FROM users WHERE id=?", (g.atanan_id,)).fetchone()
            if r is None:
                raise HTTPException(400, "Atanacak kullanıcı bulunamadı")
            atanan_ad = r["username"]
            # KAPI (Tur 5 küçükler): kısıtlı kullanıcı (firma kısıtı, sütun kuralı, tesis kısıtı ya da "yalnız kendi") bulgu durumunu GÖREMEZ
            # (denetim D3a B2) — ona atanan iş görünmez kalır. Yalnız YENİ atama engellenir; eski kayda göç yok.
            if not _kisitsiz_kullanici(g.atanan_id):
                raise HTTPException(400, KISITLI_ATAMA)
        # Tur 63-C (hız): bulgu durumu (finding_state/history) hiçbir önbellekli hesabın girdisi değildir (durum her
        # istekte ayrıca okunur, _durumlar) — yazımı içgörü önbelleğini düşürmesin (T17G deseni). Eskiden her işaretle/ata/
        # kapat tüm analiz önbelleğini boşaltıyor, listenin yenilenmesi kuralları baştan hesaplıyordu (60 bin satırda ~8 sn).
        with veri_disi_yazim(conn):
            conn.execute("BEGIN IMMEDIATE")
            try:
                r = conn.execute("SELECT durum, atanan_id FROM finding_state WHERE kimlik=?", (kim,)).fetchone()
                onceki = r["durum"] if r else "acik"
                izinli, yeni = GECIS[g.eylem]
                if onceki not in izinli:
                    raise HTTPException(409, f"Bulgu '{DURUM_METNI[onceki]}' durumunda; bu işlem yapılamaz")
                yeni = yeni or onceki
                atanan = g.atanan_id if g.eylem == "ata" else (r["atanan_id"] if r else None)
                neden = g.neden if g.eylem == "kapat" else None
                conn.execute(
                    "INSERT INTO finding_state (kimlik, kural, kapsam, durum, atanan_id, neden, zaman) "
                    "VALUES (?,?,?,?,?,?,datetime('now')) ON CONFLICT(kimlik) DO UPDATE SET durum=excluded.durum, "
                    "atanan_id=excluded.atanan_id, neden=excluded.neden, zaman=excluded.zaman",
                    (kim, g.kural, B.kapsam_metni(k), yeni, atanan, neden))
                detay = {"neden": neden} if neden else {}
                if g.eylem == "ata":
                    detay["atanan_ad"] = atanan_ad
                if g.eylem == "kapat":
                    detay["imza"] = B.imza(b)
                _gecmis_yaz(conn, kim, g.kural, admin, g.eylem, onceki, yeni, detay)
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
    finally:
        conn.close()
    return {"ok": True, "kimlik": kim, "kural": g.kural, "durum": yeni, "atanan_id": atanan, "neden": neden,
            "not": B.ERP_NOTU}
