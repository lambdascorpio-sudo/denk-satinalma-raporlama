import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import tseslint from 'typescript-eslint'

// Kırmızı çizgi 3: veritabanı metni HTML'e kaçışsız girmez.
// React'te tek kaçış kapısı dangerouslySetInnerHTML — JSX'te de createElement nesnesinde de yasak.
export const HTML_YASAK_MESAJ =
  "dangerouslySetInnerHTML YASAK — HTML'e ham yazmanın hiçbir yolu kullanılmaz (innerHTML, insertAdjacentHTML, document.write; kırmızı çizgi 3): metni React kaçışıyla bas."

export const guvenlikKurallari = {
  'no-restricted-syntax': [
    'error',
    { selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']", message: HTML_YASAK_MESAJ },
    { selector: "Property[key.name='dangerouslySetInnerHTML']", message: HTML_YASAK_MESAJ },
    { selector: "Property[key.value='dangerouslySetInnerHTML']", message: HTML_YASAK_MESAJ },
    { selector: "MemberExpression[property.name=/^(innerHTML|outerHTML)$/]", message: HTML_YASAK_MESAJ },
    // Taze-göz bulgusu: aşağıdaki biçimler önceki kuraldan sessiz geçiyordu
    { selector: "MemberExpression[computed=true][property.value=/^(innerHTML|outerHTML)$/]", message: HTML_YASAK_MESAJ },
    { selector: "Property[key.name='__html']", message: HTML_YASAK_MESAJ },
    { selector: "Property[key.value='__html']", message: HTML_YASAK_MESAJ },
    { selector: "CallExpression[callee.property.name='insertAdjacentHTML']", message: HTML_YASAK_MESAJ },
    { selector: "CallExpression[callee.object.name='document'][callee.property.name=/^(write|writeln)$/]", message: HTML_YASAK_MESAJ },
    { selector: "JSXAttribute[name.name=/^(href|src|action|formAction)$/][value.value=/^\\s*javascript:/i]", message: 'javascript: URL YASAK (kırmızı çizgi 3).' },
  ],
}

export default tseslint.config(
  { ignores: ['dist', 'node_modules', 'src/api/schema.d.ts'] },
  {
    files: ['**/*.{ts,tsx}'],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: {
      ecmaVersion: 2022,
      globals: { ...globals.browser },
    },
    plugins: { 'react-hooks': reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      ...guvenlikKurallari,
    },
  },
  {
    files: ['**/*.{js,mjs}'],
    extends: [js.configs.recommended],
    languageOptions: { globals: { ...globals.node } },
    rules: { ...guvenlikKurallari },
  },
)
