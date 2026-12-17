<script setup lang="ts">
// Каналы уведомлений (CRUD, тестовая отправка) и личные настройки (язык, пояс, дайджест).

import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { channelsApi } from '@/api/endpoints'
import type { ChannelEvent, ChannelIn, ChannelOut, ChannelType, Locale } from '@/api/types'
import TelegramConnect from '@/components/channels/TelegramConnect.vue'
import CopyButton from '@/components/CopyButton.vue'
import EmptyState from '@/components/EmptyState.vue'
import ErrorMessage from '@/components/ErrorMessage.vue'
import Icon from '@/components/Icon.vue'
import Panel from '@/components/Panel.vue'
import Skeleton from '@/components/Skeleton.vue'
import { useErrorText } from '@/composables/useErrorText'
import { useResource } from '@/composables/useResource'
import { tk } from '@/i18n'
import { CHANNEL_EVENT_HINT_KEYS, CHANNEL_EVENT_KEYS, CHANNEL_TYPE_KEYS } from '@/i18n/labels'
import { useAuthStore } from '@/stores/auth'
import { usePreferencesStore } from '@/stores/preferences'
import { useToastStore } from '@/stores/toasts'
import LabelWithHint from '@/components/LabelWithHint.vue'
import HelpHint from '@/components/HelpHint.vue'
import HintBadge from '@/components/HintBadge.vue'

const { t, locale } = useI18n()
const auth = useAuthStore()
const prefs = usePreferencesStore()
const toasts = useToastStore()
const { errorText, fieldErrors } = useErrorText()

const TYPES: ChannelType[] = ['telegram', 'email', 'slack', 'discord', 'webhook']
const EVENTS: ChannelEvent[] = ['regression', 'slo_breach', 'run_failed', 'site_unverified', 'recovery', 'digest']

/** Поле настроек канала для каждого типа; секретные поля сервер не возвращает. */
const CONFIG_FIELD: Record<ChannelType, { key: string; label: string; placeholder: string; secret: boolean; type: string; hint: string }> = {
  telegram: { key: 'chat_id', label: tk('channels.config.chat_id'), placeholder: tk('channels.config.chatIdPlaceholder'), secret: false, type: 'text', hint: tk('hint.channels.chatId') },
  email: { key: 'email', label: tk('channels.config.email'), placeholder: tk('channels.config.emailPlaceholder'), secret: false, type: 'email', hint: tk('hint.channels.email') },
  slack: { key: 'webhook_url', label: tk('channels.config.webhook_url'), placeholder: tk('channels.config.slackPlaceholder'), secret: true, type: 'url', hint: tk('hint.channels.webhookUrl') },
  discord: { key: 'webhook_url', label: tk('channels.config.webhook_url'), placeholder: tk('channels.config.discordPlaceholder'), secret: true, type: 'url', hint: tk('hint.channels.webhookUrl') },
  webhook: { key: 'url', label: tk('channels.config.url'), placeholder: tk('channels.config.urlPlaceholder'), secret: true, type: 'url', hint: tk('hint.channels.url') },
}

const channels = useResource(() => channelsApi.list())
const bot = useResource(() => channelsApi.telegramBot())
const botName = computed(() => (bot.data.value?.configured && bot.data.value.username ? `@${bot.data.value.username}` : ''))
const botLink = computed(() => {
  const url = bot.data.value?.link ?? (bot.data.value?.username ? `https://t.me/${bot.data.value.username}` : null)
  return url && /^https:\/\//i.test(url) ? url : null
})

interface ChannelFormState {
  id: string | null
  type: ChannelType
  name: string
  value: string
  events: ChannelEvent[]
  enabled: boolean
}

function blankForm(): ChannelFormState {
  return { id: null, type: 'telegram', name: '', value: '', events: [...EVENTS], enabled: true }
}

const form = reactive<ChannelFormState>(blankForm())
const formOpen = ref(false)
const saving = ref(false)
const formError = ref<unknown>(null)
const signingSecret = ref<string | null>(null)
const testResults = ref<Record<string, { ok: boolean; error: string | null } | 'pending'>>({})
const formFields = computed(() => fieldErrors(formError.value))
// Результат последнего сохранения: для Telegram сюда попадает итог автоматического теста.
const savedNote = ref<{ tone: 'ok' | 'warn'; text: string } | null>(null)
const chatIdError = ref<string | null>(null)
const formEl = ref<HTMLElement | null>(null)
const field = computed(() => CONFIG_FIELD[form.type])
// Пояснения к событиям (ключи статические, чтобы их видели проверки локалей).
const eventHints = computed<Record<ChannelEvent, string>>(() => ({
  regression: t('hint.channels.event.regression'),
  slo_breach: t('hint.channels.event.slo_breach'),
  run_failed: t('hint.channels.event.run_failed'),
  site_unverified: t('hint.channels.event.site_unverified'),
  recovery: t('hint.channels.event.recovery'),
  digest: t('hint.channels.event.digest'),
}))
// Секретное поле при редактировании можно оставить пустым — сервер сохранит прежнее значение.
const keepsSecret = computed(() => form.id !== null && field.value.secret)

function openCreate(): void {
  Object.assign(form, blankForm())
  formError.value = null
  chatIdError.value = null
  savedNote.value = null
  formOpen.value = true
}

// Имя по умолчанию для Telegram: пользователь может его поменять.
function onTelegramLinked(title: string | null): void {
  chatIdError.value = null
  if (!form.name.trim() && title) form.name = t('channels.telegram.defaultName', { title })
}

function openEdit(channel: ChannelOut): void {
  const cfg = CONFIG_FIELD[channel.type]
  Object.assign(form, {
    id: channel.id,
    type: channel.type,
    name: channel.name,
    value: channel.config[cfg.key] ?? '',
    events: [...channel.events],
    enabled: channel.enabled,
  })
  formError.value = null
  chatIdError.value = null
  savedNote.value = null
  formOpen.value = true
}

const CHAT_ID_RE = /^-?\d+$/

/** Проверка ID чата словами; null — всё в порядке. */
function validateChatId(): string | null {
  if (form.type !== 'telegram') return null
  const value = form.value.trim()
  if (!value) return form.id ? null : t('channels.telegram.idRequired')
  return CHAT_ID_RE.test(value) ? null : t('channels.telegram.idInvalid')
}

async function save(): Promise<void> {
  chatIdError.value = validateChatId()
  if (chatIdError.value) {
    await nextTick()
    formEl.value?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
    return
  }
  saving.value = true
  formError.value = null
  savedNote.value = null
  const config: Record<string, string> = {}
  if (form.value.trim()) config[field.value.key] = form.value.trim()
  const body: ChannelIn = { type: form.type, name: form.name.trim(), config, events: form.events, enabled: form.enabled }
  try {
    let savedId = form.id
    if (form.id) {
      await channelsApi.update(form.id, body)
      toasts.success(t('channels.saved'))
    } else {
      const created = await channelsApi.create(body)
      savedId = created.id
      signingSecret.value = created.signing_secret ?? null
      toasts.success(t('channels.created'))
    }
    const wasTelegram = form.type === 'telegram'
    formOpen.value = false
    await channels.reload(true)
    if (wasTelegram && savedId) await testAfterSave(savedId)
  } catch (err) {
    formError.value = err
    await nextTick()
    formEl.value?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
  } finally {
    saving.value = false
  }
}

/** Telegram проверяем сразу после сохранения, чтобы человек не гадал, дойдёт ли сообщение. */
async function testAfterSave(id: string): Promise<void> {
  try {
    const result = await channelsApi.test(id)
    savedNote.value = result.ok
      ? { tone: 'ok', text: t('channels.telegram.savedOk') }
      : { tone: 'warn', text: t('channels.telegram.savedFail', { reason: t('channels.telegram.reason') }) }
  } catch (err) {
    savedNote.value = { tone: 'warn', text: t('channels.telegram.savedFail', { reason: errorText(err).replace(/[.\s]+$/, '') }) }
  }
}

function eventsText(channel: ChannelOut): string {
  return channel.events.map((event) => t(CHANNEL_EVENT_KEYS[event])).join(', ') || t('channels.noEvents')
}

async function remove(channel: ChannelOut): Promise<void> {
  if (!window.confirm(t('channels.deleteConfirm', { name: channel.name }))) return
  try {
    await channelsApi.remove(channel.id)
    toasts.success(t('channels.deleted'))
    await channels.reload(true)
  } catch (err) {
    toasts.error(errorText(err))
  }
}

async function sendTest(channel: ChannelOut): Promise<void> {
  testResults.value = { ...testResults.value, [channel.id]: 'pending' }
  try {
    const result = await channelsApi.test(channel.id)
    testResults.value = { ...testResults.value, [channel.id]: result }
  } catch (err) {
    testResults.value = { ...testResults.value, [channel.id]: { ok: false, error: errorText(err) } }
  }
}

async function toggleEnabled(channel: ChannelOut): Promise<void> {
  try {
    await channelsApi.update(channel.id, {
      type: channel.type,
      name: channel.name,
      // Для вебхуков секретный URL не возвращается: пустой config — сервер оставит прежний.
      config: CONFIG_FIELD[channel.type].secret ? {} : channel.config,
      events: channel.events,
      enabled: !channel.enabled,
    })
    await channels.reload(true)
  } catch (err) {
    toasts.error(errorText(err))
  }
}

// ---- личные настройки ----

const timeZones = Intl.supportedValuesOf('timeZone')
const zones = timeZones.includes('UTC') ? timeZones : ['UTC', ...timeZones]
const settings = reactive({ locale: prefs.locale as Locale, timezone: 'UTC', digest_enabled: true, digest_weekday: 0, digest_hour: 9 })
const settingsSaving = ref(false)
const settingsError = ref<unknown>(null)

watch(
  () => auth.user,
  (user) => {
    if (!user) return
    Object.assign(settings, {
      locale: user.locale,
      timezone: user.timezone,
      digest_enabled: user.digest_enabled,
      digest_weekday: user.digest_weekday,
      digest_hour: user.digest_hour,
    })
  },
  { immediate: true },
)

// Названия дней недели — из Intl (0 — понедельник, как на сервере). 2024-01-01 — понедельник.
const weekdays = computed(() => {
  const f = new Intl.DateTimeFormat(locale.value, { weekday: 'long', timeZone: 'UTC' })
  return Array.from({ length: 7 }, (_, i) => f.format(new Date(Date.UTC(2024, 0, 1 + i))))
})
const hourFormat = computed(() => new Intl.DateTimeFormat(locale.value, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: 'UTC' }))
const hours = computed(() => Array.from({ length: 24 }, (_, h) => hourFormat.value.format(new Date(Date.UTC(2024, 0, 1, h)))))

async function saveSettings(): Promise<void> {
  settingsSaving.value = true
  settingsError.value = null
  try {
    await auth.updatePreferences({ ...settings })
    if (settings.locale !== prefs.locale) await prefs.setLocale(settings.locale, false)
    toasts.success(t('settings.saved'))
  } catch (err) {
    settingsError.value = err
  } finally {
    settingsSaving.value = false
  }
}
</script>

<template>
  <div class="page page-form">
    <div v-if="signingSecret" class="callout callout-warning" role="alert">
      <div class="stack-sm grow">
        <span class="row">
          <strong>{{ t('channels.signingSecretTitle') }}</strong>
          <HelpHint compact :term="t('channels.signingSecretTitle')" :text="t('hint.channels.signingSecret')" />
        </span>
        <span class="small">{{ t('channels.signingSecretText') }}</span>
        <div class="row"><code>{{ signingSecret }}</code><CopyButton :text="signingSecret" /></div>
      </div>
      <button type="button" class="btn btn-sm" @click="signingSecret = null">{{ t('channels.signingSecretDone') }}</button>
    </div>

    <Panel :title="t('channels.title')" :hint="t('hint.channels.panel')" flush>
      <template #actions>
        <button type="button" class="btn btn-sm btn-primary" @click="openCreate">
          <Icon name="plus" :size="12" />{{ t('channels.add') }}
        </button>
      </template>

      <form v-if="formOpen" ref="formEl" class="channel-form stack" novalidate @submit.prevent="save">
        <h3>{{ form.id ? t('channels.editTitle') : t('channels.createTitle') }}</h3>
        <div class="form-grid">
          <div class="field">
            <LabelWithHint for="channel-type" :label="t('channels.type')" :hint="t('hint.channels.type')" />
            <select id="channel-type" v-model="form.type" name="form_type" class="select" :disabled="form.id !== null">
              <option v-for="type in TYPES" :key="type" :value="type">{{ t(CHANNEL_TYPE_KEYS[type]) }}</option>
            </select>
          </div>
          <div class="field">
            <LabelWithHint for="channel-name" :label="t('channels.name')" :hint="t('hint.channels.name')" />
            <input id="channel-name" v-model="form.name" name="form_name" class="input" maxlength="100" required :aria-invalid="Boolean(formFields.name)" />
            <span v-if="formFields.name" class="field-error">{{ formFields.name.text }}</span>
          </div>
          <div v-if="form.type !== 'telegram'" class="field">
            <LabelWithHint for="channel-value" :label="t(field.label)" :hint="t(field.hint)" />
            <input
              id="channel-value"
              v-model="form.value"
              name="form_value"
              class="input mono"
              :type="field.type"
              :placeholder="keepsSecret ? t('channels.keepSecret') : t(field.placeholder)"
              :required="!keepsSecret"
            />
          </div>
        </div>
        <TelegramConnect
          v-if="form.type === 'telegram'"
          v-model="form.value"
          :bot="bot.data.value"
          :bot-loading="bot.loading.value"
          :bot-error="bot.error.value"
          :id-error="chatIdError"
          @linked="onTelegramLinked"
          @reload-bot="bot.reload()"
        />
        <p v-if="form.type === 'webhook' && !form.id" class="field-hint">{{ t('channels.webhookHint') }}</p>
        <fieldset aria-labelledby="channel-events">
          <span class="label-line">
            <span id="channel-events" class="legend-text">{{ t('channels.eventsLegend') }}</span>
            <HelpHint :term="t('channels.eventsLegend')" :text="t('hint.channels.events')" />
          </span>
          <div class="events">
            <div v-for="event in EVENTS" :key="event" class="event-row">
              <label class="event">
                <input v-model="form.events" name="events" type="checkbox" :value="event" />
                <span>
                  {{ t(CHANNEL_EVENT_KEYS[event]) }}
                  <span class="field-hint block">{{ t(CHANNEL_EVENT_HINT_KEYS[event]) }}</span>
                </span>
              </label>
              <HelpHint :term="t(CHANNEL_EVENT_KEYS[event])" :text="eventHints[event]" />
            </div>
          </div>
        </fieldset>
        <div class="row">
          <label class="checkbox">
            <input v-model="form.enabled" name="form_enabled" type="checkbox" />
            {{ t('channels.enabled') }}
          </label>
          <HelpHint :term="t('channels.enabled')" :text="t('hint.channels.enabled')" />
        </div>
        <ErrorMessage v-if="formError" :error="formError" />
        <div class="row">
          <button type="submit" class="btn btn-primary" :disabled="saving || !form.name.trim()">
            {{ saving ? t('common.saving') : t('common.save') }}
          </button>
          <button type="button" class="btn" @click="formOpen = false">{{ t('common.cancel') }}</button>
        </div>
      </form>

      <p v-if="botName && !formOpen" class="bot-line small muted">
        <i18n-t keypath="channels.telegram.botLine" tag="span">
          <template #bot>
            <a v-if="botLink" :href="botLink" target="_blank" rel="noopener">{{ botName }}</a>
            <strong v-else>{{ botName }}</strong>
          </template>
        </i18n-t>
      </p>
      <p v-if="savedNote" class="callout small saved-note" :class="savedNote.tone === 'ok' ? 'callout-success' : 'callout-warning'" role="status" aria-live="polite">
        {{ savedNote.text }}
      </p>

      <div v-if="channels.loading.value && !channels.data.value" class="pad"><Skeleton :lines="3" /></div>
      <div v-else-if="channels.error.value" class="pad">
        <ErrorMessage :error="channels.error.value" retry @retry="channels.reload()" />
      </div>
      <EmptyState v-else-if="!channels.data.value?.length" :title="t('channels.emptyTitle')" :text="t('channels.emptyText')" compact>
        <button v-if="!formOpen" type="button" class="btn btn-primary" @click="openCreate">{{ t('channels.add') }}</button>
      </EmptyState>
      <ul v-else class="channel-list">
        <li v-for="channel in channels.data.value" :key="channel.id" class="channel">
          <div class="channel-main">
            <div class="row">
              <strong>{{ channel.name }}</strong>
              <span class="badge badge-neutral">{{ t(CHANNEL_TYPE_KEYS[channel.type]) }}</span>
              <span v-if="channel.config.host" class="mono small muted">{{ channel.config.host }}</span>
              <span v-else-if="channel.config.chat_id || channel.config.email" class="mono small muted">{{ channel.config.chat_id ?? channel.config.email }}</span>
              <HintBadge
                :tone="channel.enabled ? 'success' : 'neutral'"
                :label="channel.enabled ? t('channels.on') : t('channels.off')"
                :hint="channel.enabled ? t('hint.channels.on') : t('hint.channels.off')"
              />
            </div>
            <p class="small muted">
              {{ eventsText(channel) }}
            </p>
            <p v-if="testResults[channel.id] && testResults[channel.id] !== 'pending'" class="small" role="status">
              <template v-if="(testResults[channel.id] as { ok: boolean }).ok">
                <span class="text-success">{{ t('channels.testOk') }}</span>
              </template>
              <template v-else>
                <span class="text-error">{{ t('channels.testFailed') }}</span>
              </template>
            </p>
          </div>
          <div class="row">
            <button type="button" class="btn btn-sm" :disabled="testResults[channel.id] === 'pending'" @click="sendTest(channel)">
              {{ testResults[channel.id] === 'pending' ? t('channels.testing') : t('channels.test') }}
            </button>
            <button type="button" class="btn btn-sm" @click="toggleEnabled(channel)">
              {{ channel.enabled ? t('channels.disable') : t('channels.enable') }}
            </button>
            <button type="button" class="btn btn-sm" :aria-label="t('channels.editNamed', { name: channel.name })" @click="openEdit(channel)">
              <Icon name="edit" :size="12" />{{ t('common.edit') }}
            </button>
            <button type="button" class="btn btn-sm btn-danger" :aria-label="t('channels.deleteNamed', { name: channel.name })" @click="remove(channel)">
              <Icon name="trash" :size="12" />
            </button>
          </div>
        </li>
      </ul>
    </Panel>

    <Panel :title="t('settings.title')" :hint="t('hint.settings.panel')">
      <form class="stack" @submit.prevent="saveSettings">
        <div class="form-grid">
          <div class="field">
            <LabelWithHint for="settings-locale" :label="t('settings.locale')" :hint="t('hint.settings.locale')" />
            <select id="settings-locale" v-model="settings.locale" name="locale" class="select">
              <option value="ru">{{ t('language.ru') }}</option>
              <option value="en">{{ t('language.en') }}</option>
            </select>
            <span class="field-hint">{{ t('settings.localeHint') }}</span>
          </div>
          <div class="field">
            <LabelWithHint for="settings-timezone" :label="t('settings.timezone')" :hint="t('hint.settings.timezone')" />
            <select id="settings-timezone" v-model="settings.timezone" name="timezone" class="select">
              <option v-for="zone in zones" :key="zone" :value="zone">{{ zone }}</option>
            </select>
            <span class="field-hint">{{ t('settings.timezoneHint') }}</span>
          </div>
        </div>
        <fieldset class="stack-sm" aria-labelledby="settings-digest">
          <span class="label-line">
            <span id="settings-digest" class="legend-text">{{ t('settings.digest') }}</span>
            <HelpHint :term="t('settings.digest')" :text="t('hint.settings.digest')" />
          </span>
          <div class="digest-switch">
            <input id="digest-enabled" v-model="settings.digest_enabled" name="digest_enabled" type="checkbox" />
            <LabelWithHint for="digest-enabled" :label="t('settings.digestEnabled')" :hint="t('hint.settings.digestEnabled')" />
          </div>
          <div class="form-grid">
            <div class="field">
              <LabelWithHint for="settings-weekday" :label="t('settings.digestWeekday')" :hint="t('hint.settings.digestWeekday')" />
              <select id="settings-weekday" v-model.number="settings.digest_weekday" name="digest_weekday" class="select" :disabled="!settings.digest_enabled">
                <option v-for="(name, i) in weekdays" :key="i" :value="i">{{ name }}</option>
              </select>
            </div>
            <div class="field">
              <LabelWithHint for="settings-hour" :label="t('settings.digestHour')" :hint="t('hint.settings.digestHour')" />
              <select id="settings-hour" v-model.number="settings.digest_hour" name="digest_hour" class="select" :disabled="!settings.digest_enabled">
                <option v-for="(label, h) in hours" :key="h" :value="h">{{ label }}</option>
              </select>
            </div>
          </div>
          <span class="field-hint">{{ t('settings.digestHint') }}</span>
        </fieldset>
        <ErrorMessage v-if="settingsError" :error="settingsError" />
        <div>
          <button type="submit" class="btn btn-primary" :disabled="settingsSaving">
            {{ settingsSaving ? t('common.saving') : t('common.save') }}
          </button>
        </div>
      </form>
    </Panel>
  </div>
</template>

<style scoped>
.digest-switch { display: flex; align-items: flex-start; gap: var(--space-2); }
.digest-switch > input { margin-top: 6px; flex: none; }
.digest-switch :deep(.label-row) { display: inline; }
.digest-switch :deep(.field-label) { font-size: var(--fs-base); color: var(--text); }

.pad {
  padding: var(--space-3);
}

.grow {
  flex: 1;
}

.channel-form {
  padding: var(--space-3);
  border-bottom: 1px solid var(--border);
  background: var(--surface-2);
}

.events {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--space-3) var(--space-4);
}

@media (max-width: 900px) {
  .events {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 560px) {
  .events {
    grid-template-columns: minmax(0, 1fr);
  }
}

.event-row {
  display: flex;
  gap: var(--space-1);
  align-items: flex-start;
  min-width: 0;
}

.event {
  flex: 1;
  min-width: 0;
  display: flex;
  gap: var(--space-2);
  align-items: flex-start;
  font-size: var(--fs-base);
}

.event input {
  margin-top: 3px;
}

.block {
  display: block;
}

.bot-line {
  margin: 0;
  padding: var(--space-2) var(--space-3) 0;
}

.saved-note {
  margin: var(--space-2) var(--space-3) 0;
}

.channel-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.channel {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border-bottom: 1px solid var(--border);
  flex-wrap: wrap;
}

.channel:last-child {
  border-bottom: none;
}

.channel-main {
  min-width: 0;
  flex: 1;
}

.channel-main p {
  margin: 2px 0 0;
}
</style>
