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
import HintBadge from '@/components/HintBadge.vue'
import HelpHint from '@/components/HelpHint.vue'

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
  { key: 'name', label: t('sites.columns.site'), hint: t('hint.sites.columnSite') },
  { key: 'status', label: t('sites.columns.status'), hint: t('hint.sites.columnStatus') },
  { key: 'p95', label: t('sites.columns.p95'), hint: t('hint.sites.columnP95'), numeric: true },
  { key: 'errors', label: t('sites.columns.errorRate'), hint: t('hint.sites.columnErrors'), numeric: true },
  { key: 'slo', label: t('sites.columns.slo'), hint: t('hint.sites.columnSlo'), numeric: true },
  { key: 'lastRun', label: t('sites.columns.lastRun'), hint: t('hint.sites.columnLastRun') },
  { key: 'actions', label: t('common.actions'), hint: t('hint.sites.columnActions') },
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
    <Panel v-else-if="!rows.length" :title="t('sites.welcomeTitle')" :hint="t('hint.sites.welcome')">
      <div class="welcome stack">
        <p class="lead">{{ t('sites.welcomeText') }}</p>
        <AddSiteForm />
      </div>
    </Panel>
    <template v-else>
      <Panel :title="t('sites.addTitle')" :hint="t('hint.sites.add')">
        <AddSiteForm />
      </Panel>

      <Panel :title="t('sites.listTitle')" :hint="t('hint.sites.list')" flush>
        <template #actions>
          <button type="button" class="btn btn-sm" :disabled="sites.loading.value" @click="sites.reload()">
            {{ t('common.refresh') }}
          </button>
        </template>
        <ul class="site-cards">
          <li v-for="row in rows" :key="row.id" class="site-card">
            <RouterLink :to="`/sites/${row.id}/dashboard`" class="site-name">{{ row.name }}</RouterLink>
            <p class="card-address small muted">{{ row.url }}</p>
            <StatusBadge kind="site" :status="row.verification_status" />
            <dl class="card-metrics">
              <dt>{{ t('sites.columns.p95') }} <HelpHint compact :term="t('sites.columns.p95')" :text="t('hint.sites.columnP95')" /></dt>
              <dd><Skeleton v-if="summaryOf(row) === undefined" :height="12" /><span v-else>{{ fmt.ms(summaryOf(row)?.last_run?.metrics?.latency_p95_ms) }}</span></dd>
              <dt>{{ t('sites.columns.errorRate') }} <HelpHint compact :term="t('sites.columns.errorRate')" :text="t('hint.sites.columnErrors')" /></dt>
              <dd><Skeleton v-if="summaryOf(row) === undefined" :height="12" /><span v-else>{{ fmt.percent(summaryOf(row)?.last_run?.metrics?.error_rate) }}</span></dd>
              <dt>{{ t('sites.columns.slo') }} <HelpHint compact :term="t('sites.columns.slo')" :text="t('hint.sites.columnSlo')" /></dt>
              <dd><Skeleton v-if="summaryOf(row) === undefined" :height="12" /><span v-else>{{ fmt.percentValue(summaryOf(row)?.slo_met_pct) }}</span></dd>
            </dl>
            <RouterLink :to="`/sites/${row.id}/dashboard`" class="btn">{{ t('nav.dashboard') }}</RouterLink>
            <RouterLink :to="`/sites/${row.id}`" class="btn">{{ t('nav.siteSettings') }}</RouterLink>
          </li>
        </ul>
        <DataTable
          class="sites-table"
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
              <HintBadge
                v-if="summaryOf(row)?.regression?.detected"
                class="regress"
                tone="error"
                :label="t('sites.regression')"
                :hint="t('hint.mark.regression')"
              />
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
.site-cards { display: none; }
@media (max-width: 639px) {
  .sites-table { display: none; }
  .site-cards { display: grid; list-style: none; margin: 0; padding: 0; }
  .site-card { display: grid; min-width: 0; gap: var(--space-2); padding: var(--space-3); }
  .site-card + .site-card { border-top: 1px solid var(--border); }
  .site-card .site-name, .card-address { overflow-wrap: anywhere; min-width: 0; margin: 0; }
  .site-card .btn { width: 100%; min-height: 44px; }
  .card-metrics { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: var(--space-2); margin: var(--space-2) 0; }
  .card-metrics dt { font-size: var(--fs-sm); }
  .card-metrics dd { margin: 0; font-variant-numeric: tabular-nums; align-self: center; }
}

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
