"""Tur 94-A: "Hakkında › Açık kaynak bileşenler" listesini üretir → web/public/ucuncu-taraf.json.

Kaynak (AĞ İSTEĞİ YOK, yalnız yerel dosya):
- Python: requirements.txt'deki doğrudan paketler; sürüm + lisans site-packages içindeki <paket>.dist-info/METADATA'dan.
  site-packages: --site-packages, yoksa <kök>/venv/Lib/site-packages; o da yoksa çalışan yorumlayıcının paketleri.
- Web: web/package.json "dependencies" (yalnız üretim); sürüm + lisans web/node_modules/<paket>/package.json'dan.
Bulunamayan paket ya da lisans uydurulmaz: betik hata verip durur (çıkış 1).

Kullanım: python scripts/ucuncu_taraf.py [--site-packages YOL] [--denetle]
  --denetle: dosyayı yazmaz; diskteki liste güncel değilse çıkış 1 (derleme/paket öncesi kapı).
Güncellik CI'da da denetlenir: tests/test_t94a_surum.py (ad + sürüm requirements.txt / package.json ile birebir).
"""
import argparse
import json
import os
import re
import sys
from email.parser import Parser

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CIKTI = os.path.join(KOK, "web", "public", "ucuncu-taraf.json")


def _normal(ad: str) -> str:
    return re.sub(r"[-_.]+", "_", ad).lower()


def gereksinimler(yol: str) -> list:
    """requirements.txt → [(ad, sabit sürüm)]; ek özellik ([standard]) ve yorum atılır."""
    cikti = []
    with open(yol, encoding="utf-8") as f:
        for satir in f:
            s = satir.split("#", 1)[0].strip()
            if not s or s.startswith("-"):
                continue
            m = re.match(r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?\s*(?:==\s*([^\s;]+))?", s)
            if m:
                cikti.append((m.group(1), m.group(2)))
    return cikti


def _metadata_lisans(md) -> str:
    ifade = (md.get("License-Expression") or "").strip()
    if ifade:
        return ifade
    siniflar = [c.split("::")[-1].strip() for c in md.get_all("Classifier") or [] if c.startswith("License ::")]
    siniflar = [c for c in siniflar if c and c != "OSI Approved"]
    if siniflar:
        return " / ".join(dict.fromkeys(siniflar))
    duz = (md.get("License") or "").strip()
    if duz and "\n" not in duz and len(duz) <= 60:
        return duz
    return ""


def _site_metadata(site: str, ad: str):
    hedef = _normal(ad)
    for d in os.listdir(site):
        if d.endswith(".dist-info") and _normal(d[: -len(".dist-info")].rsplit("-", 1)[0]) == hedef:
            with open(os.path.join(site, d, "METADATA"), encoding="utf-8") as f:
                return Parser().parse(f, headersonly=True)
    return None


def _yorumlayici_metadata(ad: str):
    from importlib import metadata
    try:
        return metadata.metadata(ad)
    except metadata.PackageNotFoundError:
        return None


def python_bilesenleri(site) -> list:
    satirlar = []
    for ad, _ in gereksinimler(os.path.join(KOK, "requirements.txt")):
        md = _site_metadata(site, ad) if site else _yorumlayici_metadata(ad)
        if md is None:
            raise SystemExit(f"Python paketi bulunamadı: {ad} ({site or 'çalışan yorumlayıcı'})")
        lisans = _metadata_lisans(md)
        if not lisans:
            raise SystemExit(f"Lisans okunamadı: {ad}")
        satirlar.append({"ad": md.get("Name") or ad, "surum": md.get("Version"), "lisans": lisans, "tur": "python"})
    return satirlar


def web_bilesenleri() -> list:
    web = os.path.join(KOK, "web")
    with open(os.path.join(web, "package.json"), encoding="utf-8") as f:
        bagimlilik = json.load(f).get("dependencies") or {}
    satirlar = []
    for ad in bagimlilik:
        yol = os.path.join(web, "node_modules", *ad.split("/"), "package.json")
        if not os.path.isfile(yol):
            raise SystemExit(f"Web paketi bulunamadı: {ad} (npm ci gerekli)")
        with open(yol, encoding="utf-8") as f:
            pj = json.load(f)
        lisans = pj.get("license")
        if isinstance(lisans, dict):
            lisans = lisans.get("type")
        if not lisans:
            raise SystemExit(f"Lisans okunamadı: {ad}")
        satirlar.append({"ad": ad, "surum": pj.get("version"), "lisans": lisans, "tur": "web"})
    return satirlar


def uret(site) -> list:
    return sorted(python_bilesenleri(site) + web_bilesenleri(), key=lambda x: (x["tur"], x["ad"].lower()))


def metin(liste: list) -> str:
    return json.dumps(liste, ensure_ascii=False, indent=2) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--site-packages")
    ap.add_argument("--denetle", action="store_true")
    a = ap.parse_args(argv)
    site = a.site_packages
    if site is None:
        varsayilan = os.path.join(KOK, "venv", "Lib", "site-packages")
        site = varsayilan if os.path.isdir(varsayilan) else None
    yeni = metin(uret(site))
    if a.denetle:
        eski = open(CIKTI, encoding="utf-8").read() if os.path.isfile(CIKTI) else ""
        if eski != yeni:
            print(f"Güncel değil: {CIKTI} — python scripts/ucuncu_taraf.py ile yeniden üret")
            return 1
        print("Açık kaynak listesi güncel")
        return 0
    with open(CIKTI, "w", encoding="utf-8", newline="\n") as f:
        f.write(yeni)
    print(f"Yazıldı: {CIKTI}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
