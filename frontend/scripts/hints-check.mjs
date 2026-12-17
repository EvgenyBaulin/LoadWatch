#!/usr/bin/env node
// Проверка подсказок «?»: у каждого элемента интерфейса должно быть пояснение.
// Запуск: npm run hints:check (код возврата 1 при любой проблеме).
//
// Что проверяется:
//  а) в шаблонах src/**/*.vue у StatPanel есть help, у Panel с title есть hint, внутри <th> есть HelpHint,
//     рядом с <label>, <legend>, полем ввода, списком и переключателем есть HelpHint или LabelWithHint,
//     а у столбцов таблицы (объекты { key, label } в скрипте) есть hint;
//  б) каждый ключ hint.* из кода есть в обеих локалях (динамические ключи hint.${…} запрещены);
//  в) текст подсказки не короче 25 символов и не совпадает с подписью (любой строкой вне hint.*).
// Исключения перечислены в scripts/hints-allowlist.json, у каждого указана причина.

import ts from 'typescript'
import { baseCompile } from '@intlify/message-compiler'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { extname, join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('..', import.meta.url))
const srcDir = join(root, 'src')
const MIN_LENGTH = 25
const HINT_TAGS = new Set(['HelpHint', 'LabelWithHint'])
const VOID_TAGS = new Set(['input', 'br', 'img', 'hr', 'meta', 'link', 'col'])

function walk(dir, files = []) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) walk(path, files)
    else if (['.vue', '.ts'].includes(extname(path))) files.push(path)
  }
  return files
}

function flatten(obj, prefix = '', out = new Map()) {
  for (const [key, value] of Object.entries(obj)) {
    const path = prefix ? `${prefix}.${key}` : key
    if (value && typeof value === 'object') flatten(value, path, out)
    else out.set(path, String(value))
  }
  return out
}

const problems = []
const allow = JSON.parse(readFileSync(join(root, 'scripts/hints-allowlist.json'), 'utf8')).entries ?? []
for (const entry of allow) {
  if (!entry.file || !entry.kind || !entry.match || !entry.reason) {
    problems.push(`hints-allowlist.json: entry needs file, kind, match and reason: ${JSON.stringify(entry)}`)
  }
}
const allowUsed = new Set()

function allowed(file, kind, source) {
  const index = allow.findIndex((e) => e.file === file && e.kind === kind && source.includes(e.match))
  if (index < 0) return false
  allowUsed.add(index)
  return true
}

/** Шаблон файла: от первого <template> в начале строки до последнего </template> в начале строки. */
function templateRange(text) {
  const start = text.search(/^<template>/m)
  const endMatch = [...text.matchAll(/^<\/template>/gm)].pop()
  if (start < 0 || !endMatch) return null
  return { from: start + '<template>'.length, to: endMatch.index }
}

/** Разбор тегов шаблона в дерево; атрибуты читаются с учётом кавычек (в них бывает «>»). */
function parseTags(text, from, to) {
  const root = { tag: '#root', children: [], parent: null, start: from, end: to, source: '' }
  let node = root
  let i = from
  while (i < to) {
    const open = text.indexOf('<', i)
    if (open < 0 || open >= to) break
    if (text.startsWith('<!--', open)) {
      const close = text.indexOf('-->', open)
      i = close < 0 ? to : close + 3
      continue
    }
    const closing = text[open + 1] === '/'
    const nameMatch = /^<\/?([A-Za-z][\w.-]*)/.exec(text.slice(open, open + 80))
    if (!nameMatch) {
      i = open + 1
      continue
    }
    // Конец тега: первый «>» вне кавычек.
    let j = open + nameMatch[0].length
    let quote = ''
    while (j < to) {
      const ch = text[j]
      if (quote) {
        if (ch === quote) quote = ''
      } else if (ch === '"' || ch === "'") quote = ch
      else if (ch === '>') break
      j++
    }
    const source = text.slice(open, j + 1)
    const tag = nameMatch[1]
    if (closing) {
      let up = node
      while (up && up.tag !== tag) up = up.parent
      if (up && up.parent) {
        up.end = j + 1
        node = up.parent
      }
    } else {
      const child = { tag, children: [], parent: node, start: open, end: j + 1, source }
      node.children.push(child)
      const selfClosing = source.endsWith('/>') || VOID_TAGS.has(tag)
      if (!selfClosing) node = child
    }
    i = j + 1
  }
  return root
}

function* descendants(node) {
  for (const child of node.children) {
    yield child
    yield* descendants(child)
  }
}

const hasHint = (node) => [...descendants(node)].some((n) => HINT_TAGS.has(n.tag))
const attr = (source, name) => {
  const match = new RegExp(`(?:^|\\s)(:?)${name}\\s*=\\s*(["'])(.*?)\\2`, 's').exec(source)
  return match ? { bound: !!match[1], value: match[3] } : null
}
const hasAttr = (source, name) => attr(source, name) !== null
const lineOf = (text, index) => text.slice(0, index).split('\n').length

// Разбор выражений учитывает пустые ветви, undefined, && и необязательный доступ.
function missingExpression(source) {
  const ast = ts.createSourceFile('hint.ts', `const hint = (${source});`, ts.ScriptTarget.Latest, true)
  const expression = ast.statements[0]?.declarationList?.declarations[0]?.initializer
  function missing(node) {
    if (!node) return true
    if (ts.isParenthesizedExpression(node) || ts.isAsExpression(node) || ts.isNonNullExpression(node)) return missing(node.expression)
    if (ts.isStringLiteralLike(node)) return !node.text.trim()
    if (ts.isIdentifier(node)) return node.text === 'undefined'
    if ([ts.SyntaxKind.NullKeyword, ts.SyntaxKind.FalseKeyword, ts.SyntaxKind.VoidExpression].includes(node.kind)) return true
    if (ts.isConditionalExpression(node)) return missing(node.whenTrue) || missing(node.whenFalse)
    if (ts.isBinaryExpression(node)) {
      if (node.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken) return true
      if ([ts.SyntaxKind.QuestionQuestionToken, ts.SyntaxKind.BarBarToken].includes(node.operatorToken.kind)) return missing(node.right)
    }
    let optional = false
    const visit = (child) => { if (child.questionDotToken) optional = true; ts.forEachChild(child, visit) }
    visit(node)
    return optional
  }
  return missing(expression)
}
function missingAttr(source, name) {
  const value = attr(source, name)
  return !value || (value.bound ? missingExpression(value.value) : !value.value.trim())
}
const controls = new Set(['input', 'select', 'textarea'])
const captions = new Set(['label', 'legend'])
// Подсказка принадлежит ближайшему полю, не соседним полям в общей сетке.
function fieldHints(holder) {
  return [...descendants(holder)].filter((node) => {
    if (!HINT_TAGS.has(node.tag)) return false
    for (let up = node.parent; up !== holder; up = up.parent) {
      if (!up || /class=["'][^"']*\b(field|scenario-option|frequency-option|day)\b/.test(up.source)) return false
    }
    return true
  })
}
function fieldControls(holder) {
  return [...descendants(holder)].filter((node) => controls.has(node.tag) && !/type="hidden"/.test(node.source))
}
function hasFieldHint(node) {
  if (hasHint(node)) return true
  let holder = node.parent
  if (holder?.tag === 'label') holder = holder.parent
  if (!holder || holder.tag === '#root') return false
  const hints = fieldHints(holder)
  return hints.length >= Math.max(1, fieldControls(holder).length)
}

const files = walk(srcDir)
let scannedFields = 0

for (const file of files) {
  const text = readFileSync(file, 'utf8')
  const rel = relative(root, file)
  const range = file.endsWith('.vue') ? templateRange(text) : null
  const report = (kind, index, source, message) => {
    if (allowed(rel, kind, source)) return
    problems.push(`${rel}:${lineOf(text, index)}: ${message}: ${source.replace(/\s+/g, ' ').slice(0, 110)}`)
  }

  if (range) {
    const tree = parseTags(text, range.from, range.to)
    for (const node of descendants(tree)) {
      if (node.tag === 'StatPanel' && missingAttr(node.source, 'help')) {
        report('stat', node.start, node.source, 'StatPanel without help')
      }
      if (node.tag === 'Panel' && hasAttr(node.source, 'title') && missingAttr(node.source, 'hint')) {
        report('panel', node.start, node.source, 'Panel with a title but without hint')
      }
      if (node.tag === 'th' && !hasHint(node)) {
        report('th', node.start, node.source, 'table header without a hint')
      }
      if (node.tag === 'HelpHint') {
        // Слот trigger меняет кнопку, но не даёт текста самой подсказке.
        const body = text.slice(node.start + node.source.length, node.end - '</HelpHint>'.length)
        const triggerSlots = node.children.filter((child) => /(?:#trigger|v-slot:trigger)/.test(child.source))
        let content = body
        for (const slot of triggerSlots) content = content.replace(text.slice(slot.start, slot.end), '')
        const hasContent = !node.source.endsWith('/>') && content.replace(/<!--[\s\S]*?-->/g, '').trim().length > 0
        if (missingAttr(node.source, 'text') && !hasContent) report('hint', node.start, node.source, 'HelpHint without text or default slot')
      }
      if (['LabelWithHint', 'HintBadge', 'KeyValueEditor'].includes(node.tag) && missingAttr(node.source, 'hint')) {
        report('hint', node.start, node.source, `${node.tag} without hint text`)
      }
      const insideLabel = node.parent?.tag === 'label'
      const fieldCaption = /class=["'][^"']*\b(field-label|legend-text)\b/.test(node.source)
      if (captions.has(node.tag) || (fieldCaption && !insideLabel)) {
        scannedFields++
        if (!hasFieldHint(node)) report('label', node.start, text.slice(node.start, node.end), `${node.tag} without its own field hint`)
      }
      if (controls.has(node.tag) && !/type="hidden"/.test(node.source)) {
        scannedFields++
        if (!hasFieldHint(node)) report('control', node.start, node.source, `${node.tag} without its own field hint`)
      }
    }
  }

  // Дерево TypeScript находит столбцы и плитки, даже если внутри есть вложенные объекты.
  const script = range ? text.slice(0, range.from).replace(/<script[^>]*>|<\/script>|<template>/g, '') : text
  const ast = ts.createSourceFile(rel, script, ts.ScriptTarget.Latest, true)
  function visit(node) {
    if (ts.isObjectLiteralExpression(node)) {
      const properties = new Map(node.properties.filter(ts.isPropertyAssignment).map((p) => [p.name.getText(ast).replace(/^['"]|['"]$/g, ''), p.initializer]))
      const check = (name, kind, message) => {
        const value = properties.get(name)
        if (!value || missingExpression(value.getText(ast))) report(kind, node.getStart(ast), node.getText(ast), message)
      }
      if (properties.has('key') && properties.has('label')) check('hint', 'column', 'table column without hint')
      if (properties.get('title')?.getText(ast).match(/\bt\(['"]stat\./)) check('help', 'stat', 'stat definition without a hint')
    }
    ts.forEachChild(node, visit)
  }
  visit(ast)
}

// Ключи и тексты подсказок.
const locales = {}
for (const lang of ['ru', 'en']) {
  locales[lang] = flatten(JSON.parse(readFileSync(join(srcDir, `locales/${lang}.json`), 'utf8')))
}

const used = new Map()
for (const file of files) {
  const text = readFileSync(file, 'utf8')
  const rel = relative(root, file)
  for (const match of text.matchAll(/\b(?:t|tk|te)\(\s*['"`](hint\.[A-Za-z0-9_.${}-]+)['"`]/g)) {
    const key = match[1]
    if (key.includes('${')) {
      problems.push(`${rel}:${lineOf(text, match.index)}: dynamic hint key "${key}" (use static keys)`)
      continue
    }
    if (!used.has(key)) used.set(key, new Set())
    used.get(key).add(rel)
  }
}

const allHintKeys = new Set(Object.values(locales).flatMap((map) => [...map.keys()].filter((key) => key.startsWith('hint.'))))
for (const [lang, map] of Object.entries(locales)) {
  for (const key of allHintKeys) {
    if (!map.has(key) && !used.has(key)) problems.push(`${lang}.json: missing hint key "${key}"`)
  }
  for (const [key, files_] of used) {
    if (!map.has(key)) problems.push(`${lang}.json: missing hint key "${key}" used in ${[...files_].join(', ')}`)
  }
  const labels = new Set()
  for (const [key, value] of map) {
    if (!key.startsWith('hint.')) labels.add(normalize(value))
  }
  for (const [key, value] of map) {
    if (!key.startsWith('hint.') || key === 'hint.open') continue
    baseCompile(value, { onError: (error) => problems.push(`${lang}.json: invalid hint "${key}": ${error.message}`) })
    if (value.trim().length < MIN_LENGTH) problems.push(`${lang}.json: hint "${key}" is shorter than ${MIN_LENGTH} characters`)
    if (labels.has(normalize(value))) problems.push(`${lang}.json: hint "${key}" repeats a label`)
  }
}

function normalize(value) {
  return value.trim().toLowerCase().replace(/[.:!…\s]+$/u, '')
}

allow.forEach((entry, index) => {
  if (!allowUsed.has(index)) problems.push(`hints-allowlist.json: entry is not used any more: ${JSON.stringify(entry)}`)
})

if (problems.length) {
  console.error(`hints check failed (${problems.length}):`)
  for (const problem of problems) console.error(`  - ${problem}`)
  process.exit(1)
}
const hintKeys = [...locales.en.keys()].filter((k) => k.startsWith('hint.') && k !== 'hint.open').length
console.log(`hints check passed: ${hintKeys} hint texts in each locale, ${used.size} keys used in code, ${scannedFields} form elements scanned, ${allow.length} allow-list entries.`)
