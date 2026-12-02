"""
Yerel, açıklanabilir ürün kategorilendirme — dış servis / LLM çağrısı YOK.

Temel ilke 1 (evrensel sütunlar): kategori YALNIZ içeri aktarılan veriden gelir; koda sabitlenmiş
sözlük YOKTUR. Kural önceliği (ilk tutan kazanır; elle atama hepsini ezer):
  1. elle           — admin'in `PUT /api/categories/products/{id}` ile verdiği atama (güven 1.0)
  2. veri           — ürünün içe aktarılmış `malzeme_grubu` / `alt_grup` alanı (products.extra).
                      Ad veriden AYNEN alınır; alt_grup varsa iki seviye (grup → alt grup).
  3. kod-oneki      — ürün kodunun ERP hiyerarşisi: `XA.B.1.01.07.0003` → üst `XA`, alt `XA.B`.
                      Firma önekli gider kodu `02XYZ-ABC-003` → firma kodu (`02`) ATILIR,
                      üst `XYZ`, alt `XYZ-ABC`. Kodun SON parçası kalem sıra no'sudur, kategoriye girmez.
     ad-kodu        — kodu boş üründe adın içinde kod deseni aranır; yalnız veride zaten bilinen bir
                      üst önekle başlıyorsa (ya da mevcut bir ürün koduyla birebir eşleşiyorsa) kabul.
  4. anahtar-kelime — YALNIZ kullanıcı `settings.category_keywords` (JSON) tanımladıysa. Varsayılan boş.
                      Türkçe küçük harf (I→ı, İ→i) + aksan katlama ile eşleşme.

Kategori ADI: veri kategorisinde verideki değerin kendisi; kod kategorisinde KODUN KENDİSİ ("XA.B").
Kelimeden ad/anlam TAHMİN EDİLMEZ; admin yeniden adlandırabilir (`name_source = elle`).

Kalıcılık (şema değişikliği YOK):
  - `product_categories(id, name, parent_id)` + `products.category_id` — atamanın kendisi.
  - `settings['category_state']` (JSON) — {"keys": {kural-anahtarı: kategori_id},
    "manual": {ürün_id: kategori_id|null}, "renamed": [kategori_id]}.
  - Atama kaynağı / güveni SAKLANMAZ; her yanıtta kodu/adı/sözlükten yeniden hesaplanır
    (deterministik, ~4k ürün için milisaniyeler). Saklansaydı her içe aktarmada bayatlardı.
  - apply yalnız (a) kategorisi boş ya da (b) kategorisi bu modülün yönettiği (`keys` içindeki)
    ürünlere yazar; `manual` listesindekilere ve başka yoldan atanmış ("dis") ürünlere DOKUNMAZ.
"""
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from app.services.analytics.metrikler import spend_sql, rate_missing_sql

STATE_KEY = "category_state"
KEYWORDS_KEY = "category_keywords"
KOD_DERINLIK = 2          # kategori ağacında kaç kod seviyesi: üst + alt

SRC_ELLE = "elle"
SRC_VERI = "veri"         # ürünün içe aktarılmış malzeme_grubu / alt_grup alanı
SRC_KOD = "kod-oneki"
SRC_AD_KODU = "ad-kodu"
SRC_KELIME = "anahtar-kelime"
SRC_DIS = "dis"           # bu modül dışında atanmış (ör. ileride içe aktarma) — dokunulmaz
SRC_YOK = "kategorisiz"
# Analitik uçların kategorisiz/ilk-N-dışı kovası 'Diğer' adını taşır — kategori bu adları ALAMAZ,
# yoksa gerçek bir kategori 'Diğer' kovasıyla karışır (kırmızı çizgi 1).
RESERVED_NAMES = {"diğer", "bilinmeyen", "belirsiz"}

CONF = {SRC_ELLE: 1.0, SRC_VERI: 1.0, SRC_KOD: 0.95, SRC_AD_KODU: 0.8, SRC_KELIME: 0.6}
CONF_AD_KODU_BIREBIR = 0.9       # addaki kod, mevcut bir ürün koduyla birebir aynı
CONF_KELIME_CATISMA = 0.45       # ad birden çok kelime kategorisine uyuyor

# Koda sabitlenmiş sözlük YOK (Temel ilke 1). Kullanıcı isterse settings.category_keywords ile tanımlar:
# {"Kategori adı": ["kelime", "çok kelimeli ifade"], ...}
DATA_GROUP_FIELDS = ("malzeme_grubu", "alt_grup")    # importer.RECOGNIZED_FIELDS'taki kanonik anahtarlar
# Kısa (<5 harf) kelimelerde yalnız bu ekler kabul edilir: "çay" "çayı"yı tutar, "çayır"ı tutmaz.
_SUFFIXES = {"", "ı", "i", "u", "ü", "sı", "si", "su", "sü", "lar", "ler", "ları", "leri",
             "ın", "in", "un", "ün", "nın", "nin", "da", "de", "ta", "te"}


# ─── Türkçe metin ────────────────────────────────────────────────────────────

_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def tr_lower(s: str) -> str:
    """Türkçe küçük harf: 'I'→'ı', 'İ'→'i' (Python'un str.lower'ı 'İ'yi 'i̇' yapar)."""
    return (s or "").replace("I", "ı").replace("İ", "i").lower()


def fold(s: str) -> str:
    """Aksan katlama — ERP'nin ASCII büyük harf yazımı ("KOMUR") ile "kömür" eşleşsin."""
    return tr_lower(s).translate(_FOLD)


_TOKEN_RE = re.compile(r"[0-9a-zçğıöşüâîû]+")


def tokens(s: str) -> List[str]:
    return _TOKEN_RE.findall(tr_lower(s))


_SUFFIXES_F = {x.translate(_FOLD) for x in _SUFFIXES}


_SOFT = {"p": "b", "t": "d", "k": "g"}   # ünsüz yumuşaması (katlanmış): kağıt→kağıdı, kitap→kitabı


def _token_match(tok: str, kw: str) -> bool:
    if tok.startswith(kw):
        rest = tok[len(kw):]
    elif kw and kw[-1] in _SOFT and tok.startswith(kw[:-1] + _SOFT[kw[-1]])             and len(tok) > len(kw) and tok[len(kw)] in "aeiou":
        rest = tok[len(kw):]
    else:
        return False
    return len(kw) >= 5 or rest in _SUFFIXES_F


def keyword_hits(name: str, keywords: Dict[str, List[str]]) -> List[Tuple[str, str]]:
    """Adın uyduğu (kategori, kelime) çiftleri."""
    toks = [t.translate(_FOLD) for t in tokens(name)]
    hits = []
    for cat, kws in keywords.items():
        for kw in kws:
            parts = [p.translate(_FOLD) for p in tokens(kw)]
            if not parts:
                continue
            n = len(parts)
            for i in range(len(toks) - n + 1):
                if all(_token_match(toks[i + j], parts[j]) for j in range(n)):
                    hits.append((cat, kw))
                    break
    return hits


# ─── Kod ayrıştırma ──────────────────────────────────────────────────────────

_FIRM_RE = re.compile(r"^(\d{1,3})([A-Za-z]{2,})-(.+)$")
_SEG_RE = re.compile(r"[A-Z0-9]+")


@dataclass(frozen=True)
class CodeParse:
    group: Tuple[str, ...]       # kategoriye giren parçalar (son parça hariç), BÜYÜK harf
    sep: str                     # anahtar ayırıcısı ('.' ya da '-')
    firm: Optional[str]          # atılan firma öneki (bilgi amaçlı)

    def key(self, depth: int) -> str:
        return self.sep.join(self.group[:depth])

    def path(self, depth: int = KOD_DERINLIK) -> List[str]:
        return [self.sep.join(self.group[:i]) for i in range(1, min(depth, len(self.group)) + 1)]


def parse_code(code: Optional[str]) -> Optional[CodeParse]:
    """Hiyerarşik ERP kodu → kategori parçaları. Tek parçalı / harfsiz kod → None (hiyerarşi yok)."""
    s = (code or "").strip()
    if not s:
        return None
    m = _FIRM_RE.match(s)
    if m:
        firm, sep = m.group(1), "-"
        segs = [m.group(2)] + re.split(r"[.\-]", m.group(3))
    else:
        firm = None
        if "." in s:
            sep = "."
        elif "-" in s:
            sep = "-"
        else:
            return None
        segs = re.split(r"[.\-]", s)
    segs = [x.strip().upper() for x in segs]
    if len(segs) < 2 or not all(_SEG_RE.fullmatch(x) for x in segs):
        return None
    if not any(re.search("[A-Z]", x) for x in segs):
        return None                          # "10.20.30" gibi sayı/ölçü dizisi kod sayılmaz
    return CodeParse(tuple(segs[:-1]), sep, firm)


_NAME_CODE_RE = re.compile(r"(?<![\w.\-])[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)+(?![\w\-]|\.\w)")


def name_codes(name: str) -> List[str]:
    return _NAME_CODE_RE.findall(name or "")


# ─── Sınıflandırma ───────────────────────────────────────────────────────────

@dataclass
class Assignment:
    source: str
    confidence: float
    path: List[str]              # kural anahtarları, üstten alta: ["kod:XA", "kod:XA.B"]
    evidence: str = ""           # hangi önek / kelime (ürün adı/kodu DEĞİL)
    labels: List[str] = field(default_factory=list)   # veri kategorisinde path'e karşılık gelen yazım


def build_index(products: Iterable[Tuple[int, Optional[str], str]]):
    """Veriden bilinen üst önekler ve normalize kodlar — ad-kodu kuralının koruması."""
    tops, codes = set(), set()
    for _pid, code, _name in products:
        cp = parse_code(code)
        if cp:
            tops.add(cp.group[0])
            codes.add(code.strip().upper())
    return tops, codes


def _clean(v) -> Optional[str]:
    if v is None:
        return None
    s = re.sub(r"\s+", " ", str(v)).strip()
    return s or None


def data_groups(extra) -> List[str]:
    """products.extra (JSON metin ya da dict) → [malzeme_grubu, alt_grup] (boşlar atılır, ad AYNEN)."""
    if isinstance(extra, str):
        try:
            extra = json.loads(extra)
        except ValueError:
            return []
    if not isinstance(extra, dict):
        return []
    return [g for g in (_clean(extra.get(f)) for f in DATA_GROUP_FIELDS) if g]


def _grp_key(parts: Sequence[str]) -> str:
    # JSON dizisi: ad içinde ayırıcı geçse de iki farklı yol aynı anahtara düşmez.
    # Anahtar Türkçe küçük harfle: "Sarf", " SARF ", "sarf" TEK kategori (ad = ilk görülen yazım).
    return "grp:" + json.dumps([tr_lower(p) for p in parts], ensure_ascii=False)


def key_label(rule_key: str, labels: Optional[Dict[str, str]] = None) -> str:
    """Kural anahtarının görünen adı: grp → verideki (ilk görülen) yazım, kod → kodun kendisi,
    kw → kullanıcının verdiği ad."""
    if labels and rule_key in labels:
        return labels[rule_key]
    if rule_key.startswith("grp:"):
        return json.loads(rule_key[4:])[-1]
    return rule_key[rule_key.index(":") + 1:]


def classify(code: Optional[str], name: str, known_tops: set, known_codes: set,
             keywords: Dict[str, List[str]], extra=None) -> Optional[Assignment]:
    groups = data_groups(extra)
    if groups:
        path = [_grp_key(groups[:i]) for i in range(1, len(groups) + 1)]
        return Assignment(SRC_VERI, CONF[SRC_VERI], path, " / ".join(groups), list(groups))
    cp = parse_code(code)
    if cp:
        return Assignment(SRC_KOD, CONF[SRC_KOD], ["kod:" + k for k in cp.path()], cp.key(KOD_DERINLIK))
    if not (code or "").strip():
        for tok in name_codes(name):
            ncp = parse_code(tok)
            if not ncp:
                continue
            exact = tok.strip().upper() in known_codes
            if exact or ncp.group[0] in known_tops:
                conf = CONF_AD_KODU_BIREBIR if exact else CONF[SRC_AD_KODU]
                return Assignment(SRC_AD_KODU, conf, ["kod:" + k for k in ncp.path()], ncp.key(KOD_DERINLIK))
    hits = keyword_hits(name, keywords)
    if hits:
        # en uzun (en belirgin) kelime kazanır; eşitlikte sözlük sırası
        order = {c: i for i, c in enumerate(keywords)}
        cat, kw = sorted(hits, key=lambda h: (-len(h[1]), order[h[0]]))[0]
        conf = CONF[SRC_KELIME] if len({h[0] for h in hits}) == 1 else CONF_KELIME_CATISMA
        return Assignment(SRC_KELIME, conf, ["kw:" + cat], kw)
    return None


def name_source_of(rule_key: Optional[str]) -> str:
    if not rule_key:
        return "dis"
    if rule_key.startswith("grp:"):
        return SRC_VERI
    if rule_key.startswith("kod:"):
        return "kod"
    return SRC_KELIME


# ─── Durum (settings JSON) ───────────────────────────────────────────────────

class StateError(Exception):
    pass


def load_state(conn) -> dict:
    row = conn.execute("SELECT value FROM settings WHERE key=?", (STATE_KEY,)).fetchone()
    if not row or not row[0]:
        return {"keys": {}, "manual": {}, "renamed": []}
    try:
        st = json.loads(row[0])
        assert isinstance(st.get("keys", {}), dict) and isinstance(st.get("manual", {}), dict)
        assert isinstance(st.get("renamed", []), list)
    except Exception as e:  # bozuk durum = elle atamalar okunamaz → yazma YAPILMAZ
        raise StateError("Kategori durumu (settings.category_state) okunamadı") from e
    return {"keys": dict(st.get("keys", {})), "manual": dict(st.get("manual", {})),
            "renamed": list(st.get("renamed", []))}


def save_state(conn, st: dict) -> None:
    conn.execute(
        "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (STATE_KEY, json.dumps(st, ensure_ascii=False, sort_keys=True)))


def load_keywords(conn) -> Tuple[Dict[str, List[str]], Optional[str]]:
    row = conn.execute("SELECT value FROM settings WHERE key=?", (KEYWORDS_KEY,)).fetchone()
    if not row or not row[0]:
        return {}, None                       # varsayılan: sözlük YOK
    try:
        kw = json.loads(row[0])
        assert isinstance(kw, dict)
        assert all(isinstance(k, str) and k.strip() and isinstance(v, list)
                   and all(isinstance(x, str) and x.strip() for x in v) for k, v in kw.items())
        return kw, None
    except Exception:
        return {}, "settings.category_keywords geçersiz JSON — anahtar kelime kuralı uygulanmadı"


# ─── Plan: apply'ın ne yapacağı (suggest ve GET de aynı planı okur) ──────────

# Kur çevrimi ORTAK kuraldan (metrikler.spend_sql — Tur 4 M1b): eski COALESCE(exchange_rate, 1.0) kalkanı
# kursuz döviz tutarını TL gibi topluyordu. Kursuz satır tutara girmez, missing_rate'te sayılır.
_SPEND = spend_sql()


@dataclass
class Plan:
    state: dict
    keywords: Dict[str, List[str]]
    warning: Optional[str]
    products: Dict[int, dict]                      # id → {code,name,category_id}
    spend: Dict[int, float]
    basis: dict
    total_spend: Optional[float]
    final: Dict[int, Tuple[Optional[str], Optional[int], str, float]] = field(default_factory=dict)
    # final[pid] = (leaf_key|None, mevcut kategori id|None, kaynak, güven) — apply SONRASI durum
    paths: Dict[str, List[str]] = field(default_factory=dict)       # leaf_key → path
    labels: Dict[str, str] = field(default_factory=dict)            # grp anahtarı → ilk görülen yazım
    members: Dict[str, List[int]] = field(default_factory=lambda: defaultdict(list))


def spend_by_product(conn):
    rows = conn.execute(f"""
        SELECT oi.product_id AS pid, SUM({_SPEND}) AS spend, COUNT(oi.id) AS n,
               SUM(CASE WHEN oi.amount_excl_tax IS NULL THEN 1 ELSE 0 END) AS missing_amount,
               SUM(CASE WHEN {rate_missing_sql()} THEN 1 ELSE 0 END) AS missing_rate
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        GROUP BY oi.product_id
    """).fetchall()
    spend, basis = {}, {"item_count": 0, "missing_amount_items": 0, "missing_rate_items": 0,
                        "unknown_product_items": 0, "unknown_product_spend": None}
    total = None
    for r in rows:
        basis["item_count"] += r["n"]
        basis["missing_amount_items"] += r["missing_amount"] or 0
        basis["missing_rate_items"] += r["missing_rate"] or 0
        if r["spend"] is not None:
            total = (total or 0.0) + r["spend"]
        if r["pid"] is None:
            basis["unknown_product_items"] = r["n"]
            basis["unknown_product_spend"] = r["spend"]
        else:
            spend[r["pid"]] = r["spend"] or 0.0
    return spend, basis, total


def make_plan(conn) -> Plan:
    state = load_state(conn)
    keywords, warning = load_keywords(conn)
    prods = {r["id"]: dict(r) for r in conn.execute(
        "SELECT id, code, name, category_id, extra FROM products ORDER BY id")}
    spend, basis, total = spend_by_product(conn)
    plan = Plan(state, keywords, warning, prods, spend, basis, total)

    existing = {r[0] for r in conn.execute("SELECT id FROM product_categories")}
    managed = {cid for cid in state["keys"].values() if cid in existing}
    manual = {int(k): v for k, v in state["manual"].items()}
    tops, codes = build_index((p["id"], p["code"], p["name"]) for p in prods.values())

    for pid, p in prods.items():
        cur = p["category_id"]
        if pid in manual:
            plan.final[pid] = (None, manual[pid], SRC_ELLE, CONF[SRC_ELLE])
            continue
        if cur is not None and cur not in managed:
            plan.final[pid] = (None, cur, SRC_DIS, 1.0)
            continue
        a = classify(p["code"], p["name"], tops, codes, keywords, p["extra"])
        if a is None:
            plan.final[pid] = (None, None, SRC_YOK, 0.0)
            continue
        leaf = a.path[-1]
        plan.paths[leaf] = a.path
        for k, lb in zip(a.path, a.labels):
            plan.labels.setdefault(k, lb)
        for k in a.path:
            plan.members[k].append(pid)
        plan.final[pid] = (leaf, None, a.source, a.confidence)
    return plan


def pct(part, total):
    return round(100.0 * part / total, 2) if total else None


def suggest(conn) -> dict:
    """Kuru çalıştırma — DB'ye YAZMAZ."""
    plan = make_plan(conn)
    st = plan.state
    names = {r[0]: r[1] for r in conn.execute("SELECT id, name FROM product_categories")}
    tot = plan.total_spend
    by_src = defaultdict(lambda: {"products": 0, "spend": 0.0})
    cats = {}
    would_change = 0
    unc_products, unc_spend = 0, 0.0
    for pid, (leaf, cid, src, conf) in plan.final.items():
        s = plan.spend.get(pid, 0.0)
        by_src[src]["products"] += 1
        by_src[src]["spend"] += s
        if leaf is None and cid is None:          # elle "kategorisiz" kilidi de buraya düşer
            unc_products += 1
            unc_spend += s
        if leaf:
            c = cats.setdefault(leaf, {"key": key_label(leaf, plan.labels), "rule_key": leaf,
                                       "parent_key": (key_label(plan.paths[leaf][-2], plan.labels)
                                                      if len(plan.paths[leaf]) > 1 else None),
                                       "sources": Counter(), "products": 0, "spend": 0.0,
                                       "min_confidence": 1.0})
            c["products"] += 1
            c["spend"] += s
            c["sources"][src] += 1
            c["min_confidence"] = min(c["min_confidence"], conf)
            target = st["keys"].get(leaf)
            if target not in names or plan.products[pid]["category_id"] != target:
                would_change += 1
        elif src == SRC_YOK and plan.products[pid]["category_id"] is not None:
            would_change += 1
    unk = plan.basis["unknown_product_spend"] or 0.0
    out_cats = []
    for leaf, c in cats.items():
        cid = st["keys"].get(leaf)
        exists = cid in names
        nm = names[cid] if exists else key_label(leaf, plan.labels)
        out_cats.append({"key": c["key"], "rule_key": leaf, "parent_key": c["parent_key"],
                         "category_id": cid if exists else None, "name": nm,
                         "name_source": "elle" if exists and cid in st["renamed"] else name_source_of(leaf),
                         "products": c["products"], "spend": c["spend"], "spend_pct": pct(c["spend"], tot),
                         "sources": dict(c["sources"]), "min_confidence": c["min_confidence"]})
    out_cats.sort(key=lambda x: -(x["spend"] or 0))
    n = len(plan.products)
    covered_products = n - unc_products
    covered_spend = sum(plan.spend.values()) - unc_spend
    all_keys = {k for path in plan.paths.values() for k in path}
    return {
        "dry_run": True,
        "products": n,
        "total_spend": tot,
        "by_source": {k: {"products": v["products"], "spend": v["spend"],
                          "products_pct": pct(v["products"], n), "spend_pct": pct(v["spend"], tot)}
                      for k, v in by_src.items()},
        "coverage": {"products": covered_products, "products_pct": pct(covered_products, n),
                     "spend": covered_spend, "spend_pct": pct(covered_spend, tot)},
        "uncategorized": {"products": unc_products,
                          "spend": unc_spend + unk,
                          "spend_pct": pct(unc_spend + unk, tot),
                          "includes_unknown_product_spend": unk},
        "category_count": {"total": len(all_keys), "leaf": len(out_cats),
                           "top_level": len({path[0] for path in plan.paths.values()}),
                           "sub": len({path[1] for path in plan.paths.values() if len(path) > 1})},
        "would_change": would_change,
        "categories": out_cats,
        "keywords_warning": plan.warning,
        "basis": plan.basis,
    }


def apply(conn) -> dict:
    """Planı yazar. Elle atanmış ve dışarıdan atanmış ürünlere dokunmaz. Tek işlem (transaction)."""
    plan = make_plan(conn)
    st = plan.state
    existing = {r[0]: r[1] for r in conn.execute("SELECT id, name FROM product_categories")}
    renamed = set(st["renamed"])
    used_names = set(existing.values())

    def taken(nm: str) -> bool:
        return nm in used_names or tr_lower(nm) in RESERVED_NAMES
    created = renamed_auto = 0

    def ensure(key: str, parent_id: Optional[int]) -> int:
        nonlocal created, renamed_auto
        cid = st["keys"].get(key)
        nm = key_label(key, plan.labels)            # veriden / koddan AYNEN — kelimeden ad tahmini yok
        if cid in existing:
            if cid not in renamed and existing[cid] != nm and not taken(nm):
                conn.execute("UPDATE product_categories SET name=?, parent_id=? WHERE id=?", (nm, parent_id, cid))
                used_names.discard(existing[cid]); used_names.add(nm); existing[cid] = nm
                renamed_auto += 1
            else:
                conn.execute("UPDATE product_categories SET parent_id=? WHERE id=?", (parent_id, cid))
            return cid
        base, i = nm, 2
        if taken(nm) and parent_id is not None:     # aynı alt grup adı iki üst grupta: "Sarf (Kimyasal)"
            nm = f"{base} ({existing[parent_id]})"
            base = nm
        while taken(nm):                            # 'Diğer'le ya da elle verilmiş adla çakışmasın
            nm = f"{base} ({i})"; i += 1
        cur = conn.execute("INSERT INTO product_categories(name, parent_id) VALUES(?,?)", (nm, parent_id))
        cid = cur.lastrowid
        st["keys"][key] = cid
        existing[cid] = nm
        used_names.add(nm)
        created += 1
        return cid

    leaf_ids = {}
    for leaf, path in sorted(plan.paths.items()):
        parent = None
        for k in path:
            parent = ensure(k, parent)
        leaf_ids[leaf] = parent

    changed = cleared = 0
    for pid, (leaf, _cid, src, _conf) in plan.final.items():
        if src in (SRC_ELLE, SRC_DIS):
            continue
        target = leaf_ids.get(leaf) if leaf else None
        if plan.products[pid]["category_id"] != target:
            conn.execute("UPDATE products SET category_id=? WHERE id=?", (target, pid))
            changed += 1
            if target is None:
                cleared += 1
    save_state(conn, st)
    by_source = Counter(v[2] for v in plan.final.values())
    unc = sum(1 for v in plan.final.values() if v[0] is None and v[1] is None)
    return {"applied": True, "products": len(plan.products),
            "by_source": dict(by_source), "uncategorized": unc,
            "products_changed": changed, "products_cleared": cleared,
            "categories_created": created, "categories_auto_renamed": renamed_auto,
            "manual_kept": sum(1 for v in plan.final.values() if v[2] == SRC_ELLE),
            "foreign_kept": sum(1 for v in plan.final.values() if v[2] == SRC_DIS),
            "keywords_warning": plan.warning}


def tree(conn) -> dict:
    plan = make_plan(conn)
    st = plan.state
    managed = {v: k for k, v in st["keys"].items()}
    renamed = set(st["renamed"])
    cats = {r["id"]: {"id": r["id"], "name": r["name"], "parent_id": r["parent_id"],
                      "rule_key": managed.get(r["id"]),
                      "kind": ("veri" if managed.get(r["id"], "").startswith("grp:") else
                               "kod-oneki" if managed.get(r["id"], "").startswith("kod:") else
                               "anahtar-kelime" if managed.get(r["id"], "").startswith("kw:") else "dis"),
                      "name_source": "elle" if r["id"] in renamed else name_source_of(managed.get(r["id"])),
                      "products": 0, "spend": 0.0, "manual_products": 0, "children": []}
            for r in conn.execute("SELECT id, name, parent_id FROM product_categories")}
    unc_products, unc_spend = 0, plan.basis["unknown_product_spend"] or 0.0
    manual = {int(k) for k in st["manual"]}
    for pid, p in plan.products.items():
        s = plan.spend.get(pid, 0.0)
        c = cats.get(p["category_id"])
        if c is None:
            unc_products += 1
            unc_spend += s
            continue
        c["products"] += 1
        c["spend"] += s
        if pid in manual:
            c["manual_products"] += 1
    roots = []
    for c in cats.values():
        par = cats.get(c["parent_id"])
        (par["children"] if par and par is not c else roots).append(c)

    def roll(node, seen):
        if node["id"] in seen:
            return 0, 0.0
        seen.add(node["id"])
        tp, ts = node["products"], node["spend"]
        for ch in sorted(node["children"], key=lambda x: -x["spend"]):
            p_, s_ = roll(ch, seen)
            tp += p_; ts += s_
        node["children"].sort(key=lambda x: -x["total_spend"])
        node["total_products"], node["total_spend"] = tp, ts
        node["total_spend_pct"] = pct(ts, plan.total_spend)
        return tp, ts

    seen = set()
    for r in roots:
        roll(r, seen)
    roots.sort(key=lambda x: -x["total_spend"])
    # apply bekleyen değişiklik sayısı (sözlük değiştiyse ya da yeni ürün geldiyse)
    pending = 0
    for pid, (leaf, _c, src, _cf) in plan.final.items():
        if src in (SRC_ELLE, SRC_DIS):
            continue
        target = st["keys"].get(leaf) if leaf else None
        if (leaf and target not in cats) or plan.products[pid]["category_id"] != target:
            pending += 1
    return {"tree": roots,
            "uncategorized": {"products": unc_products, "spend": unc_spend,
                              "spend_pct": pct(unc_spend, plan.total_spend)},
            "total_spend": plan.total_spend, "products": len(plan.products),
            # elle atama sayısı GÖRÜNEN ürünler üzerinden (firma yetkisi: başka firmanın ürünü sayılmaz)
            "manual_assignments": sum(1 for k in st["manual"] if int(k) in plan.products),
            "pending_changes": pending,
            "keywords_warning": plan.warning, "basis": plan.basis}


def rename(conn, cat_id: int, name: str) -> dict:
    st = load_state(conn)
    if not conn.execute("SELECT 1 FROM product_categories WHERE id=?", (cat_id,)).fetchone():
        raise LookupError("Kategori bulunamadı")
    if tr_lower(name) in RESERVED_NAMES:
        raise ValueError("Bu ad analiz ekranlarında kategorisiz kovası için ayrılmış")
    clash = conn.execute("SELECT 1 FROM product_categories WHERE name=? AND id<>?", (name, cat_id)).fetchone()
    if clash:
        raise ValueError("Bu adda başka bir kategori var")
    conn.execute("UPDATE product_categories SET name=? WHERE id=?", (name, cat_id))
    if cat_id not in st["renamed"]:
        st["renamed"].append(cat_id)
    save_state(conn, st)
    return {"ok": True, "id": cat_id, "name": name, "name_source": "elle"}


def assign_manual(conn, product_id: int, category_id: Optional[int], release: bool) -> dict:
    st = load_state(conn)
    if not conn.execute("SELECT 1 FROM products WHERE id=?", (product_id,)).fetchone():
        raise LookupError("Ürün bulunamadı")
    if release:
        # Kilit kalkar; ürün apply'a kadar kategorisiz görünür (eski elle kategori sessizce sürmez)
        st["manual"].pop(str(product_id), None)
        conn.execute("UPDATE products SET category_id=NULL WHERE id=?", (product_id,))
        save_state(conn, st)
        return {"ok": True, "product_id": product_id, "category_id": None, "source": None,
                "note": "Elle kilit kaldırıldı; otomatik kategori bir sonraki apply'da atanır"}
    if category_id is not None and not conn.execute(
            "SELECT 1 FROM product_categories WHERE id=?", (category_id,)).fetchone():
        raise ValueError("Kategori bulunamadı")
    conn.execute("UPDATE products SET category_id=? WHERE id=?", (category_id, product_id))
    st["manual"][str(product_id)] = category_id
    save_state(conn, st)
    return {"ok": True, "product_id": product_id, "category_id": category_id, "source": SRC_ELLE}


# ─── Tur 18E4: kategori oluştur / sil / toplu elle atama ───────────────────────────────────────────────────────────
# Ad kuralı rename ile AYNI (ayrılmış ad yok, çakışma yok); ad kullanıcıdan gelir — koda sabit ad yok (ilke 1).

def _ad_denetle(conn, name: str, haric: Optional[int] = None) -> None:
    if tr_lower(name) in RESERVED_NAMES:
        raise ValueError("Bu ad analiz ekranlarında kategorisiz kovası için ayrılmış")
    if conn.execute("SELECT 1 FROM product_categories WHERE name=? AND id IS NOT ?", (name, haric)).fetchone():
        raise ValueError("Bu adda başka bir kategori var")


def create(conn, name: str, parent_id: Optional[int]) -> dict:
    """Elle kategori. Kural anahtarı YOK (kind = dis): apply bu kategoriye atanmış ürünlere dokunmaz."""
    st = load_state(conn)
    _ad_denetle(conn, name)
    if parent_id is not None and not conn.execute(
            "SELECT 1 FROM product_categories WHERE id=?", (parent_id,)).fetchone():
        raise ValueError("Üst kategori bulunamadı")
    cid = conn.execute("INSERT INTO product_categories(name, parent_id) VALUES(?,?)", (name, parent_id)).lastrowid
    st["renamed"].append(cid)                       # adı elle verildi (name_source = elle)
    save_state(conn, st)
    return {"ok": True, "id": cid, "name": name, "parent_id": parent_id, "name_source": "elle"}


def delete(conn, cat_id: int) -> dict:
    """Kategoriyi siler. Doğrudan ürünleri KATEGORİSİZ'e düşer (elle kilitleri kalkar: bir sonraki apply kural
    bulursa atar); alt kategoriler silinenin üstüne bağlanır (hiyerarşi kopmaz, alt kategori ürünleri yerinde kalır).
    Kural yönetimindeki kategori (veri/kod) apply yeniden çalışınca veriden yeniden oluşabilir — yanıtta bildirilir."""
    st = load_state(conn)
    row = conn.execute("SELECT id, name, parent_id FROM product_categories WHERE id=?", (cat_id,)).fetchone()
    if row is None:
        raise LookupError("Kategori bulunamadı")
    urun = conn.execute("SELECT COUNT(*) FROM products WHERE category_id=?", (cat_id,)).fetchone()[0]
    alt = conn.execute("SELECT COUNT(*) FROM product_categories WHERE parent_id=?", (cat_id,)).fetchone()[0]
    conn.execute("UPDATE product_categories SET parent_id=? WHERE parent_id=?", (row["parent_id"], cat_id))
    conn.execute("UPDATE products SET category_id=NULL WHERE category_id=?", (cat_id,))
    elle = [k for k, v in st["manual"].items() if v == cat_id]
    for k in elle:
        st["manual"].pop(k)
    kurallar = [k for k, v in st["keys"].items() if v == cat_id]
    for k in kurallar:
        st["keys"].pop(k)
    st["renamed"] = [c for c in st["renamed"] if c != cat_id]
    conn.execute("DELETE FROM product_categories WHERE id=?", (cat_id,))
    save_state(conn, st)
    return {"ok": True, "id": cat_id, "name": row["name"], "kategorisiz_kalan_urun": urun,
            "elle_kilidi_kalkan": len(elle), "ust_kategoriye_baglanan_alt": alt,
            "kuraldan_yeniden_olusabilir": bool(kurallar)}


def assign_bulk(conn, product_ids: List[int], category_id: Optional[int]) -> dict:
    """Seçimden toplu elle atama (assign_manual'ın çoklusu, tek işlem). Bulunmayan ürün ayrı sayılır."""
    st = load_state(conn)
    if category_id is not None and not conn.execute(
            "SELECT 1 FROM product_categories WHERE id=?", (category_id,)).fetchone():
        raise ValueError("Kategori bulunamadı")
    ids = list(dict.fromkeys(product_ids))
    var: set = set()
    for i in range(0, len(ids), 900):
        part = ids[i:i + 900]
        var |= {r[0] for r in conn.execute(
            f"SELECT id FROM products WHERE id IN ({','.join('?' * len(part))})", part)}
    yaz = [p for p in ids if p in var]
    conn.executemany("UPDATE products SET category_id=? WHERE id=?", [(category_id, p) for p in yaz])
    for p in yaz:
        st["manual"][str(p)] = category_id
    save_state(conn, st)
    return {"ok": True, "category_id": category_id, "atanan": len(yaz), "bulunamayan": len(ids) - len(yaz)}
