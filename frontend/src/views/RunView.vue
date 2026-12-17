<script setup lang="ts">
// Страница запуска: сводка, вердикт SLO, регрессии, графики, шаги, ошибки, коды, ступени, экспорт.

import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { runsApi, scenariosApi } from '@/api/endpoints'
import type { ScenarioOut } from '@/api/types'
import { useChartTheme } from '@/charts/useChartTheme'
import EmptyState from '@/components/EmptyState.vue'
import ErrorMessage from '@/components/ErrorMessage.vue'
import Icon from '@/components/Icon.vue'
import MetricChart, { type SeriesDef } from '@/components/MetricChart.vue'
import Panel from '@/components/Panel.vue'
import RegressionFindings from '@/components/RegressionFindings.vue'
import RunSummary from '@/components/RunSummary.vue'
import Skeleton from '@/components/Skeleton.vue'
import StatPanel from '@/components/StatPanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useResource } from '@/composables/useResource'
import { tk } from '@/i18n'
import { STOP_REASON_KEYS } from '@/i18n/labels'
import { useCurrentSiteStore } from '@/stores/currentSite'
import { usePreferencesStore } from '@/stores/preferences'
import { useToastStore } from '@/stores/toasts'
import HelpHint from '@/components/HelpHint.vue'
import HintBadge from '@/components/HintBadge.vue'
import RunSourceLabel from '@/components/RunSourceLabel.vue'

const POLL_MS = 3000

const route = useRoute()
const { t } = useI18n()
const fmt = useFormat()
const { errorText, codeText } = useErrorText()
const palette = useChartTheme()
const prefs = usePreferencesStore()
const currentSite = useCurrentSiteStore()
const toasts = useToastStore()
const runId = String(route.params.runId)

const run = useResource(() => runsApi.get(runId))
watch(
  () => run.data.value?.site_id,
  (id) => currentSite.remember(id),
  { immediate: true },
)
const scenario = ref<ScenarioOut | null>(null)
const busy = ref<'cancel' | 'csv' | 'pdf' | null>(null)

const active = computed(() => run.data.value?.status === 'queued' || run.data.value?.status === 'running')

// Пока запуск в очереди или идёт — опрашиваем.
let timer: number | undefined
watch(active, (isActive) => {
  window.clearInterval(timer)
  if (isActive) timer = window.setInterval(() => void run.reload(true), POLL_MS)
}, { immediate: true })
onBeforeUnmount(() => window.clearInterval(timer))

watch(
  () => run.data.value?.scenario_id,
  async (id) => {
    if (id && scenario.value?.id !== id) scenario.value = await scenariosApi.get(id).catch(() => null)
  },
)

const summary = computed(() => run.data.value?.summary ?? null)
const series = computed(() => run.data.value?.series ?? [])

async function action(kind: 'cancel' | 'csv' | 'pdf'): Promise<void> {
  busy.value = kind
  try {
    if (kind === 'cancel') {
      if (!window.confirm(t('run.cancelConfirm'))) return
      await runsApi.cancel(runId)
      toasts.info(t('run.cancelRequested'))
      await run.reload(true)
    } else if (kind === 'csv') {
      await runsApi.exportCsv(runId)
    } else {
      await runsApi.reportPdf(runId, prefs.locale)
    }
  } catch (err) {
    toasts.error(errorText(err))
  } finally {
    busy.value = null
  }
}

const stats = computed(() => {
  const s = summary.value
  const m = run.data.value?.metrics
  return [
    { title: t('stat.requests'), help: t('hint.run.requests'), value: fmt.num(s?.requests ?? m?.requests, 0) },
    { title: t('stat.rps'), help: t('hint.stat.rps'), value: fmt.rps(s?.rps ?? m?.rps) },
    { title: t('stat.errorRate'), help: t('hint.stat.errorRate'), value: fmt.percent(s?.error_rate ?? m?.error_rate) },
    { title: t('stat.p50'), help: t('hint.stat.p50'), value: fmt.ms(s?.latency_ms.p50 ?? m?.latency_p50_ms) },
    { title: t('stat.p95'), help: t('hint.stat.p95'), value: fmt.ms(s?.latency_ms.p95 ?? m?.latency_p95_ms) },
    { title: t('stat.p99'), help: t('hint.stat.p99'), value: fmt.ms(s?.latency_ms.p99 ?? m?.latency_p99_ms) },
    { title: t('stat.apdex'), help: t('hint.stat.apdex'), value: s?.apdex === null || s?.apdex === undefined ? fmt.dash.value : fmt.num(s.apdex, 2) },
    { title: t('stat.duration'), help: t('hint.runs.duration'), value: fmt.seconds(s?.duration_sec) },
  ]
})

const xs = computed(() => series.value.map((p) => p.t))
const secFormat = (v: number) => fmt.seconds(v)
const msFormat = (v: number) => fmt.ms(v)
const rpsFormat = (v: number) => fmt.rps(v)
const numFormat = (v: number) => fmt.num(v, 1)

const p95Series = computed<SeriesDef[]>(() => {
  const list: SeriesDef[] = [
    {
      label: t('charts.p95'),
      data: series.value.map((p, i) => ({ x: xs.value[i] ?? 0, y: p.p95_ms })),
      color: palette.value.series[1] ?? '',
    },
  ]
  const slo = scenario.value?.slo_p95_ms
  if (slo && series.value.length) {
    list.push({
      label: t('charts.sloLine', { value: fmt.ms(slo) }),
      data: [
        { x: 0, y: slo },
        { x: xs.value[xs.value.length - 1] ?? 0, y: slo },
      ],
      color: palette.value.slo,
      dashed: true,
    })
  }
  return list
})

const rpsSeries = computed<SeriesDef[]>(() => [
  {
    label: t('charts.rps'),
    data: series.value.map((p, i) => ({ x: xs.value[i] ?? 0, y: p.rps })),
    color: palette.value.series[0] ?? '',
  },
  {
    label: t('charts.errorsPerSec'),
    data: series.value.map((p, i) => ({ x: xs.value[i] ?? 0, y: Math.round(p.rps * p.error_rate * 100) / 100 })),
    color: palette.value.error,
    axis: 'y2',
  },
])

const TIMING_ROWS = [
  { key: 'dns_ms', label: tk('charts.timing.dns'), hint: tk('hint.timing.dns') },
  { key: 'connect_ms', label: tk('charts.timing.connect'), hint: tk('hint.timing.connect') },
  { key: 'tls_ms', label: tk('charts.timing.tls'), hint: tk('hint.timing.tls') },
  { key: 'ttfb_ms', label: tk('charts.timing.ttfb'), hint: tk('hint.timing.ttfb') },
  { key: 'transfer_ms', label: tk('charts.timing.transfer'), hint: tk('hint.timing.transfer') },
  { key: 'ttfb_p95_ms', label: tk('charts.timing.ttfbP95'), hint: tk('hint.timing.ttfbP95') },
] as const

const statusCodes = computed(() =>
  Object.entries(summary.value?.status_codes ?? {}).sort(([a], [b]) => a.localeCompare(b)),
)
const totalCodes = computed(() => statusCodes.value.reduce((sum, [, n]) => sum + n, 0))

function codeTone(code: string): string {
  if (code.startsWith('2')) return 'badge-success'
  if (code.startsWith('3')) return 'badge-info'
  if (code.startsWith('4')) return 'badge-warning'
  return 'badge-error'
}

// В заголовках и фразах мощность целая: «около 50», а не «50,2»; точное число остаётся в таблице.
const roundRps = (value: number): number => (value >= 1 ? Math.round(value) : value)

const stepLoad = computed(() => summary.value?.step_load ?? null)
const stopReason = computed(() => {
  const reason = run.data.value?.stop_reason
  // Обычное завершение уже сказано в итоге выше.
  if (!reason || !['failed', 'cancelled'].includes(run.data.value?.status ?? '')) return null
  const key = STOP_REASON_KEYS[reason]
  return key ? t(key) : reason
})

const sloVerdict = computed(() => {
  const met = run.data.value?.slo_met
  if (met === true) return { tone: 'success', text: t('run.sloVerdictMet') }
  if (met === false) return { tone: 'error', text: t('run.sloVerdictMissed') }
  return { tone: 'info', text: t('run.sloVerdictNone') }
})
</script>

<template>
  <div class="page">
    <ErrorMessage v-if="run.error.value && !run.data.value" :error="run.error.value" retry @retry="run.reload()" />
    <Skeleton v-else-if="!run.data.value" :height="40" />
    <template v-else>
      <header class="page-header">
        <div class="stack-sm">
          <div class="row">
            <StatusBadge kind="run" :status="run.data.value.status" />
            <RunSourceLabel :source="run.data.value.source" badge />
            <strong v-if="run.data.value.label">{{ run.data.value.label }}</strong>
            <HintBadge
              v-if="run.data.value.cancel_requested && active"
              tone="warning"
              :label="t('run.cancelRequested')"
              :hint="t('hint.run.cancelRequested')"
            />
          </div>
          <dl class="dl">
            <dt>{{ t('run.scenario') }} <HelpHint compact :term="t('run.scenario')" :text="t('hint.runs.scenario')" /></dt>
            <dd>
              <RouterLink v-if="scenario" :to="`/scenarios/${scenario.id}/edit`">{{ scenario.name }}</RouterLink>
              <span v-else class="muted">{{ fmt.dash.value }}</span>
            </dd>
            <dt>
              {{ t('run.queuedAt') }}
              <HelpHint compact :term="t('run.queuedAt')" :text="t('hint.run.queuedAt')" />
            </dt>
            <dd class="num">{{ fmt.dateTime(run.data.value.queued_at) }}</dd>
            <dt>
              {{ t('run.startedAt') }}
              <HelpHint compact :term="t('run.startedAt')" :text="t('hint.run.startedAt')" />
            </dt>
            <dd class="num">{{ fmt.dateTime(run.data.value.started_at) }}</dd>
            <dt>
              {{ t('run.finishedAt') }}
              <HelpHint compact :term="t('run.finishedAt')" :text="t('hint.run.finishedAt')" />
            </dt>
            <dd class="num">{{ fmt.dateTime(run.data.value.finished_at) }}</dd>
            <dt v-if="stopReason">
              {{ t('run.stopReasonLabel') }}
              <HelpHint compact :term="t('run.stopReasonLabel')" :text="t('hint.run.stopReason')" />
            </dt>
            <dd v-if="stopReason">{{ stopReason }}</dd>
          </dl>
        </div>
        <div class="row">
          <RouterLink :to="`/sites/${run.data.value.site_id}/dashboard`" class="btn">
            <Icon name="dashboard" :size="14" />{{ t('nav.dashboard') }}
          </RouterLink>
          <button v-if="active" type="button" class="btn btn-danger" :disabled="busy !== null || run.data.value.cancel_requested" @click="action('cancel')">
            <Icon name="stop" :size="13" />{{ t('run.cancel') }}
          </button>
          <button type="button" class="btn" :disabled="busy !== null || !summary" @click="action('csv')">
            <Icon name="download" :size="13" />{{ busy === 'csv' ? t('common.loading') : t('run.exportCsv') }}
          </button>
          <button type="button" class="btn" :disabled="busy !== null || !summary" @click="action('pdf')">
            <Icon name="download" :size="13" />{{ busy === 'pdf' ? t('common.loading') : t('run.exportPdf') }}
          </button>
        </div>
      </header>

      <RunSummary :run="run.data.value" />

      <template v-if="summary">
        <h2 class="details-title">{{ t('runSummary.details') }}</h2>
        <div class="panel-grid">
          <StatPanel v-for="stat in stats" :key="stat.title" class="span-3 compact-stat" :title="stat.title" :value="stat.value" :help="stat.help" />
        </div>

        <div class="panel-grid">
          <Panel :title="t('run.sloTitle')" :hint="t('hint.run.slo')" class="span-6">
            <div class="callout" :class="`callout-${sloVerdict.tone}`">{{ sloVerdict.text }}</div>
            <dl v-if="scenario" class="dl mt">
              <dt>
                {{ t('run.goalP95') }}
                <HelpHint compact :term="t('run.goalP95')" :text="t('hint.run.goalP95')" />
              </dt>
              <dd>{{ scenario.slo_p95_ms === null ? fmt.dash.value : fmt.ms(scenario.slo_p95_ms) }}</dd>
              <dt>
                {{ t('run.goalErrors') }}
                <HelpHint compact :term="t('run.goalErrors')" :text="t('hint.run.goalErrors')" />
              </dt>
              <dd>{{ scenario.slo_max_error_rate === null ? fmt.dash.value : fmt.percent(scenario.slo_max_error_rate) }}</dd>
            </dl>
          </Panel>
          <Panel :title="t('regression.title')" :hint="t('hint.run.regression')" class="span-6">
            <RegressionFindings v-if="run.data.value.regression?.detected" :regression="run.data.value.regression" compact />
            <p v-else-if="run.data.value.regression" class="small muted">
              {{ t('regression.none', { n: run.data.value.regression.baseline_runs }, run.data.value.regression.baseline_runs) }}
            </p>
            <p v-else class="small muted">{{ t('regression.notCompared') }}</p>
          </Panel>
        </div>

        <div class="panel-grid">
          <Panel :title="t('charts.p95OverTime')" :hint="t('hint.run.p95OverTime')" class="span-6">
            <EmptyState v-if="!series.length" :title="t('dashboard.noData')" compact />
            <MetricChart v-else x-type="linear" :series="p95Series" :x-format="secFormat" :y-format="msFormat" :label="t('charts.p95OverTime')" />
          </Panel>
          <Panel :title="t('charts.rpsErrorsOverTime')" :hint="t('hint.run.rpsOverTime')" class="span-6">
            <EmptyState v-if="!series.length" :title="t('dashboard.noData')" compact />
            <MetricChart
              v-else
              x-type="linear"
              :series="rpsSeries"
              :x-format="secFormat"
              :y-format="rpsFormat"
              :y2-format="numFormat"
              :y2-title="t('charts.errorsPerSec')"
              :label="t('charts.rpsErrorsOverTime')"
            />
          </Panel>
        </div>

        <Panel :title="t('run.stepsTitle')" :hint="t('hint.run.steps')" flush>
          <EmptyState v-if="!summary.steps?.length" :title="t('dashboard.noData')" compact />
          <div v-else class="table-wrap">
            <table class="table">
              <caption class="sr-only">{{ t('run.stepsTitle') }}</caption>
              <thead>
                <tr>
                  <th scope="col">
                    {{ t('run.step') }}
                    <HelpHint compact :term="t('run.step')" :text="t('hint.run.step')" />
                  </th>
                  <th scope="col" class="num">
                    {{ t('stat.requests') }}
                    <HelpHint compact :term="t('stat.requests')" :text="t('hint.run.requests')" />
                  </th>
                  <th scope="col" class="num">
                    {{ t('stat.rps') }}
                    <HelpHint compact :term="t('stat.rps')" :text="t('hint.stat.rps')" />
                  </th>
                  <th scope="col" class="num">
                    {{ t('stat.errorRate') }}
                    <HelpHint compact :term="t('stat.errorRate')" :text="t('hint.stat.errorRate')" />
                  </th>
                  <th scope="col" class="num">
                    {{ t('stat.p50') }}
                    <HelpHint compact :term="t('stat.p50')" :text="t('hint.stat.p50')" />
                  </th>
                  <th scope="col" class="num">
                    {{ t('stat.p95') }}
                    <HelpHint compact :term="t('stat.p95')" :text="t('hint.stat.p95')" />
                  </th>
                  <th scope="col" class="num">
                    {{ t('stat.p99') }}
                    <HelpHint compact :term="t('stat.p99')" :text="t('hint.stat.p99')" />
                  </th>
                  <th scope="col" class="num">
                    {{ t('charts.timing.ttfb') }}
                    <HelpHint compact :term="t('charts.timing.ttfb')" :text="t('hint.stat.ttfb')" />
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="step in summary.steps" :key="step.name">
                  <td>{{ step.name }}</td>
                  <td class="num">{{ fmt.num(step.requests, 0) }}</td>
                  <td class="num">{{ fmt.rps(step.rps) }}</td>
                  <td class="num" :class="{ 'text-error': step.error_rate > 0 }">{{ fmt.percent(step.error_rate) }}</td>
                  <td class="num">{{ fmt.ms(step.latency_ms.p50) }}</td>
                  <td class="num">{{ fmt.ms(step.latency_ms.p95) }}</td>
                  <td class="num">{{ fmt.ms(step.latency_ms.p99) }}</td>
                  <td class="num">{{ fmt.ms(step.timings.ttfb_ms) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </Panel>

        <div class="panel-grid">
          <Panel :title="t('run.errorsTitle')" :hint="t('hint.run.errors')" class="span-4" flush>
            <EmptyState v-if="!summary.errors_top.length" :title="t('run.noErrors')" compact />
            <table v-else class="table">
              <caption class="sr-only">{{ t('run.errorsTitle') }}</caption>
              <thead>
                <tr>
                  <th scope="col">
                    {{ t('run.errorType') }}
                    <HelpHint compact :term="t('run.errorType')" :text="t('hint.run.errorType')" />
                  </th>
                  <th scope="col" class="num">
                    {{ t('run.count') }}
                    <HelpHint compact :term="t('run.count')" :text="t('hint.run.count')" />
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="e in summary.errors_top" :key="e.type">
                  <td>{{ codeText(e.type) }}</td>
                  <td class="num">{{ fmt.num(e.count, 0) }}</td>
                </tr>
              </tbody>
            </table>
          </Panel>
          <Panel :title="t('run.codesTitle')" :hint="t('hint.run.codes')" class="span-4" flush>
            <EmptyState v-if="!statusCodes.length" :title="t('dashboard.noData')" compact />
            <table v-else class="table">
              <caption class="sr-only">{{ t('run.codesTitle') }}</caption>
              <thead>
                <tr>
                  <th scope="col">
                    {{ t('run.code') }}
                    <HelpHint compact :term="t('run.code')" :text="t('hint.run.code')" />
                  </th>
                  <th scope="col" class="num">
                    {{ t('run.count') }}
                    <HelpHint compact :term="t('run.count')" :text="t('hint.run.count')" />
                  </th>
                  <th scope="col" class="num">
                    {{ t('run.share') }}
                    <HelpHint compact :term="t('run.share')" :text="t('hint.run.share')" />
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="[code, count] in statusCodes" :key="code">
                  <td><span class="badge" :class="codeTone(code)">{{ code }}</span></td>
                  <td class="num">{{ fmt.num(count, 0) }}</td>
                  <td class="num">{{ fmt.percent(count / (totalCodes || 1)) }}</td>
                </tr>
              </tbody>
            </table>
          </Panel>
          <Panel :title="t('charts.timingsTitle')" :hint="t('hint.run.timings')" class="span-4" flush>
            <table class="table">
              <caption class="sr-only">{{ t('charts.timingsTitle') }}</caption>
              <tbody>
                <tr v-for="row in TIMING_ROWS" :key="row.key">
                  <th scope="row">
                    {{ t(row.label) }}
                    <HelpHint compact :term="t(row.label)" :text="t(row.hint)" />
                  </th>
                  <td class="num">{{ fmt.ms(summary.timings[row.key]) }}</td>
                </tr>
              </tbody>
            </table>
          </Panel>
        </div>

        <Panel v-if="stepLoad" :title="t('charts.stepLoadTitle')" :hint="t('hint.run.stepLoad')" flush>
          <template #actions>
            <span class="small">
              {{ t('stat.ceiling') }} <HelpHint compact :term="t('stat.ceiling')" :text="t('hint.stat.ceiling')" />:
              <strong>{{ stepLoad.ceiling_rps === null ? fmt.dash.value : stepLoad.ceiling_is_lower_bound ? t('stat.atLeast', { value: fmt.rps(roundRps(stepLoad.ceiling_rps)) }) : fmt.rps(roundRps(stepLoad.ceiling_rps)) }}</strong>
              — {{ STOP_REASON_KEYS[stepLoad.reason] ? t(STOP_REASON_KEYS[stepLoad.reason] ?? '') : stepLoad.reason }}
            </span>
          </template>
          <div class="table-wrap">
            <table class="table">
              <caption class="sr-only">{{ t('charts.stepLoadTitle') }}</caption>
              <thead>
                <tr>
                  <th scope="col">
                    {{ t('run.loadStep') }}
                    <HelpHint compact :term="t('run.loadStep')" :text="t('hint.run.loadStep')" />
                  </th>
                  <th scope="col" class="num">
                    {{ t('charts.targetRps') }}
                    <HelpHint compact :term="t('charts.targetRps')" :text="t('hint.run.targetRps')" />
                  </th>
                  <th scope="col" class="num">
                    {{ t('charts.achievedRps') }}
                    <HelpHint compact :term="t('charts.achievedRps')" :text="t('hint.run.achievedRps')" />
                  </th>
                  <th scope="col" class="num">
                    {{ t('stat.errorRate') }}
                    <HelpHint compact :term="t('stat.errorRate')" :text="t('hint.stat.errorRate')" />
                  </th>
                  <th scope="col" class="num">
                    {{ t('stat.p95') }}
                    <HelpHint compact :term="t('stat.p95')" :text="t('hint.stat.p95')" />
                  </th>
                  <th scope="col">
                    {{ t('run.stepResult') }}
                    <HelpHint compact :term="t('run.stepResult')" :text="t('hint.run.stepResult')" />
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="st in stepLoad.steps" :key="st.step">
                  <td>{{ t('charts.stepN', { n: st.step + 1 }) }}</td>
                  <td class="num">{{ fmt.rps(st.target_rate) }}</td>
                  <td class="num">{{ fmt.rps(st.rps) }}</td>
                  <td class="num">{{ fmt.percent(st.error_rate) }}</td>
                  <td class="num">{{ fmt.ms(st.p95_ms) }}</td>
                  <td>
                    <HintBadge :tone="st.passed ? 'success' : 'error'" :label="st.passed ? t('run.stepPassed') : t('run.stepFailed')" :hint="st.passed ? t('hint.run.stepPassed') : t('hint.run.stepFailed')" />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </Panel>
      </template>
      <EmptyState v-else-if="!active" :title="t('run.noSummary')" />
    </template>
  </div>
</template>

<style scoped>
.details-title {
  margin: var(--space-2) 0 0;
  font-size: var(--fs-lg);
}

.compact-stat {
  min-height: 0;
}

.mt {
  margin-top: var(--space-2);
}
</style>
