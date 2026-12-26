<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getMonitorDemo, getMonitorDemoCases, monitorDemoVideoUrl, type MonitorDemo, type MonitorDemoCase } from '@/api/monitor'

const demo = ref<MonitorDemo | null>(null)
const emit = defineEmits<{
  timing: [demo: MonitorDemo | null, outputSeconds: number]
  roundStart: []
}>()
const error = ref('')
const personCount = ref(0)
const videoRef = ref<HTMLVideoElement | null>(null)
const cases = ref<MonitorDemoCase[]>([])
const selectedCase = ref<number | undefined>()
const displayTitle = computed(() => demo.value?.title.replace(/测试/g, '').trim() || '人员检测演示')
const autoPlay = ref(true)
let revision = 0
const analysisState = ref<'idle' | 'streaming' | 'done' | 'error'>('idle')
const fullAnalysisText = computed(() => (demo.value?.analysis.answer ?? '').replace(/\*\*/g, '').replace(/^#{1,6}\s+/gm, ''))
const displayedText = ref('')
const outputSeconds = computed(() => {
  const latency = demo.value?.analysis.latency_seconds
  return typeof latency === 'number' && Number.isFinite(latency) && latency > 0
    ? Math.max(0.01, Number((latency / 2).toFixed(2))) : 1
})
watch(demo, (value) => emit('timing', value, outputSeconds.value))
let outputTimer: ReturnType<typeof setInterval> | undefined
let advanceTimer: ReturnType<typeof setTimeout> | undefined
let started = false
let ended = false
let completedAt = 0
let active = true

function clearAdvance() {
  if (advanceTimer) clearTimeout(advanceTimer)
  advanceTimer = undefined
}

function scheduleNext() {
  clearAdvance()
  if (!active || !autoPlay.value || !ended || !['done', 'error'].includes(analysisState.value)) return
  // Finish the demonstration text before rotating to the next recording.
  advanceTimer = setTimeout(nextCase, Math.max(0, completedAt + 1000 - Date.now()))
}

function stopOutput() {
  if (outputTimer) clearInterval(outputTimer)
  outputTimer = undefined
}

function simulateOutput() {
  stopOutput()
  displayedText.value = ''
  if (demo.value?.analysis.status !== 'done' || !fullAnalysisText.value.trim()) {
    analysisState.value = 'error'
    completedAt = Date.now()
    scheduleNext()
    return
  }
  const characters = Array.from(fullAnalysisText.value)
  const duration = outputSeconds.value * 1000
  const start = performance.now()
  analysisState.value = 'streaming'
  outputTimer = setInterval(() => {
    const progress = Math.min(1, (performance.now() - start) / duration)
    displayedText.value = characters.slice(0, Math.floor(characters.length * progress)).join('')
    if (progress >= 1) {
      stopOutput()
      analysisState.value = 'done'
      completedAt = Date.now()
      scheduleNext()
    }
  }, 25)
}

function onPlay() {
  clearAdvance()
  if (!started || ended) {
    started = true
    ended = false
    emit('roundStart')
    simulateOutput()
  }
}

function onEnded() {
  ended = true
  scheduleNext()
}

async function load() {
  const request = ++revision
  stopOutput()
  clearAdvance()
  started = ended = false
  displayedText.value = ''
  analysisState.value = 'idle'
  const caseId = selectedCase.value
  error.value = ''
  videoRef.value?.pause()
  demo.value = null
  try {
    const result = await getMonitorDemo(caseId)
    if (active && request === revision) {
      demo.value = result
      personCount.value = result.timeline[0]?.person_count ?? 0
      await nextTick()
      if (active && request === revision && videoRef.value) {
        videoRef.value.load()
        void videoRef.value.play().catch(() => { /* Native controls allow manual playback. */ })
      }
    }
  } catch {
    if (active && request === revision) error.value = '视频暂时无法加载，请稍后重试。'
  }
}

async function initialize() {
  try {
    const result = await getMonitorDemoCases()
    if (!active) return
    cases.value = result.cases
    selectedCase.value = result.cases[0]?.id
  } catch { /* Existing single-video deployments remain supported. */ }
  if (active) await load()
}

function nextCase() {
  if (!autoPlay.value) return
  if (cases.value.length < 2) {
    void load()
    return
  }
  const index = cases.value.findIndex(item => item.id === selectedCase.value)
  selectedCase.value = cases.value[(index + 1) % cases.value.length]?.id
  void load()
}

function updateCount() {
  const timeline = demo.value?.timeline
  if (!timeline?.length) return
  const current = videoRef.value?.currentTime ?? 0
  let count = timeline[0]?.person_count ?? 0
  for (const item of timeline) {
    if (item.time > current) break
    count = item.person_count
  }
  personCount.value = count
}

onMounted(initialize)
watch(autoPlay, scheduleNext)
onBeforeUnmount(() => {
  active = false
  revision++
  stopOutput()
  clearAdvance()
  videoRef.value?.pause()
})
</script>

<template>
  <section class="demo" aria-label="YOLO 视频">
    <div v-if="cases.length" class="case-controls">
      <label for="demo-case">用例</label>
      <select id="demo-case" v-model="selectedCase" @change="load">
        <option v-for="item in cases" :key="item.id" :value="item.id">{{ item.id }}</option>
      </select>
      <label class="auto-play"><input v-model="autoPlay" type="checkbox" />顺序循环播放</label>
    </div>
    <div class="heading"><span>{{ displayTitle }}</span></div>
    <div v-if="demo" class="demo-layout">
      <div class="video-column">
        <p class="source-name">视频素材：{{ demo.filename }}</p>
      <div class="preview" :style="{ aspectRatio: `${demo.width} / ${demo.height}` }">
        <video ref="videoRef" :src="monitorDemoVideoUrl(demo.generated_at, selectedCase)" autoplay muted playsinline controls
          preload="metadata" aria-label="带 YOLO 人员检测框的视频"
          @play="onPlay" @ended="onEnded" @timeupdate="updateCount" @seeked="updateCount" @error="error = '视频播放失败，请重新加载。'" />
      </div>
      <div class="stats"><span>{{ demo.model }} · {{ demo.device }}</span><span>当前 {{ personCount }} 人</span><span>{{ demo.duration }} 秒</span></div>
      <p class="hint">绿色框为逐帧检测结果。</p>
      </div>
      <details class="analysis" open :data-output-state="analysisState" :data-output-seconds="outputSeconds">
        <summary>视频分析 <span>演示输出 {{ outputSeconds }} 秒</span></summary>
        <p v-if="analysisState === 'streaming' || analysisState === 'done'" class="analysis-output">{{ displayedText }}<span v-if="analysisState === 'streaming'" class="cursor" aria-hidden="true">▍</span></p>
        <p v-else-if="analysisState === 'error'">{{ demo.analysis.message || '暂无预存分析结果。' }}</p>
        <p v-else>播放视频后展示分析结果。</p>
      </details>
    </div>
    <div v-else-if="!error" class="placeholder" role="status">正在加载视频…</div>
    <div v-if="error" class="error" role="alert">{{ error }} <button type="button" @click="load">重新加载</button></div>
  </section>
</template>

<style scoped>
.demo { margin-top: 12px; }
.demo-layout { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr); align-items: start; gap: 24px; }
.video-column { min-width: 0; }
.case-controls { display: flex; align-items: center; flex-wrap: wrap; gap: 9px; margin-bottom: 14px; font-size: 12px; }
.case-controls select { min-width: 75px; padding: 6px 10px; border: 1px solid var(--border); border-radius: 6px; color: var(--foreground); background: var(--background); font: inherit; }
.auto-play { display: inline-flex; align-items: center; gap: 5px; margin-left: auto; color: var(--muted-foreground); cursor: pointer; }
.heading { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; font-size: 12px; font-weight: 500; gap: 8px; }
.preview { aspect-ratio: 16 / 9; overflow: hidden; border: 1px solid var(--border); border-radius: 8px; background: #111; }
.source-name { margin: 0 0 8px; color: var(--muted-foreground); font-size: 11px; overflow-wrap: anywhere; }
video { display: block; width: 100%; height: 100%; object-fit: contain; }
.stats { display: flex; justify-content: space-between; gap: 8px; margin-top: 9px; font-size: 11px; color: var(--foreground); }
.hint { margin: 6px 0 10px; font-size: 11px; color: var(--muted-foreground); line-height: 1.7; }
.analysis { min-width: 0; min-height: 180px; padding: 16px 18px; border: 1px solid var(--border); border-radius: 8px; background: var(--muted); font-size: 13px; overflow-wrap: anywhere; }
summary { cursor: pointer; line-height: 1.6; }
summary span { margin-left: 5px; color: var(--muted-foreground); }
.analysis p { white-space: pre-wrap; line-height: 1.8; margin: 9px 0; }
small { display: block; font-size: 10px; color: var(--muted-foreground); line-height: 1.6; }
.placeholder { min-height: 120px; display: grid; place-items: center; border-radius: 8px; background: var(--muted); color: var(--muted-foreground); font-size: 12px; }
.error { margin-top: 8px; font-size: 11px; line-height: 1.7; color: var(--muted-foreground); }
.error button { border: 1px solid var(--border); border-radius: 5px; background: var(--background); color: var(--foreground); cursor: pointer; }
@media (max-width: 760px) {
  .demo-layout { grid-template-columns: minmax(0, 1fr); gap: 12px; }
  .analysis { min-height: 120px; padding: 12px; }
}
</style>
