import { createElement } from 'react'

/**
 * Lucide ikonları (ISC lisansı) — yol verisi tasarım kodundan (_uretim/lib.js `I`) birebir alındı.
 * Paket bağımlılığı yok; yalnız kullanılan ikonlar burada. Ürün arayüzünde emoji YOK, ikon bu bileşen.
 */
type El = [tag: string, attrs: Record<string, string | number>]
const p = (d: string): El => ['path', { d }]
const c = (cx: number, cy: number, r: number | string): El => ['circle', { cx, cy, r }]

const ICONS = {
  'loader-circle': [p('M21 12a9 9 0 1 1-6.219-8.56')],
  'refresh-cw': [p('M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8'), p('M21 3v5h-5'), p('M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16'), p('M8 16H3v5')],
  coins: [c(8, 8, 6), p('M18.09 10.37A6 6 0 1 1 10.34 18'), p('M7 6h1v4'), p('m16.71 13.88.7.71-2.82 2.82')],
  plus: [p('M5 12h14'), p('M12 5v14')],
  minus: [p('M5 12h14')],
  'maximize-2': [p('M15 3h6v6'), p('M9 21H3v-6'), p('m21 3-7 7'), p('m3 21 7-7')],
  'minimize-2': [p('M4 14h6v6'), p('M20 10h-6V4'), p('m14 10 7-7'), p('m3 21 7-7')],
  'file-spreadsheet': [p('M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z'), p('M14 2v4a2 2 0 0 0 2 2h4'), p('M8 13h2'), p('M14 13h2'), p('M8 17h2'), p('M14 17h2')],
  route: [c(6, 19, 3), p('M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15'), c(18, 5, 3)],
  search: [c(11, 11, 8), p('m21 21-4.3-4.3')],
  sun: [c(12, 12, 4), p('M12 2v2'), p('M12 20v2'), p('m4.93 4.93 1.41 1.41'), p('m17.66 17.66 1.41 1.41'), p('M2 12h2'), p('M20 12h2'), p('m6.34 17.66-1.41 1.41'), p('m19.07 4.93-1.41 1.41')],
  moon: [p('M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z')],
  database: [['ellipse', { cx: 12, cy: 5, rx: 9, ry: 3 }], p('M3 5V19A9 3 0 0 0 21 19V5'), p('M3 12A9 3 0 0 0 21 12')],
  clock: [c(12, 12, 10), ['polyline', { points: '12 6 12 12 16 14' }]],
  mail: [['rect', { width: 20, height: 16, x: 2, y: 4, rx: 2 }], p('m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7')],
  link: [p('M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71'), p('M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71')],
  download: [p('M12 15V3'), p('M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4'), p('m7 10 5 5 5-5')],
  printer: [p('M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2'), p('M6 9V3a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v6'), ['rect', { x: 6, y: 14, width: 12, height: 8, rx: 1 }]],
  building: [['rect', { width: 16, height: 20, x: 4, y: 2, rx: 2 }], p('M9 22v-4h6v4'), p('M8 6h.01'), p('M16 6h.01'), p('M12 6h.01'), p('M12 10h.01'), p('M12 14h.01'), p('M16 10h.01'), p('M16 14h.01'), p('M8 10h.01'), p('M8 14h.01')],
  calendar: [p('M8 2v4'), p('M16 2v4'), ['rect', { width: 18, height: 18, x: 3, y: 4, rx: 2 }], p('M3 10h18')],
  'chevron-down': [p('m6 9 6 6 6-6')],
  // Tur 25A (Mesaj 19): ızgara alan seçicisi — alan türü simgeleri + başlık satırı eylemi (Lucide)
  hash: [p('M4 9h16'), p('M4 15h16'), p('M10 3 8 21'), p('M16 3l-2 18')],
  type: [p('M4 7V4h16v3'), p('M9 20h6'), p('M12 4v16')],
  heading: [p('M6 12h12'), p('M6 20V4'), p('M18 20V4')],
  'chevron-up': [p('m18 15-6-6-6 6')],
  'chevron-right': [p('m9 18 6-6-6-6')],
  'chevron-left': [p('m15 18-6-6 6-6')],
  x: [p('M18 6 6 18'), p('m6 6 12 12')],
  'arrow-up-right': [p('M7 7h10v10'), p('M7 17 17 7')],
  'arrow-down-right': [p('m7 7 10 10'), p('M17 7v10H7')],
  'arrow-right': [p('M5 12h14'), p('m13 6 6 6-6 6')],
  'octagon-alert': [p('M12 16h.01'), p('M12 8v4'), p('M15.312 2a2 2 0 0 1 1.414.586l4.688 4.688A2 2 0 0 1 22 8.688v6.624a2 2 0 0 1-.586 1.414l-4.688 4.688a2 2 0 0 1-1.414.586H8.688a2 2 0 0 1-1.414-.586l-4.688-4.688A2 2 0 0 1 2 15.312V8.688a2 2 0 0 1 .586-1.414l4.688-4.688A2 2 0 0 1 8.688 2z')],
  'file-text': [p('M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z'), p('M14 2v4a2 2 0 0 0 2 2h4'), p('M10 9H8'), p('M16 13H8'), p('M16 17H8')],
  'file-x': [p('M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z'), p('M14 2v4a2 2 0 0 0 2 2h4'), p('m14.5 12.5-5 5'), p('m9.5 12.5 5 5')],
  circle: [c(12, 12, 10)],
  'circle-dashed': [p('M10.1 2.182a10 10 0 0 1 3.8 0'), p('M13.9 21.818a10 10 0 0 1-3.8 0'), p('M17.609 3.721a10 10 0 0 1 2.69 2.7'), p('M2.182 13.9a10 10 0 0 1 0-3.8'), p('M20.279 17.609a10 10 0 0 1-2.7 2.69'), p('M21.818 10.1a10 10 0 0 1 0 3.8'), p('M3.721 6.391a10 10 0 0 1 2.7-2.69'), p('M6.391 20.279a10 10 0 0 1-2.69-2.7')],
  'pie-chart': [p('M21 12c.552 0 1.005-.449.95-.998a10 10 0 0 0-8.953-8.951c-.55-.055-.998.398-.998.95v8a1 1 0 0 0 1 1z'), p('M21.21 15.89A10 10 0 1 1 8 2.83')],
  inbox: [['polyline', { points: '22 12 16 12 14 15 10 15 8 12 2 12' }], p('M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z')],
  'circle-x': [c(12, 12, 10), p('m15 9-6 6'), p('m9 9 6 6')],
  'circle-minus': [c(12, 12, 10), p('M8 12h8')],
  'eye-off': [p('M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49'), p('M14.084 14.158a3 3 0 0 1-4.242-4.242'), p('M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143'), p('m2 2 20 20')],
  settings: [p('M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z'), c(12, 12, 3)],
  eye: [p('M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z'), c(12, 12, 3)],
  help: [c(12, 12, 10), p('M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3'), p('M12 17h.01')],
  info: [c(12, 12, 10), p('M12 16v-4'), p('M12 8h.01')],
  layers: [p('m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z'), p('m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65'), p('m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65')],
  user: [c(12, 12, 10), c(12, 10, 3), p('M7 20.662V19a2 2 0 0 1 2-2h6a2 2 0 0 1 2 2v1.662')],
  check: [p('M20 6 9 17l-5-5')],
  lock: [['rect', { width: 18, height: 11, x: 3, y: 11, rx: 2, ry: 2 }], p('M7 11V7a5 5 0 0 1 10 0v4')],
  tag: [p('M12.586 2.586A2 2 0 0 0 11.172 2H4a2 2 0 0 0-2 2v7.172a2 2 0 0 0 .586 1.414l8.704 8.704a2.426 2.426 0 0 0 3.42 0l6.58-6.58a2.426 2.426 0 0 0 0-3.42z'), c(7.5, 7.5, 0.5)],
  'circle-check': [c(12, 12, 10), p('m9 12 2 2 4-4')],
  square: [['rect', { width: 18, height: 18, x: 3, y: 3, rx: 2 }]],
  'square-check': [['rect', { width: 18, height: 18, x: 3, y: 3, rx: 2 }], p('m9 12 2 2 4-4')],
  'arrow-up-down': [p('m21 16-4 4-4-4'), p('M17 20V4'), p('m3 8 4-4 4 4'), p('M7 4v16')],
  'log-out': [p('m16 17 5-5-5-5'), p('M21 12H9'), p('M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4')],
  filter: [p('M3 6h18'), p('M7 12h10'), p('M10 18h4')],
  menu: [p('M4 12h16'), p('M4 6h16'), p('M4 18h16')],
  // alt çubuk / kabuk (Tur 6 K4)
  ellipsis: [c(12, 12, 1), c(19, 12, 1), c(5, 12, 1)],
  lightbulb: [p('M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5'), p('M9 18h6'), p('M10 22h4')],
  'clipboard-list': [
    ['rect', { width: 8, height: 4, x: 8, y: 2, rx: 1, ry: 1 }],
    p('M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2'),
    p('M12 11h4'),
    p('M12 16h4'),
    p('M8 11h.01'),
    p('M8 16h.01'),
  ],
  enter: [['polyline', { points: '9 10 4 15 9 20' }], p('M20 4v7a4 4 0 0 1-4 4H4')],
  // grafik türü seçimi (mesaj7 rapor-olusturucu-r2)
  'chart-column': [p('M3 3v16a2 2 0 0 0 2 2h16'), p('M18 17V9'), p('M13 17V5'), p('M8 17v-3')],
  'chart-line': [p('M3 3v16a2 2 0 0 0 2 2h16'), p('m19 9-5 5-4-4-3 3')],
  'grid-3x3': [['rect', { width: 18, height: 18, x: 3, y: 3, rx: 2 }], p('M3 9h18'), p('M3 15h18'), p('M9 3v18'), p('M15 3v18')],
  'columns-3': [['rect', { width: 18, height: 18, x: 3, y: 3, rx: 2 }], p('M9 3v18'), p('M15 3v18')],
  // sürükle-bırak eşleme (mesaj11)
  'grip-vertical': [c(9, 12, 1), c(9, 5, 1), c(9, 19, 1), c(15, 12, 1), c(15, 5, 1), c(15, 19, 1)],
  'undo-2': [p('M9 14 4 9l5-5'), p('M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5a5.5 5.5 0 0 1-5.5 5.5H11')],
  bookmark: [p('m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z')],
  'triangle-alert': [p('m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3'), p('M12 9v4'), p('M12 17h.01')],
  'share-2': [c(18, 5, 3), c(6, 12, 3), c(18, 19, 3), p('m8.59 13.51 6.83 3.98'), p('m15.41 6.51-6.82 3.98')],
  'calendar-clock': [p('M21 7.5V6a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h3.5'), p('M16 2v4'), p('M8 2v4'), p('M3 10h5'), p('M17.5 17.5 16 16.3V14'), c(16, 16, 6)],
  'trash-2': [p('M3 6h18'), p('M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6'), p('M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2'), p('M10 11v6'), p('M14 11v6')],
  pencil: [p('M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z'), p('m15 5 4 4')],
  save: [p('M15.2 3a2 2 0 0 1 1.4.6l3.8 3.8a2 2 0 0 1 .6 1.4V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z'), p('M17 21v-7a1 1 0 0 0-1-1H8a1 1 0 0 0-1 1v7'), p('M7 3v4a1 1 0 0 0 1 1h7')],
  star: [p('M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z')],
  'arrow-left': [p('m12 19-7-7 7-7'), p('M19 12H5')],
  'flask-conical': [p('M14 2v6a2 2 0 0 0 .245.96l5.51 10.08A2 2 0 0 1 18 22H6a2 2 0 0 1-1.755-2.96l5.51-10.08A2 2 0 0 0 10 8V2'), p('M6.453 15h11.094'), p('M8.5 2h7')],
  upload: [p('M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4'), p('m17 8-5-5-5 5'), p('M12 3v12')],
  network: [['rect', { x: 16, y: 16, width: 6, height: 6, rx: 1 }], ['rect', { x: 2, y: 16, width: 6, height: 6, rx: 1 }], ['rect', { x: 9, y: 2, width: 6, height: 6, rx: 1 }], p('M5 16v-3a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v3'), p('M12 12V8')],
  copy: [['rect', { width: 14, height: 14, x: 8, y: 8, rx: 2, ry: 2 }], p('M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2')],
} satisfies Record<string, El[]>

export type IconName = keyof typeof ICONS

export function Icon({
  name,
  size = 16,
  strokeWidth = 2,
  label,
  className,
}: {
  name: IconName
  size?: number
  strokeWidth?: number
  /** verilirse ikon anlam taşır (role=img); verilmezse süs sayılır (aria-hidden) */
  label?: string
  className?: string
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className ? `dui-icon ${className}` : 'dui-icon'}
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      focusable="false"
    >
      {(ICONS[name] as El[]).map(([tag, attrs], i) => createElement(tag, { key: i, ...attrs }))}
    </svg>
  )
}
