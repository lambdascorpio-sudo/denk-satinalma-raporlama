/**
 * Denk UI — tüm panoların (Satınalma, yarın Finans/İK/Satış) ortak iskeleti.
 * KURAL: bu klasör iş alanı kelimesi ve iş mantığı içermez (CLAUDE.md "Temel ilkeler" 2).
 * Görsel her karar kilitli tasarımdan: docs/tasarim/donusler/mesaj1 (+ mesaj2 r2).
 */
import './fonts'
import './tokens.css'
import './ui.css'

export { AppShell, ThemeToggle, type NavGroup, type ShellUser } from './AppShell'
export { FilterBar, gizlenecekCipler, notSigar, type FilterBarChip } from './FilterBar'
export { DecisionHeader, LinkedValue, type SentencePart } from './DecisionHeader'
export { KpiTile, kpiDegeri, type KpiCompare } from './KpiTile'
export { KpiStrip, KpiCard, type KpiCardProps, type KpiVisual, type KpiFilter } from './KpiStrip'
export { FindingRow, SentenceView, SentenceInline, SayiVurgulu, sentencePlain } from './FindingRow'
export { TabStripPanel, type TabStripItem } from './TabStrip'
export {
  StatusBadge,
  NoData,
  Skeleton,
  NoticeCard,
  type SkeletonLayout,
  DeltaText,
  TonDeger,
  vurguSinifi,
  VURGU_ISARET,
  type VurguTon,
  type StatusKind,
  type NoticeKind,
  type DeltaTone,
  type DeltaDirection,
} from './StatusBadge'
// Mesaj 37 sütun türü → davranış (tek tanım) ve 6 adımlı genişlik — sayfalar buradan alır
export {
  TUR_DAVRANISI,
  TABLO_TAVAN,
  HUNI_PAYI,
  OK_PAYI,
  HUCRE_PAYI,
  KAYDIRMA_PAYI,
  turAdi,
  turDavranisi,
  tabloHizaSinifi,
  turSinifi,
  kisaAd,
  metinGenisligi,
  idealGenislik,
  sutunGenislikleri,
  useSutunGenislikleri,
  type TurAdi,
  type TurDavranisi,
  type GenislikSutunu,
  type GenislikSonucu,
} from './sutunTurleri'
export { DataTable, turluKolon, FILL_FALLBACK_H, sortRows, minTableWidth, compactColumns, DAR_ESIK, useListeSayfasi, type Column, type SortState, type TabloSayfaBilgisi } from './DataTable'
export { Drawer, DrawerStack, DrawerBackdrop, DrawerDock, TabPanel, type TabItem, type DrawerLayerSpec, type DockItem } from './Drawer'
export { Popover, BasisPopover, BasisPanel, InfoTip, type BasisExplain } from './Popover'
export { Bilgi, BilgiNotu, BilgiToplayiciContext, InfoHint, SAYFA_BILGI_ADI, SayfaBilgiGirisiContext, TekSatirMetin, useBilgiToplayici, type SayfaBilgiGirisi } from './Bilgi'
export { Sparkline, BarTrend, HBar, RefMark, StageChain, type Bar, type ChainStage } from './Charts'
export { TimeScatter, DeltaBars, DistributionStrip, niceTicks, type TimePoint, type TimeStep, type TimeMarker, type TimeOutside, type DeltaBar, type StripValue } from './TimePlots'
export { HucreSecimiKatmani, hucreVerisiKaydet, useHucreVerisi, hucreSeciminiTemizle, seciliTsv, type VeriSaglayici } from './HucreSecimi'
export { SelectionBar, KeyHints, ListFooter, type KeyHint, type LoadMore, type SelectionAction } from './SelectionBar'
// Denk UI 1.5 önerisi (mesaj12): karşılaştırma ızgarası + kapsam şeridi
export { CompareGrid, PatternSwatch, COMPARE_PATTERNS, PATTERN_DASH, type CompareColumn, type CompareCell, type CompareRow, type CompareMark, type ComparePattern } from './CompareGrid'
export { ScopeBanner } from './ScopeBanner'
export { FlowMap, type FlowNode, type FlowLink, type FlowMarker } from './FlowMap'
export { Button, dugmeSinifi, Chip, Kbd, Segmented, Card, PanoSatir, useDengesizSatir, DENGE_ESIK, Num, Input, Metric, LinkButton, EntityLink, type SegmentOption } from './Controls'
// Tur 36-A — çekmece iskeleti parçaları (Mesaj 25): Varlık bağlantısı (EntityLink) · Üst şerit · Bölüm başlığı · Toplamlı liste · sekme çubuğu
export { MetricStrip, stripColumns, type StripItem } from './MetricStrip'
export { SectionHead, SourceLine, SekmeDizini, type SekmeDiziniOgesi } from './SectionHead'
export { TotalList, ONIZLEME_SATIR, SAYFA_SATIR } from './TotalList'
export { splitTabs, tabWidthEstimate, type OverflowTabItem } from './OverflowTabs'
export { Icon, type IconName } from './Icon'
export { LedgerSection, type LedgerItem } from './Ledger'
export { useTheme, applyTheme, initialTheme, THEME_KEY, type Theme } from './theme'
export * from './format'
export { metniKopyala, KOPYALANAMADI } from './panoya'
export { useMedia, useBaskiKipi, baskiBilgisiCss, useElementWidth, useSigarsaYapis, MQ_PHONE, MQ_TABLET_DOWN, MQ_NAV_BOTTOM } from './useMedia'
export { useSutunGenislik, useSutunSirasi, siraTasi, genislikOku, siraOku } from './useSutunGenislik'
export { LockedPanel, CoverageMeter, type LockSource, type LockSize } from './Coverage'
export {
  ParetoCurve,
  Matrix,
  StackBar,
  StackRows,
  Swatch,
  SeriesLegend,
  seriesTable,
  pickSeries,
  seriesByRank,
  SERIES_MAX,
  LineChart,
  HeatGrid,
  HeatLegend,
  heatStep,
  DotStrip,
  ToneLegend,
  type MatrixPoint,
  type StackSegment,
  type SeriesTone,
  type LineSeries,
  type HeatRow,
  type HeatStep,
  type DotPoint,
} from './Plots'
// Denk UI 1.1 — telefon/tablet (mesaj4): alt başparmak çubuğu, bağlantı şeridi, tam ekran sayfa
import './mobil.css'
export { ThumbBar, SheetGroup } from './ThumbBar'
export { ConnectionStrip, TopStrip, type ConnectionKind, type TopStripTone } from './ConnectionStrip'
export { PhonePage, TouchRow } from './PhonePage'
import './forms.css'
export { TarihAlani, isoToGag, gagToIso, tarihMaskesi } from './TarihAlani'
export { Field, TextInput, InlineEdit, TextArea, Select, Checkbox, RuleList, ChoiceGrid, type SelectOption, type Rule, type Choice } from './Form'
export { SearchSelect, katla, suzSecenek, type SearchOption } from './SearchSelect'
export { SheetGrid, govdeEsit, ColumnMap, DragChip, type SheetColumn, type SheetStrip, type SheetRow, type SheetRowAction, type ColumnMapTone } from './SheetGrid'
export { Stepper, Timeline, timelineSeritleri, type TimelineStep, type TimelineGap, type TimelineState } from './Stepper'
export { Dialog, DialogPoint, Modal, type DialogProps } from './Dialog'
export { PivotGrid, type PivotFixed, type PivotGroup, type PivotRow } from './PivotGrid'
export { SideNav, SideNavLayout, YapisikPanel, type SideNavItem } from './SideNav'
export { DropZone } from './DropZone'
export { DragItem, DropArea, UndoNotice, FillMeter, DND_MIME } from './DragDrop'
export { SplitScreen, GateScreen, WelcomeScreen, PickOption, PickGroup } from './SplitScreen'
// Denk UI 1.2 önerisi (mesaj6): içgörü bloğu
export { InsightBlock, type InsightRow, type InsightTone, type InsightStatus } from './InsightBlock'
import './cells.css'
export { CellStack, OverflowBadges, MiniTable, FactStrip, Fact, TabloSayfaGezgini, useTabloSayfasi } from './Cells'
// Denk UI 1.3 önerisi (mesaj5/mesaj7 filtre-gelismis, mesaj6 kayitli-gorunum): gelişmiş süzgeç + görünümler
import './facets.css'
export {
  FacetSheet,
  FacetFieldList,
  FacetValuePicker,
  FacetChoiceList,
  DismissChip,
  ConditionList,
  PersonaBand,
  EmptyResult,
  ScopeNoteProvider,
  useScopeNote,
  type FacetField,
  type FacetValue,
  type FacetChoice,
  type ScopeNote,
} from './Facets'
export { HAZIRLANIYOR, MoreMenu, ViewMenuBody, indirmeBaslat, indirmeBitti, indirmeSuruyor, useIndiriliyor, type MoreMenuItem, type ViewItem } from './ViewMenu'
// Denk UI 1.4 önerisi (mesaj7 rapor oluşturucu + A4 baskı): gruplu tablo, baskı kuralları
import './print.css'
import { baskiBilgisiniBagla } from './useMedia'
baskiBilgisiniBagla()
export { GroupTable, groupSpans, type GroupTableRow, type GroupTableBlock } from './GroupTable'
export { DensityProvider, DensityToggle, useDensity, readDensity, DENSITY_DEFAULT, type Density } from './Density'
// Değişiklik kümesi (mesaj11b fark ekranı): toplamlar, gruplu alan tablosu, önce → sonra örnekleri, taralı not
import './changeset.css'
export { ChangeHeader, ChangeTotals, ChangeTable, ValueShift, HatchPanel, type ChangeTotal, type ChangeTotalLine, type ChangeColumn, type ChangeRow, type ChangeGroup, type ChangeTone, type ValueShiftRow } from './ChangeSet'
// Mesaj 30 — tablo sütun filtresi, sütun seçici, geniş tablo
import './tablo-filtre.css'
export {
  CatiNotu,
  FiltreliTablo,
  FiltrePenceresi,
  parseDegerListesi,
  parseSayiDagilimi,
  parseTabloOzeti,
  sayiGirdisi,
  AracYuvasiContext,
  CatiYuvasiContext,
  AracSatirindaContext,
  CatiAraciContext,
  useAracYuvasi,
  type AracYuvasiDegeri,
  type TabloFiltreDenetimi,
  type TabloOzeti,
  type DegerListesi,
  type SayiDagilimi,
  SutunDugmesiYeriContext,
} from './TabloFiltre'
export {
  parseKatalog,
  parseTf,
  formatTf,
  tfListesi,
  filtreEtiketi,
  sutunlarCoz,
  sutunlarYaz,
  varsayilanSutunlar,
  hazirSetSutunlari,
  KUR_YOK,
  GORELI_TARIH,
  DURUM_ETIKETI,
  durumEtiketi,
  type Katalog,
  type KatalogSutun,
  type KatalogGrup,
  type SutunTuru,
  type TabloFiltresi,
  type FiltreOp,
  type HazirSet,
} from './tabloKurali'
export { TabloGorunumMenusu, EkGorunumContext, type EkGorunumBolumu, type TabloGorunumu } from './TabloGorunum'
import './wizard.css'
export { WizardRail, WizardStrip, WizardProgress, WizardBar, WizardChip, WizardSecim, cipSatiriSarkar, CIP_SATIR_TAVAN, type WizardSecenek, WizardQuestion, SentenceLine, ChoiceCard, ChoiceTile, type WizardStep, type WizardStepState, type SentencePiece } from './Wizard'
import './rapor-cercevesi.css'
export {
  EylemCubugu,
  RaporCercevesi,
  RaporSayfalama,
  useRaporSayfasi,
  eylemDurumlari,
  kilitSatiri,
  RAPOR_EYLEMLERI,
  ROL_KILIDI,
  type RaporEylemAnahtari,
  type RaporEylemi,
  type RaporEylemleri,
  type RaporIzinleri,
  type RaporSayfasi,
  type EylemDurumu,
} from './RaporCercevesi'
// Mesaj 40 (Tur 52 P0) — tek tasarım dili: sayfa çerçevesi, eylem sözlüğü, tek sekme/tarih/tablo/durum bileşenleri.
// Eski adlar (ListeSayfasi, EylemCubugu, TabStrip, OverflowTabs, TarihAraligiSecici, MiniTable, Modal, ErrorBox,
// DecisionHeader) bunların ADAPTÖRÜDÜR; P1+ sayfaları doğrudan yenileri kullanır.
import './m40.css'
export {
  PageFrame,
  Pagination,
  SayfaEylemleri,
  EylemYuvasiContext,
  BulguSatiri,
  SayfaUcuContext,
  CevapUcuContext,
  TelefonUstUcContext,
  useSayfalama,
  sayfaAraligi,
  SAYFA_BOYUTLARI,
  SAYFA_VARSAYILAN,
  type EylemYuvasi,
  type SayfaDurumu,
  type PageDensity,
  type PageFrameProps,
  TelefonSecici,
} from './PageFrame'
export {
  ActionBar,
  KabukMenusuContext,
  EylemMenusuContext,
  useEylemMenusuToplayici,
  type EylemMenusu,
  ACTIONS,
  ACTION_SIRASI,
  EylemDugmesi,
  KilitNedenleri,
  eylemPlani,
  kilitNedenleri,
  kapsamMetni,
  type ActionKey,
  type ActionDef,
  type ActionSpec,
  type ActionStil,
  type ActionGrup,
  type ActionBarProps,
  type Eylemler,
  type OzelEylem,
  type PlanOgesi,
} from './ActionBar'
export { Tabs, TabStrip, OverflowTabs, DAHA_FAZLA, type TabsItem, type TabsProps } from './Tabs'
export { DateRange, aralikOku, aralikMetni, isoGecerli, type DateRangeValue, type DateRangeProps, type DateRangeAcilirProps, type DateRangeSatirIciProps } from './DateRange'
export { CompactTable, compactDilim, COMPACT_MAX, type CompactColumn } from './CompactTable'
export { Answer } from './Answer'
export { EmptyState, ErrorState, bosTuru, bosTuruOzetten, type EmptyKind, type EmptyAction } from './States'
export { TabloArama, TabloAramaContext, aramaBitisik, aramaTerimleri, degerBicimleri, satirEslesir, satirlariAra, useEtkinArama, useTabloArama, type TabloAramaDurumu } from './TabloArama'
