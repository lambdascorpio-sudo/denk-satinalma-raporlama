"""
SQLite veritabanı bağlantısı ve şema.
Normalize edilmiş: CSD+NSD → purchase_orders+order_items
                   TLD → requisitions
                   TD  → quotes
                   BAD → ledger_balances
"""
import re
import sqlite3
import os
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Dict, FrozenSet, List, NamedTuple, Optional, Tuple

from app import config as _yapilandirma

# Veri klasörü TEK kaynak (Tur 94-B): DENK_VERI > denk.ini [program] veri_klasoru > <program>/data (geriye uyum).
# Yedekler, yüklemeler, gelen raporlar, pano özeti DB_PATH'in klasöründen türer; testler DB_PATH'i geçici dizine çevirir.
VERI_KLASORU, VERI_KAYNAGI = _yapilandirma.veri_klasoru_coz()
DB_PATH = os.path.join(VERI_KLASORU, 'procurement.db')

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- ─── Referans tablolar ────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS companies (
    id          INTEGER PRIMARY KEY,
    code        TEXT    NOT NULL UNIQUE,
    name        TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS suppliers (
    id              INTEGER PRIMARY KEY,
    vkn             TEXT    UNIQUE,
    supplier_code   TEXT,
    name            TEXT    NOT NULL,
    country         TEXT    DEFAULT 'TR',
    is_group_co     INTEGER DEFAULT 0   -- grup şirketi mi?
);

CREATE TABLE IF NOT EXISTS product_categories (
    id          INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL,
    parent_id   INTEGER REFERENCES product_categories(id)
);

CREATE TABLE IF NOT EXISTS products (
    id          INTEGER PRIMARY KEY,
    code        TEXT,
    name        TEXT    NOT NULL,
    category_id INTEGER REFERENCES product_categories(id),
    unit        TEXT
);

-- ─── Satınalma siparişleri (CSD + NSD birleşik) ───────────────────────────────
-- T29A: ham UNIQUE(order_no, company_id, source) YOK — aynı numara farklı sipariş tipinde ayrı belgedir. Tekillik:
-- ux_po_order_key (company_id, source, order_key); order_key tipi taşır (kimlik.siparis_anahtari). Eski DB: goc_t29a.

CREATE TABLE IF NOT EXISTS purchase_orders (
    id              INTEGER PRIMARY KEY,
    order_no        TEXT    NOT NULL,
    company_id      INTEGER NOT NULL REFERENCES companies(id),
    supplier_id     INTEGER REFERENCES suppliers(id),
    request_date    TEXT,   -- ISO date
    approval_date   TEXT,   -- ISO date
    approval_to_order_days INTEGER,
    order_type      TEXT,   -- PO001 / PO003 / PO006 vb.
    payment_terms   TEXT,
    payment_method  TEXT,
    currency        TEXT    DEFAULT 'TRY',
    exchange_rate   REAL    DEFAULT 1.0,
    source          TEXT    NOT NULL DEFAULT 'SA',  -- T16B: anlamsız, sabit 'SA' (eski 'SD' göçte çevrildi; sütun geri alma için duruyor)
    approval_info   TEXT,
    internal_req_no TEXT,
    rfq_no          TEXT,
    requestor       TEXT
);

CREATE TABLE IF NOT EXISTS order_items (
    id                  INTEGER PRIMARY KEY,
    order_id            INTEGER NOT NULL REFERENCES purchase_orders(id) ON DELETE CASCADE,
    product_id          INTEGER REFERENCES products(id),
    quantity            REAL,
    unit                TEXT,
    unit_price          REAL,
    amount_excl_tax     REAL,
    amount_incl_tax     REAL,
    delivery_status     TEXT,  -- 'OK' | 'Kısmen' | 'Hiç' | 'Fazla'
    invoice_status      TEXT,  -- 'OK' | 'Kısmen' | 'Hiç'
    received_qty        REAL,
    stock_entry_date    TEXT,
    waybill_no          TEXT,
    invoice_date        TEXT,
    req_no              TEXT,
    rfq_no              TEXT
);

-- ─── Talepler (TLD) ───────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS requisitions (
    id              INTEGER PRIMARY KEY,
    req_no          TEXT    NOT NULL,
    company_id      INTEGER NOT NULL REFERENCES companies(id),
    product_id      INTEGER REFERENCES products(id),
    quantity        REAL,
    unit            TEXT,
    currency        TEXT,
    request_date    TEXT,
    requestor       TEXT,
    dept            TEXT,
    req_type        TEXT,
    notes           TEXT,
    UNIQUE(req_no, company_id)
);

-- ─── Teklifler (TD) ───────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS quotes (
    id              INTEGER PRIMARY KEY,
    rfq_no          TEXT,
    internal_req_no TEXT,
    supplier_id     INTEGER REFERENCES suppliers(id),
    company_id      INTEGER REFERENCES companies(id),
    product_id      INTEGER REFERENCES products(id),
    price           REAL,
    quantity        REAL,
    unit            TEXT,
    currency        TEXT,
    quote_date      TEXT,
    notes           TEXT
);

-- ─── Borç/Alacak (BAD) ────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS ledger_balances (
    id              INTEGER PRIMARY KEY,
    supplier_id     INTEGER REFERENCES suppliers(id),
    company_id      INTEGER REFERENCES companies(id),
    cari_code       TEXT,
    debt            REAL    DEFAULT 0,
    credit          REAL    DEFAULT 0,
    balance         REAL    DEFAULT 0,
    currency        TEXT    DEFAULT 'TRY',
    debt_tl         REAL    DEFAULT 0,
    credit_tl       REAL    DEFAULT 0,
    balance_tl      REAL    DEFAULT 0,
    period          TEXT,   -- 'latest' veya ISO date
    UNIQUE(cari_code, company_id)
);

-- ─── Import şablonları (sütun eşleme) ────────────────────────────────────────

CREATE TABLE IF NOT EXISTS import_templates (
    id          INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL,
    data_type   TEXT    NOT NULL,  -- 'orders' | 'requisitions' | 'quotes' | 'ledger' (eski orders_sa/sd → orders, T16B)
    mapping     TEXT    NOT NULL,  -- JSON: {"order_no": 3, "supplier_name": 8, ...}
    header_row  INTEGER DEFAULT 0,
    skip_rows   INTEGER DEFAULT 0,
    created_at  TEXT    DEFAULT (datetime('now')),
    UNIQUE(name, data_type)
);

-- ─── Takip listesi ───────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS watchlist (
    id          INTEGER PRIMARY KEY,
    entity_type TEXT    NOT NULL,  -- 'supplier' | 'product' | 'order'
    entity_id   INTEGER NOT NULL,
    note        TEXT,
    created_at  TEXT    DEFAULT (datetime('now')),
    UNIQUE(entity_type, entity_id)
);

-- ─── Uygulama ayarları ───────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS settings (
    key     TEXT PRIMARY KEY,
    value   TEXT
);

-- ─── İndeksler ───────────────────────────────────────────────────────────────

CREATE INDEX IF NOT EXISTS idx_orders_supplier    ON purchase_orders(supplier_id);
CREATE INDEX IF NOT EXISTS idx_orders_company     ON purchase_orders(company_id);
CREATE INDEX IF NOT EXISTS idx_orders_approval    ON purchase_orders(approval_date);
CREATE INDEX IF NOT EXISTS idx_items_order        ON order_items(order_id);
CREATE INDEX IF NOT EXISTS idx_items_product      ON order_items(product_id);
CREATE INDEX IF NOT EXISTS idx_items_inv_date     ON order_items(invoice_date);
CREATE INDEX IF NOT EXISTS idx_req_company        ON requisitions(company_id);
CREATE INDEX IF NOT EXISTS idx_quotes_supplier    ON quotes(supplier_id);
CREATE INDEX IF NOT EXISTS idx_ledger_supplier    ON ledger_balances(supplier_id);

-- Kullanicilar & Oturumlar

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    username      TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    salt          TEXT    NOT NULL,
    role          TEXT    NOT NULL DEFAULT 'viewer',
    is_active     INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT    DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sessions (
    token       TEXT    PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at  TEXT    DEFAULT (datetime('now')),
    expires_at  TEXT    NOT NULL
);
"""


# ─── Firma bazlı yetki: bağlantı düzeyinde satır süzgeci ─────────────────────────
# İstek başında `auth.firma_kapsami` bağımlılığı kullanıcının izinli firma kümesini buraya koyar
# (None = tüm firmalar: yönetici / "tüm firmalar" izleyicisi / istek dışı iç kod). Küme doluysa
# get_db() her bağlantıya veri tablolarını GÖLGELEYEN geçici görünümler (TEMP VIEW) kurar: SQLite
# nitelendirilmemiş tablo adını önce `temp` şemasında arar, yani `FROM purchase_orders` yazan HER
# sorgu (po_filter kullanmayanlar dahil) yalnız izinli firmaların satırlarını görür. Yeni uç yazan
# kimse süzgeci hatırlamak zorunda değildir; detektör: tests/test_firma_yetki_detektor.py.
_IZINLI: ContextVar = ContextVar("denk_izinli_firmalar", default=None)
# Sütun bazlı veri yetkisi (Tur 5 F): ((alan, (değer…)), …) — sıralı, hashlenebilir; () = kısıt yok.
# Firma yetkisiyle AYNI yoldan uygulanır: gölge görünümler (aşağıda) + filters.po_filter. Yönetici her zaman ().
_SUTUN: ContextVar = ContextVar("denk_sutun_kurallari", default=())


# Tur 53-P5: profilde `kisi.satinalmaci_adi` KAPALI → True. Gölge `purchase_orders` görünümü satınalmacı adını NULL'lar
# (`buyer` + serbest alan `extra.satinalmaci` / `extra.buyer`) ve serbest alan kaydı bu anahtarları göstermez: ham SQL ile
# `po.buyer` okuyan HER uç (liste, çekmece, Ekip, rapor, arama dizini, Excel) adı veritabanından alamaz. Alanın yanıttan
# çıkarılması (anahtar/sütun hiç yok) uçlarda; bu katman ikinci kilit. Yönetici her zaman False. Varsayılan False =
# istek dışı iç kod (içe aktarma, ısıtma) tam kapsam.
_SATINALMACI_GIZLI: ContextVar = ContextVar("denk_satinalmaci_gizli", default=False)
SATINALMACI_EXTRA_ANAHTARLARI = ("satinalmaci", "buyer")     # filters.SERBEST_KISI_ANAHTARLARI ile aynı


# Tur 53-P6 (kullanıcı S2=B): rolde "Siparişler: yalnız kendi" → kullanıcıya bağlı ERP satınalmacı adlarının kümesi
# (normalleşmiş; filters.bosluk_kirp). None = tümü (bugünkü davranış). Küme verilince gölge `purchase_orders` görünümü
# yalnız satınalmacısı (BUYER_SQL: `buyer`, boşsa eski `extra.satinalmaci`) bu adlardan biri olan siparişleri gösterir;
# kalem / tedarikçi / ürün / kategori / serbest alan kaydı firma kapsamındaki gibi görünen siparişten türer. Ad
# gizlemesinden (P5) bağımsızdır: koşul ANA tablonun ham sütununda çalışır, görünümün NULL'ladığı ad değil.
_SIPARIS_KENDI: ContextVar = ContextVar("denk_siparis_kendi", default=None)
_KORU = object()


# Tur 77 (tesis yetkisi, tasarım D): None = kısıtsız; TesisKapsami = yalnız `ids` tesisleri + `atanmamis_firmalar`daki
# tesisi boş kayıtlar. Firma / sütun / "yalnız kendi" ile AYNI yoldan: gölge görünümler + filters.po_filter. Etkin.tesisler
# derler (yetki_profili.tesis_kapsami_derle), Yönetici her zaman None. Satırı olmayan firmada hiçbir şey görünmez.
class TesisKapsami(NamedTuple):
    ids: FrozenSet[int]
    atanmamis_firmalar: FrozenSet[int]


_TESIS: ContextVar = ContextVar("denk_tesis_kapsami", default=None)


def _tesis_normalle(kapsam) -> Optional[TesisKapsami]:
    if kapsam is None:
        return None
    ids, atanmamis = kapsam
    return TesisKapsami(frozenset(int(i) for i in ids), frozenset(int(i) for i in atanmamis))


def tesis_kapsami_ayarla(kapsam) -> None:
    _TESIS.set(_tesis_normalle(kapsam))


def aktif_tesis() -> Optional[TesisKapsami]:
    return _TESIS.get()


def _tesis_liste(kume, params: Optional[List]) -> str:
    """`params` yoksa int'e zorlanmış sabit metin (görünüm parametre alamaz); varsa `?` yer tutucuları + değerler."""
    degerler = sorted(int(i) for i in kume)
    if params is None:
        return ",".join(str(i) for i in degerler)
    params.extend(degerler)
    return ",".join("?" * len(degerler))


def tesis_kalem_yuklemi(tesis: TesisKapsami, ai: str = "ai", params: Optional[List] = None) -> str:
    """K(ai): sipariş kalemi görünür mü — tesisi kapsamda ya da tesisi boş ve siparişin firması "atanmamış" açık."""
    parca = []
    if tesis.ids:
        parca.append(f"{ai}.tesis_id IN ({_tesis_liste(tesis.ids, params)})")
    if tesis.atanmamis_firmalar:
        parca.append(f"({ai}.tesis_id IS NULL AND {ai}.order_id IN (SELECT id FROM main.purchase_orders "
                     f"WHERE company_id IN ({_tesis_liste(tesis.atanmamis_firmalar, params)})))")
    return " OR ".join(parca) or "0"


def tesis_siparis_yuklemi(tesis: TesisKapsami, x: str = "x", params: Optional[List] = None) -> str:
    """Sipariş görünür mü: en az bir kalemi görünür (S1=A: belgenin ortak başlığı görünür, kalemleri K süzer); kalemsiz
    sipariş yalnız firması "atanmamış" açıkken."""
    if not tesis.ids and not tesis.atanmamis_firmalar:
        return "0"
    parca = [f"{x}.id IN (SELECT ai.order_id FROM main.order_items ai WHERE {tesis_kalem_yuklemi(tesis, 'ai', params)})"]
    if tesis.atanmamis_firmalar:
        parca.append(f"({x}.company_id IN ({_tesis_liste(tesis.atanmamis_firmalar, params)}) AND NOT EXISTS "
                     f"(SELECT 1 FROM main.order_items ai0 WHERE ai0.order_id = {x}.id))")
    return "(" + " OR ".join(parca) + ")"


def _tesis_satir_yuklemi(tesis: TesisKapsami, x: str = "x") -> str:
    """Teklif satırı (S2=A): tesisi kapsamda ya da tesisi boş ve firması "atanmamış" açık."""
    parca = []
    if tesis.ids:
        parca.append(f"{x}.tesis_id IN ({_tesis_liste(tesis.ids, None)})")
    if tesis.atanmamis_firmalar:
        parca.append(f"({x}.tesis_id IS NULL AND {x}.company_id IN ({_tesis_liste(tesis.atanmamis_firmalar, None)}))")
    return "(" + " OR ".join(parca) + ")" if parca else "0"


def _tesis_talep_yuklemi(tesis: TesisKapsami, x: str = "x") -> str:
    """Talep başlığı: teklif kuralı + karışık talep (S1=A, sipariş emsali): kapsamda kalemi olan karışık talebin başlığı
    görünür; başlığın başka tesise ait olabilecek alanları `tesis_baslik_maskeleri` ile boş döner. "Atanmamış" açıkken tesisi
    boş başlık da görünür; karışık başlık bu yoldan yalnız boş kalemi varsa (o kalem görünür, başlığını bulur) ya da TÜM
    tesisli kalemleri kapsamdaysa geçer."""
    parca = []
    if tesis.ids:
        L = _tesis_liste(tesis.ids, None)
        parca.append(f"{x}.tesis_id IN ({L})")
        parca.append(f"({x}.tesis_id IS NULL AND {x}.id IN (SELECT ri1.requisition_id FROM main.requisition_items ri1 "
                     f"WHERE ri1.tesis_id IN ({L})))")
    if tesis.atanmamis_firmalar:
        disari = f" AND ri0.tesis_id NOT IN ({_tesis_liste(tesis.ids, None)})" if tesis.ids else ""
        parca.append(f"({x}.tesis_id IS NULL AND {x}.company_id IN ({_tesis_liste(tesis.atanmamis_firmalar, None)}) AND "
                     f"(COALESCE({x}.tesis_durumu, '') <> 'karisik' OR NOT EXISTS (SELECT 1 FROM main.requisition_items "
                     f"ri0 WHERE ri0.requisition_id = {x}.id AND ri0.tesis_id IS NOT NULL{disari}) OR EXISTS (SELECT 1 FROM "
                     f"main.requisition_items ri3 WHERE ri3.requisition_id = {x}.id AND ri3.tesis_id IS NULL)))")
    return "(" + " OR ".join(parca) + ")" if parca else "0"


def _tesis_talep_kalem_yuklemi(tesis: TesisKapsami, ri: str = "ri") -> str:
    """Talep kalemi (S2=A): tesisi kapsamda. Tesisi boş kalem yalnız iki durumda: (a) firması "atanmamış" açık ve başlığı
    başka tesise bağlı değil; (b) başlık `bagli_siparis` kaynaklı ve tesisi kapsamda. Başka tesisin talebinin boş kalemi
    "atanmamış" sayılıp sızmaz."""
    parca, bos = [], []
    L = _tesis_liste(tesis.ids, None)
    if tesis.ids:
        parca.append(f"{ri}.tesis_id IN ({L})")
        bos.append(f"(y.tesis_kaynak = 'bagli_siparis' AND y.tesis_id IN ({L}))")
    if tesis.atanmamis_firmalar:
        baslik = f"y.tesis_id IS NULL OR y.tesis_id IN ({L})" if tesis.ids else "y.tesis_id IS NULL"
        bos.append(f"(y.company_id IN ({_tesis_liste(tesis.atanmamis_firmalar, None)}) AND ({baslik}))")
    if bos:
        parca.append(f"({ri}.tesis_id IS NULL AND {ri}.requisition_id IN (SELECT y.id FROM main.requisitions y "
                     f"WHERE {' OR '.join(bos)}))")
    return " OR ".join(parca) or "0"


def _tesis_talep_eksik_yuklemi(tesis: TesisKapsami, x: str = "x") -> str:
    """Başlığı tesissiz ve kullanıcının tesisiyle ya da açık "atanmamış" kapsamıyla örtülmeyen kalemi olan talep. Başlığın
    kalemden gelen alanı başka kaleme ait olabilir. `IN` boş tesiste NULL verir: COALESCE olmadan satır kaçar."""
    k = []
    if tesis.ids:
        k.append(f"ri2.tesis_id IN ({_tesis_liste(tesis.ids, None)})")
    if tesis.atanmamis_firmalar:
        k.append(f"(ri2.tesis_id IS NULL AND {x}.company_id IN ({_tesis_liste(tesis.atanmamis_firmalar, None)}))")
    return (f"({x}.tesis_id IS NULL AND EXISTS (SELECT 1 FROM main.requisition_items ri2 WHERE ri2.requisition_id = {x}.id "
            f"AND COALESCE({' OR '.join(k) or '0'}, 0) = 0))")


def _tesis_siparis_eksik_yuklemi(tesis: TesisKapsami, x: str = "x") -> str:
    """Başlığı tesissiz ve görünmeyen kalemi olan sipariş (tesisli başlıkta tüm kalemler o tesistedir, alt sorgu çalışmaz)."""
    return (f"({x}.tesis_id IS NULL AND EXISTS (SELECT 1 FROM main.order_items ai1 WHERE ai1.order_id = {x}.id "
            f"AND COALESCE({tesis_kalem_yuklemi(tesis, 'ai1')}, 0) = 0))")


# Sipariş başlığının kalemden gelebilen alanı → karşılaştırılan kalem sütunu. İçe aktarma bu alanları kalemlerin en sık
# değerinden yazar; yalnız görünen bir kalemde aynı değer varsa kullanıcıya aittir (tasarım satır 212-222, KAPI kararı).
_TESIS_SIPARIS_KALEMDEN = {"internal_req_no": "internal_req_no", "internal_req_key": "internal_req_no",
                           "rfq_no": "rfq_no", "rfq_key": "rfq_no"}
# Kalem karşılığı olmayan sipariş başlığı alanı: içe aktarma tüm kalemlerin en sık değerini yazar, kaynağı bilinmez. S1=A:
# karışıkta yalnız numara, tedarikçi, tarih, onay, tip ortaktır. Yetki yüklemleri (`siparis_kendi`, sütun kuralı) ana alana bakar.
_TESIS_SIPARIS_ORTAK_DEGIL = ("requestor", "buyer", "payment_terms", "payment_method", "approval_to_order_days")
# Talep başlığının kalemden gelen alanları: ürün/miktar/birim son satırdır, diğerleri en sık dolu, serbest alan birleşimdir
_TESIS_TALEP_KALEMDEN = ("product_id", "quantity", "unit", "notes", "extra", "requestor", "dept", "req_type", "currency")


def tesis_baslik_maskeleri(conn, gorunumler: list, tesis: TesisKapsami) -> list:
    """Tur 77 S1=A: karışık belgede kullanıcı ortak başlığı görür, başlığın başka tesisten gelebilecek alanını görmez. Görünüm
    düzeyinde: alan okuyan her yol (liste, detay, arama, ürün eşleşmesi, serbest alan kaydı) aynı maskeyi okur. Önceki görünüm
    `m` alt sorgusu olur (satınalmacı gizlemesi korunur); SQLite düzleştirir, dizin kullanımı değişmez
    (tests/test_tesis_karisik.py). Yalnız tesis kısıtında çağrılır."""
    po = _tesis_siparis_eksik_yuklemi(tesis, "m")
    k = tesis_kalem_yuklemi(tesis, "ai2")
    siparis = {c: (f"CASE WHEN {po} AND NOT EXISTS (SELECT 1 FROM main.order_items ai2 WHERE ai2.order_id = m.id AND ({k}) "
                   f"AND TRIM(ai2.{kaynak}) = TRIM(m.{kaynak})) THEN NULL ELSE m.{c} END")
               for c, kaynak in _TESIS_SIPARIS_KALEMDEN.items()}
    for c in _TESIS_SIPARIS_ORTAK_DEGIL + ("extra",):                   # serbest alan da birleşimdir, kaynağı bilinmez
        siparis[c] = f"CASE WHEN {po} THEN NULL ELSE m.{c} END"
    eksik = _tesis_talep_eksik_yuklemi(tesis, "m")
    maske = {"purchase_orders": siparis,
             "requisitions": {c: f"CASE WHEN {eksik} THEN NULL ELSE m.{c} END" for c in _TESIS_TALEP_KALEMDEN}}
    out = []
    for sql in gorunumler:
        for tablo, ifade in maske.items():
            onek = f"CREATE TEMP VIEW {tablo} AS "
            if sql.startswith(onek):
                sutunlar = [r[1] for r in conn.execute(f"PRAGMA main.table_xinfo({tablo})") if r[6] != 1]
                secim = ", ".join(f'{ifade[c]} AS "{c}"' if c in ifade else f'm."{c}"' for c in sutunlar)
                sql = f"{onek}SELECT {secim} FROM ({sql[len(onek):]}) m"
                break
        out.append(sql)
    return out


def tesis_kismi_kimlikler(conn, tur: str, kimlikler) -> set:
    """Tasarım satır 219-222: ekrandaki belgelerden yetki dışında kalemi olanlar (`tur`: siparis | talep). Tek sorgu, ana
    tablo; sonuç yalnız bittir, adet ve tutar okunmaz. Kısıt yokken sorgu yok, boş küme. Yüklem görünümle aynı: `IN` boş
    tesiste NULL verir, COALESCE olmadan görünmeyen boş kalem sayılmaz."""
    tesis = _TESIS.get()
    kimlikler = list(kimlikler)
    if tesis is None or not kimlikler:
        return set()
    L = _tesis_liste(kimlikler, None)
    if tur == "siparis":
        sql = (f"SELECT DISTINCT ai.order_id FROM main.order_items ai WHERE ai.order_id IN ({L}) "
               f"AND COALESCE({tesis_kalem_yuklemi(tesis, 'ai')}, 0) = 0")
    else:
        sql = (f"SELECT DISTINCT ri.requisition_id FROM main.requisition_items ri WHERE ri.requisition_id IN ({L}) "
               f"AND COALESCE({_tesis_talep_kalem_yuklemi(tesis, 'ri')}, 0) = 0")
    return {r[0] for r in conn.execute(sql)}


def tesis_kismi_isaretle(conn, tur: str, satirlar: list) -> list:
    """Liste satırlarına `kismi: True`; bit yoksa alan da yok (kısıt yokken yanıt birebir eskisi)."""
    kismi = tesis_kismi_kimlikler(conn, tur, {s["id"] for s in satirlar})
    return [{**s, "kismi": True} if s["id"] in kismi else s for s in satirlar] if kismi else satirlar


def tesis_atanmamis_gizli(conn, tur: str, company_id: Optional[int] = None) -> dict:
    """Liste dayanağı (KAPI kararı, S2=A): kullanıcının tesisi olan, "atanmamış"ı kapalı firmada gizlenen tesissiz teklif ya
    da talep varsa {"atanmamis_gizli": True}, yoksa {}. Sayı yok; yetkili olmayan firmaya bakılmaz. Karışık talep başlığı
    da tesissizdir ama atanmamış değildir, sayılmaz. `tur`: teklif | talep."""
    tesis = _TESIS.get()
    if tesis is None or not tesis.ids:
        return {}
    firmalar = {r[0] for r in conn.execute(
        f"SELECT company_id FROM main.tesisler WHERE id IN ({_tesis_liste(tesis.ids, None)})")} - set(tesis.atanmamis_firmalar)
    izinli = _IZINLI.get()
    if izinli is not None:
        firmalar &= {int(i) for i in izinli}
    if company_id:
        firmalar &= {int(company_id)}
    if not firmalar:
        return {}
    F = _tesis_liste(firmalar, None)
    sql = (f"SELECT 1 FROM main.quotes WHERE tesis_id IS NULL AND company_id IN ({F}) LIMIT 1" if tur == "teklif" else
           f"SELECT 1 FROM main.requisitions WHERE tesis_id IS NULL AND COALESCE(tesis_durumu, '') <> 'karisik' "
           f"AND company_id IN ({F}) LIMIT 1")
    return {"atanmamis_gizli": True} if conn.execute(sql).fetchone() else {}


def tesisli_kayit_turleri(tesis: TesisKapsami) -> FrozenSet[str]:
    """auth.kapsam_disi için: kapsamdaki firmalarda tesisli satırı (ya da "atanmamış" açık firmada herhangi bir satırı)
    olan türler ("teklif", "talep"). Yoksa o tür "yetkiniz kapsamıyor (tesis bilgisi yok)" olur; "kayıt yok" denmez."""
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute("PRAGMA busy_timeout = 5000")
        firmalar = set(tesis.atanmamis_firmalar)
        if tesis.ids:
            firmalar |= {r[0] for r in conn.execute(
                f"SELECT company_id FROM main.tesisler WHERE id IN ({_tesis_liste(tesis.ids, None)})")}
        if not firmalar:
            return frozenset()
        F = _tesis_liste(firmalar, None)
        A = _tesis_liste(tesis.atanmamis_firmalar, None)
        sorgular = {"teklif": f"SELECT 1 FROM main.quotes WHERE tesis_id IS NOT NULL AND company_id IN ({F}) LIMIT 1",
                    "talep": f"SELECT 1 FROM main.requisitions WHERE (tesis_id IS NOT NULL OR tesis_durumu = 'karisik') "
                             f"AND company_id IN ({F}) LIMIT 1"}
        atanmamis = {"teklif": f"SELECT 1 FROM main.quotes WHERE company_id IN ({A}) LIMIT 1",
                     "talep": f"SELECT 1 FROM main.requisitions WHERE company_id IN ({A}) LIMIT 1"}
        return frozenset(t for t, s in sorgular.items() if conn.execute(s).fetchone()
                         or (A and conn.execute(atanmamis[t]).fetchone()))
    finally:
        conn.close()


def siparis_kapsami_ayarla(adlar) -> None:
    _SIPARIS_KENDI.set(None if adlar is None else frozenset(str(a) for a in adlar))


def aktif_siparis_kendi() -> Optional[FrozenSet[str]]:
    return _SIPARIS_KENDI.get()


def siparis_kisitli() -> bool:
    """Sipariş kümesi kural/kapsamla daraltılmış mı (sütun kuralı, "yalnız kendi" YA DA tesis kısıtı): gölgede görünmeyen
    sipariş "yok" diye iddia edilmez; talep dönüşümü gibi var/yok sorusu ana tablodan (Tur 49-Z deseni) yanıtlanır."""
    return bool(_SUTUN.get()) or _SIPARIS_KENDI.get() is not None or _TESIS.get() is not None


def satinalmaci_kapsami_ayarla(gizli: bool) -> None:
    _SATINALMACI_GIZLI.set(bool(gizli))


def satinalmaci_gizli() -> bool:
    return _SATINALMACI_GIZLI.get()


SATINALMACI_YANIT_ANAHTARLARI = frozenset({"buyer"})


def satinalmaci_ayikla(x, anahtarlar=SATINALMACI_YANIT_ANAHTARLARI):
    """Tur 53-P5: ad gizliyse yanıt nesnesinden satınalmacı anahtarlarını (iç içe dict/list) ÇIKARIR — alan "gizli"
    diye işaretlenmez, hiç yoktur. Ad görünüyorsa nesne olduğu gibi döner (bugünkü yanıt birebir)."""
    if not _SATINALMACI_GIZLI.get():
        return x

    def yuru(v):
        if isinstance(v, dict):
            return {k: yuru(w) for k, w in v.items() if k not in anahtarlar}
        if isinstance(v, list):
            return [yuru(w) for w in v]
        return v
    return yuru(x)


def firma_kapsami_ayarla(izinli) -> None:
    _IZINLI.set(None if izinli is None else frozenset(int(i) for i in izinli))


def aktif_izinli() -> Optional[FrozenSet[int]]:
    return _IZINLI.get()


def sutun_kurallari_normalle(kurallar) -> Tuple[Tuple[str, Tuple[str, ...]], ...]:
    """[(alan, [değer…])…] → sıralı tuple. Boş değer kümeli kural KALIR (hiçbir kayıt) — kural hiçbir
    koşulda kendiliğinden genişlemez."""
    return tuple(sorted((str(a), tuple(sorted({str(v) for v in d}))) for a, d in (kurallar or ())))


def sutun_kapsami_ayarla(kurallar) -> None:
    _SUTUN.set(sutun_kurallari_normalle(kurallar))


def aktif_sutun() -> Tuple[Tuple[str, Tuple[str, ...]], ...]:
    return _SUTUN.get()


@contextmanager
def gecici_kapsam(izinli, sutun=(), satinalmaci_gizli=None, siparis_kendi=_KORU, tesis=_KORU):
    """Başka bir kullanıcının yetkisiyle GEÇİCİ kapsam (yönetici önizlemesi): blok bitince önceki kapsam döner.
    Tur 53-P5: `satinalmaci_gizli` None = isteğin değeri korunur (kapsam ASLA kendiliğinden genişlemez).
    Tur 53-P6: `siparis_kendi` verilmezse isteğin değeri korunur; None = tümü (yalnız bilerek: kapsamsız ölçüm).
    Tur 77: `tesis` verilmezse isteğin değeri korunur; None = kısıtsız (yalnız bilerek: kapsamsız ölçüm)."""
    t1 = _IZINLI.set(None if izinli is None else frozenset(int(i) for i in izinli))
    t2 = _SUTUN.set(sutun_kurallari_normalle(sutun))
    t3 = _SATINALMACI_GIZLI.set(_SATINALMACI_GIZLI.get() if satinalmaci_gizli is None else bool(satinalmaci_gizli))
    t4 = _SIPARIS_KENDI.set(_SIPARIS_KENDI.get() if siparis_kendi is _KORU else
                            (None if siparis_kendi is None else frozenset(str(a) for a in siparis_kendi)))
    t5 = _TESIS.set(_TESIS.get() if tesis is _KORU else _tesis_normalle(tesis))
    try:
        yield
    finally:
        _TESIS.reset(t5)
        _SIPARIS_KENDI.reset(t4)
        _SATINALMACI_GIZLI.reset(t3)
        _SUTUN.reset(t2)
        _IZINLI.reset(t1)


# Tur 38: firma AD katmanı — `companies` HER bağlantıda okuma görünümüdür: Kod sözlüğünde (`code_dictionary`,
# alan `firma_kodu`) adı tanımlı firmanın `name`'i o ad, tanımsızsa kayıtlı ad (içe aktarmada ad yoksa kodun kendisi).
# `code` değişmez (süzgeç/yetki/dışa aktarma kod sütunu kodla çalışır). `c.name` okuyan HER uç (firma kırılımı, çekmece,
# rapor, Excel, arama dizini) adı tek yerden alır; kısıtlı kullanıcıda görünüm zaten izinli firmalara süzülü olduğundan
# görmediği firmanın adı da yok. Yazım görünüme yapılamaz: firma yazan kod `main.companies` yazar (importer, birleştirme
# kendi bağlantısında). Sütun listesi açık: companies'e sütun eklenirse buraya da eklenir (test_t38_kod_adi sınar).
def firma_ad_gorunumu_sql(kosul: str = "") -> str:
    return ("CREATE TEMP VIEW companies AS SELECT c.id AS id, c.code AS code, COALESCE((SELECT d.label FROM "
            "main.code_dictionary d WHERE d.field = 'firma_kodu' AND d.code = c.code), c.name) AS name "
            "FROM main.companies c" + kosul)


# Tur 77 (tesis çekirdeği): tesis ad katmanı. Öncelik: panel adı > döküm açıklaması > kod. Firma kalıbıyla aynı (okuma
# görünümü, kod değişmez, yazım `main.tesisler`e); tek fark: tesis kodu tek başına kimlik olmadığından panel adı
# `code_dictionary`de değil `tesisler.ad_panel` sütunundadır. Kısıtlı kullanıcıda görünüm izinli firmalara süzülür.
def tesis_ad_gorunumu_sql(kosul: str = "") -> str:
    return ("CREATE TEMP VIEW tesisler AS SELECT t.id AS id, t.company_id AS company_id, t.tesis_kodu AS tesis_kodu, "
            "t.tesis_anahtari AS tesis_anahtari, COALESCE(NULLIF(TRIM(t.ad_panel), ''), NULLIF(TRIM(t.aciklama), ''), "
            "t.tesis_kodu) AS name FROM main.tesisler t" + kosul)


def firma_gorunumleri_sql(izinli, sutun=(), kendi=None, tesis=None) -> list:
    """İzinli firma kümesi + sütun kurallarına göre gölge görünümlerin CREATE TEMP VIEW metinleri. Firma
    kimlikleri int'e zorlanır; sütun kuralı değerleri filters.sutun_gorunum_kosullari'nda tırnaklanmış sabit
    olarak girer (görünüm parametre alamaz). Boş küme → hiçbir satır. izinli=None + kural yok → yalnız firma ad görünümü (T38).
    Sütun kuralı sipariş alanıdır: sipariş, kalemi (sipariş üzerinden), tedarikçi/ürün/kategori/serbest alan kaydı
    (görünen kayıttan türer) daralır. Tur 49-Y2 (karar 2026-10-13, karar C): teklif/talep yalnız KENDİ tablosunda
    karşılığı olan kuralla daralır (filters.KURAL_TABLO_ALANLARI; ör. sipariş tipi girmez, para birimi girer); cari
    kural varken hiç görünmez. Kısıtlı alanda değeri boş olan kayıt görünmez — fail-closed.
    Tur 53-P6: `kendi` (ad kümesi) verilirse sipariş yalnız satınalmacısı bu adlardan biriyse görünür (boş küme → hiçbir
    sipariş); teklif / talep / cari kendi tablosunda daralmaz (satınalmacı alanları yok).
    Tur 77: `tesis` (TesisKapsami) verilirse kalem K ile, sipariş "görünür kalemi var" ile, teklif / talep kendi tesisiyle
    süzülür; cari kapanır; tedarikçi, ürün, kategori, serbest alan kaydı aynı yüklemden türer. None: metinler birebir eskisi."""
    tesis = _tesis_normalle(tesis)
    if izinli is None and not sutun and kendi is None and tesis is None:
        return [firma_ad_gorunumu_sql(), tesis_ad_gorunumu_sql()]
    kos = {}
    if sutun:
        from app.filters import sutun_gorunum_kosullari   # döngüsel içe aktarmayı önler
        kos = sutun_gorunum_kosullari(sutun)
    kendi_kos = None
    if kendi is not None:
        from app.filters import kendi_siparis_kosulu      # döngüsel içe aktarmayı önler
        kendi_kos = kendi_siparis_kosulu(kendi, "x")
    L = ",".join(str(int(i)) for i in sorted(izinli)) if izinli is not None else ""
    tesis_kos = {}
    if tesis is not None:
        tesis_kos = {"purchase_orders": tesis_siparis_yuklemi(tesis, "x"), "quotes": _tesis_satir_yuklemi(tesis, "x"),
                     "requisitions": _tesis_talep_yuklemi(tesis, "x"), "ledger_balances": "0"}

    def w(tablo: str, firma_ifadesi: str, tesisli: bool = True) -> str:
        parca = []
        if izinli is not None:
            parca.append(f"{firma_ifadesi} IN ({L})")
        if tablo in kos:
            parca.append(kos[tablo])
        if tablo == "purchase_orders" and kendi_kos is not None:
            parca.append(kendi_kos)
        if tesisli and tablo in tesis_kos:
            parca.append(tesis_kos[tablo])
        return " AND ".join(parca) or "1"
    po_w = w("purchase_orders", "x.company_id")
    # Kalem kendi yüklemiyle süzülür (K): sipariş yüklemini kalem görünümünde tekrar çalıştırmaz
    po = f"SELECT x.id FROM main.purchase_orders x WHERE {w('purchase_orders', 'x.company_id', False)}"
    q_w, r_w, l_w = (w("quotes", "x.company_id"), w("requisitions", "x.company_id"),
                     w("ledger_balances", "x.company_id"))
    r_firma = w("requisitions", "x.company_id", False)
    # Kapsam yokken bu dört parça boş: görünüm metinleri birebir eskisi (tests/test_tesis_yetki_cekirdek.py)
    ai_tk, ai_on, ai_ek, ri_tk, ri_on, ri_ek = "", "", "", "", "", ""
    r_urun = ""
    if tesis is not None:
        r_urun = f" AND NOT {_tesis_talep_eksik_yuklemi(tesis, 'x')}"    # karışık başlığın ürünü başka tesisin olabilir
        ai_tk, ai_on, ai_ek = " ai", "ai.", f" AND ({tesis_kalem_yuklemi(tesis, 'ai')})"
        ri_tk, ri_on, ri_ek = " ri", "ri.", f" AND ({_tesis_talep_kalem_yuklemi(tesis, 'ri')})"
    tesis_kosul = ([f"t.company_id IN ({L})"] if izinli is not None else []) + (
        [] if tesis is None else [f"t.id IN ({_tesis_liste(tesis.ids, None)})" if tesis.ids else "0"])
    out = [firma_ad_gorunumu_sql(f" WHERE c.id IN ({L})" if izinli is not None else ""),
           tesis_ad_gorunumu_sql(" WHERE " + " AND ".join(tesis_kosul) if tesis_kosul else "")]
    return out + [
        # `+company_id`: bu terim firma indeksini SEÇTİRMEZ — tedarikçi/kimlik JOIN'leri kendi indeksini
        # kullanır (ölçüm: tedarikçi listesi 73 ms → 5 ms). Üst sorguda po_filter'ın IN terimi indeksi kullanır.
        "CREATE TEMP VIEW purchase_orders AS SELECT x.* FROM main.purchase_orders x WHERE "
        + w("purchase_orders", "+x.company_id"),
        f"CREATE TEMP VIEW order_items AS SELECT * FROM main.order_items{ai_tk} WHERE {ai_on}order_id IN ({po}){ai_ek}",
        f"CREATE TEMP VIEW requisitions AS SELECT x.* FROM main.requisitions x WHERE {r_w}",
        # Talep kalemi (Tur 13): kendi firma sütunu yok — görünen talep başlığından türer (sipariş kalemi deseni)
        f"CREATE TEMP VIEW requisition_items AS SELECT * FROM main.requisition_items{ri_tk} WHERE {ri_on}requisition_id IN ("
        f"SELECT x.id FROM main.requisitions x WHERE {r_firma}){ri_ek}",
        f"CREATE TEMP VIEW quotes AS SELECT x.* FROM main.quotes x WHERE {q_w}",
        f"CREATE TEMP VIEW ledger_balances AS SELECT x.* FROM main.ledger_balances x WHERE {l_w}",
        # Tedarikçi: izinli firmada siparişi, teklifi ya da cari kaydı olan (KAPI kabulü 2026-09-25:
        # teklif/cari de izinli firmanın KENDİ verisidir; yalnız siparişe daraltılırsa teklif ekranında
        # yalnız teklif vermiş tedarikçinin adı boş kalırdı)
        "CREATE TEMP VIEW suppliers AS SELECT * FROM main.suppliers WHERE id IN ("
        f" SELECT x.supplier_id FROM main.purchase_orders x WHERE {po_w}"
        f" UNION SELECT x.supplier_id FROM main.quotes x WHERE {q_w}"
        f" UNION SELECT x.supplier_id FROM main.ledger_balances x WHERE {l_w})",
        # Ürün: izinli firmanın sipariş kalemi, teklifi ya da talebinde geçen
        "CREATE TEMP VIEW products AS SELECT * FROM main.products WHERE id IN ("
        f" SELECT {ai_on}product_id FROM main.order_items{ai_tk} WHERE {ai_on}order_id IN ({po}){ai_ek}"
        f" UNION SELECT x.product_id FROM main.quotes x WHERE {q_w}"
        f" UNION SELECT x.product_id FROM main.requisitions x WHERE {r_w}{r_urun}"
        " UNION SELECT ri.product_id FROM main.requisition_items ri WHERE ri.requisition_id IN ("
        f"SELECT x.id FROM main.requisitions x WHERE {r_firma}){ri_ek})",
        # Kategori: görünen bir ürünün kategorisi ve onun ataları (başka firmanın veri grubundan
        # türeyen kategori adı görünmez)
        "CREATE TEMP VIEW product_categories AS WITH RECURSIVE vis(id) AS ("
        " SELECT category_id FROM temp.products WHERE category_id IS NOT NULL"
        " UNION SELECT pc.parent_id FROM main.product_categories pc JOIN vis ON pc.id = vis.id"
        " WHERE pc.parent_id IS NOT NULL)"
        " SELECT * FROM main.product_categories WHERE id IN (SELECT id FROM vis)",
        # Serbest alan kaydı: yalnız izinli kapsamda EN AZ BİR dolu değeri olan anahtar (başka firmaya
        # özgü sütun BAŞLIĞI da görünmez). `rowid` sütun olarak taşınır: dışa aktarma kayıt sırasıyla
        # (ORDER BY rowid) okur. Varlık tabloları yukarıdaki gölge görünümlerdir (temp.).
        "CREATE TEMP VIEW field_registry AS SELECT fr.rowid AS rowid, fr.* FROM main.field_registry fr"
        " WHERE " + " OR ".join(
            f"(fr.entity = '{t}' AND EXISTS (SELECT 1 FROM temp.{t} x WHERE x.extra IS NOT NULL AND"
            " (CASE WHEN json_valid(x.extra) THEN json_extract(x.extra, '$.\"' || REPLACE(fr.key, '\"', '') || '\"')"
            " END) IS NOT NULL))"
            for t in EXTRA_TABLES),
    ]


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA foreign_keys = ON")
    # Özel SQL işlevleri — TEK KAYIT NOKTASI (Tur 33-B). Detektör (tests/test_t13k_numara_anahtari.py) izinli özel
    # işlev adlarını YALNIZ buradaki create_function çağrılarından okur; başka yerde kayıt = kırmızı. Şema değil, işlev.
    from app.services.arama import sql_skor           # Tur 33-A: ara_skor() — arama katlaması
    conn.create_function("ara_skor", -1, sql_skor, deterministic=True)
    from app.services.tablo_filtre import tf_kosul    # Mesaj 30: tablo filtresi koşulu (TEK kural: tablo_filtre.uyar)
    conn.create_function("tf_kosul", 3, tf_kosul, deterministic=True)
    gorunumler = firma_gorunumleri_sql(_IZINLI.get(), _SUTUN.get(), _SIPARIS_KENDI.get(), _TESIS.get())
    if _SATINALMACI_GIZLI.get():
        gorunumler = satinalmaci_gizli_gorunumler(conn, gorunumler)
    if _TESIS.get() is not None:
        gorunumler = tesis_baslik_maskeleri(conn, gorunumler, _TESIS.get())
    for sql in gorunumler:
        conn.execute(sql)
    return conn


def satinalmaci_gizli_gorunumler(conn, gorunumler: list) -> list:
    """Tur 53-P5: gölge görünüm listesine satınalmacı adı gizlemesini uygular. `purchase_orders` görünümü (yoksa tam
    kapsamlı olarak kurulur) `SELECT x.*` yerine açık sütun listesiyle: `buyer` → NULL, `extra` → satınalmacı serbest
    anahtarları çıkarılmış JSON. `field_registry` görünümü bu anahtarları sipariş varlığı için göstermez. Diğer görünümler
    `main.purchase_orders` üzerinden yalnız kimlik/firma okur — ad taşımaz."""
    # table_xinfo: üretilmiş sütunlar (donem_tarihi) da listelenir (table_info göstermez); hidden=1 sanal tablo gizlisi
    sutunlar = [r[1] for r in conn.execute("PRAGMA main.table_xinfo(purchase_orders)") if r[6] != 1]
    anahtar = ", ".join(f"'$.\"{k}\"'" for k in SATINALMACI_EXTRA_ANAHTARLARI)
    secim = ", ".join(
        "NULL AS buyer" if c == "buyer" else
        (f"CASE WHEN json_valid(x.extra) THEN json_remove(x.extra, {anahtar}) ELSE x.extra END AS extra"
         if c == "extra" else f'x."{c}"') for c in sutunlar)
    onek = "CREATE TEMP VIEW purchase_orders AS SELECT x.* FROM main.purchase_orders x WHERE "
    out, po_var, fr_var = [], False, False
    for sql in gorunumler:
        if sql.startswith(onek):
            sql, po_var = f"CREATE TEMP VIEW purchase_orders AS SELECT {secim} FROM main.purchase_orders x WHERE "                 + sql[len(onek):], True
        elif sql.startswith("CREATE TEMP VIEW field_registry AS"):
            fr_var = True
        out.append(sql)
    if not po_var:
        out.append(f"CREATE TEMP VIEW purchase_orders AS SELECT {secim} FROM main.purchase_orders x")
    kosul = ("NOT (fr.entity = 'purchase_orders' AND fr.key IN ("
             + ", ".join(f"'{k}'" for k in SATINALMACI_EXTRA_ANAHTARLARI) + "))")
    if fr_var:
        out = [f"CREATE TEMP VIEW field_registry AS SELECT * FROM ({s[len('CREATE TEMP VIEW field_registry AS '):]}) "
               f"fr WHERE {kosul}" if s.startswith("CREATE TEMP VIEW field_registry AS") else s for s in out]
    else:
        out.append(f"CREATE TEMP VIEW field_registry AS SELECT fr.rowid AS rowid, fr.* FROM main.field_registry fr "
                   f"WHERE {kosul}")
    return out


DEFAULT_ADMIN_PASSWORD = "admin123"

# ERP'nin "boş tarih" yer tutucusu (01.01.1975). importer.MIN_REAL_DATE ile aynı eşik.
MIN_REAL_DATE = "1990-01-01"
_DATE_COLUMNS = {
    "purchase_orders": ("request_date", "approval_date", "order_date"),
    "order_items":     ("stock_entry_date", "invoice_date", "promised_date", "closed_date"),
    "requisitions":    ("request_date",),
    "quotes":          ("quote_date",),
}


SURUM_AYARI = "program_surumu"          # settings anahtarı: veritabanını en son açan program sürümü (şema değil)


def program_surumu() -> str:
    """app/surum.py SURUM; dosya/değer yoksa "0"."""
    try:
        from app import surum as _surum
    except ImportError:
        return "0"
    return str(getattr(_surum, "SURUM", "") or "0")


def _kayitli_surum() -> Optional[str]:
    conn = sqlite3.connect(DB_PATH)
    try:
        satir = conn.execute("SELECT value FROM settings WHERE key = ?", (SURUM_AYARI,)).fetchone()
    except sqlite3.OperationalError:          # settings tablosu yok (çok eski veritabanı)
        satir = None
    finally:
        conn.close()
    return satir[0] if satir else None


def _veri_var_mi() -> bool:
    conn = sqlite3.connect(DB_PATH)
    try:
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone() is not None
    finally:
        conn.close()


GUNCELLEME_YEDEK_ONEKI = "guncelleme-oncesi-"
GUNCELLEME_YEDEK_ADET = 3


def guncelleme_oncesi_yedek(surum: str) -> Optional[str]:
    """Program açılışında: veritabanını en son açan sürüm bugünkünden farklıysa göçten (_migrate) ÖNCE tam yedek.
    Yeni kurulum (dosya yok / tablo yok) ve aynı sürüm → yedek yok. Yedek alınamazsa program BAŞLAMAZ (veri
    değişmeden durur). Dönen: yedek dosyasının adı ya da None."""
    if not os.path.isfile(DB_PATH) or not _veri_var_mi():
        return None
    eski = _kayitli_surum()
    if eski == surum:
        return None
    from app.services import backup as _yedek          # döngüsel içe aktarma: yalnız açılışta
    try:
        ad = _yedek.create_backup(f"{GUNCELLEME_YEDEK_ONEKI}{eski or 'ilk'}")["name"]
    except _yedek.BackupError as e:
        raise RuntimeError(f"Güncelleme öncesi yedek alınamadı ({e}) — veritabanı değiştirilmedi, "
                           f"program başlatılmadı. Veri klasörü: {os.path.dirname(DB_PATH)}") from e
    # birikmesin: yalnız bu önekli yedeklerin en yeni GUNCELLEME_YEDEK_ADET tanesi kalır (diğer yedeklere dokunulmaz).
    # Az önce alınan yedek sıralamadan bağımsız KORUNUR (saat geri alınmışsa eski yedekler "daha yeni" görünür);
    # kalan kontenjan diğerlerinin en yenilerine.
    eskiler = [b["name"] for b in _yedek.list_backups()
               if b["reason"].startswith(GUNCELLEME_YEDEK_ONEKI) and b["name"] != ad]
    for eski_ad in eskiler[GUNCELLEME_YEDEK_ADET - 1:]:
        try:
            os.remove(os.path.join(_yedek.backup_dir(), eski_ad))
        except OSError:
            pass                                          # silinemeyen, bir sonraki sürüm geçişinde yeniden denenir
    return ad


def init_db(program_acilisi: bool = False):
    """program_acilisi=True yalnız uygulama açılışında (main.lifespan): sürüm değiştiyse göçten önce yedek.
    Her çağrı sonunda bugünkü sürüm settings'e yazılır (geri dönüş eski değeri getirse de açılışta boş yedek olmaz)."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    surum = program_surumu()
    if program_acilisi:
        guncelleme_oncesi_yedek(surum)
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    _migrate(conn)
    _clean_placeholder_dates(conn)
    reconcile_field_registry(conn)      # açılış + geri dönüş (restore_backup → init_db) sonrası
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)", (SURUM_AYARI, surum))
    conn.commit()
    conn.close()
    _ensure_default_admin()


# Evrensel sütunlar (Temel ilke 1): eşlenmeyen / tanınan isteğe bağlı sütunlar bu varlıkların
# `extra` alanına JSON nesnesi olarak yazılır — iş alanı yapısı şemaya sütun olarak SABİTLENMEZ.
EXTRA_TABLES = ("purchase_orders", "order_items", "products", "quotes", "requisitions", "ledger_balances")

# Satır kaynağı (Tur 11 T11D, şema onaylı 2026-09-28): satırı SON yazan yüklemenin import_runs.id'si.
# Yeniden eşleme "bu yüklemenin yazdığı satır" ile "sonraki bir yüklemenin değiştirdiği satır"ı buradan ayırır.
# Kalem (order_items) damga taşımaz: kalemler yalnız siparişleriyle birlikte yeniden yazılır (KalemYenileme) —
# siparişin damgası kalemlerinin de kaynağıdır. Ürün/tedarikçi/firma ortak kayıttır, damga taşımaz.
# NULL = kaynağı bilinmiyor (bu sütundan önce yazılmış satır ya da kayıtsız iç çağrı).
KAYNAK_DAMGALI_TABLOLAR = ("purchase_orders", "requisitions", "quotes", "ledger_balances")

FIELD_REGISTRY_SQL = """
CREATE TABLE IF NOT EXISTS field_registry (
    key         TEXT PRIMARY KEY,   -- extra JSON'undaki kararlı anahtar
    label       TEXT NOT NULL,      -- ilk görülen orijinal sütun başlığı
    entity      TEXT NOT NULL,      -- purchase_orders | order_items | products | quotes
    source      TEXT NOT NULL,      -- 'serbest' (eşlenmemiş sütun) | 'taninan' (tanınan alan)
    first_seen  TEXT,
    last_seen   TEXT
)
"""


# Yükleme kaydı (YOL-HARITASI "Entegrasyon temeli"): önizleme HARİÇ her uygulama — kuru çalıştırma dahil
# (dry_run=1) — bir satır olur. Kuru çalıştırmada veri tabloları yazılmaz; YALNIZ bu kayıt yazılır.
IMPORT_RUNS_SQL = """
CREATE TABLE IF NOT EXISTS import_runs (
    id          INTEGER PRIMARY KEY,
    ts          TEXT    NOT NULL DEFAULT (datetime('now')),
    kaynak_tur  TEXT    NOT NULL,   -- excel | csv | pano | sql
    kaynak_ad   TEXT,               -- dosya adı / 'pano' / bağlantı adı (sır İÇERMEZ)
    data_type   TEXT    NOT NULL,   -- orders … | zenginlestirme:<tablo>
    mode        TEXT,               -- merge | replace | çakışma kararı (zenginleştirme)
    dry_run     INTEGER NOT NULL DEFAULT 0,
    satir       INTEGER,
    eklenen     INTEGER,
    guncellenen INTEGER,
    atlanan     INTEGER,
    hata        INTEGER,
    kalite      TEXT,               -- JSON: kalite raporu / zenginleştirme özeti
    yedek_ad    TEXT,
    kullanici   TEXT
)
"""


def _migrate(conn):
    """Eski veritabanlarına eksik sütun/tabloları ekler (idempotent; mevcut veriye dokunmaz)."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    if "must_change_password" not in cols:
        conn.execute(
            "ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0"
        )
    for table in EXTRA_TABLES:
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if "extra" not in cols:
            # Varsayılan NULL: ALTER TABLE yalnız şemayı değiştirir, mevcut satırlar yeniden yazılmaz
            conn.execute(f"ALTER TABLE {table} ADD COLUMN extra TEXT")
    conn.execute(FIELD_REGISTRY_SQL)
    conn.execute(IMPORT_RUNS_SQL)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_import_runs_ts ON import_runs(ts)")
    # Geçmiş yüklemeyi yeniden eşleme (Tur 11 T11D, şema onaylı 2026-09-28). Varsayılan NULL: ALTER TABLE
    # mevcut satırları yeniden yazmaz; eski yüklemeler "kaynak dosya saklanmamış" olarak görünür.
    #   esleme       — JSON: uygulamayı birebir yeniden üretecek parametreler (eşleme, veri türü, başlık satırı,
    #                  atlanan satır, sayfa, mod, match_key, pano binlik kararı, yedek kurlar, serbest alan bayrağı)
    #   kaynak_dosya — data/yuklemeler/ altında saklanan dosyanın GÖRELİ adı (<run_id>-<güvenli ad>); budanınca NULL
    #   onceki_run_id — yeniden eşleme kaydının bağlı olduğu önceki yükleme (normal yüklemede NULL)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(import_runs)")}
    for col, tur in (("esleme", "TEXT"), ("kaynak_dosya", "TEXT"), ("onceki_run_id", "INTEGER")):
        if col not in cols:
            conn.execute(f"ALTER TABLE import_runs ADD COLUMN {col} {tur}")
    for table in KAYNAK_DAMGALI_TABLOLAR:
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if "import_run_id" not in cols:
            # Yabancı anahtar YOK: yükleme kaydı geri dönüşte korunur (backup.PRESERVED_TABLES), veri geri döner —
            # iki taraf bağımsız yaşar; damga yalnız karşılaştırma içindir.
            conn.execute(f"ALTER TABLE {table} ADD COLUMN import_run_id INTEGER")

    # Denetim kaydı (2026-09-25, şema onaylı). user_id'de yabancı anahtar YOK: kullanıcı
    # silinse de kaydı kalır. Geri dönüşte yedekteki hâline dönmez (backup.PRESERVED_TABLES).
    conn.execute(
        "CREATE TABLE IF NOT EXISTS audit_log ("
        " id       INTEGER PRIMARY KEY,"
        " ts       TEXT    NOT NULL DEFAULT (datetime('now')),"
        " user_id  INTEGER,"
        " username TEXT,"
        " ip       TEXT,"
        " action   TEXT    NOT NULL,"
        " target   TEXT,"
        " detail   TEXT,"
        " ok       INTEGER NOT NULL DEFAULT 1)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_ts     ON audit_log(ts)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_log(action)")

    # İçe aktarma kimlik aramaları (Tur 4, şema onaylı 2026-09-26): ürün kodu/adı ve tedarikçi adı
    # indekssizdi, her satır tabloyu tarıyordu (M5 profili). Yalnız indeks — veri ve sütun değişmez.
    conn.execute("CREATE INDEX IF NOT EXISTS idx_products_code  ON products(code)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_products_name  ON products(name)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_suppliers_name ON suppliers(name)")

    # Firma bazlı yetki (2026-09-25, şema onaylı). all_companies=1 → izleyici tüm firmaları
    # görür; 0 → yalnız user_companies'teki firmalar (hiç satır yoksa HİÇBİR veri). Yönetici rolü
    # her zaman tümünü görür (bayrağa bakılmaz). Sütun İLK eklendiğinde mevcut kullanıcılar 1 alır
    # (bugünkü davranış bozulmaz); sonradan açılan kullanıcının varsayılanı 0 (yönetici seçer).
    cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    if "all_companies" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN all_companies INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE users SET all_companies=1")
    # CASCADE: firma silinirse (Tüm Veriler silme) izin de düşer — yeniden içe aktarmada aynı
    # kimliği alan BAŞKA firmaya izin kaymaz. Geri dönüşte tablo korunur (backup.PRESERVED_TABLES).
    conn.execute(
        "CREATE TABLE IF NOT EXISTS user_companies ("
        " user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,"
        " company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,"
        " PRIMARY KEY(user_id, company_id))"
    )

    # Kayıtlı görünümler (Tur 5 D, şema onaylı — Tur 5). Görünüm YETKİ TAŞIMAZ: yalnız durum (firma,
    # yıl, alan süzgeçleri, sekme) JSON'u; açan kullanıcı kendi yetkisiyle görür. Kullanıcı silinirse
    # görünümleri de düşer (CASCADE). Kullanıcı verisidir: geri dönüşte korunur (backup.PRESERVED_TABLES).
    conn.execute(
        "CREATE TABLE IF NOT EXISTS saved_views ("
        " id         INTEGER PRIMARY KEY,"
        " user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,"
        " name       TEXT    NOT NULL,"
        " screen     TEXT    NOT NULL,"
        " state      TEXT    NOT NULL,"
        " shared     INTEGER NOT NULL DEFAULT 0,"
        " created_at TEXT    NOT NULL DEFAULT (datetime('now')),"
        " updated_at TEXT    NOT NULL DEFAULT (datetime('now')),"
        " UNIQUE(user_id, screen, name))"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_saved_views_screen ON saved_views(screen, shared)")

    # Kayıtlı raporlar (Tur 5 D3b, şema onaylı — Tur 5; saved_views deseni). Rapor YETKİ TAŞIMAZ: tanım
    # JSON'u (taban, boyut/ölçü adları — beyaz listeden, süzgeç KODLA) saklanır; çalıştıran kendi yetkisiyle görür.
    # Kullanıcı silinirse raporları düşer (CASCADE). Kullanıcı verisidir: geri dönüşte korunur (backup.PRESERVED_TABLES).
    conn.execute(
        "CREATE TABLE IF NOT EXISTS saved_reports ("
        " id          INTEGER PRIMARY KEY,"
        " user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,"
        " name        TEXT    NOT NULL,"
        " base        TEXT    NOT NULL,"
        " definition  TEXT    NOT NULL,"
        " shared      INTEGER NOT NULL DEFAULT 0,"
        " last_run_at TEXT,"
        " created_at  TEXT    NOT NULL DEFAULT (datetime('now')),"
        " updated_at  TEXT    NOT NULL DEFAULT (datetime('now')),"
        " UNIQUE(user_id, name))"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_saved_reports_shared ON saved_reports(shared)")

    # Kod sözlüğü (Tur 5 F, şema onaylı — Tur 5): ham kod → okunur ad. Alan = süzgeç alanı adı
    # (`evrak_tipi` ya da `alan:<anahtar>`); hangi alanın sözlüğü olacağı KULLANICIDAN gelir (koda sabit liste
    # yok). Kodu değiştirmez, yalnız adlandırır. Geri dönüşte korunur (backup.PRESERVED_TABLES).
    conn.execute(
        "CREATE TABLE IF NOT EXISTS code_dictionary ("
        " field      TEXT NOT NULL,"
        " code       TEXT NOT NULL,"
        " label      TEXT NOT NULL,"
        " updated_at TEXT NOT NULL DEFAULT (datetime('now')),"
        " PRIMARY KEY(field, code))"
    )
    # Sütun bazlı veri yetkisi (Tur 5 F, şema onaylı — Tur 5): izleyicinin alan başına izinli değer
    # kümesi. Bir alanın satırları = o alanın kuralı (değerleri VEYA); alanlar arası ve firma yetkisiyle VE.
    # Değer KOD metnidir (kimlik değil) → geri dönüş/yeniden içe aktarmada başka kayda kaymaz. Kullanıcı
    # silinirse kuralı düşer. Geri dönüşte korunur (backup.PRESERVED_TABLES).
    conn.execute(
        "CREATE TABLE IF NOT EXISTS user_field_rules ("
        " user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,"
        " field   TEXT    NOT NULL,"
        " value   TEXT    NOT NULL,"
        " PRIMARY KEY(user_id, field, value))"
    )

    # Bulgular (Tur 5 Dalga 3, şema onaylı — Tur 5; KAPI kararı KARAR-DALGA3.md). Bulgu = kural × kapsam
    # (dönem + firma + alan süzgeci özeti); kimlik = kural + kapsam karması (kararlı). Durum yalnız yönetici eylemiyle
    # değişir; ERP'ye hiçbir şey yazılmaz. Atanan kullanıcı silinirse atama boşalır (SET NULL), durum kalır.
    # finding_history audit_log gibidir: kullanıcıya yabancı anahtar YOK, kullanıcı silinse de kayıt ve adı kalır.
    # İkisi de kullanıcı verisidir: geri dönüşte korunur (backup.PRESERVED_TABLES).
    conn.execute(
        "CREATE TABLE IF NOT EXISTS finding_state ("
        " kimlik     TEXT    PRIMARY KEY,"
        " kural      TEXT    NOT NULL,"
        " kapsam     TEXT    NOT NULL,"
        " durum      TEXT    NOT NULL DEFAULT 'acik'"
        "            CHECK (durum IN ('acik', 'isaretli', 'kapatildi', 'yeniden_acildi')),"
        " atanan_id  INTEGER REFERENCES users(id) ON DELETE SET NULL,"
        " neden      TEXT    CHECK (neden IS NULL OR neden IN ('beklenen', 'veri_hatasi', 'incelendi_islem_yok')),"
        " zaman      TEXT    NOT NULL DEFAULT (datetime('now')))"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_finding_state_kural ON finding_state(kural)")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS finding_history ("
        " id            INTEGER PRIMARY KEY,"
        " ts            TEXT    NOT NULL DEFAULT (datetime('now')),"
        " kimlik        TEXT    NOT NULL,"
        " kural         TEXT    NOT NULL,"
        " user_id       INTEGER,"
        " username      TEXT,"
        " eylem         TEXT    NOT NULL,"
        " onceki_durum  TEXT,"
        " yeni_durum    TEXT,"
        " detail        TEXT)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_finding_history_kimlik ON finding_history(kimlik, id)")
    _kayitli_liste_migrate(conn)
    _veri_duzeltme_migrate(conn)
    goc_t15b_takma_ad(conn)
    goc_t24a_siparis_tarihi(conn)
    goc_t29a_siparis_kimligi(conn)
    goc_t30a_teklif_kur(conn)
    goc_t31a_satinalmaci(conn)
    # Tur 32-A: yetki profilleri (Mesaj 22) — kullanıcının veri kapsamı + ekranları TEK kaynak: profil. Yeni tablolar
    # (CREATE IF NOT EXISTS) + users.profile_id; profilsiz kullanıcı bugünkü etkin yetkisini BİREBİR koruyan profile
    # atanır (yedek "goc-t32a", SAVEPOINT, idempotent). Eski user_companies/user_field_rules yalnız göçte okunur.
    # Geri dönüşte korunur (backup.PRESERVED_TABLES). Ayrıntı: app/yetki_profili.py, docs/YETKI-API.md.
    from app import yetki_profili
    yetki_profili.goc_t32a(conn)
    # Tur 77 (tesis çekirdeği): yalnız ekleme; doldurma yok, tüm kayıtlar NULL = atanmamış (docs/tesis/SEMA-YETKI-TASARIMI.md F)
    goc_tesis(conn)
    # Tur 80-A: grup VKN listesi + yüklemenin firma başına döküm aralığı (yalnız ekleme, doldurma yok: eski kayıt NULL)
    goc_t80a(conn)
    # Raporlar 3/3 (Mesaj 28; karar 2026-10-04 şema onaylı): rapor_paylasim + rapor_zamanlama + gelen_raporlar.
    # Eski saved_reports.shared=1 → "Tüm kullanıcılar" paylaşımı BİREBİR (yedek "goc-r3", SAVEPOINT, idempotent).
    # Geri dönüşte korunur (backup.PRESERVED_TABLES). Ayrıntı: app/services/rapor_paylasim.py.
    from app.services import rapor_paylasim
    rapor_paylasim.goc_r3(conn)
    # Veri girişi (karar 2026-10-04, şema onaylı) — BİLEREK EN SONDA, ayrı fonksiyon (paralel dalların göç sırası
    # çakışmasın): fatura birim fiyatı + teklif ticari şartları + extra'dan geri kazanım.
    goc_veri_girisi(conn)
    # Sipariş Yükleme Tipi (karar 2026-10-04, şema onaylı) — ayrı fonksiyon, ayrı sayım anahtarı (önceki göçün sayımı ezilmez)
    goc_siparis_yukleme(conn)
    # Görünen ad (karar 2026-10-04 "küçük işleri hallet", şema alanı onaylı) — ayrı fonksiyon, sona (paralel dallar)
    goc_gorunen_ad(conn)
    # Satınalmacı adları (Tur 46-A, Mesaj 34; karar 2026-10-09 şema onaylı) — ayrı fonksiyon, sona (paralel dallar)
    goc_satinalmaci_adlari(conn)
    # Fatura para birimi + KDV dahil (Tur 48-L; ŞEMA — onayyla canlıya) — ayrı fonksiyon, ayrı sayım anahtarı, sona
    goc_fatura_pb_kdv(conn)
    # Hariç tutma kalıcı kuralları (Tur 63-F, Mesaj 41; KAPI onaylı EKLEMELİ şema) — ayrı fonksiyon, sona (paralel dallar)
    goc_t63f_haric_tutma(conn)
    # Tur 82 (KAPI onaylı EKLEMELİ şema): firma kapsamlı tedarikçi (cari) kodu eşlemesi — ayrı fonksiyon, sona
    goc_t82_tedarikci_kodlari(conn)


# ─── Tur 63-F (Mesaj 41, S1=C): HESAP KURALI — HARİÇ TUTMA (KAPI onaylı EKLEMELİ şema: yalnız yeni tablo + dizin) ─────
# Kalıcı kural: bir ürün ya da bir sipariş kalemi tüm analiz ve raporlarda fiyat / tasarruf / toplam hesabından çıkar.
# VERİ SİLİNMEZ, DEĞİŞMEZ: kural yalnız hesaba girmeden önce süzer (app/services/haric_tutma.py). Geri alınan kural
# SİLİNMEZ (durum='geri_alindi' + geri alan/ne zaman): tarihçe Ayarlar › Hesap kuralları › Hariç tutma'da kalır.
#   firma_id   — kapsam: NULL = tüm firmalar, dolu = yalnız o firmanın kalemleri (kalem kuralında kalemin firması)
#   duzey      — 'urun' (ürünün tüm kalemleri) | 'kalem' (tek sipariş satırı)
#   hedef_id   — products.id | order_items.id (yabancı anahtar YOK: kayıt sonradan silinirse kural "hedef yok" der)
#   hedef_ad / hedef_kod — kural anındaki ad ve kod (anlık görüntü; yeniden içe aktarmada hedefin değiştiği söylenir)
#   neden      — yillik_anlasma | depozitolu_iade | ek_maliyet | diger · aciklama 10–160 karakter (sunucuda doğrulanır)
#   etki_alani — bugün yalnız 'fiyat_tasarruf' (Mesaj 41 açık soru: Özet ciro da çıkarılsın mı — sütun ikisini taşır)
# Veri tablolarına bağlı hafızadır (kimlik): geri dönüşte KORUNMAZ (veriyle birlikte yedekteki hâline döner).
TEDARIKCI_FIRMA_KODLARI_SQL = """
CREATE TABLE IF NOT EXISTS tedarikci_firma_kodlari (
    company_id   INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    kod_anahtari TEXT    NOT NULL,
    supplier_id  INTEGER NOT NULL REFERENCES suppliers(id) ON DELETE CASCADE,
    import_run_id INTEGER,
    PRIMARY KEY (company_id, kod_anahtari)
)
"""
# Tur 82 (D5a): yükleme damgası taşıyan ama KÖK veri tablosu olmayan hafıza tabloları. `import_run_id` = eşlemeyi yazan
# yükleme (göçle gelen satırda NULL); yükleme geri alınınca o yüklemenin yazdığı eşleme silinir (veri_yonetimi
# `_geri_al_isaretle`). Veri yönetimi bunları kök saymaz (satır kimliği `id` yok, veri türü değil; sınıfı `bagimli`),
# `yeniden_esleme._kalan_satir` panoda kalan kayıt saymaz.
DAMGALI_ESLEME_TABLOLARI = ("tedarikci_firma_kodlari",)


def goc_t82_tedarikci_kodlari(conn) -> None:
    """Tur 82 (KAPI onaylı, yalnız EKLEME): `tedarikci_firma_kodlari` — (firma, kod anahtarı) → tedarikçi. Canias'ta aynı
    şirket her firmada AYRI cari kodla gelir, aynı kod başka firmada başka şirkettir: içe aktarma (sipariş / teklif /
    cari) kodla YALNIZ aynı firmada o kodla görülmüş tedarikçiye bağlar (`importer.tedarikci_kodu_esle` tek yazım yeri).
    kod_anahtari = kimlik.numara_anahtari(kod). Bir kodun bir firmada tek tedarikçisi olur; bir tedarikçinin bir firmada
    birden çok kodu olabilir (TL/USD ayrı cari hesap). `suppliers.supplier_code` gösterim için kalır.
    Yabancı anahtarlar CASCADE: tedarikçi ya da firma silinince (veri yönetimi yetim temizliği, sıfırlama, fabrika
    ayarı) eşleme satırı da gider — yetim satır kalmaz; veri yönetimi tabloyu `bagimli` sınıflar. Birleştirmede
    supplier_id / company_id başvuru taraması bu tabloyu da taşır (birlestir.referans_tara).
    `import_run_id`: eşlemeyi yazan yükleme (geri alınınca o yüklemenin eşlemesi silinir); göç satırında NULL.
    Geriye dönük doldurma YALNIZ tablo bu koşuda açılınca, BİR KEZ, YALNIZ ledger_balances (company_id, cari_code,
    supplier_id) satırlarından — kod ile firma birlikte bilinen TEK kaynak (çakışmada ilk yazılan kalır). Aday önekli
    cari kod (`importer.aday_onekleri_oku`, göç anındaki ayar) yazılmaz. `suppliers.supplier_code` (eski sipariş /
    teklif kodu) eşlemeye GİRMEZ — tek ya da çok firmalı fark etmez: kodun hangi firmadan geldiği kaydedilmemiştir
    (siparişleri sonradan silinen firmanın kodu kalan firmaya yanlış yazılırdı, D4a). O tedarikçi kod yeni sipariş /
    cari yüklemesinde görülene kadar VKN / ad ile bağlanır; eşleme oradan öğrenilir."""
    var = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tedarikci_firma_kodlari'").fetchone()
    conn.execute(TEDARIKCI_FIRMA_KODLARI_SQL)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tfk_supplier ON tedarikci_firma_kodlari(supplier_id)")
    if var is not None:
        # Tur 82 ara sürümünde import_run_id'siz açılmış tablo (yalnız geliştirme kopyaları): sütun eklenir, idempotent
        if "import_run_id" not in {r[1] for r in conn.execute("PRAGMA table_info(tedarikci_firma_kodlari)")}:
            conn.execute("ALTER TABLE tedarikci_firma_kodlari ADD COLUMN import_run_id INTEGER")
        return
    from app.services.importer import aday_onekleri_oku    # döngüsel içe aktarma: yalnız göç anında
    from app.services.kimlik import numara_anahtari

    aday = aday_onekleri_oku(conn)
    ekle = "INSERT OR IGNORE INTO tedarikci_firma_kodlari(company_id, kod_anahtari, supplier_id) VALUES(?,?,?)"
    for cid, kod, sid in conn.execute(
            "SELECT l.company_id, l.cari_code, l.supplier_id FROM ledger_balances l "
            "JOIN companies c ON c.id = l.company_id JOIN suppliers s ON s.id = l.supplier_id ORDER BY l.id").fetchall():
        k = numara_anahtari(str(kod).strip()) if kod is not None and str(kod).strip() else None
        if k is not None and not any(k.startswith(o) for o in aday):
            conn.execute(ekle, (cid, k, sid))


def goc_t63f_haric_tutma(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS hesap_haric_kurallari ("
        " id           INTEGER PRIMARY KEY,"
        " firma_id     INTEGER REFERENCES companies(id) ON DELETE CASCADE,"   # birleştirme aracı firmayı taşır
        " duzey        TEXT    NOT NULL CHECK (duzey IN ('urun', 'kalem')),"
        " hedef_id     INTEGER NOT NULL,"
        " hedef_ad     TEXT,"
        " hedef_kod    TEXT,"
        " neden        TEXT    NOT NULL"
        "              CHECK (neden IN ('yillik_anlasma', 'depozitolu_iade', 'ek_maliyet', 'diger')),"
        " aciklama     TEXT    NOT NULL CHECK (length(aciklama) BETWEEN 10 AND 160),"
        " etki_alani   TEXT    NOT NULL DEFAULT 'fiyat_tasarruf',"
        " durum        TEXT    NOT NULL DEFAULT 'etkin' CHECK (durum IN ('etkin', 'geri_alindi')),"
        " olusturan_id INTEGER,"
        " olusturan    TEXT,"
        " olusturma    TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),"
        " geri_alan_id INTEGER,"
        " geri_alan    TEXT,"
        " geri_alma    TEXT)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_haric_kural_durum ON hesap_haric_kurallari(durum, duzey, hedef_id)")
    # Aynı hedef + aynı kapsam için tek ETKİN kural (geri alınanlar tarihçe: sınırsız)
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_haric_kural_etkin ON hesap_haric_kurallari"
                 "(duzey, hedef_id, COALESCE(firma_id, 0)) WHERE durum = 'etkin'")


# ─── Satınalmacı adları (Tur 46-A, karar 2026-10-09 "Şemayı kur tamam", ŞEMA ONAYLI) ─────────────────────────────
# users.satinalmaci_adlari TEXT NULL: kullanıcıya bağlı döküm satınalmacı adları (JSON liste; NULL/boş liste =
# tanımsız). "Benim verilerim" süzgeci (`f=satinalmaci:a|b`) buradan çözülür. Bir ad yalnız bir kullanıcıya bağlanır
# (uygulama kuralı, app/routers/auth.py). Değer yalnız yönetici ucundan yazılır. Satır varsa göçten ÖNCE yedek
# ("goc-satinalmaci-adlari"); sütun tek SAVEPOINT'te; yalnız sütun yokken koşar → idempotent.
def goc_satinalmaci_adlari(conn) -> bool:
    """Dönen: bu koşuda sütun eklendi mi."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    if not cols or "satinalmaci_adlari" in cols:
        return False
    conn.commit()
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] and os.path.isfile(DB_PATH):
        from app.services import backup as _yedek          # döngüsel içe aktarma: yalnız göç anında
        _yedek.create_backup("goc-satinalmaci-adlari")
    conn.execute("SAVEPOINT goc_satinalmaci_adlari")
    try:
        conn.execute("ALTER TABLE users ADD COLUMN satinalmaci_adlari TEXT")
        conn.execute("RELEASE goc_satinalmaci_adlari")
    except Exception:
        conn.execute("ROLLBACK TO goc_satinalmaci_adlari")
        conn.execute("RELEASE goc_satinalmaci_adlari")
        raise
    conn.commit()
    return True


# ─── Görünen ad (karar 2026-10-04, ŞEMA ONAYLI) ───────────────────────────────────────────────────────────────────
# users.display_name TEXT NULL: kişinin ekranda görünen adı (rapor paylaşımı, "X paylaştı", Gelen raporlar). Boş/NULL →
# kullanıcı adı (tek yardımcı: app.services.rapor_paylasim.gorunen_ad / gorunen_ad_sql). Değer yalnız yönetici ucundan
# yazılır (PUT/POST /api/auth/users). Satır varsa göçten ÖNCE yedek ("goc-gorunen-ad"); sütun tek SAVEPOINT'te. Yalnız
# sütun yokken koşar → idempotent. users yedekten dönüşte korunur (backup.PRESERVED_TABLES) — sütun geri alınmaz.
# Tur 77: tesis sütunları. Yabancı anahtar BİLEREK bildirilmez (ilişki mantıksal, `buyer` gibi düz sütun; tasarım B):
# `tesisler` düşürülse de çocuk tablolara yazım kırılmaz. tests/test_tesis_cekirdek.py kanıtlar.
TESIS_SUTUNLARI = (("order_items", "tesis_id", "INTEGER"), ("purchase_orders", "tesis_id", "INTEGER"),
                   ("purchase_orders", "tesis_durumu", "TEXT"), ("requisitions", "tesis_id", "INTEGER"),
                   ("requisitions", "tesis_durumu", "TEXT"), ("requisitions", "tesis_kaynak", "TEXT"),
                   ("requisition_items", "tesis_id", "INTEGER"), ("quotes", "tesis_id", "INTEGER"),
                   ("quotes", "tesis_kaynak", "TEXT"))
TESIS_DIZINLERI = ("CREATE INDEX IF NOT EXISTS idx_items_tesis ON order_items(tesis_id, order_id)",
                   "CREATE INDEX IF NOT EXISTS idx_po_tesis ON purchase_orders(tesis_id)",
                   "CREATE INDEX IF NOT EXISTS idx_req_tesis ON requisitions(tesis_id)",
                   "CREATE INDEX IF NOT EXISTS idx_q_tesis ON quotes(tesis_id)")
# Tur 80-A (pano yanıtı madde 2): grup şirketi VKN listesi. Yedekten dönüşte tedarikçilerle birlikte döner (PRESERVED değil):
# `suppliers.is_group_co` listeden türetilir, ikisi aynı ana ait kalmalı. Sıfırlamada kalır (ayar sınıfı).
GRUP_VKN_SQL = """
CREATE TABLE IF NOT EXISTS grup_vkn (
    vkn         TEXT PRIMARY KEY,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    created_by  TEXT
)
"""


def goc_t80a(conn) -> None:
    """Tur 80-A, idempotent, yalnız ekleme. `import_runs.dokum_araliklari`: JSON [{company_id, en_eski, en_yeni, satir}]; firma başına
    dökümün tarih aralığı (madde 5). Yükleme kaydıyla yaşar (PRESERVED). NULL = bu kolondan önceki kayıt ya da tarihsiz döküm: doğrulanamadı."""
    conn.execute(GRUP_VKN_SQL)
    if "dokum_araliklari" not in {r[1] for r in conn.execute("PRAGMA table_info(import_runs)")}:
        conn.execute("ALTER TABLE import_runs ADD COLUMN dokum_araliklari TEXT")


GOC_TESIS_YEDEK = "goc-tesis"


def goc_tesis(conn) -> None:
    """Tur 77 (tasarım F 0-5): yedek ("goc-tesis", aynı gün tek; yalnız `tesisler` henüz yokken ve sipariş varken) +
    tek SAVEPOINT içinde tablo, sütun, dizin, `settings.tesis_boyutu='acik'` (Tur 79: yeni kurulumda elle açma yok; atanmış kalem yoksa kapı yine kapalı davranır). İdempotent; mevcut satır değişmez,
    doldurma adımı yok. Profil tabloları `yetki_profili.SEMA_SQL` ile `goc_t32a`da açılır; burada yalnız eski kurulumun
    `access_profiles` tablosuna `tum_tesisler` eklenir."""
    var = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tesisler'").fetchone()
    if not var and conn.execute("SELECT 1 FROM purchase_orders LIMIT 1").fetchone() and os.path.isfile(DB_PATH):
        conn.commit()
        from datetime import datetime
        from app.services import backup as _yedek          # döngüsel içe aktarma: yalnız göç anında
        bugun = datetime.now().date().isoformat()
        if not any(b.get("reason") == GOC_TESIS_YEDEK and str(b.get("created_at", "")).startswith(bugun)
                   for b in _yedek.list_backups()):
            _yedek.create_backup(GOC_TESIS_YEDEK)
    conn.execute("SAVEPOINT goc_tesis")
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS tesisler ("
                     " id             INTEGER PRIMARY KEY AUTOINCREMENT,"   # kimlik tekrar kullanılmaz (mantıksal başvurular FK'sız)
                     " company_id     INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,"
                     " tesis_kodu     TEXT    NOT NULL,"
                     " tesis_anahtari TEXT    NOT NULL,"
                     " aciklama       TEXT,"
                     " ad_panel       TEXT,"
                     " created_at     TEXT    NOT NULL DEFAULT (datetime('now')))")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_tesis_anahtar ON tesisler(company_id, tesis_anahtari)")
        for tablo, sutun, tip in TESIS_SUTUNLARI:
            if sutun not in {r[1] for r in conn.execute(f"PRAGMA table_info({tablo})")}:
                conn.execute(f"ALTER TABLE {tablo} ADD COLUMN {sutun} {tip}")
        profil = {r[1] for r in conn.execute("PRAGMA table_info(access_profiles)")}
        if profil and "tum_tesisler" not in profil:
            conn.execute("ALTER TABLE access_profiles ADD COLUMN tum_tesisler INTEGER NOT NULL DEFAULT 1")
        for sql in TESIS_DIZINLERI:
            conn.execute(sql)
        if not var:     # yalnız ilk göçte: kapatılmış kapı şema kurulumuyla geri açılmasın; satır yoksa da açık (`tesis.boyut_acik`)
            conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('tesis_boyutu', 'acik')")
        conn.execute("RELEASE goc_tesis")
    except BaseException:
        conn.execute("ROLLBACK TO goc_tesis")
        conn.execute("RELEASE goc_tesis")
        raise


def goc_gorunen_ad(conn) -> bool:
    """Dönen: bu koşuda sütun eklendi mi."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    if not cols or "display_name" in cols:
        return False
    conn.commit()
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] and os.path.isfile(DB_PATH):
        from app.services import backup as _yedek          # döngüsel içe aktarma: yalnız göç anında
        _yedek.create_backup("goc-gorunen-ad")
    conn.execute("SAVEPOINT goc_gorunen_ad")
    try:
        conn.execute("ALTER TABLE users ADD COLUMN display_name TEXT")
        conn.execute("RELEASE goc_gorunen_ad")
    except Exception:
        conn.execute("ROLLBACK TO goc_gorunen_ad")
        conn.execute("RELEASE goc_gorunen_ad")
        raise
    conn.commit()
    return True


# ─── T37D: kalem düzeyi Dahili Sipariş No (karar 2026-10-03, şema onaylı) ─────────────────────────────────────
# Canias bir siparişte kalem başına farklı "Dahili Sipariş No" verebilir; başlık tek
# değer tuttuğu için teklif bağı kopuyordu (iç kayıt). Yeni: order_items.internal_req_no
# TEXT + internal_req_key TEXT (+ dizin) — anahtar `kimlik.numara_anahtari` (T13K_BAG; tamamlamayı goc_t13k yapar).
# Neden ek tablo DEĞİL: kalemin TEK dahili no'su var (döküm satırı = kalem); 1:N ilişki yok, sütun yeterli ve okuyucular
# zaten order_items'ı birleştiriyor. Mevcut kalemlerin kendi değeri GERİ KAZANILAMAZ (alan tanınan alan olarak yalnız
# başlığa yazılıyordu; extra'ya hiç düşmedi; kaynak dosya göçte okunmaz) → sütun NULL kalır, okuma başlık değerine
# düşer (tasarruf.teklif_talep_anahtar_sql) — sonuç bugünküyle BİREBİR; düşen kalem sayısı `settings.goc_t37d` +
# canlı yönetici notu (tasarruf.kalem_bag_notu, teklif/tasarruf dayanağında). Değer uydurulmaz/kopyalanmaz.
# Satır varsa göçten ÖNCE yedek ("goc-t37d"); sütun+dizin tek SAVEPOINT'te (29-A emsali). İdempotent.
KALEM_BAG_NOTU = ("Bu kalemler göç öncesi yüklendi: kalemin kendi Dahili Sipariş No'su bilinmiyor, siparişin tek "
                  "değeri kullanılıyor (bir siparişte birden çok dahili no varsa teklif bağı eksik). Tam bağ için "
                  "sipariş dökümünü yeniden yükleyin.")


def goc_t37d_kalem_dahili_no(conn) -> bool:
    """Dönen: bu koşuda sütunlar eklendi mi."""
    import json
    cols = {r[1] for r in conn.execute("PRAGMA table_info(order_items)")}
    if not cols or "internal_req_no" in cols:
        return False
    conn.commit()
    if conn.execute("SELECT COUNT(*) FROM order_items").fetchone()[0] and os.path.isfile(DB_PATH):
        from app.services import backup as _yedek          # döngüsel içe aktarma: yalnız göç anında
        _yedek.create_backup("goc-t37d")
    conn.execute("SAVEPOINT goc_t37d")
    try:
        conn.execute("ALTER TABLE order_items ADD COLUMN internal_req_no TEXT")
        if "internal_req_key" not in cols:
            conn.execute("ALTER TABLE order_items ADD COLUMN internal_req_key TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_order_items_internal_req_key ON order_items(internal_req_key)")
        n = conn.execute("SELECT COUNT(*) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                         "WHERE po.internal_req_no IS NOT NULL AND TRIM(po.internal_req_no) <> ''").fetchone()[0]
        if n:
            conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
            conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('goc_t37d', ?)",
                         (json.dumps({"siparis_degerine_dusen_kalem": n, "not": KALEM_BAG_NOTU},
                                     ensure_ascii=False, sort_keys=True),))
        conn.execute("RELEASE goc_t37d")
    except Exception:
        conn.execute("ROLLBACK TO goc_t37d")
        conn.execute("RELEASE goc_t37d")
        raise
    return True


# ─── Veri girişi: fatura birim fiyatı + teklif ticari şartları (karar 2026-10-04 "onaylıyorum", ŞEMA ONAYLI) ─────────
# order_items.invoice_unit_price REAL (faturadaki birim fiyat, kalemin para biriminde) · quotes.yukleme_tipi TEXT
# (nakliye_dahil | nakliye_haric | kendi_aracimiz | kargo | kargo_karsi_odemeli — importer.YUKLEME_TIPLERI) · quotes.odeme_kosulu TEXT ·
# quotes.teslim_gunu REAL (gün; ERP'nin "0"ı = bilinmiyor → NULL) · quotes.gecerlilik_tarihi TEXT (ISO tarih).
# GERİ KAZANIM: bu sütunlar eskiden tanınmadığı için serbest alan (extra) olarak yazıldı. field_registry'de etiketi
# alanın takma adlarından biriyle BİREBİR (normalize) eşleşen anahtarın değeri içe aktarmanın AYNI ayrıştırıcısıyla
# kolona taşınır ve anahtar extra'dan çıkar. Ayrıştırılamayan değer (tanınmayan yükleme tipi, sayı/tarih olmayan)
# extra'da KALIR ve sayılır; "0" teslim günü NULL olur ve sayılır. Sayım settings.goc_veri_girisi (rapora girer).
# Satır varsa göçten ÖNCE yedek ("goc-veri-girisi"); sütunlar + geri kazanım tek SAVEPOINT'te (37-D emsali).
# Yalnız eksik sütun varken koşar → idempotent (ikinci açılışta hiçbir şey yapmaz).
VERI_GIRISI_SUTUNLARI = {
    "order_items": (("invoice_unit_price", "REAL", "fatura_birim_fiyati", "orders"),),
    "quotes": (("yukleme_tipi", "TEXT", "yukleme_tipi", "quotes"), ("odeme_kosulu", "TEXT", "odeme_kosulu", "quotes"),
               ("teslim_gunu", "REAL", "teslim_gunu", "quotes"),
               ("gecerlilik_tarihi", "TEXT", "gecerlilik_tarihi", "quotes")),
}


def _vg_ayristir(IM, alan: str, v):
    """(değer, durum) — durum: 'tasinan' | 'bilinmiyor' (teslim günü 0) | None (ayrıştırılamadı: extra'da kalır)."""
    if alan in ("fatura_birim_fiyati", "teslim_gunu"):
        x = IM._float([v], 0)
        if x is None:
            return None, None
        if alan == "teslim_gunu":
            x, bilinmiyor = IM.teslim_gunu_degeri(x)
            return (None, "bilinmiyor") if bilinmiyor else (x, "tasinan")
        return x, "tasinan"
    if alan == "yukleme_tipi":
        x = IM.yukleme_tipi_normalle(v)
        return (x, "tasinan") if x else (None, None)
    if alan == "fatura_para_birimi":                      # Tur 48-L: içe aktarmanın AYNI normalleştiricisi
        x = IM.fatura_pb_normalle(v)
        return (x, "tasinan") if x else (None, None)
    if alan == "fatura_kdv_dahil":
        x = IM.kdv_dahil_normalle(v)
        return (x, "tasinan") if x is not None else (None, None)
    if alan == "fatura_kdv_orani":                        # Tur 48-T: yüzde 0–100 (içe aktarmanın AYNI normalleştiricisi)
        x = IM.kdv_orani_normalle(v)
        return (x, "tasinan") if x is not None else (None, None)
    if alan == "gecerlilik_tarihi":
        s = str(v).strip()
        x = IM._date([s[:10] if re.match(r"^\d{4}-\d{2}-\d{2}[ T]", s) else s], 0)
        return (x, "tasinan") if x else (None, None)
    s = str(v).strip()
    return (s, "tasinan") if s else (None, None)


def _vg_geri_kazan(conn, tablo: str, eklenen) -> dict:
    import json
    from app.services import importer as IM          # döngüsel içe aktarma: yalnız göç anında
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='field_registry'").fetchone():
        return {}
    kayit = conn.execute("SELECT key, label FROM field_registry WHERE entity = ? ORDER BY key", (tablo,)).fetchall()
    plan = []                                         # (sütun, alan, [extra anahtarları])
    for sutun, _tip, alan, tur in eklenen:
        adlar = {IM._norm_words(a) for a in IM.alan_takma_adlari(alan, tur)}
        anahtarlar = [k for k, lb in kayit if IM._norm_words(lb) in adlar]
        if anahtarlar:
            plan.append((sutun, alan, anahtarlar))
    sayim = {s: {"tasinan": 0, "bilinmiyor": 0, "ayristirilamadi": 0} for s, _a, _k in plan}
    if not plan:
        return {}
    for rid, ham in conn.execute(f"SELECT id, extra FROM {tablo} WHERE extra IS NOT NULL AND extra != ''").fetchall():
        try:
            ex = json.loads(ham)
        except (TypeError, ValueError):
            continue
        if not isinstance(ex, dict):
            continue
        degis = {}
        for sutun, alan, anahtarlar in plan:
            k = next((a for a in anahtarlar if ex.get(a) not in (None, "")), None)
            if k is None:
                continue
            deger, durum = _vg_ayristir(IM, alan, ex[k])
            if durum is None:
                sayim[sutun]["ayristirilamadi"] += 1          # ham değer extra'da kalır (sessiz düşme yok)
                continue
            sayim[sutun][durum] += 1
            degis[sutun] = deger
            del ex[k]
        if degis:
            yeni = json.dumps(ex, ensure_ascii=False) if ex else None
            cols = ", ".join(f"{s} = ?" for s in degis)
            conn.execute(f"UPDATE {tablo} SET {cols}, extra = ? WHERE id = ?", [*degis.values(), yeni, rid])
    return sayim


def goc_veri_girisi(conn) -> Optional[dict]:
    """Dönen: bu koşuda sütun eklendiyse geri kazanım sayımı ({tablo: {sütun: {tasinan, bilinmiyor,
    ayristirilamadi}}}), eklenmediyse None."""
    import json
    eksik = {}
    for tablo, sutunlar in VERI_GIRISI_SUTUNLARI.items():
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({tablo})")}
        if cols:
            eksik[tablo] = [s for s in sutunlar if s[0] not in cols]
    if not any(eksik.values()):
        return None
    conn.commit()
    satir = sum(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in eksik)
    if satir and os.path.isfile(DB_PATH):
        from app.services import backup as _yedek          # döngüsel içe aktarma: yalnız göç anında
        _yedek.create_backup("goc-veri-girisi")
    conn.execute("SAVEPOINT goc_veri_girisi")
    try:
        sayim = {}
        for tablo, sutunlar in eksik.items():
            for sutun, tip, _alan, _tur in sutunlar:
                conn.execute(f"ALTER TABLE {tablo} ADD COLUMN {sutun} {tip}")
            if sutunlar:
                s = _vg_geri_kazan(conn, tablo, sutunlar)
                if s:
                    sayim[tablo] = s
        if sayim:
            conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
            conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('goc_veri_girisi', ?)",
                         (json.dumps(sayim, ensure_ascii=False, sort_keys=True),))
        conn.execute("RELEASE goc_veri_girisi")
    except Exception:
        conn.execute("ROLLBACK TO goc_veri_girisi")
        conn.execute("RELEASE goc_veri_girisi")
        raise
    return sayim


# ─── Sipariş Yükleme Tipi (karar 2026-10-04: "nakliye kolon olarak siparişte gelecek", ŞEMA ONAYLI) ──────────────────
# order_items.yukleme_tipi TEXT — SATIR düzeyi (siparişin kalemleri farklı olabilir; sipariş düzeyi değer okumada
# nakliye.siparis_yukleme_degeri ile türetilir). Değer kümesi teklifle AYNI (importer.YUKLEME_TIPLERI, aynı normalleştirici).
# GERİ KAZANIM: sütun eskiden tanınmadığı için kalemin extra'sına serbest alan olarak yazıldı → goc_veri_girisi'nin AYNI
# geri kazanım yardımcısı (_vg_geri_kazan: field_registry etiketi takma adla birebir eşleşen anahtar, aynı ayrıştırıcı);
# tanınmayan değer extra'da KALIR ve sayılır. Sayım AYRI anahtar settings.goc_siparis_yukleme (goc_veri_girisi sayımı
# ezilmez). Satır varsa göçten ÖNCE yedek ("goc-siparis-yukleme"); sütun + geri kazanım tek SAVEPOINT'te. Yalnız sütun
# yokken koşar → idempotent.
SIPARIS_YUKLEME_SUTUNU = ("yukleme_tipi", "TEXT", "yukleme_tipi", "orders")


def goc_siparis_yukleme(conn) -> Optional[dict]:
    """Dönen: sütun bu koşuda eklendiyse geri kazanım sayımı ({"order_items": {"yukleme_tipi": {...}}} ya da {}),
    sütun zaten varsa (ya da tablo yoksa) None."""
    import json
    cols = {r[1] for r in conn.execute("PRAGMA table_info(order_items)")}
    if not cols or SIPARIS_YUKLEME_SUTUNU[0] in cols:
        return None
    conn.commit()
    if conn.execute("SELECT COUNT(*) FROM order_items").fetchone()[0] and os.path.isfile(DB_PATH):
        from app.services import backup as _yedek          # döngüsel içe aktarma: yalnız göç anında
        _yedek.create_backup("goc-siparis-yukleme")
    conn.execute("SAVEPOINT goc_siparis_yukleme")
    try:
        conn.execute(f"ALTER TABLE order_items ADD COLUMN {SIPARIS_YUKLEME_SUTUNU[0]} {SIPARIS_YUKLEME_SUTUNU[1]}")
        s = _vg_geri_kazan(conn, "order_items", [SIPARIS_YUKLEME_SUTUNU])
        sayim = {"order_items": s} if s else {}
        if sayim:
            conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
            conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('goc_siparis_yukleme', ?)",
                         (json.dumps(sayim, ensure_ascii=False, sort_keys=True),))
        conn.execute("RELEASE goc_siparis_yukleme")
    except Exception:
        conn.execute("ROLLBACK TO goc_siparis_yukleme")
        conn.execute("RELEASE goc_siparis_yukleme")
        raise
    return sayim

# ─── Fatura para birimi + KDV dahil (Tur 48-L, kullanıcı → ERP ekibi; ŞEMA DEĞİŞİKLİĞİ — canlıya onayyla) ─────────
# order_items.invoice_currency TEXT — fatura birim fiyatının para birimi, KANONİK kod (metrikler.para_birimi: TL/TRY/₺ → 'TL',
# '$' → 'USD' …); NULL = dökümde yok (fiyat sınıfı eski tahmini kullanır). order_items.invoice_vat_included INTEGER —
# 1 = fatura birim fiyatı KDV dahil, 0 = hariç, NULL = bilinmiyor. ALTER TABLE mevcut satırları yeniden yazmaz → hepsi NULL
# (bugünkü davranış birebir). GERİ KAZANIM: sütunlar eskiden tanınmadığı için serbest alan (extra) olarak yazılmış olabilir →
# goc_veri_girisi'nin AYNI yardımcısı (_vg_geri_kazan: field_registry etiketi takma adla birebir, içe aktarmanın aynı
# normalleştiricisi); tanınmayan değer extra'da KALIR ve sayılır. Sayım AYRI anahtar settings.goc_fatura_pb_kdv. Satır varsa
# göçten ÖNCE yedek ("goc-fatura-pb-kdv"); sütunlar + geri kazanım tek SAVEPOINT'te. Yalnız eksik sütun varken koşar → idempotent.
# Tur 48-T (DOGRULAMA-48L SARI-1; göç canlıya gitmeden AYNI göçe, kullanıcı şema onayı "güncellemeleri yapalım"):
# order_items.invoice_vat_rate REAL — dökümdeki fatura KDV oranı (yüzde 0–100); NULL = dökümde yok (oran KDV tutarından
# çıkarılır ya da 'kdv_belirsiz'). Göç yalnız EKSİK sütunları ekler → iki sütunlu ara sürümden de üçüncüyü tamamlar.
FATURA_PB_KDV_SUTUNLARI = (("invoice_currency", "TEXT", "fatura_para_birimi", "orders"),
                           ("invoice_vat_included", "INTEGER", "fatura_kdv_dahil", "orders"),
                           ("invoice_vat_rate", "REAL", "fatura_kdv_orani", "orders"))


def goc_fatura_pb_kdv(conn) -> Optional[dict]:
    """Dönen: bu koşuda sütun eklendiyse geri kazanım sayımı ({"order_items": {...}} ya da {}), eklenmediyse (sütunlar
    zaten var ya da tablo yok) None."""
    import json
    cols = {r[1] for r in conn.execute("PRAGMA table_info(order_items)")}
    eksik = [s for s in FATURA_PB_KDV_SUTUNLARI if s[0] not in cols]
    if not cols or not eksik:
        return None
    conn.commit()
    if conn.execute("SELECT COUNT(*) FROM order_items").fetchone()[0] and os.path.isfile(DB_PATH):
        from app.services import backup as _yedek          # döngüsel içe aktarma: yalnız göç anında
        _yedek.create_backup("goc-fatura-pb-kdv")
    conn.execute("SAVEPOINT goc_fatura_pb_kdv")
    try:
        for sutun, tip, _alan, _tur in eksik:
            conn.execute(f"ALTER TABLE order_items ADD COLUMN {sutun} {tip}")
        s = _vg_geri_kazan(conn, "order_items", eksik)
        sayim = {"order_items": s} if s else {}
        if sayim:
            conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
            conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('goc_fatura_pb_kdv', ?)",
                         (json.dumps(sayim, ensure_ascii=False, sort_keys=True),))
        conn.execute("RELEASE goc_fatura_pb_kdv")
    except Exception:
        conn.execute("ROLLBACK TO goc_fatura_pb_kdv")
        conn.execute("RELEASE goc_fatura_pb_kdv")
        raise
    return sayim



# ─── T31A: Satınalmacı (siparişin satınalma sorumlusu) — Mesaj 21 Ekip sayfası ───────────────────────────────────────
# purchase_orders.buyer TEXT, NULL olabilir. T24A emsali: yalnız sütun YOKSA eklenir (ALTER TABLE mevcut satırları
# yeniden yazmaz → hepsi NULL); hiçbir değer türetilmez/taşınmaz (eski yüklemenin extra'sındaki 'satinalmaci' tanınan
# alanı TAŞINMAZ — anahtar yüklemeye göre değişir, tahmin yazılmaz). Satır varsa göçten ÖNCE yedek ("goc-t31a").
# Sütun CREATE TABLE'a değil göçe yazılır: yeni ve eski veritabanında sütun sırası aynı kalır. İdempotent.
def goc_t31a_satinalmaci(conn) -> bool:
    """Dönen: bu koşuda sütun eklendi mi."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(purchase_orders)")}
    if not cols or "buyer" in cols:
        return False
    conn.commit()
    if conn.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0] and os.path.isfile(DB_PATH):
        from app.services import backup as _yedek          # döngüsel içe aktarma: yalnız göç anında
        _yedek.create_backup("goc-t31a")
    conn.execute("ALTER TABLE purchase_orders ADD COLUMN buyer TEXT")
    return True


# ─── T30A: teklif satırının KENDİ kuru (karar 2026-10-02, "2 olur") ────────────────────────────────────────────
# Teklif dökümü kuru satırda taşır; eskiden alan yoktu, değer extra'ya (serbest alan) düşerdi.
# Yeni: quotes.exchange_rate REAL, NULL olabilir. Göç yalnız sütunu ekler — mevcut kayıtlar NULL kalır (eski yüklemenin
# kuru bilinmiyor; extra'dan TAŞINMAZ: serbest alanın anahtarı dosyaya göre değişir, tahmin yazılmaz). Kuru okuyan
# kural (geçerli/yok/şüpheli) tek yerde: metrikler.kur_durumu. İdempotent.
def goc_t30a_teklif_kur(conn) -> bool:
    """Dönen: bu koşuda sütun eklendi mi."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(quotes)")}
    if not cols or "exchange_rate" in cols:
        return False
    conn.execute("ALTER TABLE quotes ADD COLUMN exchange_rate REAL")
    return True


# ─── T29A: sipariş kimliği (firma, sipariş tipi, sipariş no) — DENETIM-27 K1 ───────────────────────────────────────────
# Canias aynı numarayı farklı sipariş tipinde AYRI belge olarak verir; ham UNIQUE(order_no, company_id, source) bu
# belgeleri tek satıra zorluyordu. SQLite tablo kısıtını ALTER ile düşüremez → tablo YENİDEN KURULUR (resmî 12 adım):
# önce YEDEK (backup.create_backup "goc-t29a"), yabancı anahtar KAPALI (DROP TABLE CASCADE ile kalemleri silmesin),
# tanım sqlite_master'daki BUGÜNKÜ metinden (sonradan eklenen sütunlar + sanal donem_tarihi aynen) yalnız o kısıt
# çıkarılarak kurulur, satırlar kimlikleriyle kopyalanır, sayı denetlenir, dizinler yeniden kurulur, FK denetimi temiz
# değilse geri alınır. Veri DEĞİŞMEZ (anahtar biçimi göçü YOK — eski satır tipsiz anahtarla kalır; karışık yükleme
# importer ön-kontrolünde reddedilir). Tekilliği ux_po_order_key (company_id, source, order_key) taşır. İdempotent.
_T29A_HAM_UNIQUE = re.compile(r",\s*UNIQUE\s*\(\s*order_no\s*,\s*company_id\s*,\s*source\s*\)", re.I)


def goc_t29a_siparis_kimligi(conn) -> bool:
    """Dönen: bu koşuda tablo yeniden kuruldu mu."""
    r = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='purchase_orders'").fetchone()
    if r is None or not _T29A_HAM_UNIQUE.search(r[0]):
        return False
    yeni = re.sub(r'^\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?["`\[]?purchase_orders["`\]]?',
                  "CREATE TABLE _goc_t29a_po", _T29A_HAM_UNIQUE.sub("", r[0]), count=1, flags=re.I)
    if not yeni.startswith("CREATE TABLE _goc_t29a_po"):
        raise RuntimeError("T29A göçü: purchase_orders tanımı tanınmadı — tablo yeniden kurulmadı")
    conn.commit()
    if conn.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0] and os.path.isfile(DB_PATH):
        from app.services import backup as _yedek          # döngüsel içe aktarma: yalnız göç anında
        _yedek.create_backup("goc-t29a")
    conn.execute("PRAGMA foreign_keys=OFF")
    if conn.execute("PRAGMA foreign_keys").fetchone()[0]:
        raise RuntimeError("T29A göçü: yabancı anahtar kapatılamadı — tablo yeniden kurulmadı (kalem kaybı riski)")
    dizinler = [d for (d,) in conn.execute("SELECT sql FROM sqlite_master WHERE type='index' AND "
                                           "tbl_name='purchase_orders' AND sql IS NOT NULL ORDER BY name")]
    cols = ", ".join(f'"{c[1]}"' for c in conn.execute("PRAGMA table_info(purchase_orders)"))   # sanal sütun yok
    fk_once = len(conn.execute("PRAGMA foreign_key_check").fetchall())     # önceden var olan ihlal göçü kilitlemez
    try:
        conn.execute("SAVEPOINT goc_t29a")
        n = conn.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0]
        conn.execute(yeni)
        conn.execute(f"INSERT INTO _goc_t29a_po({cols}) SELECT {cols} FROM purchase_orders")
        if conn.execute("SELECT COUNT(*) FROM _goc_t29a_po").fetchone()[0] != n:
            raise RuntimeError("T29A göçü: kopya satır sayısı tutmadı")
        conn.execute("DROP TABLE purchase_orders")
        conn.execute("PRAGMA legacy_alter_table=ON")
        conn.execute("ALTER TABLE _goc_t29a_po RENAME TO purchase_orders")
        conn.execute("PRAGMA legacy_alter_table=OFF")
        for d in dizinler:
            conn.execute(d)
        if len(conn.execute("PRAGMA foreign_key_check").fetchall()) > fk_once:
            raise RuntimeError("T29A göçü: yabancı anahtar denetimi temiz değil")
        conn.execute("RELEASE goc_t29a")
    except Exception:
        conn.execute("ROLLBACK TO goc_t29a")
        conn.execute("RELEASE goc_t29a")
        raise
    finally:
        conn.execute("PRAGMA legacy_alter_table=OFF")
        conn.execute("PRAGMA foreign_keys=ON")
    return True


# ─── T24A: Sipariş Tarihi (onaylı şema değişikliği 2026-10-02: "sıfırdan bir kolon ekliyoruz") ───────────────
# purchase_orders.order_date TEXT (ISO 'YYYY-MM-DD', NULL olabilir) = siparişin açıldığı/oluşturulduğu belge tarihi.
# Onay tarihinden (approval_date) AYRI alandır: ERP onay tarihini yer tutucuyla (01.01.1975) bırakabilir, sipariş tarihi
# yine doludur. Geriye uyumlu: yalnız sütun YOKSA eklenir (ALTER TABLE mevcut satırları yeniden yazmaz → hepsi NULL);
# hiçbir değer türetilmez/taşınmaz (onay tarihinden kopyalama YOK — iki ayrı olgu). Sütun CREATE TABLE'a değil göçe
# yazılır: yeni ve eski veritabanında sütun sırası aynı kalır (extra / import_run_id deseni). İdempotent.
#
# DÖNEM TARİHİ (T24A devam, KAPI kararı 2026-10-02; Canias dökümlerinde onay tarihi çoğu kez 1975 yer
# tutucusu, sipariş tarihi dolu → ÖNCE sipariş tarihi): `donem_tarihi` = COALESCE(order_date, approval_date) — SANAL
# (GENERATED ALWAYS … VIRTUAL) sütun: diske yazılmaz, satır okunurken hesaplanır; içe aktarma/düzeltme/birleştirme onu
# HİÇ yazmaz (yazılamaz). Dönem kullanan her yer (yıl süzgeci, ay kırılımı, veri tarihi, yaş/gecikme, son-N-ay
# pencereleri, sıralama, son alım) bunu okur; SÜRE hesapları (talep→onay, onay→teslim/fatura, sipariş→onay) ONAY
# tarihinde kalır. Mevcut kayıtlarda order_date NULL olduğundan donem_tarihi == approval_date BİREBİR (geri uyum).
# Sanal sütun PRAGMA table_info'da GÖRÜNMEZ (yalnız table_xinfo) → sütun listesini table_info'dan kuran yedek/geri
# alma/birleştirme yolları onu kopyalamaya çalışmaz. SQLite ≥ 3.31 gerekir (ALTER … GENERATED).
DONEM_TARIHI_IFADE = "COALESCE(order_date, approval_date)"
SANAL_SUTUN_ASGARI_SQLITE = (3, 31, 0)


def goc_t24a_siparis_tarihi(conn) -> bool:
    """Dönen: bu koşuda order_date sütunu eklendi mi. donem_tarihi (sanal) + dizini de yoksa kurulur (idempotent)."""
    cols = {r[1] for r in conn.execute("PRAGMA table_xinfo(purchase_orders)")}
    eklendi = False
    if "order_date" not in cols:
        conn.execute("ALTER TABLE purchase_orders ADD COLUMN order_date TEXT")
        eklendi = True
    tanim = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='purchase_orders'").fetchone()[0]
    if "donem_tarihi" in cols and DONEM_TARIHI_IFADE not in tanim:
        # Tanım değişti (dal içi ara sürüm COALESCE(approval_date, order_date) ile kurulmuş veritabanı): sanal sütun diske
        # yazılmadığı için düşürüp yeniden kurmak VERİ KAYBETMEZ; önce dizini düşürülür (SQLite dizinli sütunu düşürmez).
        conn.execute("DROP INDEX IF EXISTS idx_orders_donem")
        conn.execute("ALTER TABLE purchase_orders DROP COLUMN donem_tarihi")
        cols.discard("donem_tarihi")
    if "donem_tarihi" not in cols:
        if sqlite3.sqlite_version_info < SANAL_SUTUN_ASGARI_SQLITE:
            raise RuntimeError(f"SQLite {sqlite3.sqlite_version}: dönem tarihi sanal sütunu için en az 3.31 gerekir")
        conn.execute(f"ALTER TABLE purchase_orders ADD COLUMN donem_tarihi TEXT "
                     f"GENERATED ALWAYS AS ({DONEM_TARIHI_IFADE}) VIRTUAL")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_orders_donem ON purchase_orders(donem_tarihi)")
    return eklendi


DEGISIKLIK_TURLERI = ("duzeltme", "birlestirme", "geri_al")


def _veri_duzeltme_migrate(conn):
    """Veri düzeltme merkezi (Tur 14E, Mesaj 12 R4; şema onaylı — PUAN karar 5). Ayrı fonksiyon; idempotent.
    degisiklik_kaydi: elle düzeltme / birleştirme / geri alma kararlarının TEK kaydı (kim, ne zaman, eski → yeni).
      eski/yeni JSON metnidir (değer türü korunur). Birleştirmede `eski` birlestir günlüğünün tamamını taşır (geri
      almanın kaynağı — veritabanında durur, yedekle birlikte döner). grup_id: aynı kararla yazılan satırlar (grup
      kararı / birleştirme) tek adımda geri alınır. geri_alindi: 1 → kararın etkisi geri alındı.
    ayri_tutulan_kumeler: "Bunlar farklı" — öneri kümesi kalıcı kapatılır (imza = tür + üye kimlikleri);
      Kayıt sekmesinden geri açılınca satır silinir."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS degisiklik_kaydi ("
        " id          INTEGER PRIMARY KEY,"
        " zaman       TEXT    NOT NULL DEFAULT (datetime('now')),"
        " kullanici   TEXT,"
        " tur         TEXT    NOT NULL CHECK (tur IN ('duzeltme', 'birlestirme', 'geri_al')),"
        " tablo       TEXT    NOT NULL,"
        " kayit_id    INTEGER,"
        " alan        TEXT,"
        " eski        TEXT,"
        " yeni        TEXT,"
        " grup_id     TEXT,"
        " geri_alindi INTEGER NOT NULL DEFAULT 0)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_degisiklik_kayit ON degisiklik_kaydi(tablo, kayit_id, alan)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_degisiklik_grup ON degisiklik_kaydi(grup_id)")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS ayri_tutulan_kumeler ("
        " id        INTEGER PRIMARY KEY,"
        " varlik    TEXT    NOT NULL,"
        " imza      TEXT    NOT NULL,"
        " adlar     TEXT,"
        " kullanici TEXT,"
        " zaman     TEXT    NOT NULL DEFAULT (datetime('now')),"
        " UNIQUE (varlik, imza))"
    )


TAKMA_AD_VARLIKLARI = ("tedarikci", "urun")


def goc_t15b_takma_ad(conn) -> None:
    """Birleşme hafızası (Tur 15B; şema onaylı — "bitir", 14E KAPI hükmü 1). Ayrı fonksiyon; idempotent.
    birlesme_takma_adlari: Veri düzeltme'de birleştirilen (silinen) tedarikçi / ürün yazımının kimlik anahtarı → kalan
      kayıt. İçe aktarma birebir → anahtar eşleşmesi bulamazsa bu tabloya bakar (VKN / ürün kodu önceliği bozulmaz).
      ad_anahtari = kimlik.ad_anahtari(ad) · kod_anahtari = kimlik.numara_anahtari(ürün kodu) (tedarikçide NULL).
      birlestirme_id = degisiklik_kaydi.id (tur='birlestirme'); birleştirme geri alınınca o kimliğin satırları silinir.
      kalan_id yabancı anahtarsızdır (tedarikçi ya da ürün): kalan sonradan başka kayda birleşirse satır birleştirme
      çekirdeğiyle (birlestir._takma_ad_tasi) kalana taşınır, geri alınınca geri döner; kalan silinirse veri yönetimi
      YUMUSAK_BAG ile satırı da siler."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS birlesme_takma_adlari ("
        " id             INTEGER PRIMARY KEY,"
        " varlik         TEXT    NOT NULL CHECK (varlik IN ('tedarikci', 'urun')),"
        " ad_anahtari    TEXT    NOT NULL,"
        " kod_anahtari   TEXT,"
        " kalan_id       INTEGER NOT NULL,"
        " birlestirme_id INTEGER,"
        " kullanici      TEXT,"
        " zaman          TEXT    NOT NULL DEFAULT (datetime('now')))"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_takma_ad_anahtar ON birlesme_takma_adlari(varlik, ad_anahtari)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_takma_ad_kod ON birlesme_takma_adlari(varlik, kod_anahtari)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_takma_ad_birlestirme ON birlesme_takma_adlari(birlestirme_id)")


def _kayitli_liste_migrate(conn):
    """Kayıtlı listeler (Tur 14B, Mesaj 12 R3; şema onaylı — PUAN karar 5). Liste = KAYIT KÜMESİ (süzgeç değil),
    KİŞİSEL (yalnız sahibi görür — PUAN karar 2). Kalem yabancı anahtarı yalnız listeye (liste silinince kalemleri
    gider); kayit_id'de yabancı anahtar YOK: kayıt sonradan silinirse liste bunu BİLDİRİR (sessizce düşmez).
    YETKİ TAŞIMAZ: listeyi açan kullanıcı kayıtları kendi firma/sütun yetkisiyle görür (gölge görünümler).
    Ayrı fonksiyon (Tur 13 şema işiyle çakışmasın); idempotent."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS kayitli_listeler ("
        " id              INTEGER PRIMARY KEY,"
        " ad              TEXT    NOT NULL,"
        " tur             TEXT    NOT NULL,"
        " sahip_kullanici INTEGER NOT NULL,"
        " olusturma       TEXT    NOT NULL DEFAULT (datetime('now')))"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS kayitli_liste_kalemleri ("
        " liste_id INTEGER NOT NULL REFERENCES kayitli_listeler(id) ON DELETE CASCADE,"
        " kayit_id INTEGER NOT NULL,"
        " PRIMARY KEY (liste_id, kayit_id))"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_kayitli_listeler_sahip ON kayitli_listeler(sahip_kullanici, id)")
    goc_t19b_liste_anahtar(conn)

    goc_t13(conn)
    goc_t14d(conn)
    goc_t16b(conn)          # T13K anahtar tamamlamasından ÖNCE: çevrilemeyen SD kaydının anahtarı boşaltılır
    goc_t37d_kalem_dahili_no(conn)   # T13K'dan ÖNCE: kalem ham sütunu olmadan T13K_BAG tamamlaması okuyamaz
    goc_t13k(conn)
    goc_t17c_kalem_kur(conn)


def goc_t19b_liste_anahtar(conn):
    """T19B (onaylı şema değişikliği 2026-10-01): kayıtlı liste METİN anahtarlı kalem taşıyabilir — teklif
    grup anahtarı (`firma_talepAnahtarı_ürün`, routers/quotes.make_key). Neden YENİ TABLO (kalemlere sütun değil):
    `kayitli_liste_kalemleri.kayit_id INTEGER NOT NULL` + PRIMARY KEY(liste_id, kayit_id); SQLite NOT NULL'ı
    ALTER ile kaldıramaz → sütun yolu tablo yeniden kurmayı (veri kopyalama) gerektirirdi. Ayrı tablo eski tabloya
    ve onu okuyan yollara (birleştirme, veri yönetimi, veri düzeltme) HİÇ dokunmaz. Bir liste tek türdür: `teklif`
    listesi kalemlerini yalnız burada, diğer türler yalnız eski tabloda tutar (uygulama kuralı, routers/listeler).
    Yabancı anahtar yalnız listeye (CASCADE); anahtarda yok — grup sonradan kaybolursa liste `silinen` sayar.
    Geriye uyumlu: yalnız yoksa kurulur, eski listeler aynen kalır; idempotent."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS kayitli_liste_anahtarlari ("
        " liste_id INTEGER NOT NULL REFERENCES kayitli_listeler(id) ON DELETE CASCADE,"
        " anahtar  TEXT    NOT NULL,"
        " PRIMARY KEY (liste_id, anahtar))"
    )
    # Teklif listesi açılışı grubu `product_id IN (…)` ile arar (routers/listeler._teklif_gruplari) — dizin (veri değişmez)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_quotes_product ON quotes(product_id)")


# ─── T17C: kur SATIR düzeyinde (K7, onaylı şema değişikliği 2026-09-30) ──────────────────────────────────────
# Eskiden kur yalnız purchase_orders'ta: siparişin SON satırının kuru bütün siparişe geçiyor, boş kurlu satır kardeş
# satırın kuruyla sessizce doluyordu. Yeni: order_items.currency (TEXT) + order_items.exchange_rate (REAL), ikisi de
# NULL olabilir. İçe aktarma satırın kendi değerini yazar; boş kur BOŞ kalır (yandan doldurulmaz).
# Göç (geriye uyumlu): sütunlar YOKSA eklenir ve MEVCUT kalemler o anki sipariş değeriyle doldurulur (eski veride
# bilinen tek kur buydu — davranış değişmez). Doldurma YALNIZ sütunun eklendiği koşuda yapılır: sonradan bilerek
# NULL yazılmış satır bir sonraki açılışta sipariş değeriyle doldurulmaz. İdempotent.
# Okuma kuralı (tek yer: metrikler.kalem_pb_sql / kalem_kur_sql): kalemin para birimi NULL ise (göç öncesi/
# içe aktarma dışı yazılmış satır) sipariş değerleri geçerlidir; kalemin para birimi doluysa kalemin kuru esastır.
def goc_t17c_kalem_kur(conn) -> int:
    """Dönen: bu koşuda sipariş değeriyle doldurulan kalem sayısı (sütunlar zaten varsa 0)."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(order_items)")}
    eklendi = False
    if "currency" not in cols:
        conn.execute("ALTER TABLE order_items ADD COLUMN currency TEXT")
        eklendi = True
    if "exchange_rate" not in cols:
        conn.execute("ALTER TABLE order_items ADD COLUMN exchange_rate REAL")
        eklendi = True
    if not eklendi:
        return 0
    return conn.execute(
        "UPDATE order_items SET "
        "currency = (SELECT po.currency FROM purchase_orders po WHERE po.id = order_items.order_id), "
        "exchange_rate = (SELECT po.exchange_rate FROM purchase_orders po WHERE po.id = order_items.order_id) "
        "WHERE currency IS NULL AND exchange_rate IS NULL").rowcount


# ─── T16B: "Satınalma / Satınalma dışı (SA/SD)" ayrımı kalktı (KAPI, karar 2026-09-29) ─────────────────────────────
# Tek sipariş türü. purchase_orders.source SİLİNMEZ (geri alma güvenliği) ama anlamını yitirir: yeni yazım sabit 'SA'.
# Göç: 'SD' satırı 'SA'ya çevrilir. Aynı firmada aynı numara (ham ya da anahtar) SA'da da varsa ÇEVRİLMEZ — 'SD' kalır,
# anahtarı boşaltılır + `anahtar_cakisma=1` (T13K deseni; silme/birleştirme YOK; Ayarlar'daki çakışma listesinde görünür).
# Kayıtlı veri türü adları (import_templates / ogrenilen_basliklar / import_runs) 'orders'a çevrilir; aynı ad+tür zaten
# varsa (UNIQUE) eski ad bırakılır ve kod okurken çevirir (importer.veri_turu). Özet `settings.goc_t16b`. İdempotent.
def goc_t16b(conn) -> dict:
    import json
    from app.services.kimlik import numara_anahtari
    ozet = {"cevrilen": 0, "isaretlenen": 0, "tur_adi": {}}
    po_cols = {r[1] for r in conn.execute("PRAGMA table_info(purchase_orders)")}
    if "source" in po_cols:
        anahtarli = "order_key" in po_cols and "anahtar_cakisma" in po_cols
        sa: Dict[Any, set] = {}
        for cid, no in conn.execute("SELECT company_id, order_no FROM purchase_orders WHERE source='SA'"):
            k = numara_anahtari(no)
            sa.setdefault(cid, set()).update({("ham", no)} | ({("k", k)} if k is not None else set()))
        cevir, isaretle = [], []
        for rid, cid, no in conn.execute(
                "SELECT id, company_id, order_no FROM purchase_orders WHERE source='SD' ORDER BY id").fetchall():
            k = numara_anahtari(no)
            var = sa.setdefault(cid, set())
            if ("ham", no) in var or (k is not None and ("k", k) in var):
                isaretle.append(rid)
            else:
                cevir.append(rid)
                var.update({("ham", no)} | ({("k", k)} if k is not None else set()))
        if cevir and anahtarli:
            # (company_id, source, order_key) UNIQUE: kaynak değişmeden önce anahtar boşaltılır; T13K tamamlaması yazar
            conn.executemany("UPDATE purchase_orders SET order_key=NULL WHERE id=?", [(i,) for i in cevir])
        conn.executemany("UPDATE purchase_orders SET source='SA' WHERE id=?", [(i,) for i in cevir])
        if isaretle and anahtarli:
            conn.executemany("UPDATE purchase_orders SET order_key=NULL, anahtar_cakisma=1 WHERE id=?",
                             [(i,) for i in isaretle])
        ozet["cevrilen"] = len(cevir)
        ozet["isaretlenen"] = len(isaretle)
    for tablo, sutun in (("import_templates", "data_type"), ("ogrenilen_basliklar", "veri_turu"),
                         ("import_runs", "data_type")):
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tablo,)).fetchone():
            continue
        n = conn.execute(f"UPDATE OR IGNORE {tablo} SET {sutun}='orders' "
                         f"WHERE {sutun} IN ('orders_sa', 'orders_sd')").rowcount
        kalan = conn.execute(f"SELECT COUNT(*) FROM {tablo} WHERE {sutun} IN ('orders_sa', 'orders_sd')").fetchone()[0]
        if n or kalan:
            ozet["tur_adi"][tablo] = {"cevrilen": n, "eski_adla_kalan": kalan}
    if ozet["cevrilen"] or ozet["isaretlenen"] or ozet["tur_adi"]:
        conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        onceki = conn.execute("SELECT value FROM settings WHERE key='goc_t16b'").fetchone()
        birikim = json.loads(onceki[0]) if onceki else {"cevrilen": 0, "isaretlenen": 0}
        yeni = {"cevrilen": birikim.get("cevrilen", 0) + ozet["cevrilen"], "isaretlenen": ozet["isaretlenen"]}
        if onceki is None or ozet["cevrilen"] or birikim.get("isaretlenen") != ozet["isaretlenen"]:
            conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('goc_t16b', ?)",
                         (json.dumps(yeni, sort_keys=True),))
    return ozet


# ─── T13K kalıcı numara anahtarı (SEMA-SOZLESMESI §6; KAPI kararı PLAN-TUR14 "T13K", yol A) ──────────────────────
# Veritabanı tekilliği temizlenmiş numaraya bakar, ham yazıma değil. Ham değer görüntü için saklanır; anahtar
# `kimlik.numara_anahtari(ham)` (TEK KAYNAK) ile yazıldığı an hesaplanır (importer) ve göçte / ham SQL ile yazılmış
# satırlarda `anahtar_tamamla` ile doldurulur. company_id İÇ kimliktir — yazılı firma kodu anahtara girmez.
# (tablo, ham sütun, anahtar sütunu, tekillik grubu)
# T16B: sipariş tekilliği firma + numara (source sabit 'SA'; göçte çevrilemeyen eski 'SD' kaydı anahtarsız + işaretli).
# DB dizini ux_po_order_key (company_id, source, order_key) DEĞİŞMEDİ — bu grup ondan sıkıdır, dizin hep sağlanır.
T13K_KIMLIK = (("purchase_orders", "order_no", "order_key", ("company_id",)),
               ("requisitions", "req_no", "req_key", ("company_id",)),
               ("ledger_balances", "cari_code", "cari_key", ("company_id",)))
# Bağlantı numaraları: dizin, tekil DEĞİL. T37D: order_items.internal_req_no/_key (kalem düzeyi teklif bağı; ham
# sütunu goc_t37d ekler — goc_t13k'dan ÖNCE koşar).
T13K_BAG = (("order_items", "req_no", "req_key"), ("order_items", "invoice_no", "invoice_key"),
            ("order_items", "internal_req_no", "internal_req_key"),
            ("purchase_orders", "rfq_no", "rfq_key"), ("purchase_orders", "internal_req_no", "internal_req_key"),
            ("quotes", "rfq_no", "rfq_key"), ("quotes", "internal_req_no", "internal_req_key"))


def goc_t13k(conn) -> int:
    """T13K göçü (idempotent): anahtar sütunları + UNIQUE dizinler + bağlantı dizinleri, ardından `anahtar_tamamla`.
    Dönen: anahtar çakışmalı (anahtarsız bırakılmış) kayıt sayısı."""
    for tablo, _, anahtar, _ in T13K_KIMLIK:
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({tablo})")}
        if anahtar not in cols:
            conn.execute(f"ALTER TABLE {tablo} ADD COLUMN {anahtar} TEXT")
        if "anahtar_cakisma" not in cols:
            # 1 = numarası temizlenince başka (daha küçük kimlikli) kayda düştü → anahtarı NULL; kayıt silinmez/birleşmez
            conn.execute(f"ALTER TABLE {tablo} ADD COLUMN anahtar_cakisma INTEGER NOT NULL DEFAULT 0")
    for tablo, _, anahtar in T13K_BAG:
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({tablo})")}
        if anahtar not in cols:
            conn.execute(f"ALTER TABLE {tablo} ADD COLUMN {anahtar} TEXT")
    # Tüm anahtarlar NULL iken dizin kurulur (SQLite UNIQUE birden çok NULL'a izin verir); doldurma tekilliği korur.
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_po_order_key ON purchase_orders(company_id, source, order_key)")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_req_req_key ON requisitions(company_id, req_key)")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_led_cari_key ON ledger_balances(company_id, cari_key)")
    for tablo, _, anahtar in T13K_BAG:
        conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{tablo}_{anahtar} ON {tablo}({anahtar})")
    return anahtar_tamamla(conn)


def _anahtar_plani(conn):
    """Saklı anahtarın ham numaradan TÜRETİLMESİ gereken hâli ile bugünkü hâli arasındaki fark (Tur 15H #1).
    Kimlik tablolarında hedef: aynı (grup, anahtar)a düşen kayıtlardan anahtarı ZATEN doğru tutan, yoksa en küçük
    kimlikli olan anahtarı alır; diğerleri NULL + `anahtar_cakisma=1`. Boş numara → NULL, işaretsiz. Grup değeri NULL
    olan satır tekillik dışıdır. Bağ tablolarında hedef yalnız `numara_anahtari(ham)`.
    Dönen: ({tablo: [(id, eski_anahtar, yeni_anahtar, yeni_isaret)]}, {(tablo, anahtar sütunu): [(yeni, id)]})."""
    from app.services.kimlik import numara_anahtari, siparis_anahtari, tipli_anahtar_mi
    bellek: Dict[Any, Any] = {}

    def na(v):
        if v not in bellek:
            bellek[v] = numara_anahtari(v)
        return bellek[v]

    kimlik: Dict[str, list] = {}
    for tablo, ham, anahtar, grup in T13K_KIMLIK:
        g = ", ".join(grup)
        # T16B: siparişte eski 'SD' kaydı (göçte çevrilemeyen) anahtarı ASLA güncel kayıttan almaz — önce 'SA' sırası
        siparis = tablo == "purchase_orders"
        sira = "CASE WHEN source = 'SA' THEN 0 ELSE 1 END, id" if siparis else "id"
        satirlar = conn.execute(
            f"SELECT id, {g}, {ham}, {anahtar}, anahtar_cakisma{', order_type' if siparis else ''} FROM {tablo} "
            f"WHERE {ham} IS NOT NULL OR {anahtar} IS NOT NULL OR anahtar_cakisma <> 0 ORDER BY {sira}").fetchall()
        n = len(grup)
        sahip: Dict[tuple, int] = {}
        hesap = []
        for r in map(tuple, satirlar):          # sqlite3.Row da gelebilir (çağıranın bağlantısı)
            rid, gv, k, simdi = r[0], tuple(r[1:1 + n]), na(r[1 + n]), r[2 + n]
            if siparis and tipli_anahtar_mi(simdi):
                # T29A: tipli biçimle yazılmış sipariş tipli kalır (no + tip); tipsiz/eski satır tipsiz kalır —
                # biçim göçü YOK (eski katlanmış sipariş tipli sayılırsa çift sayım ön-kontrolden kaçardı)
                k = siparis_anahtari(r[1 + n], r[4 + n]) or k
            hesap.append((rid, gv, k, simdi, r[3 + n]))
            if k is not None and all(v is not None for v in gv):
                sahip.setdefault(gv + (k,), rid)          # en küçük kimlik (satırlar `sira` düzeninde)
        # anahtarı ZATEN doğru tutan önceliklidir; birden çoksa (T16B: eski SA + SD aynı numara) `sira`da ilk olan
        dogru: Dict[tuple, int] = {}
        for rid, gv, k, simdi, _ in hesap:
            if k is not None and simdi == k and all(v is not None for v in gv):
                dogru.setdefault(gv + (k,), rid)
        sahip.update(dogru)
        fark = []
        for rid, gv, k, simdi, isaret in hesap:
            if k is None:
                hedef = (None, 0)
            elif any(v is None for v in gv) or sahip[gv + (k,)] == rid:
                hedef = (k, 0)
            else:
                hedef = (None, 1)
            if (simdi, 1 if isaret else 0) != hedef:
                fark.append((rid, simdi) + hedef)
        kimlik[tablo] = fark
    bag: Dict[tuple, list] = {}
    for tablo, ham, anahtar in T13K_BAG:
        bag[(tablo, anahtar)] = [
            (na(hv), rid) for rid, hv, simdi in conn.execute(
                f"SELECT id, {ham}, {anahtar} FROM {tablo} WHERE {ham} IS NOT NULL OR {anahtar} IS NOT NULL")
            if na(hv) != simdi]
    return kimlik, bag


def anahtar_uyumsuz_say(conn) -> int:
    """DETEKTÖR (Tur 15H #1): saklı anahtarı ham numarasıyla UYUŞMAYAN satır sayısı — bayat anahtar, ham dolu ama
    anahtarı boş (çakışma işareti olmadan), ham boş ama anahtar dolu, sahibi kalmamış çakışma işareti. Her yazma
    yolundan sonra 0 olmalı; `anahtar_tamamla` bunu 0'a indirir. Salt okur."""
    kimlik, bag = _anahtar_plani(conn)
    return sum(len(v) for v in kimlik.values()) + sum(len(v) for v in bag.values())


def anahtar_tamamla(conn) -> int:
    """Saklı anahtarları ham numarayla UYUMLU hâle getirir: NULL olanı doldurur, bayat olanı (ham numara sonradan
    değişmiş — eski yedeğe dönüş, geri al, ham SQL) yeniden yazar (Tur 15H #1; `numara_anahtari(ham) != anahtar`).
    Kimlik tablolarında aynı (grup, anahtar)a düşen kayıtlardan anahtarı doğru tutan / en küçük kimlikli olan anahtarı
    alır, diğerleri NULL + `anahtar_cakisma=1` (SİLME / BİRLEŞTİRME YOK). Çakışmalı kaydın sahibi artık yoksa anahtarını
    alır ve işareti kalkar. Grup değeri NULL olan satır (firması boş cari) tekillik dışıdır — veritabanı da öyle sayar.
    Çağıranın işlemi içinde koşar (COMMIT çağırana aittir).
    Dönen: çakışmalı kayıt sayısı (toplam); ayrıntı `settings.anahtar_cakisma` (0 iken ve önceki kayıt yokken yazılmaz).
    İdempotent: ikinci koşu hiçbir satırı değiştirmez."""
    import json
    kimlik, bag = _anahtar_plani(conn)
    tablolar: Dict[str, int] = {}
    for tablo, _, anahtar, _ in T13K_KIMLIK:
        fark = kimlik[tablo]
        # UNIQUE dizin: önce değişen satırların eski anahtarı boşaltılır, sonra hedef yazılır
        conn.executemany(f"UPDATE {tablo} SET {anahtar}=NULL WHERE id=?",
                         [(rid,) for rid, simdi, *_ in fark if simdi is not None])
        conn.executemany(f"UPDATE {tablo} SET {anahtar}=?, anahtar_cakisma=? WHERE id=?",
                         [(yeni, isaret, rid) for rid, _, yeni, isaret in fark])
        tablolar[tablo] = conn.execute(f"SELECT COUNT(*) FROM {tablo} WHERE anahtar_cakisma <> 0").fetchone()[0]
    for (tablo, anahtar), yaz in bag.items():
        conn.executemany(f"UPDATE {tablo} SET {anahtar}=? WHERE id=?", yaz)
    toplam = sum(tablolar.values())
    conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
    onceki = conn.execute("SELECT value FROM settings WHERE key='anahtar_cakisma'").fetchone()
    if toplam or onceki is not None:
        deger = json.dumps({"toplam": toplam, "tablolar": tablolar}, ensure_ascii=False, sort_keys=True)
        if onceki is None or onceki[0] != deger:
            conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('anahtar_cakisma', ?)", (deger,))
    return toplam


# ─── Tur 14D şeması (PLAN-TUR14 "Şema", tur açılışıyla onaylı) ─────────────────────────────────────────────────
# K2 profil parmak izi: import_templates.imza — temizlenmiş başlık kümesi (JSON dizi, sıralı; tanima.dosya.imza).
#    NULL = eski profil (imzasız): örtüşme eşlemedeki başlık adlarından hesaplanır.
# K8 öğrenilen başlıklar: onaylanan (olumlu) / reddedilen (olumsuz) başlık → alan; Ayarlar'da listelenir/silinir.
OGRENILEN_BASLIKLAR_SQL = """
CREATE TABLE IF NOT EXISTS ogrenilen_basliklar (
    id               INTEGER PRIMARY KEY,
    baslik_anahtari  TEXT    NOT NULL,   -- kelime normalize başlık (importer._norm_words)
    baslik           TEXT,               -- son görülen ham başlık (görüntü)
    alan             TEXT    NOT NULL,   -- DATA_TYPES alanı
    veri_turu        TEXT    NOT NULL,   -- orders | requisitions | quotes | ledger
    olumlu           INTEGER NOT NULL,   -- 1 onaylandı · 0 reddedildi (o alana önerilmez)
    kim              TEXT,
    ne_zaman         TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE(baslik_anahtari, alan, veri_turu)
)
"""


def goc_t14d(conn) -> None:
    """Tur 14D göçü (idempotent; mevcut veriye dokunmaz): imza sütunu + öğrenilen başlıklar tablosu."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(import_templates)")}
    if "imza" not in cols:
        conn.execute("ALTER TABLE import_templates ADD COLUMN imza TEXT")
    conn.execute(OGRENILEN_BASLIKLAR_SQL)


# ─── Tur 13 şeması (KAPI sözleşmesi iç kayıt §1–§3, onaylı 2026-09-28) ───
# Kalem düzeyi ERP alanları, teklif kod/VKN bağı ve talep kalemleri. Göç idempotent: sütun yoksa eklenir; eski
# `extra` içindeki değer sütuna TAŞINIR (taşınan anahtar extra'dan düşer — iki yerde iki doğru olmaz). Geçersiz
# değer taşınmaz, extra'da kalır (veri kaybı yok) ve sayılır (`settings.goc_t13_kalite`).
T13_ORDER_ITEM_COLUMNS = (("promised_date", "TEXT"), ("invoice_amount", "REAL"), ("invoice_no", "TEXT"),
                          ("line_status", "TEXT"), ("closed_date", "TEXT"))
T13_QUOTE_COLUMNS = (("product_code", "TEXT"), ("supplier_vkn", "TEXT"))
# Eski yüklemelerde serbest/tanınan alan olarak extra'ya düşmüş anahtar → sütun. Anahtar = importer.field_key(başlık)
# (şablon ve yaygın ERP başlıkları: "Termin Tarihi", "Malzeme Kodu", "VKN", "Tedarikçi VKN", "VKN/TCKN").
T13_TASINAN = {
    "order_items": (("termin_tarihi", "promised_date", "tarih"),),
    "quotes": (("malzeme_kodu", "product_code", "metin"), ("vkn", "supplier_vkn", "metin"),
               ("tedarikci_vkn", "supplier_vkn", "metin"), ("vkn_tckn", "supplier_vkn", "metin")),
}
REQUISITION_ITEMS_SQL = """
CREATE TABLE IF NOT EXISTS requisition_items (
    id              INTEGER PRIMARY KEY,
    requisition_id  INTEGER NOT NULL REFERENCES requisitions(id) ON DELETE CASCADE,
    line_no         INTEGER,
    product_code    TEXT,
    product_name    TEXT,
    product_id      INTEGER REFERENCES products(id),
    quantity        REAL,
    unit            TEXT,
    extra           TEXT
)
"""


def _iso_tarih(v) -> Optional[str]:
    """extra'daki tarih değeri → ISO 'YYYY-MM-DD' (importer._date'in yazdığı biçim) ya da None (geçersiz/yer tutucu)."""
    import datetime
    s = str(v).strip()[:10] if v is not None else ""
    try:
        d = datetime.date.fromisoformat(s)
    except ValueError:
        return None
    iso = d.isoformat()
    return iso if iso >= MIN_REAL_DATE else None


def goc_t13(conn) -> dict:
    """Tur 13 göçü (idempotent). Dönen: {'tasinan': {tablo.anahtar: n}, 'gecersiz': {…}, 'talep_kalemi': n}."""
    import json
    ozet = {"tasinan": {}, "gecersiz": {}, "talep_kalemi": 0}
    for tablo, sutunlar in (("order_items", T13_ORDER_ITEM_COLUMNS), ("quotes", T13_QUOTE_COLUMNS)):
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({tablo})")}
        for col, tur in sutunlar:
            if col not in cols:
                conn.execute(f"ALTER TABLE {tablo} ADD COLUMN {col} {tur}")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_items_promised ON order_items(promised_date)")

    # extra → sütun taşıma: yalnız sütunu BOŞ ve extra'sında anahtar olan satır (ikinci koşuda bulunacak satır yok;
    # geçersiz değer extra'da kaldığı için her koşuda yeniden SAYILIR ama yazılmaz → sonuç aynı)
    for tablo, esler in T13_TASINAN.items():
        for anahtar, col, tur in esler:
            yol = '$."' + anahtar + '"'
            rows = conn.execute(
                f"SELECT id, extra FROM {tablo} WHERE {col} IS NULL AND extra IS NOT NULL AND json_valid(extra) "
                f"AND json_extract(extra, ?) IS NOT NULL", (yol,)).fetchall()
            for rid, extra in rows:
                d = json.loads(extra)
                ham = d.get(anahtar)
                deger = _iso_tarih(ham) if tur == "tarih" else (str(ham).strip() or None)
                if deger is None:
                    k = f"{tablo}.{anahtar}"
                    ozet["gecersiz"][k] = ozet["gecersiz"].get(k, 0) + 1
                    continue
                d.pop(anahtar)
                conn.execute(f"UPDATE {tablo} SET {col}=?, extra=? WHERE id=?",
                             (deger, json.dumps(d, ensure_ascii=False) if d else None, rid))
                k = f"{tablo}.{anahtar}"
                ozet["tasinan"][k] = ozet["tasinan"].get(k, 0) + 1

    # Talep kalemleri: başlık tek satırlık eski yapıdaysa (kalemi yok) ürün/miktar/birim 1. kalem olur. Başlığın eski
    # ürün sütunları SİLİNMEZ (geri uyum); okuyan kod kaleme geçti.
    conn.execute(REQUISITION_ITEMS_SQL)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_req_items_req ON requisition_items(requisition_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_req_items_product ON requisition_items(product_id)")
    ozet["talep_kalemi"] = conn.execute(
        "INSERT INTO requisition_items(requisition_id, line_no, product_code, product_name, product_id, quantity, unit)"
        " SELECT r.id, 1, p.code, p.name, r.product_id, r.quantity, r.unit FROM requisitions r"
        " LEFT JOIN products p ON p.id = r.product_id"
        " WHERE NOT EXISTS (SELECT 1 FROM requisition_items i WHERE i.requisition_id = r.id)").rowcount
    if ozet["tasinan"] or ozet["gecersiz"] or ozet["talep_kalemi"]:
        # T13F 3b: ilk göç kaydı korunur — sonraki koşu yalnız YENİ taşıma / talep kalemi varsa kayda EKLER (sayılar
        # toplanır; geçersiz = bu koşudaki güncel durum, çünkü geçersiz değer extra'da kalıp her koşuda yeniden sayılır)
        conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        r = conn.execute("SELECT value FROM settings WHERE key='goc_t13_kalite'").fetchone()
        try:
            onceki = json.loads(r[0]) if r is not None and r[0] else None
        except ValueError:
            onceki = None
        yaz = dict(ozet)
        if isinstance(onceki, dict):
            if not (ozet["tasinan"] or ozet["talep_kalemi"]):
                return ozet
            tasinan = dict(onceki.get("tasinan") or {})
            for k, n in ozet["tasinan"].items():
                tasinan[k] = tasinan.get(k, 0) + n
            yaz = {"tasinan": tasinan, "gecersiz": ozet["gecersiz"],
                   "talep_kalemi": (onceki.get("talep_kalemi") or 0) + ozet["talep_kalemi"]}
        conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('goc_t13_kalite', ?)",
                     (json.dumps(yaz, ensure_ascii=False),))
    return ozet


def reconcile_field_registry(conn) -> int:
    """Kaydı yeniden hesaplar: varlığında artık HİÇ dolu değeri olmayan anahtarın kaydı silinir
    (replace modu / geri dönüş sonrası bayat alan dışa aktarmada görünmez). Veri aynı başlıkla geri
    gelirse aynı anahtar yeniden kaydedilir. Dönen: silinen kayıt sayısı. İdempotent."""
    removed = 0
    for key, entity in conn.execute("SELECT key, entity FROM field_registry").fetchall():
        if entity not in EXTRA_TABLES:
            continue
        path = '$."' + key.replace('"', '') + '"'
        hit = conn.execute(
            f"SELECT 1 FROM {entity} WHERE extra IS NOT NULL AND "
            f"(CASE WHEN json_valid(extra) THEN json_extract(extra, ?) END) IS NOT NULL LIMIT 1",
            (path,)).fetchone()
        if not hit:
            conn.execute("DELETE FROM field_registry WHERE key=?", (key,))
            removed += 1
    return removed


def _clean_placeholder_dates(conn):
    """1975 gibi yer tutucu tarihleri NULL yapar — idempotent, her açılışta güvenli."""
    for table, columns in _DATE_COLUMNS.items():
        for col in columns:
            conn.execute(
                f"UPDATE {table} SET {col}=NULL WHERE {col} < ? OR {col} = ''",
                (MIN_REAL_DATE,),
            )


def _ensure_default_admin():
    from app.auth import hash_password, varsayilan_sifre_mi
    conn = get_db()
    existing = conn.execute("SELECT id FROM users WHERE role='admin'").fetchone()
    if not existing:
        salt, pw_hash = hash_password(DEFAULT_ADMIN_PASSWORD)
        conn.execute(
            "INSERT INTO users(username, password_hash, salt, role, must_change_password, profile_id) "
            "VALUES(?,?,?,'admin',1,(SELECT id FROM access_profiles WHERE builtin='yonetici'))",
            ("admin", pw_hash, salt),
        )
        conn.commit()
        print("\n" + "="*50)
        print("  Varsayilan admin hesabi olusturuldu: admin / admin123")
        print("  Ilk giriste sifre degistirmek ZORUNLUDUR.")
        print("="*50 + "\n")
    # Varsayılan şifreyi hâlâ kullanan her hesap değiştirmeye zorlanır
    for u in conn.execute("SELECT id, salt, password_hash FROM users WHERE must_change_password=0"):
        if varsayilan_sifre_mi(u["salt"], u["password_hash"]):        # 94-G H3: özet anahtarlı önbellek
            conn.execute("UPDATE users SET must_change_password=1 WHERE id=?", (u["id"],))
    conn.commit()
    conn.close()
