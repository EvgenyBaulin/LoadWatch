<script setup lang="ts">
// Область всплывающих уведомлений (aria-live).

import { useI18n } from 'vue-i18n'
import { useToastStore } from '@/stores/toasts'
import Icon from './Icon.vue'

const toasts = useToastStore()
const { t } = useI18n()
</script>

<template>
  <div class="toasts" aria-live="polite" role="status">
    <div v-for="toast in toasts.items" :key="toast.id" class="toast callout" :class="`callout-${toast.kind}`">
      <span class="text">{{ toast.text }}</span>
      <button type="button" class="btn btn-ghost btn-icon btn-sm" :aria-label="t('common.close')" @click="toasts.dismiss(toast.id)">
        <Icon name="close" :size="12" />
      </button>
    </div>
  </div>
</template>

<style scoped>
.toasts {
  position: fixed;
  /* Внизу слева, правее боковой панели: не закрывает главные кнопки справа вверху. */
  left: calc(var(--nav-width) + var(--space-3));
  bottom: var(--space-3);
  z-index: 50;
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  max-width: min(380px, calc(100vw - var(--nav-width) - 24px));
}

/* На телефонах панель внизу: уведомления стоят над ней. */
@media (max-width: 640px) {
  .toasts {
    left: var(--space-3);
    right: var(--space-3);
    bottom: calc(var(--bottom-nav-height) + var(--space-3));
    max-width: none;
  }
}

.toast {
  background: var(--surface);
  box-shadow: var(--shadow);
  align-items: center;
}

.text {
  flex: 1;
}
</style>
