"""
Dayanak (basis) eşdeğerlik betiği — pytest bunu TOPLAMAZ (ad test_ ile başlamıyor).

Amaç: `basis` eklenmeden önceki ve sonraki analytics yanıtları, basis dışında BİREBİR aynı mı?
Çalışan bir sunucuya (bir veritabanı KOPYASI ile) bağlanır, tüm GET analytics uçlarını birkaç
filtre birleşimiyle çağırır ve anlık görüntüyü dosyaya yazar. İki görüntü karşılaştırılır:
her yerde `basis` anahtarı ve `X-Basis` başlığı ayıklanır, kalan gövde birebir eşit olmalı.

Kullanım:
  python tests/basis_esdegerlik.py snapshot --url http://127.0.0.1:9083 --db data/procurement.db --out ONCE.json
  python tests/basis_esdegerlik.py compare ONCE.json SONRA.json

Anlık görüntü MÜŞTERİ VERİSİ içerir — depo dışına (ör. %TEMP%) yazın.
"""
import argparse
import http.cookiejar
import json
import sqlite3
import sys
import urllib.error
import urllib.request

NEW_PW = "Esdeger-Sifre-2026"

LIST_ENDPOINTS = [
    "companies", "kpis", "monthly-trend", "pareto", "kraljic", "supplier-scorecard",
    "supplier-spend", "sankey", "lead-time", "risk", "supplier-segments", "payments",
    "activity-feed", "firm-discipline", "requestor-activity", "approval-process",
    "risky-suppliers", "lead-time-karne", "stock-delay", "category-spend",
]


def _opener():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def _post(op, url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    return op.open(req)


def _login(op, base, db=None):
    try:
        _post(op, base + "/api/auth/login", {"username": "admin", "password": NEW_PW})
        return
    except urllib.error.HTTPError:
        pass
    if db:   # Tur 94-C: kurulum yapılmış sayılır (kurulum öncesi yerel olmayan varsayılan hesap girişi 403)
        c = sqlite3.connect(db)
        try:
            c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('kurulum', '{\"basis\": true}')")
            c.commit()
        finally:
            c.close()
    _post(op, base + "/api/auth/login", {"username": "admin", "password": "admin123"})
    _post(op, base + "/api/auth/change-password", {"old_password": "admin123", "new_password": NEW_PW})


def _paths(db):
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    years = [r[0] for r in c.execute(
        "SELECT DISTINCT strftime('%Y', approval_date) FROM purchase_orders "
        "WHERE approval_date IS NOT NULL ORDER BY 1")]
    comps = [r[0] for r in c.execute(
        "SELECT company_id FROM purchase_orders WHERE company_id IS NOT NULL "
        "GROUP BY company_id ORDER BY COUNT(*) DESC LIMIT 2")]
    prods = [r[0] for r in c.execute(
        "SELECT product_id FROM order_items WHERE product_id IS NOT NULL "
        "GROUP BY product_id ORDER BY COUNT(*) DESC LIMIT 3")]
    orders = [r[0] for r in c.execute("SELECT id FROM purchase_orders ORDER BY id LIMIT 3")]
    c.close()
    qs = [""]
    for y in years:
        qs.append(f"?year={y}")
    for cid in comps:
        qs.append(f"?company_id={cid}")
    if years and comps:
        qs.append(f"?year={years[-1]}&company_id={comps[0]}")
    qs.append("?year=1999")  # boş dönem — sessiz sıfırlar burada görünür
    paths = [f"/api/analytics/{e}{q}" for e in LIST_ENDPOINTS for q in qs]
    paths += [f"/api/analytics/product/{p}" for p in prods] + ["/api/analytics/product/99999999"]
    paths += [f"/api/analytics/three-way-match/{o}" for o in orders]
    return paths


def snapshot(args):
    op = _opener()
    _login(op, args.url, args.db)
    out = {}
    for p in _paths(args.db):
        try:
            r = op.open(args.url + p)
            status, body, xb = r.status, json.loads(r.read()), r.headers.get("X-Basis")
        except urllib.error.HTTPError as e:
            status, body, xb = e.code, json.loads(e.read() or b"null"), e.headers.get("X-Basis")
        out[p] = {"status": status, "body": body, "x_basis": json.loads(xb) if xb else None}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print(f"{len(out)} yanit yazildi -> {args.out}")


def _strip(o):
    if isinstance(o, dict):
        return {k: _strip(v) for k, v in o.items() if k != "basis"}
    if isinstance(o, list):
        return [_strip(v) for v in o]
    return o


def _has_basis(rec):
    b = rec["body"]
    return rec["x_basis"] is not None or (isinstance(b, dict) and "basis" in b)


def compare(args):
    a = json.load(open(args.a, encoding="utf-8"))
    b = json.load(open(args.b, encoding="utf-8"))
    diffs, missing = [], []
    for p in sorted(set(a) | set(b)):
        if p not in a or p not in b:
            diffs.append((p, "yalniz bir tarafta"))
            continue
        ra, rb = a[p], b[p]
        if ra["status"] != rb["status"]:
            diffs.append((p, f"status {ra['status']} != {rb['status']}"))
        elif _strip(ra["body"]) != _strip(rb["body"]):
            diffs.append((p, "govde farkli"))
        if rb["status"] == 200 and not _has_basis(rb):
            missing.append(p)
    for p, why in diffs:
        print(f"FARK  {p}: {why}")
    for p in missing:
        print(f"BASIS YOK  {p}")
    print(f"karsilastirilan={len(set(a) & set(b))} fark={len(diffs)} basis_eksik(sonra)={len(missing)}")
    return 1 if diffs else 0


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("snapshot")
    s.add_argument("--url", required=True)
    s.add_argument("--db", required=True)
    s.add_argument("--out", required=True)
    c = sp.add_parser("compare")
    c.add_argument("a")
    c.add_argument("b")
    args = ap.parse_args()
    if args.cmd == "snapshot":
        snapshot(args)
    else:
        sys.exit(compare(args))


if __name__ == "__main__":
    main()
