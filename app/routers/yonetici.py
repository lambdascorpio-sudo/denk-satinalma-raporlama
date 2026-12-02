"""Yönetici Göstergeleri (Tur 36-E · Mesaj 26 sunucu yarısı) — uçlar: GET /api/yonetici/...

Ekibin davranışını ölçen yönetici KPI'ları. Ekran anahtarı `yonetici` (app/yetki_profili.py — GIZLI_EKRANLAR): Yönetici
profili görür, diğer profillerde varsayılan KAPALI; kapalı oturumda uç ekran kapısı yanıtı (403 ekran_kapali) verir ve
ekran kataloğunda yer almaz. Her erişim mevcut denetim kaydına (`audit_log`, action `yonetici_goster`) yazılır.

Kapsam: firma + sipariş tipi + ?f= alan süzgeci MEVCUT mekanizmadan (gölge görünümler + po_filter). Eşikler Ayarlar'dan
(metrikler.AYARLAR `yonetici_*`). Her hesap kendi basis'iyle; eksik veri "veri yok" — 0 yazılmaz. Hesaplar mevcut
yardımcıları ÇAĞIRIR (yeniden hesaplama yok):
- birlestirme: uyum.bolunme_gruplari (aynı-gün gruplamasının pencere genellemesi) · aynı firma + tedarikçi + takvim
  penceresinde (varsayılan 7 gün = Pazartesi başlangıçlı hafta) ≥2 sipariş.
- kural-disi: analiz_ekranlari.kontrol_altinda + kontrol_parcasi (teklif bağı × gerçek onay adımı) · teklifsiz /
  onaysız / ikisi de yok.
- seri-onay: uyum.onaylari_ayir (yer tutucu onay sayılmaz) · aynı onaylayanın (ad · firma) N dakikalık pencerede ≥K
  sipariş onayı · dakika çözünürlüğü.
- pazarlik/{supplier_id}: tedarikçi çekmecesi uçları (detay, karne, fiyat endeksi, zenginlik, teklifler) tek yanıtta.
- kategori/{category_id}: kategori ağacı (alt kategoriler dahil) için harcama, tedarikçi, HHI, sepet fiyat endeksi,
  gerçekleşen tasarruf (medyan teklif farkı).
- secenekler: pazarlık / kategori seçicisinin listesi (kapsamdaki tedarikçiler + görünür kategoriler).
Sözleşme: docs/YETKI-API.md › Yönetici Göstergeleri.
"""
from collections import defaultdict
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from app.auth import denetim, etkin_yetki, get_current_user
from app.database import get_db, satinalmaci_ayikla
from app.filters import otif_n_sql, otif_sql, po_filter
from app.routers import analiz_ekranlari as AE
from app.routers import suppliers as SUP
from app.services import tesis as tesis_svc
from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M
from app.services.analytics import tasarruf as T
from app.services.analytics import uyum as U
from app.services.ekip.kisi import Cozucu, esleme_oku, kisi_kimligi

router = APIRouter()

PENCERE_AYARI = "yonetici_birlestirme_pencere_gun"
SERI_DAKIKA_AYARI = "yonetici_seri_onay_dakika"
SERI_MIN_AYARI = "yonetici_seri_onay_min_onay"
DENETIM_EYLEMI = "yonetici_goster"
ONAY_SUTUNU = "Onay bilgisi (onaylayan / tarih saat)"


def _denetle(request: Request, user: dict, hedef: str, year, company_id, **ek):
    """Ekranın her açılışı (her uç erişimi) mevcut denetim kaydına (kayıt yazılamazsa yanıt düşmez — auth.denetim)."""
    denetim(request, DENETIM_EYLEMI, user=user, target=hedef,
            detail={"year": year, "company_id": company_id, **ek})


RED_EYLEMI = "yonetici_goster_red"
ONEK = "/api/yonetici/"
# DOGRULAMA-60A Ş1 (KAPI kararı): Yönetici ekranına bağlı Excel uçlarının reddi de AYNI kayda (hedef `excel`, ayrıntıda
# `kart`) — başarılı indirme `_denetle(..., "excel", kart=...)` ile aynı adlandırma.
EXCEL_KARTLARI = {"/api/export/yonetici.xlsx": "pano",
                  "/api/export/yonetici/pazarlik/{supplier_id}.xlsx": "pazarlik",
                  "/api/export/yonetici/kategori/{category_id}.xlsx": "kategori"}
EXCEL_ONEKI = "/api/export/yonetici"


def red_kaydedilir(path: str) -> bool:
    """Ekran kapısı reddinin denetime düştüğü yollar: /api/yonetici/… ve Yönetici Excel uçları."""
    return path.startswith(ONEK) or path == EXCEL_ONEKI + ".xlsx" or path.startswith(EXCEL_ONEKI + "/")


def _sayi(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return v


def _eksik_izinler(request: Request, user) -> Optional[list]:
    """Reddedilen ucun ESLEME koşulunda kullanıcının etkin yetkisiyle KARŞILANMAYAN grupların anahtarları (sıralı).
    Kullanıcı / eşleme çözülemezse None (kayıt yine düşer)."""
    from app import yetki_profili as YP
    from app.auth import _uc_anahtari
    try:
        deger = YP.ESLEME.get(_uc_anahtari(request) or "")
        if not user or deger is None or deger in (YP.ORTAK, YP.YONETICI):
            return None
        acik = etkin_yetki(user).acik
        return sorted({k for grup in deger if not any(x in acik for x in grup) for k in grup})
    except Exception:
        return None


def red_kaydi(request: Request, gereken) -> None:
    """Ekran kapısının bu uçlarda verdiği 403 (ekran_kapali) mevcut denetim kaydına (`yonetici_goster_red`, ok=0) —
    Tur 36-E2. main._ekran_kapali çağırır; yanıt gövdesi değişmez. Kapı get_current_user'dan SONRA çalıştığı için
    oturum geçerlidir; kullanıcı yine de çözülemezse kayıt kullanıcısız düşer (yanıt düşmez — auth.denetim)."""
    from app.auth import get_session_user
    try:
        user = get_session_user(request.cookies.get("session_token"))
    except Exception:
        user = None
    route = request.scope.get("route")
    yol = getattr(route, "path", None) or request.url.path
    kart = EXCEL_KARTLARI.get(yol)
    hedef = "excel" if kart else yol[len(ONEK):].split("/")[0] if yol.startswith(ONEK) else yol
    q = request.query_params
    detail = {"year": _sayi(q.get("year")), "company_id": _sayi(q.get("company_id")), **({"kart": kart} if kart else {}),
              **{k: _sayi(v) for k, v in request.path_params.items()}, "gereken_ekranlar": list(gereken)}
    eksik = _eksik_izinler(request, user)
    if eksik is not None:          # DOGRULAMA-60A2 Ş2: hangi izin eksik (ekran mı, Excel mi) kayıtta görünsün
        detail["eksik_izinler"] = eksik
    if user and user.get("onizleme_profil_id") is not None:
        detail["onizleme_profil_id"] = user["onizleme_profil_id"]
        if user.get("onizleme_kullanici_id") is not None:          # Tur 60-B: kişi önizlemesi
            detail["onizleme_kullanici_id"] = user["onizleme_kullanici_id"]
    denetim(request, RED_EYLEMI, user=user, target=hedef, detail=detail, ok=False)


def _r(v, n=2):
    return None if v is None else round(v, n)


def _siparisler(conn, year, company_id):
    """Kapsamdaki siparişler (uyum özetleri: kur çevrimli tutar, gerçek onay adımları) — Uyum ekranıyla AYNI kaynak."""
    ks, _tq, _k = U.teklif_durumlu_kalemler(conn, year, company_id)
    return ks, U._siparisler(ks)


def _sip_satiri(s, **ek):
    return {"order_id": s["order_id"], "order_no": s["order_no"],
            "tarih": str(s["donem_tarihi"])[:10] if s["donem_tarihi"] else None, "tutar_try": _r(s["tutar"]), **ek}


# ═══ Ortak: kişi bağlantısı · önceki yıl farkı · 12 ay eğilim (Tur 37-L) ═══════════════════════════════════════════

KISI_ANAHTARI = "ekip.kisi"


def kisi_izni(user) -> bool:
    """Kişi bağlantısı (Ekip kişi çekmecesi) yalnız profilin `ekip.kisi` anahtarı açıksa — Ekip ucuyla AYNI kural."""
    return KISI_ANAHTARI in etkin_yetki(user).acik


class _Kisiler:
    """Ham ad → (görünen ad, kisi_id | None). Kimlik ekip kişi eşlemesinden (kod sözlüğü + birleştirme grupları;
    ekip.hesap ile AYNI Cozucu + kisi_kimligi). İzin yoksa ad döner, kimlik dönmez (bağlantı verilmez)."""

    def __init__(self, conn, izin: bool):
        self.izin = izin
        self.cozucu = Cozucu(esleme_oku(conn))

    def __call__(self, ham):
        c = self.cozucu.coz(ham)
        if c is None:
            return None, None
        anahtar, kanonik, kod_adi = c
        return kanonik or kod_adi or " ".join(str(ham).split()), (kisi_kimligi(anahtar) if self.izin else None)


def _alicilar(conn, order_ids) -> dict:
    """order_id → alıcı (satınalmacı) ham adı. Kimlikler kapsamdaki siparişlerden gelir; okuma gölge görünümden
    (firma/sütun yetkisi ikinci kilit)."""
    ids, out = sorted(set(order_ids)), {}
    for i in range(0, len(ids), 900):
        part = ids[i:i + 900]
        for r in conn.execute(f"SELECT id, buyer FROM purchase_orders WHERE id IN ({','.join('?' * len(part))})", part):
            out[r["id"]] = r["buyer"]
    return out


def _alici_alanlari(kisi, ham) -> dict:
    ad, kid = kisi(ham)
    return {"alici": ad, "alici_kisi_id": kid}


FARK_KURALI = ("fark = seçili yıl − önceki yıl, aynı kapsam (firma + sipariş tipi + alan süzgeci) ve aynı eşikler; "
               "artış kötüleşmedir · yıl seçili değilse, önceki yılda kapsamda sipariş yoksa ya da ölçüt "
               "hesaplanamıyorsa null")


def _onceki_yil(fn, ana, conn, year, company_id, sonuc) -> None:
    """`sonuc`'a onceki_yil + fark ekler. `ana`: sonuçtan karşılaştırılan ölçüt (sayı | None)."""
    sonuc["onceki_yil"] = sonuc["fark"] = None
    sonuc["fark_kurali"] = FARK_KURALI
    if not year or sonuc["status"] != "hesaplandi":
        return
    p = fn(conn, year - 1, company_id)
    if p["status"] != "hesaplandi" or not p["basis"].get("siparis_toplam"):
        return
    onceki, simdi = ana(p), ana(sonuc)
    sonuc["onceki_yil"] = {"year": year - 1, "deger": onceki, "siparis_toplam": p["basis"]["siparis_toplam"]}
    if onceki is not None and simdi is not None:
        d = round(simdi - onceki, 2)
        sonuc["fark"] = {"deger": d, "yon": "kotulesti" if d > 0 else "iyilesti" if d < 0 else "ayni"}


def _egilim_12(sip, deger: dict, year) -> list:
    """12 ay: seçili yılın Ocak–Aralık'ı; yıl yoksa kapsamdaki son ayla biten 12 ay. Ölçüt düşen ay değeriyle;
    kapsamda siparişi olup ölçüt düşmeyen ay 0; kapsamda siparişi olmayan ay null (veri yok)."""
    veri = {str(s["donem_tarihi"])[:7] for s in sip.values() if s["donem_tarihi"]}
    aylar = []
    if year:
        aylar = [f"{int(year):04d}-{m:02d}" for m in range(1, 13)]
    elif veri or deger:
        son = max(veri | set(deger))
        y, m = int(son[:4]), int(son[5:7])
        for _ in range(12):
            aylar.append(f"{y:04d}-{m:02d}")
            y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        aylar.reverse()
    return [{"ay": a, "deger": deger[a] if a in deger else (0 if a in veri else None)} for a in aylar]


# ═══ 1. Sipariş birleştirme fırsatı ═════════════════════════════════════════════════════════════════════════════════

def birlestirme_hesapla(conn, year, company_id, kisi_izni: bool = False) -> dict:
    n = max(int(M.ayar(conn, PENCERE_AYARI)), 1)
    _ks, sip = _siparisler(conn, year, company_id)
    kisi = _Kisiler(conn, kisi_izni)
    kural = (f"aynı firma + aynı tedarikçi + aynı {n} günlük takvim penceresi (dönem tarihi: sipariş tarihi, yoksa onay "
             f"tarihi; pencere Pazartesi çapalı — 7 = takvim haftası, 1 = aynı gün) içinde en az 2 sipariş · Uyum "
             "'aynı gün grubu' gruplamasının pencere genellemesi · eksi toplamlı (iade) sipariş girmez · tutar kur "
             f"çevrimli ({M.KUR_KURALI}); kuru/tutarı eksik sipariş grupta sayılır, toplama girmez")
    eksi = [s for s in sip.values() if U.eksi_tutar(s)]
    adaylar = [s for s in sip.values() if not U.eksi_tutar(s)]
    gruplar = U.bolunme_gruplari(adaylar, pencere_gun=n)
    gruplanamayan = len(adaylar) - sum(len(v) for v in gruplar.values())
    basis = {"text": kural, "kural": kural, "siparis_toplam": len(sip), "gruplanamayan_siparis": gruplanamayan,
             "eksi_tutar_siparis": len(eksi), "period": {"year": year, "company_id": company_id}}
    if not sip:
        return {"status": "veri_yok", "reason": "bu seçimde sipariş yok", "pencere_gun": n, "ayar": PENCERE_AYARI,
                "grup": None, "siparis": None, "toplam_try": None, "rows": [], "aylik": [],
                "egilim_12ay": [], "basis": {**basis, "kur_yok_siparis": None}}
    rows = []
    gruplu = [(g, xs) for g, xs in gruplar.items() if len(xs) >= 2]
    alici = _alicilar(conn, [s["order_id"] for _g, xs in gruplu for s in xs])
    soz = tesis_svc.etiket_sozlugu(conn)
    for (cid, sid, bas), xs in gruplu:
        xs = sorted(xs, key=lambda s: (str(s["donem_tarihi"])[:10], s["order_id"]))
        bilinen = [s["tutar"] for s in xs if s["tutar"] is not None]
        alt = [_sip_satiri(s, **_alici_alanlari(kisi, alici.get(s["order_id"]))) for s in xs]
        alicilar = list(dict.fromkeys((x["alici"], x["alici_kisi_id"]) for x in alt if x["alici"]))
        rows.append({"company_id": cid, "company_name": xs[0]["company_name"], **U._tesis_ozeti(set().union(*(s["tesisler"] for s in xs))), "supplier_id": sid,
                     "supplier_name": xs[0]["supplier_name"], "baslangic": bas,
                     "bitis": (date.fromisoformat(bas) + timedelta(days=n - 1)).isoformat(), "siparis": len(xs),
                     "toplam_try": _r(sum(bilinen)) if bilinen else None,
                     "kur_yok_siparis": len(xs) - len(bilinen), "siparisler": alt,
                     "alicilar": [{"ad": a, "kisi_id": k, "kisi_rol": "satinalmaci"} for a, k in alicilar],
                     **({"tesis_kirilimi": U.siparis_tesis_kirilimi(soz, xs)} if soz else {})})
    tesis_svc.satir_etiketle(conn, rows)
    rows.sort(key=lambda g: (g["toplam_try"] is None, -(g["toplam_try"] or 0), g["baslangic"], g["supplier_id"]))
    bilinen = [g["toplam_try"] for g in rows if g["toplam_try"] is not None]
    ay = defaultdict(lambda: {"grup": 0, "siparis": 0, "toplam_try": 0.0})
    for g in rows:
        # Ay = grubun İLK siparişinin dönem tarihi ayı (süzgeç içinde; grup yalnız dönemin siparişlerinden kurulur).
        # Pencere başlangıcı değil: yıl süzgecinde hafta Pazartesi'si önceki yıla düşebilir (36-E2, DENETIM-36E #4)
        a = ay[g["siparisler"][0]["tarih"][:7]]
        a["grup"] += 1
        a["siparis"] += g["siparis"]
        a["toplam_try"] += g["toplam_try"] or 0.0
    return {
        "status": "hesaplandi", "reason": None, "pencere_gun": n, "ayar": PENCERE_AYARI,
        "grup": len(rows), "siparis": sum(g["siparis"] for g in rows),
        "toplam_try": _r(sum(bilinen)) if bilinen else None, "rows": rows,
        "aylik": [{"ay": k, **v, "toplam_try": _r(v["toplam_try"])} for k, v in sorted(ay.items())],
        "egilim_12ay": _egilim_12(sip, {k: v["grup"] for k, v in ay.items()}, year), "egilim_olcut": "grup",
        "basis": {**basis, "kur_yok_siparis": sum(g["kur_yok_siparis"] for g in rows)},
    }


# ═══ 2. Kural dışı harcama ══════════════════════════════════════════════════════════════════════════════════════════

KURAL_DISI_PARCALARI = (("teklifsiz", "yalniz_onayli"), ("onaysiz", "yalniz_teklifli"), ("ikisi_yok", "ikisi_yok"))


def _kural_disi_tesis(soz, tesisler) -> list:
    """Siparişin kural dışı kalemleri tesis başına; `tutar_try` ve `kalem` sipariş satırına toplanır. Kapı kapalıyken `[]`."""
    if not soz:
        return []
    return tesis_svc.kirilim_sirala(tesis_svc.kirilim_satiri(soz, t, {"tutar_try": _r(v["tutar"]), "kalem": v["kalem"]})
                                    for t, v in tesisler.items())


def kural_disi_hesapla(conn, year, company_id, kisi_izni: bool = False) -> dict:
    ka = AE.kontrol_altinda(conn, year, company_id)
    kural = ("kural dışı = teklifsiz (onaylı ama teklif bağı yok) + onaysız (teklifli ama gerçek onay adımı yok) + ikisi "
             "de yok · Özet 'kontrol altındaki harcama' ile AYNI parçalar: " + ka["kural"])
    bos = {"teklifsiz": None, "onaysiz": None, "ikisi_yok": None, "toplam": None, "pay_pct": None, "baglanamaz": None,
           "olasi": None, "rows": [], "aylik": [], "egilim_12ay": []}
    if ka["durum"] != "hesaplandi":
        durum = ka["durum"]
        return {"status": durum, "reason": ka["neden"], "column": "Teklif dökümü" if durum == "kilitli" else None,
                **bos, "basis": {"text": kural, "kural": kural}}
    ks, sip = _siparisler(conn, year, company_id)
    onay_kayitli = sum(1 for s in sip.values() if (s["approval_info"] or "").strip())
    if not onay_kayitli:
        return {"status": "kilitli", "column": "Onay bilgisi",
                "reason": "Kapsamdaki hiçbir siparişte onay bilgisi yok — onaysız harcama hesaplanmaz.",
                **bos, "basis": {"text": kural, "kural": kural, "onay_kaydi_olan_siparis": 0}}
    p = ka["parcalar"]
    out = {ad: {"tutar_try": p[k]["tutar_try"], "kalem": p[k]["kalem"]} for ad, k in KURAL_DISI_PARCALARI}
    siparis = defaultdict(lambda: {"tutar": 0.0, "kalem": 0, "tur": set(),
                                   "tesis": defaultdict(lambda: {"tutar": 0.0, "kalem": 0})})
    for k in ks:
        if k["tl"] is None:
            continue
        parca = AE.kontrol_parcasi(k, sip)
        ad = next((a for a, kk in KURAL_DISI_PARCALARI if kk == parca), None)
        if ad is None:
            continue
        g = siparis[k["order_id"]]
        g["tutar"] += k["tl"]
        g["kalem"] += 1
        g["tur"].add(ad)
        t = g["tesis"][k["tesis_id"]]
        t["tutar"] += k["tl"]
        t["kalem"] += 1
    rows = []
    soz = tesis_svc.etiket_sozlugu(conn)
    kisi = _Kisiler(conn, kisi_izni)
    alici = _alicilar(conn, list(siparis))
    for oid, g in siparis.items():
        s = sip[oid]
        rows.append({**_sip_satiri(s), "tutar_try": _r(g["tutar"]), **_alici_alanlari(kisi, alici.get(oid)), "company_id": s["company_id"],
                     "company_name": s["company_name"], "supplier_id": s["supplier_id"],
                     "supplier_name": s["supplier_name"], "tur": next(iter(g["tur"])) if len(g["tur"]) == 1 else "karma",
                     "kalem": g["kalem"], "tesis_kirilimi": _kural_disi_tesis(soz, g["tesis"])})
    rows.sort(key=lambda r: (-r["tutar_try"], r["order_id"]))
    toplam = sum(v["tutar_try"] for v in out.values())
    ay = defaultdict(lambda: {"tutar_try": 0.0, "siparis": 0})
    for r in rows:
        if r["tarih"]:
            ay[r["tarih"][:7]]["tutar_try"] += r["tutar_try"]
            ay[r["tarih"][:7]]["siparis"] += 1
    return {
        "status": "hesaplandi", "reason": None, "column": None, **out,
        "toplam": {"tutar_try": _r(toplam), "kalem": sum(v["kalem"] for v in out.values()), "siparis": len(rows)},
        "pay_pct": _r(toplam / ka["toplam_try"] * 100, 1) if ka["toplam_try"] else None,
        "baglanamaz": {"tutar_try": p["baglanamaz"]["tutar_try"], "kalem": p["baglanamaz"]["kalem"]},
        "olasi": {"tutar_try": p["olasi"]["tutar_try"], "kalem": p["olasi"]["kalem"]},
        "rows": rows, "aylik": [{"ay": k, "tutar_try": _r(v["tutar_try"]), "siparis": v["siparis"]}
                                for k, v in sorted(ay.items())],
        "egilim_12ay": _egilim_12(sip, {k: _r(v["tutar_try"]) for k, v in ay.items()}, year),
        "egilim_olcut": "tutar_try",
        "basis": {"text": kural, "kural": kural, "kalem_toplam": len(ks), "kur_yok_kalem": ka["kur_yok"],
                  "tutar_bos_kalem": ka["tutar_yok"], "harcama_try": ka["toplam_try"],
                  "onay_kaydi_olan_siparis": onay_kayitli, "siparis_toplam": len(sip),
                  "not": ("bağlanamayan kalem (teklif bağı sınanamadı) kural dışı sayılmaz; baglanamaz ayrı · olası "
                          "teklifli kalem (yalnız pencere; Uyum ile aynı: ne teklifli ne teklifsiz) kural dışı "
                          "sayılmaz; olasi ayrı"),
                  "period": {"year": year, "company_id": company_id}},
    }


# ═══ 3. Seri onay ═══════════════════════════════════════════════════════════════════════════════════════════════════

def _seriler(olaylar, n, k):
    """olaylar: [(dakika, order_id)] dakikaya göre sıralı, tekil. Pencere: [d, d + n − 1 dakika]; pencerede ≥k farklı
    sipariş → o olaylar işaretlenir; örtüşen pencereler tek seride birleşir. Dönen: [[olay, ...], ...]."""
    araliklar = []
    j = 0
    for i in range(len(olaylar)):
        j = max(j, i)
        while j + 1 < len(olaylar) and olaylar[j + 1][0] - olaylar[i][0] <= timedelta(minutes=n - 1):
            j += 1
        if len({o for _d, o in olaylar[i:j + 1]}) >= k:
            if araliklar and i <= araliklar[-1][1]:
                araliklar[-1][1] = max(araliklar[-1][1], j)
            else:
                araliklar.append([i, j])
    return [olaylar[a:b + 1] for a, b in araliklar]


def seri_onay_hesapla(conn, year, company_id, kisi_izni: bool = False) -> dict:
    n = max(int(M.ayar(conn, SERI_DAKIKA_AYARI)), 1)
    k = max(int(M.ayar(conn, SERI_MIN_AYARI)), 2)
    _ks, sip = _siparisler(conn, year, company_id)
    kural = (f"aynı onaylayan (ad · firma) {n} dakikalık pencerede (dakika çözünürlüğü: saniye yok sayılır; 1 = aynı "
             f"dakika) en az {k} farklı sipariş onayladıysa seri · {U.YER_TUTUCU_KURALI} · saati 00:00:00 olan damga "
             "yalnız tarihtir (saat bilinmez), seriye girmez · tutar kur çevrimli, kuru eksik sipariş toplama girmez")
    olay = defaultdict(set)
    damgali = damgasiz = saatsiz = yer_tutucu = 0
    for s in sip.values():
        gercek, yt = s["onay"]
        yer_tutucu += yt
        for a in gercek:
            ts = a.get("ts")
            if ts is None:
                damgasiz += 1
            elif (ts.hour, ts.minute, ts.second) == (0, 0, 0):
                saatsiz += 1
            else:
                damgali += 1
                olay[(a["name"].strip(), s["company_id"])].add((ts.replace(second=0, microsecond=0), s["order_id"]))
    basis = {"text": kural, "kural": kural, "siparis_toplam": len(sip),
             "onay_kaydi_bos_siparis": sum(1 for s in sip.values() if not (s["approval_info"] or "").strip()),
             "damgali_adim": damgali, "saatsiz_adim": saatsiz, "damgasiz_adim": damgasiz,
             "yer_tutucu_adim": yer_tutucu, "period": {"year": year, "company_id": company_id}}
    ayar = {"dakika": SERI_DAKIKA_AYARI, "min_onay": SERI_MIN_AYARI}
    if not damgali:
        return {"status": "veri_yok", "column": ONAY_SUTUNU, "dakika": n, "min_onay": k, "ayar": ayar,
                "reason": ("bu seçimde sipariş yok" if not sip else
                           "saatli onay zaman damgası yok — seri onay ölçülemez (onaylayan + tarih saat sütunu)"),
                "seri": None, "onay": None, "onaylayan": None, "siparis": None, "toplam_try": None, "rows": [],
                "aylik": [], "egilim_12ay": [], "basis": basis}
    rows = []
    kisi = _Kisiler(conn, kisi_izni)
    for (ad, cid), kume in olay.items():
        for seri in _seriler(sorted(kume), n, k):
            oids = list(dict.fromkeys(o for _d, o in seri))
            ilk = {o: d for d, o in reversed(seri)}
            xs = [sip[o] for o in oids]
            bilinen = [s["tutar"] for s in xs if s["tutar"] is not None]
            rows.append({"onaylayan": ad, "onaylayan_kisi_id": kisi(ad)[1], "kisi_rol": "onayci", "company_id": cid, "company_name": xs[0]["company_name"], **U._tesis_ozeti(set().union(*(s["tesisler"] for s in xs))),
                         "baslangic": seri[0][0].strftime("%Y-%m-%d %H:%M"),
                         "bitis": seri[-1][0].strftime("%Y-%m-%d %H:%M"), "onay": len(oids),
                         "toplam_try": _r(sum(bilinen)) if bilinen else None,
                         "kur_yok_siparis": len(xs) - len(bilinen),
                         "siparisler": [_sip_satiri(s, zaman=ilk[s["order_id"]].strftime("%Y-%m-%d %H:%M"))
                                        for s in xs]})
    tesis_svc.satir_etiketle(conn, rows)
    rows.sort(key=lambda r: (-r["onay"], r["baslangic"], r["onaylayan"]))
    tum = {x["order_id"]: x["tutar_try"] for r in rows for x in r["siparisler"]}
    bilinen = [v for v in tum.values() if v is not None]
    ay = defaultdict(lambda: {"seri": 0, "onay": 0})
    for r in rows:
        ay[r["baslangic"][:7]]["seri"] += 1
        ay[r["baslangic"][:7]]["onay"] += r["onay"]
    return {"status": "hesaplandi", "reason": None, "column": None, "dakika": n, "min_onay": k, "ayar": ayar,
            "seri": len(rows), "onay": sum(r["onay"] for r in rows),
            "onaylayan": len({(r["onaylayan"], r["company_id"]) for r in rows}), "siparis": len(tum),
            "toplam_try": _r(sum(bilinen)) if bilinen else None, "rows": rows,
            "aylik": [{"ay": a, **v} for a, v in sorted(ay.items())],
            "egilim_12ay": _egilim_12(sip, {a: v["seri"] for a, v in ay.items()}, year), "egilim_olcut": "seri",
            "basis": basis}


# ═══ 4. Pazarlık hazırlık kartı ═════════════════════════════════════════════════════════════════════════════════════

KARDES_PENCERE_GUN = 365
KARDES_KURALI = ("aynı ürün (ürün + para birimi + birim) için bu tedarikçinin firmaya SON birim fiyatı ile kardeş "
                 "firmaların (görünür firmalar, herhangi bir tedarikçiden) son 12 ayda (ürünün kapsamdaki son alım "
                 "tarihinden geriye 365 gün) ödediği EN DÜŞÜK birim fiyat · iptal kalem ve 10× şüpheli fiyat hariç "
                 "(Fiyat ekranının kuralı) · fark % = son fiyat / kardeş en düşük − 1")


def _kardes_tesis(soz, ys) -> list:
    """Firmanın bu tedarikçiden tesis başına kendi son kalemi; `alim` firmanın kalem sayısına toplanır. Kapı kapalıyken `[]`."""
    return AE.kardes_tesis_kirilimi(soz, ys)


def _hacim_tesis(conn, sid, year, company_id, soz):
    """Pazarlık hacmi tesis başına: (firma başına kırılım, toplam kırılım). Süzgeç ve tutar ifadesi `/api/suppliers/{id}` firma
    kırılımıyla aynı. `total_spend` ve `missing_rate_items` firma satırına toplanır; `order_count` toplanmaz (karışık sipariş iki
    tesiste de sayılır), `otif_pct` tesisin kendi kalemlerinden. Yalnız iptal kalemli tesis kovası açılmaz (Tur 79; bu ölçüler iptal
    saymaz, Σ değişmez). Kapı kapalıyken boş, sorgu yok."""
    if not soz:
        return {}, []
    flt, fp = SUP.siparis_suzgeci(year, company_id, kalem="oi") or ("", [])
    secim = (f"oi.tesis_id AS tesis_id, {M.siparis_sayisi_sql()} AS order_count, SUM({M.spend_sql()}) AS total_spend, "
             f"SUM(CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END) AS missing_rate_items, {otif_sql()} AS otif_pct, "
             "MAX(po.donem_tarihi) AS last_order_date")
    kaynak = f"FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id WHERE po.supplier_id = ? {flt}"
    iptal_kova_yok = f"HAVING SUM({M.IPTAL_DISI}) > 0"

    def satir(r):
        return tesis_svc.kirilim_satiri(soz, r["tesis_id"], {k: r[k] for k in ("order_count", "total_spend", "missing_rate_items",
                                                                                "otif_pct", "last_order_date")})

    firma = defaultdict(list)
    for r in conn.execute(f"SELECT po.company_id AS company_id, {secim} {kaynak} GROUP BY po.company_id, oi.tesis_id {iptal_kova_yok}",
                          [sid] + fp):
        firma[r["company_id"]].append(satir(r))
    toplam = [satir(r) for r in conn.execute(f"SELECT {secim} {kaynak} GROUP BY oi.tesis_id {iptal_kova_yok}", [sid] + fp)]
    return {c: tesis_svc.kirilim_sirala(v) for c, v in firma.items()}, tesis_svc.kirilim_sirala(toplam)


def _kardes_birim(conn, sid, year, company_id) -> dict:
    """Kardeş firmada birim fiyat + hangi tedarikçi. Kalem kümesi tedarikçi fiyat endeksi / zenginlik ile AYNI
    (analiz_ekranlari._ted_fiyatli_gruplar + _supheli_ayir) — yeni kapsam kuralı yok."""
    _ks, _an, grup = AE._ted_fiyatli_gruplar(conn, sid, year, company_id)
    temiz = AE._supheli_ayir(grup)[0]
    soz = tesis_svc.etiket_sozlugu(conn)
    rows = []
    for key, xs in temiz.items():
        xs = [x for x in xs if x.get("line_status") != M.IPTAL_DEGERI]
        if not xs:
            continue
        sinir = (date.fromisoformat(max(str(x["donem_tarihi"])[:10] for x in xs))
                 - timedelta(days=KARDES_PENCERE_GUN)).isoformat()
        bizim = defaultdict(list)
        for x in xs:
            if x["supplier_id"] == sid:
                bizim[x["company_id"]].append(x)
        for cid, ys in bizim.items():
            son = max(ys, key=I._sira)
            diger = [x for x in xs if x["company_id"] != cid and str(x["donem_tarihi"])[:10] >= sinir]
            if not diger:
                continue
            en = min(diger, key=lambda x: (x["unit_price"], -int(str(x["donem_tarihi"])[:10].replace("-", "")),
                                           x["id"]))
            rows.append({"product_id": key[0], "currency": key[1], "firma_id": cid,
                         "son_fiyat": _r(son["unit_price"], 4), "son_tarih": str(son["donem_tarihi"])[:10],
                         "kardes_firma_id": en["company_id"], "kardes_tedarikci_id": en["supplier_id"],
                         "kardes_birim_fiyat": _r(en["unit_price"], 4), "kardes_tarih": str(en["donem_tarihi"])[:10],
                         "fark_pct": _r((son["unit_price"] / en["unit_price"] - 1) * 100, 1),
                         "daha_ucuz": en["unit_price"] < son["unit_price"], "tesis_kirilimi": _kardes_tesis(soz, ys)})
    urun = AE._adlar(conn, "products", {r["product_id"] for r in rows})
    firma = AE._adlar(conn, "companies", {r[k] for r in rows for k in ("firma_id", "kardes_firma_id")})
    ted = AE._adlar(conn, "suppliers", {r["kardes_tedarikci_id"] for r in rows if r["kardes_tedarikci_id"]})
    for r in rows:
        r.update({"product_name": urun.get(r["product_id"]), "firma": firma.get(r["firma_id"]),
                  "kardes_firma": firma.get(r["kardes_firma_id"]),
                  "kardes_tedarikci": ted.get(r["kardes_tedarikci_id"])})
    rows.sort(key=lambda r: (not r["daha_ucuz"], -(r["fark_pct"] or 0), r["product_id"], r["firma_id"]))
    return {"durum": "hesaplandi" if rows else "hesaplanamaz",
            "neden": None if rows else "bu tedarikçinin ürünlerini kapsamda başka (görünür) firma almadı",
            "rows": rows, "daha_ucuz_urun": len({r["product_id"] for r in rows if r["daha_ucuz"]}),
            "kural": KARDES_KURALI}


def pazarlik_ekleri(conn, sid, year, company_id, det) -> dict:
    """Tasarımın kart ekleri — mevcut hesapları ÇAĞIRIR: teslim süresi = çekmece `lead_times` · açık gecikmiş sipariş
    ve segment = tedarikçi listesinin satır zenginleştirmesi (`_zenginlestir`, risk ucuyla aynı tanım) · son sipariş
    ve vade = kapsamdaki siparişler (po_filter kalem kapsamlı) · kardeş birim fiyat = _kardes_birim."""
    z_satir = {"id": sid, "total_spend": det["total_spend"]}
    # kalem=None: _zenginlestir sipariş düzeyi süzgeç alır, kalem kapsamını kendisi ekler (kalem_kapsami, 37-F)
    z = SUP._zenginlestir(conn, [z_satir], SUP.siparis_suzgeci(year, company_id, kalem=None), year, company_id)
    flt, fp = po_filter(year, company_id, kalem="oi")
    son = conn.execute(f"""
        SELECT po.id, po.order_no, po.donem_tarihi FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
        WHERE po.supplier_id = ? AND po.donem_tarihi IS NOT NULL {flt}
        ORDER BY po.donem_tarihi DESC, po.id DESC LIMIT 1""", [sid] + fp).fetchone()
    vade_satir = conn.execute(f"""
        SELECT NULLIF(TRIM(po.payment_terms), '') AS v, COUNT(DISTINCT po.id) AS n
        FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
        WHERE po.supplier_id = ? {flt} GROUP BY v""", [sid] + fp).fetchall()
    dolu = sorted(((r["v"], r["n"]) for r in vade_satir if r["v"] is not None), key=lambda t: (-t[1], t[0]))
    vade = None
    if dolu:
        vade = {"en_sik": dolu[0][0], "dagilim": [{"deger": v, "siparis": n} for v, n in dolu[:5]],
                "siparis": sum(n for _v, n in dolu), "siparis_toplam": sum(r["n"] for r in vade_satir),
                "kural": "siparişteki ödeme şartı (Vade sütunu); boş sipariş sayılmaz, en sık değer"}
    lt = det.get("lead_times") or {}
    return {
        "teslim_suresi_gun": lt.get("avg_order_to_stock"),
        "acik_gecikmis_siparis": z_satir["risk"]["delayed_orders"] if z["reference_date"] else None,
        "segment": z_satir["segment"],
        "son_siparis": ({"order_id": son["id"], "order_no": son["order_no"], "tarih": str(son["donem_tarihi"])[:10]}
                        if son else None),
        "vade": vade,
        "kardes": _kardes_birim(conn, sid, year, company_id),
        "basis": {"teslim_suresi": (det.get("basis") or {}).get("lead_times"),
                  "acik_gecikmis": z["risk_tanim"]["delayed_orders"], "segment": z["segment_kurali"],
                  "son_siparis": "kapsamdaki en son dönem tarihli sipariş",
                  "vade": None if vade else "kapsamdaki siparişlerde ödeme şartı (vade) boş — gösterilmez"},
    }


def pazarlik_karti(supplier_id: int, year, company_id) -> dict:
    """Tedarikçi çekmecesinin MEVCUT uçları tek yanıtta (yeniden hesaplama yok). Görünmeyen ve olmayan tedarikçi AYNI
    404 (varlık sızmaz)."""
    conn = get_db()
    try:
        s = SUP._gorunur_tedarikci(conn, supplier_id)
        ad = s["name"]
    finally:
        conn.close()
    det = SUP.get_supplier(supplier_id, year, company_id)
    fe = SUP.supplier_fiyat_endeksi(supplier_id, year, company_id)
    sc = SUP.supplier_scorecard(supplier_id, year, company_id)
    zg = SUP.supplier_zenginlik(supplier_id, year, company_id)
    tk = SUP.supplier_teklifler(supplier_id, year, company_id, page_size=10)
    conn = get_db()
    try:
        ekler = pazarlik_ekleri(conn, supplier_id, year, company_id, det)
        firma_tesis, hacim_tesis = _hacim_tesis(conn, supplier_id, year, company_id, tesis_svc.etiket_sozlugu(conn))
    finally:
        conn.close()
    return {
        "tedarikci": {"id": supplier_id, "ad": ad},
        "hacim": {"toplam_try": det["total_spend"], "yillik": det["spend_by_year"], "aylik": det["monthly_trend"],
                  "firma_kirilimi": [{**f, "tesis_kirilimi": firma_tesis.get(f["company_id"], [])}
                                     for f in det["company_breakdown"]],
                  "tesis_kirilimi": hacim_tesis, "basis": det["basis"]},
        "fiyat_endeksi": {k: v for k, v in fe.items() if k != "supplier_id"},
        "teslim": {"scores": sc["scores"], "karne": sc["karne"], "basis": sc.get("basis")},
        "cuzdan_payi": zg.get("cuzdan_payi"), "kardes": zg.get("kardes"),
        "elenme_farki": zg.get("elenme_farki"), "sadakat": zg.get("sadakat"),
        "teklifler": {"sayac": tk["sayac"], "ozet": tk["ozet"], "son": tk["data"], "toplam": tk["total"],
                      "kimlik": tk["kimlik"], **({"kapsam_disi": tk["kapsam_disi"]} if tk.get("kapsam_disi") else {})},
        "ekler": ekler,
        "basis": {"kaynak": ("tedarikçi çekmecesi uçları: /api/suppliers/{id} (hacim), /scorecard (teslim/OTIF), "
                             "/fiyat-endeksi, /zenginlik (cüzdan payı, kardeş firma fiyat farkı), /teklifler (son 10)"),
                  "zenginlik": zg.get("basis"), "period": {"year": year, "company_id": company_id}},
    }


# ═══ 5. Kategori paneli ═════════════════════════════════════════════════════════════════════════════════════════════

def _kategori_agaci(conn):
    rows = {r["id"]: (r["parent_id"], r["name"]) for r in conn.execute(
        "SELECT id, parent_id, name FROM product_categories")}
    cocuk = defaultdict(list)
    for cid, (ust, _ad) in rows.items():
        if ust is not None:
            cocuk[ust].append(cid)
    return rows, cocuk


def _alt_agac(cocuk, kok):
    gor, yigin = set(), [kok]
    while yigin:
        c = yigin.pop()
        if c in gor:
            continue
        gor.add(c)
        yigin.extend(cocuk.get(c, ()))
    return gor


def _iptal_disi(ks):
    return [k for k in ks if k.get("line_status") != M.IPTAL_DEGERI]


def _kategori_tedarikci_ekleri(conn, year, company_id, kategoriler, urunler):
    """(tedarikçi → tek kaynak ürün sayısı, tedarikçi → (OTIF %, bilinen kalem)). Tek kaynak: tedarikçi listesinin
    önbellekli tek_kaynak'ı (aynı tanım) bu ağacın ürünlerine süzülür. OTIF: filters.otif_sql (aynı tanım)."""
    tek = defaultdict(int)
    for r in SUP.tek_kaynak(conn, year, company_id)["rows"]:
        if r["product_id"] in urunler and r["supplier_id"] is not None:
            tek[r["supplier_id"]] += 1
    otif = {}
    kat = sorted(kategoriler)
    flt, fp = po_filter(year, company_id, kalem="oi")
    for i in range(0, len(kat), 900):
        part = kat[i:i + 900]
        for r in conn.execute(f"""
            SELECT po.supplier_id AS sid, {otif_sql()} AS otif, {otif_n_sql()} AS n
            FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
            JOIN products p ON p.id = oi.product_id
            WHERE p.category_id IN ({','.join('?' * len(part))}) AND po.supplier_id IS NOT NULL {flt}
            GROUP BY po.supplier_id""", part + fp):
            otif[r["sid"]] = (_r(r["otif"], 1), r["n"])
    return tek, otif


def _kacan_tasarruf(conn, year, company_id, urunler) -> dict:
    """Tasarruf bulucunun (services.analytics.tasarruf — Teklifler › Tasarruf fırsatı, Bulgular) AYNI hesabı, bu ağacın
    ürünlerine süzülü; toplam aynı TL kuralıyla (tasarruf.toplam_try)."""
    ts = T.tasarruf(conn, year, company_id)
    if ts.get("kapsam_disi"):
        return {"durum": "kapsam_disi", "neden": ts["kapsam_disi"].get("neden"), "tutar_try": None, "kalem": None,
                "urun": None, "kur_yok": None}
    items = [k for k in ts["items"] if k["product_id"] in urunler]
    if not items:
        return {"durum": "veri_yok", "neden": "bu kategori ağacında teklife bağlanan kalem yok", "tutar_try": None,
                "kalem": None, "urun": None, "kur_yok": None}
    t = T.toplam_try(items)
    tutar = t["tutar"] if t["tutar"] is not None else (0.0 if not t["kalem"] else None)
    return {"durum": "hesaplandi", "neden": None, "tutar_try": tutar, "kalem": t["kalem"], "urun": t["urun"],
            "kur_yok": t["kur_yok"], "teklife_bagli_kalem": len(items), "kural": t["kural"]}


def _ay_kaydir(ay: str, n: int) -> str:
    y, m = divmod(int(ay[:4]) * 12 + int(ay[5:7]) - 1 + n, 12)
    return f"{y:04d}-{m + 1:02d}"


def _aylik_24(conn, year, company_id, urunler) -> dict:
    """24 ay aylık harcama (kur çevrimli, iptal hariç). Pencere: seçili yılın Aralık'ıyla biter; yıl yoksa verideki son
    ay. Kapsamın veri aralığında (ilk–son dönem ayı) alımsız ay 0 (gerçek sıfır); aralık dışı ay null (veri yok)."""
    tum = _iptal_disi(I.kapsam_kalemleri(conn, None, company_id))
    veri = sorted(str(k["donem_tarihi"])[:7] for k in tum if k["donem_tarihi"])
    if not veri:
        return {"aylar": [], "kural": "kapsamda dönem tarihli kalem yok"}
    son = f"{int(year):04d}-12" if year else veri[-1]
    aylar = [_ay_kaydir(son, -i) for i in range(23, -1, -1)]
    grup = defaultdict(list)
    for k in tum:
        if k["product_id"] in urunler and k["donem_tarihi"]:
            grup[str(k["donem_tarihi"])[:7]].append(k)
    out = []
    for a in aylar:
        if not (veri[0] <= a <= veri[-1]):
            out.append({"ay": a, "tutar_try": None, "kalem": None, "kur_yok_kalem": None})
            continue
        t, kursuz, _tb = I._tl_topla(grup.get(a, []))
        out.append({"ay": a, "tutar_try": _r(t) if grup.get(a) else 0.0, "kalem": len(grup.get(a, [])),
                    "kur_yok_kalem": kursuz})
    return {"aylar": out, "kural": ("kategori ağacının aylık harcaması, kur çevrimli, iptal hariç · yıl süzgecinden "
                                    "bağımsız 24 ay (firma + sipariş tipi + alan süzgeci uygulanır) · kapsamın veri "
                                    "aralığı dışındaki ay null; aralık içinde alımsız ay 0")}


def kategori_paneli(conn, category_id: int, year, company_id) -> dict:
    agac, cocuk = _kategori_agaci(conn)
    if category_id not in agac:
        raise HTTPException(404, "Kategori bulunamadı")
    alt = _alt_agac(cocuk, category_id)
    urun_kat = {}
    ids = sorted(alt)
    for i in range(0, len(ids), 900):
        part = ids[i:i + 900]
        for r in conn.execute(f"SELECT id, category_id FROM products WHERE category_id IN ({','.join('?' * len(part))})",
                              part):
            urun_kat[r["id"]] = r["category_id"]
    xs = [k for k in _iptal_disi(I.kapsam_kalemleri(conn, year, company_id)) if k["product_id"] in urun_kat]
    tutar, kursuz, tutarsiz = I._tl_topla(xs)
    ted = defaultdict(float)
    tedarikcisiz = 0
    for k in xs:
        if k["supplier_id"] is None:
            tedarikcisiz += 1
        elif k["tl"] is not None and k["tl"] > 0:
            ted[k["supplier_id"]] += k["tl"]
    ted_sayi = len({k["supplier_id"] for k in xs if k["supplier_id"] is not None})
    adlar = AE._adlar(conn, "suppliers", ted)
    top = sum(ted.values())
    hhi = M.hhi_degeri(ted.values())
    esik = M.ayar(conn, "analiz_hhi_yogun_esik")
    # alt kategoriler (doğrudan çocuklar; her biri kendi alt ağacıyla)
    alt_satir = []
    for c in sorted(cocuk.get(category_id, ()), key=lambda c: (agac[c][1] or "", c)):
        cs = _alt_agac(cocuk, c)
        cx = [k for k in xs if urun_kat.get(k["product_id"]) in cs]
        ct, _a, _b = I._tl_topla(cx)
        alt_satir.append({"id": c, "ad": agac[c][1], "harcama_try": _r(ct), "kalem": len(cx)})
    # fiyat eğilimi: Fiyat ekranının sepet zincir endeksi, yalnız bu ağacın ürünleri (10× şüpheli hariç)
    grup = defaultdict(list)
    for k in xs:
        if I._fiyatli(k):
            grup[AE._anahtar(k)].append(k)
    for v in grup.values():
        v.sort(key=I._sira)
    temiz, suphe, _an, _md, belirsiz = AE._supheli_ayir(grup)
    aylar = AE._donem(xs)["aylar"]
    egilim = {"aylar": aylar, "etiketler": [AE._ay_etiketi(m) for m in aylar],
              "endeks": AE.sepet_endeksi(temiz, aylar, AE._adlar(conn, "products", {g[0] for g in grup})),
              "kural": AE.SEPET_KURALI, "suphe_disi_kalem": len(suphe), "belirsiz_kalem": len(belirsiz)}
    kural = ("kategori ağacı: seçilen kategori + tüm alt kategorileri (ürünün kategorisi) · harcama kur çevrimli "
             f"({M.KUR_KURALI}), iptal kalem hariç · HHI = Σ (tedarikçi payı %)² (0–10.000), yalnız pozitif harcama; "
             f"Ayarlar eşiği {esik:g} üstü yoğun · fiyat eğilimi Fiyat ekranının sepet endeksi · tasarruf Özet "
             "'medyan teklif farkı' ile aynı tanım")
    veri_yok = tutar is None
    tek, otif = _kategori_tedarikci_ekleri(conn, year, company_id, alt, set(urun_kat))
    liste = sorted(({"supplier_id": sid, "supplier_name": adlar.get(sid), "tutar_try": _r(v),
                     "pay_pct": AE._pay(v, top), "tek_kaynak_urun": tek.get(sid, 0),
                     "otif_pct": otif.get(sid, (None, 0))[0], "otif_kalem": otif.get(sid, (None, 0))[1]}
                    for sid, v in ted.items()), key=lambda r: (-r["tutar_try"], r["supplier_id"]))
    return {
        "status": "veri_yok" if veri_yok else "hesaplandi",
        "reason": ("bu seçimde kategori ağacında kalem yok" if not xs else
                   "kalemlerin tutarı hesaplanamıyor (kur/tutar eksik)") if veri_yok else None,
        "kategori": {"id": category_id, "ad": agac[category_id][1], "ust_id": agac[category_id][0],
                     "alt_kategori_sayisi": len(cocuk.get(category_id, ())), "agactaki_kategori": len(alt)},
        "alt_kategoriler": alt_satir,
        "harcama": {"tutar_try": _r(tutar), "kalem": len(xs), "kur_yok_kalem": kursuz, "tutar_bos_kalem": tutarsiz},
        "tedarikci": {"sayi": ted_sayi if xs else None, "tedarikcisiz_kalem": tedarikcisiz, "liste": liste,
                      "tek_kaynak_kurali": "tek kaynak ürün: Risk / tedarikçi listesiyle AYNI tanım (tek_kaynak), "
                                           "yalnız bu kategori ağacının ürünleri",
                      "otif_kurali": "tam teslim % = OK / teslim durumu bilinen kalem (iptal hariç; Performans ile "
                                     "aynı tanım), bu kategori ağacının kalemleri · bilinen kalem yoksa null"},
        "hhi": {"deger": _r(hhi, 1), "esik": esik, "yogun": None if hhi is None else hhi > esik,
                "ayar": "analiz_hhi_yogun_esik"},
        "fiyat_egilimi": egilim,
        "tasarruf": AE.gerceklesen_tasarruf(conn, year, company_id, urunler=set(urun_kat)),
        "kacan_tasarruf": _kacan_tasarruf(conn, year, company_id, set(urun_kat)),
        "aylik_24": _aylik_24(conn, year, company_id, set(urun_kat)),
        "basis": {"text": kural, "kural": kural, "kalem": len(xs), "urun": len({k["product_id"] for k in xs}),
                  "period": {"year": year, "company_id": company_id}},
    }


def secenekler(conn, year, company_id) -> dict:
    ks = _iptal_disi(I.kapsam_kalemleri(conn, year, company_id))
    ted = defaultdict(list)
    for k in ks:
        if k["supplier_id"] is not None:
            ted[k["supplier_id"]].append(k)
    adlar = AE._adlar(conn, "suppliers", ted)
    tlist = []
    for sid, xs in ted.items():
        t, _a, _b = I._tl_topla(xs)
        tlist.append({"id": sid, "ad": adlar.get(sid), "tutar_try": _r(t), "kalem": len(xs)})
    tlist.sort(key=lambda r: (r["tutar_try"] is None, -(r["tutar_try"] or 0), r["id"]))
    agac, _c = _kategori_agaci(conn)
    return {"tedarikciler": tlist,
            "kategoriler": sorted(({"id": c, "ad": ad, "ust_id": ust} for c, (ust, ad) in agac.items()),
                                  key=lambda r: ((r["ad"] or "").lower(), r["id"])),
            "basis": {"tedarikci": "kapsamda siparişi olan tedarikçiler, harcamaya göre (kur çevrimli, iptal hariç)",
                      "kategori": "görünür kategoriler (ağaç: ust_id)", "period": {"year": year, "company_id": company_id}}}


# ═══ Uçlar ══════════════════════════════════════════════════════════════════════════════════════════════════════════

def _hesapla(fn, year, company_id):
    conn = get_db()
    try:
        return fn(conn, year, company_id)
    finally:
        conn.close()


# Davranış kartlarının önceki yılla karşılaştırılan ölçütü — artış = kötüleşme (renk kuralı: kırmızı = kötüleşen fark)
ANA_OLCUT = {"birlestirme": "grup", "kural-disi": "pay_pct", "seri-onay": "seri"}


def _kart(fn, ad, user, year, company_id):
    izin = kisi_izni(user)
    olcut = ANA_OLCUT[ad]
    conn = get_db()
    try:
        sonuc = fn(conn, year, company_id, kisi_izni=izin)
        _onceki_yil(fn, lambda r: r.get(olcut), conn, year, company_id, sonuc)
        sonuc["fark_olcut"] = olcut
        sonuc["reference_date"] = M.ref_date_firma(conn, company_id)    # Z5: göreli tarih veri tarihine göre
        return satinalmaci_ayikla(sonuc, ALICI_ANAHTARLARI)     # Tur 53-P5: ad anahtarı kapalı → alıcı alanları yok
    finally:
        conn.close()


# Tur 53-P5: kart satırlarında satınalmacı (alıcı) adını/kimliğini taşıyan anahtarlar
ALICI_ANAHTARLARI = frozenset({"alici", "alici_kisi_id", "alicilar", "buyer"})


@router.get("/birlestirme")
def yonetici_birlestirme(request: Request, year: Optional[int] = None, company_id: Optional[int] = None,
                         user=Depends(get_current_user)):
    _denetle(request, user, "birlestirme", year, company_id)
    return _kart(birlestirme_hesapla, "birlestirme", user, year, company_id)


@router.get("/kural-disi")
def yonetici_kural_disi(request: Request, year: Optional[int] = None, company_id: Optional[int] = None,
                        user=Depends(get_current_user)):
    _denetle(request, user, "kural-disi", year, company_id)
    return _kart(kural_disi_hesapla, "kural-disi", user, year, company_id)


@router.get("/seri-onay")
def yonetici_seri_onay(request: Request, year: Optional[int] = None, company_id: Optional[int] = None,
                       user=Depends(get_current_user)):
    _denetle(request, user, "seri-onay", year, company_id)
    return _kart(seri_onay_hesapla, "seri-onay", user, year, company_id)


@router.get("/pazarlik/{supplier_id}")
def yonetici_pazarlik(supplier_id: int, request: Request, year: Optional[int] = None,
                      company_id: Optional[int] = None, user=Depends(get_current_user)):
    _denetle(request, user, "pazarlik", year, company_id, supplier_id=supplier_id)
    out = pazarlik_karti(supplier_id, year, company_id)
    out["reference_date"] = _hesapla(lambda conn, _y, firma: M.ref_date_firma(conn, firma), year, company_id)   # Z5
    return out


@router.get("/kategori/{category_id}")
def yonetici_kategori(category_id: int, request: Request, year: Optional[int] = None,
                      company_id: Optional[int] = None, user=Depends(get_current_user)):
    _denetle(request, user, "kategori", year, company_id, category_id=category_id)
    conn = get_db()
    try:
        out = kategori_paneli(conn, category_id, year, company_id)
        out["reference_date"] = M.ref_date_firma(conn, company_id)      # Z5: göreli tarih veri tarihine göre
        return out
    finally:
        conn.close()


@router.get("/secenekler")
def yonetici_secenekler(request: Request, year: Optional[int] = None, company_id: Optional[int] = None,
                        user=Depends(get_current_user)):
    _denetle(request, user, "secenekler", year, company_id)
    return _hesapla(secenekler, year, company_id)
