<script setup lang="ts">
// Подключение Telegram: бот находит чат сам по ссылке, ID чата можно вставить вручную.
// Пока ждём чат, раз в 3 секунды спрашиваем статус (только при видимой вкладке).

import { computed, onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ApiError } from '@/api/client'
import { channelsApi } from '@/api/endpoints'
import type { TelegramBotInfo, TelegramLinkOut } from '@/api/types'
import CopyButton from '@/components/CopyButton.vue'
import ErrorMessage from '@/components/ErrorMessage.vue'
import Icon from '@/components/Icon.vue'
import LabelWithHint from '@/components/LabelWithHint.vue'

const POLL_MS = 3000
const DEFAULT_WAIT_SEC = 5

type Phase = 'idle' | 'creating' | 'waiting' | 'linked' | 'expired'

const props = defineProps<{
  bot: TelegramBotInfo | null
  botLoading: boolean
  botError: unknown
  /** Текст ошибки поля «ID чата» (проверка формы). */
  idError: string | null
}>()
const chatId = defineModel<string>({ required: true })
const emit = defineEmits<{ linked: [title: string | null]; reloadBot: [] }>()

const { t } = useI18n()

const phase = ref<Phase>('idle')
const link = ref<TelegramLinkOut | null>(null)
const linkError = ref<unknown>(null)
const linkedTitle = ref<string | null>(null)
let timer: number | undefined
let polling = false
let notBefore = 0
let unmounted = false
// Один запрос ссылки за раз: кнопка и раскрытие «в группу» не создают два кода.
let inflight: Promise<boolean> | null = null

const username = computed(() => (props.bot?.username ? `@${props.bot.username}` : ''))
const botLink = computed(() => safeLink(props.bot?.link ?? (props.bot?.username ? `https://t.me/${props.bot.username}` : null)))

/** Ссылки на Telegram только по https: иное в href и window.open не передаём. */
function safeLink(url: string | null | undefined): string | null {
  return url && /^https:\/\//i.test(url) ? url : null
}
const deepLink = computed(() => safeLink(link.value?.deep_link))

function stop(): void {
  window.clearInterval(timer)
  timer = undefined
}

function startPolling(): void {
  stop()
  timer = window.setInterval(() => void poll(), POLL_MS)
}

async function poll(): Promise<void> {
  const current = link.value
  if (!current || polling || phase.value !== 'waiting') return
  if (document.visibilityState !== 'visible' || Date.now() < notBefore) return
  if (Date.now() >= new Date(current.expires_at).getTime()) {
    phase.value = 'expired'
    stop()
    return
  }
  polling = true
  try {
    const status = await channelsApi.telegramLinkStatus(current.code)
    // Пока шёл запрос, человек мог начать заново: ответ про старый код отбрасываем.
    if (link.value?.code !== current.code || phase.value !== 'waiting') return
    if (status.status === 'linked' && status.chat_id) {
      chatId.value = status.chat_id
      linkedTitle.value = status.chat_title
      phase.value = 'linked'
      stop()
      emit('linked', status.chat_title)
    } else if (status.status === 'expired') {
      phase.value = 'expired'
      stop()
    }
  } catch (err) {
    // 429: ждём столько, сколько просит сервер. Прочие сбои временные, следующий опрос повторит.
    if (err instanceof ApiError && err.status === 429) notBefore = Date.now() + (err.retryAfter ?? DEFAULT_WAIT_SEC) * 1000
  } finally {
    polling = false
  }
}

function ensureLink(): Promise<boolean> {
  if (link.value && phase.value === 'waiting') return Promise.resolve(true)
  if (inflight) return inflight
  inflight = createLink().finally(() => (inflight = null))
  return inflight
}

async function createLink(): Promise<boolean> {
  phase.value = 'creating'
  linkError.value = null
  try {
    const created = await channelsApi.telegramLink()
    if (unmounted) return false
    link.value = created
    phase.value = 'waiting'
    notBefore = 0
    startPolling()
    return true
  } catch (err) {
    if (!unmounted) {
      linkError.value = err
      phase.value = 'idle'
    }
    return false
  }
}

async function openBot(): Promise<void> {
  if (!(await ensureLink())) return
  if (deepLink.value) window.open(deepLink.value, '_blank', 'noopener')
}

function onGroupToggle(event: Event): void {
  if ((event.target as HTMLDetailsElement).open && !link.value) void ensureLink()
}

function reset(): void {
  stop()
  inflight = null
  link.value = null
  linkedTitle.value = null
  phase.value = 'idle'
}

onBeforeUnmount(() => {
  unmounted = true
  stop()
})
</script>

<template>
  <div class="tg stack">
    <p v-if="botLoading && !bot" class="muted small">{{ t('common.loading') }}</p>
    <ErrorMessage v-else-if="botError" :error="botError" retry @retry="emit('reloadBot')" />
    <p v-else-if="bot && !bot.configured" class="callout callout-info small" role="note">{{ t('channels.telegram.notConfigured') }}</p>
    <template v-else-if="bot">
      <i18n-t keypath="channels.telegram.intro" tag="p" class="intro">
        <template #bot>
          <a v-if="botLink" :href="botLink" target="_blank" rel="noopener">{{ username }}</a>
          <strong v-else>{{ username }}</strong>
        </template>
      </i18n-t>

      <div class="stack-sm">
        <div class="row">
          <button type="button" class="btn btn-primary" :disabled="phase === 'creating'" @click="openBot">
            <Icon name="external" :size="13" />{{ phase === 'creating' ? t('common.loading') : t('channels.telegram.open') }}
          </button>
        </div>
        <div v-if="deepLink" class="row small other-device">
          <span class="muted">{{ t('channels.telegram.otherDevice') }}</span>
          <a :href="deepLink" target="_blank" rel="noopener" class="mono link-text">{{ deepLink }}</a>
          <CopyButton :text="deepLink" :label="t('channels.telegram.copyLink')" />
        </div>
        <ErrorMessage v-if="linkError" :error="linkError" />
        <!-- Состояния ожидания и подключения произносятся диктором. -->
        <div aria-live="polite">
          <p v-if="phase === 'waiting'" class="status waiting small">
            <span class="dot" aria-hidden="true" />{{ t('channels.telegram.waiting') }}
          </p>
          <p v-else-if="phase === 'expired'" class="status small text-warning">{{ t('channels.telegram.expired') }}</p>
          <p v-else-if="phase === 'linked'" class="status linked">
            <Icon name="check" :size="14" class="ok" />
            <span>{{ linkedTitle ? t('channels.telegram.linked', { title: linkedTitle }) : t('channels.telegram.linkedNoTitle') }}</span>
            <button type="button" class="link" @click="reset">{{ t('channels.telegram.another') }}</button>
          </p>
        </div>
      </div>

      <details class="group" @toggle="onGroupToggle">
        <summary>{{ t('channels.telegram.groupSummary') }}</summary>
        <div class="stack-sm group-body">
          <p class="small">{{ t('channels.telegram.groupText', { bot: username }) }}</p>
          <p v-if="phase === 'creating' && !link" class="muted small">{{ t('common.loading') }}</p>
          <div v-if="link" class="row">
            <code>{{ link.group_command }}</code>
            <CopyButton :text="link.group_command" :label="t('channels.telegram.copyCommand')" />
          </div>
        </div>
      </details>

      <p class="or" role="separator">{{ t('channels.telegram.or') }}</p>
    </template>

    <!-- Поле ID чата доступно всегда: и когда бот не подключён, и когда чат нашли сами. -->
    <div v-if="!botLoading && !(bot && !bot.configured)" class="field chat-id">
      <LabelWithHint for="telegram-chat-id" :label="t('channels.config.chat_id')" :hint="t('hint.channels.chatId')" />
      <input
        id="telegram-chat-id"
        v-model="chatId"
        name="form_value"
        class="input mono"
        inputmode="numeric"
        autocomplete="off"
        :placeholder="t('channels.config.chatIdPlaceholder')"
        :aria-invalid="Boolean(idError)"
        aria-describedby="telegram-chat-id-msg"
      />
      <span id="telegram-chat-id-msg">
        <span v-if="idError" class="field-error">{{ idError }}</span>
        <span v-else class="field-hint">{{ t('channels.telegram.idHint') }}</span>
      </span>
    </div>
  </div>
</template>

<style scoped>
.intro {
  margin: 0;
  font-size: var(--fs-base);
  max-width: 72ch;
}

.chat-id .input {
  max-width: 320px;
}

.other-device {
  min-width: 0;
}

.link-text {
  min-width: 0;
  overflow-wrap: anywhere;
}

.status {
  margin: 0;
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-wrap: wrap;
}

.waiting {
  color: var(--text-muted);
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--info);
  animation: pulse 1.6s ease-in-out infinite;
}

@keyframes pulse {
  50% {
    opacity: 0.3;
  }
}

@media (prefers-reduced-motion: reduce) {
  .dot {
    animation: none;
  }
}

.ok {
  color: var(--success);
}

.linked {
  font-weight: 500;
}

.link {
  font: inherit;
  padding: 0;
  color: var(--accent-text);
  background: none;
  border: 0;
  text-decoration: underline;
  cursor: pointer;
  font-weight: 400;
}

.group summary {
  cursor: pointer;
  color: var(--accent-text);
  font-size: var(--fs-md);
  width: fit-content;
}

.group-body {
  margin-top: var(--space-2);
}

.group code {
  overflow-wrap: anywhere;
}

.or {
  margin: 0;
  display: flex;
  align-items: center;
  gap: var(--space-2);
  color: var(--text-muted);
  font-size: var(--fs-md);
}

.or::before,
.or::after {
  content: '';
  flex: 1;
  border-top: 1px solid var(--border);
}
</style>
