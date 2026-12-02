"""
Kaynak soyutlaması — YOL-HARITASI "Entegrasyon temeli" / Temel ilke 3 (kaynaktan bağımsız veri hattı).

Her veri kaynağı aynı arayüzü verir:
    kaynak.oku(parametreler) -> (basliklar: list[str], satirlar: iterator[list])
    kaynak.tur   — 'excel' | 'csv' | 'pano' | 'sql'   (yükleme kaydına düşer)
    kaynak.ad    — dosya adı / 'pano' / bağlantı adı

İçe aktarma motoru (`app.services.importer.apply_mapping`) dosya yolunu DEĞİL kaynak nesnesini alır;
eşleme, kalite raporu, yedek ve kategori adımı her kaynakta aynen çalışır.
"""
from app.services.sources.base import Kaynak, KaynakHatasi, Okuma
from app.services.sources.excel import ExcelKaynak
from app.services.sources.pano import PanoKaynak
from app.services.sources.sql import SqlKaynak

__all__ = ["Kaynak", "KaynakHatasi", "Okuma", "ExcelKaynak", "PanoKaynak", "SqlKaynak"]
