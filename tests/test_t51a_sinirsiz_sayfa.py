"""Tur 51-A (karar: "devamını göstermemek saçmalık") — rapor satır sınırları kalktı, sayfalama TÜM satırlarda gezer.
Hazır rapor: kaynak ucun eski 50 sınırı yok (satır sayısı gerçek toplam, sayfa 2 = 51–100. satırlar, "İlk 50" kesilmesi
yok). Kurulan rapor: varsayılan 1.000 sınırı yok; sayfalı çağrıda sayfa motorda (grupsuz: SQL LIMIT/OFFSET) kesilir.
Toplam / sütun toplamı / KPI sayfadan bağımsız; Excel tüm satırları yazar. Veriler uydurma (1.200 tedarikçi/sipariş)."""
import io
import json
import sqlite3

import openpyxl
import pytest

N = 1200                     # eski sınırların (50 hazır, 1.000 kurulan) ikisinden de büyük


@pytest.fixture
def buyuk(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript("INSERT INTO companies(id, code, name) VALUES (1, 'K1', 'Firma Bir'), (2, 'K2', 'Firma Iki');")
    c.executemany("INSERT INTO suppliers(id, name, supplier_code) VALUES (?, ?, ?)",
                  [(i, f"Ted {i:04d}", f"T{i:04d}") for i in range(1, N + 1)])
    c.executemany("INSERT INTO products(id, code, name) VALUES (?, ?, ?)",
                  [(i, f"U{i:04d}", f"Urun {i:04d}") for i in range(1, N + 1)])
    c.executemany("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
                  "exchange_rate, order_type) VALUES (?, ?, ?, ?, '2025-03-10', 'TRY', 1.0, 'PO001')",
                  [(i, f"S-{i:04d}", 1 + (i % 2), i) for i in range(1, N + 1)])
    # tutarlar birbirinden farklı (sıralama belirli): i × 10
    c.executemany("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
                  "delivery_status) VALUES (?, ?, 1, 'AD', ?, ?, 'OK')", [(i, i, i * 10.0, i * 10.0)
                                                                           for i in range(1, N + 1)])
    c.commit()
    c.close()
    return admin_client


def _run(c, tanim, **kw):
    return c.get("/api/raporlar/calistir", params={"tanim": json.dumps(tanim), **kw})


def _excel_degerleri(icerik: bytes) -> list:
    """Tüm sayfaların hücre değerleri (kurulan rapor Excel'inde Dayanak sayfası önce gelir)."""
    wb = openpyxl.load_workbook(io.BytesIO(icerik))
    return [v for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for v in row if v is not None]


# ── Hazır rapor ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_hazir_toplam_satir_50_ile_kesilmez_sayfa2_gercek(buyuk):
    u = "/api/raporlar/hazir/tedarikci-harcama"
    tum = buyuk.get(u).json()["tablo"]
    assert tum["satir_sayisi"] == N and len(tum["satirlar"]) == N and tum["kesildi"] is False
    s1 = buyuk.get(u, params={"offset": 0, "limit": 50}).json()["tablo"]
    s2 = buyuk.get(u, params={"offset": 50, "limit": 50}).json()["tablo"]
    assert s2["sayfa"] == {"offset": 50, "limit": 50, "satir": N}
    assert s2["satirlar"] == tum["satirlar"][50:100]                 # sayfa 2 = gerçekten 51–100. satırlar
    assert s1["satirlar"] == tum["satirlar"][:50] and s1["satirlar"] != s2["satirlar"]
    assert s2["satir_sayisi"] == N and s2["kesildi"] is False        # "İlk 50 / N" yok
    # ekran ucunun 2. sayfasıyla aynı kayıtlar (kaynağın kendi sırası)
    ekran = buyuk.get("/api/suppliers/", params={"sort_by": "total_spend", "sort_dir": "desc", "page": 2,
                                                 "page_size": 50}).json()["data"]
    assert [x["kayit"] for x in s2["satirlar"]] == [{"tur": "tedarikci", "id": e["id"]} for e in ekran]
    son = buyuk.get(u, params={"offset": N - 10, "limit": 50}).json()["tablo"]
    assert son["satirlar"] == tum["satirlar"][N - 10:]                # son sayfaya da erişilir


def test_hazir_toplamlar_sayfadan_bagimsiz_ve_tum_satirdan(buyuk):
    u = "/api/raporlar/hazir/tedarikci-harcama"
    b1 = buyuk.get(u, params={"offset": 0, "limit": 50}).json()
    b9 = buyuk.get(u, params={"offset": 900, "limit": 100}).json()
    assert b1["tablo"]["sutun_toplami"] == b9["tablo"]["sutun_toplami"]
    assert b1["sayilar"] == b9["sayilar"] and b1["cevap"] == b9["cevap"]
    toplanan = [k for k, v in b1["tablo"]["sutun_toplami"].items() if v["deger"] is not None]
    assert toplanan, "tedarikçi harcamasında toplanır sütun olmalı"
    beklenen = sum(i * 10.0 for i in range(1, N + 1))               # 1.200 satırın tümü (50'nin değil)
    assert any(b1["tablo"]["sutun_toplami"][k]["deger"] == pytest.approx(beklenen) for k in toplanan)


def test_hazir_excel_tum_satirlar(buyuk):
    r = buyuk.get("/api/raporlar/hazir/tedarikci-harcama.xlsx")
    assert r.status_code == 200
    adlar = {v for v in _excel_degerleri(r.content) if isinstance(v, str) and v.startswith("Ted ")}
    assert len(adlar) == N


# ── Kurulan rapor (rapor motoru) ──────────────────────────────────────────────────────────────────────────────────

def test_motor_varsayilan_sinir_yok_sayfa_sql_de(buyuk):
    tanim = {"taban": "kalem", "olculer": ["harcama"]}
    tum = _run(buyuk, tanim).json()
    assert tum["toplam"]["satir"] == N and len(tum["satirlar"]) == N  # 1.000 ile kesilmez
    assert tum["dayanak"]["kesilen_satir"] == 0 and tum["dayanak"]["gosterilen_satir"] == N
    s = _run(buyuk, tanim, offset=1100, limit=50).json()
    assert s["sayfa"] == {"offset": 1100, "limit": 50, "satir": N}  # sayaç gerçek toplam (1.000 değil)
    assert s["satirlar"] == tum["satirlar"][1100:1150]                # 1.000. satırın ötesi de gelir
    s2 = _run(buyuk, tanim, offset=50, limit=50).json()
    assert s2["satirlar"] == tum["satirlar"][50:100]
    for x in (s, s2):
        assert x["toplam"] == tum["toplam"] and x["dayanak"] == tum["dayanak"]   # toplam sayfadan bağımsız
    assert tum["toplam"]["degerler"]["harcama"] == pytest.approx(sum(i * 10.0 for i in range(1, N + 1)))


def test_motor_gruplu_sayfa_tum_satirlarda(buyuk):
    tanim = {"taban": "kalem", "gruplar": ["firma"], "olculer": ["harcama"]}
    tum = _run(buyuk, tanim).json()
    yaprak = [x for x in tum["satirlar"] if x["tur"] != "grup"]
    assert len(yaprak) == N
    s = _run(buyuk, tanim, offset=1150, limit=50).json()
    assert s["sayfa"] == {"offset": 1150, "limit": 50, "satir": N}
    assert [x for x in s["satirlar"] if x["tur"] != "grup"] == yaprak[1150:1200]
    assert s["satirlar"][0]["tur"] == "grup"                         # grup başlığı sayfa başında yeniden
    gruplar = [x for x in tum["satirlar"] if x["tur"] == "grup"]
    assert sum(g["satir"] for g in gruplar) == N                     # ara toplamlar tüm satırlardan
    assert s["toplam"] == tum["toplam"]


def test_motor_bilerek_konan_sinir_uygulanir(buyuk):
    tanim = {"taban": "kalem", "olculer": ["harcama"], "limit": 100}
    s = _run(buyuk, tanim, offset=50, limit=50).json()
    assert s["sayfa"] == {"offset": 50, "limit": 50, "satir": 100}
    assert s["dayanak"]["kesilen_satir"] == N - 100 and s["toplam"]["satir"] == N   # toplamlar yine tümünden
    assert _run(buyuk, tanim, offset=500, limit=50).json()["sayfa"]["offset"] == 50  # sınır ötesi → son sayfa


def test_motor_excel_tum_satirlar(buyuk):
    r = buyuk.get("/api/raporlar/excel", params={"tanim": json.dumps({"taban": "kalem", "olculer": ["harcama"]})})
    assert r.status_code == 200
    siparis = {v for v in _excel_degerleri(r.content) if isinstance(v, str) and v.startswith("S-")}
    assert len(siparis) == N


def test_motor_tablo_filtresi_tavan_isareti_durust(buyuk, monkeypatch):
    from app.services import rapor_motoru as R
    tanim = json.dumps({"taban": "kalem", "olculer": ["harcama"]})
    b = buyuk.get("/api/raporlar/calistir", params=[("tanim", tanim), ("tf", "o_harcama:ge:10000")]).json()
    assert b["dayanak"]["tablo_filtresi"]["tavan_asildi"] is False   # 1.200 satır tavanın altında: tümü süzüldü
    assert b["dayanak"]["tablo_filtresi"]["satir"] == N - 999        # 10.000 … 12.000 (i ≥ 1000)
    monkeypatch.setattr(R, "FILTRE_SATIR_EN_COK", 100)
    b = buyuk.get("/api/raporlar/calistir", params=[("tanim", tanim), ("tf", "o_harcama:ge:0")]).json()
    tf = b["dayanak"]["tablo_filtresi"]
    assert tf["tavan_asildi"] is True and tf["tavan"] == 100 and tf["satir"] == 100   # sessiz kesilme yok: işaretli
