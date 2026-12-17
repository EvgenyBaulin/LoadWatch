// Что вписать в поле «Имя» панели DNS: для корня домена «@», для поддомена — его часть.

export type DnsNameHint = { kind: 'root' } | { kind: 'sub'; label: string } | { kind: 'full' }

/** Распространённые составные суффиксы: зона домена здесь состоит из трёх меток (example.co.uk). */
const TWO_LABEL_SUFFIXES = new Set([
  'co.uk', 'org.uk', 'ac.uk', 'gov.uk', 'com.au', 'net.au', 'org.au', 'co.nz', 'co.jp', 'co.kr',
  'com.br', 'com.tr', 'com.ua', 'co.il', 'co.za', 'com.cn', 'com.mx', 'co.in',
  'msk.ru', 'spb.ru', 'com.ru', 'org.ru', 'net.ru', 'pp.ru',
])

/**
 * Приблизительная подсказка: зона — две последние метки (example.com) или три для известных
 * составных суффиксов (example.co.uk). Полное имя всегда показывается рядом.
 */
export function dnsNameHint(recordName: string): DnsNameHint {
  const name = recordName.trim().replace(/\.$/, '').toLowerCase()
  const labels = name.split('.').filter(Boolean)
  // IP-адрес и имя без точки: подсказки по поддомену нет, остаётся полное имя.
  if (labels.length < 2 || labels.every((label) => /^\d+$/.test(label)) || name.includes(':')) return { kind: 'full' }
  const suffix = labels.slice(-2).join('.')
  const zoneLabels = TWO_LABEL_SUFFIXES.has(suffix) ? 3 : 2
  if (labels.length < zoneLabels) return { kind: 'full' }
  if (labels.length === zoneLabels) return { kind: 'root' }
  return { kind: 'sub', label: labels.slice(0, -zoneLabels).join('.') }
}
