<script setup lang="ts">
// Дашборд сайта: stat-панели, графики по запускам за период, аннотации, алерты.

import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { runsApi, scenariosApi, sitesApi } from '@/api/endpoints'
import type {
  AlertOut,
  AnnotationOut,
  MetricPoint,
  RunDetailOut,
  ScenarioOut,
  SiteMetricsOut,
  SiteSummaryOut,
} from '@/api/types'
import type { ChartMark } from '@/charts/annotations'
import { useChartTheme } from '@/charts/useChartTheme'
import EmptyState from '@/components/EmptyState.vue'
import ErrorMessage from '@/components/ErrorMessage.vue'
import Icon from '@/components/Icon.vue'
import MetricChart, { type SeriesDef } from '@/components/MetricChart.vue'
import Panel from '@/components/Panel.vue'
import Skeleton from '@/components/Skeleton.vue'
import StatPanel, { type StatLevel } from '@/components/StatPanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import TimeRangePicker from '@/components/TimeRangePicker.vue'
import RegressionFindings from '@/components/RegressionFindings.vue'
import SiteVerdict from '@/components/SiteVerdict.vue'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useResource } from '@/composables/useResource'
import { REFRESH_MS, REFRESH_OPTIONS, type RefreshKey, useTimeRange } from '@/composables/useTimeRange'
import { tk } from '@/i18n'
import { deriveHealth, ERROR_GUIDE_WARN } from '@/utils/siteHealth'
import { ALERT_TYPE_KEYS } from '@/i18n/labels'
import HelpHint from '@/components/HelpHint.vue'
import RunMarks from '@/components/RunMarks.vue'
import RunSourceLabel from '@/components/RunSourceLabel.vue'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const fmt = useFormat()
const { codeText } = useErrorText()
const palette = useChartTheme()
const tr = useTimeRange()
const siteId = String(route.params.siteId)

const REFRESH_KEYS: Record<RefreshKey, string> = {
  off: tk('refresh.off'),
  '30s': tk('refresh.30s'),
  '1m': tk('refresh.1m'),
  '5m': tk('refresh.5m'),
}

const sites = useResource(() => sitesApi.list())
const site = useResource(() => sitesApi.get(siteId))

// Данные дашборда грузятся одним заходом; фоновые обновления не показывают скелетоны.
const summary = shallowRef<SiteSummaryOut | null>(null)
const metrics = shallowRef<SiteMetricsOut | null>(null)
const annotations = shallowRef<AnnotationOut[]>([])
const alerts = shallowRef<AlertOut[]>([])
const scenario = shallowRef<ScenarioOut | null>(null)
const lastRun = shallowRef<RunDetailOut | null>(null)
const stepRun = shallowRef<RunDetailOut | null>(null)
const loading = ref(true)
const refreshing = ref(false)
const error = ref<unknown>(null)
const scenarioCache = new Map<string, ScenarioOut | null>()
const runCache = new Map<string, RunDetailOut>()
let loadSeq = 0

async function cachedScenario(id: string | null | undefined): Promise<ScenarioOut | null> {
  if (!id) return null
  if (!scenarioCache.has(id)) {
    scenarioCache.set(id, await scenariosApi.get(id).catch(() => null))
  }
  return scenarioCache.get(id) ?? null
}

async function cachedRun(id: string | null | undefined): Promise<RunDetailOut | null> {
  if (!id) return null
  const known = runCache.get(id)
  if (known) return known
  const run = await runsApi.get(id).catch(() => null)
  if (run) runCache.set(id, run)
  return run
}

async function load(silent = false): Promise<void> {
  const seq = ++loadSeq
  tr.touch()
  if (silent) refreshing.value = true
  else loading.value = true
  const from = tr.range.value.from.toISOString()
  const to = tr.range.value.to.toISOString()
  try {
    const [s, m, a, al] = await Promise.all([
      sitesApi.summary(siteId, tr.periodDays.value),
      sitesApi.metrics(siteId, from, to),
      sitesApi.annotations(siteId, from, to),
      sitesApi.alerts(siteId, 'open'),
    ])
    // Запуск со ступенчатым профилем — самый свежий в периоде с найденным потолком.
    const stepPoint = [...m.points].reverse().find((p) => p.ceiling_rps !== null)
    const [sc, last, step] = await Promise.all([
      cachedScenario(s.last_run?.scenario_id),
      cachedRun(s.last_run?.id),
      cachedRun(stepPoint?.run_id),
    ])
    if (seq !== loadSeq) return
    summary.value = s
    metrics.value = m
    annotations.value = a
    alerts.value = al
    scenario.value = sc
    lastRun.value = last
    stepRun.value = step?.summary?.step_load ? step : last?.summary?.step_load ? last : null
    error.value = null
  } catch (err) {
    if (seq === loadSeq) error.value = err
  } finally {
    if (seq === loadSeq) {
      loading.value = false
      refreshing.value = false
    }
  }
}

watch(
  () => [tr.rangeKey.value, route.query.from, route.query.to],
  () => void load(),
  { immediate: true },
)

// Автообновление: интервал из URL, вкладка в фоне не дёргает API.
let timer: number | undefined
watch(
  tr.refreshKey,
  (key) => {
    window.clearInterval(timer)
    const ms = REFRESH_MS[key]
    if (ms) {
      timer = window.setInterval(() => {
        if (document.visibilityState === 'visible') void load(true)
      }, ms)
    }
  },
  { immediate: true },
)
onBeforeUnmount(() => window.clearInterval(timer))

function switchSite(event: Event): void {
  const id = (event.target as HTMLSelectElement).value
  if (id && id !== siteId) void router.push({ path: `/sites/${id}/dashboard`, query: route.query })
}

// ---- stat-панели ----

const last = computed(() => summary.value?.last_run ?? null)
const sloP95 = computed(() => scenario.value?.slo_p95_ms ?? null)
const sloErr = computed(() => scenario.value?.slo_max_error_rate ?? null)

// Последний запуск ступенчатый, если у него есть результат по ступеням.
const lastIsStepLoad = computed(() => Boolean(lastRun.value?.summary?.step_load))

// Один расчёт уровней на плитки и вердикт.
const health = computed(() =>
  deriveHealth({
    p95Ms: last.value?.metrics?.latency_p95_ms,
    errorRate: last.value?.metrics?.error_rate,
    apdex: last.value?.metrics?.apdex,
    sloMetPct: summary.value?.slo_met_pct,
    sloP95Ms: sloP95.value,
    sloErrorRate: sloErr.value,
    stepLoad: lastIsStepLoad.value,
  }),
)

// Обычный (не ступенчатый) тест периода: из него вердикту можно брать p95 и долю ошибок.
const ordinaryRun = computed(() => {
  const lastId = last.value?.id
  const point = [...points.value].reverse().find((p) => p.ceiling_rps === null && p.run_id !== lastId)
  return point ? { p95Ms: point.latency_p95_ms, errorRate: point.error_rate } : null
})

// Подпись периода для счётчика запусков: дни — только если диапазон кратен суткам.
const wholeDays = computed(() => {
  const ms = tr.range.value.to.getTime() - tr.range.value.from.getTime()
  return ms >= 86400_000 && Math.abs(ms / 86400_000 - Math.round(ms / 86400_000)) < 0.01
})

const LEVEL_KEYS: Record<StatLevel, string> = {
  ok: tk('stat.level.ok'),
  warn: tk('stat.level.warn'),
  bad: tk('stat.level.bad'),
  neutral: tk('stat.level.neutral'),
}

// Ряды по запускам периода для мини-графиков плиток (точки идут от старых к новым).
const sparks = computed(() => {
  const pts = metrics.value?.points ?? []
  const present = (values: (number | null)[]): number[] => values.filter((v): v is number => v !== null)
  return {
    p95: pts.map((p) => p.latency_p95_ms),
    error: pts.map((p) => p.error_rate),
    rps: pts.map((p) => p.rps),
    apdex: present(pts.map((p) => p.apdex)),
    ceiling: present(pts.map((p) => p.ceiling_rps)),
  }
})

const stats = computed(() => {
  const m = last.value?.metrics
  const s = summary.value
  const h = health.value
  const ceiling = s?.ceiling_rps ?? null
  return [
    {
      title: t('stat.p95'),
      help: t('hint.stat.p95'),
      value: fmt.ms(m?.latency_p95_ms),
      level: h.p95,
      hint: sloP95.value !== null ? t('stat.sloTarget', { value: fmt.ms(sloP95.value) }) : t('stat.noSlo'),
      series: sparks.value.p95,
    },
    {
      title: t('stat.errorRate'),
      help: t('hint.stat.errorRate'),
      value: fmt.percent(m?.error_rate),
      level: h.error,
      hint: lastIsStepLoad.value
        ? t('stat.stepLoadErrors')
        : sloErr.value !== null
          ? t('stat.sloTarget', { value: fmt.percent(sloErr.value) })
          : t('stat.noSloGuide', { value: fmt.percent(ERROR_GUIDE_WARN) }),
      series: sparks.value.error,
    },
    {
      title: t('stat.rps'),
      help: t('hint.stat.rps'),
      value: fmt.rps(m?.rps),
      level: 'neutral' as StatLevel,
      hint: m ? t('stat.requestsCount', { n: fmt.num(m.requests, 0) }) : '',
      series: sparks.value.rps,
    },
    {
      title: t('stat.apdex'),
      help: t('hint.stat.apdex'),
      value: m?.apdex === null || m?.apdex === undefined ? fmt.dash.value : fmt.num(m.apdex, 2),
      level: h.apdex,
      hint: scenario.value ? t('stat.apdexT', { value: fmt.ms(scenario.value.apdex_t_ms) }) : '',
      series: sparks.value.apdex,
    },
    {
      title: t('stat.sloPct'),
      help: t('hint.stat.slo'),
      value: fmt.percentValue(s?.slo_met_pct),
      level: h.sloPct,
      hint: s
        ? wholeDays.value
          ? t('stat.runsInDays', { n: s.runs_in_period, days: s.period_days }, s.runs_in_period)
          : t('stat.runsInPeriod', { n: s.runs_in_period }, s.runs_in_period)
        : '',
      series: undefined,
    },
    {
      title: t('stat.ceiling'),
      help: t('hint.stat.ceiling'),
      value:
        ceiling === null
          ? fmt.dash.value
          : s?.ceiling_is_lower_bound
            ? t('stat.atLeast', { value: fmt.rps(ceiling) })
            : fmt.rps(ceiling),
      level: 'neutral' as StatLevel,
      hint: s?.ceiling_is_lower_bound ? t('stat.ceilingLowerBound') : t('stat.ceilingHint'),
      series: sparks.value.ceiling,
    },
  ]
})

// ---- графики ----

const points = computed<MetricPoint[]>(() => metrics.value?.points ?? [])
const xs = computed(() => points.value.map((p) => new Date(p.started_at).getTime()))
const xMin = computed(() => tr.range.value.from.getTime())
const xMax = computed(() => tr.range.value.to.getTime())
const saturatedCount = computed(() => points.value.filter((p) => p.generator_saturated).length)
const regressionPoints = computed(() => points.value.filter((p) => p.regression_detected))

function series(pick: (p: MetricPoint) => number | null): { x: number; y: number | null }[] {
  return points.value.map((p, i) => ({ x: xs.value[i] ?? 0, y: pick(p) }))
}

const marks = computed<ChartMark[]>(() => {
  const p = palette.value
  const list: ChartMark[] = annotations.value.map((a) => ({
    x: new Date(a.at).getTime(),
    color: a.kind === 'deploy' ? p.deploy : p.comment,
    label: a.label,
    dashed: a.kind === 'comment',
  }))
  for (const point of regressionPoints.value) {
    list.push({
      x: new Date(point.started_at).getTime(),
      color: p.regression,
      shape: 'diamond',
      dashed: true,
    })
  }
  return list
})

const latencySeries = computed<SeriesDef[]>(() => {
  const p = palette.value
  const s = p.series
  const warnPoints = points.value.map((pt) => (pt.generator_saturated ? p.warning : (s[1] ?? '')))
  const styles = points.value.map((pt) => (pt.generator_saturated ? 'triangle' : 'circle') as 'triangle' | 'circle')
  const radius = points.value.map((pt) => (pt.generator_saturated ? 5 : 2))
  const list: SeriesDef[] = [
    { label: t('charts.p50'), data: series((pt) => pt.latency_p50_ms), color: s[0] ?? '' },
    {
      label: t('charts.p95'),
      data: series((pt) => pt.latency_p95_ms),
      color: s[1] ?? '',
      pointColors: warnPoints,
      pointStyles: styles,
      pointRadius: radius,
    },
    { label: t('charts.p99'), data: series((pt) => pt.latency_p99_ms), color: s[3] ?? '' },
  ]
  if (sloP95.value !== null) {
    list.push({
      label: t('charts.sloLine', { value: fmt.ms(sloP95.value) }),
      data: [
        { x: xMin.value, y: sloP95.value },
        { x: xMax.value, y: sloP95.value },
      ],
      color: p.slo,
      dashed: true,
    })
  }
  return list
})

const rpsSeries = computed<SeriesDef[]>(() => [
  { label: t('charts.rps'), data: series((pt) => pt.rps), color: palette.value.series[0] ?? '' },
  {
    label: t('charts.errorRate'),
    data: series((pt) => pt.error_rate),
    color: palette.value.error,
    axis: 'y2',
  },
])

const CODE_CLASSES = ['2', '3', '4', '5'] as const
const codeSeries = computed<SeriesDef[]>(() => {
  const p = palette.value
  const colors: Record<(typeof CODE_CLASSES)[number], string> = {
    '2': p.success,
    '3': p.info,
    '4': p.warning,
    '5': p.error,
  }
  return CODE_CLASSES.map((cls) => ({
    label: t('charts.codeClass', { cls }),
    data: series((pt) =>
      Object.entries(pt.status_codes)
        .filter(([code]) => code.startsWith(cls))
        .reduce((sum, [, count]) => sum + count, 0),
    ),
    color: colors[cls],
    type: 'bar' as const,
    stack: 'codes',
  }))
})

const TIMING_PARTS = [
  { key: 'dns_ms', label: tk('charts.timing.dns'), hint: tk('hint.timing.dns'), color: 0 },
  { key: 'connect_ms', label: tk('charts.timing.connect'), hint: tk('hint.timing.connect'), color: 5 },
  { key: 'tls_ms', label: tk('charts.timing.tls'), hint: tk('hint.timing.tls'), color: 3 },
  { key: 'ttfb_ms', label: tk('charts.timing.ttfb'), hint: tk('hint.timing.ttfb'), color: 1 },
  { key: 'transfer_ms', label: tk('charts.timing.transfer'), hint: tk('hint.timing.transfer'), color: 2 },
] as const

const timingSeries = computed<SeriesDef[]>(() =>
  TIMING_PARTS.map((part) => ({
    label: t(part.label),
    data: series((pt) => pt.timings[part.key] ?? 0),
    color: palette.value.series[part.color] ?? '',
    type: 'bar' as const,
    stack: 'timings',
  })),
)

const steps = computed(() => lastRun.value?.summary?.steps ?? [])
const stepSeries = computed<SeriesDef[]>(() => {
  const s = palette.value.series
  return [
    { label: t('charts.p50'), data: steps.value.map((st) => st.latency_ms.p50), color: s[0] ?? '', type: 'bar' },
    { label: t('charts.p95'), data: steps.value.map((st) => st.latency_ms.p95), color: s[1] ?? '', type: 'bar' },
    { label: t('charts.p99'), data: steps.value.map((st) => st.latency_ms.p99), color: s[3] ?? '', type: 'bar' },
  ]
})

const stepLoad = computed(() => stepRun.value?.summary?.step_load ?? null)
const stepLoadLabels = computed(() =>
  (stepLoad.value?.steps ?? []).map((st) => t('charts.stepN', { n: st.step + 1 })),
)
const stepLoadSeries = computed<SeriesDef[]>(() => {
  const sl = stepLoad.value
  if (!sl) return []
  const p = palette.value
  const list: SeriesDef[] = [
    {
      label: t('charts.achievedRps'),
      data: sl.steps.map((st) => st.rps),
      color: p.series[0] ?? '',
      type: 'bar',
      pointColors: sl.steps.map((st) => (st.passed ? (p.series[0] ?? '') : p.error)),
    },
    {
      label: t('charts.targetRps'),
      data: sl.steps.map((st) => st.target_rate),
      color: p.muted,
      type: 'line',
      dashed: true,
    },
    {
      label: t('charts.errorRate'),
      data: sl.steps.map((st) => st.error_rate),
      color: p.error,
      type: 'line',
      axis: 'y2',
    },
  ]
  if (sl.ceiling_rps !== null) {
    list.push({
      label: t('charts.ceilingLine', { value: fmt.rps(sl.ceiling_rps) }),
      data: sl.steps.map(() => sl.ceiling_rps),
      color: p.slo,
      type: 'line',
      dashed: true,
    })
  }
  return list
})

const recentRuns = computed(() => [...points.value].reverse().slice(0, 10))
const hasData = computed(() => points.value.length > 0)
const msFormat = (v: number) => fmt.ms(v)
const pctFormat = (v: number) => fmt.percent(v)
const rpsFormat = (v: number) => fmt.rps(v)
const intFormat = (v: number) => fmt.num(v, 0)

function alertRegression(alert: AlertOut) {
  const reg = alert.details?.regression
  return reg && typeof reg === 'object' ? (reg as SiteSummaryOut['regression']) : null
}
</script>

<template>
  <Teleport to="#topbar-controls" defer>
    <label class="sr-only" for="site-select">{{ t('dashboard.site') }}</label>
    <select id="site-select" name="site" class="select site-select" :value="siteId" :title="t('dashboard.site')" :aria-label="t('dashboard.site')" @change="switchSite">
      <option v-if="!sites.data.value" :value="siteId">{{ site.data.value?.name ?? t('common.loading') }}</option>
      <option v-for="s in sites.data.value?.items ?? []" :key="s.id" :value="s.id">{{ s.name }}</option>
    </select>
    <TimeRangePicker
      :range-key="tr.rangeKey.value"
      :from="tr.range.value.from"
      :to="tr.range.value.to"
      @preset="tr.setPreset"
      @custom="tr.setCustom"
    />
    <button
      type="button"
      class="btn btn-icon"
      :aria-label="t('dashboard.refresh')"
      :title="t('dashboard.refresh')"
      :disabled="loading || refreshing"
      @click="load()"
    >
      <Icon name="refresh" :class="{ spin: refreshing }" />
    </button>
    <label class="sr-only" for="refresh-select">{{ t('refresh.label') }}</label>
    <select
      id="refresh-select"
      name="refresh"
      class="select refresh-select"
      :value="tr.refreshKey.value"
      :title="t('refresh.label')"
      :aria-label="t('refresh.label')"
      @change="tr.setRefresh(($event.target as HTMLSelectElement).value as RefreshKey)"
    >
      <option v-for="key in REFRESH_OPTIONS" :key="key" :value="key">{{ t(REFRESH_KEYS[key]) }}</option>
    </select>
  </Teleport>

  <div class="page dashboard">
    <ErrorMessage v-if="error" :error="error" retry @retry="load()" />

    <SiteVerdict
      v-if="!error || summary"
      :site-id="siteId"
      :summary="summary"
      :verified="site.data.value ? site.data.value.verification_status === 'verified' : null"
      :health="health"
      :step-load="lastIsStepLoad"
      :ordinary="ordinaryRun"
    />

    <div v-for="alert in alerts" :key="alert.id" class="callout callout-error alert-banner" role="alert">
      <Icon name="warning" />
      <div class="stack-sm grow">
        <div class="row-between">
          <strong>{{ t(ALERT_TYPE_KEYS[alert.type]) }}</strong>
          <span class="small muted">{{ t('alerts.openedAt', { date: fmt.dateTime(alert.opened_at) }) }}</span>
        </div>
        <RegressionFindings v-if="alertRegression(alert)" :regression="alertRegression(alert)" compact />
        <span v-if="typeof alert.details?.error === 'string'" class="small">{{ codeText(alert.details.error) }}</span>
        <RouterLink v-if="alert.run_id" :to="`/runs/${alert.run_id}`" class="small">{{ t('alerts.openRun') }}</RouterLink>
      </div>
    </div>

    <p v-if="saturatedCount" class="callout callout-warning small">
      <Icon name="warning" :size="14" />
      {{ t('dashboard.saturatedRuns', { n: saturatedCount }, saturatedCount) }}
    </p>
    <p v-if="metrics?.truncated" class="callout callout-info small">{{ t('dashboard.truncated') }}</p>

    <div class="panel-grid">
      <StatPanel
        v-for="stat in stats"
        :key="stat.title"
        class="span-2"
        :title="stat.title"
        :value="stat.value"
        :level="stat.level"
        :level-text="t(LEVEL_KEYS[stat.level])"
        :hint="stat.hint"
        :help="stat.help"
        :series="stat.series"
        :loading="loading && !summary"
      />
    </div>

    <RegressionFindings
      v-if="summary?.regression?.detected && !alerts.some((a) => a.type === 'regression')"
      :regression="summary.regression"
      class="callout callout-error"
    />

    <div class="panel-grid">
      <Panel :title="t('charts.latencyTitle')" :hint="t('hint.dashboard.latency')" class="span-6">
        <Skeleton v-if="loading && !metrics" :height="220" />
        <EmptyState v-else-if="!hasData" :title="t('dashboard.noData')" :text="t('dashboard.noDataText')" compact />
        <MetricChart
          v-else
          :series="latencySeries"
          :marks="marks"
          :x-min="xMin"
          :x-max="xMax"
          :y-format="msFormat"
          :label="t('charts.latencyTitle')"
        />
      </Panel>
      <Panel :title="t('charts.rpsTitle')" :hint="t('hint.dashboard.rps')" class="span-6">
        <Skeleton v-if="loading && !metrics" :height="220" />
        <EmptyState v-else-if="!hasData" :title="t('dashboard.noData')" compact />
        <MetricChart
          v-else
          :series="rpsSeries"
          :marks="marks"
          :x-min="xMin"
          :x-max="xMax"
          :y-format="rpsFormat"
          :y2-format="pctFormat"
          :label="t('charts.rpsTitle')"
        />
      </Panel>
      <Panel :title="t('charts.codesTitle')" :hint="t('hint.dashboard.codes')" class="span-6">
        <Skeleton v-if="loading && !metrics" :height="220" />
        <EmptyState v-else-if="!hasData" :title="t('dashboard.noData')" compact />
        <MetricChart
          v-else
          kind="bar"
          stacked
          :series="codeSeries"
          :marks="marks"
          :x-min="xMin"
          :x-max="xMax"
          :y-format="intFormat"
          :label="t('charts.codesTitle')"
        />
      </Panel>
      <Panel :title="t('charts.timingsTitle')" :hint="t('hint.stat.timings')" :description="t('charts.timingsHint')" class="span-6">
        <Skeleton v-if="loading && !metrics" :height="220" />
        <EmptyState v-else-if="!hasData" :title="t('dashboard.noData')" compact />
        <MetricChart
          v-else
          kind="bar"
          stacked
          :series="timingSeries"
          :marks="marks"
          :x-min="xMin"
          :x-max="xMax"
          :y-format="msFormat"
          :label="t('charts.timingsTitle')"
        />
        <div class="row small">
          <span v-for="part in TIMING_PARTS" :key="part.key">{{ t(part.label) }} <HelpHint compact :term="t(part.label)" :text="t(part.hint)" /></span>
        </div>
      </Panel>
      <div v-if="marks.length" class="span-12 marks-legend small muted" :aria-label="t('charts.marksLegend')">
        <HelpHint compact :term="t('charts.marksLegend')" :text="t('hint.dashboard.marks')" />
        <span class="legend-item"><span class="swatch deploy" />{{ t('charts.markDeploy') }}</span>
        <span class="legend-item"><span class="swatch comment" />{{ t('charts.markComment') }}</span>
        <span class="legend-item"><span class="swatch regression" />{{ t('charts.markRegression') }}</span>
        <span class="legend-item"><span class="swatch saturated" />{{ t('charts.markSaturated') }}</span>
        <ul class="annotation-list">
          <li v-for="a in annotations" :key="a.id">{{ fmt.dateTimeShort(a.at) }} — {{ a.label }}</li>
        </ul>
      </div>
      <Panel :title="t('charts.stepsTitle')" :hint="t('hint.dashboard.steps')" :description="lastRun ? t('charts.fromLastRun') : undefined" class="span-6">
        <Skeleton v-if="loading && !summary" :height="220" />
        <EmptyState v-else-if="!steps.length" :title="t('dashboard.noData')" compact />
        <MetricChart
          v-else
          kind="bar"
          x-type="category"
          :labels="steps.map((s) => s.name)"
          :series="stepSeries"
          :y-format="msFormat"
          :label="t('charts.stepsTitle')"
        />
      </Panel>
      <Panel :title="t('charts.stepLoadTitle')" :hint="t('hint.dashboard.stepLoad')" class="span-6">
        <template v-if="stepRun" #actions>
          <RouterLink :to="`/runs/${stepRun.id}`" class="small">{{ fmt.dateTimeShort(stepRun.started_at) }}</RouterLink>
        </template>
        <Skeleton v-if="loading && !summary" :height="220" />
        <EmptyState v-else-if="!stepLoad" :title="t('charts.noStepLoad')" :text="t('charts.noStepLoadText')" compact>
          <RouterLink :to="`/sites/${siteId}/scenarios/new`" class="btn btn-primary">{{ t('site.newScenario') }}</RouterLink>
        </EmptyState>
        <template v-else>
          <p v-if="stepRun?.generator_saturated" class="callout callout-warning small sat">
            {{ t('run.saturatedWarning') }}
          </p>
          <MetricChart
            kind="bar"
            x-type="category"
            :labels="stepLoadLabels"
            :series="stepLoadSeries"
            :y-format="rpsFormat"
            :y2-format="pctFormat"
            :label="t('charts.stepLoadTitle')"
          />
        </template>
      </Panel>

      <Panel :title="t('dashboard.recentRuns')" :hint="t('hint.dashboard.recentRuns')" class="span-12" flush>
        <template #actions>
          <RouterLink :to="`/sites/${siteId}/runs`" class="btn btn-sm">{{ t('dashboard.allRuns') }}</RouterLink>
        </template>
        <div v-if="loading && !metrics" class="pad"><Skeleton :lines="4" /></div>
        <EmptyState v-else-if="!recentRuns.length" :title="t('dashboard.noData')" :text="t('dashboard.noDataText')" compact>
          <RouterLink :to="`/sites/${siteId}#run-now`" class="btn btn-primary">{{ t('runNow.start') }}</RouterLink>
        </EmptyState>
        <div v-else class="table-wrap">
          <table class="table">
            <caption class="sr-only">{{ t('dashboard.recentRuns') }}</caption>
            <thead>
              <tr>
                <th scope="col">
                  {{ t('runs.columns.started') }}
                  <HelpHint compact :term="t('runs.columns.started')" :text="t('hint.runs.started')" />
                </th>
                <th scope="col">
                  {{ t('runs.columns.source') }}
                  <HelpHint compact :term="t('runs.columns.source')" :text="t('hint.runs.source')" />
                </th>
                <th scope="col" class="num">
                  {{ t('runs.columns.p95') }}
                  <HelpHint compact :term="t('runs.columns.p95')" :text="t('hint.runs.p95')" />
                </th>
                <th scope="col" class="num">
                  {{ t('runs.columns.rps') }}
                  <HelpHint compact :term="t('runs.columns.rps')" :text="t('hint.runs.rps')" />
                </th>
                <th scope="col" class="num">
                  {{ t('runs.columns.errorRate') }}
                  <HelpHint compact :term="t('runs.columns.errorRate')" :text="t('hint.runs.errorRate')" />
                </th>
                <th scope="col">
                  {{ t('runs.columns.flags') }}
                  <HelpHint compact :term="t('runs.columns.flags')" :text="t('hint.runs.flags')" />
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="p in recentRuns" :key="p.run_id">
                <td><RouterLink :to="`/runs/${p.run_id}`">{{ fmt.dateTime(p.started_at) }}</RouterLink></td>
                <td><RunSourceLabel :source="p.source" /><span v-if="p.label" class="muted">, {{ p.label }}</span></td>
                <td class="num">{{ fmt.ms(p.latency_p95_ms) }}</td>
                <td class="num">{{ fmt.rps(p.rps) }}</td>
                <td class="num">{{ fmt.percent(p.error_rate) }}</td>
                <td>
                  <div class="row marks">
                    <RunMarks :saturated="p.generator_saturated" :regression="p.regression_detected" :slo-met="p.slo_met" />
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
    <p v-if="last" class="small muted last-run">
      {{ t('dashboard.lastRun') }}
      <RouterLink :to="`/runs/${last.id}`">{{ fmt.dateTime(last.finished_at) }}</RouterLink>
      <StatusBadge kind="run" :status="last.status" />
    </p>
  </div>
</template>

<style scoped>
.last-run {
  margin-top: var(--space-3);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1) var(--space-2);
}

.last-run a {
  white-space: nowrap;
}

.marks {
  flex-wrap: nowrap;
}

.site-select {
  width: auto;
  max-width: 220px;
}

.refresh-select {
  width: auto;
}

.alert-banner {
  align-items: flex-start;
}

.alert-banner :deep(.icon) {
  color: var(--error);
  margin-top: 2px;
}

.grow {
  flex: 1;
  gap: 4px;
}

.pad {
  padding: var(--space-3);
}

.sat {
  margin-bottom: var(--space-2);
}

.marks-legend {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1) var(--space-3);
  align-items: center;
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.swatch {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 2px;
}

.swatch.deploy {
  background: var(--chart-annotation-deploy);
}

.swatch.comment {
  background: var(--chart-annotation-comment);
}

.swatch.regression {
  background: var(--chart-annotation-regression);
  transform: rotate(45deg) scale(0.8);
}

.swatch.saturated {
  width: 0;
  height: 0;
  border-left: 5px solid transparent;
  border-right: 5px solid transparent;
  border-bottom: 9px solid var(--warning);
  border-radius: 0;
}

.annotation-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 2px var(--space-3);
  flex-basis: 100%;
}

.spin {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
