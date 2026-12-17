<script setup lang="ts">
// DNS-запись для подтверждения: тип, что вписать в поле «Имя», значение. Каждое поле копируется.

import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import CopyButton from '@/components/CopyButton.vue'
import HelpHint from '@/components/HelpHint.vue'
import { dnsNameHint } from '@/utils/dnsRecord'

const props = defineProps<{ recordName: string; recordValue: string }>()
const { t } = useI18n()

const hint = computed(() => dnsNameHint(props.recordName))
</script>

<template>
  <dl class="record">
    <dt>
      {{ t('verification.fieldType') }}
      <HelpHint :term="t('verification.fieldType')" :text="t('hint.site.verificationType')" />
    </dt>
    <dd><code>TXT</code></dd>

    <dt>
      {{ t('verification.fieldName') }}
      <HelpHint :term="t('verification.fieldName')" :text="t('hint.site.verificationName')" />
    </dt>
    <dd class="stack-sm">
      <span v-if="hint.kind === 'root'" class="row">
        <code>@</code> <span class="muted small">{{ t('verification.nameRoot') }}</span>
        <CopyButton text="@" :label="t('verification.copyName')" />
      </span>
      <span v-else-if="hint.kind === 'sub'" class="row">
        <code>{{ hint.label }}</code>
        <CopyButton :text="hint.label" :label="t('verification.copyName')" />
      </span>
      <span v-if="hint.kind !== 'full'" class="muted small">{{ t('verification.shortNameNote') }}</span>
      <span class="row">
        <span class="small" :class="{ muted: hint.kind !== 'full' }">{{ hint.kind === 'full' ? t('verification.fullNameOnly') : t('verification.fullName') }}</span>
        <HelpHint compact :term="hint.kind === 'full' ? t('verification.fullNameOnly') : t('verification.fullName')" :text="t('hint.site.verificationFullName')" />
        <code>{{ recordName }}</code>
        <CopyButton :text="recordName" :label="t('verification.copyFullName')" />
      </span>
    </dd>

    <dt>
      {{ t('verification.fieldValue') }}
      <HelpHint :term="t('verification.fieldValue')" :text="t('hint.site.verificationValue')" />
    </dt>
    <dd class="row">
      <code>{{ recordValue }}</code>
      <CopyButton :text="recordValue" :label="t('verification.copyValue')" />
    </dd>
  </dl>
</template>

<style scoped>
.record {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: var(--space-2) var(--space-3);
  margin: 0;
  align-items: start;
}

.record dt {
  font-weight: 500;
  display: flex;
  align-items: center;
  gap: var(--space-1);
  min-height: 28px;
}

.record dd {
  margin: 0;
  min-width: 0;
  display: flex;
  gap: var(--space-1);
  align-items: center;
  flex-wrap: wrap;
  min-height: 28px;
}

.record dd.stack-sm {
  align-items: flex-start;
}

.record .row {
  min-width: 0;
}

.record code {
  min-width: 0;
  overflow-wrap: anywhere;
}

@media (max-width: 480px) {
  .record {
    grid-template-columns: 1fr;
    gap: var(--space-1);
  }

  .record dd {
    margin-bottom: var(--space-2);
  }
}
</style>
