// Текущий сайт для навигации: последний открытый сайт и список сайтов пользователя (для названия).
// Идентификатор хранится в памяти и в localStorage отдельно для каждого пользователя;
// после загрузки списка он проверяется: если сайта больше нет, выбор сбрасывается.

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { sitesApi } from '@/api/endpoints'
import type { SiteOut } from '@/api/types'

const STORAGE_PREFIX = 'lw.currentSite.'

function readStorage(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

function writeStorage(key: string, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(key)
    else localStorage.setItem(key, value)
  } catch {
    // Без localStorage выбор действует до перезагрузки.
  }
}

export const useCurrentSiteStore = defineStore('currentSite', () => {
  const siteId = ref<string | null>(null)
  const sites = ref<SiteOut[]>([])
  const loaded = ref(false)
  let userId: string | null = null
  let loading: Promise<void> | null = null
  let version = 0

  // Сохранённый идентификатор ещё не подтверждает, что сайт существует и доступен.
  const site = computed(() => loaded.value ? sites.value.find((item) => item.id === siteId.value) ?? null : null)

  function storageKey(): string | null {
    return userId ? `${STORAGE_PREFIX}${userId}` : null
  }

  /** Привязка к пользователю: подхватывает сохранённый выбор, пока список ещё грузится. */
  function bind(id: string): void {
    if (userId === id) return
    userId = id
    version++
    loading = null
    loaded.value = false
    sites.value = []
    const saved = readStorage(`${STORAGE_PREFIX}${id}`)
    siteId.value = saved || null
  }

  function remember(id: string | null | undefined): void {
    if (!id) return
    siteId.value = id
    const key = storageKey()
    if (key) writeStorage(key, id)
  }

  function forget(): void {
    siteId.value = null
    const key = storageKey()
    if (key) writeStorage(key, null)
  }

  /** Загружает список сайтов и сбрасывает выбор, если выбранного сайта в списке нет. */
  function refresh(): Promise<void> {
    const requestedVersion = version
    loading ??= (async () => {
      try {
        const expectedUser = userId
        const items: SiteOut[] = []
        let total = 0
        do {
          const page = await sitesApi.list(100, items.length)
          if (userId !== expectedUser || version !== requestedVersion) return
          items.push(...page.items)
          total = page.total
          if (!page.items.length) break
        } while (items.length < total)
        sites.value = items
        loaded.value = true
        if (siteId.value && !items.some((item) => item.id === siteId.value)) forget()
      } catch {
        // Без списка навигация показывает только то, что уже известно; повтор — при следующем переходе.
      } finally {
        if (version === requestedVersion) loading = null
      }
    })()
    return loading
  }

  /** При выходе очищаем память; сохранённый выбор остаётся для следующего входа. */
  function clear(): void {
    siteId.value = null
    userId = null
    version++
    loading = null
    sites.value = []
    loaded.value = false
  }

  return { siteId, sites, loaded, site, bind, remember, forget, refresh, clear }
})
