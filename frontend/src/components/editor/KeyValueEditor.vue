<script setup lang="ts">
// Список пар «ключ — значение» (заголовки, поля формы).

import { useId } from 'vue'
import { useI18n } from 'vue-i18n'
import type { KeyValue } from '@/utils/scenarioForm'
import HelpHint from '@/components/HelpHint.vue'
import Icon from '@/components/Icon.vue'
import LabelWithHint from '@/components/LabelWithHint.vue'

defineProps<{ legend: string; hint: string; keyPlaceholder: string; valuePlaceholder: string; error?: string }>()
const legendId = useId()
const items = defineModel<KeyValue[]>({ required: true })
const { t } = useI18n()

function add(): void {
  items.value = [...items.value, { key: '', value: '' }]
}

function remove(index: number): void {
  items.value = items.value.filter((_, i) => i !== index)
}
</script>

<template>
  <div class="kv" role="group" :aria-labelledby="legendId">
    <div class="kv-legend">
      <span :id="legendId">{{ legend }}</span>
      <HelpHint compact :term="legend" :text="hint" />
    </div>
    <div v-for="(item, index) in items" :key="index" class="kv-row">
      <div class="field">
        <LabelWithHint :for="`${legendId}-${index}-key`" :label="keyPlaceholder" :hint="t('hint.editor.pairName')" />
        <input :id="`${legendId}-${index}-key`" v-model="item.key" name="item_key" class="input mono" :aria-invalid="Boolean(error)" :placeholder="keyPlaceholder" />
      </div>
      <div class="field">
        <LabelWithHint :for="`${legendId}-${index}-value`" :label="valuePlaceholder" :hint="t('hint.editor.pairValue')" />
        <input :id="`${legendId}-${index}-value`" v-model="item.value" name="item_value" class="input mono" :placeholder="valuePlaceholder" />
      </div>
      <button type="button" class="btn btn-ghost btn-icon btn-sm" :aria-label="t('common.removeRow', { n: index + 1 })" @click="remove(index)">
        <Icon name="trash" :size="13" />
      </button>
    </div>
    <p v-if="error" class="field-error">{{ error }}</p>
    <button type="button" class="btn btn-sm" @click="add"><Icon name="plus" :size="12" />{{ t('common.addRow') }}</button>
  </div>
</template>

<style scoped>
.kv {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  align-items: flex-start;
}

.kv-legend {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  font-weight: 500;
}

.kv-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.5fr) auto;
  gap: var(--space-1);
  width: 100%;
  align-items: end;
}
@media (max-width: 480px) {
  .kv-row { grid-template-columns: minmax(0, 1fr); }
}
</style>
