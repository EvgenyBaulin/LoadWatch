<script lang="ts">
// Состояние, общее для всех подсказок на странице: открыта может быть только одна,
// для каждой действует небольшая задержка наведения.
interface OpenHint {
  id: string
  close: () => void
}
let current: OpenHint | null = null
</script>

<script setup lang="ts">
// Кнопка «?» с пояснением. Открывается по наведению мыши (с небольшой задержкой), по фокусу
// с клавиатуры и по нажатию (нужно для касаний). Закрывается по Escape, повторному нажатию
// и щелчку вне подсказки. С слотом trigger вместо «?» кнопкой становится переданный элемент
// (например, бейдж статуса).

import { nextTick, onBeforeUnmount, reactive, ref, useId, useSlots } from 'vue'
import { useI18n } from 'vue-i18n'

const props = withDefaults(
  defineProps<{
    term: string
    text?: string
    /** Уменьшенный «?» для таблиц и плотных строк. */
    compact?: boolean
  }>(),
  { text: undefined, compact: false },
)

const { t } = useI18n()
const slots = useSlots()
const id = useId()
const open = ref(false)
// Закреплённая подсказка не закрывается при уходе указателя.
const pinned = ref(false)
const button = ref<HTMLElement | null>(null)
const popover = ref<HTMLElement | null>(null)
const pos = reactive({ top: 0, left: 0, width: 280, maxHeight: 600 })

const MARGIN = 8
const GAP = 6
// Выше этого поле считается слишком большим, чтобы обходить его целиком.
const MAX_AVOID_HEIGHT = 260
const MAX_WIDTH = 320
const OPEN_DELAY = 150
const CLOSE_DELAY = 200

let restoringFocus = false
let openTimer: number | undefined
let closeTimer: number | undefined

function clearTimers(): void {
  window.clearTimeout(openTimer)
  window.clearTimeout(closeTimer)
}

// Область, которую подсказка не должна закрывать: поле целиком (подпись, ввод, варианты)
// или, если поле слишком высокое, строка, в которой стоит «?».
function describedRect(trigger: HTMLElement): DOMRect {
  const own = trigger.getBoundingClientRect()
  const field = trigger.closest<HTMLElement>('.field, fieldset')
  const candidate = field ?? trigger.parentElement
  const rect = candidate?.getBoundingClientRect()
  if (!rect || rect.height > MAX_AVOID_HEIGHT || rect.width < own.width) return own
  return rect
}

// Подсказка фиксирована относительно окна: её не обрезают контейнеры с overflow.
// Порядок мест: под описываемым элементом, над ним, справа, слева; берётся первое,
// где она целиком помещается в окно. Если нигде, остаётся прежнее поведение: под «?»
// или над ним, сдвинутая внутрь окна.
function place(): void {
  const trigger = button.value
  if (!trigger) return
  const rect = trigger.getBoundingClientRect()
  const avoid = describedRect(trigger)
  const width = Math.min(MAX_WIDTH, window.innerWidth - MARGIN * 2)
  pos.width = width
  const rail = document.querySelector<HTMLElement>('.sidenav')
  const railRect = rail?.getBoundingClientRect()
  const bottom = rail && getComputedStyle(rail).position === 'fixed' && railRect ? railRect.top : window.innerHeight
  pos.maxHeight = Math.max(0, bottom - MARGIN * 2)
  const height = Math.min(popover.value?.offsetHeight ?? 0, pos.maxHeight)
  const maxLeft = window.innerWidth - width - MARGIN
  const startLeft = Math.min(Math.max(MARGIN, rect.left), maxLeft)
  const spots = [
    { top: avoid.bottom + GAP, left: startLeft },
    { top: avoid.top - GAP - height, left: startLeft },
    { top: rect.top, left: avoid.right + GAP },
    { top: rect.top, left: avoid.left - GAP - width },
  ]
  const fits = (spot: { top: number; left: number }): boolean =>
    spot.top >= MARGIN && spot.top + height <= bottom - MARGIN && spot.left >= MARGIN && spot.left <= maxLeft
  const chosen = spots.find(fits)
  if (chosen) {
    pos.top = chosen.top
    pos.left = chosen.left
    return
  }
  pos.left = startLeft
  let top = rect.bottom + GAP
  if (top + height > bottom - MARGIN && rect.top - height - GAP > MARGIN) {
    top = rect.top - height - GAP
  }
  pos.top = Math.max(MARGIN, Math.min(top, bottom - height - MARGIN))
}

function onKey(event: Event): void {
  if ((event as KeyboardEvent).key !== 'Escape') return
  event.stopPropagation()
  hide(true)
}

function onPointer(event: Event): void {
  const target = event.target as Node
  if (button.value?.contains(target) || popover.value?.contains(target)) return
  hide(false)
}

function listen(on: boolean): void {
  const method = on ? 'addEventListener' : 'removeEventListener'
  document[method]('keydown', onKey)
  document[method]('pointerdown', onPointer)
  window[method]('resize', place)
  window[method]('scroll', place, true)
}

async function show(): Promise<void> {
  clearTimers()
  if (open.value) return
  if (current && current.id !== id) current.close()
  current = { id, close: () => hide(false) }
  open.value = true
  listen(true)
  await nextTick()
  place()
  await nextTick()
  if (open.value) place()
}

function hide(restoreFocus: boolean): void {
  clearTimers()
  if (!open.value) return
  open.value = false
  pinned.value = false
  if (current?.id === id) {
    current = null
  }
  listen(false)
  if (restoreFocus) {
    restoringFocus = true
    button.value?.focus()
    restoringFocus = false
  }
}

const hoverCapable = (): boolean => !window.matchMedia('(hover: none)').matches

function onEnter(event: PointerEvent): void {
  if (event.pointerType === 'touch' || !hoverCapable()) return
  window.clearTimeout(closeTimer)
  if (open.value) return
  window.clearTimeout(openTimer)
  openTimer = window.setTimeout(() => void show(), OPEN_DELAY)
}

function onLeave(event: PointerEvent): void {
  if (event.pointerType === 'touch') return
  window.clearTimeout(openTimer)
  if (!open.value || pinned.value || button.value?.matches(':focus-visible')) return
  window.clearTimeout(closeTimer)
  closeTimer = window.setTimeout(() => hide(false), CLOSE_DELAY)
}

function onFocus(): void {
  // Только фокус с клавиатуры: при щелчке мышью подсказку открывает щелчок, а не фокус.
  if (!restoringFocus && button.value?.matches(':focus-visible')) void show()
}

function onBlur(event: FocusEvent): void {
  const target = event.relatedTarget as Node | null
  if (target && (button.value?.contains(target) || popover.value?.contains(target))) return
  hide(false)
}

function onClick(): void {
  window.clearTimeout(openTimer)
  if (open.value && pinned.value) hide(false)
  else {
    pinned.value = true
    void show()
  }
}

onBeforeUnmount(() => {
  clearTimers()
  if (current?.id === id) current = null
  listen(false)
})
</script>

<template>
  <span class="help-hint" :class="{ compact: props.compact, wrap: !!slots.trigger }">
    <button
      ref="button"
      type="button"
      class="help-btn"
      :aria-describedby="open ? id : undefined"
      :aria-label="t('hint.open', { term: props.term })"
      @pointerenter="onEnter"
      @pointerleave="onLeave"
      @focus="onFocus"
      @blur="onBlur"
      @click="onClick"
    >
      <slot name="trigger"><span class="mark" aria-hidden="true">?</span></slot>
    </button>
    <Teleport to="body">
      <div
        v-if="open"
        :id="id"
        ref="popover"
        class="help-popover"
        role="tooltip"
        tabindex="-1"
        :style="{ top: `${pos.top}px`, left: `${pos.left}px`, width: `${pos.width}px`, maxHeight: `${pos.maxHeight}px` }"
        @pointerenter="onEnter"
        @pointerleave="onLeave"
        @focusout="onBlur"
      >
        <p class="help-term">{{ props.term }}</p>
        <slot>
          <p v-if="props.text" class="help-text">{{ props.text }}</p>
        </slot>
      </div>
    </Teleport>
  </span>
</template>

<style scoped>
.help-hint {
  display: inline-flex;
  align-items: center;
  vertical-align: middle;
}

.help-btn {
  all: unset;
  box-sizing: border-box;
  /* Область нажатия не меньше 24px, видимый кружок меньше. */
  width: 24px;
  height: 24px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: help;
}

.mark {
  width: 20px;
  height: 20px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: var(--fs-sm);
  font-weight: 600;
  line-height: 1;
  color: var(--text-muted);
  border: 1px solid var(--control-border);
  border-radius: 50%;
}

.compact .mark {
  width: 16px;
  height: 16px;
  font-size: 11px;
}

.help-btn:hover .mark,
.help-btn:focus-visible .mark,
.help-btn[aria-describedby] .mark {
  color: var(--accent-text);
  border-color: var(--accent);
  background: var(--accent-soft);
}

.help-btn:focus-visible {
  outline: 2px solid var(--focus-ring);
  outline-offset: 1px;
  border-radius: 50%;
}

/* Вариант с собственным элементом вместо «?»: кнопка по размеру содержимого. */
.wrap .help-btn {
  width: auto;
  height: auto;
  cursor: help;
}

.wrap .help-btn:focus-visible {
  border-radius: var(--radius);
}

.help-popover {
  position: fixed;
  z-index: 60;
  max-width: min(320px, calc(100vw - 16px));
  max-height: calc(100vh - 16px);
  overflow-y: auto;
  box-sizing: border-box;
  padding: var(--space-3);
  background: var(--surface);
  color: var(--text);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-panel);
  box-shadow: var(--shadow);
  font-size: var(--fs-md);
  font-weight: 400;
  text-align: left;
  white-space: normal;
  text-transform: none;
  letter-spacing: normal;
}

.help-popover :deep(p) {
  margin: 0;
}

.help-popover :deep(p + p) {
  margin-top: var(--space-2);
}

.help-term {
  margin: 0 0 var(--space-1);
  font-weight: 600;
}

.help-popover :deep(.help-muted) {
  color: var(--text-muted);
}
</style>
