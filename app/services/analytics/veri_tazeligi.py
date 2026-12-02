"""Tur 80 (pano yanıtı madde 5): firma başına veri tazeliği. Firma seçilmediğinde genel veri tarihi en yeni firmayı gösterir ve
eski firmayı gizler; bu kırılım gizlemez.

`son_tarih` genel `veri_tarihi` ile AYNI kaynaktan (`ref_date_firma`): firma seçilince aynı sayı görünür. `dokum_en_eski` /
`dokum_en_yeni` o firmanın en son sipariş yüklemesindeki döküm aralığı (`import_runs.dokum_araliklari`); bu kolondan önceki yüklemede
aralık yoktur: `null` ve "dogrulanamadi", 0 ya da bugün YAZILMAZ. Satırlar en eskiden yeniye, tarihi bilinmeyen sonda.
Geri alınan yükleme atlanır (bir önceki geçerli olur); yedekten dönüş/sıfırlama öncesi kayıt doğrulanamaz. Tesis kısıtlı kullanıcıda
aralık firma genelinden geldiği için `null` + "dogrulanamadi": görmediği tesisin tarihi sızmaz.
"""
import json
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from app import database
from app.filters import po_filter
from app.services import tesis as tesis_svc
from app.services import veri_yonetimi as vy
from app.services.analytics import metrikler as M


def _gun(tarih: Optional[str], bugun: date) -> Optional[int]:
    try:
        return (bugun - date.fromisoformat(tarih[:10])).days if tarih else None
    except ValueError:
        return None


def son_dokum_araliklari(conn) -> Dict[int, Tuple[Optional[str], Optional[str]]]:
    """Firma kimliği → en son gerçek sipariş yüklemesindeki (en eski, en yeni). Kaydı olmayan firma sözlükte yoktur."""
    out: Dict[int, Tuple[Optional[str], Optional[str]]] = {}
    gecerlilik = vy.yukleme_gecerliligi(conn)
    for r in conn.execute("SELECT id, ts, dokum_araliklari FROM import_runs WHERE dry_run = 0 AND data_type = 'orders' "
                          "AND dokum_araliklari IS NOT NULL ORDER BY id DESC").fetchall():
        if not vy.yukleme_canli_mi(r[0], r[1], gecerlilik):
            continue
        try:
            satirlar = json.loads(r[2])
        except ValueError:
            continue
        for s in satirlar if isinstance(satirlar, list) else []:
            if isinstance(s, dict) and s.get("company_id") is not None:
                out.setdefault(s["company_id"], (s.get("en_eski"), s.get("en_yeni")))
    return out


def _tesis_satirlari(conn, flt: str, params: List, bugun: date) -> Dict[int, List[Dict[str, Any]]]:
    """Firma → tesis tazeliği. Kapı kapalıysa ya da kalem tesise atanmamışsa boş; atanmamış kalem hiçbir tesise girmez."""
    if not tesis_svc.boyut_acik(conn):
        return {}
    satirlar = conn.execute(
        f"SELECT po.company_id AS cid, t.id AS tid, MAX(po.donem_tarihi) AS son FROM order_items oi "
        f"JOIN purchase_orders po ON po.id = oi.order_id JOIN tesisler t ON t.id = oi.tesis_id "
        f"WHERE po.donem_tarihi IS NOT NULL {flt} GROUP BY po.company_id, t.id", list(params)).fetchall()
    etiket = tesis_svc.etiketler(conn, [r["tid"] for r in satirlar])
    out: Dict[int, List[Dict[str, Any]]] = {}
    for r in satirlar:
        son = r["son"][:10]
        out.setdefault(r["cid"], []).append({"tesis_id": r["tid"], "tesis": etiket.get(r["tid"]), "son_tarih": son,
                                             "gun": _gun(son, bugun)})
    for liste in out.values():
        liste.sort(key=lambda x: x["son_tarih"])
    return out


def firma_tazeligi(conn, company_id: Optional[int] = None) -> Dict[str, Any]:
    """`firmalar`, `en_eski_firma`, `en_eski_tesis`. Kapsam firma + yetki (yıl ve alan süzgeci yok: veri tarihiyle aynı kural)."""
    bugun = date.today()
    flt, params = po_filter(None, company_id, alanlar=())
    araliklar = {} if database.siparis_kisitli() else son_dokum_araliklari(conn)
    tesisler = _tesis_satirlari(conn, flt, params, bugun)
    firmalar: List[Dict[str, Any]] = []
    for c in conn.execute(f"SELECT DISTINCT c.id, c.name, c.code FROM purchase_orders po JOIN companies c ON c.id = po.company_id "
                          f"WHERE 1=1 {flt}", list(params)).fetchall():
        son = M.ref_date_firma(conn, c["id"])
        aralik = araliklar.get(c["id"])
        firmalar.append({"company_id": c["id"], "firma": (c["name"] or "").strip() or c["code"], "son_tarih": son, "gun": _gun(son, bugun),
                         "dokum_en_eski": aralik[0] if aralik else None, "dokum_en_yeni": aralik[1] if aralik else None,
                         "dokum_durumu": "kayitli" if aralik else "dogrulanamadi",
                         "tesisler": tesisler.get(c["id"], [])})
    firmalar.sort(key=lambda f: (f["son_tarih"] is None, f["son_tarih"] or "", f["firma"] or ""))
    en_eski = firmalar[0] if firmalar and firmalar[0]["son_tarih"] else None
    en_eski_tesis = None
    for f in firmalar:
        for t in f["tesisler"]:
            if en_eski_tesis is None or t["son_tarih"] < en_eski_tesis["son_tarih"]:
                en_eski_tesis = {**t, "firma": f["firma"]}
    return {"firmalar": firmalar, "en_eski_firma": en_eski, "en_eski_tesis": en_eski_tesis}
