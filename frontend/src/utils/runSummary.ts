// Итог запуска простыми словами: что случилось и в каком тоне об этом говорить.
// Пороги берутся из siteHealth, чтобы страница запуска не расходилась с обзором сайта.

import type { RunDetailOut } from '@/api/types'
import { ERROR_GUIDE_BAD, ERROR_GUIDE_WARN, type HealthLevel } from '@/utils/siteHealth'

export type RunSummaryKind =
  | 'queued'
  | 'running'
  | 'failed'
  | 'cancelled'
  | 'noData'
  | 'noRequests'
  | 'saturated'
  | 'stepCeiling'
  | 'stepLowerBound'
  | 'stepNone'
  | 'allFailed'
  | 'goalMissed'
  | 'withErrors'
  | 'ok'

export interface GoalMiss {
  value: number
  target: number
}

export interface RunSummaryData {
  kind: RunSummaryKind
  tone: HealthLevel
  requests: number
  errors: number
  errorRate: number
  durationSec: number
  p95Ms: number
  /** Код самой частой ошибки запросов. */
  topError: string | null
  goalMet: boolean | null
  /** Какая цель не выполнена и насколько. */
  missP95: GoalMiss | null
  missErrors: GoalMiss | null
  /** Ступенчатый тест. */
  ceilingRps: number | null
  failStep: { targetRate: number; errorRate: number; p95Ms: number } | null
  firstStepRate: number | null
  /** Запуск не завершился: код причины. */
  failureCode: string | null
  stopReason: string | null
  /** Тест на статусе finished закончился раньше срока не по своему порогу: ограничение трафика и т. п. */
  stopNote: 'bandwidth' | 'other' | null
  /** Идущий тест: сколько осталось и какая часть пройдена (0..1); null, если не известно. */
  remainingSec: number | null
  progress: number | null
  plannedIsMax: boolean
}

export interface PlannedDuration {
  sec: number
  /** Для ступенчатого теста это верхняя оценка: он может остановиться раньше. */
  isMax: boolean
}

function num(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : 0
}

/** Плановая длительность по параметрам запуска; null, если профиль не описан. */
export function plannedDuration(params: Record<string, unknown> | null | undefined): PlannedDuration | null {
  const profile = params?.profile
  if (typeof profile !== 'object' || profile === null) return null
  const p = profile as Record<string, unknown>
  if (p.type === 'constant') return num(p.duration_sec) > 0 ? { sec: num(p.duration_sec), isMax: false } : null
  if (p.type === 'ramp_up') {
    const sec = num(p.ramp_sec) + num(p.hold_sec)
    return sec > 0 ? { sec, isMax: false } : null
  }
  if (p.type === 'step') {
    const sec = num(p.step_duration_sec) * num(p.max_steps)
    return sec > 0 ? { sec, isMax: true } : null
  }
  return null
}

const EMPTY: Omit<RunSummaryData, 'kind' | 'tone'> = {
  requests: 0,
  errors: 0,
  errorRate: 0,
  durationSec: 0,
  p95Ms: 0,
  topError: null,
  goalMet: null,
  missP95: null,
  missErrors: null,
  ceilingRps: null,
  failStep: null,
  firstStepRate: null,
  failureCode: null,
  stopReason: null,
  stopNote: null,
  remainingSec: null,
  progress: null,
  plannedIsMax: false,
}

/**
 * Итог запуска. `elapsedSec` — сколько прошло с начала (для идущего теста), считает вызывающий
 * код, чтобы функция оставалась чистой.
 */
export function summarizeRun(run: RunDetailOut, elapsedSec: number | null): RunSummaryData {
  const base = { ...EMPTY, goalMet: run.slo_met, stopReason: run.stop_reason }
  if (run.status === 'queued') return { ...base, kind: 'queued', tone: 'neutral' }
  if (run.status === 'running') {
    const planned = plannedDuration(run.params)
    let remainingSec: number | null = null
    let progress: number | null = null
    if (planned && elapsedSec !== null) {
      remainingSec = Math.max(0, planned.sec - elapsedSec)
      progress = Math.min(1, Math.max(0, elapsedSec / planned.sec))
    }
    return { ...base, kind: 'running', tone: 'neutral', remainingSec, progress, plannedIsMax: planned?.isMax ?? false }
  }
  if (run.status === 'failed') return { ...base, kind: 'failed', tone: 'bad', failureCode: run.error }
  if (run.status === 'cancelled') return { ...base, kind: 'cancelled', tone: 'neutral' }

  const s = run.summary
  if (!s) return { ...base, kind: 'noData', tone: 'neutral' }
  const filled: Omit<RunSummaryData, 'kind' | 'tone'> = {
    ...base,
    requests: s.requests,
    errors: s.errors,
    errorRate: s.error_rate,
    durationSec: s.duration_sec,
    p95Ms: s.latency_ms.p95,
    topError: s.errors_top[0]?.type ?? null,
  }

  if (s.requests === 0) return { ...filled, kind: 'noRequests', tone: 'neutral' }
  if (run.generator_saturated) return { ...filled, kind: 'saturated', tone: 'warn' }

  // Завершён раньше срока не из-за собственного порога ступеней: тон не мягче «внимание».
  const reason = run.stop_reason
  const own = !reason || reason === 'completed' || reason === 'profile:threshold_exceeded'
  const stopNote: RunSummaryData['stopNote'] = own ? null : reason === 'bandwidth_limit' ? 'bandwidth' : 'other'
  const lift = (data: RunSummaryData): RunSummaryData =>
    stopNote ? { ...data, stopNote, tone: data.tone === 'ok' || data.tone === 'neutral' ? 'warn' : data.tone } : data

  const stepLoad = s.step_load
  if (stepLoad) {
    const failed = stepLoad.steps.find((st) => !st.passed)
    const first = stepLoad.steps[0]
    const data = {
      ...filled,
      ceilingRps: stepLoad.ceiling_rps,
      firstStepRate: first?.target_rate ?? null,
      failStep: failed ? { targetRate: failed.target_rate, errorRate: failed.error_rate, p95Ms: failed.p95_ms } : null,
    }
    if (stepLoad.ceiling_rps === null) return lift({ ...data, kind: 'stepNone', tone: 'bad' })
    if (stepLoad.ceiling_is_lower_bound) return lift({ ...data, kind: 'stepLowerBound', tone: 'ok' })
    return lift({ ...data, kind: 'stepCeiling', tone: 'ok' })
  }

  if (s.requests > 0 && s.errors >= s.requests) return lift({ ...filled, kind: 'allFailed', tone: 'bad' })

  if (run.slo_met === false) {
    const goalP95 = s.slo?.p95_ms ?? null
    const goalErr = s.slo?.max_error_rate ?? null
    return lift({
      ...filled,
      kind: 'goalMissed',
      tone: 'bad',
      missP95: goalP95 !== null && s.latency_ms.p95 > goalP95 ? { value: s.latency_ms.p95, target: goalP95 } : null,
      missErrors: goalErr !== null && s.error_rate > goalErr ? { value: s.error_rate, target: goalErr } : null,
    })
  }

  if (s.error_rate >= ERROR_GUIDE_WARN) {
    return lift({ ...filled, kind: 'withErrors', tone: s.error_rate >= ERROR_GUIDE_BAD ? 'bad' : 'warn' })
  }
  return lift({ ...filled, kind: 'ok', tone: 'ok' })
}
