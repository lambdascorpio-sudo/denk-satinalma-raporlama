import { useId, useRef, useState, type DragEvent, type ReactNode } from 'react'
import { Icon } from './Icon'

/**
 * Dosya bırakma alanı (ds-bilesenler · DropZone): sürükle-bırak ya da "bilgisayardan seçin".
 * Dosyayı OKUMAZ; seçilen dosyayı çağırana verir. Kabul edilen uzantılar `accept` ile (ör. ".xlsx,.csv").
 */
export function DropZone({
  accept,
  onFile,
  onFiles,
  multiple,
  title,
  sub,
  pickLabel,
  disabled,
}: {
  accept: string
  onFile: (f: File) => void
  /** `multiple` ile: bırakılan/seçilen TÜM dosyalar (verilmezse yalnız ilki `onFile`a gider) */
  onFiles?: (fs: File[]) => void
  multiple?: boolean
  title: ReactNode
  sub?: ReactNode
  pickLabel: string
  disabled?: boolean
}) {
  const id = useId()
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)

  function onDrop(e: DragEvent) {
    e.preventDefault()
    setOver(false)
    if (disabled) return
    const fs = Array.from(e.dataTransfer.files ?? [])
    if (multiple && onFiles && fs.length) onFiles(fs)
    else if (fs[0]) onFile(fs[0])
  }

  return (
    <div
      className={['dui-drop', over ? 'dui-drop--over' : '', disabled ? 'dui-drop--off' : ''].join(' ').trim()}
      onDragOver={(e) => {
        e.preventDefault()
        if (!disabled) setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={onDrop}
    >
      <Icon name="download" size={22} className="dui-drop__icon" />
      <span className="dui-drop__title">{title}</span>
      {sub && <span className="dui-drop__sub">{sub}</span>}
      <label htmlFor={id} className="dui-link dui-drop__pick">
        {pickLabel}
      </label>
      <input
        ref={input}
        id={id}
        className="dui-sr"
        type="file"
        accept={accept}
        multiple={multiple}
        disabled={disabled}
        onChange={(e) => {
          const fs = Array.from(e.target.files ?? [])
          if (multiple && onFiles && fs.length) onFiles(fs)
          else if (fs[0]) onFile(fs[0])
          if (input.current) input.current.value = ''
        }}
      />
    </div>
  )
}
