// Точка входа: Pinia, i18n, роутер, обработка 401.

import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import { onUnauthorized } from './api/client'
import { i18n } from './i18n'
import { router } from './router'
import { useAuthStore } from './stores/auth'
import { usePreferencesStore } from './stores/preferences'
// Шрифты: только нужные начертания и подмножества, раздаются с того же origin.
import '@fontsource/ibm-plex-sans/latin-400.css'
import '@fontsource/ibm-plex-sans/latin-500.css'
import '@fontsource/ibm-plex-sans/latin-600.css'
import '@fontsource/ibm-plex-sans/cyrillic-400.css'
import '@fontsource/ibm-plex-sans/cyrillic-500.css'
import '@fontsource/ibm-plex-sans/cyrillic-600.css'
import '@fontsource/ibm-plex-mono/latin-400.css'
import '@fontsource/ibm-plex-mono/cyrillic-400.css'
import './styles/tokens.css'
import './styles/base.css'

const app = createApp(App)
const pinia = createPinia()
app.use(pinia)
app.use(i18n)

// Тема и язык применяются сразу (инлайн-скрипт в index.html уже выставил их до загрузки).
usePreferencesStore()

onUnauthorized(() => {
  const auth = useAuthStore()
  if (!auth.token) return
  auth.logout()
  const current = router.currentRoute.value
  if (!current.meta.guest) {
    void router.push({ name: 'login', query: { redirect: current.fullPath } })
  }
})

app.use(router)
app.mount('#app')
