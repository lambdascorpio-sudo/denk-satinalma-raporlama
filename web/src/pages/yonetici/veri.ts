/**
 * Tur 37-J (Mesaj 26) — Yönetici Göstergeleri yanıt okuyucuları. Sözleşme: docs/YETKI-API.md › Yönetici Göstergeleri
 * (`app/routers/yonetici.py`). Şemada gövde tipi yok (FastAPI dict): alan yoksa null — UYDURULMAZ, 0 yazılmaz.
 */
import { arr, num, obj, str, type Obj } from "../yonetim/istek";

export type Durum = "hesaplandi" | "veri_yok" | "kilitli";

export interface Basis {
  kural: string | null;
  raw: Obj;
}

const durumOf = (x: unknown): Durum =>
  x === "hesaplandi" || x === "kilitli" ? x : "veri_yok";
const basisOf = (x: unknown): Basis => {
  const o = obj(x) ?? {};
  return { kural: str(o.kural) ?? str(o.text), raw: o };
};

/** Kişi bağlantısı (Tur 37-L): ad her zaman; `kisiId` yalnız ekip.kisi izni varsa (yoksa bağlantı verilmez). */
export interface KisiBag {
  ad: string;
  kisiId: string | null;
  rol: string | null;
}
const kisiBag = (ad: unknown, kisiId: unknown, rol: unknown): KisiBag | null => {
  const a = str(ad);
  return a ? { ad: a, kisiId: str(kisiId), rol: str(rol) } : null;
};

/** Önceki yıla fark (Tur 37-L): yıl seçili değilse / önceki yıl verisi yoksa null. Artış = kötüleşme. */
export interface Fark {
  oncekiYil: number;
  onceki: number | null;
  deger: number | null;
  yon: "kotulesti" | "iyilesti" | "ayni" | null;
}
const farkOf = (o: Obj): Fark | null => {
  const oy = obj(o.onceki_yil);
  const y = num(oy?.year);
  if (!oy || y === null) return null;
  const f = obj(o.fark);
  const yon = str(f?.yon);
  return {
    oncekiYil: y,
    onceki: num(oy.deger),
    deger: num(f?.deger),
    yon: yon === "kotulesti" || yon === "iyilesti" || yon === "ayni" ? yon : null,
  };
};
/** 12 ay eğilim: null = o ay kapsamda sipariş yok (veri yok), 0 = gerçek sıfır. */
const egilimOf = (x: unknown): { ay: string; deger: number | null }[] =>
  arr(x).flatMap((a) => {
    const v = obj(a);
    return v && str(v.ay) ? [{ ay: str(v.ay)!, deger: num(v.deger) }] : [];
  });

export interface SiparisSatiri {
  orderId: number;
  orderNo: string | null;
  tarih: string | null;
  tutar: number | null;
  zaman: string | null;
  alici: KisiBag | null;
}
const siparisler = (x: unknown): SiparisSatiri[] =>
  arr(x).flatMap((r) => {
    const o = obj(r);
    const id = num(o?.order_id);
    return o && id !== null
      ? [
          {
            orderId: id,
            orderNo: str(o.order_no),
            tarih: str(o.tarih),
            tutar: num(o.tutar_try),
            zaman: str(o.zaman),
            alici: kisiBag(o.alici, o.alici_kisi_id, "satinalmaci"),
          },
        ]
      : [];
  });

// ── 1. Birleştirme fırsatı ───────────────────────────────────────────────────────────────────────────────────────
export interface FirsatSatiri {
  key: string;
  companyId: number | null;
  companyName: string | null;
  supplierId: number | null;
  supplierName: string | null;
  baslangic: string | null;
  bitis: string | null;
  siparis: number | null;
  toplam: number | null;
  kurYok: number | null;
  siparisler: SiparisSatiri[];
  alicilar: KisiBag[];
}
export interface Birlestirme {
  durum: Durum;
  neden: string | null;
  pencereGun: number | null;
  ayar: string | null;
  grup: number | null;
  siparis: number | null;
  toplam: number | null;
  rows: FirsatSatiri[];
  aylik: { ay: string; deger: number | null }[];
  egilim12: { ay: string; deger: number | null }[];
  fark: Fark | null;
  basis: Basis;
}
export function parseBirlestirme(raw: unknown): Birlestirme | null {
  const o = obj(raw);
  if (!o) return null;
  return {
    durum: durumOf(o.status),
    neden: str(o.reason),
    pencereGun: num(o.pencere_gun),
    ayar: str(o.ayar),
    grup: num(o.grup),
    siparis: num(o.siparis),
    toplam: num(o.toplam_try),
    rows: arr(o.rows).flatMap((r, i) => {
      const x = obj(r);
      if (!x) return [];
      return [
        {
          key: `${num(x.company_id) ?? ""}-${num(x.supplier_id) ?? ""}-${str(x.baslangic) ?? i}`,
          companyId: num(x.company_id),
          companyName: str(x.company_name),
          supplierId: num(x.supplier_id),
          supplierName: str(x.supplier_name),
          baslangic: str(x.baslangic),
          bitis: str(x.bitis),
          siparis: num(x.siparis),
          toplam: num(x.toplam_try),
          kurYok: num(x.kur_yok_siparis),
          siparisler: siparisler(x.siparisler),
          alicilar: arr(x.alicilar).flatMap((a) => {
            const v = obj(a);
            const k = v ? kisiBag(v.ad, v.kisi_id, v.kisi_rol) : null;
            return k ? [k] : [];
          }),
        },
      ];
    }),
    aylik: arr(o.aylik).flatMap((a) => {
      const x = obj(a);
      return x && str(x.ay) ? [{ ay: str(x.ay)!, deger: num(x.grup) }] : [];
    }),
    egilim12: egilimOf(o.egilim_12ay),
    fark: farkOf(o),
    basis: basisOf(o.basis),
  };
}

// ── 2. Kural dışı harcama ────────────────────────────────────────────────────────────────────────────────────────
export type KuralDisiTur = "teklifsiz" | "onaysiz" | "ikisi_yok" | "karma";
export interface KuralDisiSatiri {
  orderId: number;
  orderNo: string | null;
  tarih: string | null;
  tutar: number | null;
  companyName: string | null;
  supplierId: number | null;
  supplierName: string | null;
  tur: KuralDisiTur | null;
  alici: KisiBag | null;
  /** Tur 77: kural dışı kalemler tesis başına; kapı kapalıyken boş */
  tesisKirilimi: Record<string, unknown>[];
}
export interface Parca {
  tutar: number | null;
  kalem: number | null;
}
export interface KuralDisi {
  durum: Durum;
  neden: string | null;
  sutun: string | null;
  teklifsiz: Parca | null;
  onaysiz: Parca | null;
  ikisiYok: Parca | null;
  /** olası teklif (yalnız pencere eşleşmesi; ne teklifli ne teklifsiz) — kural dışına GİRMEZ, ayrı gösterilir */
  olasi: Parca | null;
  toplam: (Parca & { siparis: number | null }) | null;
  payPct: number | null;
  rows: KuralDisiSatiri[];
  aylik: { ay: string; deger: number | null }[];
  egilim12: { ay: string; deger: number | null }[];
  fark: Fark | null;
  basis: Basis;
}
const parca = (x: unknown): Parca | null => {
  const o = obj(x);
  return o ? { tutar: num(o.tutar_try), kalem: num(o.kalem) } : null;
};
const TURLER: readonly KuralDisiTur[] = [
  "teklifsiz",
  "onaysiz",
  "ikisi_yok",
  "karma",
];
export function parseKuralDisi(raw: unknown): KuralDisi | null {
  const o = obj(raw);
  if (!o) return null;
  const t = obj(o.toplam);
  return {
    durum: durumOf(o.status),
    neden: str(o.reason),
    sutun: str(o.column),
    teklifsiz: parca(o.teklifsiz),
    onaysiz: parca(o.onaysiz),
    ikisiYok: parca(o.ikisi_yok),
    olasi: parca(o.olasi),
    toplam: t
      ? {
          tutar: num(t.tutar_try),
          kalem: num(t.kalem),
          siparis: num(t.siparis),
        }
      : null,
    payPct: num(o.pay_pct),
    rows: arr(o.rows).flatMap((r) => {
      const x = obj(r);
      const id = num(x?.order_id);
      if (!x || id === null) return [];
      const tur = str(x.tur);
      return [
        {
          orderId: id,
          orderNo: str(x.order_no),
          tarih: str(x.tarih),
          tutar: num(x.tutar_try),
          companyName: str(x.company_name),
          supplierId: num(x.supplier_id),
          supplierName: str(x.supplier_name),
          tur: TURLER.includes(tur as KuralDisiTur)
            ? (tur as KuralDisiTur)
            : null,
          alici: kisiBag(x.alici, x.alici_kisi_id, "satinalmaci"),
          tesisKirilimi: Array.isArray(x.tesis_kirilimi)
            ? (x.tesis_kirilimi as Record<string, unknown>[])
            : [],
        },
      ];
    }),
    aylik: arr(o.aylik).flatMap((a) => {
      const x = obj(a);
      return x && str(x.ay)
        ? [{ ay: str(x.ay)!, deger: num(x.tutar_try) }]
        : [];
    }),
    egilim12: egilimOf(o.egilim_12ay),
    fark: farkOf(o),
    basis: basisOf(o.basis),
  };
}

// ── 3. Seri onay ─────────────────────────────────────────────────────────────────────────────────────────────────
export interface SeriSatiri {
  key: string;
  onaylayan: string | null;
  onaylayanKisi: KisiBag | null;
  companyName: string | null;
  baslangic: string | null;
  bitis: string | null;
  onay: number | null;
  toplam: number | null;
  siparisler: SiparisSatiri[];
}
export interface SeriOnay {
  durum: Durum;
  neden: string | null;
  sutun: string | null;
  dakika: number | null;
  minOnay: number | null;
  ayar: { dakika: string | null; minOnay: string | null };
  seri: number | null;
  onay: number | null;
  onaylayan: number | null;
  siparis: number | null;
  toplam: number | null;
  rows: SeriSatiri[];
  aylik: { ay: string; deger: number | null }[];
  egilim12: { ay: string; deger: number | null }[];
  fark: Fark | null;
  basis: Basis;
}
export function parseSeriOnay(raw: unknown): SeriOnay | null {
  const o = obj(raw);
  if (!o) return null;
  const ayar = obj(o.ayar);
  return {
    durum: durumOf(o.status),
    neden: str(o.reason),
    sutun: str(o.column),
    dakika: num(o.dakika),
    minOnay: num(o.min_onay),
    ayar: { dakika: str(ayar?.dakika), minOnay: str(ayar?.min_onay) },
    seri: num(o.seri),
    onay: num(o.onay),
    onaylayan: num(o.onaylayan),
    siparis: num(o.siparis),
    toplam: num(o.toplam_try),
    rows: arr(o.rows).flatMap((r, i) => {
      const x = obj(r);
      if (!x) return [];
      return [
        {
          key: `${str(x.onaylayan) ?? ""}-${num(x.company_id) ?? ""}-${str(x.baslangic) ?? i}`,
          onaylayan: str(x.onaylayan),
          onaylayanKisi: kisiBag(x.onaylayan, x.onaylayan_kisi_id, x.kisi_rol),
          companyName: str(x.company_name),
          baslangic: str(x.baslangic),
          bitis: str(x.bitis),
          onay: num(x.onay),
          toplam: num(x.toplam_try),
          siparisler: siparisler(x.siparisler),
        },
      ];
    }),
    aylik: arr(o.aylik).flatMap((a) => {
      const x = obj(a);
      return x && str(x.ay) ? [{ ay: str(x.ay)!, deger: num(x.seri) }] : [];
    }),
    egilim12: egilimOf(o.egilim_12ay),
    fark: farkOf(o),
    basis: basisOf(o.basis),
  };
}

// ── Seçici listeleri ─────────────────────────────────────────────────────────────────────────────────────────────
export interface Secenekler {
  tedarikciler: { id: number; ad: string | null; tutar: number | null }[];
  kategoriler: { id: number; ad: string | null; ustId: number | null }[];
}
export function parseSecenekler(raw: unknown): Secenekler | null {
  const o = obj(raw);
  if (!o) return null;
  return {
    tedarikciler: arr(o.tedarikciler).flatMap((r) => {
      const x = obj(r);
      const id = num(x?.id);
      return x && id !== null
        ? [{ id, ad: str(x.ad), tutar: num(x.tutar_try) }]
        : [];
    }),
    kategoriler: arr(o.kategoriler).flatMap((r) => {
      const x = obj(r);
      const id = num(x?.id);
      return x && id !== null
        ? [{ id, ad: str(x.ad), ustId: num(x.ust_id) }]
        : [];
    }),
  };
}

// ── Son bakılanlar (pazarlık seçici) — bu tarayıcıda, yalnız kimlik (ad sunucudan) ──────────────────────────────────
const SON_ANAHTAR = "denk-yonetici-son-tedarikci";
export function sonBakilanlar(): number[] {
  try {
    const v: unknown = JSON.parse(localStorage.getItem(SON_ANAHTAR) ?? "[]");
    return Array.isArray(v)
      ? v
          .filter(
            (x): x is number =>
              typeof x === "number" && Number.isInteger(x) && x > 0,
          )
          .slice(0, 5)
      : [];
  } catch {
    return [];
  }
}
export function sonBakilanaEkle(id: number) {
  try {
    localStorage.setItem(
      SON_ANAHTAR,
      JSON.stringify(
        [id, ...sonBakilanlar().filter((x) => x !== id)].slice(0, 5),
      ),
    );
  } catch {
    /* depolama kapalı: liste tutulmaz */
  }
}

/** "2024-11-25" → ISO hafta numarası (Pazartesi başlangıçlı). */
export function haftaNo(iso: string | null): number | null {
  if (!iso) return null;
  const d = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return null;
  const gun = (d.getUTCDay() + 6) % 7;
  d.setUTCDate(d.getUTCDate() - gun + 3);
  const ilk = new Date(Date.UTC(d.getUTCFullYear(), 0, 4));
  return (
    1 +
    Math.round(
      ((d.getTime() - ilk.getTime()) / 86400000 -
        3 +
        ((ilk.getUTCDay() + 6) % 7)) /
        7,
    )
  );
}

/** "2024-12-18 17:42" − "2024-12-18 17:40" → dakika (dakika çözünürlüğü; sunucu saniyeyi yok sayar). */
export function dakikaFarki(a: string | null, b: string | null): number | null {
  if (!a || !b) return null;
  const x = Date.parse(a.replace(" ", "T"));
  const y = Date.parse(b.replace(" ", "T"));
  return Number.isNaN(x) || Number.isNaN(y)
    ? null
    : Math.round((y - x) / 60000);
}
