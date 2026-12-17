<script setup lang="ts">
// Левая навигация в два уровня: «Общее» (сайты, уведомления) и разделы текущего сайта.
// Группа сайта показывается всегда; пока сайт не выбран, её пункты неактивны.
// Меньше 640px навигация — нижняя панель из пяти пунктов.

import { computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '@/stores/auth'
import { useCurrentSiteStore } from '@/stores/currentSite'
import Icon, { type IconName } from './Icon.vue'

const route = useRoute()
const { t } = useI18n()
const auth = useAuthStore()
const current = useCurrentSiteStore()

interface NavItem {
  to: string
  label: string
  icon: IconName
  active: boolean
}

const routeSiteId = computed(() => {
  const id = route.params.siteId
  return typeof id === 'string' ? id : null
})

// Пользователь известен, как только он вошёл: подхватываем его сохранённый сайт и сверяем со списком.
watch(
  () => auth.user?.id,
  (id) => {
    if (!id) return
    current.bind(id)
    void current.refresh()
  },
  { immediate: true },
)
watch(routeSiteId, (id) => current.remember(id), { immediate: true })
// Список сайтов обновляется при заходе на него (сайт могли добавить или удалить).
watch(
  () => route.name,
  (name) => {
    if (name === 'sites') void current.refresh()
  },
)
// Выбранного сайта нет в загруженном списке (только что добавлен или удалён): сверяем ещё раз.
watch(
  () => (current.loaded && current.siteId && !current.site ? current.siteId : null),
  (id) => {
    if (id) void current.refresh()
  },
)

const generalItems = computed<NavItem[]>(() => [
  { to: '/sites', label: t('nav.sites'), icon: 'sites', active: route.name === 'sites' },
  { to: '/channels', label: t('nav.channels'), icon: 'bell', active: route.name === 'channels' },
])

const siteItems = computed<NavItem[]>(() => {
  const base = `/sites/${current.siteId ?? ''}`
  return [
    { to: `${base}/dashboard`, label: t('nav.dashboard'), icon: 'dashboard', active: route.name === 'dashboard' },
    { to: `${base}/runs`, label: t('nav.runs'), icon: 'runs', active: route.name === 'runs' || route.name === 'run' },
    {
      to: base,
      label: t('nav.siteSettings'),
      icon: 'shield',
      active: route.name === 'site' || String(route.name).startsWith('scenario-'),
    },
  ]
})

const hasSite = computed(() => current.loaded && current.site !== null)
const siteName = computed(() => current.site?.name ?? '')
</script>

<template>
  <nav class="sidenav" :aria-label="t('nav.main')">
    <RouterLink v-slot="{ href, navigate }" to="/sites" custom>
      <a :href="href" class="brand" :aria-label="t('app.home')" @click="navigate">
        <svg viewBox="0 0 32 32" width="26" height="26" aria-hidden="true">
          <path
            d="M5 22h5l3-10 4 14 3-9 2 5h5"
            fill="none"
            stroke="currentColor"
            stroke-width="2.6"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
        <span class="brand-name">{{ t('app.name') }}</span>
      </a>
    </RouterLink>

    <div class="group group-general" role="group" aria-labelledby="nav-general">
      <h2 id="nav-general" class="group-title quiet">{{ t('nav.general') }}</h2>
      <ul class="items">
        <li v-for="item in generalItems" :key="item.to" :class="{ notifications: item.to === '/channels' }">
          <RouterLink
            :to="item.to"
            class="item"
            :class="{ active: item.active }"
            :aria-current="item.active ? 'page' : undefined"
            :title="item.label"
          >
            <Icon :name="item.icon" :size="18" />
            <span class="label">{{ item.label }}</span>
          </RouterLink>
        </li>
      </ul>
    </div>

    <div class="group group-site" role="group" aria-labelledby="nav-site">
      <div class="site-head">
        <h2
          id="nav-site"
          class="group-title site-name"
          :class="{ empty: !hasSite }"
          :title="hasSite ? siteName : undefined"
        >
          {{ hasSite ? siteName : t('nav.noSite') }}
        </h2>
        <RouterLink v-if="hasSite" v-slot="{ href, navigate }" to="/sites" custom><a :href="href" class="change" @click="navigate">{{ t('nav.change') }}</a></RouterLink>
      </div>
      <ul class="items">
        <li v-for="item in siteItems" :key="item.label">
          <RouterLink
            v-if="hasSite"
            :to="item.to"
            class="item"
            :class="{ active: item.active }"
            :aria-current="item.active ? 'page' : undefined"
            :title="item.label"
          >
            <Icon :name="item.icon" :size="18" />
            <span class="label">{{ item.label }}</span>
          </RouterLink>
          <span
            v-else
            class="item disabled"
            role="link"
            aria-disabled="true"
            aria-describedby="nav-site-note"
            :title="t('nav.pickSite')"
          >
            <Icon :name="item.icon" :size="18" />
            <span class="label">{{ item.label }}</span>
          </span>
        </li>
      </ul>
      <p v-if="!hasSite" id="nav-site-note" class="note">{{ t('nav.pickSite') }}</p>
    </div>
  </nav>
</template>

<style scoped>
.sidenav {
  width: var(--nav-width);
  flex-shrink: 0;
  background: var(--bg-elevated);
  border-right: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  align-items: stretch;
  position: sticky;
  top: 0;
  align-self: flex-start;
  height: 100vh;
  height: 100dvh;
  overflow-y: auto;
  z-index: 20;
}

.brand {
  height: var(--topbar-height);
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: 0 var(--space-4);
  color: var(--accent-text);
  border-bottom: 1px solid var(--border);
}

.brand:hover {
  text-decoration: none;
}

.brand-name {
  font-size: var(--fs-lg);
  font-weight: 600;
  color: var(--text);
}

.group {
  padding: var(--space-3) 0 var(--space-2);
}

.group + .group {
  border-top: 1px solid var(--border);
}

.group-title {
  margin: 0;
  padding: 0 var(--space-4) var(--space-1);
  font-size: var(--fs-sm);
  font-weight: 500;
  line-height: 1.3;
  color: var(--text-muted);
}

.site-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--space-2);
  padding-right: var(--space-4);
}

.site-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  font-size: var(--fs-base);
  font-weight: 600;
  color: var(--text);
  min-height: 1.3em;
}

.site-name.empty {
  font-weight: 500;
  color: var(--text-muted);
}

.change {
  flex-shrink: 0;
  font-size: var(--fs-sm);
}

.items {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.item {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: 8px var(--space-4);
  font-size: var(--fs-base);
  color: var(--text-muted);
  border-left: 2px solid transparent;
  text-decoration: none;
}

a.item:hover {
  color: var(--text);
  background: var(--surface-hover);
  text-decoration: none;
}

.item.active {
  color: var(--accent-text);
  border-left-color: var(--accent);
  background: var(--accent-soft);
}

/* Неактивный пункт заметно приглушён; контраст с фоном панели не ниже 3:1. */
.item.disabled {
  color: var(--nav-disabled);
  cursor: not-allowed;
}

.note {
  margin: var(--space-2) 0 0;
  padding: 0 var(--space-4);
  font-size: var(--fs-sm);
  color: var(--text-muted);
}

.label {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* Меньше 640px навигация — нижняя панель на всю ширину, контент получает полную ширину. */
@media (max-width: 640px) {
  .sidenav {
    position: fixed;
    top: auto;
    right: 0;
    bottom: 0;
    left: 0;
    width: auto;
    height: auto;
    flex-direction: row;
    border-right: none;
    border-top: 1px solid var(--border);
    padding-bottom: env(safe-area-inset-bottom);
    overflow: visible;
  }

  .brand,
  .group-title,
  .site-head {
    display: none;
  }

  /* Обе группы сливаются в одну строку пунктов. */
  .group {
    display: contents;
  }

  .group + .group {
    border-top: none;
  }

  .items {
    display: contents;
  }

  .sidenav li.notifications { order: 5; }

  /* Ширина пункта — по подписи плюс равная доля свободного места: все подписи одного размера
     и с зазором не меньше 4px с каждой стороны, даже «Уведомления» на экране 320px. */
  .sidenav li {
    flex: 1 1 auto;
    min-width: 0;
    display: flex;
  }

  .item {
    flex: 1;
    min-width: 0;
    height: var(--bottom-nav-height);
    flex-direction: column;
    justify-content: center;
    gap: 2px;
    padding: 4px;
    border-left: none;
    border-top: 2px solid transparent;
  }

  .item.active {
    border-top-color: var(--accent);
  }

  .label {
    max-width: 100%;
    font-size: 11px;
    line-height: 1.2;
    text-align: center;
  }

  /* Пояснение к неактивным пунктам остаётся для чтения с экрана, но не занимает места. */
  .note {
    position: absolute;
    width: 1px;
    height: 1px;
    margin: -1px;
    padding: 0;
    overflow: hidden;
    clip: rect(0, 0, 0, 0);
    white-space: nowrap;
  }
}
</style>
