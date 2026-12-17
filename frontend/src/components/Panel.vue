<script setup lang="ts">
// Панель дашборда: заголовок с кнопкой «?», необязательные действия справа, содержимое.

import HelpHint from './HelpHint.vue'

withDefaults(defineProps<{ title?: string; description?: string; flush?: boolean; hint?: string }>(), {
  title: undefined,
  hint: undefined,
  description: undefined,
  flush: false,
})
</script>

<template>
  <section class="panel" :aria-label="title">
    <header v-if="title || $slots.actions" class="panel-header">
      <div class="panel-titles">
        <div v-if="title" class="panel-heading">
          <h2 class="panel-title">{{ title }}</h2>
          <HelpHint v-if="hint" :term="title" :text="hint" />
        </div>
        <p v-if="description" class="panel-desc">{{ description }}</p>
      </div>
      <div v-if="$slots.actions" class="panel-actions">
        <slot name="actions" />
      </div>
    </header>
    <div class="panel-body" :class="{ flush }">
      <slot />
    </div>
  </section>
</template>

<style scoped>
.panel {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-panel);
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4) 0;
  flex-wrap: wrap;
}

.panel-heading {
  display: flex;
  align-items: center;
  gap: var(--space-1);
}

.panel-title {
  font-size: var(--fs-md);
  font-weight: 600;
}

.panel-desc {
  margin: 0;
  font-size: var(--fs-sm);
  color: var(--text-muted);
}

.panel-actions {
  display: flex;
  gap: var(--space-1);
  align-items: center;
  flex-wrap: wrap;
}

.panel-body {
  padding: var(--space-3) var(--space-4) var(--space-4);
  flex: 1;
  min-width: 0;
}

.panel-body.flush {
  padding: var(--space-2) 0 0;
  overflow-x: auto;
}
</style>
