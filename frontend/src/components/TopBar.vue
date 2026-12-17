<script setup lang="ts">
// Верхняя панель: заголовок страницы, место для элементов страницы (дашборд телепортирует
// туда выбор сайта и времени), переключатели языка и темы, меню пользователя.

import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useCurrentSiteStore } from '@/stores/currentSite'
import LanguageSwitcher from './LanguageSwitcher.vue'
import ThemeSwitcher from './ThemeSwitcher.vue'
import UserMenu from './UserMenu.vue'

defineProps<{ title: string }>()

const route = useRoute()
const current = useCurrentSiteStore()
// На телефоне панель навигации не показывает название сайта, поэтому оно стоит над заголовком.
const siteName = computed(() => (route.meta.siteScope ? (current.site?.name ?? '') : ''))
</script>

<template>
  <header class="topbar">
    <div class="row">
      <div class="heading">
        <p v-if="siteName" class="site-line" :title="siteName">{{ siteName }}</p>
        <h1 class="title">{{ title }}</h1>
      </div>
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

.heading {
  order: 0;
  min-width: 0;
  max-width: 40ch;
}

.title {
  font-size: var(--fs-lg);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* Название сайта показывает только телефон; на широком экране оно в левой панели. */
.site-line {
  display: none;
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

  .heading {
    flex: 1 1 0;
    max-width: none;
  }

  .title {
    font-size: var(--fs-md);
  }

  .site-line {
    display: block;
    margin: 0;
    font-size: var(--fs-sm);
    line-height: 1.2;
    color: var(--text-muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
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
