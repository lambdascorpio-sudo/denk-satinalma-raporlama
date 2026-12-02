// Tur 62-A EK (KAPI kararı): Denetim kaydı eylem adları tek sözlükte; sözlük arka ucun yazdığı TÜM eylemleri kapsar.
// ARKA_UC_EYLEMLERI sabit dizidir — `tests/test_t62a_denetim_eylemleri.py` app/ altındaki audit_log yazım yerlerini
// toplayıp BU diziyle (işaretler arası) karşılaştırır: arka uca yeni eylem eklenince önce pytest, diziye eklenip etiket
// verilmezse bu test kırmızı olur.
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { BILINMEYEN_EYLEM, denetimSonucu, EYLEM_ADI, eylemAdi, eylemSecenekleri } from '../pages/ayarlar/denetimEylemleri'

// ARKA-UC-EYLEMLERI-BAS
const ARKA_UC_EYLEMLERI = [
  'ayar_degistir',
  'birim_esleme_kaydet',
  'birim_esleme_sil',
  'cikis',
  'disa_aktarma',
  'ekip_ayar',
  'ekip_kisi_birlestir',
  'ekip_kisi_birlestir_geri_al',
  'ekip_kullanici_kodlari',
  'geri_donus',
  'giris',
  'giris_basarisiz',
  'haric_kural_ekle',
  'haric_kural_geri_al',
  'ice_aktarma',
  'kategori_elle_atama',
  'kategori_olustur',
  'kategori_sil',
  'kategori_toplu_atama',
  'kategori_uygula',
  'kategori_yeniden_adlandir',
  'kullanici_durum',
  'kullanici_ekle',
  'kullanici_gorunen_ad',
  'kullanici_onizleme_basla',
  'kullanici_onizleme_bitir',
  'kullanici_profil',
  'kullanici_rol',
  'kullanici_satinalmaci_adlari',
  'kullanici_sifre_sifirla',
  'kullanici_sil',
  'kurulum',
  'liste_kayit_cikar',
  'liste_olustur',
  'liste_sil',
  'liste_yeniden_adlandir',
  'ogrenilen_sil',
  'ornek_veri_sil',
  'ozel_kapsam_profil_yap',
  'profil_duzenle',
  'profil_kopyala',
  'profil_olustur',
  'profil_onizleme_basla',
  'profil_onizleme_bitir',
  'profil_sil',
  'rapor_gonderilenler',
  'rapor_gonderim_goruntu',
  'rapor_haric_ekle',
  'rapor_haric_geri_al',
  'rapor_haric_not',
  'rapor_onun_gozuyle',
  'rapor_paylasim',
  'rapor_simdi_gonder',
  'rapor_zamanlama_degistir',
  'rapor_zamanlama_ekle',
  'rapor_zamanlama_sil',
  'sablon_kaydet',
  'sablon_sil',
  'sifre_degistir',
  'sozluk_kaydet',
  'sozluk_sil',
  'veri_ayri_ac',
  'veri_ayri_tut',
  'veri_birlestir',
  'veri_duzeltme_geri_al',
  'veri_duzeltme_karar',
  'veri_fabrika',
  'veri_geri_al',
  'veri_sifirla',
  'veri_sil',
  'veri_yetim',
  'yapistir',
  'yayin_profili',
  'yedek_elle',
  'yedek_sil',
  'yeniden_esle',
  'yonetici_goster',
  'yonetici_goster_red',
  'zamanlanmis_kosu',
  'zenginlestir',
]
// ARKA-UC-EYLEMLERI-SON

const ayarlar = resolve(dirname(fileURLToPath(import.meta.url)), '../pages/ayarlar')

describe('Denetim eylem sözlüğü (Tur 62-A EK)', () => {
  it('arka ucun yazdığı her eylemin Türkçe etiketi var (eksik eylem = kırmızı)', () => {
    const eksik = ARKA_UC_EYLEMLERI.filter((k) => !Object.prototype.hasOwnProperty.call(EYLEM_ADI, k))
    expect(eksik).toEqual([])
  })

  it('sözlükte arka uçta olmayan (bayat) eylem yok', () => {
    expect(Object.keys(EYLEM_ADI).filter((k) => !ARKA_UC_EYLEMLERI.includes(k))).toEqual([])
  })

  it('etiketler kısa, boş değil, ham kod değil', () => {
    for (const [k, ad] of Object.entries(EYLEM_ADI)) {
      expect(ad.trim().length, k).toBeGreaterThan(0)
      expect(ad.length, k).toBeLessThanOrEqual(32)
      expect(ad, k).not.toContain('_')
    }
  })

  it('bilinmeyen eylem ham kod yerine okunur yedekle görünür', () => {
    expect(eylemAdi('rapor_simdi_gonder')).toBe('Rapor şimdi gönderildi')
    expect(eylemAdi('yeni_bir_eylem')).toBe(`${BILINMEYEN_EYLEM} · yeni_bir_eylem`)
    expect(eylemAdi('')).toBe(BILINMEYEN_EYLEM)
    expect(eylemAdi(null)).toBe(BILINMEYEN_EYLEM)
    expect(eylemAdi('constructor')).toBe(`${BILINMEYEN_EYLEM} · constructor`)   // nesne öntanımlısı etiket sayılmaz
  })

  it('Denetim kaydı tablosu ve Son değişiklikler AYNI sözlüğü kullanır (yerel sözlük yok)', () => {
    for (const ad of ['Sistem.tsx', 'AyarlarAna.tsx']) {
      const kaynak = readFileSync(resolve(ayarlar, ad), 'utf8')
      expect(kaynak, ad).toMatch(/import \{[^}]*\beylemAdi\b[^}]*\} from '\.\/denetimEylemleri'/)
      expect(kaynak, ad).not.toMatch(/const EYLEM_ADI\b/)
    }
  })
})

describe('Tur 62-A4 Ş1: sonucu yazılmamış kayıt "başarısız" değil', () => {
  it('Şimdi gönder sürerken ve yönetim işlemi yarımken "tamamlanmadı"', () => {
    expect(denetimSonucu({ ok: false, detail: { durum: 'suruyor', zamanlama_id: 3 } })).toBe('tamamlanmadi')
    expect(denetimSonucu({ ok: false, detail: '{"asama":"basliyor"}' })).toBe('tamamlanmadi')
  })
  it('gerçek hata ve başarı değişmez', () => {
    expect(denetimSonucu({ ok: false, detail: { durum: 'hata' } })).toBe('basarisiz')
    expect(denetimSonucu({ ok: false, detail: { asama: 'bitti', hata: 'x' } })).toBe('basarisiz')
    expect(denetimSonucu({ ok: false, detail: 'bozuk{' })).toBe('basarisiz')
    expect(denetimSonucu({ ok: true, detail: { durum: 'tamam' } })).toBe('basarili')
  })
})

describe('Tur 62-A4 Ş5: Eylem süzgeci okunur adla', () => {
  it('her sözlük kodu tam bir seçenekte; aynı ad tek seçenek, değer ham kod(lar)', () => {
    const sec = eylemSecenekleri()
    const kodlar = sec.flatMap((x) => x.value.split(','))
    expect([...kodlar].sort()).toEqual(Object.keys(EYLEM_ADI).sort())
    expect(new Set(sec.map((x) => x.label)).size).toBe(sec.length)
    for (const x of sec) for (const k of x.value.split(',')) expect(EYLEM_ADI[k]).toBe(x.label)
    expect(sec.find((x) => x.label === 'Kullanıcı rolü değişti')?.value.split(',').sort()).toEqual(['kullanici_profil', 'kullanici_rol'])
  })
})
