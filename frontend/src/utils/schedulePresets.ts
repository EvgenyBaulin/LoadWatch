// Расписание словами: выбор «каждый день в 03:00» превращается в cron и обратно.
// Здесь же считаются ближайшие запуски для предпросмотра до сохранения.

export type ScheduleKind = 'hourly' | 'every30' | 'daily' | 'weekdays' | 'weekly' | 'custom'

export interface ScheduleChoice {
  kind: ScheduleKind
  /** Время «ЧЧ:ММ» для дневных вариантов. */
  time: string
  /** День недели в формате cron: 0 — воскресенье, 1 — понедельник … 6 — суббота. */
  weekday: number
  /** Своё cron-выражение (только для `custom`). */
  cron: string
}

export const DEFAULT_TIME = '03:00'
export const DEFAULT_WEEKDAY = 1

/** Дни недели в порядке показа (с понедельника) в формате cron. */
export const WEEKDAYS_CRON = [1, 2, 3, 4, 5, 6, 0] as const

export const SCHEDULE_KINDS: ScheduleKind[] = ['hourly', 'every30', 'daily', 'weekdays', 'weekly', 'custom']

/** Нужно ли выбирать время суток. */
export function needsTime(kind: ScheduleKind): boolean {
  return kind === 'daily' || kind === 'weekdays' || kind === 'weekly'
}

export function defaultChoice(): ScheduleChoice {
  return { kind: 'daily', time: DEFAULT_TIME, weekday: DEFAULT_WEEKDAY, cron: '0 3 * * *' }
}

/** Разбор «ЧЧ:ММ»; null, если строка не время. */
export function parseTime(value: string): { hour: number; minute: number } | null {
  const match = /^(\d{1,2}):(\d{2})$/.exec(value.trim())
  if (!match) return null
  const hour = Number(match[1])
  const minute = Number(match[2])
  return hour <= 23 && minute <= 59 ? { hour, minute } : null
}

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

/** Cron для выбора. Для «Своё» возвращает введённое выражение как есть. */
export function toCron(choice: ScheduleChoice): string {
  if (choice.kind === 'custom') return choice.cron.trim()
  if (choice.kind === 'hourly') return '0 * * * *'
  if (choice.kind === 'every30') return '*/30 * * * *'
  const time = parseTime(choice.time) ?? parseTime(DEFAULT_TIME)
  const base = `${time?.minute ?? 0} ${time?.hour ?? 3} * *`
  if (choice.kind === 'daily') return `${base} *`
  if (choice.kind === 'weekdays') return `${base} 1-5`
  return `${base} ${choice.weekday}`
}

/** Выбор по cron: совпадает с вариантом — он, иначе «Своё». */
export function fromCron(cron: string): ScheduleChoice {
  const text = cron.trim().replace(/\s+/g, ' ')
  const custom: ScheduleChoice = { ...defaultChoice(), kind: 'custom', cron: text }
  if (text === '0 * * * *') return { ...defaultChoice(), kind: 'hourly', cron: text }
  if (text === '*/30 * * * *' || text === '0,30 * * * *') return { ...defaultChoice(), kind: 'every30', cron: text }
  const match = /^(\d{1,2}) (\d{1,2}) \* \* (\*|1-5|[0-6])$/.exec(text)
  if (!match) return custom
  const minute = Number(match[1])
  const hour = Number(match[2])
  if (minute > 59 || hour > 23) return custom
  const time = `${pad(hour)}:${pad(minute)}`
  const day = match[3]
  if (day === '*') return { ...defaultChoice(), kind: 'daily', time, cron: text }
  if (day === '1-5') return { ...defaultChoice(), kind: 'weekdays', time, cron: text }
  return { ...defaultChoice(), kind: 'weekly', time, weekday: Number(day), cron: text }
}

// ---- ближайшие запуски ----

interface WallParts {
  year: number
  month: number
  day: number
  hour: number
  minute: number
}

/** Настенное время в часовом поясе. */
function wallClock(date: Date, zone: string): WallParts {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: zone,
    hourCycle: 'h23',
    year: 'numeric',
    month: 'numeric',
    day: 'numeric',
    hour: 'numeric',
    minute: 'numeric',
  }).formatToParts(date)
  const pick = (type: string): number => Number(parts.find((p) => p.type === type)?.value ?? 0)
  return { year: pick('year'), month: pick('month'), day: pick('day'), hour: pick('hour') % 24, minute: pick('minute') }
}

/**
 * Момент, в который на стенах часового пояса показывается заданное время.
 * null — такого времени не существует (пропущенный час при переходе на летнее время).
 */
function wallToInstant(zone: string, year: number, month: number, day: number, hour: number, minute: number): Date | null {
  const asUtc = Date.UTC(year, month - 1, day, hour, minute)
  let instant = asUtc
  // Две итерации хватает даже на переходе на летнее время.
  for (let i = 0; i < 2; i++) {
    const seen = wallClock(new Date(instant), zone)
    const seenAsUtc = Date.UTC(seen.year, seen.month - 1, seen.day, seen.hour, seen.minute)
    instant += asUtc - seenAsUtc
  }
  const check = wallClock(new Date(instant), zone)
  const ok = check.year === year && check.month === month && check.day === day && check.hour === hour && check.minute === minute
  return ok ? new Date(instant) : null
}

/** Подходит ли день недели (0 — воскресенье) под выбор. */
function dayMatches(choice: ScheduleChoice, weekday: number): boolean {
  if (choice.kind === 'weekdays') return weekday >= 1 && weekday <= 5
  if (choice.kind === 'weekly') return weekday === choice.weekday
  return true
}

/**
 * Ближайшие запуски по выбору в часовом поясе расписания. Для «Своё» пустой список:
 * cron разбирает сервер, а после сохранения он возвращает точные времена.
 */
export function upcomingRuns(choice: ScheduleChoice, zone: string, count = 3, from: Date = new Date()): Date[] {
  if (choice.kind === 'custom') return []
  try {
    wallClock(from, zone)
  } catch {
    return []
  }
  if (choice.kind === 'hourly' || choice.kind === 'every30') return boundaryRuns(choice.kind === 'hourly' ? 60 : 30, zone, count, from)
  const time = parseTime(choice.time)
  if (!time) return []
  const today = wallClock(from, zone)
  const seen = new Set<number>()
  const out: Date[] = []
  for (let offset = 0; offset < 400 && out.length < count; offset++) {
    const day = new Date(Date.UTC(today.year, today.month - 1, today.day + offset))
    if (!dayMatches(choice, day.getUTCDay())) continue
    const instant = wallToInstant(zone, day.getUTCFullYear(), day.getUTCMonth() + 1, day.getUTCDate(), time.hour, time.minute)
    if (!instant || instant.getTime() <= from.getTime() || seen.has(instant.getTime())) continue
    seen.add(instant.getTime())
    out.push(instant)
  }
  return out
}

/** «Каждый час» и «каждые 30 минут»: от ближайшей границы дальше шагом в абсолютном времени. */
function boundaryRuns(stepMin: number, zone: string, count: number, from: Date): Date[] {
  let t = Math.floor(from.getTime() / 60_000) * 60_000 + 60_000
  // До ближайшей границы по стенным часам пояса (у некоторых поясов смещение кратно 30 или 45 минутам).
  for (let i = 0; i < 61 && wallClock(new Date(t), zone).minute % stepMin !== 0; i++) t += 60_000
  return Array.from({ length: count }, (_, i) => new Date(t + i * stepMin * 60_000))
}

export interface DayRef {
  /** Разница в календарных днях относительно сегодняшнего дня в часовом поясе. */
  daysAhead: number
  /** Только для daysAhead ≥ 3: день недели в формате cron (для подписи). */
  weekday: number
}

/** Сколько календарных дней от «сейчас» до момента `at` в часовом поясе, и день недели. */
export function dayRef(at: Date, zone: string, now: Date = new Date()): DayRef {
  const a = wallClock(at, zone)
  const n = wallClock(now, zone)
  const dayA = Date.UTC(a.year, a.month - 1, a.day)
  const dayN = Date.UTC(n.year, n.month - 1, n.day)
  return { daysAhead: Math.round((dayA - dayN) / 86_400_000), weekday: new Date(dayA).getUTCDay() }
}

/** Корректный ли часовой пояс для Intl. */
export function isValidZone(zone: string): boolean {
  try {
    new Intl.DateTimeFormat('en-US', { timeZone: zone })
    return true
  } catch {
    return false
  }
}
