<script setup lang="ts">
import type { SemanticTone } from './statusTones'

const props = defineProps<{ tone?: SemanticTone }>()
</script>

<template>
  <span data-slot="badge" :data-level="props.tone" class="status-badge"><slot /></span>
</template>
