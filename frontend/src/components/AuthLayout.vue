<script setup lang="ts">
// Обёртка страниц входа и регистрации: слева суть продукта, справа форма.
// Меньше 1008px остаётся только форма с названием над ней.

import { useI18n } from 'vue-i18n'
import LanguageSwitcher from './LanguageSwitcher.vue'
import ThemeSwitcher from './ThemeSwitcher.vue'

defineProps<{ title: string }>()
const { t } = useI18n()
</script>

<template>
  <div class="auth">
    <header class="auth-top">
      <span class="brand brand-top">
        <svg viewBox="0 0 32 32" width="22" height="22" aria-hidden="true">
          <path d="M5 22h5l3-10 4 14 3-9 2 5h5" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
        {{ t('app.name') }}
      </span>
      <div class="row switchers">
        <LanguageSwitcher />
        <ThemeSwitcher />
      </div>
    </header>
    <div class="auth-body">
      <aside class="hero">
        <span class="brand">
          <svg viewBox="0 0 32 32" width="26" height="26" aria-hidden="true">
            <path d="M5 22h5l3-10 4 14 3-9 2 5h5" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
          {{ t('app.name') }}
        </span>
        <p class="hero-tagline">{{ t('app.tagline') }}</p>
        <svg class="art" viewBox="0 0 448 224" aria-hidden="true" focusable="false">
          <!-- оси -->
          <path class="axis" d="M32 16V200H432" />
          <!-- потолок: пунктир выше последней выдержанной ступени -->
          <path class="ceiling" d="M32 99H432" />
          <text class="label" x="432" y="91" text-anchor="end">{{ t('auth.art.ceiling') }}</text>
          <!-- время отклика: ровно, затем резкий изгиб после потолка -->
          <path class="response" d="M32 189 L96 187 L160 186 L224 184 L296 182 L328 178 C352 170 370 112 389 42" />
          <text class="label" x="379" y="46" text-anchor="end">{{ t('auth.art.response') }}</text>
          <!-- нагрузка: ступени, рисуются один раз при загрузке -->
          <path class="load" d="M32 200 H80 V179 H133 V158 H186 V138 H238 V117 H291" />
          <text class="label" x="298" y="121">{{ t('auth.art.load') }}</text>
        </svg>
      </aside>
      <main class="auth-main">
        <section class="card">
          <h1>{{ title }}</h1>
          <slot />
        </section>
      </main>
    </div>
  </div>
</template>

<style scoped>
.auth {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.auth-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border-bottom: 1px solid var(--border);
  background: var(--bg-elevated);
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--fs-lg);
  font-weight: 600;
  color: var(--accent-text);
}

.auth-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.hero {
  display: none;
}

.auth-main {
  flex: 1;
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: var(--space-5) var(--space-3);
  min-width: 0;
}

.card {
  width: 100%;
  max-width: 400px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-panel);
  padding: var(--space-5);
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.card :deep(.input),
.card :deep(.select) {
  min-height: 36px;
}

.card :deep(.btn) {
  height: 36px;
}

@media (min-width: 1008px) {
  .auth-top {
    justify-content: flex-end;
    background: transparent;
    border-bottom: none;
  }

  .brand-top {
    display: none;
  }

  /* Один центрированный контейнер: две равные колонки, форма и рисунок по вертикали посередине. */
  .auth-body {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    gap: 64px;
    align-items: center;
    align-content: center;
    width: 100%;
    max-width: 960px;
    margin: 0 auto;
    padding: 0 0 var(--space-5);
  }

  .hero {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: var(--space-4);
    min-width: 0;
  }

  .hero-tagline {
    margin: 0;
    font-size: var(--fs-xl);
    font-weight: 600;
    line-height: 1.3;
    max-width: 26em;
  }

  .auth-main {
    align-items: center;
    justify-content: stretch;
    padding: 0;
  }

  .card {
    max-width: none;
  }
}

/* Рисунок построен только из токенов, поэтому работает в обеих темах.
   Колонка 448px равна ширине viewBox: подписи выводятся в натуральные 12px. */
.art {
  width: 100%;
  height: auto;
}

.art path {
  fill: none;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.axis {
  stroke: var(--border-strong);
  stroke-width: 1;
}

.art .ceiling {
  stroke: var(--text-muted);
  stroke-width: 1.5;
  stroke-dasharray: 6 5;
  stroke-linecap: butt;
}

.response {
  stroke: var(--text-muted);
  stroke-width: 2.5;
}

.load {
  stroke: var(--accent);
  stroke-width: 3;
  /* Длина линии нарисована вручную: после анимации и без неё видна вся лесенка. */
  stroke-dasharray: 345;
  stroke-dashoffset: 0;
  animation: draw 900ms ease-out;
}

.label {
  font-family: var(--font-sans);
  font-size: 12px;
  font-weight: 500;
  fill: var(--text-muted);
}


@keyframes draw {
  from {
    stroke-dashoffset: 345;
  }

  to {
    stroke-dashoffset: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .load {
    animation: none;
  }
}
</style>
