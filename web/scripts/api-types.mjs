// FastAPI OpenAPI şemasından TypeScript tipleri üretir → src/api/schema.d.ts
// Python yorumlayıcısı: PYTHON ortam değişkeni (yoksa "python"). Depo kökünden çalışır.
import { execFileSync } from 'node:child_process'
import { writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import openapiTS, { astToString } from 'openapi-typescript'

const webDir = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const repoRoot = resolve(webDir, '..')
const python = process.env.PYTHON || 'python'

const raw = execFileSync(
  python,
  ['-c', 'from app.main import app; import json; print(json.dumps(app.openapi()))'],
  { cwd: repoRoot, encoding: 'utf8', maxBuffer: 32 * 1024 * 1024 },
)
const schema = JSON.parse(raw)
const ast = await openapiTS(schema)
const header =
  '// OTOMATİK ÜRETİLDİ — elle düzenleme. Yeniden üret: npm run api:types\n' +
  `// Kaynak: FastAPI ${schema.info?.title ?? ''} ${schema.info?.version ?? ''}\n`
const out = resolve(webDir, 'src/api/schema.d.ts')
writeFileSync(out, header + astToString(ast))
console.log(`schema.d.ts yazıldı: ${Object.keys(schema.paths).length} yol`)
