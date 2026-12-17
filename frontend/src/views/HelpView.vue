<script setup lang="ts">
// Справка для новичка: что делает сервис, пять шагов, выбор нагрузки, словарь, формы нагрузки, ограничения.

import { useI18n } from 'vue-i18n'
import { PROFILE_TYPE_KEYS } from '@/i18n/labels'
import type { LoadProfileType } from '@/api/types'

const { t } = useI18n()

const STEPS = ['add', 'verify', 'pick', 'run', 'schedule'] as const
const GLOSSARY = ['rps', 'p50', 'p95', 'p99', 'errorRate', 'apdex', 'slo', 'ceiling', 'regression', 'ttfb', 'timings', 'saturated'] as const
const SHAPES: LoadProfileType[] = ['constant', 'ramp_up', 'step']
const TEMPLATE_IDS = ['quick_check', 'normal_day', 'gradual_growth', 'find_ceiling', 'login_flow', 'api_health'] as const
const LIMITS = ['unverified', 'internal', 'limits', 'cooldown'] as const
// Разделы страницы для списка ссылок: id якоря и ключ заголовка.
const SECTIONS = [
  { id: 'help-what', key: 'help.page.what.title' },
  { id: 'help-steps', key: 'help.page.steps.title' },
  { id: 'help-load', key: 'help.page.load.title' },
  { id: 'help-read', key: 'help.page.read.title' },
  { id: 'help-shapes', key: 'help.page.shapes.title' },
  { id: 'help-limits', key: 'help.page.limits.title' },
] as const
</script>

<template>
  <div class="page page-form help-layout">
    <nav class="toc" :aria-label="t('help.page.toc')">
      <p class="toc-title">{{ t('help.page.toc') }}</p>
      <ul>
        <li v-for="section in SECTIONS" :key="section.id">
          <a :href="`#${section.id}`">{{ t(section.key) }}</a>
        </li>
      </ul>
    </nav>
    <article class="help">
      <header>
        <h2 class="help-title">{{ t('help.page.title') }}</h2>
      </header>

      <section aria-labelledby="help-what">
        <h3 id="help-what">{{ t('help.page.what.title') }}</h3>
        <p>{{ t('help.page.what.text1') }}</p>
        <p>{{ t('help.page.what.text2') }}</p>
        <p>{{ t('help.page.what.text3') }}</p>
      </section>

      <section aria-labelledby="help-steps">
        <h3 id="help-steps">{{ t('help.page.steps.title') }}</h3>
        <ol class="steps">
          <li v-for="step in STEPS" :key="step">
            <h4>{{ t(`help.page.steps.${step}.title`) }}</h4>
            <p>{{ t(`help.page.steps.${step}.text`) }}</p>
          </li>
        </ol>
      </section>

      <section aria-labelledby="help-load">
        <h3 id="help-load">{{ t('help.page.load.title') }}</h3>
        <p>{{ t('help.page.load.start') }}</p>
        <h4>{{ t('help.page.load.estimateTitle') }}</h4>
        <p>{{ t('help.page.load.estimate') }}</p>
        <p class="callout callout-info">{{ t('help.page.load.example') }}</p>
        <ul>
          <li>{{ t('help.page.load.never') }}</li>
          <li>{{ t('help.page.load.quiet') }}</li>
          <li>{{ t('help.page.load.real') }}</li>
        </ul>
        <h4>{{ t('help.page.load.templatesTitle') }}</h4>
        <dl class="terms">
          <template v-for="id in TEMPLATE_IDS" :key="id">
            <dt>{{ t(`templates.${id}.name`) }}</dt>
            <dd>{{ t(`templates.${id}.description`) }}</dd>
          </template>
        </dl>
      </section>

      <section aria-labelledby="help-read">
        <h3 id="help-read">{{ t('help.page.read.title') }}</h3>
        <dl class="terms">
          <template v-for="term in GLOSSARY" :key="term">
            <dt>{{ t(`help.glossary.${term}.name`) }}</dt>
            <dd>{{ t(`help.glossary.${term}.text`) }}</dd>
          </template>
        </dl>
      </section>

      <section aria-labelledby="help-shapes">
        <h3 id="help-shapes">{{ t('help.page.shapes.title') }}</h3>
        <dl class="terms">
          <template v-for="shape in SHAPES" :key="shape">
            <dt>{{ t(PROFILE_TYPE_KEYS[shape]) }}</dt>
            <dd>
              {{ t(`help.shapes.${shape}.text`) }}
              <span class="muted">{{ t('help.page.shapes.when') }} {{ t(`help.shapes.${shape}.when`) }}</span>
            </dd>
          </template>
        </dl>
      </section>

      <section aria-labelledby="help-limits">
        <h3 id="help-limits">{{ t('help.page.limits.title') }}</h3>
        <ul>
          <li v-for="item in LIMITS" :key="item">{{ t(`help.page.limits.${item}`) }}</li>
        </ul>
      </section>

      <footer class="row">
        <span>{{ t('help.page.next.text') }}</span>
        <RouterLink to="/sites" class="btn btn-primary">{{ t('help.page.next.sites') }}</RouterLink>
      </footer>
    </article>
  </div>
</template>

<style scoped>
.help {
  display: flex;
  flex-direction: column;
  gap: var(--space-5);
  min-width: 0;
  line-height: 1.55;
}

.help p,
.help li,
.help dd {
  max-width: 72ch;
}

/* Список разделов: над текстом на узком экране, липкой второй колонкой от 1100px. */
.help-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-items: start;
}

.toc-title {
  margin: 0 0 var(--space-1);
  font-weight: 600;
}

.toc ul {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1) var(--space-3);
}

@media (min-width: 1100px) {
  .help-layout {
    grid-template-columns: minmax(0, 1fr) 220px;
    gap: var(--space-5);
  }

  .toc {
    grid-column: 2;
    grid-row: 1;
    position: sticky;
    top: calc(var(--topbar-height) + var(--space-4));
  }

  .toc ul {
    flex-direction: column;
    gap: var(--space-2);
  }
}

.help-title {
  font-size: var(--fs-xl);
}

.help section {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.help h3 {
  font-size: var(--fs-lg);
  font-weight: 600;
  margin: 0;
}

.help h4 {
  font-size: var(--fs-base);
  font-weight: 600;
  margin: var(--space-2) 0 0;
}

.help p,
.help ul {
  margin: 0;
}

.help ul {
  padding-left: var(--space-4);
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.steps {
  margin: 0;
  padding-left: var(--space-5);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.steps h4 {
  margin: 0 0 var(--space-1);
}

.terms {
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
}

.terms dt {
  font-weight: 600;
  margin-top: var(--space-2);
}

.terms dd {
  margin: 0;
  overflow-wrap: anywhere;
}
</style>
