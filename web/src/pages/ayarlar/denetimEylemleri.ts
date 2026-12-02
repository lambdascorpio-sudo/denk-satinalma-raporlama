/**
 * Denetim kaydı eylem adları — TEK sözlük (Tur 62-A EK, KAPI kararı). Ayarlar › Sistem › Denetim kaydı tablosu ve
 * Ayarlar ana sayfası › Son değişiklikler aynı kaynağı okur. İş alanı sözlüğüdür (satınalma kelimeleri içerir) →
 * `web/src/ui/` altında DEĞİL.
 *
 * Kapsam: arka ucun audit_log'a yazdığı TÜM eylemler (liste `src/test/t62a-denetim-eylemleri.test.ts` içinde sabit;
 * `tests/test_t62a_denetim_eylemleri.py` app/ altındaki yazım yerlerini toplayıp o listeyle karşılaştırır — yeni eylem
 * eklenince iki test de kırmızı olur). Sözlükte olmayan eylem ham kodla değil okunur yedekle görünür.
 */
export const EYLEM_ADI: Readonly<Record<string, string>> = {
  // Oturum ve hesap
  giris: 'Giriş yapıldı',
  giris_basarisiz: 'Giriş başarısız',
  cikis: 'Çıkış yapıldı',
  sifre_degistir: 'Şifre değiştirildi',
  disa_aktarma: 'Dışa aktarıldı',
  kurulum: 'İlk kurulum yapıldı',
  // Kullanıcılar ve roller
  kullanici_ekle: 'Kullanıcı eklendi',
  kullanici_sil: 'Kullanıcı silindi',
  kullanici_rol: 'Kullanıcı rolü değişti',
  kullanici_profil: 'Kullanıcı rolü değişti',
  kullanici_durum: 'Kullanıcı durumu değişti',
  kullanici_gorunen_ad: 'Görünen ad değişti',
  kullanici_satinalmaci_adlari: 'Satınalmacı adları değişti',
  kullanici_sifre_sifirla: 'Şifre sıfırlandı',
  kullanici_onizleme_basla: 'Kişi önizlemesi başladı',
  kullanici_onizleme_bitir: 'Kişi önizlemesi bitti',
  profil_olustur: 'Rol eklendi',
  profil_duzenle: 'Rol düzenlendi',
  profil_kopyala: 'Rol kopyalandı',
  profil_sil: 'Rol silindi',
  profil_onizleme_basla: 'Rol önizlemesi başladı',
  profil_onizleme_bitir: 'Rol önizlemesi bitti',
  ozel_kapsam_profil_yap: 'Özel kapsam role çevrildi',
  // Kurallar ve ayarlar
  ayar_degistir: 'Kural değişti',
  ekip_ayar: 'Ekip kuralı değişti',
  ekip_kisi_birlestir: 'Ekip kişileri birleştirildi',
  ekip_kisi_birlestir_geri_al: 'Kişi birleştirmesi geri alındı',
  ekip_kullanici_kodlari: 'Kullanıcı kodları değişti',
  yayin_profili: 'Yayın profili değişti',
  sozluk_kaydet: 'Kod adı kaydedildi',
  sozluk_sil: 'Kod adı silindi',
  birim_esleme_kaydet: 'Birim eşlemesi kaydedildi',
  birim_esleme_sil: 'Birim eşlemesi silindi',
  sablon_kaydet: 'Şablon kaydedildi',
  sablon_sil: 'Şablon silindi',
  ogrenilen_sil: 'Öğrenilen başlık silindi',
  // Kategoriler
  kategori_olustur: 'Kategori eklendi',
  kategori_sil: 'Kategori silindi',
  kategori_yeniden_adlandir: 'Kategori adı değişti',
  kategori_elle_atama: 'Kategori elle atandı',
  kategori_toplu_atama: 'Kategori toplu atandı',
  kategori_uygula: 'Kategori kuralları uygulandı',
  // İçeri aktarma ve veri
  ice_aktarma: 'İçeri aktarıldı',
  yapistir: 'Panodan yapıştırıldı',
  yeniden_esle: 'Yükleme yeniden eşlendi',
  zenginlestir: 'Veri zenginleştirildi',
  veri_geri_al: 'Yükleme geri alındı',
  veri_sil: 'Yükleme silindi',
  veri_sifirla: 'Veri sıfırlandı',
  veri_fabrika: 'Fabrika ayarına dönüldü',
  ornek_veri_sil: 'Örnek veri silindi',
  veri_yetim: 'Sahipsiz kayıtlar temizlendi',
  veri_birlestir: 'Kayıtlar birleştirildi',
  veri_ayri_tut: 'Kayıtlar ayrı tutuldu',
  veri_ayri_ac: 'Ayrı tutma kaldırıldı',
  veri_duzeltme_karar: 'Veri düzeltmesi kaydedildi',
  veri_duzeltme_geri_al: 'Veri düzeltmesi geri alındı',
  // Yedekler
  yedek_elle: 'Elle yedek alındı',
  yedek_sil: 'Yedek silindi',
  geri_donus: 'Yedeğe geri dönüldü',
  // Listeler
  liste_olustur: 'Liste oluşturuldu',
  liste_sil: 'Liste silindi',
  liste_yeniden_adlandir: 'Liste adı değişti',
  liste_kayit_cikar: 'Listeden kayıt çıkarıldı',
  // Raporlar
  rapor_paylasim: 'Rapor paylaşımı değişti',
  rapor_onun_gozuyle: 'Alıcı gözüyle bakıldı',
  rapor_zamanlama_ekle: 'Zamanlama kuruldu',
  rapor_zamanlama_degistir: 'Zamanlama değişti',
  rapor_zamanlama_sil: 'Zamanlama silindi',
  rapor_simdi_gonder: 'Rapor şimdi gönderildi',
  zamanlanmis_kosu: 'Zamanlanmış rapor gönderildi',
  rapor_gonderilenler: 'Kişinin gönderimlerine bakıldı',
  rapor_gonderim_goruntu: 'Gönderim görüntüsü açıldı',
  // Rapordan satır çıkarma (Tur 63-F, Mesaj 41) — veri değişmez, yalnız hesap
  rapor_haric_ekle: 'Rapordan satır çıkarıldı',
  rapor_haric_geri_al: 'Çıkarılan satır geri alındı',
  rapor_haric_not: 'Çıkarma notu değişti',
  haric_kural_ekle: 'Hariç tutma kuralı eklendi',
  haric_kural_geri_al: 'Hariç tutma kuralı geri alındı',
  // Yönetici ekranı
  yonetici_goster: 'Yönetici ekranı açıldı',
  yonetici_goster_red: 'Yönetici ekranı reddedildi',
}

/** Sözlükte olmayan (yeni ya da eski sürümden kalan) eylem: ham kod yerine okunur yedek. */
export const BILINMEYEN_EYLEM = 'Diğer işlem'

export function eylemAdi(kod: string | null | undefined): string {
  const k = (kod ?? '').trim()
  if (!k) return BILINMEYEN_EYLEM
  const ad = Object.prototype.hasOwnProperty.call(EYLEM_ADI, k) ? EYLEM_ADI[k] : undefined
  return ad ?? `${BILINMEYEN_EYLEM} · ${k}`
}

/** Tur 62-A4 (DOGRULAMA-62A Ş5): Eylem süzgeci okunur adla seçilir; aynı adı taşıyan kodlar tek seçenekte birleşir
 * (sunucu virgüllü listeyi `action IN (…)` olarak süzer). Seçenek değeri ham kod(lar)dır. */
export function eylemSecenekleri(): { value: string; label: string }[] {
  const grup = new Map<string, string[]>()
  for (const [kod, ad] of Object.entries(EYLEM_ADI)) grup.set(ad, [...(grup.get(ad) ?? []), kod])
  return [...grup.entries()]
    .sort(([a], [b]) => a.localeCompare(b, 'tr'))
    .map(([ad, kodlar]) => ({ value: kodlar.join(','), label: ad }))
}

/** Tur 62-A4 (DOGRULAMA-62A Ş1): denetim satırının sonucu. Kayıt işlemden ÖNCE açılıp sonra kapatılan eylemlerde
 * (yonetim_denetimi `asama: basliyor`, Şimdi gönder `durum: suruyor`) sonuç henüz yazılmamışsa satır "başarısız" değil
 * "tamamlanmadı"dır (işlem sürüyor ya da yarım kaldı — ikisi ayırt edilemez, ikisini de söyler). */
export type DenetimSonucu = 'basarili' | 'basarisiz' | 'tamamlanmadi'

/** Tur 62-A5: sunucu her satıra kendi sonucunu yazar (`sonuc`, settings_.denetim_sonuc_sql — "Sonuç" süzgeciyle AYNI
 * ifade). Ekran onu gösterir; yalnız alan yoksa (eski sunucu) aşağıdaki aynı kural yerelde uygulanır. */
export function denetimSonucu(ham: { ok?: unknown; detail?: unknown; sonuc?: unknown }): DenetimSonucu {
  if (typeof ham.sonuc === 'string' && Object.prototype.hasOwnProperty.call(DENETIM_SONUC_ADI, ham.sonuc))
    return ham.sonuc as DenetimSonucu
  if (ham.ok !== false) return 'basarili'
  let d: unknown = ham.detail
  if (typeof d === 'string') {
    try {
      d = JSON.parse(d)
    } catch {
      d = null
    }
  }
  const o = d && typeof d === 'object' ? (d as Record<string, unknown>) : {}
  return o.asama === 'basliyor' || o.durum === 'suruyor' ? 'tamamlanmadi' : 'basarisiz'
}

export const DENETIM_SONUC_ADI: Readonly<Record<DenetimSonucu, string>> = {
  basarili: 'başarılı',
  basarisiz: 'başarısız',
  tamamlanmadi: 'tamamlanmadı',
}

/** Tur 62-A5: "Sonuç" süzgecinin seçenekleri — değer sunucunun `sonuc` parametresi (tamamlanmadı ayrı seçenek;
 * "başarısız" yalnız gerçekten başarısızı getirir). */
export const DENETIM_SONUC_SECENEKLERI: { value: '' | DenetimSonucu; label: string }[] = [
  { value: '', label: 'tümü' },
  ...(Object.keys(DENETIM_SONUC_ADI) as DenetimSonucu[]).map((k) => ({ value: k, label: DENETIM_SONUC_ADI[k] })),
]

/** Tur 62-A5 (RAPOR-62A4 kapsam dışı #3): Eylem sütununun tablo süzgeci etiketleri — ortak bileşenin genel
 * `etiketler` girdisine (değer → görünen ad) verilir. Süzgeç yine ham kodla çalışır. */
export const EYLEM_ETIKETLERI: Readonly<Record<string, string>> = EYLEM_ADI

type DegerYukle = (sutun: string, ara: string, digerTf: string[], signal: AbortSignal) => Promise<unknown>

/** Eylem sütununun değer listesi okunur adla: her değere `ad` (sözlükte olmayana okunur yedek) eklenir; arama hem ada
 * hem ham koda bakar (sunucu yalnız ham kodda arar → liste aramasız istenir, süzme burada). Diğer sütunlar aynen. */
export function eylemDegerYukleyici(temel: DegerYukle, katla: (v: unknown) => string): DegerYukle {
  return (sutun, ara, digerTf, signal) => {
    if (sutun !== 'action') return temel(sutun, ara, digerTf, signal)
    return temel(sutun, '', digerTf, signal).then((raw) => {
      const o = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : null
      if (!o || !Array.isArray(o.degerler)) return raw
      const ka = ara ? katla(ara) : ''
      const degerler = (o.degerler as unknown[])
        .filter((d): d is Record<string, unknown> => !!d && typeof d === 'object' && typeof (d as Record<string, unknown>).deger === 'string')
        .map((d) => ({ ...d, deger: d.deger as string, ad: eylemAdi(d.deger as string) }))
        .filter((d) => !ka || katla(d.ad).includes(ka) || katla(d.deger).includes(ka))
      return ka ? { ...o, degerler, toplam_farkli: degerler.length } : { ...o, degerler }
    })
  }
}

/** Tur 62-A8: "Sonuç" sütununun ESKİ değerleri (sütun evet/hayır iken ham ok bayrağı) → yeni sonuç kodları. Sunucudaki
 * `app/services/tablo_filtre.py` DENETIM_SONUCU_ESKI ile AYNI eşleme (src/test/t62a5-denetim-sonuc.test.tsx iki
 * tabloyu karşılaştırır): 1 = başarılı, 0 = başarısız + tamamlanmadı (ham ok=0'ın birebir anlamı). */
export const DENETIM_SONUC_ESKI: Readonly<Record<string, readonly DenetimSonucu[]>> = {
  '1': ['basarili'],
  '0': ['basarisiz', 'tamamlanmadi'],
}

const DEGER_DENETIMLI = ['in', 'nin', 'esit', 'esit_degil']

/** Tur 62-A9: evet/hayır döneminde elle yazılabilen biçimler (sunucu tablo_filtre.ESKI_EVET / ESKI_HAYIR ile AYNI;
 * vitest karşılaştırır): sayı ≠ 0 ya da evet/e/true/var → '1', sayı 0 ya da hayır/h/false/yok → '0'. Başkası aynen. */
export const ESKI_EVET: readonly string[] = ['evet', 'e', 'true', 'var']
export const ESKI_HAYIR: readonly string[] = ['hayir', 'h', 'false', 'yok']

function eskiEvetHayir(k: string): string {
  if (!k) return k
  const n = Number(k)
  if (Number.isFinite(n)) return n ? '1' : '0'
  const kat = k.toLocaleLowerCase('tr').replace(/ı/g, 'i')
  return ESKI_EVET.includes(kat) ? '1' : ESKI_HAYIR.includes(kat) ? '0' : k
}

/** Eski adres tf'si (`ok:in:0`) → yeni biçim (`ok:in:basarisiz|tamamlanmadi`); sunucunun eski_tf_cevir kuralı: tek değerli
 * esit/esit_degil çoklu değere açılırsa in/nin. Eski değer taşımayan tf AYNEN döner. */
export function eskiSonucTf(tf: string): string {
  const m = /^ok:([a-z_]+):(.*)$/s.exec(tf)
  if (!m || !DEGER_DENETIMLI.includes(m[1]!)) return tf
  let op = m[1]!
  const yeni: string[] = []
  let degisti = false
  for (const v of m[2]!.split('|')) {
    const k = eskiEvetHayir(v.trim())
    const karsilik = Object.prototype.hasOwnProperty.call(DENETIM_SONUC_ESKI, k) ? DENETIM_SONUC_ESKI[k]! : null
    if (karsilik) degisti = true
    for (const x of karsilik ?? [v]) if (!yeni.includes(x)) yeni.push(x)
  }
  if (!degisti) return tf
  if (yeni.length > 1 && (op === 'esit' || op === 'esit_degil')) op = op === 'esit' ? 'in' : 'nin'
  return `ok:${op}:${yeni.join('|')}`
}
