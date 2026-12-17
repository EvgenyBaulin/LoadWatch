<script setup lang="ts">
// Вердикт по сайту простыми словами: держит ли он нагрузку. Состояние и тон считает
// siteHealth.deriveVerdict, здесь только подбор текста. Новых запросов компонент не делает.

import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { SiteSummaryOut } from '@/api/types'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { deriveVerdict, type HealthLevel, type SiteHealth } from '@/utils/siteHealth'
import Icon, { type IconName } from './Icon.vue'
import Skeleton from './Skeleton.vue'
import HelpHint from './HelpHint.vue'

type Tone = HealthLevel

const props = defineProps<{
  siteId: string
  summary: SiteSummaryOut | null
  /** null — статус владения ещё не загружен. */
  verified: boolean | null
  /** Уровни плиток дашборда: вердикт не мягче худшей плитки. */
  health: SiteHealth
  /** Последний запуск ступенчатый: его p95 и ошибки в вердикт не попадают. */
  stepLoad: boolean
  /** Показатели обычного (не ступенчатого) теста периода, если он был. */
  ordinary: { p95Ms: number; errorRate: number } | null
}>()

const { t } = useI18n()
const fmt = useFormat()
const { codeText } = useErrorText()

interface Verdict {
  tone: Tone
  text: string
  sub?: string
  action?: { to: string; label: string }
}

function rpsText(value: number): string {
  const n = Math.round(value)
  return t('verdict.rps', { n: fmt.num(n, 0) }, n)
}

const verdict = computed<Verdict | null>(() => {
  const s = props.summary
  if (!s || props.verified === null) return null
  const last = s.last_run
  const m = last?.metrics ?? null
  // Регрессия берётся только из сводки: она относится к последнему завершённому запуску.
  const reg = s.regression?.detected ? s.regression : null
  const p95 = reg?.findings.find((f) => f.metric === 'p95_ms')
  const result = deriveVerdict({
    verified: props.verified,
    runsInPeriod: s.runs_in_period,
    last: last
      ? {
          status: last.status,
          sloMet: last.slo_met,
          hasMetrics: m !== null,
          p95Ms: m?.latency_p95_ms ?? 0,
          errorRate: m?.error_rate ?? 0,
        }
      : null,
    regression: reg ? { p95Now: p95?.current ?? null, p95Baseline: p95?.baseline ?? null } : null,
    stepLoad: props.stepLoad,
    ceilingRps: s.ceiling_rps,
    ceilingIsLowerBound: Boolean(s.ceiling_is_lower_bound),
    ordinary: props.ordinary,
    worstTile: props.health.worst,
  })
  const tone = result.tone
  const inp = result.input
  const runNow = { to: `/sites/${props.siteId}#run-now`, label: t('runNow.start') }
  const verify = { to: `/sites/${props.siteId}#verification`, label: t('verdict.verify') }

  switch (result.state) {
    case 'notVerified':
      return { tone, text: t('verdict.notVerified'), action: verify }
    case 'noRuns':
      return { tone, text: t('verdict.noRuns'), action: runNow }
    case 'failed': {
      const reason = (codeText(last?.error) || t('errors.unknown')).replace(/[.\s]+$/, '')
      return { tone, text: t('verdict.failed', { reason }) }
    }
    case 'running':
      return { tone, text: t('verdict.running') }
    case 'cancelled':
      return { tone, text: t('verdict.cancelled') }
    case 'noMetrics':
      return { tone, text: t('verdict.noMetrics') }
    case 'sloMissed':
      return {
        tone,
        text: inp.stepLoad
          ? t('verdict.sloMissedStep')
          : t('verdict.sloMissed', { p95: fmt.ms(inp.last?.p95Ms), rate: fmt.percent(inp.last?.errorRate) }),
      }
    case 'regression':
      return {
        tone,
        text:
          inp.regression?.p95Now != null && inp.regression.p95Baseline != null
            ? t('verdict.regression', {
                now: fmt.ms(inp.regression.p95Now),
                baseline: fmt.ms(inp.regression.p95Baseline),
              })
            : t('verdict.regressionGeneric'),
      }
    case 'capacity':
      break
  }

  const sub = t('verdict.lastTest', {
    when: fmt.relative(last?.finished_at ?? last?.started_at ?? last?.queued_at),
  })
  const ceiling = inp.ceilingRps
  if (inp.stepLoad) {
    const rps = ceiling === null ? '' : rpsText(ceiling)
    const parts = [
      ceiling === null
        ? t('verdict.stepNoCeiling')
        : inp.ceilingIsLowerBound
          ? t('verdict.holdsAtLeastStep', { rps })
          : t('verdict.holdsStep', { rps }),
    ]
    if (inp.ordinary) {
      parts.push(
        t('verdict.ordinary', { p95: fmt.ms(inp.ordinary.p95Ms), rate: fmt.percent(inp.ordinary.errorRate) }),
      )
    }
    return { tone, text: parts.join(' '), sub }
  }
  const numbers = t('verdict.numbers', { p95: fmt.ms(inp.last?.p95Ms), rate: fmt.percent(inp.last?.errorRate) })
  let holds = ''
  if (ceiling !== null) {
    const rps = rpsText(ceiling)
    holds = inp.ceilingIsLowerBound ? t('verdict.holdsAtLeast', { rps }) : t('verdict.holds', { rps })
  }
  return { tone, text: holds ? `${holds} ${numbers}` : numbers, sub }
})

const actionClass = computed(() => (verdict.value?.tone === 'neutral' ? 'btn-primary' : ''))
const ICONS: Record<Tone, IconName> = { ok: 'check', warn: 'warning', bad: 'warning', neutral: 'clock' }
</script>

<template>
  <section class="verdict" :class="verdict ? 'tone-' + verdict.tone : 'tone-neutral'" :aria-label="t('verdict.label')">
    <Skeleton v-if="!verdict" :height="24" width="60%" />
    <template v-else>
      <Icon class="verdict-icon" :name="ICONS[verdict.tone]" :size="22" />
      <div class="verdict-body">
        <p class="verdict-text" role="status">{{ verdict.text }} <HelpHint :term="t('verdict.label')" :text="t('hint.dashboard.verdict')" /></p>
        <p v-if="verdict.sub" class="verdict-sub">{{ verdict.sub }}</p>
      </div>
      <RouterLink v-if="verdict.action" :to="verdict.action.to" class="btn" :class="actionClass">
        {{ verdict.action.label }}
      </RouterLink>
    </template>
  </section>
</template>

<style scoped>
.verdict {
  --verdict-color: var(--text-faint);
  display: flex;
  align-items: flex-start;
  gap: var(--space-3);
  flex-wrap: wrap;
  padding: var(--space-3) var(--space-4);
  background: var(--surface);
  border: 1px solid var(--border);
  border-left: 4px solid var(--verdict-color);
  border-radius: var(--radius-panel);
}

.tone-ok {
  --verdict-color: var(--success);
}

.tone-warn {
  --verdict-color: var(--warning);
}

.tone-bad {
  --verdict-color: var(--error);
}

.verdict-icon {
  color: var(--verdict-color);
  margin-top: 3px;
}

.verdict-body {
  flex: 1 1 240px;
  min-width: 0;
}

.verdict-text {
  margin: 0;
  font-size: var(--fs-xl);
  font-weight: 600;
  line-height: 1.3;
  color: var(--text);
  overflow-wrap: anywhere;
}

.verdict-sub {
  margin: var(--space-1) 0 0;
  font-size: var(--fs-md);
  color: var(--text-muted);
}

@media (max-width: 600px) {
  .verdict-text {
    font-size: var(--fs-lg);
  }
}
</style>
