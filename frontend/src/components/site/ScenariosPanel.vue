<script setup lang="ts">
// Сценарии сайта: список, создание с нуля и добавление готового сценария одним нажатием.

import { computed, nextTick, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { runsApi, scenariosApi } from '@/api/endpoints'
import type { LoadProfileType, ScenarioOut, ScenarioTemplate } from '@/api/types'
import ErrorMessage from '@/components/ErrorMessage.vue'
import TemplatePicker from '@/components/editor/TemplatePicker.vue'
import Icon from '@/components/Icon.vue'
import Panel from '@/components/Panel.vue'
import Skeleton from '@/components/Skeleton.vue'
import { useFormat } from '@/composables/useFormat'
import { PROFILE_TYPE_KEYS } from '@/i18n/labels'
import { uniqueName } from '@/utils/uniqueName'
import HelpHint from '@/components/HelpHint.vue'
import HintBadge from '@/components/HintBadge.vue'

const props = defineProps<{
  siteId: string
  verified: boolean
  scenarios: ScenarioOut[]
  loading: boolean
  loadError: unknown
}>()
const emit = defineEmits<{ reload: [] }>()

const { t, te } = useI18n()
const router = useRouter()
const fmt = useFormat()

const open = ref(false)
const adding = ref<string | null>(null)
const starting = ref(false)
const error = ref<unknown>(null)
const added = ref<ScenarioOut | null>(null)
// Названия, добавленные в этой сессии: список с сервера обновляется позже, повторы ловим здесь.
const addedNames = ref<string[]>([])
const block = ref<HTMLElement | null>(null)

const empty = computed(() => !props.loading && !props.loadError && !props.scenarios.length)

function profileLabel(type: unknown): string {
  const key = PROFILE_TYPE_KEYS[type as LoadProfileType]
  return key ? t(key) : String(type)
}

function templateName(template: ScenarioTemplate): string {
  return te(`templates.${template.id}.name`) ? t(`templates.${template.id}.name`) : template.id
}

/** Показывает блок готовых сценариев и переводит к нему фокус (его зовёт страница сайта). */
async function openTemplates(): Promise<void> {
  open.value = true
  await nextTick()
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  block.value?.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' })
  block.value?.focus({ preventScroll: true })
}
defineExpose({ openTemplates })

async function add(template: ScenarioTemplate): Promise<void> {
  error.value = null
  added.value = null
  if (template.needs_editing) {
    // Такой сценарий нельзя сохранять вслепую: открываем редактор с заготовкой.
    await router.push({ path: `/sites/${props.siteId}/scenarios/new`, query: { template: template.id } })
    return
  }
  adding.value = template.id
  try {
    const name = uniqueName(templateName(template), [...props.scenarios.map((s) => s.name), ...addedNames.value])
    added.value = await scenariosApi.create(props.siteId, { ...template.scenario, name })
    addedNames.value.push(name)
    emit('reload')
  } catch (err) {
    error.value = err
  } finally {
    adding.value = null
  }
}

async function runAdded(): Promise<void> {
  if (!added.value) return
  starting.value = true
  error.value = null
  try {
    const run = await runsApi.create(props.siteId, { scenario_id: added.value.id })
    await router.push(`/runs/${run.id}`)
  } catch (err) {
    error.value = err
  } finally {
    starting.value = false
  }
}
</script>

<template>
  <Panel id="scenarios" :title="t('site.scenariosTitle')" :hint="t('hint.scenarios.panel')" flush>
    <template #actions>
      <button
        v-if="!empty"
        type="button"
        class="btn btn-sm"
        :aria-expanded="open"
        aria-controls="add-template"
        @click="open ? (open = false) : openTemplates()"
      >
        <Icon name="plus" :size="12" />{{ t('site.addTemplate') }}
      </button>
      <RouterLink :to="`/sites/${siteId}/scenarios/new`" class="btn btn-sm" :class="{ 'btn-primary': !empty && !open }">
        <Icon name="plus" :size="12" />{{ t('site.newScenario') }}
      </RouterLink>
    </template>

    <div v-if="open || empty || added" id="add-template" ref="block" class="add-block" tabindex="-1">
      <div class="head">
        <h3>{{ empty ? t('site.noScenariosTitle') : t('site.addTemplateTitle') }}</h3>
        <p class="small muted">{{ empty ? t('site.noScenariosText') : t('site.addTemplateText') }}</p>
      </div>
      <div v-if="added" class="callout callout-success small" role="status" aria-live="polite">
        <Icon name="check" :size="14" />
        <div class="added">
          <span>{{ t('site.added', { name: added.name }) }}</span>
          <span class="row">
            <button v-if="verified" type="button" class="btn btn-sm btn-primary" :disabled="starting" @click="runAdded">
              <Icon name="play" :size="12" />{{ starting ? t('runNow.starting') : t('site.runAdded') }}
            </button>
            <span v-else class="muted">{{ t('site.addedNeedsVerification') }}</span>
            <RouterLink :to="`/scenarios/${added.id}/edit`" class="btn btn-sm">{{ t('common.edit') }}</RouterLink>
          </span>
        </div>
      </div>
      <ErrorMessage v-if="error" :error="error" />
      <TemplatePicker mode="add" bare :busy-id="adding" @add="add" />
      <p v-if="empty" class="small"><RouterLink :to="`/sites/${siteId}/scenarios/new`">{{ t('site.createFromScratch') }}</RouterLink></p>
    </div>

    <div v-if="loading" class="pad"><Skeleton :lines="3" /></div>
    <div v-else-if="loadError" class="pad">
      <ErrorMessage :error="loadError" retry @retry="emit('reload')" />
    </div>
    <div v-else-if="!empty" class="table-wrap">
      <table class="table">
        <caption class="sr-only">{{ t('site.scenariosTitle') }}</caption>
        <thead>
          <tr>
            <th scope="col">
              {{ t('site.scenarioName') }}
              <HelpHint compact :term="t('site.scenarioName')" :text="t('hint.scenarios.name')" />
            </th>
            <th scope="col">
              {{ t('site.scenarioProfile') }}
              <HelpHint compact :term="t('site.scenarioProfile')" :text="t('hint.scenarios.profile')" />
            </th>
            <th scope="col" class="num">
              {{ t('site.scenarioSteps') }}
              <HelpHint compact :term="t('site.scenarioSteps')" :text="t('hint.scenarios.steps')" />
            </th>
            <th scope="col">
              {{ t('site.scenarioSlo') }}
              <HelpHint compact :term="t('site.scenarioSlo')" :text="t('hint.scenarios.slo')" />
            </th>
            <th scope="col">
              {{ t('site.scenarioUpdated') }}
              <HelpHint compact :term="t('site.scenarioUpdated')" :text="t('hint.scenarios.updated')" />
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="s in scenarios" :key="s.id">
            <td>
              <RouterLink :to="`/scenarios/${s.id}/edit`">{{ s.name }}</RouterLink>
              <HintBadge
                v-if="s.missing_secrets.length"
                class="secret-badge"
                tone="warning"
                :label="t('site.missingSecrets', { n: s.missing_secrets.length }, s.missing_secrets.length)"
                :hint="t('hint.scenarios.missingSecrets')"
              />
            </td>
            <td>{{ profileLabel(s.load_profile.type) }}</td>
            <td class="num">{{ s.flow.length }}</td>
            <td class="small">
              <template v-if="s.slo_p95_ms !== null || s.slo_max_error_rate !== null">
                <span v-if="s.slo_p95_ms !== null">{{ t('site.sloP95', { value: fmt.ms(s.slo_p95_ms) }) }}</span>
                <span v-if="s.slo_max_error_rate !== null">{{ s.slo_p95_ms !== null ? ', ' : '' }}{{ t('site.sloErrors', { value: fmt.percent(s.slo_max_error_rate) }) }}</span>
              </template>
              <span v-else class="muted">{{ t('site.noSlo') }}</span>
            </td>
            <td class="small muted">{{ fmt.relative(s.updated_at) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </Panel>
</template>

<style scoped>
.add-block {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-3);
  border-bottom: 1px solid var(--border);
}

.add-block:focus-visible {
  outline: 2px solid var(--focus-ring);
  outline-offset: -2px;
}

.head h3 {
  margin: 0 0 var(--space-1);
  font-size: var(--fs-lg);
}

.head p {
  margin: 0;
}

.added {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  min-width: 0;
}

.pad {
  padding: var(--space-3);
}

.secret-badge {
  margin-left: var(--space-2);
}
</style>
