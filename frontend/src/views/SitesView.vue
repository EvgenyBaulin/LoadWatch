<script setup lang="ts">
// Список сайтов: подтверждение, мини-индикаторы последнего запуска, добавление сайта.
// Пока сайтов нет, вместо таблицы — приветствие и одно поле с адресом.

import { computed, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'
import { sitesApi } from '@/api/endpoints'
import type { SiteOut, SiteSummaryOut } from '@/api/types'
import AddSiteForm from '@/components/AddSiteForm.vue'
import DataTable, { type Column } from '@/components/DataTable.vue'
import ErrorMessage from '@/components/ErrorMessage.vue'
import Panel from '@/components/Panel.vue'
import Skeleton from '@/components/Skeleton.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { useFormat } from '@/composables/useFormat'
import { useResource } from '@/composables/useResource'

const { t } = useI18n()
const fmt = useFormat()
// Сводки грузятся отдельно для каждого сайта; ошибки сводки не ломают список.
const summaries = shallowRef<Record<string, SiteSummaryOut | null>>({})

const sites = useResource(async () => {
  const page = await sitesApi.list()
  void loadSummaries(page.items)
  return page
})

async function loadSummaries(items: SiteOut[]): Promise<void> {
  const entries = await Promise.all(
    items.map(async (site) => {
      try {
        return [site.id, await sitesApi.summary(site.id)] as const
      } catch {
        return [site.id, null] as const
      }
    }),
  )
  summaries.value = Object.fromEntries(entries)
}

const columns = computed<Column[]>(() => [
  { key: 'name', label: t('sites.columns.site') },
  { key: 'status', label: t('sites.columns.status') },
  { key: 'p95', label: t('sites.columns.p95'), numeric: true },
  { key: 'errors', label: t('sites.columns.errorRate'), numeric: true },
  { key: 'slo', label: t('sites.columns.slo'), numeric: true },
  { key: 'lastRun', label: t('sites.columns.lastRun') },
  { key: 'actions', label: t('common.actions') },
])

const rows = computed(() => sites.data.value?.items ?? [])

function summaryOf(site: SiteOut): SiteSummaryOut | null | undefined {
  return summaries.value[site.id]
}
</script>

<template>
  <div class="page">
    <ErrorMessage v-if="sites.error.value" :error="sites.error.value" retry @retry="sites.reload()" />
    <Skeleton v-else-if="!sites.data.value" :height="120" />
    <Panel v-else-if="!rows.length" :title="t('sites.welcomeTitle')">
      <div class="welcome stack">
        <p class="lead">{{ t('sites.welcomeText') }}</p>
        <AddSiteForm />
      </div>
    </Panel>
    <template v-else>
      <Panel :title="t('sites.addTitle')">
        <AddSiteForm />
      </Panel>

      <Panel :title="t('sites.listTitle')" flush>
        <template #actions>
          <button type="button" class="btn btn-sm" :disabled="sites.loading.value" @click="sites.reload()">
            {{ t('common.refresh') }}
          </button>
        </template>
        <DataTable
          :columns="columns"
          :rows="rows"
          :row-key="(row) => row.id"
          :loading="sites.loading.value"
          :caption="t('sites.listTitle')"
        >
          <template #cell-name="{ row }">
            <RouterLink :to="`/sites/${row.id}/dashboard`" class="site-name">{{ row.name }}</RouterLink>
            <div class="muted small url-text">{{ row.url }}</div>
          </template>
          <template #cell-status="{ row }">
            <StatusBadge kind="site" :status="row.verification_status" />
          </template>
          <template #cell-p95="{ row }">
            <Skeleton v-if="summaryOf(row) === undefined" :height="12" />
            <span v-else>{{ fmt.ms(summaryOf(row)?.last_run?.metrics?.latency_p95_ms) }}</span>
          </template>
          <template #cell-errors="{ row }">
            <Skeleton v-if="summaryOf(row) === undefined" :height="12" />
            <span
              v-else
              :class="{ 'text-error': (summaryOf(row)?.last_run?.metrics?.error_rate ?? 0) > 0.01 }"
            >{{ fmt.percent(summaryOf(row)?.last_run?.metrics?.error_rate) }}</span>
          </template>
          <template #cell-slo="{ row }">
            <Skeleton v-if="summaryOf(row) === undefined" :height="12" />
            <span v-else>{{ fmt.percentValue(summaryOf(row)?.slo_met_pct) }}</span>
          </template>
          <template #cell-lastRun="{ row }">
            <Skeleton v-if="summaryOf(row) === undefined" :height="12" />
            <template v-else-if="summaryOf(row)?.last_run">
              <RouterLink :to="`/runs/${summaryOf(row)?.last_run?.id}`" class="nowrap">
                {{ fmt.relative(summaryOf(row)?.last_run?.finished_at) }}
              </RouterLink>
              <span v-if="summaryOf(row)?.regression?.detected" class="badge badge-error regress">
                {{ t('sites.regression') }}
              </span>
            </template>
            <span v-else class="muted">{{ t('sites.noRuns') }}</span>
          </template>
          <template #cell-actions="{ row }">
            <div class="row">
              <RouterLink :to="`/sites/${row.id}/dashboard`" class="btn btn-sm">{{ t('nav.dashboard') }}</RouterLink>
              <RouterLink :to="`/sites/${row.id}`" class="btn btn-sm">{{ t('nav.siteSettings') }}</RouterLink>
            </div>
          </template>
        </DataTable>
      </Panel>
    </template>
  </div>
</template>

<style scoped>
.lead {
  margin: 0;
  max-width: 62ch;
  font-size: var(--fs-base);
}

.welcome {
  max-width: 880px;
}

.site-name {
  font-weight: 600;
}

.url-text {
  max-width: 320px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.regress {
  margin-left: var(--space-1);
}
</style>
