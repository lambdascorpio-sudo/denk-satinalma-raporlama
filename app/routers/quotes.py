"""
Teklif karşılaştırma — aynı talep için gelen teklifleri yan yana koyar.

GRUP ANAHTARI: (firma, dahili talep no, ürün).
Gerekçe: Canias teklif dökümlerinde `rfq_no` çoğu kez boş, `internal_req_no`
dolu. Talep numaraları firmaya özgü (aynı no farklı firmada başka talep), bir talep birden
çok ürün içerir. "Ürün + dönem" gibi bir anahtar farklı taleplerin
tekliflerini karıştırırdı; talep no varken buna gerek yok. Talep no'su boş teklif gruba girmez, sayılır.

SİPARİŞ BAĞLANTISI: sipariş firması + KALEMİN talep no anahtarı (T37D: order_items.internal_req_key, yoksa
purchase_orders.internal_req_key — tasarruf.teklif_talep_anahtar_sql) + kalem ürünü. İçe aktarma, teklif
ürünlerini ayrı `products` satırı olarak açıyor (ürün KODU `name` alanında, `code` boş) — bu yüzden
ürün eşleşmesi `product_id` VEYA `sipariş ürün kodu = teklif ürün anahtarı` ile yapılır.

KAZANAN: bağlı siparişin tedarikçisi. Teklif tedarikçileri çoğunlukla VKN'siz ve farklı yazımla
kayıtlı (aynı firma iki ayrı `suppliers` satırı) — önce tedarikçi kimliği denenir, olmazsa sipariş
birim fiyatıyla (%1 tolerans, aynı para birimi) TEK bir tedarikçinin teklifi örtüşüyorsa o kazanan
sayılır; eşleşme yöntemi (`match`) yanıtta açıkça yazılır.

DÜRÜSTLÜK (kırmızı çizgi 1):
- Kur yok → farklı para birimindeki teklif karşılaştırmaya GİRMEZ (`mixed_currency`, hariç sayısı).
- Tek tedarikçili grup "rekabet yok": fark % ve fazla ödenen HESAPLANMAZ (0 değil, null).
- Fazla ödenen = max(0, kazanan teklif − rakiplerin en ucuzu) × sipariş miktarı (Tur 81-B, karar 2026-11-05). Rakip =
  kazanan/sipariş tedarikçisinden FARKLI tedarikçi (kimlik, yoksa VKN — tasarruf.rakip_teklifler): tedarikçinin kendi
  farklı fiyatlı teklifleri "pahalı teklif seçildi" demek değildir. "En ucuz" (`min_price`), yayılım ve medyan tüm
  tekliflerin gerçek verisidir, değişmez; kıyas fiyatı ayrı alanda (`rakip_en_ucuz`).
- Fazla ödenen yalnız şunlar sağlanınca hesaplanır: kazanan belli, karşılaştırılabilir rakip teklifi var (yoksa
  `no_competition`, 0 değil null), sipariş birim fiyatı kazanan teklifle %1 içinde örtüşüyor (fiyat birimi/ölçü birimi
  farkı yok), kazanan/rakip en ucuzu oranı 10× içinde (10× üstü fark gerçek rekabet değil, büyük olasılıkla fiyat birimi
  farkıdır). Aksi hâlde null + gerekçe kodu (`overpaid_status`), ve `basis` içinde sayılır.
- Para birimleri toplanmaz: toplamlar para birimi başına verilir.
"""
import statistics
from collections import defaultdict
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import etkin_yetki, get_current_user, kapsam_disi_durumu
from app.database import get_db, tesis_atanmamis_gizli
from app.services import tesis as tesis_svc
from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M
from app.services import tablo_filtre as TF
from app.services.analytics import nakliye as N
from app.filters import aktif_alanlar, alan_suzgec_ozeti, aralik_coz, kod_adi, po_filter, tesis_suzgec_sql
from app.services.arama import AZAMI_UZUNLUK as ARAMA_AZAMI, ayristir, metin_eslesir, satir_degerleri
from app.services.kimlik import kimlik_vkn, numara_anahtari
from app.services.analytics.tasarruf import (RAKIP_KURALI, _vkn_anahtari, ad_benzer_adlari, fiyat_ortusur, kalem_bag_notu,
                                             rakip_teklifler, teklif_talep_anahtar_sql,
                                             teklif_talep_no_sql)

router = APIRouter()

PRICE_MATCH_TOL = 0.01      # sipariş birim fiyatı ↔ teklif fiyatı örtüşme toleransı (%1)
SCALE_SUSPECT_RATIO = 10.0  # en yüksek / en düşük 10×'u aşar → olası fiyat birimi farkı (kıyas: icgoru._supheli)
_CURRENCY_ALIASES = {"TRY": "TL", "YTL": "TL"}

KEY_SEP = "_"

_SORT_KEYS = {
    "overpaid": lambda g: g["overpaid"],
    "spread_pct": lambda g: g["spread_pct"],
    "quote_count": lambda g: g["quote_count"],
    "supplier_count": lambda g: g["supplier_count"],
    "secilen_tedarikci": lambda g: g["secilen_tedarikci"],
    "teklif_verenler": lambda g: g["teklif_verenler"],
    "product_code": lambda g: g["product_code"],
    "last_quote_date": lambda g: g["last_quote_date"],
    "min_price": lambda g: g["min_price"],
}

OVERPAID_REASONS = {
    "computed": "Hesaplandı",
    "no_order": "Siparişe bağlantı yok",
    "evrak_disi": "Evrak dışı",          # 45-E2 B4: siparişi var ama yalnız kapsam dışı evrak tipinde (Ayarlar)
    "yetki_disi": "Siparişe döndü · yetki dışı",   # Tur 49-Z: siparişi var ama veri yetkisi (sütun kuralı) dışında
    "split_order": "Birden çok tedarikçiye bölünmüş sipariş",
    "winner_not_quoted": "Kazanan tedarikçinin teklifi bulunamadı",
    "winner_ambiguous": "Sipariş fiyatı birden çok teklifle örtüşüyor",
    "no_competition": "Rekabet yok (karşılaştırılabilir rakip teklifi yok)",
    "price_basis_mismatch": "Sipariş birim fiyatı teklifle örtüşmüyor (fiyat/ölçü birimi farkı)",
    "scale_suspect": "Kazanan ile rakip en ucuzu arasında 10× üstü fark (olası fiyat birimi farkı)",
    "no_quantity": "Sipariş miktarı yok",
    "no_comparable_quote": "Karşılaştırılabilir teklif yok",
}


def _cur(v) -> Optional[str]:
    if v is None or str(v).strip() == "":
        return None
    v = str(v).strip().upper()
    return _CURRENCY_ALIASES.get(v, v)


def make_key(company_id, req_key, product_id) -> str:
    """Grup anahtarı: firma + talep no ANAHTARI (saklı `internal_req_key`, T15A) + ürün."""
    return f"{company_id}{KEY_SEP}{req_key}{KEY_SEP}{product_id}"


def parse_key(key: str):
    """Ham talep no taşıyan eski bağlantı da (T15A öncesi) aynı gruba çözülür: anahtar tek kaynakla normalleşir."""
    try:
        company, rest = key.split(KEY_SEP, 1)
        req_no, product = rest.rsplit(KEY_SEP, 1)
        return int(company), numara_anahtari(req_no) or req_no, int(product)
    except (ValueError, AttributeError):
        raise HTTPException(400, "Geçersiz grup anahtarı")


def _quote_filter(company_id: Optional[int] = None, alias: str = "q"):
    """Firma filtresi — `app/filters.py` deseni: '?' parametreli, değer SQL'e gömülmez.
    Yıl filtresi grup düzeyinde uygulanır (grubun ilk teklif tarihi), grup içeriği bölünmesin diye."""
    sql, params = "", []
    if company_id:
        sql += f" AND {alias}.company_id = ?"
        params.append(company_id)
    return sql, params


def _load(conn, company_id=None, key=None, supplier_id=None):
    """Teklifleri ve bağlanabilecek sipariş kalemlerini okur. `supplier_id`: yalnız bu tedarikçinin teklif verdiği
    grupların TÜM teklifleri (grup kendi içinde değerlendirilir → sonuç tüm veriyle hesaplananla aynı; yalnız hız)."""
    fsql, fparams = _quote_filter(company_id)
    if key is not None:
        c_id, req_key, p_id = key
        fsql += " AND q.company_id = ? AND q.internal_req_key = ? AND q.product_id = ?"
        fparams += [c_id, req_key, p_id]
    if supplier_id is not None:
        fsql += (" AND EXISTS (SELECT 1 FROM quotes q2 WHERE q2.supplier_id = ? AND q2.company_id IS q.company_id"
                 " AND q2.internal_req_key IS q.internal_req_key AND q2.product_id IS q.product_id)")
        fparams.append(supplier_id)
    quotes = conn.execute(f"""
        SELECT q.id, q.company_id, c.code AS company_code, q.tesis_id, q.internal_req_no, q.internal_req_key, q.product_id,
               q.rfq_no,
               COALESCE(NULLIF(qp.code, ''), qp.name) AS product_key,
               qp.name AS quote_product_name, NULLIF(qp.code, '') AS quote_product_code,
               q.supplier_id, s.name AS supplier_name, NULLIF(TRIM(COALESCE(s.vkn, '')), '') AS supplier_vkn,
               q.price, q.quantity, q.unit,
               q.currency, q.exchange_rate, q.quote_date,
               q.yukleme_tipi, q.odeme_kosulu, q.teslim_gunu, q.gecerlilik_tarihi
        FROM quotes q
        LEFT JOIN companies c ON c.id = q.company_id
        LEFT JOIN products qp ON qp.id = q.product_id
        LEFT JOIN suppliers s ON s.id = q.supplier_id
        WHERE 1=1 {fsql}
        ORDER BY q.id
    """, fparams).fetchall()

    osql, oparams = "", []
    if company_id or key is not None:
        osql = " AND po.company_id = ?"
        oparams = [key[0] if key is not None else company_id]
    if supplier_id is not None:
        osql += (" AND EXISTS (SELECT 1 FROM quotes q2 WHERE q2.supplier_id = ? AND q2.company_id = po.company_id"
                 f" AND q2.internal_req_key = {teklif_talep_anahtar_sql()})")
        oparams.append(supplier_id)
    # T37D: talep no KALEMİN kendi değeri (yoksa siparişinki) — tek kaynak tasarruf.teklif_talep_*_sql
    lines = conn.execute(f"""
        SELECT oi.id AS item_id, po.id AS order_id, po.order_no, po.company_id, po.order_type,
               po.tesis_id, po.tesis_durumu,
               (SELECT c.code FROM companies c WHERE c.id = po.company_id) AS company_code,
               (SELECT c.name FROM companies c WHERE c.id = po.company_id) AS company_name,
               {teklif_talep_no_sql()} AS internal_req_no, {teklif_talep_anahtar_sql()} AS internal_req_key,
               po.supplier_id, s.name AS supplier_name, s.vkn AS supplier_vkn, {M.kalem_pb_sql()} AS currency, po.approval_date,
               po.donem_tarihi,
               oi.product_id, op.code AS product_code, op.name AS product_name,
               oi.unit_price, oi.quantity, oi.unit, oi.amount_excl_tax, {M.spend_sql("1.0")} AS kalem_kuru
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id
        LEFT JOIN products op ON op.id = oi.product_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE {teklif_talep_anahtar_sql()} IS NOT NULL {osql}
    """, oparams).fetchall()
    tip_adi = kod_adi(conn, "evrak_tipi")      # Tur 38: sipariş kimliğinde sözlük adı (kod alanı aynen kalır)
    return [dict(r) for r in quotes], [dict(r) | {"order_type_name": tip_adi(r["order_type"])} for r in lines]


def _group_quotes(quotes, basis):
    groups = {}
    for q in quotes:
        if not q["internal_req_key"]:          # T15A: grup SAKLI talep no anahtarıyla ("00123" = "123")
            basis["excluded_quotes"]["no_req_no"] += 1
            continue
        k = (q["company_id"], q["internal_req_key"], q["product_id"])
        groups.setdefault(k, []).append(q)
    return groups


def _index_lines(lines):
    by_pid, by_code = {}, {}
    for ln in lines:
        by_pid.setdefault((ln["company_id"], ln["internal_req_key"], ln["product_id"]), []).append(ln)
        if ln["product_code"]:
            by_code.setdefault((ln["company_id"], ln["internal_req_key"], ln["product_code"]), []).append(ln)
    return by_pid, by_code


def _close(a, b) -> bool:
    return fiyat_ortusur(a, b)


def gruba_cevir(valid, pb, kalem_kur, kurlar, kiyas_tarihi=None, siparisli=False) -> tuple:
    """Tur 91-B/91-D (karar 2026-11-25): grubun başka para birimli teklifi TL karşılığı üzerinden kıyas para birimine (`pb`)
    çevrilir — TEK kur kuralı M.teklif_cevir, kıyas tarihi `kiyas_tarihi` (bağlı siparişin tarihi; S1). `siparisli` (tek
    tedarikçili bağlı sipariş, teklif ↔ sipariş): sipariş tarafı kalemin kuru (`kalem_kur`; yoksa S2: kalemin para birimi
    için sipariş günü kuru — M.kalem_tl_kuru, Tasarruf ile aynı). Değilse (teklif ↔ teklif) kıyas para biriminin kuru
    M.kiyas_kuru (kıyas günü: grubun siparişi varsa onun tarihi, yoksa teklifin). → (teklifler: aynı PB aynen, çevrilen kopya
    [exchange_rate = kıyas para biriminin kuru: fazla ödenenin TL'si bununla], kuru bulunamayan aynen [başka para birimi,
    kıyas dışı]; kur yok sayısı). `kurlar` None ya da `pb` None: liste aynen (eski davranış)."""
    if pb is None or kurlar is None:
        return list(valid), 0
    out, kursuz = [], 0
    for q in valid:
        kk = kalem_kur
        if not siparisli and pb != M.YEREL_PB:     # teklif ↔ teklif: kıyas PB kuru (sipariş günü kuru → grubun teklif kuru)
            kk = M.kiyas_kuru(kurlar, pb, q, valid, kiyas_tarihi)
        x, d = M.teklif_cevir(q, pb, kk, kurlar, kiyas_tarihi)
        if d == "cevrildi":
            x = {**x, "exchange_rate": x["kalem_kuru"]}
        elif d in ("kur_yok", "kalem_kur_yok"):
            kursuz += 1
        out.append(x)
    return out, kursuz


def _evaluate(key, qs, by_pid, by_code, names_by_code, basis, birim_esleme=None, kurlar=None):
    c_id, req_key, p_id = key
    first = qs[0]
    # Tur 77: grup başlığı, sipariş başlığıyla aynı kural (hepsi aynı dolu → o; farklı ya da dolu + boş → karışık)
    q_tesis = [q["tesis_id"] for q in qs if q["tesis_id"] is not None]
    g_tesis, g_durum = tesis_svc.baslik_kurali(len(qs), len(q_tesis), len(set(q_tesis)), min(q_tesis, default=None))
    req_no = first["internal_req_no"]        # görüntü: grubun ilk teklifindeki ham yazım (grup anahtarı req_key)
    product_code = first["product_key"]

    # Kullanılabilir teklifler (tedarikçi + pozitif fiyat + para birimi)
    valid = []
    for q in qs:
        if q["supplier_id"] is None:
            basis["excluded_quotes"]["no_supplier"] += 1
        elif q["price"] is None or q["price"] <= 0:
            basis["excluded_quotes"]["no_price"] += 1
        elif _cur(q["currency"]) is None:
            basis["excluded_quotes"]["no_currency"] += 1
        else:
            valid.append(q)

    # Sipariş bağlantısı (ürün kimliği VEYA ürün kodu)
    seen, lines = set(), []
    for ln in by_pid.get(key, []) + by_code.get((c_id, req_key, product_code), []):
        if ln["item_id"] not in seen:
            seen.add(ln["item_id"]); lines.append(ln)
    order_suppliers = {ln["supplier_id"] for ln in lines}

    # Tur 91-B: kıyas para birimi — bağlı TEK tedarikçili siparişte siparişinki, değilse en çok tedarikçinin teklif verdiği;
    # başka para birimli teklif TL karşılığıyla buna çevrilir (kuru yoksa kıyas dışı kalır, ayrı sayılır)
    if lines and len(order_suppliers) == 1:
        hedef_pb, hedef_kur = _cur(lines[0]["currency"]), lines[0].get("kalem_kuru")
    else:
        sayim = {}
        for q in valid:
            sayim.setdefault(_cur(q["currency"]), set()).add(q["supplier_id"])
        hedef_pb = sorted(sayim, key=lambda cu: (-len(sayim[cu]), cu))[0] if sayim else None
        hedef_kur = None
    # S1 (KAPI 2026-11-25): kıyas tarihi = bağlı siparişin tarihi (donem_tarihi = sipariş, yoksa onay tarihi)
    kiyas_tarihi = max((ln.get("donem_tarihi") or ln.get("approval_date") or "" for ln in lines), default="") or None
    valid, kur_yok_teklif = gruba_cevir(valid, hedef_pb, hedef_kur, kurlar, kiyas_tarihi,
                                        bool(lines) and len(order_suppliers) == 1)
    cevrim = {q["id"]: q for q in valid if q.get("ham_pb")}
    # Sayaçlar yalnız çevrim/kur yok varsa (aynı para birimli veride yanıt birebir eski). Kuru bulunamayan teklif kendi para
    # biriminde kalır ve aşağıda `excluded_quotes.other_currency` içinde ZATEN sayılır: `kur_yok_teklif` onun ALT kırılımıdır
    # (excluded_quotes'a ayrı anahtar olarak girmez — aynı teklif iki hariç sayacında olmaz; used + Σ hariç = toplam).
    if kur_yok_teklif:
        basis["kur_yok_teklif"] = basis.get("kur_yok_teklif", 0) + kur_yok_teklif
    if cevrim:
        basis["tl_cevrili_teklif"] = basis.get("tl_cevrili_teklif", 0) + len(cevrim)
        basis["tl_cevrim_kurali"] = M.TANIM_TEKLIF_KURU

    winner = None
    winner_status = None
    hit_sids = set()
    # Tur 81-Z: kazanan kimlik/VKN ile bulunamasa da rakip kıyası (tasarruf.rakip_teklifler) sipariş fiyatı/miktarıyla yapılır
    birim_fiyat = siparis_miktar = siparis_cur = None
    if not lines:
        link_status = "no_order"
    elif len(order_suppliers) > 1:
        link_status = "split_order"
    else:
        link_status = "linked"
        w_sup = next(iter(order_suppliers))
        w_cur = _cur(lines[0]["currency"])
        qty = sum((ln["quantity"] or 0) for ln in lines)
        amt = sum((ln["unit_price"] or 0) * (ln["quantity"] or 0) for ln in lines)
        order_unit_price = (amt / qty) if qty else lines[0]["unit_price"]
        # Tur 81-Z: %1 kıyası tek kalemli talepte sipariş birim fiyatıyla (tasarruf kalemi ile aynı). Çok kalemli kol yalnız
        # kazanan bilinen yolda olası kazanan araması içindir (eski winner["order_unit_price"], ağırlıklı ortalama); kazanansız
        # kıyas çok kalemlide YAPILMAZ (ortalama fiyat kalem fiyatı değildir → sahte "en ucuz", null kalır)
        birim_fiyat = lines[0]["unit_price"] if len(lines) == 1 else order_unit_price
        siparis_miktar, siparis_cur = qty, w_cur
        same_cur = [q for q in valid if _cur(q["currency"]) == w_cur]
        by_sup = [q for q in same_cur if q["supplier_id"] == w_sup]
        w_vkn = _vkn_anahtari(lines[0].get("supplier_vkn"))
        by_vkn = [q for q in same_cur if w_vkn and _vkn_anahtari(q.get("supplier_vkn")) == w_vkn]
        # Tur 81: tasarruf hattıyla aynı kazanan tarafı (tasarruf.rakip_teklifler): kimlik → VKN → %1 fiyat → ad benzerliği
        benzer_adlar = ad_benzer_adlari(lines[0].get("supplier_name"), w_vkn, same_cur) if w_sup is not None else []
        match, wq = None, None
        if by_sup or by_vkn:
            match = "supplier" if by_sup else "vkn"
            wq = min(by_sup or by_vkn, key=lambda q: abs(q["price"] - (order_unit_price or 0)))
        else:
            hits = [q for q in same_cur if _close(order_unit_price, q["price"])]
            benzer = [q for q in same_cur if q["supplier_name"] in benzer_adlar]
            if len({q["supplier_id"] for q in hits}) == 1:
                match, wq = "price", hits[0]
            elif hits:
                winner_status = "winner_ambiguous"
                hit_sids = {q["supplier_id"] for q in hits}
            elif benzer:
                match = "ad_benzer"
                wq = min(benzer, key=lambda q: abs(q["price"] - (order_unit_price or 0)))
            else:
                winner_status = "winner_not_quoted"
        if wq is not None:
            winner = {
                "supplier_id": wq["supplier_id"],
                "supplier_name": wq["supplier_name"],
                "order_supplier_id": w_sup,
                "order_supplier_name": lines[0]["supplier_name"],
                "match": match,
                "currency": w_cur,
                "quote_price": wq["price"],
                "quote_rate": wq.get("exchange_rate"),    # RF: teklifin KENDİ kuru (T30A) — fazla ödenenin TL karşılığı
                "order_unit_price": round(order_unit_price, 6) if order_unit_price is not None else None,
                "ordered_qty": qty,
                "order_ids": sorted({ln["order_id"] for ln in lines}),
                "order_nos": sorted({ln["order_no"] for ln in lines}),
                # Sipariş kimliği = firma + tip + no (denetim siparis-kimlik B4/B5): kimlik sırasıyla, order_ids ile hizalı
                # Tur 38: + firma_adi / siparis_tipi_adi (Kod sözlüğü adı; yoksa kod) — ekranda dar yer adı gösterir
                "siparisler": [{"id": i, "order_no": n, "firma_kodu": f, "siparis_tipi": t, "firma_adi": fa,
                                "siparis_tipi_adi": ta, "tesis_id": ti, "tesis_durumu": td}
                               for i, n, f, t, fa, ta, ti, td in sorted(
                    {(ln["order_id"], ln["order_no"], ln["company_code"], ln["order_type"], ln["company_name"],
                      ln["order_type_name"], ln["tesis_id"], ln["tesis_durumu"]) for ln in lines}, key=lambda x: x[:4])],
            }

    # Karşılaştırma para birimi: kazananınki; yoksa en çok tedarikçinin teklif verdiği
    currencies = {}
    for q in valid:
        currencies.setdefault(_cur(q["currency"]), set()).add(q["supplier_id"])
    if winner:
        comp_cur = winner["currency"]
    elif currencies:
        comp_cur = sorted(currencies, key=lambda cu: (-len(currencies[cu]), cu))[0]
    else:
        comp_cur = None
    comparable = [q for q in valid if _cur(q["currency"]) == comp_cur]
    excluded_cur = len(valid) - len(comparable)
    basis["excluded_quotes"]["other_currency"] += excluded_cur
    basis["quotes_used"] += len(comparable)

    # Tedarikçi başına en iyi (en düşük) teklif — aynı tedarikçinin tekrar satırları rekabeti şişirmez
    best = {}
    for q in comparable:
        if q["supplier_id"] not in best or q["price"] < best[q["supplier_id"]]:
            best[q["supplier_id"]] = q["price"]
    prices = sorted(best.values())
    supplier_count = len(prices)
    competition = supplier_count >= 2
    min_p = prices[0] if prices else None
    max_p = prices[-1] if prices else None
    median_p = statistics.median(prices) if prices else None
    spread = round((max_p - min_p) / min_p * 100, 2) if competition else None
    scale_suspect = bool(competition and I._supheli(max_p, min_p))

    # Tur 81-B: kıyas fiyatı RAKİPLERDEN, tasarruf hattıyla aynı kazanan tarafı; kazanan belirlenemediyse kıyas fiyatı YOK (null).
    # Teklif YALNIZ kalem ve teklif birimi ikisi de bilinip uyuşmuyorsa rakipten çıkar; birim boşsa eski davranış sürer (rakip
    # kalır). min_price ve yayılım tüm tekliflerden, dokunulmaz.
    # Tur 81-Z: kazanan belirlenemediyse (belirsiz / teklif vermemiş) de aynı tek tanım: sipariş fiyatına %1 içindeki teklif
    # veren kazanan tarafı, kalanlar rakip (tasarruf.kazanan_rakipleri ile aynı: ad listesi yalnız ad benzeri kazananda).
    # Sipariş para birimi kıyas para birimi değilse kıyas yok (null). Kazanansız kıyas YALNIZ tek kalemli talepte.
    rakipler = []
    if winner or (link_status == "linked" and len(lines) == 1 and birim_fiyat is not None and siparis_cur == comp_cur):
        birimler = {b for b in (M.birim(ln.get("unit"), birim_esleme) for ln in lines) if b}
        rakipler = [q for q in rakip_teklifler(comparable, (w_sup,), (lines[0].get("supplier_vkn"),),
                                               benzer_adlar if winner else (), birim_fiyat)
                    if not M.birim(q["unit"], birim_esleme) or all(M.teklif_birimi_uyar(b, q["unit"], birim_esleme) for b in birimler)]
    rakip_min = min((q["price"] for q in rakipler), default=None)
    # Kazanan teklif vermemiş ama sipariş tedarikçisi dışında teklif veren var: tek teklifçi olsa da gerçek kıyas → rekabetli
    if winner is None and rakip_min is not None:
        competition = True
    # Yalnız ad benzerliğiyle bulunan kaydın teklifi "ödenen" değil, olasıdır: kıyas sipariş fiyatından (tasarruf ile aynı sayı)
    olasi = bool(winner and winner["match"] == "ad_benzer" and winner["order_unit_price"] is not None)
    secilen_fiyat = ((winner["order_unit_price"] if olasi else winner["quote_price"]) if winner
                     else birim_fiyat if rakipler else None)

    # Fazla ödenen
    overpaid = None
    if not comparable:
        status = "no_comparable_quote"
    elif link_status == "no_order":
        status = "no_order"
    elif link_status == "split_order":
        status = "split_order"
    elif winner is None and rakip_min is None:
        status = winner_status          # kazanan belirlenemedi, rakip de yok → veri yok (0 değil)
    elif rakip_min is None:
        status = "no_competition"
    elif winner and not olasi and not _close(winner["order_unit_price"], winner["quote_price"]):
        status = "price_basis_mismatch"
    elif I._supheli(secilen_fiyat, rakip_min):
        status = "scale_suspect"
    elif not siparis_miktar:
        status = "no_quantity"
    else:
        status = "computed"
        overpaid = round(max(0.0, secilen_fiyat - rakip_min) * siparis_miktar, 2)
    # "en ucuz seçildi" = rakiplerden pahalı değil; rakip yoksa kıyas yok (null)
    winner_is_cheapest = (secilen_fiyat <= rakip_min) if (secilen_fiyat is not None and rakip_min is not None
                                                          and (_cur(winner["currency"]) if winner else siparis_cur)
                                                          == comp_cur) else None
    # Veri girişi (Mesaj 29 §2.2): en ucuz seçilmediyse ticari şart notu + iki sayı — fiyat farkı (overpaid) ve BİLİNEN
    # toplam maliyet farkı (yalnız iki teklif de nakliye dahilse fiyat = toplam maliyet; değilse null + not)
    # rakip en ucuz fiyatı birden çok teklif paylaşırsa karşılaştırma teklifi belirgin: en YENİ tarihli, sonra en büyük kimlik
    en_ucuz_q = max((q for q in rakipler if q["price"] == rakip_min), key=lambda q: (q["quote_date"] or "", q["id"]),
                    default=None)
    secilen_q = (min((q for q in comparable if q["supplier_id"] == winner["supplier_id"]
                      and q["price"] == winner["quote_price"]), key=lambda q: q["id"], default=None)
                 if winner else None)
    ts_ucuz, ts_sec = N.ticari_sartlar(en_ucuz_q), N.ticari_sartlar(secilen_q)
    sart_notu = toplam_maliyet_farki = toplam_maliyet_notu = None
    if winner_is_cheapest is False:
        sart_notu = N.sart_farki(ts_ucuz, ts_sec)
        notlar = [n for n in (N.maliyet_notu((ts_ucuz or {}).get("yukleme_tipi")),
                              N.maliyet_notu((ts_sec or {}).get("yukleme_tipi"))) if n]
        if notlar:
            toplam_maliyet_notu = "toplam maliyet farkı bilinmiyor: " + "; ".join(dict.fromkeys(notlar))
        else:
            toplam_maliyet_farki = overpaid

    # Tedarikçi ayrıntısı — tedarikçi sonucunun (tedarikci_sonucu) girdisi; compute_comparisons(ayrinti=True) dışında atılır
    teklifci = {}
    for q in qs:
        if q["supplier_id"] is None:
            continue
        t = teklifci.setdefault(q["supplier_id"], {"satir": 0, "fiyat": {}, "tarih": None,
                                                    "ad": q["supplier_name"],
                                                    "vkn": kimlik_vkn(q.get("supplier_vkn"))})   # KPI H1
        t["satir"] += 1
        # Tur 41 B: tedarikçinin bu gruptaki teklif miktarı + birimi (satırlar farklıysa tedarikci_sonucu boş + neden)
        t.setdefault("miktarlar", set()).add((q["quantity"], M.birim(q["unit"], birim_esleme)))
        if q["quote_date"] and (t["tarih"] is None or q["quote_date"] > t["tarih"]):
            t["tarih"] = q["quote_date"]
    for q in valid:
        t = teklifci[q["supplier_id"]]
        f = t["fiyat"]
        cu = _cur(q["currency"])
        if cu not in f or q["price"] < f[cu]:
            f[cu] = q["price"]
            t.setdefault("fiyat_q", {})[cu] = q      # K2: çevrili fiyatın orijinali (ham_fiyat/ham_pb/kur notu)
    sirali = sorted(best)
    ayrinti = {"teklifci": teklifci, "en_iyi": best,
               # 10× grup şüphesi TEK kural (icgoru.suphe_siniflari): tedarikçi başına en iyi teklif, karşılaştırma para birimi
               "sinif": dict(zip(sirali, I.suphe_siniflari([best[s] for s in sirali]))),
               "order_suppliers": order_suppliers, "winner_status": winner_status, "hit_sids": hit_sids,
               "bag_kalemleri": lines, "cevrim": cevrim,
               "kazanan_q": secilen_q}     # K2: kazanan teklifin (çevrili olabilir) kaydı — orijinal fiyat/PB/kur notu   # Tur 79-B: teklif satırına bağlı sipariş (no + fiyat + tarih) bu kalemlerden

    # Tur 75-T (karar: "teklifi veren tedarikçiyi listeleyebiliyor muyuz"): grubun teklif verenleri (karşılaştırma para
    # biriminde en iyi fiyatı ucuzdan pahalıya; o para biriminde fiyatı olmayan sonda, ada göre) ve seçilen tedarikçi
    # (kazanan teklif; eşleşmediyse siparişin TEK tedarikçisi; bölünmüşse boş). Ayırıcı virgül: hücre metni olduğu gibi
    # aranınca da bulunur (arama virgülü "ve" sayar, her ad tedarikçi adında aranır — Tur 64-A görünen sütun kuralı).
    teklif_verenler = ", ".join(
        t["ad"] for t in sorted(teklifci.values(), key=lambda t: (t["fiyat"].get(comp_cur) is None,
                                                                 t["fiyat"].get(comp_cur) or 0, t["ad"] or ""))
        if t["ad"]) or None
    secilen_tedarikci = (winner["supplier_name"] if winner else
                         lines[0]["supplier_name"] if lines and len(order_suppliers) == 1 else None)
    dates = [q["quote_date"] for q in qs if q["quote_date"]]
    product_name = (first["quote_product_name"] if first["quote_product_code"]
                    else names_by_code.get(product_code) or first["quote_product_name"])
    return {
        "key": make_key(c_id, req_key, p_id),
        "company_id": c_id,
        "company_code": first["company_code"],
        "tesis_id": g_tesis, "tesis_durumu": g_durum,
        "internal_req_no": req_no,
        "product_id": p_id,
        "product_code": product_code,
        "product_name": product_name,
        "currency": comp_cur,
        "quote_count": len(comparable),
        "supplier_count": supplier_count,
        "teklif_verenler": teklif_verenler,
        "secilen_tedarikci": secilen_tedarikci,
        # Tur 75-T: gruba bağlı siparişler (kazanan teklif eşleşmese de) — çekmecedeki karşılaştırma bunlardan açılır
        "bagli_siparisler": [{"id": i, "order_no": n} for i, n in sorted({(ln["order_id"], ln["order_no"]) for ln in lines})],
        "competition": competition,
        "min_price": min_p,
        "rakip_en_ucuz": rakip_min,      # Tur 81-B: fazla ödenenin kıyas fiyatı (kazanan tarafının kendi teklifleri hariç)
        "median_price": median_p,
        "max_price": max_p,
        "spread_pct": spread,
        "scale_suspect": scale_suspect,
        "mixed_currency": len(currencies) > 1,
        "excluded_other_currency": excluded_cur,
        # Tur 91-B: TL karşılığıyla kıyas para birimine çevrilen teklif (ayrı sayaç) ve kuru bulunamadığı için dışarıda kalan
        "tl_cevrili_teklif": sum(1 for q in comparable if q.get("ham_pb")), "kur_yok_teklif": kur_yok_teklif,
        "excluded_invalid": len(qs) - len(valid),
        "first_quote_date": min(dates) if dates else None,
        "last_quote_date": max(dates) if dates else None,
        "link_status": link_status,
        "winner": winner,
        "winner_is_cheapest": winner_is_cheapest,
        "overpaid": overpaid,
        "overpaid_status": status,
        "ticari_sartlar": {"en_ucuz": ts_ucuz, "secilen": ts_sec},
        "sart_farki": sart_notu,
        "fiyat_farki": overpaid if winner_is_cheapest is False else None,
        "toplam_maliyet_farki": toplam_maliyet_farki,
        "toplam_maliyet_notu": toplam_maliyet_notu,
        "_ayrinti": ayrinti,
    }


def _new_basis():
    return {
        "quotes_total": 0,
        "quotes_used": 0,
        "excluded_quotes": {"no_req_no": 0, "no_supplier": 0, "no_price": 0,
                            "no_currency": 0, "other_currency": 0},
        "groups": 0,
        "groups_no_competition": 0,
        "groups_mixed_currency": 0,
        "groups_linked_to_order": 0,
        "groups_overpaid_computed": 0,
        "overpaid_not_computed": {},
        "rules": {
            "group_key": "firma + dahili talep no + ürün",
            "price_per_supplier": "tedarikçinin gruptaki en düşük teklifi",
            "overpaid": f"fazla ödenen = max(0, kazanan teklif − rakiplerin en düşük teklifi) × sipariş miktarı; {RAKIP_KURALI}",
            "currency": "kur yok — yalnız karşılaştırma para biriminde teklifler",
            "price_match_tolerance": PRICE_MATCH_TOL,
            "scale_suspect_ratio": SCALE_SUSPECT_RATIO,
            "year_filter": "grubun ilk teklif tarihinin yılı",
            "field_filter": ALAN_KURALI,
        },
    }


# Alan süzgeci (Tur 5 E2a — D açığı): süzgeç SİPARİŞ seçer (app/filters.py). Teklif grubu, aynı firma + dahili talep
# no'lu ve süzgece uyan bir siparişe bağlıysa listeye girer; siparişe bağlanmayan grup süzgeç aktifken düşer (sayılır).
# Tur 77 (KAPI): tesis süzgeci istisna, teklifin kendi tesisine bakar (`_tesis_uyan_teklifler`).
ALAN_KURALI = ("alan süzgeci seçiliyse grup, süzgece uyan bir siparişe (aynı firma + dahili talep no) bağlıysa girer; "
               "siparişe bağlanmayan grup düşer; tesis süzgeci siparişe değil teklif grubunun kendi tesisine bakar "
               "(grupta o tesisten en az bir teklif satırı), siparişe bağlanmamış teklif de kendi tesisiyle gelir")


def _suzgece_uyan_talepler(conn, company_id, alanlar):
    """Alan süzgecine uyan siparişlerin (firma, talep no ANAHTARI) kümesi; süzgeç yoksa None (süzgeç uygulanmaz)."""
    if not alanlar:
        return None
    flt, fp = po_filter(None, company_id, alanlar=alanlar)
    return {(r[0], r[1]) for r in conn.execute(
        f"SELECT DISTINCT po.company_id, {teklif_talep_anahtar_sql()} FROM purchase_orders po "
        f"JOIN order_items oi ON oi.order_id = po.id "
        f"WHERE {teklif_talep_anahtar_sql()} IS NOT NULL {flt}", fp)}   # T37D: kalem düzeyi talep no
    # T37I ölçümü: INNER JOIN doğru — grup bağı (link_status) sipariş KALEMİNDEN kurulur (_index_lines); kalemsiz
    # siparişin grubu zaten no_order, ALAN_KURALI gereği süzgeçte düşer (test_t37d::test_kalemsiz_siparis_…)


def _tesis_uyan_teklifler(conn, alanlar):
    """Tur 77 (KAPI): tesis süzgecine kendi `tesis_id`siyle uyan teklif satırlarının kimlikleri; tesis süzgeci yoksa None.
    Koşul `filters.tesis_suzgec_sql` (/capabilities teklif tabanıyla aynı kural); `quotes` yetki görünümünden okunur."""
    tesis = tuple(s for s in alanlar if s.alan == "tesis")
    if not tesis:
        return None
    sql, prm = tesis_suzgec_sql(tesis, "q")
    return {r[0] for r in conn.execute(f"SELECT q.id FROM quotes q WHERE 1=1 {sql}", prm)}


def _yetki_disi_baglar(conn, company_id=None):
    """Tur 49-Z: kural dışı (gölge görünümde olmayan) sipariş kalemlerinin bağ anahtarları — (firma, talep anahtarı, ürün
    kimliği) ve (firma, talep anahtarı, ürün kodu) kümeleri. Ana tablodan, YALNIZ kullanıcının yetkili firmalarında;
    sipariş no/tutar/tedarikçi/tip okunmaz. Sütun kuralı yokken gölge = ana tablo → boş."""
    from app.database import aktif_tesis, siparis_kisitli
    if not siparis_kisitli():          # Tur 53-P6: "yalnız kendi" kapsamında da gölge ≠ ana tablo
        return set(), set()
    from app.routers.talepler import yetki_disi_firma_kosulu
    a = teklif_talep_anahtar_sql()
    ek, prm = "", []
    if company_id:
        ek, prm = " AND po.company_id = ?", [company_id]
    # Tur 77 (talepler emsali): tesis kısıtında sipariş başlığı görünürken karışık siparişin bağlı kalemi gizli olabilir
    gizli_kosul = ("oi.id NOT IN (SELECT id FROM order_items)" if aktif_tesis() is not None
                   else "po.id NOT IN (SELECT id FROM purchase_orders)")
    pid, code = set(), set()
    for r in conn.execute(f"""
            SELECT DISTINCT po.company_id, {a} AS k, oi.product_id, NULLIF(p.code, '') AS code
            FROM main.purchase_orders po JOIN main.order_items oi ON oi.order_id = po.id
            LEFT JOIN main.products p ON p.id = oi.product_id
            WHERE {a} IS NOT NULL AND {yetki_disi_firma_kosulu("po.company_id")}
              AND {gizli_kosul}{ek}""", prm):
        pid.add((r[0], r[1], r[2]))
        if r[3]:
            code.add((r[0], r[1], r[3]))
    return pid, code


def compute_comparisons(conn, year: Optional[int] = None, company_id: Optional[int] = None,
                        search: Optional[str] = None, key=None, alanlar=None, supplier_id: Optional[int] = None,
                        ayrinti: bool = False):
    """Tüm karşılaştırma gruplarını ve dayanağı hesaplar. Liste, özet, Excel, tedarikçi teklifleri, içgörü
    `teklif_kazanim` ve Portföy kazanımı AYNI fonksiyonu kullanır (tek kazanan tanımı, Tur 7 KAPI kararı).
    `alanlar`: alan süzgeci (verilmezse isteğinki; tek grup ayrıntısında — `key` — uygulanmaz).
    `supplier_id`: yalnız bu tedarikçinin teklif verdiği gruplar (grup sonucu değişmez). `ayrinti`: grupta tedarikçi
    ayrıntısı (`_ayrinti`) kalır — tedarikci_sonucu / kazanim_tablosu girdisi; API yanıtına konmaz.
    T17D hız: arama / tek grup / açık alan süzgeci / tedarikçi verilmeyen TAM hesap önbellekli (Tedarikçiler, Teklifler,
    Bulgular aynı hesabı istek başına yapıyordu); anahtar veri sürümü + yetki + süzgeç (alan süzgeci dahil) + ayrinti."""
    if search is None and key is None and alanlar is None and supplier_id is None:
        from app.services.analytics import icgoru as I

        def kopya(v):
            m = {}
            return tuple(I.hizli_kopya(x, m) for x in v)
        return I.onbellekli("karsilastirma", I.suzgec_anahtari(year, company_id, bool(ayrinti)),
                            lambda: _karsilastirmalar(conn, year, company_id, None, None, None, None, ayrinti),
                            kopya=kopya)
    return _karsilastirmalar(conn, year, company_id, search, key, alanlar, supplier_id, ayrinti)


def _karsilastirmalar(conn, year, company_id, search, key, alanlar, supplier_id, ayrinti):
    if alanlar is None:
        alanlar = () if key is not None else aktif_alanlar()
    siparis_alanlari = tuple(s for s in alanlar if s.alan != "tesis")
    uyan = _suzgece_uyan_talepler(conn, company_id, siparis_alanlari)
    tesis_uyan = _tesis_uyan_teklifler(conn, alanlar)
    quotes, lines = _load(conn, company_id, key, supplier_id)
    # Tur 45-E: teklif analizi yalnız Ayarlar'daki evrak tiplerinin siparişleriyle — kapsam dışı sipariş kalemi kazanan /
    # fazla ödenen bağına girmez; YALNIZ kapsam dışı siparişe bağlı grup düşer ve sayılır (siparişsiz grup sayılmaz)
    from app.services.analytics import tasarruf as T
    evrak = T.teklif_evrak_tipleri(conn)
    ic = [ln for ln in lines if T.teklif_evrak_icinde(evrak, ln["order_type"])]
    evrak_disi_kalem = len(lines) - len(ic)
    evrak_disi_talep = ({(ln["company_id"], ln["internal_req_key"]) for ln in lines}
                        - {(ln["company_id"], ln["internal_req_key"]) for ln in ic})
    disi_pid, disi_code = _index_lines([ln for ln in lines if not T.teklif_evrak_icinde(evrak, ln["order_type"])])
    lines = ic
    by_pid, by_code = _index_lines(lines)
    names_by_code = {ln["product_code"]: ln["product_name"] for ln in lines if ln["product_code"]}
    names_by_code.update({r["code"]: r["name"] for r in conn.execute(
        "SELECT code, name FROM products WHERE code IS NOT NULL AND code != ''")})

    # Grup seçimi (yıl + arama) teklif sayımından ÖNCE — dayanak yalnız filtredeki grupları sayar
    tmp_basis = _new_basis()
    raw_groups = _group_quotes(quotes, tmp_basis)
    terimler = ayristir(search) if (search or "").strip() else []      # Tur 33-A: katlamalı + virgüllü çoklu terim
    selected = {}
    dusen = evrak_dusen = evrak_dusen_teklif = 0
    for k, qs in raw_groups.items():
        if year:
            dates = [q["quote_date"] for q in qs if q["quote_date"]]
            if not dates or min(dates)[:4] != str(year):
                continue
        if terimler:
            hay = [x for q in qs for x in
                   (q["product_key"], q["quote_product_name"], q["supplier_name"], q["internal_req_no"],
                    q["rfq_no"])]      # Tur 35-B: teklif (RFQ) no da aranır
            hay.append(names_by_code.get(qs[0]["product_key"]))
            hay += [x for q in qs for x in satir_degerleri(q)]   # Tur 64-A: fiyat/tarih/para birimi… (görünen her sütun)
            hay += [len(qs), len({q.get("supplier_id") for q in qs})]   # teklif / tedarikçi sayısı sütunları
            if not metin_eslesir(terimler, *hay):
                continue
        if ((uyan is not None and (k[0], k[1]) not in uyan)
                or (tesis_uyan is not None and not any(q["id"] in tesis_uyan for q in qs))):
            dusen += 1          # yıl/arama kapsamında olup alan süzgecine uymayan grup
            continue
        if (k[0], k[1]) in evrak_disi_talep:
            evrak_dusen += 1    # Tur 45-E: yalnız kapsam dışı evrak tipindeki siparişe bağlı grup
            evrak_dusen_teklif += len(qs)
            continue
        selected[k] = qs

    basis = _new_basis()
    # T37D notu; T37I: kapsam = grupların bağlandığı sipariş kapsamı (firma süzgeci + yetki + alan süzgeci —
    # _suzgece_uyan_talepler ile aynı). Yıl burada TEKLİF tarihinin yılıdır, sipariş dönemine çevrilemez → nota girmez.
    basis["kalem_bagi"] = kalem_bag_notu(conn, *po_filter(None, company_id, alanlar=siparis_alanlari))
    basis["alan_suzgeci"] = {"uygulandi": uyan is not None or tesis_uyan is not None, "suzgec": alan_suzgec_ozeti(alanlar),
                             "dusen_grup": dusen, "kural": ALAN_KURALI}
    ek = T.teklif_evrak_ozeti(evrak, evrak_disi_kalem, len(lines))
    if ek is not None:
        ek["dusen_grup"] = evrak_dusen
        ek["dusen_teklif"] = evrak_dusen_teklif      # Tur 79: grubu düşen teklif SATIRI; özet toplamı ile ham sayı arasındaki fark sessiz kalmaz
        basis["rules"]["evrak_tipi"] = ek["kural"]
    basis["evrak_kapsami"] = ek
    # Tur 79: talepsiz teklif gruba girmez, evrak düşmesi onu değiştirmez: `no_req_no` düşme varken de taşınır; süzgeçli dayanak
    # (yıl/arama/alan) yalnız gruplara giren teklifi sayar. `quotes_total` düşen grupları dışarıda bırakır.
    suzgecsiz = not year and not terimler and uyan is None and tesis_uyan is None
    if suzgecsiz:
        basis["excluded_quotes"]["no_req_no"] = tmp_basis["excluded_quotes"]["no_req_no"]
    if suzgecsiz and not evrak_dusen:
        basis["quotes_total"] = len(quotes)
    else:
        basis["quotes_total"] = sum(len(v) for v in selected.values())
    es = M.birim_eslemesi(conn)             # Tur 42: TEK birim kuralı (eş birimler kanonik birime)
    kurlar = M.teklif_kurlari(conn) if selected else None      # Tur 91-B: TEK kur kuralı (istek başına bir kez)
    groups = [_evaluate(k, qs, by_pid, by_code, names_by_code, basis, es, kurlar) for k, qs in selected.items()]
    evrak_disi_grup = 0
    for k, g in zip(selected, groups):
        # 45-E2 B4: kalem düzeyinde yalnız kapsam dışı siparişe bağlı grup "siparişe bağlanamadı" DEĞİL — ayrı durum
        if g["link_status"] == "no_order" and (k in disi_pid or (k[0], k[1], g["product_code"]) in disi_code):
            g["link_status"] = "evrak_disi"
            if g["overpaid_status"] == "no_order":
                g["overpaid_status"] = "evrak_disi"
            evrak_disi_grup += 1
    if ek is not None:
        ek["evrak_disi_grup"] = evrak_disi_grup
    basis["groups_evrak_disi"] = evrak_disi_grup
    # Tur 49-Z (KAPI kararı b): görünen siparişe bağlanmayan grup, kural dışı (gölgede görünmeyen) bir siparişe bağlıysa
    # "siparişe bağlantı yok" DEĞİL — "siparişe döndü · yetki dışı" (VAR/YOK; no/tutar/tedarikçi/tip dönmez)
    yetki_disi_grup = 0
    if any(g["link_status"] == "no_order" for g in groups):
        gizli_pid, gizli_code = _yetki_disi_baglar(conn, key[0] if key is not None else company_id)
        for k, g in zip(selected, groups):
            if g["link_status"] == "no_order" and (k in gizli_pid or (k[0], k[1], g["product_code"]) in gizli_code):
                g["link_status"] = "yetki_disi"
                if g["overpaid_status"] == "no_order":
                    g["overpaid_status"] = "yetki_disi"
                yetki_disi_grup += 1
    basis["groups_yetki_disi"] = yetki_disi_grup

    for g in groups:
        basis["groups"] += 1
        basis["groups_no_competition"] += (not g["competition"])
        basis["groups_mixed_currency"] += g["mixed_currency"]
        basis["groups_linked_to_order"] += g["link_status"] == "linked"
        if g["overpaid_status"] == "computed":
            basis["groups_overpaid_computed"] += 1
        else:
            r = g["overpaid_status"]
            basis["overpaid_not_computed"][r] = basis["overpaid_not_computed"].get(r, 0) + 1
    for k, g in zip(selected, groups):      # Tur 79-B: kaybeden teklif sayısı TEK kuraldan (teklif_durumu); karar yoksa 0
        g["kaybeden_sayisi"] = sum(1 for q in selected[k] if teklif_durumu(g, q)[0] == "kaybetti")
        if not ayrinti:
            g.pop("_ayrinti", None)
        elif key is None:       # sipariş ayrıntısı yalnız tek grup ucunda gerekir; önbellek kopyası şişmesin
            g["_ayrinti"].pop("bag_kalemleri", None)
    tesis_svc.satir_etiketle(conn, groups)
    tesis_svc.satir_etiketle(conn, [s for g in groups for s in ((g.get("winner") or {}).get("siparisler") or [])])
    return groups, basis


# ─── Tedarikçi sonucu — TEK KAZANAN TANIMI (Tur 7 KAPI kararı) ─────────────────────────────────────────────────
# Grup (firma + talep no + ürün) compute_comparisons'tan; grupta teklif veren HER tedarikçi için tek sonuç. Tedarikçi
# teklif listesi, içgörü `teklif_kazanim` ve Portföy kazanımı YALNIZ bunu kullanır (kopya tanım yok).
SONUC_TURLERI = ("kazandi", "elendi", "bolundu", "baglanamadi", "belirsiz")
SONUC_ADLARI = {"kazandi": "Kazandı", "elendi": "Elendi", "bolundu": "Bölündü",
                "baglanamadi": "Siparişe bağlanamadı", "belirsiz": "Belirsiz"}
ORAN_PAYDASI = ("kazandi", "elendi", "bolundu")
BILINMEYEN = ("belirsiz", "baglanamadi")
SONUC_NEDENLERI = {
    "supplier": "sipariş bu tedarikçiye verildi (tedarikçi kimliği)",
    "vkn": "sipariş bu tedarikçinin aynı VKN'li kaydına verildi",
    "ad_benzer": "siparişin tedarikçisinin adı bu teklif verene benziyor (olası kazanan)",
    "price": "sipariş birim fiyatı yalnız bu tedarikçinin teklifiyle örtüşüyor (%1; kimlik fiyatla)",
    "winner_other": "sipariş başka bir tedarikçiye verildi",
    "ambiguous_other": "sipariş fiyatı birden çok teklifle örtüşüyor, bu tedarikçininkiyle örtüşmüyor",
    "split_order": "sipariş birden çok tedarikçiye bölündü, bu tedarikçi de aldı",
    "no_order": "aynı firma + talep no + ürünle sipariş yok",
    "evrak_disi": "sipariş yalnız kapsam dışı evrak tipinde — teklif analizi yalnız Ayarlar'daki evrak tiplerinde",
    "yetki_disi": "siparişe döndü ama sipariş veri yetkinizin dışında — sonuç gösterilmez",
    "split_not_in_order": "bölünmüş sipariş; bu tedarikçi sipariş tedarikçileri arasında kimlikle bulunamadı",
    "winner_ambiguous": "sipariş fiyatı bu tedarikçi dahil birden çok teklifle örtüşüyor",
    "winner_not_quoted": "siparişin tedarikçisi teklif verenler arasında kimlikle ya da fiyatla bulunamadı",
    "order_supplier_other_quote": "sipariş bu tedarikçi kaydına verildi ama kazanan teklif başka kayıtta (fiyatla)",
}
ORAN_KURALI = ("kazanma oranı = Kazandı ÷ (Kazandı + Elendi + Bölündü) · Belirsiz ve Siparişe bağlanamadı sonucu "
               "bilinmeyen gruptur: paydaya girmez, ayrı sayılır (KAPI Mesaj 9 kararı 1)")
SONUC_KURALI = ("grup = firma + dahili talep no + ürün (teklif karşılaştırmasıyla aynı) · kazanan = bağlı siparişin "
                "tedarikçisi; kimlikle bulunamazsa sipariş birim fiyatıyla %1 içinde örtüşen TEK tedarikçi · Elendi: "
                "sipariş başka tedarikçiye verildi — neden bilinmiyor (teklif durumu sütunu yok)")
FARK_KURALI = ("fark % = bu tedarikçinin gruptaki en düşük teklifi ÷ kazanan teklif − 1 · yalnız aynı para biriminde; "
               "10× şüpheli/belirsiz teklifte hesaplanmaz (icgoru.suphe_siniflari) · fark nedeni DEĞİLDİR")
ELENME_NEDENI = {"neden": "bilinmiyor", "durum": "kilitli", "anahtar": "teklif_durumu",
                 "sutun": "Teklif durumu / red nedeni",
                 "not": "ERP teklifin neden seçilmediğini tutmuyor; fiyat farkı neden olarak yazılmaz"}


def _sonuc(g, sid):
    """(sonuç, neden kodu) — tedarikçinin gruptaki sonucu. TEK TANIM."""
    a = g["_ayrinti"]
    if g["link_status"] == "no_order":
        return "baglanamadi", "no_order"
    if g["link_status"] == "evrak_disi":          # 45-E2 B4: siparişi kapsam dışı evrak tipinde — sonuç bilinmez
        return "belirsiz", "evrak_disi"
    if g["link_status"] == "yetki_disi":          # Tur 49-Z: siparişi veri yetkisi dışında — sonuç gösterilmez
        return "belirsiz", "yetki_disi"
    if g["link_status"] == "split_order":
        return ("bolundu", "split_order") if sid in a["order_suppliers"] else ("belirsiz", "split_not_in_order")
    w = g["winner"]
    if w is not None:
        if sid == w["supplier_id"]:
            return "kazandi", w["match"]
        if sid == w["order_supplier_id"]:
            return "belirsiz", "order_supplier_other_quote"
        return "elendi", "winner_other"
    if a["winner_status"] == "winner_ambiguous":
        return ("belirsiz", "winner_ambiguous") if sid in a["hit_sids"] else ("elendi", "ambiguous_other")
    return "belirsiz", "winner_not_quoted"


# Tur 79-B: TEKLİF SATIRI durumu — kazanan kuralı `_sonuc` (Q:239-247 sonucu); yeni kural yok. Hesaplanamayan "Karar yok",
# kaybetti sayılmaz: grup yok (talep nosuz / kapsam dışı evrak), kullanılamaz satır (fiyat, para birimi), belirsiz, bölünmüş.
TEKLIF_DURUMLARI = {"kazandi": "Kazandı", "kaybetti": "Kaybetti", "karar_yok": "Karar yok"}


def teklif_durumu(g, q):
    """(durum kodu, neden metni) — `g`: `_ayrinti` taşıyan grup ya da None; `q`: teklif satırı."""
    sid = q["supplier_id"]
    if g is None or sid is None or q["price"] is None or q["price"] <= 0 or _cur(q["currency"]) is None:
        return "karar_yok", None if g is None else "teklif satırı karşılaştırılamaz (tedarikçi, fiyat ya da para birimi yok)"
    sonuc, neden = _sonuc(g, sid)
    if sonuc == "kazandi":
        if _cur(q["currency"]) == g["winner"]["currency"]:
            return "kazandi", SONUC_NEDENLERI[neden]
        return "karar_yok", "kazanan tedarikçinin başka para birimindeki teklifi"
    return ("kaybetti" if sonuc == "elendi" else "karar_yok"), SONUC_NEDENLERI[neden]


def en_dusuge_fark(g, q):
    """(fark %, neden kodu) — satır fiyatı ÷ gruptaki en düşük temiz teklif − 1; tek tedarikçili grupta, başka para biriminde
    ve 10× şüpheli fiyatta hesaplanmaz (0 değil, null)."""
    if g is None:
        return None, "grup_yok"
    if q["price"] is None or q["price"] <= 0 or q["supplier_id"] is None:
        return None, "gecerli_teklif_yok"
    if not g["competition"]:
        return None, "rekabet_yok"
    if _cur(q["currency"]) != g["currency"]:
        return None, "para_birimi_farkli"
    a = g["_ayrinti"]
    temiz = [p for s, p in a["en_iyi"].items() if a["sinif"].get(s) == "temiz"]
    if a["sinif"].get(q["supplier_id"]) != "temiz" or not temiz or I._supheli(q["price"], min(temiz)):
        return None, "suphe_10x"
    return round((q["price"] / min(temiz) - 1) * 100, 2), None


def kazanana_fark(g, q):
    """Satır fiyatı ÷ kazanan teklif − 1. Kazanan yoksa, başka para biriminde ya da 10× şüpheli fiyatta null."""
    w = g["winner"]
    if w is None or q["price"] is None or q["price"] <= 0 or _cur(q["currency"]) != w["currency"]:
        return None
    if not w["quote_price"] or I._supheli(max(q["price"], w["quote_price"]), min(q["price"], w["quote_price"])):
        return None
    return round((q["price"] / w["quote_price"] - 1) * 100, 2)


def satir_siparisleri(g, q) -> list:
    """Teklif satırının bağlı siparişleri (no + ağırlıklı birim fiyat + tarih): kazanan satırda grubun, diğerinde yalnız bu
    tedarikçiye verilmiş kalemler (bölünmüş sipariş). Görünen kalemlerden: yetki dışı sipariş bu listeye girmez."""
    a, w = g["_ayrinti"], g["winner"]
    durum = teklif_durumu(g, q)[0]
    out = {}
    for ln in a["bag_kalemleri"]:
        if not (durum == "kazandi" or (ln["supplier_id"] == q["supplier_id"] and w is None)):
            continue
        s = out.setdefault(ln["order_id"], {"id": ln["order_id"], "order_no": ln["order_no"], "para_birimi": _cur(ln["currency"]),
                                            "tarih": ln["approval_date"], "_m": 0.0, "_t": 0.0, "_ilk": ln["unit_price"]})
        s["_m"] += ln["quantity"] or 0
        s["_t"] += (ln["unit_price"] or 0) * (ln["quantity"] or 0)
    for s in out.values():
        m, t, ilk = s.pop("_m"), s.pop("_t"), s.pop("_ilk")
        s["birim_fiyat"] = round(t / m, 6) if m else ilk
    return sorted(out.values(), key=lambda s: (s["tarih"] or "", s["id"]), reverse=True)


TEKLIF_LISTE_KURALI = ("satır = tek teklif; tedarikçinin tüm teklifleri (talep nosuz ve kapsam dışı evrak dahil) · durum: "
                       "kazanan kuralı teklif karşılaştırmasıyla aynı · hesaplanamayan = Karar yok, kaybetti sayılmaz · "
                       "yıl teklif tarihine uygulanır; tarihsiz teklif yıl seçiliyken dışarıda kalır ve sayılır")


def tedarikci_teklif_kalemleri(conn, supplier_id: int, year: Optional[int] = None, company_id: Optional[int] = None):
    """Tur 79-B: tedarikçinin TEKLİF SATIRLARI, tarih yeni→eski + özet + dayanak. `quotes` yetki görünümünden okunur."""
    alanlar = aktif_alanlar()
    gruplar = {g["key"]: g for g in compute_comparisons(conn, None, company_id, supplier_id=supplier_id, ayrinti=True,
                                                        alanlar=())[0]}
    fsql, fp = _quote_filter(company_id)
    satirlar = conn.execute(f"""
        SELECT q.id, q.company_id, c.code AS company_code, q.tesis_id, q.internal_req_no, q.internal_req_key, q.product_id,
               COALESCE(NULLIF(qp.code, ''), qp.name) AS product_key, qp.name AS quote_product_name,
               q.supplier_id, q.rfq_no, q.price, q.quantity, q.unit, q.currency, q.quote_date
        FROM quotes q
        LEFT JOIN companies c ON c.id = q.company_id
        LEFT JOIN products qp ON qp.id = q.product_id
        WHERE q.supplier_id = ? {fsql}
        ORDER BY q.quote_date IS NULL, q.quote_date DESC, q.id DESC
    """, [supplier_id, *fp]).fetchall()
    uyan = _suzgece_uyan_talepler(conn, company_id, tuple(s for s in alanlar if s.alan != "tesis"))
    tesis_uyan = _tesis_uyan_teklifler(conn, alanlar)
    tesis_adi = tesis_svc.etiket_sozlugu(conn)     # kapı kapalıyken boş: alan boş döner
    rows, tarihsiz, suzgec_dusen = [], 0, 0
    for r in satirlar:
        q = dict(r)
        if year and not q["quote_date"]:
            tarihsiz += 1
            continue
        if year and q["quote_date"][:4] != str(year):
            continue
        if (tesis_uyan is not None and q["id"] not in tesis_uyan) or (
                uyan is not None and (q["company_id"], q["internal_req_key"]) not in uyan):
            suzgec_dusen += 1
            continue
        talepli = bool(q["internal_req_key"])
        key = make_key(q["company_id"], q["internal_req_key"], q["product_id"]) if talepli else None
        g = gruplar.get(key)
        qc = (((g or {}).get("_ayrinti") or {}).get("cevrim") or {}).get(q["id"], q)   # Tur 91-B: TL karşılığıyla çevrili
        durum, neden = teklif_durumu(g, qc)
        fark, fark_neden = en_dusuge_fark(g, qc)
        rows.append({
            "id": q["id"], "tarih": q["quote_date"], "company_code": q["company_code"],
            "tesis_id": q["tesis_id"], "tesis": tesis_adi.get(q["tesis_id"]),
            "product_id": q["product_id"], "product_code": q["product_key"],
            "product_name": (g or {}).get("product_name") or q["quote_product_name"],
            "internal_req_no": q["internal_req_no"], "rfq_no": q["rfq_no"], "miktar": q["quantity"], "birim": q["unit"],
            "fiyat": q["price"], "para_birimi": q["currency"], "durum": durum, "durum_adi": TEKLIF_DURUMLARI[durum],
            "durum_neden": neden or ("talep no yok, karşılaştırılamaz" if not talepli else "kapsam dışı evrak"),
            "fark_en_dusuk_pct": fark, "fark_neden": fark_neden,
            "secilen_tedarikci": (g or {}).get("secilen_tedarikci"),
            "grup_key": key if g is not None and q["product_id"] is not None and q["company_id"] is not None else None,   # grup yoksa satır ürün çekmecesine gider
            "kapsam_disi_evrak": talepli and (g is None or g["link_status"] == "evrak_disi"),
            "talep_yok": not talepli,
        })
    ozet = {"toplam": len(rows), "kazanilan": sum(1 for r in rows if r["durum"] == "kazandi"),
            "kaybedilen": sum(1 for r in rows if r["durum"] == "kaybetti"),
            "karar_yok": sum(1 for r in rows if r["durum"] == "karar_yok"),
            "talep_nosuz": sum(1 for r in rows if r["talep_yok"]),
            "kapsam_disi_evrak": sum(1 for r in rows if r["kapsam_disi_evrak"])}
    return rows, ozet, {"kural": TEKLIF_LISTE_KURALI, "tarihsiz_disarida": tarihsiz, "suzgec_disarida": suzgec_dusen}


def tedarikci_sonucu(g, sid) -> dict:
    """Tedarikçinin gruptaki satırı: sonuç + fiyatlar + fark + rakip + sıra + 10× sınıfı. Başka para birimli teklif grupta
    TL karşılığıyla kıyas para birimine çevrilmişse (Tur 91-B, M.teklif_cevir) fiyat çevrili; orijinali `bu_ham_fiyat`,
    `bu_ham_pb`, `bu_kur_notu` (kazanan için `kazanan_ham_*`) — aynı para biriminde None. Kuru bulunamayan farklı para
    biriminde fark ve sıra hesaplanmaz; 10× şüpheli/belirsiz fiyatta fark ve sıra hesaplanmaz (Tur 91-D K2)."""
    a = g["_ayrinti"]
    t = a["teklifci"][sid]
    sonuc, neden = _sonuc(g, sid)
    w = g["winner"]
    comp = g["currency"]
    fq = t.get("fiyat_q") or {}
    if sonuc == "kazandi":
        fiyat, cur = w["quote_price"], w["currency"]
        bu_q = a.get("kazanan_q")
    elif comp in t["fiyat"]:
        fiyat, cur = t["fiyat"][comp], comp
        bu_q = fq.get(comp)
    elif t["fiyat"]:
        cur = sorted(t["fiyat"])[0]
        fiyat = t["fiyat"][cur]
        bu_q = fq.get(cur)
    else:
        fiyat, cur, bu_q = None, None, None
    kazanan, kazanan_cur = ((w["quote_price"], w["currency"]) if w is not None and sonuc in ("kazandi", "elendi")
                            else (None, None))
    sinif = a["sinif"].get(sid) if cur == comp else None
    w_sinif = a["sinif"].get(w["supplier_id"]) if kazanan is not None else None
    fark, fark_neden = None, None
    if kazanan is None:
        fark_neden = "kazanan_yok"
    elif fiyat is None:
        fark_neden = "gecerli_teklif_yok"
    elif cur != kazanan_cur:
        fark_neden = "para_birimi_farkli"
    elif sinif != "temiz" or w_sinif != "temiz":
        fark_neden = "suphe_10x"
    else:
        fark = round((fiyat / kazanan - 1) * 100, 2)
    diger = {s for s, x in a["teklifci"].items() if s != sid and x["fiyat"]}
    mb = t.get("miktarlar") or set()
    (miktar, birim), miktar_neden = (next(iter(mb)), None) if len(mb) == 1 else ((None, None), (
        "farklı miktar/birimli birden çok teklif satırı — toplanmaz" if mb else "teklif satırı yok"))
    if miktar is not None and not miktar > 0:
        miktar, miktar_neden = None, "teklif miktarı boş"
    sira = None
    if sid in a["en_iyi"] and sinif == "temiz":
        temiz = [p for s, p in a["en_iyi"].items() if s != sid and a["sinif"].get(s) == "temiz"]
        sira = 1 + sum(1 for p in temiz if p < a["en_iyi"][sid])
    return {
        "key": g["key"], "company_id": g["company_id"], "company_code": g["company_code"],
        "tesis_id": g["tesis_id"], "tesis_durumu": g["tesis_durumu"], "tesis": g["tesis"],
        "internal_req_no": g["internal_req_no"], "product_id": g["product_id"], "product_code": g["product_code"],
        "product_name": g["product_name"], "tarih": t["tarih"], "grup_ilk_tarih": g["first_quote_date"],
        "sonuc": sonuc, "sonuc_adi": SONUC_ADLARI[sonuc], "sonuc_neden": neden,
        "sonuc_neden_metni": SONUC_NEDENLERI[neden],
        "elenme_nedeni": ELENME_NEDENI["neden"] if sonuc == "elendi" else None,
        "fiyat": fiyat, "para_birimi": cur, "kazanan_fiyat": kazanan, "kazanan_para_birimi": kazanan_cur,
        "fark_pct": fark, "fark_neden": fark_neden, "rakip": len(diger), "teklif_veren": g["supplier_count"],
        "miktar": miktar, "birim": birim or None, "miktar_neden": miktar_neden,
        "sira": sira, "suphe": sinif if sinif in ("supheli", "belirsiz") else None,
        "karsilastirma_para_birimi": comp, "teklif_satiri": t["satir"],
        "siparis_birim_fiyati": w["order_unit_price"] if sonuc == "kazandi" else None,
        "eslesme": w["match"] if sonuc == "kazandi" else None,
        "siparis_nolari": w["order_nos"] if sonuc == "kazandi" else None,
        "siparisler": w["siparisler"] if sonuc == "kazandi" else None,      # firma + tip + no (B4/B5)
        "kimlik": "vkn" if t["vkn"] else "ad",
        **_ham_alanlari("bu", bu_q),
        **_ham_alanlari("kazanan", a.get("kazanan_q") if kazanan is not None else None),
    }


def _ham_alanlari(on, q) -> dict:
    """K2 (Tur 91-D): çevrili teklif fiyatının orijinali — `<on>_ham_fiyat`, `<on>_ham_pb`, `<on>_kur_notu`; teklif çevrilmediyse
    (aynı para birimi) üçü de None."""
    c = q if q is not None and q.get("ham_pb") else None
    return {f"{on}_ham_fiyat": c["ham_fiyat"] if c else None, f"{on}_ham_pb": c["ham_pb"] if c else None,
            f"{on}_kur_notu": M.teklif_kur_metni(c) if c else None}


def kazanim_sayaci(sonuclar) -> dict:
    """Sonuç listesinden (tedarikci_sonucu satırları ya da sonuç kodları) sayaçlar + oran. Oran paydası KAPI kararı."""
    c = {k: 0 for k in SONUC_TURLERI}
    for s in sonuclar:
        c[s["sonuc"] if isinstance(s, dict) else s] += 1
    payda = sum(c[k] for k in ORAN_PAYDASI)
    return {"tumu": sum(c.values()), **c, "payda": payda, "sonucu_bilinmeyen": sum(c[k] for k in BILINMEYEN),
            "oran_pct": round(c["kazandi"] / payda * 100, 2) if payda else None}


def kazanim_tablosu(groups) -> dict:
    """{tedarikçi: kazanim_sayaci} — compute_comparisons(ayrinti=True) gruplarından (Portföy kazanımı)."""
    out = defaultdict(list)
    for g in groups:
        for sid in g["_ayrinti"]["teklifci"]:
            out[sid].append(_sonuc(g, sid)[0])
    return {sid: kazanim_sayaci(xs) for sid, xs in out.items()}


def tedarikci_teklif_satirlari(conn, supplier_id: int, year: Optional[int] = None, company_id: Optional[int] = None,
                               alanlar=None):
    """Tedarikçinin teklif verdiği grupların satırları + dayanak. (satırlar, basis)"""
    groups, basis = compute_comparisons(conn, year, company_id, supplier_id=supplier_id, ayrinti=True, alanlar=alanlar)
    return [tedarikci_sonucu(g, supplier_id) for g in groups if supplier_id in g["_ayrinti"]["teklifci"]], basis


# Para cinsinden sıralama anahtarları: para birimleri tek eksende karışmaz — önce para birimi (A→Z),
# sonra o para birimi İÇİNDE değer (Tur 4 M1b; eskiden 100 TRY ile 100 EUR yan yana sıralanıyordu)
_MONEY_SORT = {"overpaid", "min_price"}
SORT_RULE = "overpaid/min_price: para birimi içinde sıralanır (önce para birimi A→Z); boş değer sonda"

# Durum süzgeci (web Teklifler ekranı): tanımlar beyaz listede
STATUS_FILTERS = {
    "fark_var": ("fazla ödenen hesaplandı ve > 0", lambda g: g["overpaid_status"] == "computed" and g["overpaid"] > 0),
    "fark_yok": ("fazla ödenen hesaplandı ve 0", lambda g: g["overpaid_status"] == "computed" and not g["overpaid"]),
    "rekabet_yok": ("tek tedarikçi (fark hesaplanmaz)", lambda g: not g["competition"]),
    "karisik": ("gruptaki teklifler birden çok para biriminde", lambda g: g["mixed_currency"]),
    "hesaplanamayan": ("rekabet var ama fazla ödenen hesaplanamadı (bkz. overpaid_status)",
                       lambda g: g["competition"] and g["overpaid_status"] != "computed"),
    "kaybeden_var": ("en az bir kaybeden teklifi olan grup (kazananı belli olmayan grupta kaybeden yok)",
                     lambda g: g["kaybeden_sayisi"] > 0),
}


def filter_groups(groups, status: Optional[str] = None, currency: Optional[str] = None):
    """Durum + para birimi süzgeci (liste ve Excel aynı). Bilinmeyen durum → 400."""
    if status:
        if status not in STATUS_FILTERS:
            raise HTTPException(400, f"status şunlardan biri olmalı: {', '.join(STATUS_FILTERS)}")
        groups = [g for g in groups if STATUS_FILTERS[status][1](g)]
    if currency:
        groups = [g for g in groups if g["currency"] == _cur(currency)]
    return groups


def sort_groups(groups, sort_by: Optional[str] = None, sort_dir: Optional[str] = None):
    """Beyaz listeli sıralama; boş (null) değerler yöne bakmaksızın SONA gider. Para cinsinden anahtarlarda
    para birimi içinde sıralanır."""
    ad = sort_by if sort_by in _SORT_KEYS else "overpaid"
    getter = _SORT_KEYS[ad]
    desc = (sort_dir or "desc").lower() != "asc"
    filled = [g for g in groups if getter(g) is not None]
    empty = [g for g in groups if getter(g) is None]
    filled.sort(key=lambda g: (getter(g), g["key"]), reverse=desc)
    if ad in _MONEY_SORT:
        filled.sort(key=lambda g: g["currency"] or "")      # kararlı sıralama: para birimi içi sıra korunur
    empty.sort(key=lambda g: g["key"])
    return filled + empty


@router.get("/comparisons")
def list_comparisons(
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI),  # Tur 33-B: /api/ara ile aynı sınır (aşan 422)
    sort_by: Optional[str] = None,
    sort_dir: Optional[str] = None,
    page: int = 1,
    page_size: int = 50,
    status: Optional[str] = None,
    currency: Optional[str] = None,
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). "
                                    "Sütunlar: GET /api/tablolar/teklifler/sutunlar"),
    siralama: Optional[str] = Query(None, max_length=90, description="Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine)"),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 500)
    if (kd := kapsam_disi_durumu("teklif")) is not None:   # "0 teklif grubu" iddia edilmez (Tur 5 F B1/B2)
        return {"total": None, "page": page, "page_size": page_size, "data": [], "kapsam_disi": kd,
                "basis": {"kapsam_disi": kd}}
    conn = get_db()
    try:
        kat, kosullar = TF.istek_kosullari(conn, "teklifler", tf, company_id)
        sort_by, sort_dir = TF.siralama_coz(kat, siralama, sort_by, sort_dir)
        groups, basis = compute_comparisons(conn, year, company_id, search)
        groups = sort_groups(filter_groups(groups, status, currency), sort_by, sort_dir)
        toplam_satir = len(groups)
        groups = TF.tf_python(groups, kosullar)  # Mesaj 30: tablo filtresi — tablo_filtre.uyar (SQL uçlarıyla aynı kural)
        # F4: liste kayıt gösterir — kurala giren grup işaretlenir, silinmez (KPI şeridi saymaz; fark basis'te)
        groups, kural_kapsam = kural_isaretle(conn, groups)
        basis = {**basis, **tesis_atanmamis_gizli(conn, "teklif", company_id)}     # Tur 77: yalnız bit, sayı yok
    finally:
        conn.close()
    if kural_kapsam is not None:
        basis = {**basis, "kalici_kural": kural_kapsam}
    basis["sort_rule"] = SORT_RULE
    basis["status_filters"] = {k: v[0] for k, v in STATUS_FILTERS.items()}
    basis["status_selected"] = status
    start = (page - 1) * page_size
    return {
        "total": len(groups),
        "page": page,
        "page_size": page_size,
        "data": groups[start:start + page_size],
        "basis": basis,
        "tablo_ozet": TF.ozet_python(groups, toplam_satir, "teklifler", kat),
    }


# Tur 65-A: Tasarruf sekmesi araması — tablonun görünen sütunları (katalog `tasarruf`); Excel (export.savings.xlsx) aynı
# yardımcıyla süzer. Sayı sütunları görünen Türkçe biçimiyle de bulunur (arama.bicimler: "1.250,50").
_TASARRUF_ARAMA_SUTUNLARI = frozenset(s.anahtar for s in TF.STANDART["tasarruf"])


def tasarruf_aramasi(rows: List[dict], search: Optional[str]) -> List[dict]:
    """Tasarruf satırlarından aramaya uyanlar (arama boşsa aynı liste). Kural: arama.metin_eslesir (virgüllü terim, VE)."""
    terimler = ayristir(search) if (search or "").strip() else []
    if not terimler:
        return rows
    return [r for r in rows if metin_eslesir(terimler, *satir_degerleri(r, _TASARRUF_ARAMA_SUTUNLARI))]


@router.get("/savings")
def savings(
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    currency: Optional[str] = None,
    product_id: Optional[int] = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). "
                                    "Sütunlar: GET /api/tablolar/tasarruf/sutunlar"),
    siralama: Optional[str] = Query(None, max_length=90, description="Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun)"),
    bas: Optional[str] = Query(None, max_length=10, description="Tarih aralığı başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte. Yıl yerine geçer"),
    bit: Optional[str] = Query(None, max_length=10, description="Tarih aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte"),
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI, description="Tablo araması (Tur 65-A): virgüllü terimler, "
                                  "her terim satırın görünen bir sütununda (VE) — diğer listelerle aynı kural (app.services.arama)"),
):
    """Tasarruf bulucu (Tur 4 M1b): "en ucuz teklifle alınsaydı" — ürün satırları para birimi başına ayrı,
    sayfalı; `totals_by_currency` sayfadan bağımsız TAM toplamdır. `product_id` verilirse kalem ayrıntısı
    (`items`) da döner. Tanım ve dışlanan kalem sayıları `basis`'te (app.services.analytics.tasarruf).
    Mesaj 30: `tf` yalnız LİSTEYİ (data/total/tablo_ozet) daraltır; `totals_by_currency`/`toplam_try` sayfa özeti
    olarak Süzgeç kapsamında kalır (Siparişler KPI'ları gibi)."""
    from app.services.analytics.tasarruf import tasarruf
    conn = get_db()
    try:
        kat, kosullar = TF.istek_kosullari(conn, "tasarruf", tf, company_id)
        sort_by, sort_dir = TF.siralama_coz(kat, siralama)
        # Tur 43 T1: Ürünler tarih aralığı (bas/bit, yıl yerine — filters.DONEM_KURALI); aralıksız birebir eski
        t = tasarruf(conn, year, company_id, currency, product_id, aralik_coz(bas, bit))
        atanmamis = {} if t.get("kapsam_disi") else tesis_atanmamis_gizli(conn, "teklif", company_id)    # Tur 77: yalnız bit
    finally:
        conn.close()
    aranan = tasarruf_aramasi(t["rows"], search)       # Tur 65-A: arama tablo filtresinden ÖNCE (ozet toplamı aramalı)
    rows = TF.tf_python(aranan, kosullar)
    if sort_by:
        rows = TF.python_sirala(rows, kat, sort_by, sort_dir)
    out = {
        "total": None if t.get("kapsam_disi") else len(rows),
        "paging": {"limit": limit, "offset": offset},
        "data": rows[offset:offset + limit],
        "totals_by_currency": t["totals_by_currency"],
        # Tur 17 H7: "Tasarruf fırsatı" TL tutarı — Bulgular ile AYNI sayı (tasarruf.toplam_try)
        "toplam_try": t.get("toplam_try"),
        "basis": {**t["basis"], **atanmamis},
    }
    if t.get("veri_yok"):        # Tur 45-E: kapsamda yalnız teklif analizi dışı evrak tipi — "veri yok", 0 değil
        out["veri_yok"] = t["veri_yok"]
    if t.get("kapsam_disi"):
        out["kapsam_disi"] = t["kapsam_disi"]
    else:
        out["tablo_ozet"] = TF.ozet_python(rows, len(aranan), "tasarruf", kat,
                                           "tutarlar ürünün para biriminde; para birimleri toplanmaz")
    if product_id:
        out["items"] = t["items"]
    return out


@router.get("/donem-ozeti")
def donem_ozeti(
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    bas: Optional[str] = Query(None, max_length=10, description="Dönem başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte. Yıl yerine geçer"),
    bit: Optional[str] = Query(None, max_length=10, description="Dönem bitişi YYYY-AA-GG (dahil)"),
    n: int = Query(8, ge=1, le=50, description="Harcamaya göre ilk N ürün"),
    hizmet: Optional[List[int]] = Query(None, description="Hizmet sayılacak ürün grubu kimlikleri (tekrarlanabilir; alt "
                                        "gruplar dahil). Yoksa malzeme/hizmet bölümü 'hizmet grupları seçilmedi'"),
    sira: Optional[str] = Query(None, max_length=10, description="İlk N sıralama ölçütü: harcama (varsayılan) | siparis | "
                                "miktar (yalnız `birim`deki ürünler) | fiyat (yalnız `birim` + `para_birimi`ndeki ürünler)"),
    birim: Optional[str] = Query(None, max_length=20, description="miktar/fiyat sıralamasında ölçü birimi (yoksa kapsamda en sık)"),
    para_birimi: Optional[str] = Query(None, max_length=10, description="fiyat sıralamasında para birimi (yoksa kapsamda en sık)"),
    user: dict = Depends(get_current_user),
):
    """Tur 41 A — Dönem satınalma özeti (app.services.analytics.donem_ozeti): ilk N ürün (adet, ort. birim fiyat, diğer
    teklif ortalaması, ortalamaya göre tasarruf, vade), toplam tasarruf, malzeme/hizmet (ürün grubundan). Evrak tipi alan süzgeciyle
    (`?f=evrak_tipi:PO001`). Kişi kırılımı (`kisiler`) yalnız `ekip.kisi` izniyle; yoksa `kisiler` null + `kisi_izni` false."""
    from app.services.analytics.donem_ozeti import donem_ozeti as hesap
    acik = etkin_yetki(user).acik
    # Tur 53-P5: kişi kırılımı satınalmacı adıdır → ad anahtarı kapalıysa `kisiler` null (ekip.kisi açık olsa da)
    from app.yetki_profili import satinalmaci_gorur
    kisi = "ekip.kisi" in acik and satinalmaci_gorur(acik)
    aralik = aralik_coz(bas, bit)
    if hizmet is not None and len(hizmet) > 200:
        raise HTTPException(400, "hizmet: en çok 200 ürün grubu")
    conn = get_db()
    try:
        out = hesap(conn, year, company_id, aralik=aralik, n=n, hizmet=hizmet, kisi=kisi, sira=sira, birim=birim,
                    para_birimi=para_birimi)
    except ValueError as e:
        raise HTTPException(400, str(e) if str(e).startswith("sira:") else f"hizmet: {e}")
    finally:
        conn.close()
    out["kisi_izni"] = kisi
    if not kisi:
        out["kisiler"] = None
    return out


@router.get("/comparisons/{key}")
def get_comparison(key: str):
    k = parse_key(key)
    conn = get_db()
    groups, basis = compute_comparisons(conn, key=k, ayrinti=True)
    if not groups:
        conn.close()
        raise HTTPException(404, "Teklif grubu bulunamadı")
    quotes, _ = _load(conn, key=k)
    # Tur 79-B: aynı talep nosundaki diğer ürün grupları (hafif sayım; ayrıntı açılınca kendi ucundan). Yetki görünümünden.
    ayni_talep = [{"key": make_key(k[0], k[1], r["product_id"]), "product_code": r["kod"], "product_name": r["ad"],
                   "quote_count": r["n"], "supplier_count": r["t"], "last_quote_date": r["son"]}
                  for r in conn.execute("""
        SELECT q.product_id, COALESCE(NULLIF(p.code, ''), p.name) AS kod, p.name AS ad, COUNT(*) AS n,
               COUNT(DISTINCT q.supplier_id) AS t, MAX(q.quote_date) AS son
        FROM quotes q LEFT JOIN products p ON p.id = q.product_id
        WHERE q.company_id = ? AND q.internal_req_key = ? AND q.product_id IS NOT ?
        GROUP BY q.product_id ORDER BY kod""", (k[0], k[1], k[2]))]
    # Tur 36-D2 (DENETIM-36D B3): teklif notu (ERP "Notlar" sütunu, içe aktarılan alan) — seçim gerekçesi; boş = null
    ids = [q["id"] for q in quotes]
    notlar = {r[0]: (r[1].strip() or None) if isinstance(r[1], str) else r[1]
              for r in conn.execute(f"SELECT id, notes FROM quotes WHERE id IN ({','.join('?' * len(ids))})", ids)}         if ids else {}
    conn.close()
    g = groups[0]
    rows = []
    # m29a (Mesaj 29 §2.1, KAPI 3): teklif başına tutar = fiyat × kazananın sipariş miktarı (fazla ödenen ile AYNI taban);
    # toplam maliyet YALNIZ nakliye dahil teklifte (= tutar). Grup düzeyinde nakliye bedeli TAHMİN EDİLMEZ — hariç/kargo/
    # kendi aracımız teklifte toplam yok + not (liste ucunun toplam_maliyet_farki kuralıyla aynı).
    miktar = (g["winner"] or {}).get("ordered_qty")
    cevrim = (g.get("_ayrinti") or {}).get("cevrim") or {}
    for q in quotes:
        kendi_kur = q["exchange_rate"]      # Tur 91-E: teklifin KENDİ kuru (çevrilen kopyada exchange_rate kıyas PB kuru)
        q = cevrim.get(q["id"], q)          # Tur 91-B: TL karşılığıyla çevrilen teklif grubun para biriminde kıyaslanır
        if q["supplier_id"] is None:
            reason = "no_supplier"
        elif q["price"] is None or q["price"] <= 0:
            reason = "no_price"
        elif _cur(q["currency"]) is None:
            reason = "no_currency"
        elif _cur(q["currency"]) != g["currency"]:
            reason = "other_currency"
        else:
            reason = None
        rows.append({
            "id": q["id"], "supplier_id": q["supplier_id"], "supplier_name": q["supplier_name"],
            "price": q["price"], "quantity": q["quantity"], "unit": q["unit"],
            "currency": q["currency"], "quote_date": q["quote_date"],
            # Tur 45-B: teklif no (RFQ), teklif kuru, tedarikçi VKN — gölge `quotes`/`suppliers` görünümünden (yetki aynı)
            # Tur 91-E (teklif karşılaştırmasıyla aynı karar): "Kur" BİLGİ olarak teklifin KENDİ kuru (dökümdeki değer);
            # çevrilen satırda kıyasta kullanılan teklif PB kuru `kiyas_kuru` (S1: sipariş günü kuru → teklifin kendi kuru;
            # kaynağı `kur_kaynak`), grubun (kıyas) para biriminin kuru `kiyas_pb_kuru` — ikisi ekranda ipucunda
            "rfq_no": q["rfq_no"], "supplier_vkn": q["supplier_vkn"],
            "exchange_rate": kendi_kur,
            "kur_kaynak": q.get("kur_kaynak"), "kiyas_kuru": q["teklif_kuru"] if q.get("ham_pb") else None,
            "kiyas_pb_kuru": q["exchange_rate"] if q.get("ham_pb") else None,
            # Tur 91-B: çevrilen teklifin orijinali (ekranın küçük eki "(4,10 USD)") ve kur notu; çevrim yoksa None
            "ham_fiyat": q.get("ham_fiyat"), "ham_pb": q.get("ham_pb"), "kur_notu": M.teklif_kur_metni(q),
            "is_winner": bool(g["winner"] and q["supplier_id"] == g["winner"]["supplier_id"]),
            "is_lowest": bool(reason is None and g["min_price"] is not None and q["price"] == g["min_price"]),
            "excluded_reason": reason,
            "notes": notlar.get(q["id"]),
            "ticari_sartlar": N.ticari_sartlar(q),          # veri girişi: Mesaj 29 "Ticari şartlar" bloğu
            "toplam_maliyet_notu": N.maliyet_notu(q["yukleme_tipi"]),
        })
        tutar = round(q["price"] * miktar, 2) if reason is None and miktar else None
        rows[-1]["tutar"] = tutar
        rows[-1]["toplam_maliyet"] = tutar if q["yukleme_tipi"] == "nakliye_dahil" else None
        # Tur 79-B: açılır panel — satır durumu (TEK kural), kazanana fark, bu satırın bağlı siparişleri
        rows[-1]["durum"], rows[-1]["durum_neden"] = teklif_durumu(g, q)
        rows[-1]["fark_kazanana_pct"] = kazanana_fark(g, q) if reason in (None, "other_currency") else None
        rows[-1]["bagli_siparis"] = satir_siparisleri(g, q)
    rows.sort(key=lambda r: (r["excluded_reason"] is not None, r["price"] if r["price"] is not None else float("inf")))
    kiyas = [r for r in rows if r["excluded_reason"] is None]
    ozet = {"yukleme_tipi": {"bilinen": sum(1 for r in kiyas if r["ticari_sartlar"]["yukleme_tipi"] is not None),
                             "teklif": len(kiyas)},
            # payda: nakliye dahil OLMAYAN (yükleme tipi bilinen) teklifler; grup düzeyinde bedel kaynağı yok → bilinen 0
            "nakliye_bedeli": {"bilinen": 0, "gereken": sum(1 for r in kiyas if r["ticari_sartlar"]["yukleme_tipi"]
                                                            not in (None, "nakliye_dahil"))},
            "miktar": miktar,
            "kural": GRUP_TOPLAM_MALIYET_KURALI}
    g.pop("_ayrinti", None)
    return {"group": g, "quotes": rows, "basis": basis, "ticari_ozet": ozet, "ayni_talep": ayni_talep}


GRUP_TOPLAM_MALIYET_KURALI = (
    "teklif tutarı = birim fiyat × kazananın sipariş miktarı (fazla ödenen ile aynı taban) · toplam maliyet yalnız "
    "nakliye dahil teklifte tutara eşittir · nakliye hariç, kargo ve kendi aracımız tekliflerde bedel teklif dökümünde yok "
    "ve grup düzeyinde tahmin edilmez → toplam maliyet bilinmiyor")


FAZLA_ODENEN_TL_KURALI = ("fazla ödenen TL karşılığı = grup başına (kazanan teklif − rakiplerin en düşük teklifi) × miktar × "
                          "kazanan teklifin KENDİ kuru (TL teklifte kur kullanılmaz; başka para birimli teklif kıyas para "
                          "birimine çevrildiyse kıyas para biriminin kuru); teklif kuru boş ya da geçersizse "
                          "(≤1) 'kur yok' sayılır, toplama girmez, para birimi başına ayrıca verilir")


def fazla_odenen_try(groups) -> dict:
    """RF: fazla ödenenin TL karşılığı (para birimi kırılımı `overpaid_by_currency` AYRICA kalır). Kur kuralı tek
    yardımcıdan (metrikler.yerel_mi / kur_gecerli — T30A). Hiç TL'ye çevrilebilen grup yoksa tutar null (0 değil).
    `grup`: TL toplamına giren hesaplanmış grup (fark 0 olan dahil — 0 × kur = 0, kur gerekmez)."""
    tutar, grup, kur_yok, kur_yok_grup = 0.0, 0, {}, 0
    for g in groups:
        if g["overpaid_status"] != "computed":
            continue
        cur = g["currency"]
        if not g["overpaid"] or M.yerel_mi(cur):
            kur = 1.0
        else:
            kur = (g["winner"] or {}).get("quote_rate")
            kur = kur if M.kur_gecerli(kur) else None
        if kur is None:
            kur_yok[cur] = round(kur_yok.get(cur, 0.0) + g["overpaid"], 2)
            kur_yok_grup += 1
            continue
        tutar += g["overpaid"] * kur
        grup += 1
    neden = None if grup else (f"kur yok: {kur_yok_grup} grubun teklif kuru boş" if kur_yok_grup
                               else "fazla ödenen hesaplanan grup yok")
    return {"tutar": round(tutar, 2) if grup else None, "grup": grup, "kur_yok_grup": kur_yok_grup,
            "kur_yok": kur_yok, "neden": neden, "kural": FAZLA_ODENEN_TL_KURALI}


@router.get("/summary")
def quotes_summary(year: Optional[int] = None, company_id: Optional[int] = None, top: int = 10,
                   tasarruf: bool = False):
    """`tasarruf=true` (Tur 10 T10B2, KPI "Gerçekleşen tasarruf"): Özet ek ucunun `tasarruf` bloğu — AYNI fonksiyon
    (analiz_ekranlari.gerceklesen_tasarruf), aynı yıl/firma; TL ve döviz ayrı, kur çevrilmez."""
    return teklif_ozeti_hesapla(year, company_id, min(max(top, 1), 50), tasarruf)


# F4 (pano yalan söylemez, KAPI kararı): KPI şeridi kalıcı kuralı UYGULAR (grup sayılmaz), kayıt LİSTESİ ve Excel kayıt
# gösterir — satır silinmez, kurala giren grup `kural_haric: true` + `kural_id` ile işaretlenir (Excel "Kural" sütunu).
# Eşleşme sınırı (davranış, belgelenir): kalem kuralı kalemin grup anahtarına (firma + talep no anahtarı + ürün KİMLİĞİ)
# bağlanır; ürünü yalnız ürün KODUYLA bağlanan teklif grubunda (teklif satırında ürün kimliği yok) kalem kuralı eşleşmez.
KALEM_KURALI_SINIRI = ("kalem kuralı teklif grubuna kalemin firma + talep no + ürün kimliğiyle bağlanır; ürünü yalnız ürün "
                       "koduyla bağlanan teklif grubunda kalem kuralı eşleşmez (grup KPI'ya girer, işaretlenmez)")
LISTE_FARKI = ("KPI şeridi kural gereği hariç {n} teklif grubunu saymaz; liste ve Excel bu grupları gösterir, "
               "'Kural' işaretiyle")
KURAL_SUTUNU = "Kural gereği hariç"


def _kural_eslesmesi(conn, groups):
    """(kurallar, {grup anahtarı: vuran kural}) — OKUYUCUNUN firma kapsamındaki etkin kurallar (HT.etkin_kurallar).
    Ürün kuralı → grubun ürünü (+ firmalı kuralda grubun firması) · kalem kuralı → kalemin grup anahtarı (yukarıdaki
    sınır: yalnız ürün koduyla bağlanan grup eşleşmez). Kural yoksa ([], {})."""
    from app.services import haric_tutma as HT
    from app.services.analytics.tasarruf import teklif_talep_anahtar_sql
    kurallar = HT.etkin_kurallar(conn)
    if not kurallar:
        return [], {}
    anahtar = {}
    kalem_ids = [k["hedef_id"] for k in kurallar if k["duzey"] == "kalem"]
    if kalem_ids:
        import json
        for r in conn.execute(f"SELECT oi.id, po.company_id, {teklif_talep_anahtar_sql()} AS rk, oi.product_id "
                              "FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                              "WHERE oi.id IN (SELECT value FROM json_each(?))", (json.dumps(kalem_ids),)):
            if r["rk"] is not None:
                anahtar[r["id"]] = make_key(r["company_id"], r["rk"], r["product_id"])

    def vurur(k, g):
        if k["duzey"] == "urun":
            return g["product_id"] == k["hedef_id"] and (k["firma_id"] is None or g["company_id"] == k["firma_id"])
        return anahtar.get(k["hedef_id"]) == g["key"]
    eslesen = {}
    for g in groups:
        k = next((k for k in kurallar if vurur(k, g)), None)
        if k is not None:
            eslesen[g["key"]] = k
    return kurallar, eslesen


def _kural_kapsami(conn, kurallar, eslesen, kalan_n):
    from app.services import haric_tutma as HT
    sayac = {}
    for k in eslesen.values():
        sayac[k["id"]] = sayac.get(k["id"], 0) + 1
    kk = HT.kapsam_bilgisi(kurallar, sayac, kalan_n, conn)
    if kk is not None:
        kk.update(birim="teklif grubu", kaynak_metni=f"{kalan_n} teklif grubundan", kalem_kurali_siniri=KALEM_KURALI_SINIRI,
                  liste_farki=LISTE_FARKI.format(n=len(eslesen)) if eslesen else None)
    return kk


def _kural_gruplari_suz(conn, groups):
    """Tur 63-F3 (KAPI ek maddesi): Teklifler KPI şeridi fiyat-tasarruf alanıdır → etkin kalıcı hariç tutma kuralı
    teklif grubunu KPI hesabından çıkarır; veri ve önbellekteki grup listesi değişmez (yeni liste). Kural yoksa (None)
    yanıt birebir eski; `basis.kalici_kural` Fiyat/Tasarruf ile aynı sözleşme (HT.kapsam_bilgisi), sayılan birim
    teklif grubu, `liste_farki` KPI ile listenin farkını söyler (F4)."""
    kurallar, eslesen = _kural_eslesmesi(conn, groups)
    if not kurallar:
        return groups, None
    kalan = [g for g in groups if g["key"] not in eslesen]
    return kalan, _kural_kapsami(conn, kurallar, eslesen, len(kalan))


def kural_isaretle(conn, groups):
    """F4: kayıt listesi / Excel — gruplar SİLİNMEZ; kural yoksa (liste, None) birebir eski. Kural varsa her grup
    kopyalanır (önbellek değişmez) ve `kural_haric` (bool) + `kural_id` taşır; dönen kapsam `basis.kalici_kural`."""
    kurallar, eslesen = _kural_eslesmesi(conn, groups)
    if not kurallar:
        return groups, None
    out = [{**g, "kural_haric": g["key"] in eslesen, "kural_id": (eslesen.get(g["key"]) or {}).get("id")}
           for g in groups]
    return out, _kural_kapsami(conn, kurallar, eslesen, len(groups) - len(eslesen))


def _fazla_odenen_tesis(soz, kovalar) -> list:
    """Fazla ödenen ürünün grupları tesis başına; teklif grubunun kendi tesisi (`quotes.tesis_id` başlık kuralı). Grubun farkı
    kaleme bölünemez: karışık grup kendi kovasında kalır, tutar iki kez sayılmaz. `overpaid` ve `groups` satıra toplanır."""
    satirlar = []
    for (tid, karisik), (tutar, grup) in kovalar.items():
        olcu = {"overpaid": round(tutar, 2), "groups": grup}
        satirlar.append({"tesis_id": None, "tesis": tesis_svc.KARISIK_ETIKET, **olcu} if karisik
                        else tesis_svc.kirilim_satiri(soz, tid, olcu))
    return tesis_svc.kirilim_sirala(satirlar)


def teklif_ozeti_hesapla(year: Optional[int], company_id: Optional[int], top: Optional[int],
                         tasarruf: bool = False) -> dict:
    """/summary gövdesi. `top=None` = para birimi başına TÜM fazla ödenen ürünler (yalnız iç çağrı — hazır rapor
    tablosu, Tur 60-D BORC B4: ekran sunucudan sayfalı, Excel tümünü yazar). `top_overpaid_total` = kesilmeden önceki
    ürün sayısı (para birimi başına) — `top` ile kesilen liste bunu söyler (sessiz kesme yok)."""
    if (kd := kapsam_disi_durumu("teklif")) is not None:   # sayılar bilinmiyor → None, 0 değil
        return {k: None for k in ("total_groups", "groups_no_competition", "groups_with_competition",
                                  "groups_mixed_currency", "quotes_excluded_other_currency", "overpaid_by_currency",
                                  "groups_overpaid_positive", "top_overpaid_products", "groups_no_order",
                                  "groups_evrak_disi", "gerceklesen_tasarruf", "overpaid_try", "top_overpaid_total")} | {
            "kapsam_disi": kd, "basis": {"kapsam_disi": kd}}
    conn = get_db()
    try:
        groups, basis = compute_comparisons(conn, year, company_id)
        groups, kural_kapsam = _kural_gruplari_suz(conn, groups)
        if kural_kapsam is not None:      # önbellekteki dayanak değişmez (kopya)
            basis = {**basis, "kalici_kural": kural_kapsam}
        basis = {**basis, **tesis_atanmamis_gizli(conn, "teklif", company_id)}     # Tur 77: yalnız bit, sayı yok
        gt = None
        if tasarruf:
            from app.routers import analiz_ekranlari as AE   # döngüsel içe aktarmayı önler (AE quotes'u içe aktarır)
            gt = AE.gerceklesen_tasarruf(conn, year, company_id)
        soz = tesis_svc.etiket_sozlugu(conn)
    finally:
        conn.close()

    overpaid_by_cur, per_product = {}, {}
    for g in groups:
        if g["overpaid_status"] != "computed":
            continue
        cur = g["currency"]
        overpaid_by_cur[cur] = round(overpaid_by_cur.get(cur, 0.0) + g["overpaid"], 2)
        if g["overpaid"] > 0:
            p = per_product.setdefault((cur, g["product_code"]), {
                "product_code": g["product_code"], "product_name": g["product_name"],
                "currency": cur, "overpaid": 0.0, "groups": 0})
            p["overpaid"] = round(p["overpaid"] + g["overpaid"], 2)
            p["groups"] += 1
            if soz:
                k = p.setdefault("_tesis", {}).setdefault((g["tesis_id"], g["tesis_durumu"] == "karisik"), [0.0, 0])
                k[0] += g["overpaid"]
                k[1] += 1

    top_by_cur = {}
    for p in per_product.values():
        if soz:
            p["tesis_kirilimi"] = _fazla_odenen_tesis(soz, p.pop("_tesis"))
        top_by_cur.setdefault(p["currency"], []).append(p)
    top_total = {cur: len(v) for cur, v in top_by_cur.items()}
    for cur in top_by_cur:
        top_by_cur[cur] = sorted(top_by_cur[cur], key=lambda p: (-p["overpaid"], p["product_code"]))[:top]

    return {
        "total_groups": len(groups),
        "kaybeden_teklif": sum(g["kaybeden_sayisi"] for g in groups),    # Tur 79-B: kararı belli gruplarda kaybeden satır
        "kaybeden_grup": sum(1 for g in groups if g["kaybeden_sayisi"] > 0),
        "groups_no_competition": sum(1 for g in groups if not g["competition"]),
        "groups_with_competition": sum(1 for g in groups if g["competition"]),
        "groups_mixed_currency": sum(1 for g in groups if g["mixed_currency"]),
        "quotes_excluded_other_currency": basis["excluded_quotes"]["other_currency"],
        "overpaid_by_currency": overpaid_by_cur,
        "overpaid_try": fazla_odenen_try(groups),
        "groups_overpaid_positive": sum(1 for g in groups if g["overpaid"]),
        # Tur 10 T10B: KPI "Siparişe bağlanamadı" — aynı firma + talep no + ürünle sipariş yok (tek kazanan tanımında
        # "baglanamadi" sonucu: link_status == no_order; bölünmüş sipariş bağlı sayılır)
        "groups_no_order": sum(1 for g in groups if g["link_status"] == "no_order"),
        "groups_evrak_disi": sum(1 for g in groups if g["link_status"] == "evrak_disi"),   # 45-E2 B4: ayrı sayaç
        "groups_yetki_disi": sum(1 for g in groups if g["link_status"] == "yetki_disi"),   # Tur 49-Z: ayrı sayaç
        "top_overpaid_products": top_by_cur,
        "top_overpaid_total": top_total,
        **({"gerceklesen_tasarruf": gt} if tasarruf else {}),
        "basis": basis,
    }
