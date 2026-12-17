<script setup lang="ts">
// Подтверждение владения сайтом: TXT-запись DNS.

import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { sitesApi } from '@/api/endpoints'
import type { SiteOut, VerificationMethod } from '@/api/types'
import CopyButton from '@/components/CopyButton.vue'
import ErrorMessage from '@/components/ErrorMessage.vue'
import Panel from '@/components/Panel.vue'
import Skeleton from '@/components/Skeleton.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { useFormat } from '@/composables/useFormat'
import { useResource } from '@/composables/useResource'
import { useToastStore } from '@/stores/toasts'

const props = defineProps<{ site: SiteOut }>()
const emit = defineEmits<{ verified: [site: SiteOut] }>()

const { t } = useI18n()
const fmt = useFormat()
const toasts = useToastStore()

const info = useResource(() => sitesApi.verification(props.site.id))
const busy = ref<VerificationMethod | null>(null)
const error = ref<unknown>(null)

async function verify(method: VerificationMethod): Promise<void> {
  busy.value = method
  error.value = null
  try {
    const site = await sitesApi.verify(props.site.id, method)
    toasts.success(t('verification.success'))
    emit('verified', site)
    await info.reload(true)
  } catch (err) {
    error.value = err
  } finally {
    busy.value = null
  }
}
</script>

<template>
  <Panel id="verification" :title="t('verification.title')">
    <template #actions>
      <StatusBadge kind="site" :status="site.verification_status" />
    </template>
    <Skeleton v-if="info.loading.value && !info.data.value" :lines="4" />
    <ErrorMessage v-else-if="info.error.value" :error="info.error.value" retry @retry="info.reload()" />
    <div v-else-if="info.data.value" class="stack">
      <p v-if="site.verification_status === 'verified'" class="small">
        {{
          site.verification_method
            ? t('verification.verifiedVia', {
              method: t('verification.dns'),
              date: fmt.dateTime(info.data.value.last_verified_at),
            })
            : t('verification.verifiedLocally', {
              date: fmt.dateTime(info.data.value.last_verified_at),
            })
        }}
        {{ t('verification.reverify', { n: info.data.value.reverify_days }, info.data.value.reverify_days) }}
      </p>
      <p v-else class="small">{{ t('verification.intro') }}</p>
      <div class="methods">
        <section v-for="item in info.data.value.instructions" :key="item.method" class="method">
          <h3>{{ t('verification.dnsTitle') }}</h3>
          <p class="small muted">{{ t('verification.dnsText') }}</p>
          <dl class="dl">
            <dt>{{ t('verification.recordName') }}</dt>
            <dd class="row"><code>{{ item.record_name }}</code><CopyButton :text="item.record_name" /></dd>
            <dt>{{ t('verification.recordType') }}</dt>
            <dd><code>TXT</code></dd>
            <dt>{{ t('verification.recordValue') }}</dt>
            <dd class="row"><code>{{ item.record_value }}</code><CopyButton :text="item.record_value" /></dd>
          </dl>
          <p class="small muted">{{ t('verification.propagationHint') }}</p>
          <button
            type="button"
            class="btn"
            :class="{ 'btn-primary': site.verification_status !== 'verified' }"
            :disabled="busy !== null"
            @click="verify(item.method)"
          >
            {{ busy === item.method ? t('verification.checking') : t('verification.verifyDns') }}
          </button>
        </section>
      </div>
      <ErrorMessage v-if="error" :error="error" />
    </div>
  </Panel>
</template>

<style scoped>
.methods {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(280px, 100%), 1fr));
  gap: var(--space-3);
}

.method {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-3);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--surface-2);
  align-items: flex-start;
}

.method .dl {
  width: 100%;
}

.method .row {
  min-width: 0;
  flex-wrap: wrap;
}

.method code {
  min-width: 0;
  overflow-wrap: anywhere;
}
</style>
