"""
Teslim durumu dağılımı (Tur 48-R — karar: "teslim durumları raporu"). Uç: GET /api/analytics/teslim-durumu.
Hazır rapor bu ucun yanıtını okur. YENİ TANIM YOK — sınıflar metriklerin tek tanımlarından:
- Açık kalem (`M.ACIK_KALEM`): hiç gelmediyse (gelen boş/≤0 — Açık siparişler "hiç gelmedi" ile aynı) **teslim
  edilmedi**, kısmen geldiyse **teslim sürüyor** (kalanı bekleniyor; tam/eksik sayılmaz). Tur 48-S (DOGRULAMA-48R Ş4):
  teslim durumu 'Kısmen' ama gelen miktar BOŞ (yüklenmemiş) açık kalem "hiç gelmedi" sayılmaz — bir kısmı geldiği
  biliniyor, ne kadarı bilinmiyor → **kısmen (miktar yok)** ayrı sınıf. Gelen miktar 0 yazılıysa veri var: hiç gelmedi.
- Açık olmayan kalem: miktar sınıfı `M.miktar_sapma_sql` (tolerans Ayarlar'dan, `M.miktar_toleransi`) → **tam**
  (`M.tam_teslim_sql` ile aynı sınır) · **eksik** · **fazla**; sınıflanamayan (sipariş miktarı ≤0 ya da miktar ve durum
  boş) ayrı sayılır.
- Tam teslim % = tam ÷ (tam + eksik + fazla); payda 0 → null (veri yok, 0 değil).
- İptal kalem hariç (dayanakta sayılır). Kırılım: tedarikçi ve ay (sipariş dönem tarihinin ayı). Kapsam: po_filter.
"""
from collections import defaultdict
from typing import Optional

from app.filters import po_filter
from app.services import tesis as tesis_svc
from app.services.analytics import metrikler as M

SINIFLAR = ("tam", "eksik", "fazla", "teslim_edilmedi", "suruyor", "kismen_miktar_yok", "siniflanmaz")
GELMEDI = "(COALESCE(oi.received_qty, 0) <= 0)"          # acik_siparis.GELMEDI ile aynı
# Tur 48-S: durum 'Kısmen' (M.ACIK_KALEM'deki değer) ama gelen miktar boş → hiç gelmedi DEĞİL, miktarı bilinmiyor
KISMEN_MIKTAR_YOK = "(oi.delivery_status = 'Kısmen' AND (oi.received_qty IS NULL OR TRIM(oi.received_qty) = ''))"
TEDARIKCI_YOK = "(tedarikçi yok)"
TARIH_YOK = "(tarih yok)"


def _sinif_sql(tol: float) -> str:
    return (f"(CASE WHEN {M.ACIK_KALEM} THEN (CASE WHEN {KISMEN_MIKTAR_YOK} THEN 'kismen_miktar_yok' "
            f"WHEN {GELMEDI} THEN 'teslim_edilmedi' ELSE 'suruyor' END) "
            f"ELSE COALESCE({M.miktar_sapma_sql('oi', tol)}, 'siniflanmaz') END)")


def _satir(sayac: dict) -> dict:
    payda = sayac["tam"] + sayac["eksik"] + sayac["fazla"]
    return {**sayac, "kalem": sum(sayac[s] for s in SINIFLAR), "tamamlanan": payda,
            "tam_pct": round(sayac["tam"] / payda * 100, 1) if payda else None,
            "eksik_pct": round(sayac["eksik"] / payda * 100, 1) if payda else None,
            "fazla_pct": round(sayac["fazla"] / payda * 100, 1) if payda else None}


def _kirilim_bagla(conn, sozluk, satirlar, secim, govde, fp, alan, bos=None) -> None:
    """Tur 77: satır içi `tesis_kirilimi`, kalem düzeyinde (karışık sipariş kalemleri kendi tesisine, Σ kırılım = satır).
    Yüzdeler kovanın kendi paydasıyla. `bos`: satırda boş grubun görünen değeri. Kapı kapalıyken çağrılmaz, alan da oluşmaz."""
    gruplar = defaultdict(list)
    for r in conn.execute(f"SELECT {alan} AS k, tesis_id, {secim} FROM ({govde}) GROUP BY {alan}, tesis_id", list(fp)).fetchall():
        gruplar[r["k"] or bos].append(tesis_svc.kirilim_satiri(sozluk, r["tesis_id"], _satir({s: r[s] or 0 for s in SINIFLAR})))
    for s in satirlar:
        s["tesis_kirilimi"] = tesis_svc.kirilim_sirala(gruplar.get(s[alan], []))


def teslim_durumu(conn, year: Optional[int] = None, company_id: Optional[int] = None, aralik=None) -> dict:
    tol = M.miktar_toleransi(conn)
    flt, fp = po_filter(year, company_id, aralik=aralik, kalem="oi")
    sinif = _sinif_sql(tol)
    secim = ", ".join(f"SUM(CASE WHEN sinif = '{s}' THEN 1 ELSE 0 END) AS {s}" for s in SINIFLAR)
    govde = f"""SELECT po.supplier_id, s.name AS supplier_name, substr(po.donem_tarihi, 1, 7) AS ay, oi.tesis_id, {sinif} AS sinif
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE {M.IPTAL_DISI} {flt}"""
    ted = conn.execute(f"SELECT supplier_id, MAX(supplier_name) AS ad, {secim} FROM ({govde}) GROUP BY supplier_id",
                       list(fp)).fetchall()
    ay = conn.execute(f"SELECT ay, {secim} FROM ({govde}) GROUP BY ay ORDER BY ay IS NULL, ay", list(fp)).fetchall()
    tum = conn.execute(f"SELECT {secim} FROM ({govde})", list(fp)).fetchone()
    iptal = conn.execute(f"""SELECT COUNT(*) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE NOT {M.IPTAL_DISI} {flt}""", list(fp)).fetchone()[0]
    tedarikci = [{"supplier_id": r["supplier_id"], "supplier_name": r["ad"] or TEDARIKCI_YOK,
                  **_satir({s: r[s] or 0 for s in SINIFLAR})} for r in ted]
    tedarikci.sort(key=lambda r: (-r["kalem"], str(r["supplier_name"])))
    aylar = [{"ay": r["ay"] or TARIH_YOK, **_satir({s: r[s] or 0 for s in SINIFLAR})} for r in ay]
    ozet = _satir({s: (tum[s] or 0) if tum else 0 for s in SINIFLAR})
    ozet["tedarikci"] = len(tedarikci)
    sozluk = tesis_svc.etiket_sozlugu(conn)
    kirilim_kurali = {}
    if sozluk:
        _kirilim_bagla(conn, sozluk, tedarikci, secim, govde, fp, "supplier_id")
        _kirilim_bagla(conn, sozluk, aylar, secim, govde, fp, "ay", TARIH_YOK)
        kirilim_kurali = {"tesis_kirilimi_kurali": "kalem ve sınıf sayıları toplanır (kalem kendi tesisine); yüzdeler kovanın "
                                                    "kendi paydasıyla, toplanmaz"}
    return {
        "ozet": ozet, "tedarikci": tedarikci, "aylik": aylar,
        "dayanak": {"kural": M.tam_teslim_kurali(conn) + " · açık kalem: hiç gelmediyse 'teslim edilmedi', kısmen "
                             "geldiyse 'teslim sürüyor' (tam/eksik sayılmaz) · durumu 'Kısmen' ama gelen miktarı boş "
                             "açık kalem 'kısmen (miktar yok)' — hiç gelmedi sayılmaz · tam teslim % = tam ÷ (tam + eksik + "
                             "fazla) · iptal kalem hariç",
                    "tanim_acik": M.TANIM_ACIK, "tolerans_metni": M.tolerans_metni(conn),
                    "tolerans_pct": round(tol * 100, 4), "iptal_kalem": iptal, "kalem": ozet["kalem"],
                    "ay_kurali": "ay = sipariş dönem tarihinin ayı (sipariş tarihi, yoksa onay tarihi)", **kirilim_kurali},
    }
