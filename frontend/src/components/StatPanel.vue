<script setup lang="ts">
// Stat-панель: значение (цветное только при предупреждении), подпись и мини-график по запускам.

import { computed } from 'vue'
import HelpHint from './HelpHint.vue'
import Skeleton from './Skeleton.vue'

export type StatLevel = 'ok' | 'warn' | 'bad' | 'neutral'

const props = withDefaults(
  defineProps<{
    title: string
    value: string
    level?: StatLevel
    hint?: string
    loading?: boolean
    levelText?: string
    series?: number[]
    /** Пояснение термина; с ним рядом с заголовком появляется кнопка «?». */
    help?: string
  }>(),
  { level: 'neutral', hint: undefined, loading: false, levelText: undefined, series: undefined, help: undefined },
)

const SPARK_W = 100
const SPARK_H = 28
const PAD = 3
const MIN_SPARK_POINTS = 3

const alert = computed(() => props.level === 'warn' || props.level === 'bad')

// Точки мини-графика в координатах viewBox; меньше трёх точек не показывают тренд, поэтому график скрыт.
const spark = computed(() => {
  const values = (props.series ?? []).filter((v) => Number.isFinite(v))
  if (values.length < MIN_SPARK_POINTS) return null
  const min = Math.min(...values)
  const max = Math.max(...values)
  const span = max - min || 1
  const step = (SPARK_W - PAD * 2) / (values.length - 1)
  const pts = values.map((v, i) => ({
    x: PAD + i * step,
    y: max === min ? SPARK_H / 2 : SPARK_H - PAD - ((v - min) / span) * (SPARK_H - PAD * 2),
  }))
  const last = pts[pts.length - 1] ?? { x: SPARK_W, y: SPARK_H / 2 }
  return { line: pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' '), last }
})
</script>

<template>
  <section class="stat" :class="`level-${level}`" :aria-label="title">
    <div class="stat-head">
      <p class="stat-title">
        <span v-if="alert" class="dot" aria-hidden="true" />
        {{ title }}
      </p>
      <HelpHint v-if="help" :term="title" :text="help" />
    </div>
    <Skeleton v-if="loading" :height="30" :width="'60%'" />
    <p v-else class="stat-value num">
      {{ value }}
    </p>
    <p class="stat-hint">
      <slot name="hint">{{ hint }}</slot>
      <span v-if="alert && levelText" class="stat-level"> {{ levelText }}</span>
    </p>
    <div v-if="spark && !loading" class="spark" aria-hidden="true">
      <div class="spark-box">
        <svg :viewBox="`0 0 ${SPARK_W} ${SPARK_H}`" preserveAspectRatio="none">
          <polyline :points="spark.line" fill="none" class="spark-line" vector-effect="non-scaling-stroke" />
        </svg>
        <span
          class="spark-dot"
          :style="{ left: `${(spark.last.x / SPARK_W) * 100}%`, top: `${(spark.last.y / SPARK_H) * 100}%` }"
        />
      </div>
    </div>
  </section>
</template>

<style scoped>
.stat {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-panel);
  padding: var(--space-3) var(--space-4);
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.stat-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-1);
  min-width: 0;
  min-height: 24px;
}

.stat-title {
  margin: 0;
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--fs-sm);
  font-weight: 500;
  color: var(--text-muted);
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}

.stat-value {
  margin: 0;
  font-size: var(--fs-stat);
  font-weight: 600;
  line-height: 1.15;
  color: var(--text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.stat-hint {
  margin: 0;
  font-size: var(--fs-sm);
  color: var(--text-muted);
  min-height: 1.4em;
}

.stat-level {
  font-weight: 500;
  color: var(--text);
}

/* Мини-график: линия по запускам, последняя точка — цветом уровня. */
.spark {
  margin-top: auto;
  padding-top: var(--space-2);
}

.spark-box {
  position: relative;
  height: 28px;
}

.spark svg {
  display: block;
  width: 100%;
  height: 100%;
  overflow: visible;
}

.spark-line {
  stroke: var(--border-strong);
  stroke-width: 1.5;
}

.spark-dot {
  position: absolute;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--text-muted);
  transform: translate(-50%, -50%);
}

.level-ok .spark-dot {
  background: var(--threshold-ok);
}

.level-warn .stat-value {
  color: var(--threshold-warn);
}

.level-warn .dot,
.level-warn .spark-dot {
  background: var(--threshold-warn);
}

.level-bad .stat-value {
  color: var(--threshold-bad);
}

.level-bad .dot,
.level-bad .spark-dot {
  background: var(--threshold-bad);
}
</style>
