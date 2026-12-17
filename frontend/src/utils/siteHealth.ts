// Уровни плиток дашборда и тон вердикта считаются здесь одной функцией,
// чтобы вердикт не мог противоречить плиткам.

export type HealthLevel = 'ok' | 'warn' | 'bad' | 'neutral'

export interface HealthInput {
  p95Ms: number | undefined
  errorRate: number | undefined
  apdex: number | null | undefined
  sloMetPct: number | null | undefined
  /** Цели из SLO сценария; null — цель не задана. */
  sloP95Ms: number | null
  sloErrorRate: number | null
  /** Последний запуск ступенчатый: его ошибки и p95 включают намеренно перегруженную ступень. */
  stepLoad: boolean
}

export interface SiteHealth {
  p95: HealthLevel
  error: HealthLevel
  apdex: HealthLevel
  sloPct: HealthLevel
  /** Худший из уровней плиток; neutral, если ни одна плитка не оценена. */
  worst: HealthLevel
}

const RANK: Record<HealthLevel, number> = { neutral: 0, ok: 1, warn: 2, bad: 3 }

/** Уровень по цели: до 80 % цели — норма, до цели — близко, выше — превышено. Без цели — нейтрально. */
function againstTarget(value: number | undefined, target: number | null, okShare: number): HealthLevel {
  if (value === undefined || target === null) return 'neutral'
  if (value <= target * okShare) return 'ok'
  return value <= target ? 'warn' : 'bad'
}

/** Общий ориентир по ошибкам, когда цель не задана: это не цель пользователя. */
export const ERROR_GUIDE_WARN = 0.01
export const ERROR_GUIDE_BAD = 0.05

function errorLevel(rate: number | undefined, target: number | null): HealthLevel {
  if (target !== null) return againstTarget(rate, target, 0.5)
  if (rate === undefined) return 'neutral'
  if (rate >= ERROR_GUIDE_BAD) return 'bad'
  return rate >= ERROR_GUIDE_WARN ? 'warn' : 'neutral'
}

function apdexLevel(value: number | null | undefined): HealthLevel {
  if (value === null || value === undefined) return 'neutral'
  if (value >= 0.85) return 'ok'
  return value >= 0.7 ? 'warn' : 'bad'
}

function sloPctLevel(value: number | null | undefined): HealthLevel {
  if (value === null || value === undefined) return 'neutral'
  if (value >= 99) return 'ok'
  return value >= 90 ? 'warn' : 'bad'
}

export function deriveHealth(input: HealthInput): SiteHealth {
  // В ступенчатом тесте общие p95, ошибки и Apdex включают намеренно перегруженную ступень.
  const p95 = input.stepLoad ? 'neutral' : againstTarget(input.p95Ms, input.sloP95Ms, 0.8)
  const error = input.stepLoad ? 'neutral' : errorLevel(input.errorRate, input.sloErrorRate)
  const apdex = input.stepLoad ? 'neutral' : apdexLevel(input.apdex)
  const sloPct = sloPctLevel(input.sloMetPct)
  const worst = [p95, error, apdex, sloPct].reduce<HealthLevel>(
    (acc, level) => (RANK[level] > RANK[acc] ? level : acc),
    'neutral',
  )
  return { p95, error, apdex, sloPct, worst }
}

// ---- вердикт ----

export type VerdictState =
  | 'notVerified'
  | 'noRuns'
  | 'failed'
  | 'running'
  | 'cancelled'
  | 'noMetrics'
  | 'sloMissed'
  | 'regression'
  | 'capacity'

export interface VerdictInput {
  /** null — статус владения ещё не загружен. */
  verified: boolean | null
  runsInPeriod: number
  /** Последний завершённый запуск; null, если запусков нет. */
  last: {
    status: string
    sloMet: boolean | null
    hasMetrics: boolean
    p95Ms: number
    errorRate: number
  } | null
  /** Регрессия последнего запуска; старый алерт сюда не попадает. */
  regression: { p95Now: number | null; p95Baseline: number | null } | null
  stepLoad: boolean
  ceilingRps: number | null
  ceilingIsLowerBound: boolean
  /** Показатели обычного теста периода, если он был. */
  ordinary: { p95Ms: number; errorRate: number } | null
  /** Худший уровень плиток дашборда. */
  worstTile: HealthLevel
}

export interface Verdict {
  state: VerdictState
  tone: HealthLevel
  input: VerdictInput
}

const STATE_TONE: Record<VerdictState, HealthLevel> = {
  notVerified: 'warn',
  noRuns: 'neutral',
  failed: 'bad',
  running: 'neutral',
  cancelled: 'neutral',
  noMetrics: 'neutral',
  sloMissed: 'bad',
  regression: 'warn',
  capacity: 'ok',
}

function verdictState(v: VerdictInput): VerdictState {
  if (v.runsInPeriod === 0 || !v.last || !v.verified) return v.verified ? 'noRuns' : 'notVerified'
  const last = v.last
  if (last.status === 'failed') return 'failed'
  if (last.status === 'queued' || last.status === 'running') return 'running'
  if (last.status === 'cancelled') return 'cancelled'
  if (!last.hasMetrics) return 'noMetrics'
  if (last.sloMet === false) return 'sloMissed'
  if (v.regression) return 'regression'
  return 'capacity'
}

/**
 * Состояние и тон вердикта. Порядок: нет запусков или сайт не подтверждён, ошибка запуска,
 * невыполненный SLO, регрессия, обычная фраза. Тон не мягче худшей плитки.
 */
export function deriveVerdict(input: VerdictInput): Verdict {
  const state = verdictState(input)
  const base = STATE_TONE[state]
  const tile = input.worstTile
  const tone = (tile === 'warn' || tile === 'bad') && RANK[tile] > RANK[base] ? tile : base
  return { state, tone, input }
}
