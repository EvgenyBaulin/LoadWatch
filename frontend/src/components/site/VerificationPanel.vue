<script setup lang="ts">
// Подтверждение владения сайтом: пошаговая инструкция по TXT-записи DNS и автоматическая перепроверка.

import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ApiError } from '@/api/client'
import { sitesApi } from '@/api/endpoints'
import type { SiteOut, VerificationMethod } from '@/api/types'
import ErrorMessage from '@/components/ErrorMessage.vue'
import Icon from '@/components/Icon.vue'
import Panel from '@/components/Panel.vue'
import Skeleton from '@/components/Skeleton.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import VerificationRecord from '@/components/site/VerificationRecord.vue'
import { clock } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useResource } from '@/composables/useResource'
import { useToastStore } from '@/stores/toasts'

/** Сколько раз подряд проверяем сами после нажатия кнопки. */
const MAX_AUTO_ATTEMPTS = 15
/** Пауза между автоматическими попытками, с. */
const RETRY_SEC = 60
/** Пауза кнопки после любого запроса, с. */
const COOLDOWN_SEC = 10
/** Дольше пяти минут ждать по просьбе сервера не будем. */
const MAX_WAIT_SEC = 300

type Phase = 'idle' | 'notFound' | 'dnsError' | 'rateLimited' | 'stopped' | 'verified' | 'failed'

const props = defineProps<{ site: SiteOut; hideIntro?: boolean }>()
const emit = defineEmits<{ verified: [site: SiteOut] }>()

const { t } = useI18n()
const fmt = useFormat()
const toasts = useToastStore()

const info = useResource(() => sitesApi.verification(props.site.id))
const busy = ref(false)
const error = ref<unknown>(null)
const phase = ref<Phase>('idle')
// Секунд до следующей автоматической попытки; null — ничего не запланировано.
const countdown = ref<number | null>(null)
const cooldown = ref(0)
let autoCount = 0
let ticker: number | undefined

const isVerified = computed(() => props.site.verification_status === 'verified')
const instruction = computed(() => info.data.value?.instructions[0] ?? null)

function failureReason(err: ApiError): string | null {
  const details = err.details
  return typeof details === 'object' && details !== null && 'reason' in details ? String((details as { reason: unknown }).reason) : null
}

async function check(auto: boolean, method: VerificationMethod = 'dns'): Promise<void> {
  if (busy.value) return
  busy.value = true
  error.value = null
  countdown.value = null
  if (auto) autoCount += 1
  else autoCount = 0
  try {
    const site = await sitesApi.verify(props.site.id, method)
    phase.value = 'verified'
    toasts.success(t('verification.success'))
    emit('verified', site)
    await info.reload(true)
  } catch (err) {
    handleFailure(err)
  } finally {
    busy.value = false
    cooldown.value = COOLDOWN_SEC
  }
}

function handleFailure(err: unknown): void {
  if (err instanceof ApiError && err.status === 429) {
    // Лишние попытки не засчитываем: сервер просто просит подождать.
    if (autoCount > 0) autoCount -= 1
    phase.value = 'rateLimited'
    countdown.value = Math.min(MAX_WAIT_SEC, Math.max(1, err.retryAfter ?? RETRY_SEC))
    return
  }
  if (err instanceof ApiError && err.code === 'verification_failed') {
    const reason = failureReason(err)
    if (reason === 'token_not_found' || reason === 'error') {
      phase.value = reason === 'error' ? 'dnsError' : 'notFound'
      if (autoCount >= MAX_AUTO_ATTEMPTS) phase.value = 'stopped'
      else countdown.value = RETRY_SEC
      return
    }
  }
  phase.value = 'failed'
  error.value = err
}

// Один таймер на всё: пауза кнопки и отсчёт до следующей попытки. Вкладка в фоне отсчёт не двигает.
function tick(): void {
  if (cooldown.value > 0) cooldown.value -= 1
  if (countdown.value === null || document.visibilityState !== 'visible' || isVerified.value) return
  countdown.value -= 1
  if (countdown.value <= 0) {
    countdown.value = null
    void check(true)
  }
}

onMounted(() => (ticker = window.setInterval(tick, 1000)))
onBeforeUnmount(() => window.clearInterval(ticker))

const statusText = computed(() => {
  switch (phase.value) {
    case 'notFound':
      return t('errors.verification.token_not_found')
    case 'dnsError':
      return t('errors.verification.error')
    case 'rateLimited':
      return t('verification.tooOften')
    case 'stopped':
      return t('verification.stopped')
    case 'verified':
      return t('verification.success')
    default:
      return ''
  }
})

// Единственный видимый отсчёт: рядом с кнопкой. Диктор его не читает (aria-hidden), а общий статус читает.
const retryText = computed(() => {
  if (countdown.value === null) return ''
  return phase.value === 'rateLimited'
    ? t('errors.rate_limited_wait', { time: clock(countdown.value) })
    : t('verification.retryIn', { time: clock(countdown.value) })
})

const buttonLocked = computed(() => busy.value || cooldown.value > 0 || (phase.value === 'rateLimited' && countdown.value !== null))

const buttonText = computed(() => {
  return busy.value ? t('verification.checking') : t('verification.check')
})
</script>

<template>
  <Panel id="verification" :title="isVerified ? t('verification.titleDone') : t('verification.title')" :hint="t('hint.site.verification')">
    <template #actions>
      <StatusBadge kind="site" :status="site.verification_status" />
    </template>
    <Skeleton v-if="info.loading.value && !info.data.value" :lines="4" />
    <ErrorMessage v-else-if="info.error.value" :error="info.error.value" retry @retry="info.reload()" />
    <div v-else-if="info.data.value" class="stack">
      <template v-if="isVerified">
        <p class="verified-line">
          <Icon name="check" :size="14" class="ok" />{{ t('verification.verifiedLine') }}
        </p>
        <details class="more">
          <summary>{{ t('verification.showRecord') }}</summary>
          <div class="stack more-body">
            <p class="small muted">
              {{
                site.verification_method
                  ? t('verification.verifiedVia', {
                    method: t('verification.dns'),
                    date: fmt.dateTime(info.data.value.last_verified_at),
                  })
                  : t('verification.verifiedLocally', { date: fmt.dateTime(info.data.value.last_verified_at) })
              }}
              {{ t('verification.reverify', { n: info.data.value.reverify_days }, info.data.value.reverify_days) }}
            </p>
            <VerificationRecord v-if="instruction" :record-name="instruction.record_name" :record-value="instruction.record_value" />
          </div>
        </details>
      </template>
      <template v-else>
        <p v-if="!hideIntro" class="small">{{ t('verification.intro') }}</p>
        <ol class="steps">
          <li>{{ t('verification.step1') }}</li>
          <li>
            <p>{{ t('verification.step2') }}</p>
            <VerificationRecord v-if="instruction" :record-name="instruction.record_name" :record-value="instruction.record_value" />
          </li>
          <li>
            <p>{{ t('verification.step3') }}</p>
            <div class="row check-row">
              <button type="button" class="btn btn-primary" :disabled="buttonLocked" @click="check(false)">
                {{ buttonText }}
              </button>
              <span v-if="retryText" class="muted small" aria-hidden="true">{{ retryText }}</span>
            </div>
          </li>
        </ol>
      </template>
      <!-- Состояние проверки произносится целиком, а отсчёт секунд диктор не читает. -->
      <p
        v-if="statusText"
        class="callout small"
        :class="phase === 'verified' ? 'callout-success' : phase === 'stopped' ? 'callout-warning' : 'callout-info'"
        role="status"
        aria-live="polite"
      >
        {{ statusText }}
      </p>
      <ErrorMessage v-if="error" :error="error" />
    </div>
  </Panel>
</template>

<style scoped>
.steps {
  margin: 0;
  padding-left: var(--space-5);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  font-size: var(--fs-base);
}

.steps > li {
  padding-left: var(--space-1);
  min-width: 0;
}

.steps p {
  margin: 0 0 var(--space-2);
}

.check-row {
  gap: var(--space-3);
}

.verified-line {
  margin: 0;
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font-weight: 500;
}

.ok {
  color: var(--success);
}

.more summary {
  cursor: pointer;
  color: var(--accent-text);
  font-size: var(--fs-md);
  width: fit-content;
}

.more-body {
  margin-top: var(--space-2);
}
</style>
