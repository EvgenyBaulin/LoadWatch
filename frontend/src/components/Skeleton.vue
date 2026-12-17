<script setup lang="ts">
// Скелетон загрузки фиксированного размера (без сдвига макета).

withDefaults(defineProps<{ height?: number; width?: string; lines?: number }>(), {
  height: 14,
  width: '100%',
  lines: 1,
})
</script>

<template>
  <div class="skeleton-group" aria-hidden="true">
    <span
      v-for="i in lines"
      :key="i"
      class="skeleton"
      :style="{ height: `${height}px`, width: i === lines && lines > 1 ? '70%' : width }"
    />
  </div>
</template>

<style scoped>
.skeleton-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.skeleton {
  display: block;
  border-radius: var(--radius-sm);
  background: var(--skeleton-from);
  animation: pulse 1.6s ease-in-out infinite;
}

@keyframes pulse {
  50% {
    background: var(--skeleton-to);
  }
}
</style>
