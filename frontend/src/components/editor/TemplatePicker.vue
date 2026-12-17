<script setup lang="ts">
// Выбор готового сценария перед формой: шесть заготовок с сервера и пустой сценарий.
// Выбор ничего не сохраняет: форма заполняется, сохраняет пользователь.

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

defineProps<{ selected: string | null }>()
const emit = defineEmits<{ select: [template: ScenarioTemplate | null] }>()

const { t, te } = useI18n()
const text = useLoadText()
const templates = useResource(() => scenarioTemplatesApi.list())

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
    }
  }),
)

function choose(template: ScenarioTemplate | null): void {
  emit('select', template)
}
</script>

<template>
  <Panel :title="t('templates.title')" :description="t('templates.intro')">
    <Skeleton v-if="templates.loading.value && !templates.data.value" :lines="3" />
    <ErrorMessage v-else-if="templates.error.value" :error="templates.error.value" retry @retry="templates.reload()" />
    <ul v-else class="choices">
      <li v-for="item in items" :key="item.template.id">
        <button type="button" class="choice" :aria-pressed="selected === item.template.id" @click="choose(item.template)">
          <span class="choice-name">{{ item.name }}</span>
          <span v-if="item.description" class="choice-text">{{ item.description }}</span>
          <span v-if="item.load" class="choice-load">{{ item.load }}</span>
          <span v-if="item.template.needs_editing" class="badge badge-warning">{{ t('templates.needsEditing') }}</span>
        </button>
      </li>
    </ul>
    <p class="blank-row">
      <button type="button" class="btn" :aria-pressed="selected === 'blank'" @click="choose(null)">
        {{ t('templates.blank') }}
      </button>
    </p>
  </Panel>
</template>

<style scoped>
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

.choice:hover {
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
