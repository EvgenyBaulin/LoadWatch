<script setup lang="ts">
// Бейдж или пометка, которые сами показывают пояснение: наведение, фокус или нажатие.

import HelpHint from './HelpHint.vue'

defineProps<{ tone: 'neutral' | 'success' | 'warning' | 'error' | 'info' | 'accent'; label: string; hint: string }>()
</script>

<template>
  <HelpHint :term="label" :text="hint">
    <template #trigger>
      <span class="badge badge-hint" :class="`badge-${tone}`">{{ label }}</span>
    </template>
  </HelpHint>
</template>

<style scoped>
.badge-hint {
  border-bottom: 1px dotted currentColor;
}
</style>
