<script setup lang="ts">
// Подпись поля с кнопкой подсказки рядом. Кнопка стоит вне <label>, чтобы подпись
// оставалась связанной именно с полем ввода (атрибут for).

import { computed } from 'vue'
import HelpHint from './HelpHint.vue'

const props = defineProps<{ label: string; for: string; hint: string }>()

// Последнее слово подписи и кнопка подсказки не разрываются: «?» всегда на одной строке со словом.
const parts = computed(() => {
  const text = props.label.trim()
  const cut = text.lastIndexOf(' ')
  return cut < 0 ? { head: '', tail: text } : { head: text.slice(0, cut + 1), tail: text.slice(cut + 1) }
})
</script>

<template>
  <span class="label-row">
    <label v-if="parts.head" class="field-label" :for="$props.for">{{ parts.head }}</label>
    <span class="tail">
      <label class="field-label" :for="$props.for">{{ parts.tail }}</label>
      <HelpHint :term="label" :text="hint" />
    </span>
  </span>
</template>

<style scoped>
.label-row {
  display: flex;
  align-items: center;
  column-gap: 0.3em;
  flex-wrap: wrap;
}

.tail {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  white-space: nowrap;
}
</style>
