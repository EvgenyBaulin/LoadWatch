<script setup lang="ts">
// Расписание запусков: фраза, которую пользователь дополняет словами (что, как часто, во сколько),
// живой предпросмотр и сохранение. Cron показывается только в варианте «Своё расписание».

import { computed, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { sitesApi } from '@/api/endpoints'
import type { ScenarioOut, ScheduleOut } from '@/api/types'
import ErrorMessage from '@/components/ErrorMessage.vue'
import LabelWithHint from '@/components/LabelWithHint.vue'
import Panel from '@/components/Panel.vue'
import Skeleton from '@/components/Skeleton.vue'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useResource } from '@/composables/useResource'
import { tk } from '@/i18n'
import { useToastStore } from '@/stores/toasts'
import {
  dayRef,
  defaultChoice,
  fromCron,
  isValidZone,
  needsTime,
  SCHEDULE_KINDS,
  toCron,
  upcomingRuns,
  WEEKDAYS_CRON,
  type ScheduleChoice,
} from '@/utils/schedulePresets'

const props = defineProps<{ siteId: string; scenarios: ScenarioOut[] }>()
const emit = defineEmits<{ addTemplate: []; saved: [schedule: ScheduleOut] }>()
const { t, locale } = useI18n()
const fmt = useFormat()
const toasts = useToastStore()
const { fieldErrors } = useErrorText()

const KIND_KEYS = {
  hourly: tk('schedule.kinds.hourly'),
  every30: tk('schedule.kinds.every30'),
  daily: tk('schedule.kinds.daily'),
  weekdays: tk('schedule.kinds.weekdays'),
  weekly: tk('schedule.kinds.weekly'),
  custom: tk('schedule.kinds.custom'),
} as const

// Фраза про день недели по номеру в формате cron (0 — воскресенье).
const EVERY_KEYS = [
  tk('schedule.every.0'),
  tk('schedule.every.1'),
  tk('schedule.every.2'),
  tk('schedule.every.3'),
  tk('schedule.every.4'),
  tk('schedule.every.5'),
  tk('schedule.every.6'),
]

const browserZone = Intl.DateTimeFormat().resolvedOptions().timeZone
const zoneList = computed(() => {
  const list = typeof Intl.supportedValuesOf === 'function' ? Intl.supportedValuesOf('timeZone') : []
  const base = list.includes('UTC') ? list : ['UTC', ...list]
  return base.includes(form.timezone) ? base : [form.timezone, ...base]
})

const schedule = useResource(() => sitesApi.schedule(props.siteId))
const form = reactive({
  choice: defaultChoice() as ScheduleChoice,
  timezone: browserZone,
  enabled: false,
  scenarioId: '',
})
const saved = ref<ScheduleOut | null>(null)
// Снимок формы при последней загрузке или сохранении: по нему видно несохранённые правки.
const baseline = ref('')
const justSaved = ref(false)
const zoneOpen = ref(false)
const busy = ref(false)
const error = ref<unknown>(null)
const fields = computed(() => fieldErrors(error.value))

function snapshot(): string {
  return JSON.stringify({ cron: toCron(form.choice), tz: form.timezone, on: form.enabled, scenario: form.scenarioId })
}

watch(schedule.data, (value) => {
  if (!value) {
    baseline.value = snapshot()
    return
  }
  saved.value = value
  form.choice = fromCron(value.cron)
  form.timezone = value.timezone
  form.enabled = value.enabled
  form.scenarioId = value.scenario_id ?? ''
  baseline.value = snapshot()
})

watch(
  () => props.scenarios,
  (list) => {
    if (list.some((s) => s.id === form.scenarioId)) return
    const hadNone = !form.scenarioId
    form.scenarioId = list[0]?.id ?? ''
    // Выбор по умолчанию не считается правкой пользователя.
    if (hadNone && !saved.value) baseline.value = snapshot()
  },
  { immediate: true },
)

const dirty = computed(() => baseline.value !== '' && snapshot() !== baseline.value)
watch(dirty, (isDirty) => {
  if (isDirty) justSaved.value = false
})

const scenarioName = computed(() => props.scenarios.find((s) => s.id === form.scenarioId)?.name ?? '')
const zone = computed(() => (isValidZone(form.timezone) ? form.timezone : 'UTC'))

function dayName(cronDay: number, style: 'short' | 'long'): string {
  // 1 января 2024 — понедельник; сдвиг по номеру дня в формате cron.
  const date = new Date(Date.UTC(2024, 0, 1 + ((cronDay + 6) % 7), 12))
  return new Intl.DateTimeFormat(locale.value, { weekday: style, timeZone: 'UTC' }).format(date)
}

const weekdayOptions = computed(() => WEEKDAYS_CRON.map((day) => ({ day, short: dayName(day, 'short'), long: dayName(day, 'long') })))

const showTime = computed(() => needsTime(form.choice.kind))
const timeInvalid = computed(() => false)

// Время выбирается двумя списками: часы 00–23 и минуты с шагом 5, всегда в 24-часовом виде.
const HOURS = Array.from({ length: 24 }, (_, h) => String(h).padStart(2, '0'))
const hour = computed({
  get: () => (form.choice.time.split(':')[0] ?? '03').padStart(2, '0'),
  set: (v: string) => (form.choice.time = `${v}:${minute.value}`),
})
const minute = computed({
  get: () => (form.choice.time.split(':')[1] ?? '00').padStart(2, '0'),
  set: (v: string) => (form.choice.time = `${hour.value}:${v}`),
})
// Минуты из уже сохранённого расписания, не кратные пяти, остаются доступными.
const minuteOptions = computed(() => {
  const list = Array.from({ length: 12 }, (_, i) => String(i * 5).padStart(2, '0'))
  return list.includes(minute.value) ? list : [...list, minute.value].sort()
})

// ---- фраза-предпросмотр ----

const whenText = computed(() => {
  const c = form.choice
  if (c.kind === 'hourly') return t('schedule.when.hourly')
  if (c.kind === 'every30') return t('schedule.when.every30')
  if (c.kind === 'custom') return t('schedule.when.custom', { cron: toCron(c) })
  const time = c.time
  if (c.kind === 'daily') return t('schedule.when.daily', { time, zone: zone.value })
  if (c.kind === 'weekdays') return t('schedule.when.weekdays', { time, zone: zone.value })
  return t('schedule.when.weekly', { day: t(EVERY_KEYS[c.weekday] ?? EVERY_KEYS[1] ?? ''), time, zone: zone.value })
})

const previewSentence = computed(() =>
  scenarioName.value ? t('schedule.preview', { name: scenarioName.value, when: whenText.value }) : '',
)

/** «завтра, 18 декабря, в 03:00»: слово про день первым. */
function dayLine(at: Date, withDate: boolean): string {
  const ref = dayRef(at, zone.value)
  const timeText = new Intl.DateTimeFormat(locale.value, {
    timeZone: zone.value,
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(at)
  const dateText = new Intl.DateTimeFormat(locale.value, { timeZone: zone.value, day: 'numeric', month: 'long' }).format(at)
  const word =
    ref.daysAhead <= 0
      ? t('schedule.day.today')
      : ref.daysAhead === 1
        ? t('schedule.day.tomorrow')
        : ref.daysAhead === 2
          ? t('schedule.day.dayAfter')
          : dayName(ref.weekday, 'long')
  return withDate ? t('schedule.line', { day: word, date: dateText, time: timeText }) : t('schedule.lineShort', { day: word, time: timeText })
}

// После сохранения показываем времена сервера, до него — расчёт по выбранному варианту.
const upcoming = computed<Date[]>(() => {
  if (!form.enabled) return []
  if (saved.value && !dirty.value && saved.value.upcoming.length >= 3) return saved.value.upcoming.slice(0, 3).map((iso) => new Date(iso))
  return upcomingRuns(form.choice, zone.value, 3)
})

const upcomingLines = computed(() => upcoming.value.map((at) => dayLine(at, true)))
const customUnsaved = computed(() => form.enabled && form.choice.kind === 'custom' && (dirty.value || !saved.value))

const savedMessage = computed(() => {
  const next = saved.value?.enabled ? saved.value.upcoming[0] : null
  return next ? t('schedule.savedNext', { when: dayLine(new Date(next), false) }) : t('schedule.savedOff')
})

const lastRunText = computed(() =>
  saved.value?.last_run_at ? t('schedule.lastRun', { date: fmt.dateTime(saved.value.last_run_at) }) : '',
)

function pickKind(kind: ScheduleChoice['kind']): void {
  // Из «Своё» в готовый вариант выражение не переносится; обратно — переносится текущее.
  if (kind === 'custom' && form.choice.kind !== 'custom') form.choice.cron = toCron(form.choice)
  form.choice.kind = kind
}

async function save(): Promise<void> {
  if (timeInvalid.value) return
  // Снимок берём до запроса: правки, сделанные во время сохранения, остаются несохранёнными.
  const sent = snapshot()
  busy.value = true
  error.value = null
  try {
    saved.value = await sitesApi.saveSchedule(props.siteId, {
      scenario_id: form.scenarioId,
      cron: toCron(form.choice),
      timezone: form.timezone,
      enabled: form.enabled,
    })
    baseline.value = sent
    justSaved.value = true
    emit('saved', saved.value)
    toasts.success(t('schedule.saved'))
  } catch (err) {
    error.value = err
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Panel id="schedule" :title="t('schedule.title')">
    <Skeleton v-if="schedule.loading.value" :lines="3" />
    <ErrorMessage v-else-if="schedule.error.value" :error="schedule.error.value" retry @retry="schedule.reload()" />
    <form v-else class="stack" novalidate @submit.prevent="save">
      <div class="switch-row">
        <label class="switch">
          <input v-model="form.enabled" type="checkbox" role="switch" name="form_enabled" :aria-describedby="'schedule-state'" />
          <span class="track" aria-hidden="true"><span class="thumb" /></span>
          <span class="switch-text">{{ form.enabled ? t('schedule.on') : t('schedule.off') }}</span>
        </label>
        <span v-if="dirty" class="badge badge-warning">{{ t('schedule.unsaved') }}</span>
      </div>
      <p id="schedule-state" class="sr-only">{{ form.enabled ? t('schedule.on') : t('schedule.off') }}</p>

      <div class="field">
        <span id="schedule-what" class="field-label">{{ t('schedule.what') }}</span>
        <div v-if="!scenarios.length" class="row">
          <span class="muted small">{{ t('schedule.noScenarios') }}</span>
          <button type="button" class="btn btn-sm" @click="emit('addTemplate')">{{ t('site.addTemplate') }}</button>
        </div>
        <select v-else v-model="form.scenarioId" name="scenario_id" class="select" aria-labelledby="schedule-what" required>
          <option v-for="s in scenarios" :key="s.id" :value="s.id">{{ s.name }}</option>
        </select>
        <span v-if="fields.scenario_id" class="field-error">{{ fields.scenario_id.text }}</span>
      </div>

      <fieldset v-if="scenarios.length" class="field how">
        <legend class="field-label">{{ t('schedule.how') }}</legend>
        <div class="options" role="radiogroup" :aria-label="t('schedule.how')">
          <label v-for="kind in SCHEDULE_KINDS" :key="kind" class="opt">
            <input type="radio" name="schedule-kind" :value="kind" :checked="form.choice.kind === kind" @change="pickKind(kind)" />
            <span>{{ t(KIND_KEYS[kind]) }}</span>
          </label>
        </div>
      </fieldset>

      <div v-if="scenarios.length && form.choice.kind === 'weekly'" class="field">
        <span id="schedule-day" class="field-label">{{ t('schedule.dayLabel') }}</span>
        <div class="days" role="radiogroup" aria-labelledby="schedule-day">
          <label v-for="d in weekdayOptions" :key="d.day" class="day" :title="d.long">
            <input v-model="form.choice.weekday" type="radio" name="schedule-weekday" :value="d.day" :aria-label="d.long" />
            <span aria-hidden="true">{{ d.short }}</span>
          </label>
        </div>
      </div>

      <fieldset v-if="scenarios.length && showTime" class="field time-field">
        <legend class="field-label">{{ t('schedule.timeLabel') }}</legend>
        <div class="row time-row">
          <select v-model="hour" name="schedule_hour" class="select num" :aria-label="t('schedule.hours')">
            <option v-for="h in HOURS" :key="h" :value="h">{{ h }}</option>
          </select>
          <span aria-hidden="true">:</span>
          <select v-model="minute" name="schedule_minute" class="select num" :aria-label="t('schedule.minutes')">
            <option v-for="m in minuteOptions" :key="m" :value="m">{{ m }}</option>
          </select>
        </div>
      </fieldset>

      <div v-if="scenarios.length && form.choice.kind === 'custom'" class="field">
        <LabelWithHint for="schedule-cron" :label="t('schedule.cron')" :hint="t('help.fields.schedule')" />
        <input
          id="schedule-cron"
          v-model="form.choice.cron"
          name="cron"
          class="input mono"
          required
          minlength="9"
          maxlength="100"
          :aria-invalid="Boolean(fields.cron)"
          aria-describedby="cron-hint"
        />
        <span v-if="fields.cron" class="field-error">{{ fields.cron.text }}</span>
        <span id="cron-hint" class="field-hint">{{ t('schedule.cronHint') }}</span>
      </div>

      <p v-if="scenarios.length" class="zone small">
        {{ t('schedule.zoneLine', { zone: form.timezone }) }}
        <button type="button" class="link" :aria-expanded="zoneOpen" aria-controls="schedule-zone" @click="zoneOpen = !zoneOpen">
          {{ t('schedule.zoneChange') }}
        </button>
      </p>
      <label v-if="zoneOpen" id="schedule-zone" class="field">
        <span class="field-label">{{ t('schedule.timezone') }}</span>
        <select v-model="form.timezone" name="timezone" class="select">
          <option v-for="z in zoneList" :key="z" :value="z">{{ z }}</option>
        </select>
      </label>

      <div v-if="scenarios.length" class="preview" aria-live="polite">
        <p v-if="!form.enabled" class="muted small">{{ t('schedule.previewOff') }}</p>
        <template v-else>
          <p v-if="previewSentence" class="sentence">{{ previewSentence }}</p>
          <template v-if="upcomingLines.length">
            <h3>{{ t('schedule.upcoming') }}</h3>
            <ul class="small num">
              <li v-for="line in upcomingLines" :key="line">{{ line }}</li>
            </ul>
          </template>
          <p v-else-if="customUnsaved" class="muted small">{{ t('schedule.customLater') }}</p>
        </template>
        <p v-if="lastRunText" class="muted small">{{ lastRunText }}</p>
      </div>

      <p v-if="scenarios.length" class="field-hint tip">{{ t('schedule.tip') }}</p>

      <div v-if="scenarios.length" class="row">
        <button type="submit" class="btn btn-primary" :disabled="busy || !form.scenarioId || timeInvalid">
          {{ busy ? t('common.saving') : form.enabled && !saved ? t('schedule.saveEnable') : t('schedule.save') }}
        </button>
        <span v-if="justSaved && !dirty" class="small ok" role="status">{{ savedMessage }}</span>
      </div>
      <ErrorMessage v-if="error" :error="error" />
    </form>
  </Panel>
</template>

<style scoped>
.switch-row {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-wrap: wrap;
}

.switch {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  cursor: pointer;
  min-height: 32px;
}

.switch input {
  position: absolute;
  opacity: 0;
  width: 1px;
  height: 1px;
}

.track {
  flex: none;
  width: 40px;
  height: 22px;
  border-radius: 11px;
  background: var(--surface-2);
  border: 2px solid var(--control-border);
  position: relative;
}

.thumb {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: var(--text-muted);
  transition: transform 0.15s;
}

.switch input:checked + .track {
  background: var(--accent-soft);
  border-color: var(--accent);
}

.switch input:checked + .track .thumb {
  transform: translateX(18px);
  background: var(--accent);
}

.switch input:focus-visible + .track {
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
}

.switch-text {
  font-weight: 500;
}

.how {
  border: 0;
  padding: 0;
  margin: 0;
  min-width: 0;
}

.options {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(170px, 100%), 1fr));
  gap: var(--space-2);
}

.opt {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: 6px 10px;
  border: 1px solid var(--control-border);
  border-radius: var(--radius);
  background: var(--surface);
  cursor: pointer;
  min-height: 34px;
  font-size: var(--fs-base);
}

.opt:has(input:checked) {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.opt:has(input:focus-visible),
.day:has(input:focus-visible) {
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
}

.days {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}

.day {
  min-width: 44px;
  height: 34px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--control-border);
  border-radius: var(--radius);
  background: var(--surface);
  cursor: pointer;
  font-size: var(--fs-md);
}

.day input {
  position: absolute;
  opacity: 0;
  width: 1px;
  height: 1px;
}

.day:has(input:checked) {
  border-color: var(--accent);
  background: var(--accent-soft);
  font-weight: 600;
}

.time-field {
  border: 0;
  padding: 0;
  margin: 0;
  min-width: 0;
}

.time-row {
  gap: var(--space-1);
}

.time-row .select {
  width: 80px;
}

.zone {
  margin: 0;
  color: var(--text-muted);
}

.link {
  font: inherit;
  padding: 0;
  margin-left: var(--space-1);
  color: var(--accent-text);
  background: none;
  border: 0;
  text-decoration: underline;
  cursor: pointer;
}

.preview {
  border-top: 1px solid var(--border);
  padding-top: var(--space-3);
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
}

.preview p,
.preview h3 {
  margin: 0;
}

.preview h3 {
  margin-top: var(--space-2);
  font-size: var(--fs-md);
  font-weight: 600;
}

.sentence {
  font-weight: 500;
}

.preview ul {
  margin: 0;
  padding-left: var(--space-4);
}

.tip {
  margin: 0;
}

.ok {
  color: var(--success);
}
</style>
