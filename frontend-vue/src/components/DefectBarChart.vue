<script setup lang="ts">
import { computed } from 'vue'
import { shortDefectLabel } from '@/utils/format'
import type { DefectBreakdownItem } from '@/types/api'

const props = defineProps<{
  items: DefectBreakdownItem[]
  height?: string
}>()

const topItems = computed(() => props.items.slice(0, 6))
const maxCount = computed(() => Math.max(1, ...topItems.value.map((i) => i.review_count)))
</script>

<template>
  <div class="space-y-4 py-1">
    <div
      v-for="item in topItems"
      :key="item.defect_label"
      :title="`${item.defect_name_zh}：共 ${item.review_count} 条`"
      class="space-y-2"
    >
      <div class="flex items-center justify-between text-[14.5px]">
        <div class="flex items-center gap-2.5 min-w-0">
          <span
            class="h-2.5 w-2.5 rounded-full shrink-0"
            :class="item.high_risk_count > 0 ? 'bg-[#E5484D]' : 'bg-[#0071E3]'"
          ></span>
          <span class="font-medium text-slate-800 truncate">{{ shortDefectLabel(item.defect_name_zh) }}</span>
          <span class="text-[12.5px] text-slate-500 shrink-0 tabular-nums">({{ item.review_count }}条)</span>
        </div>
        <span class="font-semibold text-slate-950 tabular-nums shrink-0">
          {{ (item.ratio * 100).toFixed(1) }}%
        </span>
      </div>

      <div class="h-2 w-full overflow-hidden rounded-full bg-slate-900/[0.045]">
        <div
          class="h-full rounded-full transition-all duration-700 ease-out"
          :class="
            item.high_risk_count > 0
              ? 'bg-gradient-to-r from-[#E5484D]/80 to-[#E5484D]'
              : 'bg-gradient-to-r from-[#0071E3]/70 to-[#0071E3]'
          "
          :style="{ width: `${Math.max(6, (item.review_count / maxCount) * 100)}%` }"
        ></div>
      </div>
    </div>

    <div v-if="!topItems.length" class="py-10 text-center text-[14px] text-slate-400">
      暂无缺陷数据
    </div>
  </div>
</template>
