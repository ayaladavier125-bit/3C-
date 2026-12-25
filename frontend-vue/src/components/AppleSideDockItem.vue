<script setup lang="ts">
import { type Component, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  type MotionValue,
  useReducedMotion,
  useSpring,
  useTransform,
} from 'motion-v'

const SIZE = 42
const MAGNIFIED = 60
const DISTANCE = 120

const props = defineProps<{
  label: string
  icon: Component
  mouseY: MotionValue<number>
  active: boolean
  badge?: number
  accentVariant?: 'blue' | 'ai'
}>()

const emit = defineEmits<{
  (e: 'select'): void
}>()

const wrapRef = ref<HTMLElement | null>(null)
const reduce = useReducedMotion()

const distance = useTransform(props.mouseY, (value: number) => {
  const bounds = wrapRef.value?.getBoundingClientRect() ?? { y: 0, height: 0 }
  return value - bounds.y - bounds.height / 2
})

const target = useTransform(distance, [-DISTANCE, 0, DISTANCE], [
  SIZE,
  reduce.value ? SIZE : MAGNIFIED,
  SIZE,
])

const springSize = useSpring(target, { mass: 0.1, stiffness: 160, damping: 12 })
const pixelSize = ref<number>(SIZE)

let stopSync: (() => void) | null = null

onMounted(() => {
  stopSync = springSize.on('change', (latest: number) => {
    pixelSize.value = latest
  })
})

onBeforeUnmount(() => {
  stopSync?.()
})
</script>

<template>
  <div ref="wrapRef" class="group relative flex items-center">
    <button
      type="button"
      :style="{ width: `${pixelSize}px`, height: `${pixelSize}px` }"
      :aria-label="label"
      :aria-current="active ? 'page' : undefined"
      @click="emit('select')"
      class="relative flex cursor-pointer items-center justify-center rounded-[14px] outline-none transition-colors duration-200 focus-visible:ring-2 focus-visible:ring-[#0071E3]/45 will-change-[width,height]"
      :class="
        active
          ? accentVariant === 'ai'
            ? 'bg-gradient-to-b from-[#0A84FF] to-[#0071E3] text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.4),0_8px_18px_-4px_rgba(0,113,227,0.52)]'
            : 'bg-[#0071E3] text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.38),0_8px_18px_-4px_rgba(0,113,227,0.48)]'
          : 'bg-slate-900/[0.045] text-slate-600 hover:bg-white/90 hover:text-slate-950 hover:shadow-[0_4px_12px_rgba(15,23,42,0.08)]'
      "
    >
      <component :is="icon" class="size-[48%] stroke-[1.9]" />

      <!-- 活跃告警极简红点 -->
      <span
        v-if="badge && badge > 0"
        class="absolute -top-1 -right-1 min-w-[17px] h-[17px] px-1 rounded-full bg-[#E5484D] text-white text-[10px] font-semibold leading-none flex items-center justify-center ring-2 ring-white/90 shadow-xs"
      >
        {{ badge }}
      </span>
    </button>

    <!-- 右侧精致深石墨黑悬浮 Tooltip -->
    <span
      class="pointer-events-none absolute left-full ml-3.5 rounded-lg bg-[#0F172A]/92 px-2.5 py-1.5 text-[12px] font-medium tracking-tight text-white whitespace-nowrap shadow-[0_10px_24px_-6px_rgba(15,23,42,0.32)] backdrop-blur-md opacity-0 -translate-x-1 transition-all duration-150 group-hover:opacity-100 group-hover:translate-x-0 group-focus-within:opacity-100 group-focus-within:translate-x-0 z-50"
    >
      {{ label }}
    </span>
  </div>
</template>
