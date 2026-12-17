<script setup lang="ts">
// Ошибка загрузки или действия: переведённый текст по коду и кнопка «повторить».

import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { ApiError } from '@/api/client'
import { useErrorText } from '@/composables/useErrorText'
import Icon from './Icon.vue'

const props = withDefaults(defineProps<{ error: unknown; retry?: boolean; siteId?: string }>(), { retry: false, siteId: undefined })
defineEmits<{ retry: [] }>()

const { t } = useI18n()
const { errorText } = useErrorText()
const text = computed(() => errorText(props.error))
const route = useRoute()
const router = useRouter()

// «Сайт не подтверждён»: рядом с текстом кнопка, которая ведёт к подтверждению.
const needsVerification = computed(() => props.error instanceof ApiError && props.error.code === 'site_not_verified')

async function toVerification(): Promise<void> {
  const el = document.getElementById('verification')
  if (el) {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    el.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' })
    el.querySelector<HTMLElement>('button:not(:disabled), a[href], summary')?.focus({ preventScroll: true })
    return
  }
  const id = props.siteId ?? (typeof route.params.siteId === 'string' ? route.params.siteId : '')
  if (id) await router.push({ path: `/sites/${id}`, hash: '#verification' })
}
</script>

<template>
  <div class="callout callout-error" role="alert">
    <Icon name="warning" />
    <div class="body">
      <span>{{ text }}</span>
      <button v-if="needsVerification" type="button" class="btn btn-sm" @click="toVerification">
        {{ t('errors.fix_site_not_verified') }}
      </button>
      <button v-if="retry" type="button" class="btn btn-sm" @click="$emit('retry')">
        {{ t('common.retry') }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.callout {
  color: var(--text);
}

.callout :deep(.icon) {
  color: var(--error);
  margin-top: 1px;
}

.body {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-wrap: wrap;
}
</style>
