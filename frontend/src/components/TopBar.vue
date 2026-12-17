<script setup lang="ts">
// Верхняя панель: заголовок страницы, место для элементов страницы (дашборд телепортирует
// туда выбор сайта и времени), переключатели языка и темы, меню пользователя.

import LanguageSwitcher from './LanguageSwitcher.vue'
import ThemeSwitcher from './ThemeSwitcher.vue'
import UserMenu from './UserMenu.vue'

defineProps<{ title: string }>()
</script>

<template>
  <header class="topbar">
    <div class="row">
      <h1 class="title">{{ title }}</h1>
      <div class="global">
        <LanguageSwitcher />
        <ThemeSwitcher />
        <UserMenu />
      </div>
    </div>
    <div id="topbar-controls" class="controls" />
  </header>
</template>

<style scoped>
.topbar {
  min-height: var(--topbar-height);
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-1) var(--space-3);
  background: var(--bg-elevated);
  border-bottom: 1px solid var(--border);
  position: sticky;
  top: 0;
  z-index: 15;
  flex-wrap: wrap;
}

/* На широком экране строка с заголовком и переключателями растворяется в общей линейке. */
.row {
  display: contents;
}

.title {
  order: 0;
  font-size: var(--fs-lg);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 40ch;
}

.controls {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex: 1;
  flex-wrap: wrap;
  min-width: 0;
  order: 1;
}

.global {
  order: 2;
  display: flex;
  align-items: center;
  gap: var(--space-1);
  margin-left: auto;
}

/* Узкий экран: липкая только первая строка (заголовок и переключатели); элементы страницы
   идут второй строкой, переносятся и уезжают вместе со страницей. */
@media (max-width: 640px) {
  .topbar {
    display: contents;
  }

  .row {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    min-height: var(--topbar-height);
    padding: var(--space-1) var(--space-3);
    background: var(--bg-elevated);
    border-bottom: 1px solid var(--border);
    position: sticky;
    top: 0;
    z-index: 15;
  }

  .title {
    flex: 1 1 0;
    min-width: 0;
    max-width: none;
    font-size: var(--fs-md);
  }

  .global {
    margin-left: 0;
  }

  .controls {
    order: 0;
    flex: 0 0 auto;
    padding: var(--space-2) var(--space-3);
    background: var(--bg-elevated);
    border-bottom: 1px solid var(--border);
  }

  .controls:empty {
    display: none;
  }
}
</style>
