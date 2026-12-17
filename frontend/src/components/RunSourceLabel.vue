<script setup lang="ts">
// Источник запуска («Вручную», «По расписанию», «CI») с пояснением по наведению.

import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { RunSource } from '@/api/types'
import { RUN_SOURCE_KEYS } from '@/i18n/labels'
import HelpHint from './HelpHint.vue'

const props = defineProps<{ source: RunSource; badge?: boolean }>()
const { t } = useI18n()

const label = computed(() => t(RUN_SOURCE_KEYS[props.source]))
const hint = computed(() => {
  const texts: Record<RunSource, string> = {
    manual: t('hint.source.manual'),
    schedule: t('hint.source.schedule'),
    hook: t('hint.source.hook'),
  }
  return texts[props.source]
})
</script>

<template>
  <HelpHint :term="label" :text="hint">
    <template #trigger>
      <span :class="badge ? 'badge badge-neutral badge-hint' : 'term'">{{ label }}</span>
    </template>
  </HelpHint>
</template>

<style scoped>
.term {
  border-bottom: 1px dotted currentColor;
}

.badge-hint {
  border-bottom: 1px dotted currentColor;
}
</style>
