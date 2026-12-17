<script lang="ts">
// Открыта может быть одна подсказка: открытие новой закрывает прежнюю.
let closeOpenHint: (() => void) | null = null
</script>

<script setup lang="ts">
// Кнопка «?» с короткой подсказкой. Подсказка открывается по нажатию (не по наведению),
// закрывается по Escape, повторному нажатию и щелчку вне неё.

import { nextTick, onBeforeUnmount, reactive, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'

const props = withDefaults(defineProps<{ term: string; text?: string }>(), { text: undefined })

const { t } = useI18n()
const id = useId()
const open = ref(false)
const button = ref<HTMLButtonElement | null>(null)
const popover = ref<HTMLElement | null>(null)
const pos = reactive({ top: 0, left: 0, width: 280 })

const MARGIN = 8
const MAX_WIDTH = 320

// Подсказка фиксирована относительно окна: её не обрезают контейнеры с overflow.
function place(): void {
  const trigger = button.value
  if (!trigger) return
  const rect = trigger.getBoundingClientRect()
  const width = Math.min(MAX_WIDTH, window.innerWidth - MARGIN * 2)
  pos.width = width
  pos.left = Math.min(Math.max(MARGIN, rect.left), window.innerWidth - width - MARGIN)
  let top = rect.bottom + 6
  const height = popover.value?.offsetHeight ?? 0
  if (top + height > window.innerHeight - MARGIN && rect.top - height - 6 > MARGIN) {
    top = rect.top - height - 6
  }
  pos.top = top
}

function onKey(event: Event): void {
  if ((event as KeyboardEvent).key !== 'Escape') return
  event.stopPropagation()
  close(true)
}

function onPointer(event: Event): void {
  const target = event.target as Node
  if (button.value?.contains(target) || popover.value?.contains(target)) return
  close(false)
}

function listen(on: boolean): void {
  const method = on ? 'addEventListener' : 'removeEventListener'
  document[method]('keydown', onKey)
  document[method]('pointerdown', onPointer)
  window[method]('resize', place)
  window[method]('scroll', place, true)
}

async function show(): Promise<void> {
  if (closeOpenHint && closeOpenHint !== closeSelf) closeOpenHint()
  closeOpenHint = closeSelf
  open.value = true
  listen(true)
  await nextTick()
  place()
}

function close(restoreFocus: boolean): void {
  if (!open.value) return
  open.value = false
  if (closeOpenHint === closeSelf) closeOpenHint = null
  listen(false)
  if (restoreFocus) button.value?.focus()
}

function closeSelf(): void {
  close(false)
}

function toggle(): void {
  if (open.value) close(false)
  else void show()
}

onBeforeUnmount(() => {
  if (closeOpenHint === closeSelf) closeOpenHint = null
  listen(false)
})
</script>

<template>
  <span class="help-hint">
    <button
      ref="button"
      type="button"
      class="help-btn"
      :aria-expanded="open"
      :aria-controls="id"
      :aria-label="t('help.hint.open', { term: props.term })"
      @click="toggle"
    >
      <span aria-hidden="true">?</span>
    </button>
    <div
      v-if="open"
      :id="id"
      ref="popover"
      class="help-popover"
      role="group"
      :aria-label="props.term"
      :style="{ top: `${pos.top}px`, left: `${pos.left}px`, width: `${pos.width}px` }"
    >
      <p class="help-term">{{ props.term }}</p>
      <slot>
        <p v-if="props.text" class="help-text">{{ props.text }}</p>
      </slot>
    </div>
  </span>
</template>

<style scoped>
.help-hint {
  display: inline-flex;
  align-items: center;
  vertical-align: middle;
}

.help-btn {
  width: 24px;
  height: 24px;
  padding: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font: inherit;
  font-size: var(--fs-sm);
  font-weight: 600;
  line-height: 1;
  color: var(--text-muted);
  background: transparent;
  border: 1px solid var(--control-border);
  border-radius: 50%;
  cursor: pointer;
}

.help-btn:hover,
.help-btn[aria-expanded='true'] {
  color: var(--accent-text);
  border-color: var(--accent);
  background: var(--accent-soft);
}

.help-popover {
  position: fixed;
  z-index: 45;
  max-width: min(320px, calc(100vw - 16px));
  max-height: calc(100vh - 16px);
  overflow-y: auto;
  box-sizing: border-box;
  padding: var(--space-3);
  background: var(--surface);
  color: var(--text);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-panel);
  font-size: var(--fs-md);
  font-weight: 400;
  text-align: left;
  white-space: normal;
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
