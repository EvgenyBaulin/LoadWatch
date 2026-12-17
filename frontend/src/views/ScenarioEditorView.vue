<script setup lang="ts">
// Редактор сценария: профиль нагрузки, конструктор потока, SLO/Apdex, секреты, dry-run.

import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { scenarioTemplatesApi, scenariosApi } from '@/api/endpoints'
import type { DryRunOut, LoadProfileType, ScenarioOut, ScenarioTemplate } from '@/api/types'
import DryRunResult from '@/components/editor/DryRunResult.vue'
import EffectiveProfile from '@/components/editor/EffectiveProfile.vue'
import LoadLimitNotice from '@/components/editor/LoadLimitNotice.vue'
import StepEditor from '@/components/editor/StepEditor.vue'
import TemplatePicker from '@/components/editor/TemplatePicker.vue'
import ErrorMessage from '@/components/ErrorMessage.vue'
import HelpHint from '@/components/HelpHint.vue'
import Icon from '@/components/Icon.vue'
import LabelWithHint from '@/components/LabelWithHint.vue'
import Panel from '@/components/Panel.vue'
import Skeleton from '@/components/Skeleton.vue'
import { useErrorText } from '@/composables/useErrorText'
import { useLoadText } from '@/composables/useLoadText'
import { PROFILE_TYPE_KEYS } from '@/i18n/labels'
import { useCurrentSiteStore } from '@/stores/currentSite'
import { useToastStore } from '@/stores/toasts'
import { applyProfile, profileKey, profileLooksValid, profileRows, recommendedProfile } from '@/utils/loadClamp'
import { summarizeLoad } from '@/utils/loadSummary'
import {
  emptyScenario,
  jsonError,
  MAX_STEPS,
  newStep,
  profileFromApi,
  profileToApi,
  scenarioFromApi,
  scenarioFromTemplate,
  scenarioToApi,
  secretNamesOf,
  type ProfileForm,
  type ScenarioForm,
} from '@/utils/scenarioForm'

interface SecretRow {
  name: string
  value: string
  stored: boolean
  remove: boolean
}

const SECRET_NAME_RE = /^[A-Za-z_][A-Za-z0-9_]*$/
const PROFILE_TYPES: LoadProfileType[] = ['constant', 'ramp_up', 'step']
// Пример подстановки показываем как код, а не как переводимую строку.
const TEMPLATE_VAR = '{{ token }}'
const TEMPLATE_SECRET = '{{ secret.API_KEY }}'

const route = useRoute()
const router = useRouter()
const { t, te } = useI18n()
const loadText = useLoadText()
const toasts = useToastStore()
const { errorText, fieldErrors } = useErrorText()

const scenarioId = ref<string | null>(typeof route.params.scenarioId === 'string' ? route.params.scenarioId : null)
const siteId = ref<string | null>(typeof route.params.siteId === 'string' ? route.params.siteId : null)
const currentSite = useCurrentSiteStore()
// Пояснения к трём формам нагрузки (ключи статические, чтобы их видели проверки локалей).
const shapeHints = computed<Record<LoadProfileType, string>>(() => ({
  constant: t('hint.editor.shape.constant'),
  ramp_up: t('hint.editor.shape.ramp_up'),
  step: t('hint.editor.shape.step'),
}))
watch(siteId, (id) => currentSite.remember(id), { immediate: true })

const form = reactive<ScenarioForm>(emptyScenario())
const saved = ref<ScenarioOut | null>(null)
const snapshot = ref('')
const secrets = ref<SecretRow[]>([])
const loading = ref(Boolean(scenarioId.value))
const loadError = ref<unknown>(null)
const saving = ref(false)
const saveError = ref<unknown>(null)
const dryRunning = ref(false)
const dryRun = ref<DryRunOut | null>(null)
const dryRunError = ref<unknown>(null)
const localError = ref<string | null>(null)
const nameInvalid = ref(false)
// Была попытка сохранить: пустые обязательные поля подсвечиваются.
const attempted = ref(false)

const errors = computed(() => fieldErrors(saveError.value))

const formEl = ref<HTMLElement | null>(null)
const nameInput = ref<HTMLInputElement | null>(null)
const chosenTemplate = ref<ScenarioTemplate | null>(null)
// Что выбрано в блоке готовых сценариев: id заготовки, 'blank' или ничего.
const chosenKey = ref<string | null>(null)
// Состояние формы сразу после последнего выбора заготовки: по нему видно, правил ли пользователь форму.
const templateBaseline = ref('')

// ---- нагрузка: что просили и что выполнит сервер ----

// Что просили и что выполнит сервер. Ответ приходит от сервера при каждой правке чисел
// (с задержкой, в том числе для несохранённых сценариев); для открытого сценария он известен сразу.
interface LoadAnswer {
  /** Значения формы, к которым относится ответ. */
  requested: ProfileForm
  effective: ProfileForm
}
const answer = ref<LoadAnswer | null>(null)
const LOAD_DEBOUNCE_MS = 400
let loadTimer: number | undefined
let loadSeq = 0

// Устаревший ответ другой формы нагрузки не показываем; пока идёт запрос, прежний ответ остаётся.
const shownAnswer = computed(() => (answer.value?.effective.type === form.profile.type ? answer.value : null))
const effectiveProfile = computed(() => shownAnswer.value?.effective ?? form.profile)
const requestedProfile = computed(() => shownAnswer.value?.requested ?? null)
const effectiveRows = computed(() =>
  shownAnswer.value ? profileRows(shownAnswer.value.requested, shownAnswer.value.effective) : [],
)
const hasClamp = computed(() => effectiveRows.value.some((row) => row.clamped))

function refreshAnswer(): void {
  window.clearTimeout(loadTimer)
  const requested = { ...form.profile }
  if (!profileLooksValid(requested)) {
    loadSeq++
    answer.value = null
    return
  }
  const seq = ++loadSeq
  loadTimer = window.setTimeout(async () => {
    try {
      const out = await scenariosApi.effectiveProfile(profileToApi(requested))
      // Поздний ответ на уже изменённые числа игнорируется.
      if (seq === loadSeq) answer.value = { requested, effective: profileFromApi(out.effective_load_profile) }
    } catch {
      if (seq === loadSeq) answer.value = null
    }
  }, LOAD_DEBOUNCE_MS)
}

watch(() => profileKey(form.profile), refreshAnswer, { immediate: true })
onBeforeUnmount(() => window.clearTimeout(loadTimer))

// Словами: сколько запросов уйдёт на сайт; всегда по тому, что выполнит сервер.
const loadSummary = computed(() => summarizeLoad(effectiveProfile.value, form.steps.length))
const summaryText = computed(() => (loadSummary.value ? loadText.sentences(loadSummary.value).join(' ') : ''))
const requestedSummary = computed(() => (requestedProfile.value ? summarizeLoad(requestedProfile.value, form.steps.length) : null))
const limitText = computed(() =>
  hasClamp.value ? loadText.clampNotice(effectiveRows.value, requestedSummary.value, loadSummary.value, form.steps.length) : '',
)

// Готовые сценарии сервера: из них берутся рекомендованные значения (уже в пределах лимитов).
const recommendTemplates = ref<ScenarioTemplate[] | null>(null)
const recommendFailed = ref(false)
const recommended = computed(() => recommendedProfile(form.profile, form.steps.length, recommendTemplates.value))
const recommendBlockedReason = computed(() => {
  if (recommended.value) return ''
  return recommendFailed.value ? t('editor.limit.recommendFailed') : t('editor.limit.recommendLoading')
})

// Подтверждение действия остаётся, пока значения не правили: по отпечатку профиля.
const loadNote = ref<{ text: string; key: string } | null>(null)
const loadNoteEl = ref<HTMLElement | null>(null)
const visibleNote = computed(() => (loadNote.value?.key === profileKey(form.profile) ? loadNote.value.text : ''))

async function announceLoad(message: string): Promise<void> {
  loadNote.value = { text: message, key: profileKey(form.profile) }
  await nextTick()
  loadNoteEl.value?.focus({ preventScroll: false })
}

// После «Хорошо» и «Рекомендовано» значения уже в пределах лимитов: ответ ставим сразу,
// чтобы уведомление не мигало до ответа сервера.
function settle(): void {
  window.clearTimeout(loadTimer)
  loadSeq++
  const now = { ...form.profile }
  answer.value = { requested: now, effective: now }
}

function acceptLimits(): void {
  const target = answer.value?.effective
  if (!target) return
  applyProfile(form.profile, target)
  settle()
  void announceLoad(t('editor.limit.accepted'))
}

function useRecommended(): void {
  if (!recommended.value) return
  applyProfile(form.profile, recommended.value)
  settle()
  void announceLoad(t('editor.limit.recommended'))
}

const templateNote = computed(() => {
  const tpl = chosenTemplate.value
  if (scenarioId.value || !tpl?.needs_editing) return ''
  return te(`templates.${tpl.id}.editNote`) ? t(`templates.${tpl.id}.editNote`) : t('templates.editNoteGeneric')
})

function serialize(): string {
  return JSON.stringify({ form, secrets: secrets.value.filter((s) => s.value || s.remove || !s.stored) })
}

const dirty = computed(() => serialize() !== snapshot.value)

function applyScenario(s: ScenarioOut): void {
  saved.value = s
  siteId.value = s.site_id
  Object.assign(form, scenarioFromApi(s))
  secrets.value = s.secrets.map((sec) => ({ name: sec.name, value: '', stored: true, remove: false }))
  snapshot.value = serialize()
  // Ответ сервера о нагрузке пришёл вместе со сценарием: ждать отдельного запроса не нужно.
  answer.value = { requested: profileFromApi(s.load_profile), effective: profileFromApi(s.effective_load_profile) }
}

onMounted(() => {
  scenarioTemplatesApi
    .list()
    .then((list) => (recommendTemplates.value = list))
    .catch(() => (recommendFailed.value = true))
})

onMounted(async () => {
  if (!scenarioId.value) {
    snapshot.value = serialize()
    templateBaseline.value = snapshot.value
    // Со страницы сайта сюда приходят с готовым сценарием, который нужно поправить: ?template=<id>.
    const wanted = typeof route.query.template === 'string' ? route.query.template : null
    if (wanted) {
      try {
        const found = (await scenarioTemplatesApi.list()).find((tpl) => tpl.id === wanted)
        // Медленный ответ не затирает то, что человек уже успел ввести.
        if (found && serialize() === snapshot.value) await applyTemplate(found)
      } catch {
        // Не вышло загрузить заготовку: остаётся пустая форма и выбор готовых сценариев выше.
      }
    }
    return
  }
  try {
    applyScenario(await scenariosApi.get(scenarioId.value))
  } catch (err) {
    loadError.value = err
  } finally {
    loading.value = false
  }
})

// Предупреждение о несохранённых изменениях при уходе со страницы.
function beforeUnload(event: BeforeUnloadEvent): void {
  if (dirty.value) event.preventDefault()
}
onMounted(() => window.addEventListener('beforeunload', beforeUnload))
onBeforeUnmount(() => window.removeEventListener('beforeunload', beforeUnload))
onBeforeRouteLeave(() => (dirty.value && !saving.value ? window.confirm(t('editor.leaveConfirm')) : true))

// ---- готовые сценарии ----

// Форма заполняется готовым сценарием через ту же модель, что и редактор; сохраняет пользователь.
async function applyTemplate(template: ScenarioTemplate | null): Promise<void> {
  // Введённое после прошлого выбора (в том числе значения секретов) не затираем без согласия.
  if (serialize() !== templateBaseline.value && !window.confirm(t('editor.replaceConfirm'))) return
  chosenKey.value = template ? template.id : 'blank'
  const next = template ? scenarioFromTemplate(template.scenario) : emptyScenario()
  if (template) next.name = te(`templates.${template.id}.name`) ? t(`templates.${template.id}.name`) : template.id
  Object.assign(form, next)
  secrets.value = (template ? secretNamesOf(next.steps) : []).map((name) => ({
    name,
    value: '',
    stored: false,
    remove: false,
  }))
  chosenTemplate.value = template
  templateBaseline.value = serialize()
  dryRun.value = null
  saveError.value = null
  localError.value = null
  await nextTick()
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  formEl.value?.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' })
  nameInput.value?.focus({ preventScroll: true })
}

// ---- поток ----

function addStep(): void {
  if (form.steps.length >= MAX_STEPS) return
  form.steps.push(newStep(form.steps.length))
}

function move(index: number, delta: number): void {
  const target = index + delta
  if (target < 0 || target >= form.steps.length) return
  const [step] = form.steps.splice(index, 1)
  if (step) form.steps.splice(target, 0, step)
}

function removeStep(index: number): void {
  if (form.steps.length > 1) form.steps.splice(index, 1)
}

// ---- секреты ----

function addSecret(name = ''): void {
  if (name && secrets.value.some((s) => s.name === name)) return
  secrets.value.push({ name, value: '', stored: false, remove: false })
}

function removeSecret(index: number): void {
  const row = secrets.value[index]
  if (!row) return
  if (row.stored) row.remove = !row.remove
  else secrets.value.splice(index, 1)
}

const secretNameErrors = computed(() =>
  secrets.value.map((s) => (!s.stored && s.name && !SECRET_NAME_RE.test(s.name) ? t('editor.secrets.invalidName') : null)),
)

const missingSecrets = computed(() => saved.value?.missing_secrets ?? [])

function secretChanges(): Record<string, string | null> {
  const out: Record<string, string | null> = {}
  for (const row of secrets.value) {
    const name = row.name.trim()
    if (!name) continue
    if (row.remove) out[name] = null
    else if (row.value) out[name] = row.value
  }
  return out
}

// ---- сохранение ----

function validateLocally(): string | null {
  attempted.value = true
  nameInvalid.value = !form.name.trim()
  // Пустое название и пустой путь показываются под полем, а не общей плашкой.
  if (nameInvalid.value || form.steps.some((step) => !step.path.trim().startsWith('/'))) return ''
  for (const [i, step] of form.steps.entries()) {
    if (step.bodyType === 'json' && jsonError(step.bodyText)) return t('editor.errors.stepJson', { n: i + 1 })
  }
  const names = form.steps.map((s) => s.name.trim())
  if (new Set(names).size !== names.length) return t('editor.errors.duplicateStepNames')
  if (secretNameErrors.value.some(Boolean)) return t('editor.secrets.invalidName')
  return null
}

// После неудачи фокус уходит на первое неверное поле формы.
async function focusFirstInvalid(): Promise<void> {
  await nextTick()
  formEl.value?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
}

/** `stay` — остаться в редакторе после создания (нужно пробному прогону); иначе новый сценарий ведёт на страницу сайта. */
async function save(options: { stay?: boolean } = {}): Promise<boolean> {
  const problem = validateLocally()
  localError.value = problem || null
  if (problem !== null) {
    void focusFirstInvalid()
    return false
  }
  saving.value = true
  saveError.value = null
  try {
    const body = scenarioToApi(form)
    let result = scenarioId.value
      ? await scenariosApi.update(scenarioId.value, body)
      : await scenariosApi.create(siteId.value ?? '', body)
    const changes = secretChanges()
    if (Object.keys(changes).length) {
      result = await scenariosApi.updateSecrets(result.id, changes)
    }
    const created = !scenarioId.value
    scenarioId.value = result.id
    applyScenario(result)
    if (created && !options.stay) {
      toasts.success(t('editor.createdNext'))
      await router.push(`/sites/${result.site_id}`)
    } else {
      toasts.success(t('editor.saved'))
      if (created) await router.replace(`/scenarios/${result.id}/edit`)
    }
    return true
  } catch (err) {
    saveError.value = err
    void focusFirstInvalid()
    return false
  } finally {
    saving.value = false
  }
}

async function runDry(): Promise<void> {
  // Dry-run выполняет сохранённую версию — несохранённые правки сначала сохраняем.
  if (dirty.value || !scenarioId.value) {
    if (!(await save({ stay: true }))) return
  }
  if (!scenarioId.value) return
  dryRunning.value = true
  dryRunError.value = null
  dryRun.value = null
  try {
    dryRun.value = await scenariosApi.dryRun(scenarioId.value)
  } catch (err) {
    dryRunError.value = err
  } finally {
    dryRunning.value = false
  }
}

async function remove(): Promise<void> {
  if (!scenarioId.value || !window.confirm(t('editor.deleteConfirm', { name: form.name }))) return
  try {
    await scenariosApi.remove(scenarioId.value)
    snapshot.value = serialize()
    toasts.success(t('editor.deleted'))
    await router.push(siteId.value ? `/sites/${siteId.value}` : '/sites')
  } catch (err) {
    toasts.error(errorText(err))
  }
}

function profileErr(field: string): string | undefined {
  const e = errors.value[`load_profile.${field}`]
  return e ? e.text : undefined
}
</script>

<template>
  <div class="page page-form">
    <TemplatePicker v-if="!scenarioId" :selected="chosenKey" @select="applyTemplate" />
    <ErrorMessage v-if="loadError" :error="loadError" />
    <Skeleton v-else-if="loading" :lines="6" :height="24" />
    <form v-else ref="formEl" class="stack form-top" novalidate @submit.prevent="save()">
      <header class="editor-head">
        <div class="field name-field">
          <LabelWithHint for="editor-name" :label="t('editor.name')" :hint="t('hint.editor.name')" />
          <input
            id="editor-name"
            ref="nameInput"
            v-model="form.name"
            name="form_name"
            class="input name-input"
            maxlength="100"
            required
            :placeholder="t('editor.namePlaceholder')"
            :aria-invalid="Boolean(errors.name) || nameInvalid"
            @input="nameInvalid = false"
          />
          <span v-if="nameInvalid" class="field-error">{{ t('editor.errors.nameRequired') }}</span>
          <span v-else-if="errors.name" class="field-error">{{ errors.name.text }}</span>
        </div>
        <div class="row">
          <span v-if="dirty" class="badge badge-warning">{{ t('editor.unsaved') }}</span>
          <RouterLink v-if="siteId" :to="`/sites/${siteId}`" class="btn">{{ t('common.back') }}</RouterLink>
          <button type="button" class="btn" :disabled="saving || dryRunning" @click="runDry">
            <Icon name="play" :size="13" />{{ dryRunning ? t('dryRun.running') : t('dryRun.button') }}
          </button>
          <button type="submit" class="btn btn-primary" :disabled="saving">
            {{ saving ? t('common.saving') : t('common.save') }}
          </button>
        </div>
      </header>

      <p v-if="templateNote" class="callout callout-warning small" role="status">{{ templateNote }}</p>
      <p v-if="localError" class="callout callout-error small" role="alert">{{ localError }}</p>
      <ErrorMessage v-if="saveError" :error="saveError" />

      <Panel :title="t('editor.profile.title')" :hint="t('hint.editor.profile')">
        <div class="stack">
          <div class="row">
            <span id="profile-type-label" class="field-label">{{ t('editor.profile.fields.type') }}</span>
            <HelpHint :term="t('editor.profile.fields.type')">
              <p v-for="type in PROFILE_TYPES" :key="type">
                <strong>{{ t(PROFILE_TYPE_KEYS[type]) }}.</strong>
                {{ shapeHints[type] }}
              </p>
            </HelpHint>
          </div>
          <div class="row" role="radiogroup" aria-labelledby="profile-type-label">
            <div v-for="type in PROFILE_TYPES" :key="type" class="row">
              <label class="checkbox profile-type">
                <input v-model="form.profile.type" type="radio" name="profile-type" :value="type" />
                {{ t(PROFILE_TYPE_KEYS[type]) }}
              </label>
              <HelpHint compact :term="t(PROFILE_TYPE_KEYS[type])" :text="shapeHints[type]" />
            </div>
          </div>
          <p class="field-hint">
            {{
              form.profile.type === 'constant'
                ? t('editor.profile.hints.constant')
                : form.profile.type === 'ramp_up'
                  ? t('editor.profile.hints.ramp_up')
                  : t('editor.profile.hints.step')
            }}
          </p>
          <div v-if="form.profile.type === 'constant'" class="form-grid">
            <div class="field">
              <LabelWithHint for="pf-rate" :label="t('editor.profile.fields.rate')" :hint="t('hint.editor.rate')" />
              <input id="pf-rate" v-model.number="form.profile.rate" name="rate" class="input num" type="number" min="0.1" step="0.1" :aria-invalid="Boolean(profileErr('rate'))" />
              <span v-if="profileErr('rate')" class="field-error">{{ profileErr('rate') }}</span>
            </div>
            <div class="field">
              <LabelWithHint for="pf-duration" :label="t('editor.profile.fields.duration_sec')" :hint="t('hint.editor.duration')" />
              <input id="pf-duration" v-model.number="form.profile.duration_sec" name="duration_sec" class="input num" type="number" min="1" step="1" :aria-invalid="Boolean(profileErr('duration_sec'))" />
              <span v-if="profileErr('duration_sec')" class="field-error">{{ profileErr('duration_sec') }}</span>
            </div>
          </div>
          <div v-else-if="form.profile.type === 'ramp_up'" class="form-grid">
            <div class="field">
              <LabelWithHint for="pf-start" :label="t('editor.profile.fields.start_rate')" :hint="t('hint.editor.rampStart')" />
              <input id="pf-start" v-model.number="form.profile.start_rate" name="start_rate" class="input num" type="number" min="0" step="0.1" :aria-invalid="Boolean(profileErr('start_rate'))" />
              <span v-if="profileErr('start_rate')" class="field-error">{{ profileErr('start_rate') }}</span>
            </div>
            <div class="field">
              <LabelWithHint for="pf-end" :label="t('editor.profile.fields.end_rate')" :hint="t('hint.editor.rampEnd')" />
              <input id="pf-end" v-model.number="form.profile.end_rate" name="end_rate" class="input num" type="number" min="0.1" step="0.1" :aria-invalid="Boolean(profileErr('end_rate'))" />
              <span v-if="profileErr('end_rate')" class="field-error">{{ profileErr('end_rate') }}</span>
            </div>
            <div class="field">
              <LabelWithHint for="pf-ramp" :label="t('editor.profile.fields.ramp_sec')" :hint="t('hint.editor.rampTime')" />
              <input id="pf-ramp" v-model.number="form.profile.ramp_sec" name="ramp_sec" class="input num" type="number" min="1" step="1" :aria-invalid="Boolean(profileErr('ramp_sec'))" />
              <span v-if="profileErr('ramp_sec')" class="field-error">{{ profileErr('ramp_sec') }}</span>
            </div>
            <div class="field">
              <LabelWithHint for="pf-hold" :label="t('editor.profile.fields.hold_sec')" :hint="t('hint.editor.hold')" />
              <input id="pf-hold" v-model.number="form.profile.hold_sec" name="hold_sec" class="input num" type="number" min="0" step="1" :aria-invalid="Boolean(profileErr('hold_sec'))" />
              <span v-if="profileErr('hold_sec')" class="field-error">{{ profileErr('hold_sec') }}</span>
            </div>
          </div>
          <div v-else class="form-grid">
            <div class="field">
              <LabelWithHint for="pf-step-start" :label="t('editor.profile.fields.start_rate')" :hint="t('hint.editor.stepStart')" />
              <input id="pf-step-start" v-model.number="form.profile.step_start_rate" name="step_start_rate" class="input num" type="number" min="0.1" step="0.1" :aria-invalid="Boolean(profileErr('start_rate'))" />
              <span v-if="profileErr('start_rate')" class="field-error">{{ profileErr('start_rate') }}</span>
            </div>
            <div class="field">
              <LabelWithHint for="pf-step-rate" :label="t('editor.profile.fields.step_rate')" :hint="t('hint.editor.stepRate')" />
              <input id="pf-step-rate" v-model.number="form.profile.step_rate" name="step_rate" class="input num" type="number" min="0.1" step="0.1" :aria-invalid="Boolean(profileErr('step_rate'))" />
              <span v-if="profileErr('step_rate')" class="field-error">{{ profileErr('step_rate') }}</span>
            </div>
            <div class="field">
              <LabelWithHint for="pf-step-duration" :label="t('editor.profile.fields.step_duration_sec')" :hint="t('hint.editor.stepDuration')" />
              <input id="pf-step-duration" v-model.number="form.profile.step_duration_sec" name="step_duration_sec" class="input num" type="number" min="5" max="3600" step="1" :aria-invalid="Boolean(profileErr('step_duration_sec'))" />
              <span v-if="profileErr('step_duration_sec')" class="field-error">{{ profileErr('step_duration_sec') }}</span>
            </div>
            <div class="field">
              <LabelWithHint for="pf-max-steps" :label="t('editor.profile.fields.max_steps')" :hint="t('hint.editor.maxSteps')" />
              <input id="pf-max-steps" v-model.number="form.profile.max_steps" name="max_steps" class="input num" type="number" min="1" max="100" step="1" :aria-invalid="Boolean(profileErr('max_steps'))" />
              <span v-if="profileErr('max_steps')" class="field-error">{{ profileErr('max_steps') }}</span>
            </div>
            <div class="field">
              <LabelWithHint for="pf-max-error" :label="t('editor.profile.fields.max_error_rate_pct')" :hint="t('hint.editor.maxError')" />
              <input id="pf-max-error" v-model.number="form.profile.max_error_rate_pct" name="max_error_rate_pct" class="input num" type="number" min="0" max="100" step="0.1" :aria-invalid="Boolean(profileErr('max_error_rate'))" />
              <span v-if="profileErr('max_error_rate')" class="field-error">{{ profileErr('max_error_rate') }}</span>
            </div>
            <div class="field">
              <LabelWithHint for="pf-max-p95" :label="t('editor.profile.fields.max_p95_ms')" :hint="t('hint.editor.maxP95')" />
              <input id="pf-max-p95" v-model.number="form.profile.max_p95_ms" name="max_p95_ms" class="input num" type="number" min="1" step="1" :placeholder="t('editor.optional')" :aria-invalid="Boolean(profileErr('max_p95_ms'))" />
              <span v-if="profileErr('max_p95_ms')" class="field-error">{{ profileErr('max_p95_ms') }}</span>
            </div>
          </div>
          <LoadLimitNotice v-if="hasClamp && limitText" :text="limitText" :recommend-blocked-reason="recommendBlockedReason" @accept="acceptLimits" @recommend="useRecommended" />
          <div v-else class="row recommend-row">
            <button type="button" class="btn btn-sm" :disabled="Boolean(recommendBlockedReason)" :aria-describedby="recommendBlockedReason ? 'recommend-reason' : undefined" @click="useRecommended">
              {{ t('editor.limit.recommend') }}
            </button>
            <HelpHint compact :term="t('editor.limit.recommend')" :text="t('hint.editor.recommend')" />
            <span v-if="recommendBlockedReason" id="recommend-reason" class="field-hint">{{ recommendBlockedReason }}</span>
          </div>
          <p v-if="visibleNote" ref="loadNoteEl" class="callout callout-success small" role="status" tabindex="-1">{{ visibleNote }}</p>
          <div v-if="summaryText" class="load-summary stack-sm">
            <p class="summary-line">{{ summaryText }}</p>
            <p v-if="loadSummary?.heavy" class="callout callout-warning small">
              <Icon name="warning" :size="14" />{{ t('editor.summary.heavy') }}
            </p>
          </div>
          <EffectiveProfile v-if="effectiveRows.length" :rows="effectiveRows" :pass-length="form.steps.length" />
        </div>
      </Panel>

      <Panel :title="t('editor.flow.title')" :hint="t('hint.editor.flow')" :description="t('editor.flow.count', { n: form.steps.length, max: MAX_STEPS })">
        <template #actions>
          <button type="button" class="btn btn-sm" :disabled="form.steps.length >= MAX_STEPS" @click="addStep">
            <Icon name="plus" :size="12" />{{ t('editor.flow.add') }}
          </button>
        </template>
        <div class="stack">
          <p class="field-hint">
            {{ t('editor.flow.templating') }} <code>{{ TEMPLATE_VAR }}</code>, <code>{{ TEMPLATE_SECRET }}</code>
          </p>
          <p v-if="errors.flow" class="field-error">{{ errors.flow.text }} <span v-if="errors.flow.detail" class="muted">{{ errors.flow.detail }}</span></p>
          <StepEditor
            v-for="(step, index) in form.steps"
            :key="step.uid"
            v-model="form.steps[index]!"
            :index="index"
            :count="form.steps.length"
            :errors="errors"
            :submitted="attempted"
            @up="move(index, -1)"
            @down="move(index, 1)"
            @remove="removeStep(index)"
          />
          <p v-if="form.steps.length >= MAX_STEPS" class="field-hint">{{ t('editor.flow.max', { max: MAX_STEPS }) }}</p>
        </div>
      </Panel>

      <Panel :title="t('editor.slo.title')" :hint="t('hint.editor.slo')" :description="t('editor.slo.explain')">
        <div class="form-grid">
          <div class="field">
            <LabelWithHint for="slo-p95" :label="t('editor.slo.p95')" :hint="t('hint.editor.sloP95')" />
            <input id="slo-p95" v-model.number="form.sloP95Ms" name="slo_p95_ms" class="input num" type="number" min="1" step="1" placeholder="500" :aria-invalid="Boolean(errors.slo_p95_ms)" />
            <span v-if="errors.slo_p95_ms" class="field-error">{{ errors.slo_p95_ms.text }}</span>
          </div>
          <div class="field">
            <LabelWithHint for="slo-error" :label="t('editor.slo.errorRatePct')" :hint="t('hint.editor.sloError')" />
            <input id="slo-error" v-model.number="form.sloErrorPct" name="slo_error_pct" class="input num" type="number" min="0" max="100" step="0.1" placeholder="1" :aria-invalid="Boolean(errors.slo_max_error_rate)" />
            <span v-if="errors.slo_max_error_rate" class="field-error">{{ errors.slo_max_error_rate.text }}</span>
          </div>
          <div class="field">
            <LabelWithHint for="slo-apdex" :label="t('editor.slo.apdexT')" :hint="t('hint.editor.apdexT')" />
            <input id="slo-apdex" v-model.number="form.apdexTMs" name="apdex_t_ms" class="input num" type="number" min="10" max="60000" step="10" :aria-invalid="Boolean(errors.apdex_t_ms)" />
            <span v-if="errors.apdex_t_ms" class="field-error">{{ errors.apdex_t_ms.text }}</span>
            <span v-else class="field-hint">{{ t('editor.slo.apdexHint') }}</span>
          </div>
        </div>
      </Panel>

      <Panel :title="t('editor.secrets.title')" :hint="t('hint.editor.secrets')">
        <div class="stack">
          <p class="field-hint">{{ t('editor.secrets.hint') }}</p>
          <div v-if="missingSecrets.length" class="callout callout-warning small" role="status">
            <div class="stack-sm">
              <span>{{ t('editor.secrets.missing', { n: missingSecrets.length }, missingSecrets.length) }}</span>
              <div class="row">
                <button v-for="name in missingSecrets" :key="name" type="button" class="btn btn-sm mono" @click="addSecret(name)">
                  <Icon name="plus" :size="11" />{{ name }}
                </button>
              </div>
            </div>
          </div>
          <div v-for="(row, index) in secrets" :key="index" class="secret-row" :class="{ removed: row.remove }">
            <div class="field">
              <LabelWithHint :for="`secret-name-${index}`" :label="t('editor.secrets.name')" :hint="t('hint.editor.secretName')" />
              <input
                :id="`secret-name-${index}`"
                v-model="row.name"
                name="row_name"
                class="input mono"
                :readonly="row.stored"
                maxlength="50"
                :placeholder="t('editor.secrets.name')"
                :aria-label="`${t('editor.secrets.name')} ${index + 1}`"
                :aria-invalid="Boolean(secretNameErrors[index])"
              />
            </div>
            <div class="field">
              <LabelWithHint :for="`secret-value-${index}`" :label="t('editor.secrets.value')" :hint="t('hint.editor.secretValue')" />
              <input
                :id="`secret-value-${index}`"
                v-model="row.value"
                name="row_value"
                class="input mono"
                type="password"
                autocomplete="new-password"
                :disabled="row.remove"
                :placeholder="row.stored ? t('editor.secrets.storedPlaceholder') : t('editor.secrets.value')"
                :aria-label="`${t('editor.secrets.value')} ${row.name || index + 1}`"
              />
            </div>
            <button type="button" class="btn btn-sm" @click="removeSecret(index)">
              {{ row.remove ? t('editor.secrets.undo') : t('common.delete') }}
            </button>
            <span v-if="secretNameErrors[index]" class="field-error full">{{ secretNameErrors[index] }}</span>
            <span v-else-if="row.remove" class="field-hint full">{{ t('editor.secrets.willRemove') }}</span>
          </div>
          <div><button type="button" class="btn btn-sm" @click="addSecret()"><Icon name="plus" :size="12" />{{ t('editor.secrets.add') }}</button></div>
        </div>
      </Panel>

      <Panel :title="t('dryRun.title')" :hint="t('hint.editor.dryRun')" :description="t('dryRun.hint')">
        <template #actions>
          <button type="button" class="btn btn-sm" :disabled="saving || dryRunning" @click="runDry">
            <Icon name="play" :size="12" />{{ dryRunning ? t('dryRun.running') : t('dryRun.button') }}
          </button>
        </template>
        <Skeleton v-if="dryRunning" :lines="3" />
        <ErrorMessage v-else-if="dryRunError" :error="dryRunError" />
        <DryRunResult v-else-if="dryRun" :result="dryRun" />
        <p v-else class="muted small">{{ t('dryRun.empty') }}</p>
      </Panel>

      <div v-if="scenarioId" class="row-between danger">
        <span class="small muted">{{ t('editor.deleteText') }}</span>
        <button type="button" class="btn btn-danger" @click="remove"><Icon name="trash" :size="13" />{{ t('editor.delete') }}</button>
      </div>
    </form>
  </div>
</template>

<style scoped>
.editor-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-3);
  flex-wrap: wrap;
}

.form-top {
  scroll-margin-top: var(--space-3);
}

.load-summary {
  border-top: 1px solid var(--border);
  padding-top: var(--space-2);
}

.summary-line {
  margin: 0;
  font-weight: 500;
}

.name-field {
  flex: 1;
  min-width: 220px;
  max-width: 480px;
}

.name-input {
  font-size: var(--fs-lg);
  font-weight: 600;
}

.profile-type {
  padding: 4px 10px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius);
}

.recommend-row {
  gap: var(--space-1);
}

.secret-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.5fr) auto;
  gap: var(--space-1);
}

.secret-row.removed input {
  text-decoration: line-through;
  opacity: 0.6;
}

.secret-head {
  font-size: var(--fs-sm);
  font-weight: 500;
  color: var(--text-muted);
}

.secret-row .full {
  grid-column: 1 / -1;
}

.danger {
  border-top: 1px solid var(--border);
  padding-top: var(--space-3);
}
</style>
