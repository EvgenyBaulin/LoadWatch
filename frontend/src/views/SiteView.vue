<script setup lang="ts">
// Страница сайта: путь первой проверки, подтверждение, сценарии, запуск, расписание, удаление.
// Порядок блоков зависит от того, какой шаг пути сейчас актуален.

import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { runsApi, scenariosApi, sitesApi } from '@/api/endpoints'
import type { ScheduleOut, SiteOut } from '@/api/types'
import ErrorMessage from '@/components/ErrorMessage.vue'
import Icon from '@/components/Icon.vue'
import Panel from '@/components/Panel.vue'
import Skeleton from '@/components/Skeleton.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import FirstCheckPath from '@/components/site/FirstCheckPath.vue'
import RunNowPanel from '@/components/site/RunNowPanel.vue'
import ScenariosPanel from '@/components/site/ScenariosPanel.vue'
import SchedulePanel from '@/components/site/SchedulePanel.vue'
import TriggerTokenPanel from '@/components/site/TriggerTokenPanel.vue'
import VerificationPanel from '@/components/site/VerificationPanel.vue'
import { useResource } from '@/composables/useResource'
import { useCurrentSiteStore } from '@/stores/currentSite'
import { useToastStore } from '@/stores/toasts'

type Block = 'verify' | 'scenarios' | 'run' | 'schedule'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const toasts = useToastStore()
const currentSite = useCurrentSiteStore()
const siteId = String(route.params.siteId)

const site = useResource(() => sitesApi.get(siteId))
const scenarios = useResource(() => scenariosApi.list(siteId))
const finishedRuns = useResource(() => runsApi.list(siteId, { status: 'finished', limit: 1, offset: 0 }))
const schedule = useResource(() => sitesApi.schedule(siteId))
const scenarioList = computed(() => scenarios.data.value?.items ?? [])
const scenariosPanel = ref<InstanceType<typeof ScenariosPanel> | null>(null)

// Ссылка на панель задаётся функцией: она стоит внутри v-for, где обычный ref стал бы массивом.
function setPanel(el: unknown): void {
  scenariosPanel.value = (el as InstanceType<typeof ScenariosPanel> | null) ?? null
}

const verified = computed(() => site.data.value?.verification_status === 'verified')
const scheduleEnabled = computed(() => schedule.data.value?.enabled === true)

// Путь показываем, когда загружено всё, из чего он считается. Ошибка любого запроса прячет его,
// чтобы не отправить человека на уже пройденный шаг.
const pathReady = computed(
  () =>
    Boolean(site.data.value && scenarios.data.value && finishedRuns.data.value) &&
    !schedule.loading.value &&
    !schedule.error.value &&
    schedule.data.value !== undefined,
)

// Порядок блоков считается один раз, когда всё загружено, и не меняется до перезагрузки страницы:
// иначе блоки прыгали бы под руками после каждого сохранения.
const order = ref<Block[] | null>(null)
const keepPath = ref(false)

function computeOrder(): Block[] {
  if (!verified.value) return ['verify', 'scenarios', 'run', 'schedule']
  if (!scenarioList.value.length) return ['scenarios', 'run', 'schedule', 'verify']
  if ((finishedRuns.data.value?.total ?? 0) === 0) return ['run', 'scenarios', 'schedule', 'verify']
  if (!scheduleEnabled.value) return ['schedule', 'run', 'scenarios', 'verify']
  return ['run', 'scenarios', 'schedule', 'verify']
}

const loaded = computed(
  () => Boolean(site.data.value) && !scenarios.loading.value && !finishedRuns.loading.value && !schedule.loading.value,
)
watch(
  loaded,
  (ready) => {
    if (!ready || order.value) return
    order.value = computeOrder()
    // Путь, который был нужен при открытии страницы, остаётся и когда все шаги закрыты.
    keepPath.value = pathReady.value
  },
  { immediate: true },
)

/** Прокручивает к блоку и переводит в него фокус, чтобы клавиатурный порядок не терялся. */
async function goTo(id: string): Promise<void> {
  await nextTick()
  const el = document.getElementById(id)
  if (!el) return
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  el.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' })
  const target = el.querySelector<HTMLElement>('button:not(:disabled), a[href], input, select, summary')
  target?.focus({ preventScroll: true })
}

// Переход по ссылке вида /sites/:id#run-now: после загрузки страницы прокручиваем к панели.
watch(
  () => site.data.value,
  async (loaded) => {
    if (!loaded || !route.hash) return
    await nextTick()
    document.getElementById(decodeURIComponent(route.hash.slice(1)))?.scrollIntoView()
  },
  { once: true },
)

const deleting = ref(false)
const deleteError = ref<unknown>(null)

function onVerified(updated: SiteOut): void {
  site.data.value = updated
}

function onScheduleSaved(saved: ScheduleOut): void {
  schedule.data.value = saved
}

async function removeSite(): Promise<void> {
  if (!site.data.value || !window.confirm(t('site.deleteConfirm', { name: site.data.value.name }))) return
  deleting.value = true
  deleteError.value = null
  try {
    await sitesApi.remove(siteId)
    if (currentSite.siteId === siteId) currentSite.forget()
    toasts.success(t('site.deleted'))
    await router.push('/sites')
  } catch (err) {
    deleteError.value = err
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="page">
    <ErrorMessage v-if="site.error.value" :error="site.error.value" retry @retry="site.reload()" />
    <Skeleton v-else-if="!site.data.value" :height="40" />
    <template v-else>
      <header class="page-header">
        <div>
          <div class="row">
            <h2 class="site-title">{{ site.data.value.name }}</h2>
            <StatusBadge kind="site" :status="site.data.value.verification_status" />
          </div>
          <p class="muted small mono">{{ site.data.value.url }}</p>
        </div>
        <div class="row">
          <RouterLink :to="`/sites/${siteId}/dashboard`" class="btn">
            <Icon name="dashboard" :size="14" />{{ t('nav.dashboard') }}
          </RouterLink>
          <RouterLink :to="`/sites/${siteId}/runs`" class="btn">
            <Icon name="runs" :size="14" />{{ t('nav.runs') }}
          </RouterLink>
        </div>
      </header>

      <FirstCheckPath
        v-if="pathReady"
        :site-id="siteId"
        :verified="verified"
        :scenarios="scenarioList"
        :finished-runs="finishedRuns.data.value?.total ?? 0"
        :schedule-enabled="scheduleEnabled"
        :keep-when-done="keepPath"
        @verify="goTo('verification')"
        @pick="scenariosPanel?.openTemplates()"
        @schedule="goTo('schedule')"
      />

      <div class="panel-grid site-grid">
        <Skeleton v-if="!order" :lines="4" class="span-12" />
        <template v-for="block in order ?? []" :key="block">
          <VerificationPanel v-if="block === 'verify'" class="span-12" :site="site.data.value" :hide-intro="pathReady && !verified" @verified="onVerified" />
          <ScenariosPanel
            v-else-if="block === 'scenarios'"
            :ref="setPanel"
            class="span-12"
            :site-id="siteId"
            :verified="verified"
            :scenarios="scenarioList"
            :loading="scenarios.loading.value && !scenarios.data.value"
            :load-error="scenarios.error.value"
            @reload="scenarios.reload(true)"
          />
          <Panel v-else-if="block === 'run' && !verified" id="run-now" class="span-12" :title="t('runNow.title')" :hint="t('hint.site.runNow')">
            <p class="muted small locked">{{ t('site.afterVerify') }}</p>
          </Panel>
          <Panel v-else-if="block === 'schedule' && !verified" id="schedule" class="span-12" :title="t('schedule.title')" :hint="t('hint.site.scheduleBlocked')">
            <p class="muted small locked">{{ t('site.afterVerify') }}</p>
          </Panel>
          <RunNowPanel v-else-if="block === 'run'" class="span-12" :site="site.data.value" :scenarios="scenarioList" @add-template="scenariosPanel?.openTemplates()" />
          <SchedulePanel
            v-else
            class="span-12"
            :site-id="siteId"
            :scenarios="scenarioList"
            @add-template="scenariosPanel?.openTemplates()"
            @saved="onScheduleSaved"
          />
        </template>

        <details class="dev span-12">
          <summary>{{ t('site.devTitle') }}</summary>
          <p class="small muted dev-text">{{ t('site.devText') }}</p>
          <TriggerTokenPanel :site-id="siteId" />
        </details>

        <Panel :title="t('site.dangerTitle')" :hint="t('hint.site.danger')" class="span-12">
          <div class="row-between">
            <p class="small muted">{{ t('site.deleteText') }}</p>
            <button type="button" class="btn btn-danger" :disabled="deleting" @click="removeSite">
              <Icon name="trash" :size="13" />{{ t('site.delete') }}
            </button>
          </div>
          <ErrorMessage v-if="deleteError" :error="deleteError" />
        </Panel>
      </div>
    </template>
  </div>
</template>

<style scoped>
/* Панели разной высоты не растягиваются до соседа: пустого места внутри нет. */
.site-grid > * {
  align-self: start;
}

.site-title {
  font-size: var(--fs-xl);
}

.locked {
  margin: 0;
}

.dev summary {
  cursor: pointer;
  font-weight: 600;
  padding: var(--space-2) 0;
  width: fit-content;
}

.dev-text {
  margin: 0 0 var(--space-2);
}
</style>
