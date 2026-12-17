<script setup lang="ts">
// «Что выполнит сервер»: поля профиля после применения лимитов. Свёрнуто, пока ничего не урезано;
// если сервер что-то урезал, раскрыто и у такой строки видно «6 вместо 10».

import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import HelpHint from '@/components/HelpHint.vue'
import { useLoadText } from '@/composables/useLoadText'
import { LOAD_FIELD_KEYS } from '@/i18n/labels'
import type { LoadFieldRow } from '@/utils/loadClamp'

const props = defineProps<{
  rows: LoadFieldRow[]
  /** Шагов в потоке: от этого зависит, чем считать частоту — запросами или проходами. */
  passLength: number
}>()

const { t } = useI18n()
const text = useLoadText()

const anyClamped = (): boolean => props.rows.some((row) => row.clamped)
const open = ref(anyClamped())
// Урезание появилось или исчезло — раскрываем или сворачиваем; ручной выбор до этого сохраняется.
watch(anyClamped, (value) => (open.value = value))

function onToggle(event: Event): void {
  open.value = (event.target as HTMLDetailsElement).open
}

function was(row: LoadFieldRow): string {
  return text.fieldWas(row.kind, row.requested)
}
</script>

<template>
  <div class="effective">
    <p class="field-label">
      {{ t('editor.effective.title') }}
      <HelpHint compact :term="t('editor.effective.title')" :text="t('hint.editor.effective')" />
    </p>
    <details :open="open" @toggle="onToggle">
      <summary>{{ t('editor.effective.details') }}</summary>
      <dl class="dl">
        <template v-for="row in rows" :key="row.key">
          <dt>{{ t(LOAD_FIELD_KEYS[row.key]) }}</dt>
          <dd class="num" :class="{ 'text-warning': row.clamped }">
            <template v-if="row.clamped">{{ t('editor.effective.instead', { now: text.fieldValue(row.kind, row.effective, passLength), was: was(row) }) }}</template>
            <template v-else>{{ text.fieldValue(row.kind, row.effective, passLength) }}</template>
            <span v-if="row.clamped" class="badge badge-warning">{{ t('editor.effective.clamped') }}</span>
          </dd>
        </template>
      </dl>
    </details>
  </div>
</template>

<style scoped>
.effective {
  border-top: 1px solid var(--border);
  padding-top: var(--space-2);
}

.badge {
  margin-inline-start: var(--space-2);
}

summary {
  cursor: pointer;
  min-height: 24px;
  color: var(--text-muted);
  font-size: var(--fs-md);
}

summary:focus-visible {
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
}
</style>
