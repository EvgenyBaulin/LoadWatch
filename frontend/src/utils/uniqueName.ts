// Название без повтора: если такое уже есть, добавляется число («Быстрая проверка 2»).
// Итоговое название не длиннее `max` знаков: при необходимости обрезается основа.

export function uniqueName(base: string, existing: string[], max = 100): string {
  const taken = new Set(existing.map((name) => name.trim().toLowerCase()))
  const fit = (text: string, suffix: string): string => `${text.slice(0, max - suffix.length).trimEnd()}${suffix}`
  const first = fit(base, '')
  if (!taken.has(first.toLowerCase())) return first
  for (let n = 2; ; n += 1) {
    const candidate = fit(base, ` ${n}`)
    if (!taken.has(candidate.toLowerCase())) return candidate
  }
}
