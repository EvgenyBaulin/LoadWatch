<script setup lang="ts">
// Готовые сценарии: шесть заготовок с сервера. Два режима:
// «pick» (редактор) — выбор заполняет форму, ничего не сохраняется, есть пустой сценарий;
// «add» (страница сайта) — у каждой карточки кнопка, которая сразу добавляет сценарий сайту.

import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { scenarioTemplatesApi } from '@/api/endpoints'
import type { ScenarioTemplate } from '@/api/types'
import ErrorMessage from '@/components/ErrorMessage.vue'
import Panel from '@/components/Panel.vue'
import Skeleton from '@/components/Skeleton.vue'
import { useLoadText } from '@/composables/useLoadText'
import { useResource } from '@/composables/useResource'
import { profileFromApi } from '@/utils/scenarioForm'
import { summarizeLoad } from '@/utils/loadSummary'
import HelpHint from '@/components/HelpHint.vue'

withDefaults(
  defineProps<{
    selected?: string | null
    mode?: 'pick' | 'add'
    /** Без рамки и заголовка: блок вставляется внутрь другой панели. */
    bare?: boolean
    /** Заготовка, которую сейчас добавляют (кнопка недоступна). */
    busyId?: string | null
  }>(),
  { selected: null, mode: 'pick', bare: false, busyId: null },
)
const emit = defineEmits<{ select: [template: ScenarioTemplate | null]; add: [template: ScenarioTemplate] }>()

const { t, te } = useI18n()
const text = useLoadText()
const templates = useResource(() => scenarioTemplatesApi.list())

// Пояснения к шести готовым сценариям (ключи статические, чтобы их видели проверки локалей).
const TEMPLATE_HINTS = computed<Record<string, string>>(() => ({
  quick_check: t('hint.editor.template.quick_check'),
  normal_day: t('hint.editor.template.normal_day'),
  gradual_growth: t('hint.editor.template.gradual_growth'),
  find_ceiling: t('hint.editor.template.find_ceiling'),
  login_flow: t('hint.editor.template.login_flow'),
  api_health: t('hint.editor.template.api_health'),
}))

const items = computed(() =>
  (templates.data.value ?? []).map((tpl) => {
    const summary = summarizeLoad(
      profileFromApi(tpl.scenario.load_profile as unknown as Record<string, unknown>),
      tpl.scenario.flow.length,
    )
    return {
      template: tpl,
      // Неизвестный сервером id показываем как есть.
      name: te(`templates.${tpl.id}.name`) ? t(`templates.${tpl.id}.name`) : tpl.id,
      description: te(`templates.${tpl.id}.description`) ? t(`templates.${tpl.id}.description`) : '',
      load: summary ? text.cardLine(summary) : '',
      hint: TEMPLATE_HINTS.value[tpl.id] ?? '',
    }
  }),
)

function choose(template: ScenarioTemplate | null): void {
  emit('select', template)
}
</script>

<template>
  <component :is="bare ? 'div' : Panel" v-bind="bare ? {} : { title: t('templates.title'), description: t('templates.intro'), hint: t('hint.editor.templates') }">
    <Skeleton v-if="templates.loading.value && !templates.data.value" :lines="3" />
    <ErrorMessage v-else-if="templates.error.value" :error="templates.error.value" retry @retry="templates.reload()" />
    <ul v-else class="choices">
      <li v-for="item in items" :key="item.template.id">
        <div v-if="mode === 'pick'" class="pick">
          <button
            type="button"
            class="choice"
            :aria-pressed="selected === item.template.id"
            @click="choose(item.template)"
          >
            <span class="choice-name">{{ item.name }}</span>
            <span v-if="item.description" class="choice-text">{{ item.description }}</span>
            <span v-if="item.load" class="choice-load">{{ item.load }}</span>
            <span v-if="item.template.needs_editing" class="badge badge-warning">{{ t('templates.needsEditing') }}</span>
          </button>
          <HelpHint v-if="item.hint" class="pick-hint" compact :term="item.name" :text="item.hint" />
        </div>
        <div v-else class="choice card">
          <span class="choice-name-row">
            <span class="choice-name">{{ item.name }}</span>
            <HelpHint v-if="item.hint" compact :term="item.name" :text="item.hint" />
          </span>
          <span v-if="item.description" class="choice-text">{{ item.description }}</span>
          <span v-if="item.load" class="choice-load">{{ item.load }}</span>
          <span v-if="item.template.needs_editing" class="badge badge-warning">{{ t('templates.needsEditing') }}</span>
          <button
            type="button"
            class="btn btn-sm add"
            :disabled="busyId !== null"
            :aria-label="`${item.template.needs_editing ? t('templates.configureAndAdd') : t('templates.add')}: ${item.name}`"
            @click="emit('add', item.template)"
          >
            {{ busyId === item.template.id ? t('common.saving') : item.template.needs_editing ? t('templates.configureAndAdd') : t('templates.add') }}
          </button>
        </div>
      </li>
    </ul>
    <p v-if="mode === 'pick' && !templates.error.value" class="blank-row">
      <button type="button" class="btn" :aria-pressed="selected === 'blank'" @click="choose(null)">
        {{ t('templates.blank') }}
      </button>
    </p>
  </component>
</template>

<style scoped>
.pick {
  position: relative;
  height: 100%;
}

.pick > .choice {
  height: 100%;
}

.pick-hint {
  position: absolute;
  top: 4px;
  right: 4px;
}

.choice-name-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-1);
}

.choices {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
}

@media (min-width: 640px) {
  .choices {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (min-width: 960px) {
  .choices {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

.blank-row {
  margin: var(--space-3) 0 0;
}

.blank-row .btn[aria-pressed='true'] {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.choices > li {
  display: flex;
  min-width: 0;
}

.choice {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-1);
  width: 100%;
  padding: var(--space-3);
  font: inherit;
  text-align: left;
  color: var(--text);
  background: var(--surface-2);
  border: 2px solid var(--border-strong);
  border-radius: var(--radius);
  cursor: pointer;
}

.choice.card {
  cursor: default;
  height: 100%;
}

.choice.card .add {
  margin-top: auto;
  align-self: flex-start;
}

button.choice:hover {
  background: var(--surface-hover);
}

.choice[aria-pressed='true'] {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.choice-name {
  font-weight: 600;
}

.choice-text {
  font-size: var(--fs-md);
  color: var(--text-muted);
}

.choice-load {
  font-size: var(--fs-sm);
  color: var(--text);
  font-variant-numeric: tabular-nums;
}
</style>
