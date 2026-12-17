<script setup lang="ts">
// Путь первой проверки: четыре шага от добавления сайта до расписания. Раскрыт только первый
// невыполненный шаг, у него одно главное действие. Состояние считается по уже загруженным данным.

import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { runsApi } from '@/api/endpoints'
import type { ScenarioOut } from '@/api/types'
import ErrorMessage from '@/components/ErrorMessage.vue'
import Icon from '@/components/Icon.vue'
import Panel from '@/components/Panel.vue'
import { tk } from '@/i18n'

const props = defineProps<{
  siteId: string
  verified: boolean
  scenarios: ScenarioOut[]
  finishedRuns: number
  scheduleEnabled: boolean
  /** Все шаги выполнены в этой сессии: путь остаётся с четырьмя галочками до перезагрузки страницы. */
  keepWhenDone?: boolean
}>()
const emit = defineEmits<{ verify: []; pick: []; schedule: [] }>()

const { t } = useI18n()
const router = useRouter()

const STEPS = [
  { id: 'verify', title: tk('path.verify.title'), why: tk('path.verify.why'), action: tk('path.verify.action') },
  { id: 'pick', title: tk('path.pick.title'), why: tk('path.pick.why'), action: tk('path.pick.action') },
  { id: 'run', title: tk('path.run.title'), why: tk('path.run.why'), action: tk('path.run.action') },
  { id: 'schedule', title: tk('path.schedule.title'), why: tk('path.schedule.why'), action: tk('path.schedule.action') },
] as const

const done = computed<boolean[]>(() => [
  props.verified,
  props.scenarios.length > 0,
  props.finishedRuns > 0,
  props.scheduleEnabled,
])
const current = computed(() => done.value.findIndex((flag) => !flag))
const allDone = computed(() => current.value === -1)
const doneCount = computed(() => done.value.filter(Boolean).length)

const busy = ref(false)
const error = ref<unknown>(null)
// Для первого теста берём сценарий без незаданных секретов: иначе сервер откажет.
const firstScenario = computed(() => props.scenarios.find((s) => !s.missing_secrets.length) ?? null)
const secretsScenario = computed(() => (firstScenario.value ? null : (props.scenarios[0] ?? null)))

async function runFirst(): Promise<void> {
  if (!firstScenario.value) {
    if (secretsScenario.value) await router.push(`/scenarios/${secretsScenario.value.id}/edit`)
    return
  }
  busy.value = true
  error.value = null
  try {
    const run = await runsApi.create(props.siteId, { scenario_id: firstScenario.value.id })
    await router.push(`/runs/${run.id}`)
  } catch (err) {
    error.value = err
  } finally {
    busy.value = false
  }
}

function act(id: (typeof STEPS)[number]['id']): void {
  if (id === 'verify') emit('verify')
  else if (id === 'pick') emit('pick')
  else if (id === 'run') void runFirst()
  else emit('schedule')
}
</script>

<template>
  <Panel v-if="!allDone || keepWhenDone" :title="t('path.title')" :hint="t('hint.site.firstCheck')" :description="t('path.progress', { done: doneCount, total: STEPS.length })">
    <ol class="path">
      <li
        v-for="(step, index) in STEPS"
        :key="step.id"
        :class="{ done: done[index], current: index === current, later: !done[index] && index !== current }"
        :aria-current="index === current ? 'step' : undefined"
      >
        <span class="marker" aria-hidden="true">
          <Icon v-if="done[index]" name="check" :size="13" />
          <template v-else>{{ index + 1 }}</template>
        </span>
        <div class="content">
          <p class="step-title">
            {{ t(step.title) }}
            <span v-if="done[index]" class="sr-only">{{ t('path.doneMark') }}</span>
          </p>
          <template v-if="index === current">
            <p class="why">
              {{ step.id === 'run' && !firstScenario ? t('path.run.whySecrets') : t(step.why, { name: firstScenario?.name ?? '' }) }}
              <template v-if="step.id === 'schedule'">
                <RouterLink to="/channels">{{ t('path.channelsLink') }}</RouterLink>
              </template>
            </p>
            <div class="row">
              <button type="button" class="btn btn-primary" :disabled="busy" @click="act(step.id)">
                <Icon v-if="step.id === 'run' && firstScenario" name="play" :size="13" />
                {{ busy ? t('runNow.starting') : step.id === 'run' && !firstScenario ? t('path.run.fillSecrets') : t(step.action) }}
              </button>
              <RouterLink v-if="step.id === 'pick'" :to="`/sites/${siteId}/scenarios/new`" class="small">{{ t('site.createFromScratch') }}</RouterLink>
            </div>
            <ErrorMessage v-if="error && step.id === 'run'" :error="error" />
          </template>
        </div>
      </li>
    </ol>
    <p v-if="allDone" class="all-done" role="status">
      {{ t('path.allDone') }} <RouterLink :to="`/sites/${siteId}/dashboard`">{{ t('nav.dashboard') }}</RouterLink>
    </p>
  </Panel>
</template>

<style scoped>
.path {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.path > li {
  display: flex;
  gap: var(--space-3);
  align-items: flex-start;
  padding: var(--space-2) var(--space-3);
  border: 1px solid transparent;
  border-radius: var(--radius);
  min-width: 0;
}

.path > li.current {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.marker {
  flex: none;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: var(--fs-md);
  font-weight: 600;
  border: 1px solid var(--control-border);
  color: var(--text-muted);
}

.done .marker {
  background: var(--success-soft);
  border-color: var(--success);
  color: var(--success);
}

.current .marker {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--text-on-accent);
}

.content {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  min-width: 0;
  flex: 1;
}

.step-title {
  margin: 0;
  font-weight: 600;
  line-height: 24px;
}

.later .step-title,
.done .step-title {
  font-weight: 500;
  color: var(--text-muted);
}

.all-done {
  margin: var(--space-3) 0 0;
  font-weight: 500;
}

.why {
  margin: 0;
  font-size: var(--fs-base);
  max-width: 62ch;
}
</style>
