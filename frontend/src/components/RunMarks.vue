<script setup lang="ts">
// Отметки запуска: генератор перегружен, стало хуже, цель выполнена или нет. У каждой есть пояснение.

import { useI18n } from 'vue-i18n'
import HintBadge from './HintBadge.vue'

defineProps<{ saturated?: boolean; regression?: boolean; sloMet?: boolean | null }>()
const { t } = useI18n()
</script>

<template>
  <HintBadge v-if="saturated" tone="warning" :label="t('run.saturated')" :hint="t('hint.mark.saturated')" />
  <HintBadge v-if="regression" tone="error" :label="t('sites.regression')" :hint="t('hint.mark.regression')" />
  <HintBadge v-if="sloMet === true" tone="success" :label="t('run.sloMet')" :hint="t('hint.mark.sloMet')" />
  <HintBadge v-else-if="sloMet === false" tone="error" :label="t('run.sloMissed')" :hint="t('hint.mark.sloMissed')" />
</template>
