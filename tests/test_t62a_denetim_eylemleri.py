"""Tur 62-A EK (KAPI kararı) — Denetim kaydı eylem sözlüğü arka ucun yazdığı TÜM eylemleri kapsar.

app/ altındaki audit_log yazım yerleri (denetim / yonetim_denetimi / _kayit_ekle çağrılarının eylem argümanı, *_EYLEMI
sabitleri) AST ile toplanır ve web testindeki sabit diziyle (web/src/test/t62a-denetim-eylemleri.test.ts, işaretler
arası) karşılaştırılır. Yeni eylem eklenince bu test kırmızı olur → diziye ve sözlüğe (denetimEylemleri.ts) eklenir.
Dinamik eylem adı (değişken / f-string) bilinen yerlerde açılır; bilinmeyen yeni dinamik yer de kırmızıdır.
Tur 62-A4 (DOGRULAMA-62A B3): eylem anahtar argümanla (`action="…"`) verilse de, `_EYLEMI` adı taşımayan sabitle doğrudan
`INSERT INTO audit_log` yazılsa da toplanır; çözülemeyen biçim kırmızıdır. Sentetik kaynakla kanıt aşağıda.
"""
import ast
import pathlib
import re

KOK = pathlib.Path(__file__).resolve().parent.parent
APP = KOK / "app"
WEB_TEST = KOK / "web" / "src" / "test" / "t62a-denetim-eylemleri.test.ts"
SOZLUK = KOK / "web" / "src" / "pages" / "ayarlar" / "denetimEylemleri.ts"
FONKSIYONLAR = {"denetim", "yonetim_denetimi", "_kayit_ekle"}


def _veri_islemleri() -> list:
    """settings_.py `veri_{islem}`: islem değerleri veri_yonetimi.calistir'in kabul listesinden."""
    m = re.search(r"if islem not in \(([^)]*)\):", (APP / "services" / "veri_yonetimi.py").read_text(encoding="utf-8"))
    assert m, "veri_yonetimi.py: islem kabul listesi bulunamadı"
    return [f"veri_{x}" for x in re.findall(r'"([a-z_]+)"', m.group(1))]


def _import_eylemleri() -> list:
    """import_.py: `eylem = "yeniden_esle" if … else "yapistir" if … else "ice_aktarma"` — koşullu ifadenin DALLARI
    (koşuldaki karşılaştırma metni, ör. "pano", eylem değil)."""
    agac = ast.parse((APP / "routers" / "import_.py").read_text(encoding="utf-8"))
    out = []
    for n in ast.walk(agac):
        if isinstance(n, ast.Assign) and [getattr(t, "id", None) for t in n.targets] == ["eylem"]:
            dal = [n.value]
            while dal:
                d = dal.pop()
                if isinstance(d, ast.IfExp):
                    dal += [d.body, d.orelse]
                elif isinstance(d, ast.Constant) and isinstance(d.value, str):
                    out.append(d.value)
    assert out, "import_.py: eylem ataması bulunamadı"
    return out


# (dosya, argüman metni) → açılımı; auth.py'deki ikisi `action` parametresini aynen geçirir (yazım yeri değil)
DINAMIK = {
    ("auth.py", "action"): lambda: [],
    ("import_.py", "eylem"): _import_eylemleri,
    ("settings_.py", "f'veri_{islem}'"): _veri_islemleri,
    ("settings_.py", "'sozluk_kaydet' if ad else 'sozluk_sil'"): lambda: ["sozluk_kaydet", "sozluk_sil"],
}


_AUDIT_INSERT = re.compile(r"\bINSERT\s+(?:OR\s+\w+\s+)?INTO\s+(?:main\.)?audit_log\b", re.I)


def _sql_eylem_dugumu(sql: str, cagri: ast.Call):
    """`INSERT INTO audit_log(…, action, …) VALUES (…)` → eylem düğümü (Constant ya da parametre ifadesi) ya da None."""
    m = re.search(r"audit_log\s*\(([^)]*)\)\s*VALUES\s*\((.*)\)", sql, re.I | re.S)
    if not m:
        return None
    sutun = [x.strip().lower() for x in m.group(1).split(",")]
    deger = [x.strip() for x in re.split(r",(?![^(]*\))", m.group(2))]
    if "action" not in sutun or len(sutun) != len(deger):
        return None
    i = sutun.index("action")
    if re.fullmatch(r"'[^']*'", deger[i]):
        return ast.Constant(deger[i][1:-1])
    if deger[i] != "?" or len(cagri.args) < 2 or not isinstance(cagri.args[1], (ast.Tuple, ast.List)):
        return None
    sira = sum(1 for x in deger[:i] if x == "?")
    elems = cagri.args[1].elts
    return elems[sira] if sira < len(elems) else None


def _ad(x):
    return x.id if isinstance(x, ast.Name) else x.attr if isinstance(x, ast.Attribute) else None


def _takma_adlar(agac) -> set:
    """Tur 62-A9 (DOGRULAMA-62A2 Ş-b): dosyada denetim fonksiyonlarını gösteren TÜM adlar — asıl adlar + içe aktarma
    takma adı (`from app.auth import denetim as _d`) + atamayla takma ad (`_d = denetim`, `_d = auth.denetim`, zincir)."""
    takma = set(FONKSIYONLAR)
    for n in ast.walk(agac):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            takma.update(a.asname for a in n.names if a.asname and a.name.split(".")[-1] in FONKSIYONLAR)
    degisti = True
    while degisti:
        degisti = False
        for n in ast.walk(agac):
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) \
                    and _ad(n.value) in takma and n.targets[0].id not in takma:
                takma.add(n.targets[0].id)
                degisti = True
    return takma


def _kaynaklar():
    return [(p.name, str(p.relative_to(KOK)), p.read_text(encoding="utf-8")) for p in APP.rglob("*.py")]


def arka_uc_eylemleri(kaynaklar=None) -> set:
    """kaynaklar: [(dosya adı, gösterim yolu, kaynak metni)] — varsayılan app/ altı (testte sentetik kaynak verilir)."""
    bulunan, bilinmeyen = set(), []
    for ad_, yol, metin in (kaynaklar if kaynaklar is not None else _kaynaklar()):
        agac = ast.parse(metin)
        ebeveyn = {c: n for n in ast.walk(agac) for c in ast.iter_child_nodes(n)}
        sabit = {}
        for n in ast.walk(agac):
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) \
                    and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
                sabit[n.targets[0].id] = n.value.value
                if n.targets[0].id.endswith("_EYLEMI"):
                    bulunan.add(n.value.value)
        adaylar = []                                   # (eylem düğümü ya da None, satır)
        takma = _takma_adlar(agac)
        cagri_adi = {id(n.func) for n in ast.walk(agac) if isinstance(n, ast.Call)}
        takma_atama = {id(n.value) for n in ast.walk(agac) if isinstance(n, ast.Assign) and _ad(n.value) in takma}
        for n in ast.walk(agac):
            # Ş-b: fonksiyon çağrı dışında (argüman, partial, sözlük…) kullanılıyorsa eylemi çözülemez → kırmızı
            if isinstance(n, (ast.Name, ast.Attribute)) and isinstance(n.ctx, ast.Load) and _ad(n) in takma \
                    and id(n) not in cagri_adi and id(n) not in takma_atama \
                    and not (isinstance(n, ast.Name) and isinstance(ebeveyn.get(n), ast.Attribute)):
                adaylar.append((None, n.lineno))
            if isinstance(n, ast.Call):
                if _ad(n.func) in takma:
                    kw = next((k.value for k in n.keywords if k.arg == "action"), None)
                    adaylar.append((n.args[1] if len(n.args) >= 2 else kw, n.lineno))
            elif isinstance(n, ast.Constant) and isinstance(n.value, str) and _AUDIT_INSERT.search(n.value) \
                    and not isinstance(ebeveyn.get(n), ast.Expr):     # belge dizesi yazım değil
                c = ebeveyn.get(n)                     # doğrudan yazım: SQL, çağrının ilk argümanı olmalı
                ok = isinstance(c, ast.Call) and c.args and c.args[0] is n
                adaylar.append((_sql_eylem_dugumu(n.value, c) if ok else None, n.lineno))
        for a, satir in adaylar:
            if a is None:
                bilinmeyen.append(f"{yol}:{satir} (eylem argümanı/sütunu çözülemedi)")
            elif isinstance(a, ast.Constant) and isinstance(a.value, str):
                bulunan.add(a.value)
            elif isinstance(a, ast.Name) and a.id in sabit:
                bulunan.add(sabit[a.id])
            elif (ad_, ast.unparse(a)) in DINAMIK:
                bulunan.update(DINAMIK[(ad_, ast.unparse(a))]())
            else:
                bilinmeyen.append(f"{yol}:{satir} {ast.unparse(a)}")
    assert not bilinmeyen, f"çözülemeyen dinamik denetim eylemi (DINAMIK'e açılımını ekleyin): {bilinmeyen}"
    return bulunan


def _web_dizisi() -> set:
    metin = WEB_TEST.read_text(encoding="utf-8")
    m = re.search(r"// ARKA-UC-EYLEMLERI-BAS(.*?)// ARKA-UC-EYLEMLERI-SON", metin, re.S)
    assert m, "web testinde ARKA-UC-EYLEMLERI işaretleri yok"
    return set(re.findall(r"'([a-z_0-9]+)'", m.group(1)))


def test_web_eylem_dizisi_arka_ucla_ayni():
    arka, web = arka_uc_eylemleri(), _web_dizisi()
    assert sorted(arka - web) == [], "arka uçta var, web dizisinde/sözlükte yok"
    assert sorted(web - arka) == [], "web dizisinde var, arka uç artık yazmıyor"


def test_sozluk_her_eyleme_etiket_verir():
    metin = SOZLUK.read_text(encoding="utf-8")
    anahtar = set(re.findall(r"^\s+([a-z_0-9]+): '", metin, re.M))
    assert sorted(arka_uc_eylemleri() - anahtar) == []


def test_toplayici_bilinen_yerleri_goruyor():
    """Toplayıcı kendini kandırmasın: farklı yazım biçimlerinden birer örnek mutlaka bulunur."""
    e = arka_uc_eylemleri()
    assert {"giris", "kullanici_satinalmaci_adlari",          # düz + çok satırlı çağrı
            "rapor_simdi_gonder", "yonetici_goster",           # *_EYLEMI sabiti (doğrudan INSERT dahil)
            "ice_aktarma", "veri_fabrika", "zamanlanmis_kosu"} <= e


# ─── Tur 62-A4 B3: toplayıcı yeni biçimleri yakalıyor mu — sentetik kaynakla (app/ değişmeden) ──────────────────────

_SENTETIK = """
SABIT = "sentetik_sabit"
def f(request, conn, user):
    denetim(request, action="sentetik_anahtar", user=user)
    yonetim_denetimi(request, action=SABIT, user=user)
    conn.execute("INSERT INTO audit_log(user_id, action, target, ok) VALUES (?,?,?,1)", (1, SABIT, "x"))
    conn.execute("INSERT INTO main.audit_log(action, detail) VALUES ('sentetik_duz', ?)", ("{}",))
    conn.execute(\"\"\"INSERT OR IGNORE INTO audit_log (username, action)
                    VALUES (?, ?)\"\"\", ("a", "sentetik_cok_satir"))
"""


def test_b3_anahtar_argumanli_ve_dogrudan_insert_eylemleri_toplanir():
    e = arka_uc_eylemleri([("sentetik.py", "sentetik.py", _SENTETIK)])
    assert e == {"sentetik_sabit", "sentetik_anahtar", "sentetik_duz", "sentetik_cok_satir"}, e


import pytest  # noqa: E402


@pytest.mark.parametrize("kaynak", [
    "def f(r, x):\n    denetim(r, action=x)\n",                                         # çözülemeyen anahtar argüman
    "def f(r):\n    denetim(r)\n",                                                   # eylem hiç yok
    "def f(c, x):\n    c.execute('INSERT INTO audit_log(action) VALUES (?)', (x,))\n",  # çözülemeyen parametre
    "Q = 'INSERT INTO audit_log(action) VALUES (?)'\ndef f(c):\n    c.execute(Q, ('a',))\n",   # SQL çağrı dışında
    "def f(c, t):\n    c.execute('INSERT INTO audit_log(action) VALUES (?)', t)\n",     # parametre demeti değil
])
def test_b3_cozulemeyen_yazim_kirmizi(kaynak):
    with pytest.raises(AssertionError, match="çözülemeyen"):
        arka_uc_eylemleri([("sentetik.py", "sentetik.py", kaynak)])


def test_b3_gercek_kodda_dogrudan_insert_yerleri_cozuluyor():
    """app/ altındaki doğrudan INSERT INTO audit_log yerleri (auth._kayit_ekle, rapor_simdi_gonder, yonetici_goster)
    yeni yolla da çözülür — toplayıcı hiçbirini 'bilinmeyen' saymaz (arka_uc_eylemleri kırmızı vermez)."""
    yerler = [(a, y, m) for a, y, m in _kaynaklar() if _AUDIT_INSERT.search(m)]
    assert len(yerler) >= 2, [y for _a, y, _m in yerler]
    arka_uc_eylemleri(yerler)


# ─── Tur 62-A9 (DOGRULAMA-62A2 Ş-b): takma adla içe alınan / atanan denetim fonksiyonu da toplanır ───────────────────

_TAKMA = """
from app.auth import denetim as _d
from app import auth as A
from app.auth import yonetim_denetimi as yd, _kayit_ekle as _ke
import app.auth as AUTH
kisa = _d
def f(request, conn, user):
    _d(request, action="takma_anahtar", user=user)
    _d(request, "takma_konum")
    A.denetim(request, "modul_takma")
    AUTH.yonetim_denetimi(request, action="modul_tam")
    yd(request, "takma_yonetim")
    _ke(conn, "takma_kayit")
    kisa(request, "atama_takma")
"""


def test_takma_adli_cagrilar_toplanir():
    e = arka_uc_eylemleri([("sentetik.py", "sentetik.py", _TAKMA)])
    assert e == {"takma_anahtar", "takma_konum", "modul_takma", "modul_tam", "takma_yonetim", "takma_kayit",
                 "atama_takma"}, e


@pytest.mark.parametrize("kaynak", [
    "from app.auth import denetim as _d\ndef f(r, x):\n    _d(r, action=x)\n",           # takma ad, çözülemeyen eylem
    "from app.auth import denetim as _d\ndef f(r):\n    _d(r)\n",                         # takma ad, eylem yok
    "from functools import partial\nfrom app.auth import denetim\ng = partial(denetim, action='x')\n",  # çağrı dışı
    "from app.auth import denetim as _d\nHARITA = {'a': _d}\n",                          # takma ad sözlükte
])
def test_takma_ad_cozulemeyen_kirmizi(kaynak):
    with pytest.raises(AssertionError, match="çözülemeyen"):
        arka_uc_eylemleri([("sentetik.py", "sentetik.py", kaynak)])
