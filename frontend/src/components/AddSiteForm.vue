<script setup lang="ts">
// Форма добавления сайта: проверка адреса словами, фокус на неверном поле, переход на страницу сайта.

import { computed, nextTick, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { sitesApi } from '@/api/endpoints'
import ErrorMessage from '@/components/ErrorMessage.vue'
import { useErrorText } from '@/composables/useErrorText'
import { useToastStore } from '@/stores/toasts'
import LabelWithHint from '@/components/LabelWithHint.vue'

const { t } = useI18n()
const router = useRouter()
const toasts = useToastStore()
const { fieldErrors } = useErrorText()

const urlInput = ref<HTMLInputElement | null>(null)
const form = reactive({ url: '', name: '' })
const creating = ref(false)
const createError = ref<unknown>(null)
const localError = ref<string | null>(null)
const serverFields = computed(() => fieldErrors(createError.value))
const urlError = computed(() => localError.value ?? serverFields.value.url?.text ?? null)

/** Текст ошибки адреса или null, если адрес подходит. */
function validateUrl(value: string): string | null {
  const text = value.trim()
  if (!text) return t('sites.errors.urlEmpty')
  if (!/^https?:\/\//i.test(text)) return t('sites.errors.urlScheme')
  try {
    const host = new URL(text).hostname
    if (!host.includes('.') && host !== 'localhost') return t('sites.errors.urlHost')
  } catch {
    return t('sites.errors.urlHost')
  }
  return null
}

function focusUrl(): void {
  urlInput.value?.focus()
}
defineExpose({ focusUrl })

async function addSite(): Promise<void> {
  createError.value = null
  localError.value = validateUrl(form.url)
  if (localError.value) {
    await nextTick()
    focusUrl()
    return
  }
  creating.value = true
  try {
    const site = await sitesApi.create(form.url.trim(), form.name.trim() || undefined)
    toasts.success(t('sites.added'))
    form.url = ''
    form.name = ''
    // Сразу ведём на страницу сайта: там видно, что делать дальше.
    await router.push(`/sites/${site.id}`)
  } catch (err) {
    createError.value = err
    await nextTick()
    if (serverFields.value.url) focusUrl()
  } finally {
    creating.value = false
  }
}
</script>

<template>
  <form class="add-form" novalidate @submit.prevent="addSite">
    <div class="field url">
      <LabelWithHint for="add-site-url" :label="t('sites.url')" :hint="t('hint.sites.url')" />
      <input
        id="add-site-url"
        ref="urlInput"
        v-model="form.url"
        name="url"
        class="input"
        type="url"
        required
        inputmode="url"
        autocomplete="url"
        :placeholder="t('sites.urlPlaceholder')"
        :aria-invalid="Boolean(urlError)"
        aria-describedby="add-site-url-msg"
      />
      <span id="add-site-url-msg" class="msg">
        <span v-if="urlError" class="field-error">{{ urlError }}</span>
      </span>
    </div>
    <div class="field">
      <LabelWithHint for="add-site-name" :label="t('sites.name')" :hint="t('hint.sites.name')" />
      <input id="add-site-name" v-model="form.name" name="form_name" class="input" type="text" maxlength="100" :placeholder="t('sites.namePlaceholder')" />
      <span class="msg" />
    </div>
    <button type="submit" class="btn btn-primary submit" :disabled="creating">
      {{ creating ? t('common.saving') : t('sites.add') }}
    </button>
  </form>
  <ErrorMessage v-if="createError && !serverFields.url" :error="createError" class="mt" />
  <p class="field-hint mt">
    {{ t('sites.addHint') }}
  </p>
</template>

<style scoped>
.add-form {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 1fr) auto;
  gap: var(--space-2);
  align-items: start;
}

.submit {
  margin-top: 20px;
}

.msg {
  min-height: 0;
}

@media (max-width: 720px) {
  .add-form {
    grid-template-columns: 1fr;
  }

  .submit {
    margin-top: 0;
    justify-self: start;
  }
}

.mt {
  margin-top: var(--space-2);
}
</style>
