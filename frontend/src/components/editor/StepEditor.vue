<script setup lang="ts">
// Один шаг потока: метод, путь, заголовки, тело, извлечение переменных, проверки, пауза.

import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { BodyType, ExtractSource } from '@/api/types'
import type { FieldError } from '@/composables/useErrorText'
import { tk } from '@/i18n'
import { BODY_TYPE_KEYS, EXTRACT_SOURCE_KEYS } from '@/i18n/labels'
import { HTTP_METHODS, jsonError, type StepForm } from '@/utils/scenarioForm'
import HelpHint from '@/components/HelpHint.vue'
import Icon from '@/components/Icon.vue'
import LabelWithHint from '@/components/LabelWithHint.vue'
import KeyValueEditor from './KeyValueEditor.vue'

const props = defineProps<{
  index: number
  count: number
  errors: Record<string, FieldError>
  /** Пользователь уже пробовал сохранить: пустой путь показывается как ошибка. */
  submitted?: boolean
}>()
const emit = defineEmits<{ up: []; down: []; remove: [] }>()
const step = defineModel<StepForm>({ required: true })
const { t } = useI18n()
const expanded = ref(true)

// «Дополнительно» открыто сразу, если там уже что-то заполнено или есть ошибка в этих полях.
const advancedFilled = computed(() => {
  const s = step.value
  return (
    s.headers.length > 0 ||
    s.bodyType !== 'none' ||
    s.extract.length > 0 ||
    s.expectedStatus.trim() !== '' ||
    s.assertContains.trim() !== '' ||
    Number(s.thinkMs) > 0
  )
})
const advancedOpen = ref(advancedFilled.value)
const ADVANCED_FIELDS = ['headers', 'body', 'extract', 'expected_status', 'assert_contains', 'think_ms']

const BODY_TYPES: (BodyType | 'none')[] = ['none', 'json', 'form', 'raw']
const SOURCES: ExtractSource[] = ['json', 'header', 'cookie', 'regex']

const prefix = computed(() => `flow.${props.index}`)
const id = computed(() => `step-${step.value.uid}`)

function err(field: string): FieldError | undefined {
  return props.errors[`${prefix.value}.${field}`]
}

// Ошибки полей, у которых нет своего места в форме (например, неизвестное поле), — списком внизу.
const SHOWN = ['name', 'path', 'headers', 'body', 'expected_status', 'assert_contains', 'think_ms', 'extract']
const otherErrors = computed(() =>
  Object.entries(props.errors).filter(
    ([path]) => path.startsWith(`${prefix.value}.`) && !SHOWN.some((f) => path.startsWith(`${prefix.value}.${f}`)),
  ),
)

const advancedHasError = computed(() =>
  Object.keys(props.errors).some((path) => ADVANCED_FIELDS.some((f) => path.startsWith(`${prefix.value}.${f}`))),
)
watch(advancedHasError, (has) => {
  if (has) advancedOpen.value = true
})

const stepErrors = computed(() =>
  Object.entries(props.errors).filter(([path]) => path === prefix.value || path.startsWith(`${prefix.value}.`)),
)

const bodyJsonError = computed(() => (step.value.bodyType === 'json' ? jsonError(step.value.bodyText) : null))
const pathRelativeError = computed(() => {
  const path = step.value.path.trim()
  if (!path) return props.submitted ? t('editor.step.pathRequired') : null
  return path.startsWith('/') ? null : t('editor.step.pathRelative')
})

function addRule(): void {
  step.value.extract = [...step.value.extract, { var: '', source: 'json', expr: '' }]
}

function removeRule(index: number): void {
  step.value.extract = step.value.extract.filter((_, i) => i !== index)
}

const EXPR_PLACEHOLDER: Record<ExtractSource, string> = {
  json: tk('editor.extract.placeholders.json'),
  header: tk('editor.extract.placeholders.header'),
  cookie: tk('editor.extract.placeholders.cookie'),
  regex: tk('editor.extract.placeholders.regex'),
}
</script>

<template>
  <article class="step" :aria-labelledby="`${id}-title`" :class="{ invalid: stepErrors.length || bodyJsonError || pathRelativeError }">
    <header class="step-head">
      <button
        type="button"
        class="btn btn-ghost btn-sm toggle"
        :aria-expanded="expanded"
        :aria-controls="`${id}-body`"
        @click="expanded = !expanded"
      >
        <Icon name="chevronDown" :size="12" :class="{ collapsed: !expanded }" />
        <span :id="`${id}-title`" class="step-title">
          {{ t('editor.step.title', { n: index + 1 }) }}
          <span class="mono muted">{{ step.method }} {{ step.path }}</span>
        </span>
      </button>
      <div class="row">
        <button type="button" class="btn btn-ghost btn-icon btn-sm" :disabled="index === 0" :aria-label="t('editor.step.moveUp', { n: index + 1 })" @click="emit('up')">
          <Icon name="up" :size="13" />
        </button>
        <button type="button" class="btn btn-ghost btn-icon btn-sm" :disabled="index === count - 1" :aria-label="t('editor.step.moveDown', { n: index + 1 })" @click="emit('down')">
          <Icon name="down" :size="13" />
        </button>
        <button type="button" class="btn btn-ghost btn-icon btn-sm" :disabled="count === 1" :aria-label="t('editor.step.remove', { n: index + 1 })" @click="emit('remove')">
          <Icon name="trash" :size="13" />
        </button>
      </div>
    </header>

    <div v-show="expanded" :id="`${id}-body`" class="step-body">
      <div class="grid-main">
        <div class="field">
          <LabelWithHint :for="`${id}-name`" :label="t('editor.step.name')" :hint="t('hint.editor.stepName')" />
          <input :id="`${id}-name`" v-model="step.name" name="step_name" class="input" maxlength="100" required :aria-invalid="Boolean(err('name'))" />
          <span v-if="err('name')" class="field-error">{{ err('name')?.text }}</span>
        </div>
        <div class="field">
          <LabelWithHint :for="`${id}-method`" :label="t('editor.step.method')" :hint="t('hint.editor.stepMethod')" />
          <select :id="`${id}-method`" v-model="step.method" name="step_method" class="select">
            <option v-for="m in HTTP_METHODS" :key="m" :value="m">{{ m }}</option>
          </select>
        </div>
        <div class="field path">
          <LabelWithHint :for="`${id}-path`" :label="t('editor.step.path')" :hint="t('hint.editor.stepPath')" />
          <input
            :id="`${id}-path`"
            v-model="step.path"
            name="path"
            :data-step-path="index"
            class="input mono"
            maxlength="2000"
            required
            :placeholder="t('editor.step.pathPlaceholder')"
            :aria-invalid="Boolean(err('path') || pathRelativeError)"
          />
          <span v-if="pathRelativeError" class="field-error">{{ pathRelativeError }}</span>
          <span v-if="err('path')" class="field-error">{{ err('path')?.text }}</span>
        </div>
      </div>

      <details class="advanced" :open="advancedOpen" @toggle="advancedOpen = ($event.target as HTMLDetailsElement).open">
        <summary>
          {{ t('editor.step.advanced') }}
          <span @click.stop><HelpHint compact :term="t('editor.step.advanced')" :text="t('hint.editor.advanced')" /></span>
          <span class="muted small">{{ t('editor.step.advancedHint') }}</span>
        </summary>
        <div class="advanced-body">
          <KeyValueEditor
            v-model="step.headers"
            :legend="t('editor.step.headers')"
            :hint="t('hint.editor.stepHeaders')"
            :key-placeholder="t('editor.step.headerName')"
            :value-placeholder="t('editor.step.headerValue')"
            :error="err('headers')?.text"
          />

          <fieldset class="stack-sm" :aria-labelledby="`${id}-body-title`">
            <span class="label-line">
              <span :id="`${id}-body-title`" class="legend-text">{{ t('editor.body.title') }}</span>
              <HelpHint :term="t('editor.body.title')" :text="t('hint.editor.body')" />
            </span>
            <div class="row" role="radiogroup" :aria-label="t('editor.body.type')">
              <label v-for="type in BODY_TYPES" :key="type" class="checkbox">
                <input v-model="step.bodyType" type="radio" :name="`${id}-body-type`" :value="type" />
                {{ t(BODY_TYPE_KEYS[type]) }}
              </label>
              <HelpHint compact :term="t('editor.body.type')" :text="t('hint.editor.bodyType')" />
            </div>
            <template v-if="step.bodyType === 'json' || step.bodyType === 'raw'">
              <HelpHint compact :term="t('editor.body.content')" :text="t('hint.editor.bodyContent')" />
              <textarea
                v-model="step.bodyText"
                name="body_text"
                class="textarea"
                rows="5"
                spellcheck="false"
                :aria-label="t('editor.body.content')"
                :aria-invalid="Boolean(bodyJsonError || err('body'))"
                :placeholder="step.bodyType === 'json' ? t('editor.body.jsonPlaceholder') : t('editor.body.rawPlaceholder')"
              />
              <span v-if="bodyJsonError" class="field-error" role="alert">{{ t('editor.body.invalidJson', { error: bodyJsonError }) }}</span>
              <span v-else-if="step.bodyType === 'json' && step.bodyText.trim()" class="field-hint text-success">{{ t('editor.body.validJson') }}</span>
            </template>
            <KeyValueEditor
              v-if="step.bodyType === 'form'"
              v-model="step.bodyForm"
              :legend="t('editor.body.formFields')"
              :hint="t('hint.editor.formFields')"
              :key-placeholder="t('editor.body.fieldName')"
              :value-placeholder="t('editor.body.fieldValue')"
            />
            <div v-if="step.bodyType !== 'none'" class="field ct">
              <LabelWithHint :for="`${id}-ctype`" :label="t('editor.body.contentType')" :hint="t('hint.editor.contentType')" />
              <input :id="`${id}-ctype`" v-model="step.contentType" name="content_type" class="input mono" maxlength="200" :placeholder="t('editor.body.contentTypePlaceholder')" />
            </div>
            <span v-if="err('body')" class="field-error">{{ err('body')?.text }}</span>
          </fieldset>

          <fieldset class="stack-sm" :aria-labelledby="`${id}-extract-title`">
            <span class="label-line">
              <span :id="`${id}-extract-title`" class="legend-text">{{ t('editor.extract.title') }}</span>
              <HelpHint :term="t('editor.extract.title')" :text="t('hint.editor.extract')" />
            </span>
            <p class="field-hint hint-row">
              {{ t('editor.extract.hint') }}
            </p>
            <div v-for="(rule, ri) in step.extract" :key="ri" class="extract-row">
              <div class="field">
                <LabelWithHint :for="`${id}-extract-${ri}-var`" :label="t('editor.extract.var')" :hint="t('hint.editor.extractVar')" />
                <input :id="`${id}-extract-${ri}-var`" v-model="rule.var" name="var" class="input mono" maxlength="50" :placeholder="t('editor.extract.var')" :aria-invalid="Boolean(err(`extract.${ri}.var`))" />
              </div>
              <div class="field">
                <LabelWithHint :for="`${id}-extract-${ri}-source`" :label="t('editor.extract.source')" :hint="t('hint.editor.extractSource')" />
                <select :id="`${id}-extract-${ri}-source`" v-model="rule.source" name="rule_source" class="select">
                  <option v-for="src in SOURCES" :key="src" :value="src">{{ t(EXTRACT_SOURCE_KEYS[src]) }}</option>
                </select>
              </div>
              <div class="field">
                <LabelWithHint :for="`${id}-extract-${ri}-expr`" :label="t('editor.extract.expr')" :hint="t('hint.editor.extractExpr')" />
                <input :id="`${id}-extract-${ri}-expr`" v-model="rule.expr" name="expr" class="input mono" maxlength="500" :placeholder="t(EXPR_PLACEHOLDER[rule.source])" :aria-invalid="Boolean(err(`extract.${ri}.expr`))" />
              </div>
              <button type="button" class="btn btn-ghost btn-icon btn-sm" :aria-label="t('common.removeRow', { n: ri + 1 })" @click="removeRule(ri)">
                <Icon name="trash" :size="13" />
              </button>
              <span v-if="err(`extract.${ri}.var`) || err(`extract.${ri}.expr`)" class="field-error full">
                {{ (err(`extract.${ri}.var`) ?? err(`extract.${ri}.expr`))?.text }}
              </span>
            </div>
            <div><button type="button" class="btn btn-sm" @click="addRule"><Icon name="plus" :size="12" />{{ t('editor.extract.add') }}</button></div>
          </fieldset>

          <div class="grid-checks">
            <div class="field">
              <LabelWithHint :for="`${id}-status`" :label="t('editor.step.expectedStatus')" :hint="t('hint.editor.expectedStatus')" />
              <input :id="`${id}-status`" v-model="step.expectedStatus" name="expected_status" class="input mono" :placeholder="t('editor.step.expectedStatusPlaceholder')" :aria-invalid="Boolean(err('expected_status'))" />
              <span v-if="err('expected_status')" class="field-error">{{ err('expected_status')?.text }}</span>
              <span v-else class="field-hint">{{ t('editor.step.expectedStatusHint') }}</span>
            </div>
            <div class="field">
              <LabelWithHint :for="`${id}-assert`" :label="t('editor.step.assertContains')" :hint="t('hint.editor.assertContains')" />
              <input :id="`${id}-assert`" v-model="step.assertContains" name="assert_contains" class="input" maxlength="1000" :placeholder="t('editor.step.assertPlaceholder')" :aria-invalid="Boolean(err('assert_contains'))" />
              <span v-if="err('assert_contains')" class="field-error">{{ err('assert_contains')?.text }}</span>
            </div>
            <div class="field">
              <LabelWithHint :for="`${id}-think`" :label="t('editor.step.thinkMs')" :hint="t('hint.editor.thinkMs')" />
              <input :id="`${id}-think`" v-model.number="step.thinkMs" name="think_ms" class="input num" type="number" min="0" max="60000" step="100" :aria-invalid="Boolean(err('think_ms'))" />
              <span v-if="err('think_ms')" class="field-error">{{ err('think_ms')?.text }}</span>
            </div>
          </div>
        </div>
      </details>

      <ul v-if="otherErrors.length" class="other-errors">
        <li v-for="[path, e] in otherErrors" :key="path" class="field-error">
          {{ e.text }}
        </li>
      </ul>
    </div>
  </article>
</template>

<style scoped>
.step {
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--surface-2);
}

.step.invalid {
  border-color: var(--error);
}

.step-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding: var(--space-1) var(--space-2);
  border-bottom: 1px solid var(--border);
}

.toggle {
  height: auto;
  min-height: 28px;
  min-width: 0;
  justify-content: flex-start;
  overflow: hidden;
}

.step-title {
  font-weight: 600;
  display: inline-flex;
  gap: var(--space-2);
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.hint-row {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  flex-wrap: wrap;
  margin: 0;
}

.collapsed {
  transform: rotate(-90deg);
}

.step-body {
  padding: var(--space-3);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.grid-main {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 110px minmax(0, 2fr);
  gap: var(--space-2);
}

.grid-checks {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(180px, 100%), 1fr));
  gap: var(--space-2);
}

/* Подпись, поле и пояснение полей одной строки лежат на общих линиях (см. .form-grid). */
.grid-main,
.grid-checks {
  align-items: end;
}

.grid-main > .field,
.grid-checks > .field {
  display: grid;
  grid-template-rows: subgrid;
  grid-row: span 3;
  row-gap: 4px;
  align-content: end;
}

.grid-main > .field > :first-child,
.grid-checks > .field > :first-child {
  align-self: end;
}

.advanced > summary {
  cursor: pointer;
  font-weight: 500;
  color: var(--accent-text);
  width: fit-content;
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1) var(--space-2);
  align-items: baseline;
}

.advanced > summary .muted {
  font-weight: 400;
}

.advanced-body {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  margin-top: var(--space-3);
}

.extract-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 150px minmax(0, 2fr) auto;
  align-items: end;
  gap: var(--space-1);
}

.extract-row .full {
  grid-column: 1 / -1;
}

.ct {
  max-width: 320px;
}

.other-errors {
  margin: 0;
  padding-left: var(--space-4);
}

@media (max-width: 720px) {
  .grid-main,
  .extract-row {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
