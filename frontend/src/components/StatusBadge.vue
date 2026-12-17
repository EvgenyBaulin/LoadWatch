<script setup lang="ts">
// Бейдж статуса запуска или верификации сайта; цвет — по смыслу.

import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { RunStatus, VerificationStatus } from '@/api/types'
import HelpHint from '@/components/HelpHint.vue'
import { RUN_STATUS_KEYS, VERIFICATION_STATUS_KEYS } from '@/i18n/labels'

const props = defineProps<
  { kind: 'run'; status: RunStatus } | { kind: 'site'; status: VerificationStatus }
>()

const { t } = useI18n()

const view = computed(() => {
  if (props.kind === 'run') {
    const tone: Record<RunStatus, string> = {
      queued: 'neutral',
      running: 'info',
      finished: 'success',
      failed: 'error',
      cancelled: 'warning',
    }
    const hint: Record<RunStatus, string> = {
      queued: t('hint.badge.queued'),
      running: t('hint.badge.running'),
      finished: t('hint.badge.finished'),
      failed: t('hint.badge.failed'),
      cancelled: t('hint.badge.cancelled'),
    }
    return { tone: tone[props.status], text: t(RUN_STATUS_KEYS[props.status]), hint: hint[props.status] }
  }
  const tone: Record<VerificationStatus, string> = {
    pending: 'warning',
    verified: 'success',
    unverified: 'error',
  }
  const hint: Record<VerificationStatus, string> = {
    pending: t('hint.badge.pending'),
    verified: t('hint.badge.verified'),
    unverified: t('hint.badge.unverified'),
  }
  return { tone: tone[props.status], text: t(VERIFICATION_STATUS_KEYS[props.status]), hint: hint[props.status] }
})
</script>

<template>
  <HelpHint :term="view.text" :text="view.hint">
    <template #trigger>
      <span class="badge badge-hint" :class="`badge-${view.tone}`">
        <span class="dot" aria-hidden="true" />
        {{ view.text }}
      </span>
    </template>
  </HelpHint>
</template>

<style scoped>
.badge-hint {
  border-bottom: 1px dotted currentColor;
}

.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
</style>
