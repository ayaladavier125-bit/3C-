<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = withDefaults(
  defineProps<{
    value: number | null | undefined
    decimals?: number
    prefix?: string
    suffix?: string
    duration?: number
    fallback?: string
  }>(),
  {
    decimals: 0,
    prefix: '',
    suffix: '',
    duration: 680,
    fallback: '—',
  },
)

const displayVal = ref<number>(0)
let rafId: number | null = null

function animateTo(target: number) {
  if (rafId !== null) cancelAnimationFrame(rafId)
  const prefersReduced =
    typeof window !== 'undefined' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches

  if (prefersReduced || props.duration <= 0) {
    displayVal.value = target
    return
  }

  const startVal = displayVal.value
  const delta = target - startVal
  const startTime = performance.now()

  const tick = (now: number) => {
    const t = Math.min(1, (now - startTime) / props.duration)
    // cubic easeOut
    const eased = 1 - Math.pow(1 - t, 3)
    displayVal.value = startVal + delta * eased
    if (t < 1) {
      rafId = requestAnimationFrame(tick)
    } else {
      displayVal.value = target
      rafId = null
    }
  }
  rafId = requestAnimationFrame(tick)
}

onMounted(() => {
  if (props.value !== null && props.value !== undefined && !Number.isNaN(props.value)) {
    animateTo(props.value)
  }
})

watch(
  () => props.value,
  (val) => {
    if (val !== null && val !== undefined && !Number.isNaN(val)) {
      animateTo(val)
    }
  },
)

onBeforeUnmount(() => {
  if (rafId !== null) cancelAnimationFrame(rafId)
})

const formatted = computed(() => {
  if (props.value === null || props.value === undefined || Number.isNaN(props.value)) {
    return props.fallback
  }
  const num = displayVal.value.toLocaleString('en-US', {
    minimumFractionDigits: props.decimals,
    maximumFractionDigits: props.decimals,
  })
  return `${props.prefix}${num}${props.suffix}`
})
</script>

<template>
  <span class="tabular-nums">{{ formatted }}</span>
</template>
