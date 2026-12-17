// Сравнение того, что просил пользователь, с тем, что выполнит сервер после применения лимитов,
// и подбор рекомендованных значений по готовым сценариям сервера.

import type { ScenarioTemplate } from '@/api/types'
import { profileFromApi, profileToApi, type ProfileForm } from '@/utils/scenarioForm'

/** Поля профиля, которые показываются в таблице «Что выполнит сервер». */
export type LoadFieldKey =
  | 'rate'
  | 'duration_sec'
  | 'start_rate'
  | 'end_rate'
  | 'ramp_sec'
  | 'hold_sec'
  | 'step_start_rate'
  | 'step_rate'
  | 'step_duration_sec'
  | 'max_steps'
  | 'max_error_rate_pct'
  | 'max_p95_ms'

/** Как показывать значение: частота (проходов в секунду), секунды, число, проценты, миллисекунды. */
export type LoadFieldKind = 'rate' | 'seconds' | 'count' | 'percent' | 'ms'

export interface LoadFieldRow {
  key: LoadFieldKey
  kind: LoadFieldKind
  requested: number
  effective: number
  /** Сервер изменил значение. */
  clamped: boolean
}

const FIELDS: Record<ProfileForm['type'], [LoadFieldKey, LoadFieldKind][]> = {
  constant: [
    ['rate', 'rate'],
    ['duration_sec', 'seconds'],
  ],
  ramp_up: [
    ['start_rate', 'rate'],
    ['end_rate', 'rate'],
    ['ramp_sec', 'seconds'],
    ['hold_sec', 'seconds'],
  ],
  step: [
    ['step_start_rate', 'rate'],
    ['step_rate', 'rate'],
    ['step_duration_sec', 'seconds'],
    ['max_steps', 'count'],
    ['max_error_rate_pct', 'percent'],
    ['max_p95_ms', 'ms'],
  ],
}

function same(a: number, b: number): boolean {
  return Math.abs(a - b) < 1e-9
}

/** Значения профиля, которые видит пользователь в форме, по типу формы нагрузки. */
export function profileRows(requested: ProfileForm, effective: ProfileForm): LoadFieldRow[] {
  const rows: LoadFieldRow[] = []
  for (const [key, kind] of FIELDS[effective.type]) {
    const eff = effective[key]
    const req = requested.type === effective.type ? requested[key] : eff
    // Необязательный предел p95 не задан — строки нет.
    if (eff === null || eff === undefined || req === null || req === undefined) continue
    rows.push({ key, kind, requested: req, effective: eff, clamped: !same(req, eff) })
  }
  return rows
}

/** Переносит в форму значения профиля той же формы нагрузки; поля других форм остаются как были. */
export function applyProfile(target: ProfileForm, source: ProfileForm): void {
  target.type = source.type
  for (const [key] of FIELDS[source.type]) {
    ;(target as unknown as Record<string, unknown>)[key] = source[key]
  }
}

/** Отпечаток значений профиля: по нему видно, правили ли форму после загрузки сценария. */
export function profileKey(profile: ProfileForm): string {
  return JSON.stringify(profileToApi(profile))
}

/** Пригодны ли числа формы для запроса на сервер (иначе сервер ответит 422). */
export function profileLooksValid(profile: ProfileForm): boolean {
  const positive = (...values: number[]): boolean => values.every((v) => Number.isFinite(v) && v > 0)
  if (profile.type === 'constant') return positive(profile.rate, profile.duration_sec)
  if (profile.type === 'ramp_up') {
    return (
      positive(profile.end_rate, profile.ramp_sec) &&
      Number.isFinite(profile.start_rate) &&
      profile.start_rate >= 0 &&
      profile.start_rate <= profile.end_rate &&
      Number.isFinite(profile.hold_sec) &&
      profile.hold_sec >= 0
    )
  }
  return (
    positive(profile.step_start_rate, profile.step_rate) &&
    Number.isFinite(profile.step_duration_sec) &&
    profile.step_duration_sec >= 5 &&
    profile.step_duration_sec <= 3600 &&
    Number.isInteger(profile.max_steps) &&
    profile.max_steps >= 1 &&
    profile.max_steps <= 100 &&
    Number.isFinite(profile.max_error_rate_pct) &&
    profile.max_error_rate_pct >= 0 &&
    profile.max_error_rate_pct <= 100 &&
    (profile.max_p95_ms === null || !profile.max_p95_ms || profile.max_p95_ms > 0)
  )
}

const MIN_RATE = 0.1

function round1(value: number): number {
  return Math.round(value * 10) / 10
}

/** Частота на один проход потока: нагрузка в запросах остаётся той же, что в заготовке. */
function perPassRate(rate: number, passLength: number, min: number): number {
  return Math.max(min, round1(rate / Math.max(1, passLength)))
}

/**
 * Рекомендованные значения для текущей формы нагрузки и числа шагов потока.
 * Берутся из готовых сценариев сервера (они уже обрезаны его лимитами): постоянная нагрузка —
 * «Быстрая проверка» или «Обычный день» (ближе по частоте), плавный рост — «Постепенный рост»,
 * ступенчатая — «Поиск потолка». Частоты делятся на число шагов потока, чтобы в запросах в секунду
 * нагрузка не выросла. Предел p95 и остальные поля формы не меняются.
 * Возвращает `null`, если нужной заготовки нет.
 */
export function recommendedProfile(
  current: ProfileForm,
  passLength: number,
  templates: ScenarioTemplate[] | null,
): ProfileForm | null {
  if (!templates) return null
  const ids = current.type === 'constant' ? ['quick_check', 'normal_day'] : [current.type === 'ramp_up' ? 'gradual_growth' : 'find_ceiling']
  const found = ids
    .map((id) => templates.find((tpl) => tpl.id === id))
    .filter((tpl): tpl is ScenarioTemplate => tpl !== undefined)
    .map((tpl) => profileFromApi(tpl.scenario.load_profile as unknown as Record<string, unknown>))
    .filter((profile) => profile.type === current.type)
  if (!found.length) return null
  let base = found[0] as ProfileForm
  if (current.type === 'constant' && Number.isFinite(current.rate) && current.rate > 0) {
    // Ближайшая по частоте заготовка (в логарифмической шкале); для странных чисел — самая осторожная.
    const distance = (p: ProfileForm): number => Math.abs(Math.log(p.rate / current.rate))
    base = found.reduce((best, p) => (distance(p) < distance(best) ? p : best), base)
  }
  const next: ProfileForm = { ...current, type: base.type }
  if (base.type === 'constant') {
    next.rate = perPassRate(base.rate, passLength, MIN_RATE)
    next.duration_sec = base.duration_sec
  } else if (base.type === 'ramp_up') {
    next.start_rate = perPassRate(base.start_rate, passLength, 0)
    next.end_rate = perPassRate(base.end_rate, passLength, MIN_RATE)
    next.ramp_sec = base.ramp_sec
    next.hold_sec = base.hold_sec
  } else {
    next.step_start_rate = perPassRate(base.step_start_rate, passLength, MIN_RATE)
    next.step_rate = perPassRate(base.step_rate, passLength, MIN_RATE)
    next.step_duration_sec = base.step_duration_sec
    next.max_steps = base.max_steps
    next.max_error_rate_pct = base.max_error_rate_pct
  }
  return next
}
