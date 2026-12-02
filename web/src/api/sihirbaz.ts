/**
 * Tur 20B — /api/import/preview "eşleme sihirbazı" alanları (Tur 20A sunucu verisi, Mesaj 16).
 * /preview uç response_model taşımadığı için bu alanlar schema.d.ts'e girmez; tipler ELLE yazılır.
 * Kaynak: app/routers/import_.py `_sihirbaz_verisi` · `_sutun_karti` · `_carpim_saglamasi` · `_yer_degistirme` · `_kayit_karti`.
 * Sunucu `sihirbaz_hata` döndürdüyse ya da alanlar yoksa (eski sunucu, yapıştır ucu) istemci bu bölümleri GİZLER.
 */

/** tanima.sutunlar[] başına eklenen sütun kimlik kartı (dosyanın TAMAMINDAN). */
export interface SutunKartiVerisi {
  sutun: number
  baslik: string | null
  /** dolu satır yüzdesi (0–100), sunucu vermezse null */
  doluluk: number | null
  /** farklı değer sayısı */
  farkli: number | null
  /** sayısal sütunda (≥%50 sayı) en küçük / en büyük; değilse null */
  min: number | null
  max: number | null
  /** tarihsel sütunda aralık (ISO gün); yer_tutucu: 1900/1975 gibi yer tutucu tarih adedi */
  tarihAraligi: { min: string | null; max: string | null; yerTutucu: number } | null
  /** en sık ≤5 değer (adet ≥2) */
  enSik: { deger: string; adet: number }[]
  /** sabit · tekrarsiz · sirali · tamsayi · negatif · birim_metni · para_birimi · yer_tutucu_tarih · karisik_tur */
  desen: string[]
}

export interface OrnekSatir {
  /** dosyadaki kayıt sırası (1'den) */
  sira: number
  degerler: string[]
  /** yalnız dağıtık: bas | orta | son */
  bolge: 'bas' | 'orta' | 'son' | null
  /** yalnız dağıtık: bu satır hangi sütunun uç değeri (yon: min | max) */
  uc: { sutun: number; yon: string }[]
  /** yalnız ilk: tabloda kalan toplam satırı */
  toplamSatiri: boolean
}

export interface CarpimOrnegi {
  sira: number
  miktar: number | null
  fiyat: number | null
  tutar: number | null
  beklenen: number | null
  fark: number | null
  tutuyor: boolean
}

export interface CarpimSaglamasi {
  durum: 'hesaplandi' | 'yapilamadi'
  neden: string | null
  sutunlar: { miktar: number | null; fiyat: number | null; tutar: number | null }
  tutan: number | null
  toplam: number | null
  atlanan: number | null
  kdvDahil: boolean
  tolerans: string | null
  ornekler: CarpimOrnegi[]
}

export interface YerDegistirme {
  aSutun: number
  bSutun: number
  rol: string
  aAlan: string | null
  bAlan: string | null
  aBaslik: string
  bBaslik: string
  /** yüzde */
  oncekiOran: number
  sonrakiOran: number
  tutan: number | null
  toplam: number | null
  metin: string
}

export interface TarihSupheli {
  sutun: number
  baslik: string | null
  deger: string
  adet: number
  neden: 'yer_tutucu' | 'uzak_gelecek' | string
}

/** T27A — `_kur_saglamasi`: para birimi başına satır/tutar/TL karşılığı + uyarılar (Uygula'yı durdurmaz). */
export interface KurParaBirimi {
  paraBirimi: string
  satir: number
  /** kendi para biriminde tutar toplamı */
  tutar: number | null
  /** programın kuralıyla TL karşılığı (TL olduğu gibi, döviz × satırın geçerli kuru) */
  tlKarsiligi: number | null
  /** kur yok yüzünden TL'ye çevrilemeyen tutar (kendi para biriminde) */
  cevrilemeyenTutar: number | null
  kur: { gecerli: number; min: number | null; medyan: number | null; maks: number | null } | null
}

export interface KurUyarisi {
  tur: string
  satir: number
  metin: string
}

export interface KurSaglamasi {
  durum: 'hesaplandi' | 'yapilamadi'
  neden: string | null
  paraBirimleri: KurParaBirimi[]
  tlKarsiligi: number | null
  cevrilemeyen: { paraBirimi: string; tutar: number | null }[]
  uyarilar: KurUyarisi[]
}

export interface ToplamSaglamasi {
  /** dosyadaki veri satırı */
  dosya: number | null
  /** yazılacak kayıt satırı */
  yazilacak: number | null
  dipToplamSatiri: { sira: number | null; dosyaSatiri: number | null; metin: string; tur: string; genel: boolean; ayiklandi: boolean } | null
  toplamSatiri: number
}

export interface KayitKarti {
  sira: number
  veriTuru: string
  alanlar: { alan: string; etiket: string; sutun: number; baslik: string; ham: string; deger: string | number | null; not: string | null }[]
  serbest: { sutun: number; baslik: string; deger: string }[]
}

/** Önizleme yanıtının sihirbaz bölümü (parse sonrası). */
export interface SihirbazVerisi {
  kartlar: Record<number, SutunKartiVerisi>
  ornekSatirlar: { ilk: OrnekSatir[]; dagitik: OrnekSatir[] }
  saglama: {
    carpim: CarpimSaglamasi | null
    yerDegistirme: YerDegistirme | null
    tarih: { min: string | null; max: string | null; supheli: TarihSupheli[] } | null
    toplam: ToplamSaglamasi | null
    /** T27A: kur ve para birimi sağlaması (eski sunucuda yok → null) */
    kur: KurSaglamasi | null
  }
  kayitKarti: KayitKarti[]
  /** kartın ve çarpımın hesaplandığı önerilen veri türü */
  veriTuru: string | null
}
