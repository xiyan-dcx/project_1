<script setup lang="ts">
import { computed } from 'vue'
import { RISK_LEVELS, type RiskLevel } from '../../api/risk'
import StatusBadge from '../StatusBadge.vue'
import { RISK_TONES } from '../statusTones'

const props = defineProps<{ level: RiskLevel; score?: number }>()
const label = computed(() => `${RISK_LEVELS[props.level].label}风险${props.score === undefined ? '' : ` · ${props.score}`}`)
</script>

<template>
  <StatusBadge :tone="RISK_TONES[props.level]" class="risk-level-badge tabular-nums">{{ label }}</StatusBadge>
</template>
