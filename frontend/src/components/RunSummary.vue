<script setup lang="ts">
// Итог запуска словами: что случилось, насколько это важно и что делать дальше.

import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { RunDetailOut } from '@/api/types'
import Icon from '@/components/Icon.vue'
import { clock, useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useLoadText } from '@/composables/useLoadText'
import { tk } from '@/i18n'
import { ERROR_GUIDE_WARN } from '@/utils/siteHealth'
import { summarizeRun, type RunSummaryData, type RunSummaryKind } from '@/utils/runSummary'

const props = defineProps<{ run: RunDetailOut }>()

const { t } = useI18n()
const fmt = useFormat()
const text = useLoadText()
const { codeText } = useErrorText()

// Идущий тест: «сейчас» обновляется раз в секунду, чтобы отсчёт и полоса двигались между опросами.
const now = ref(Date.now())
let ticker: number | undefined
watch(
  () => props.run.status,
  (status) => {
    window.clearInterval(ticker)
    if (status === 'running') ticker = window.setInterval(() => (now.value = Date.now()), 1000)
  },
  { immediate: true },
)
onBeforeUnmount(() => window.clearInterval(ticker))

const data = computed<RunSummaryData>(() => {
  const started = props.run.started_at ? new Date(props.run.started_at).getTime() : null
  return summarizeRun(props.run, started === null ? null : Math.max(0, (now.value - started) / 1000))
})

const NEXT_KEYS: Record<RunSummaryKind, string | null> = {
  queued: null,
  running: null,
  failed: tk('runSummary.next.failed'),
  cancelled: tk('runSummary.next.cancelled'),
  noData: null,
  noRequests: tk('runSummary.next.noRequests'),
  saturated: tk('runSummary.next.saturated'),
  stepCeiling: tk('runSummary.next.stepCeiling'),
  stepLowerBound: tk('runSummary.next.stepLowerBound'),
  stepNone: tk('runSummary.next.stepNone'),
  allFailed: tk('runSummary.next.allFailed'),
  goalMissed: tk('runSummary.next.goalMissed'),
  withErrors: tk('runSummary.next.withErrors'),
  ok: tk('runSummary.next.ok'),
}

const TONE_CLASS = { ok: 'callout-success', warn: 'callout-warning', bad: 'callout-error', neutral: 'callout-info' } as const

// Только неизвестный код причины показывается как есть, мелким шрифтом.
const rawCode = computed(() => {
  const d = data.value
  if (d.kind !== 'failed' || !d.failureCode) return null
  return codeText(d.failureCode) === d.failureCode ? d.failureCode : null
})

/** Доля ошибок; если ошибки были, но округление даёт ноль, — «меньше 0,01 %». */
function rateText(errors: number, rate: number): string {
  return errors > 0 && rate < 0.0001 ? t('runSummary.tinyRate') : fmt.percent(rate)
}

function top(d: RunSummaryData): string {
  return d.topError ? t('runSummary.top', { error: codeText(d.topError) }) : ''
}

function missText(d: RunSummaryData): string {
  const parts: string[] = []
  if (d.missP95) {
    const { value, target } = d.missP95
    parts.push(
      target > 0
        ? t('runSummary.missP95', {
          value: fmt.ms(value),
          target: fmt.ms(target),
          pct: fmt.num(Math.round(((value - target) / target) * 100), 0),
        })
        : t('runSummary.missP95Plain', { value: fmt.ms(value), target: fmt.ms(target) }),
    )
  }
  if (d.missErrors) {
    parts.push(t('runSummary.missErrors', { value: fmt.percent(d.missErrors.value), target: fmt.percent(d.missErrors.target) }))
  }
  return parts.length ? parts.join('; ') : ''
}

const sentence = computed(() => {
  const base = mainSentence()
  const note = data.value.stopNote
  if (!note) return base
  return note === 'bandwidth' ? `${base} ${t('runSummary.stoppedBandwidth')}` : `${base} ${t('runSummary.stoppedOther')}`
})

function mainSentence(): string {
  const d = data.value
  const requests = text.requests(d.requests)
  switch (d.kind) {
    case 'queued':
      return t('runSummary.queued')
    case 'running':
      if (d.remainingSec === null) return t('runSummary.runningNoTime')
      return d.plannedIsMax
        ? t('runSummary.runningMax', { time: clock(d.remainingSec) })
        : t('runSummary.running', { time: clock(d.remainingSec) })
    case 'failed': {
      const reason = codeText(d.failureCode)
      return rawCode.value || !reason ? t('runSummary.failedUnknown') : t('runSummary.failed', { reason })
    }
    case 'cancelled':
      return t('runSummary.cancelled')
    case 'noData':
      return t('runSummary.noData')
    case 'noRequests':
      return t('runSummary.noRequests')
    case 'saturated':
      return t('runSummary.saturated')
    case 'stepNone':
      return d.firstStepRate === null
        ? t('runSummary.stepNoneShort')
        : t('runSummary.stepNone', { rps: rps(d.firstStepRate) })
    case 'stepLowerBound':
      return t('runSummary.stepLowerBound', { rps: rps(d.ceilingRps ?? 0) })
    case 'stepCeiling': {
      const holds = t('runSummary.holds', { rps: rps(d.ceilingRps ?? 0) })
      if (!d.failStep) return holds
      const failRps = rps(d.failStep.targetRate)
      // Причину называем, только когда она очевидна по числам; иначе — нейтрально.
      const why =
        d.failStep.errorRate >= ERROR_GUIDE_WARN
          ? t('runSummary.stepErrors', { rps: failRps, pct: fmt.percent(d.failStep.errorRate, 1) })
          : t('runSummary.stepMixed', { rps: failRps })
      return `${holds} ${why}`
    }
    case 'allFailed':
      return `${t('runSummary.allFailed', { requests })}${top(d)}`
    case 'goalMissed': {
      const details = missText(d)
      return details ? t('runSummary.goalMissed', { details }) : t('runSummary.goalMissedShort')
    }
    case 'withErrors':
      return t('runSummary.withErrors', {
        errors: fmt.num(d.errors, 0),
        ofRequests: text.ofRequests(d.requests),
        rate: rateText(d.errors, d.errorRate),
      }) + top(d)
    default: {
      const params = { requests, duration: fmt.seconds(d.durationSec), p95: fmt.ms(d.p95Ms) }
      const base =
        d.errors > 0
          ? t('runSummary.okFewErrors', { ...params, errors: fmt.num(d.errors, 0), rate: rateText(d.errors, d.errorRate) })
          : t('runSummary.ok', params)
      return d.goalMet === true ? `${base} ${t('runSummary.goalMet')}` : base
    }
  }
}

// В фразах мощность целая: «около 50 запросов в секунду», а не «50,2».
const rps = (value: number): string => text.perSecond(value >= 1 ? Math.round(value) : value)

const next = computed(() => {
  const key = NEXT_KEYS[data.value.kind]
  return key ? t(key) : ''
})

const percent = computed(() => Math.round((data.value.progress ?? 0) * 100))
</script>

<template>
  <section class="summary callout" :class="TONE_CLASS[data.tone]" :aria-label="t('runSummary.label')">
    <Icon :name="data.tone === 'ok' ? 'check' : data.tone === 'neutral' ? 'clock' : 'warning'" :size="16" />
    <div class="body">
      <p class="sentence" role="status">{{ sentence }}</p>
      <p v-if="rawCode" class="muted small">{{ t('runSummary.codeLabel') }}: <code>{{ rawCode }}</code></p>
      <div
        v-if="data.kind === 'running'"
        class="bar"
        :class="{ indeterminate: data.progress === null }"
        :role="data.progress === null ? undefined : 'progressbar'"
        :aria-label="t('runSummary.progress')"
        :aria-valuemin="0"
        :aria-valuemax="100"
        :aria-valuenow="data.progress === null ? undefined : percent"
      >
        <span class="fill" :style="data.progress === null ? undefined : { width: `${percent}%` }" />
      </div>
      <p v-if="next" class="next">
        <strong>{{ t('runSummary.nextLabel') }}.</strong> {{ next }}
      </p>
    </div>
  </section>
</template>

<style scoped>
.summary {
  align-items: flex-start;
  padding: var(--space-3) var(--space-4);
  font-size: var(--fs-base);
}

.summary > :deep(.icon) {
  margin-top: 2px;
  flex: none;
}

.body {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  min-width: 0;
}

.sentence {
  margin: 0;
  font-size: var(--fs-lg);
  font-weight: 500;
  overflow-wrap: anywhere;
}

.next {
  margin: 0;
  color: var(--text);
}

.bar {
  height: 6px;
  border-radius: 3px;
  background: var(--surface-2);
  border: 1px solid var(--border);
  overflow: hidden;
  max-width: 480px;
}

.fill {
  display: block;
  height: 100%;
  background: var(--info);
  transition: width 0.9s linear;
}

.bar.indeterminate .fill {
  width: 30%;
  animation: slide 1.8s ease-in-out infinite alternate;
}

@keyframes slide {
  from {
    margin-left: 0;
  }
  to {
    margin-left: 70%;
  }
}

@media (prefers-reduced-motion: reduce) {
  .fill {
    transition: none;
  }

  .bar.indeterminate .fill {
    animation: none;
    width: 100%;
    opacity: 0.35;
  }
}
</style>
