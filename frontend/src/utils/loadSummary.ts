// Сводка нагрузки простыми числами: сколько запросов уйдёт на сайт и с какой частотой.
// Один проход потока отправляет столько запросов, сколько в нём шагов.

import type { LoadProfileType } from '@/api/types'
import type { ProfileForm } from '@/utils/scenarioForm'

/** Выше этой частоты (запросов в секунду) нагрузку лучше запускать в тихие часы. */
export const HEAVY_RPS = 50

export interface LoadSummary {
  type: LoadProfileType
  /** Наибольшая частота, запросов в секунду. */
  peakRps: number
  /** Всего запросов за тест (для ступеней — если пройдены все ступени). */
  totalRequests: number
  durationSec: number
  startRps: number
  holdSec: number
  rampSec: number
  /** Ступени: частота каждой, запросов в секунду. */
  stepRates: number[]
  stepDurationSec: number
  maxErrorPct: number
  /** Запросов в одном проходе потока. */
  perPass: number
  heavy: boolean
}

function positive(...values: number[]): boolean {
  return values.every((value) => Number.isFinite(value) && value > 0)
}

export function summarizeLoad(profile: ProfileForm, steps: number): LoadSummary | null {
  const perPass = Math.max(1, steps)
  const base = {
    type: profile.type,
    startRps: 0,
    holdSec: 0,
    rampSec: 0,
    stepRates: [] as number[],
    stepDurationSec: 0,
    maxErrorPct: 0,
    perPass,
  }
  if (profile.type === 'constant') {
    if (!positive(profile.rate, profile.duration_sec)) return null
    const peakRps = profile.rate * perPass
    return {
      ...base,
      peakRps,
      totalRequests: Math.round(peakRps * profile.duration_sec),
      durationSec: profile.duration_sec,
      heavy: peakRps > HEAVY_RPS,
    }
  }
  if (profile.type === 'ramp_up') {
    const hold = Number.isFinite(profile.hold_sec) && profile.hold_sec > 0 ? profile.hold_sec : 0
    if (!positive(profile.end_rate, profile.ramp_sec) || !Number.isFinite(profile.start_rate) || profile.start_rate < 0) {
      return null
    }
    const start = profile.start_rate * perPass
    const peakRps = profile.end_rate * perPass
    return {
      ...base,
      peakRps,
      startRps: start,
      rampSec: profile.ramp_sec,
      holdSec: hold,
      totalRequests: Math.round(((start + peakRps) / 2) * profile.ramp_sec + peakRps * hold),
      durationSec: profile.ramp_sec + hold,
      heavy: peakRps > HEAVY_RPS,
    }
  }
  const count = Math.floor(profile.max_steps)
  if (!positive(profile.step_start_rate, profile.step_rate, profile.step_duration_sec) || !(count >= 1) || count > 100) {
    return null
  }
  const stepRates = Array.from({ length: count }, (_, i) => (profile.step_start_rate + profile.step_rate * i) * perPass)
  const peakRps = stepRates[count - 1] ?? 0
  return {
    ...base,
    peakRps,
    stepRates,
    stepDurationSec: profile.step_duration_sec,
    maxErrorPct: Number.isFinite(profile.max_error_rate_pct) ? profile.max_error_rate_pct : 0,
    totalRequests: Math.round(stepRates.reduce((sum, rate) => sum + rate * profile.step_duration_sec, 0)),
    durationSec: profile.step_duration_sec * count,
    heavy: peakRps > HEAVY_RPS,
  }
}
