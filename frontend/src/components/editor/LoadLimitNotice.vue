<script setup lang="ts">
// Уведомление «Сервер выполнит меньше, чем вы указали»: что именно урезано и две кнопки.
// «Хорошо» берёт значения сервера, «Рекомендовано» ставит осторожные значения из готовых сценариев.

import { useId } from 'vue'
import { useI18n } from 'vue-i18n'
import HelpHint from '@/components/HelpHint.vue'
import Icon from '@/components/Icon.vue'

defineProps<{
  /** Готовое предложение со всеми урезанными значениями. */
  text: string
  /** Почему «Рекомендовано» недоступно; пусто — кнопка работает. */
  recommendBlockedReason: string
}>()
const emit = defineEmits<{ accept: []; recommend: [] }>()

const { t } = useI18n()
const reasonId = useId()
</script>

<template>
  <div class="callout callout-warning limit-notice" role="status">
    <Icon name="warning" :size="14" />
    <div class="stack-sm grow">
      <p class="notice-text">
        {{ text }}
        <HelpHint compact :term="t('editor.limit.hintTerm')" :text="t('hint.editor.limit')" />
      </p>
      <div class="notice-actions">
        <button type="button" class="btn btn-primary btn-sm" @click="emit('accept')">{{ t('editor.limit.accept') }}</button>
        <button
          type="button"
          class="btn btn-sm"
          :disabled="Boolean(recommendBlockedReason)"
          :aria-describedby="recommendBlockedReason ? reasonId : undefined"
          @click="emit('recommend')"
        >
          {{ t('editor.limit.recommend') }}
        </button>
        <HelpHint compact :term="t('editor.limit.recommend')" :text="t('hint.editor.recommend')" />
      </div>
      <p v-if="recommendBlockedReason" :id="reasonId" class="field-hint">{{ recommendBlockedReason }}</p>
    </div>
  </div>
</template>

<style scoped>
.limit-notice {
  align-items: flex-start;
}

.grow {
  flex: 1;
  min-width: 0;
}

.notice-text {
  margin: 0;
  overflow-wrap: anywhere;
}

.notice-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}
</style>
