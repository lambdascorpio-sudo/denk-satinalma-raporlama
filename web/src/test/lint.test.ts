// @vitest-environment node
/// <reference types="node" />
import { describe, expect, it } from 'vitest'
import { ESLint } from 'eslint'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

const webDir = resolve(dirname(fileURLToPath(import.meta.url)), '../..')

async function lint(code: string) {
  const eslint = new ESLint({ cwd: webDir })
  const [res] = await eslint.lintText(code, { filePath: resolve(webDir, 'src/__lint_ornek__.tsx') })
  return res?.messages ?? []
}

// ESLint'i soğuk başlatır: tek başına ~2 sn, paralel yükte (başka vitest/ajan) 20 sn'yi aşabiliyor (Tur 7, kök neden:
// CPU çekişmesi). Süre sınırı yalnız bu dosyada 60 sn; kuralın kendisi değişmez.
describe('dangerouslySetInnerHTML lint kuralı (kırmızı çizgi 3)', { timeout: 60_000 }, () => {
  it('JSX özniteliği hata verir', async () => {
    const msgs = await lint(
      'export const A = ({ x }: { x: string }) => <div dangerouslySetInnerHTML={{ __html: x }} />\n',
    )
    expect(msgs.some((m) => m.severity === 2 && m.message.includes('dangerouslySetInnerHTML YASAK'))).toBe(true)
  })

  it('createElement nesnesi ve innerHTML ataması da hata verir', async () => {
    const msgs = await lint(
      "import { createElement } from 'react'\n" +
        "export const B = (x: string) => createElement('div', { dangerouslySetInnerHTML: { __html: x } })\n" +
        'export function C(el: HTMLElement, x: string) { el.innerHTML = x }\n',
    )
    expect(msgs.filter((m) => m.severity === 2 && m.message.includes('YASAK')).length).toBeGreaterThanOrEqual(2)
  })

  it('kaçışlı metin temiz geçer', async () => {
    const msgs = await lint('export const D = ({ x }: { x: string }) => <div>{x}</div>\n')
    expect(msgs.filter((m) => m.severity === 2)).toEqual([])
  })
})
