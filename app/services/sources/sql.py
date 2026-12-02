"""SQL bağlayıcısı — YALNIZ ARAYÜZ İSKELETİ (Tur 3). Kod yazılmadı; ERP araştırmasına göre çerçeve.

Kaynak: `docs/YOL-HARITASI.md` → "ERP araştırma sonucu" (2026-09-25).

Kararlar (uygulanırken UYULACAK):
  - SALT-OKUR. Programın ERP'ye yazma yolu YOKTUR. Bağlantı, veritabanında yalnız SELECT yetkili ayrı bir
    kullanıcıyla kurulur; `oku()` yalnız bizim tanımladığımız view/sorgu adını kabul eder, serbest SQL almaz.
  - Veritabanı sırası: MSSQL önce (Logo Tiger/Go 3, Logo Netsis, Mikro v16/v17), PostgreSQL / Oracle sonra
    (Canias iasDB / Oracle kurulumları).
  - Bağlantı bilgisi (sunucu, kullanıcı, şifre) KİMLİK YÜZEYİDİR: şifreli saklanır, yalnız admin görür,
    loglara / yükleme kaydına / hata mesajına YAZILMAZ (`ad` yalnız bağlantının görünen adıdır).
  - Artımlı çekim: her satır için ERP kayıt anahtarı + ERP değişiklik zamanı + firma; "son görülme" tutulur.
    Silinen kayıt hiçbir ERP'de değişiklik tarihiyle görünmez → haftalık anahtar karşılaştırması şart.
  - Çekim mesai dışında ve tercihen raporlama kopyasından.
  - Logo tarih alanları sayı kodludur → dönüşüm bağlayıcıda, importer'a ISO tarih gider.

Arayüz (diğer kaynaklarla aynı):
  SqlKaynak(baglanti_adi, surucu='mssql').oku({"gorunum": "<izinli view adı>", "degisen_sonra": iso_zaman})
      -> (basliklar, satirlar)
"""
from typing import Any, Dict, List

from app.services.sources.base import Kaynak

DESTEKLENECEK_SURUCULER = ("mssql", "postgresql", "oracle")


class SqlKaynak(Kaynak):
    tur = "sql"

    def __init__(self, baglanti_adi: str, surucu: str = "mssql"):
        self.ad = baglanti_adi
        self.surucu = surucu

    def gorunumler(self) -> List[str]:
        """İzinli view/sorgu adları (salt-okur kullanıcının görebildikleri)."""
        raise NotImplementedError("SQL bağlayıcısı henüz yazılmadı (son aşama: ERP bağlayıcıları)")

    def _ham(self, parametreler: Dict[str, Any]) -> List[List[Any]]:
        raise NotImplementedError("SQL bağlayıcısı henüz yazılmadı (son aşama: ERP bağlayıcıları)")
