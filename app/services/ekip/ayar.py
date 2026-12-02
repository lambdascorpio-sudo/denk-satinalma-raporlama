"""Ekip ayarları (Tur 31-A · Mesaj 21 soruları, KAPI kabulü) — settings deposunda `ekip_ayar` (JSON). Hepsi
değiştirilebilir; okunamayan/bozuk değer varsayılana döner (sessiz 0 yok).
Tur 32-A: "Kişi bazlı veriyi görebilir" artık yetki profilinin `ekip.kisi` anahtarıdır (app/yetki_profili.py). Eski
`kisi_izinli_roller` ayarı YALNIZ göçte okunur (İzleyici profilinin ilk değeri); burada bilinmeyen anahtardır (422) —
iki kaynak olmasın."""
import json
from typing import Any, Dict

ANAHTAR = "ekip_ayar"

VARSAYILAN: Dict[str, Any] = {
    "az_veri_esik": 20,                # kişi n < eşik → az veri: gri, medyana ve sıralama rengine girmez
    "ekip_esik": 5,                    # n ≥ az veri eşiği kişi sayısı < eşik → medyan çizgisi yok
    "portfoy_fark_pct": 50.0,          # ürün grubu dağılımında ekipten toplam fark (yarı yol) ≥ eşik → "Portföy farkı"
    "toplu_onay_adet": 5,              # aynı kişi aynı dakikada ≥ N onay → toplu onay
    "yavas_gun": 7,                    # onay kademesinde bu günden uzun bekleyen tutar
    # bekleyen tutar bu kadar MİLYON TL'yi aşarsa istisna (turuncu). Birim Mn: ham TL eşiği veri uçlarının gövdesine
    # sayı olarak girmez (uyum emsali; firma yetki detektörü büyük sayıyı B tutarı sayar)
    "yavas_tutar_mn_tl": 10.0,
    "mukerrer_gun": 7,                 # aynı talepçi + aynı ürün N gün içinde yeniden → parçalı/mükerrer talep
}
ACIKLAMA = {
    "az_veri_esik": "kişi başına en az kayıt; altı 'az veri' (gri, medyana girmez)",
    "ekip_esik": "medyan çizgisi için en az kişi (n ≥ az veri eşiği olan)",
    "portfoy_fark_pct": "ürün grubu dağılımında ekipten toplam fark (%) — 'Portföy farkı' çipi",
    "toplu_onay_adet": "aynı dakikada en az onay sayısı — 'toplu onay'",
    "yavas_gun": "onay kademesinde 'uzun bekleme' sınırı (gün)",
    "yavas_tutar_mn_tl": "uzun bekleyen tutar istisna sınırı (milyon TL)",
    "mukerrer_gun": "aynı talepçi + aynı ürün için mükerrer talep penceresi (gün)",
}


class AyarHatasi(ValueError):
    pass


def dogrula(girdi: Dict[str, Any]) -> Dict[str, Any]:
    """Kısmi girdi → doğrulanmış değerler. Bilinmeyen anahtar / negatif / tür dışı → AyarHatasi."""
    out: Dict[str, Any] = {}
    for k, v in girdi.items():
        if k not in VARSAYILAN:
            if k == "kisi_izinli_roller":
                raise AyarHatasi("kisi_izinli_roller artık yetki profilinden (Ayarlar › Yetki profilleri › Ekip › "
                                 "Kişi bazlı veriyi görebilir)")
            raise AyarHatasi(f"bilinmeyen ayar: {k}")
        vars_ = VARSAYILAN[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v < 0:
            raise AyarHatasi(f"{k}: negatif olmayan sayı olmalı")
        if isinstance(vars_, int):
            if float(v) != int(v) or (k in ("ekip_esik", "toplu_onay_adet") and v < 1):
                raise AyarHatasi(f"{k}: pozitif tam sayı olmalı")
            out[k] = int(v)
        else:
            if k == "portfoy_fark_pct" and v > 100:
                raise AyarHatasi("portfoy_fark_pct: 0–100")
            out[k] = float(v)
    return out


def oku(conn) -> Dict[str, Any]:
    r = conn.execute("SELECT value FROM settings WHERE key=?", (ANAHTAR,)).fetchone()
    d = dict(VARSAYILAN)
    if r is None or not r[0]:
        return d
    try:
        ham = json.loads(r[0])
    except ValueError:
        return d
    if not isinstance(ham, dict):
        return d
    for k, v in ham.items():
        try:
            d.update(dogrula({k: v}))
        except AyarHatasi:
            continue
    return d


def yaz(conn, girdi: Dict[str, Any]) -> Dict[str, Any]:
    d = oku(conn)
    d.update(dogrula(girdi))
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)", (ANAHTAR, json.dumps(d, ensure_ascii=False)))
    return d

