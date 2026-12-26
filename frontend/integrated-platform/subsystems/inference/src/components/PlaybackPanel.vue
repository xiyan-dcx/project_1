<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getPlaybackConfig, PlaybackConnection, type PlaybackEvent } from '@/api/playback'

type Mode = 'live' | 'local'
interface PlaybackData {
  video_version?: string
  mean_detection_ms?: number
  transfer_ms?: number
  width: number
  height: number
  duration: number
  timeline: { time: number; person_count: number; detections: { bbox: number[]; confidence: number; class_id?: number; label?: string }[] }[]
  analysis: {
    answer?: string
    latency_seconds?: number
    start_seconds?: number
    completion_seconds?: number
  }
}
const mode = ref<Mode>('live')
const localFiles = ['05.MP4', '01.MP4', '07.MP4']
const selectedFile = ref('05.MP4')
const loadedFile = ref('05.MP4')
const localAutoPlay = ref(true)
const runTimings = ref<{ detection: number; transfer: number; inference: number } | null>(null)
const data = ref<PlaybackData | null>(null)
const video = ref<HTMLVideoElement | null>(null)
const canvas = ref<HTMLCanvasElement | null>(null)
const loading = ref(false)
const error = ref('')
const text = ref('')
const currentTime = ref(0)
const round = ref(0)
const phase = ref(-1)
const runMode = ref<'simulation' | 'real'>('simulation')
let runtimeReady = false
let realConnection: PlaybackConnection | null = null
const analysisStart = computed(() => {
  const duration = Number.isFinite(video.value?.duration) ? video.value!.duration : (data.value?.duration ?? 0)
  return data.value?.analysis.start_seconds ?? Math.max(0, duration - 1 - 3.277)
})
const detectionMs = computed(() => runTimings.value?.detection ?? data.value?.mean_detection_ms ?? 42)
const transferMs = computed(() => runTimings.value?.transfer ?? data.value?.transfer_ms ?? 135)
const preprocessingMs = computed(() => detectionMs.value + transferMs.value)
const inferenceMs = computed(() => runTimings.value?.inference ?? (data.value?.analysis.completion_seconds != null
  ? Math.max(1, (data.value.analysis.completion_seconds - analysisStart.value) * 1000 - preprocessingMs.value) : 3100))
const phases = computed(() => [
  { name: '关键事件提取', location: '边缘', time: detectionMs.value.toFixed(0) + ' ms', duration: detectionMs.value },
  { name: '数据传输', location: '边缘 → 云端', time: transferMs.value.toFixed(0) + ' ms', duration: transferMs.value },
  { name: '大模型分析', location: '云端', time: (inferenceMs.value / 1000).toFixed(2) + ' s', duration: inferenceMs.value },
])
const source = computed(() => mode.value === 'live' ? '/media/live.mp4?v=' + encodeURIComponent(data.value?.video_version ?? '') : '/media/' + encodeURIComponent(loadedFile.value))
const overlayStyle = computed(() => {
  const aspect = data.value ? data.value.width / data.value.height : 16 / 9
  return {
    width: `${Math.min(1, aspect / (16 / 9)) * 100}%`,
    height: `${Math.min(1, (16 / 9) / aspect) * 100}%`,
  }
})
const clock = (seconds: number) => `${Math.floor(seconds / 60).toString().padStart(2, '0')}:${Math.floor(seconds % 60).toString().padStart(2, '0')}`
let revision = 0
let timer: ReturnType<typeof setInterval> | undefined

let advanceTimer: ReturnType<typeof setTimeout> | undefined
let animation = 0
let disposed = false

function clearAdvance() {
  if (advanceTimer) clearTimeout(advanceTimer)
  advanceTimer = undefined
}
function scheduleNext() {
  if (runMode.value === 'real' && mode.value === 'live') {
    if (phase.value === 3 && video.value?.ended && !error.value && !advanceTimer) {
      advanceTimer = setTimeout(replay, 1000)
    }
    return
  }
  if (mode.value !== 'local' || !localAutoPlay.value || !video.value?.ended ||
      phase.value !== 3 || loading.value || error.value) {
    clearAdvance()
    return
  }
  if (advanceTimer) return
  const request = revision
  advanceTimer = setTimeout(() => {
    advanceTimer = undefined
    if (disposed || revision !== request || mode.value !== 'local' || !localAutoPlay.value) return
    const index = localFiles.indexOf(loadedFile.value)
    selectedFile.value = localFiles[(index + 1) % localFiles.length] ?? localFiles[0]!
    void load()
  }, 1000)
}
function pauseRotation() {
  if (mode.value === 'local') {
    localAutoPlay.value = false
    clearAdvance()
  }
}
function clearRound() {
  clearAdvance()
  if (timer) clearInterval(timer)
  timer = undefined
  text.value = ''
  phase.value = -1
}
function releaseRealConnection() {
  realConnection?.close()
  realConnection = null
}
function receiveRealEvent(event: PlaybackEvent, request: number) {
  if (disposed || request !== revision || !data.value) return
  if (event.kind === 'frame') {
    data.value.timeline.push({ time: event.time ?? 0, person_count: event.person_count ?? 0,
      detections: event.detections ?? [] })
    if (data.value.timeline.length > 200) data.value.timeline.shift()
  } else if (event.kind === 'phase') {
    phase.value = event.phase ?? -1
    if (phase.value <= 0) text.value = ''
    if (phase.value === 0) round.value++
    if (event.timings) runTimings.value = event.timings
  } else if (event.kind === 'token') {
    text.value += event.text ?? ''
  } else if (event.kind === 'done') {
    phase.value = 3
    text.value = event.answer ?? text.value
    if (event.timings) runTimings.value = event.timings
    scheduleNext()
  } else if (event.kind === 'error') {
    error.value = event.message ?? '实时分析失败，请重新加载。'
    releaseRealConnection()
    clearAdvance()
  }
}
function startRound() {
  clearRound()
  round.value++
  const started = performance.now()
  phase.value = 0
  timer = setInterval(() => {
    const player = video.value
    const elapsed = mode.value === 'live'
      ? Math.max(0, ((player?.currentTime ?? 0) - analysisStart.value) * 1000)
      : performance.now() - started
    phase.value = elapsed < detectionMs.value ? 0 : elapsed < preprocessingMs.value ? 1 : elapsed < preprocessingMs.value + inferenceMs.value ? 2 : 3
    const characters = Array.from(data.value?.analysis.answer ?? '')
    const progress = Math.min(1, Math.max(0, elapsed - preprocessingMs.value) / inferenceMs.value)
    text.value = phase.value >= 2
      ? characters.slice(0, Math.floor(characters.length * progress)).join('') : ''
    if (phase.value === 3) {
      clearInterval(timer)
      timer = undefined
      scheduleNext()
    }
  }, 20)
}
function draw() {
  const player = video.value
  const context = canvas.value?.getContext('2d')
  if (player && context && data.value) {
    currentTime.value = player.currentTime
    if (runMode.value === 'real' && !player.paused) realConnection?.sample(player.currentTime)
    if (runMode.value === 'simulation' && phase.value === -1 && !player.paused &&
        player.currentTime >= analysisStart.value) {
      startRound()
    }
    const samples = data.value.timeline
    let sample = samples[0]
    for (const item of samples) {
      if (item.time > player.currentTime) break
      sample = item
    }
    context.clearRect(0, 0, data.value.width, data.value.height)
    context.strokeStyle = '#42df8a'
    context.lineWidth = 2
    context.font = '14px sans-serif'
    for (const detection of sample?.detections ?? []) {
      const [x1 = 0, y1 = 0, x2 = 0, y2 = 0] = detection.bbox
      const isVehicle = (detection.class_id ?? 0) !== 0
      context.strokeStyle = isVehicle ? '#59bbff' : '#42df8a'
      context.strokeRect(x1, y1, x2 - x1, y2 - y1)
      const label = `${detection.label ?? 'person'} ${detection.confidence.toFixed(2)}`
      const labelWidth = context.measureText(label).width + 8
      context.fillStyle = isVehicle ? '#163348' : '#163c2b'
      context.fillRect(x1, Math.max(0, y1 - 21), labelWidth, 20)
      context.fillStyle = isVehicle ? '#d3eeff' : '#baffd5'
      context.fillText(label, x1 + 4, Math.max(15, y1 - 6))
    }
  }
  animation = requestAnimationFrame(draw)
}
function resetRunTimings() {
  if (runMode.value === 'real') {
    runTimings.value = { detection: 0, transfer: 0, inference: 0 }
    return
  }
  if (mode.value !== 'local' || !data.value) {
    runTimings.value = null
    return
  }
  const vary = (baseline: number) => Math.round(baseline * (0.92 + Math.random() * 0.16))
  runTimings.value = {
    detection: vary(data.value.mean_detection_ms ?? 54),
    transfer: vary(data.value.transfer_ms ?? 168),
    inference: vary((data.value.analysis.latency_seconds ?? 1.48) * 1000),
  }
}
function selectFile() {
  pauseRotation()
  revision++
  releaseRealConnection()
  clearRound()
  video.value?.pause()
  data.value = null
  runTimings.value = null
  loading.value = false
  error.value = ''
}
async function load() {
  const request = ++revision
  const uploadStarted = performance.now()
  const isUpload = mode.value === 'local'
  const file = selectedFile.value
  clearRound()
  releaseRealConnection()
  video.value?.pause()
  data.value = null
  error.value = ''
  loading.value = true
  currentTime.value = 0
  try {
    if (!runtimeReady) {
      const config = await getPlaybackConfig()
      if (disposed || request !== revision) return
      runMode.value = config.mode
      runtimeReady = true
    }
    let result: PlaybackData
    if (runMode.value === 'real') {
      const connection = await PlaybackConnection.create(isUpload ? file : 'live', event => receiveRealEvent(event, request))
      if (disposed || request !== revision) {
        connection.close()
        return
      }
      realConnection = connection
      result = connection.metadata
    } else {
      const metadataUrl = isUpload ? (file === '05.MP4' ? '/media/local.json' : '/media/' + file.replace('.MP4', '.json')) : '/media/live.json'
      const response = await fetch(metadataUrl, { cache: 'no-store' })
      if (!response.ok) throw new Error('视频数据加载失败')
      result = await response.json() as PlaybackData
      if (isUpload) await new Promise(resolve => setTimeout(resolve, Math.max(0, 1000 - (performance.now() - uploadStarted))))
    }
    if (disposed || request !== revision) return
    data.value = result
    loadedFile.value = file
    resetRunTimings()
    await nextTick()
    if (disposed || request !== revision) return
    video.value?.load()
    await video.value?.play().catch(() => {})
  } catch {
    if (!disposed && request === revision) error.value = '视频加载失败，请重新加载。'
  } finally {
    if (!disposed && request === revision) loading.value = false
  }
}
function switchMode(next: Mode) {
  if (mode.value === next) return
  revision++
  releaseRealConnection()
  clearRound()
  video.value?.pause()
  data.value = null
  error.value = ''
  loading.value = false
  mode.value = next
  runTimings.value = null
  if (next === 'live' || localAutoPlay.value) void load()
}
function seeked() {
  if (runMode.value === 'real') {
    void restartRealSession()
    return
  }
  if (mode.value === 'local' && (video.value?.currentTime ?? 0) < analysisStart.value) clearRound()
}
function ended() {
  if (runMode.value === 'real') {
    realConnection?.sample(video.value?.currentTime ?? 0, true)
    scheduleNext()
    return
  }
  if (mode.value === 'live') replay()
  else if (phase.value === -1 && (video.value?.currentTime ?? 0) >= analysisStart.value) startRound()
  scheduleNext()
}
function replay() {
  if (!video.value) return
  if (runMode.value === 'real') {
    void load()
    return
  }
  clearRound()
  resetRunTimings()
  video.value.currentTime = 0
  void video.value.play().catch(() => {})
}
async function restartRealSession() {
  const request = ++revision
  clearRound()
  releaseRealConnection()
  resetRunTimings()
  if (data.value) data.value.timeline = []
  try {
    const connection = await PlaybackConnection.create(mode.value === 'live' ? 'live' : loadedFile.value,
      event => receiveRealEvent(event, request))
    if (disposed || request !== revision) connection.close()
    else {
      realConnection = connection
      connection.sample(video.value?.currentTime ?? 0, video.value?.ended ?? false)
    }
  } catch {
    if (!disposed && request === revision) error.value = '重新建立分析连接失败，请重新加载。'
  }
}
watch(localAutoPlay, enabled => {
  if (enabled && mode.value === 'local' && !data.value && !loading.value) void load()
  else scheduleNext()
})
onMounted(() => {
  window.addEventListener('pagehide', releaseRealConnection)
  void load()
  animation = requestAnimationFrame(draw)
})
onBeforeUnmount(() => {
  window.removeEventListener('pagehide', releaseRealConnection)
  disposed = true
  revision++
  releaseRealConnection()
  clearRound()
  cancelAnimationFrame(animation)
  video.value?.pause()
})
</script>

<template>
  <section class="card playback-panel" aria-label="视频分析">
    <header class="panel-header">
      <div class="mode-switch" role="group" aria-label="视频模式">
        <button :aria-pressed="mode === 'live'" :class="{ selected: mode === 'live' }" @click="switchMode('live')">实时监测</button>
        <button :aria-pressed="mode === 'local'" :class="{ selected: mode === 'local' }" @click="switchMode('local')">本地上传</button>
      </div>
      <span v-if="mode === 'live'" class="mode-status">持续监测</span>
    <div v-if="mode === 'local'" class="upload-controls">
      <label for="upload-video">选择视频</label>
      <select id="upload-video" v-model="selectedFile" @change="selectFile"><option v-for="file in localFiles" :key="file" :value="file">{{ file }}</option></select>
      <label class="auto-play-option"><input v-model="localAutoPlay" type="checkbox" />自动轮播</label>
      <button class="primary-button" :disabled="loading" @click="load">{{ loading ? '正在加载…' : '上传并分析' }}</button>
    </div>
    </header>
    <div v-if="error" class="empty" role="alert">{{ error }}<button @click="load">重新加载</button></div>
    <div v-else-if="!data" class="empty" role="status"><span v-if="loading" class="upload-spinner" aria-hidden="true"></span>{{ loading ? (mode === 'local' ? '正在上传并准备分析…' : '正在加载视频…') : '选择视频后，点击上传并分析。' }}</div>
    <div v-else class="playback-layout">
      <div>
        <div class="video-heading"><span>{{ mode === 'live' ? '监控画面' : selectedFile }}</span></div>
        <div class="video-frame">
          <video ref="video" :src="source" muted playsinline :controls="mode === 'local'" preload="auto"
            @pointerdown="pauseRotation" @keydown="pauseRotation" @seeked="seeked" @ended="ended" @error="error = '视频播放失败，请重新加载。'" />
          <canvas ref="canvas" :style="overlayStyle" :width="data.width" :height="data.height" aria-label="人员与车辆检测框" />
        </div>
        <div class="video-footer">
          <span>YOLO · 人员与车辆检测</span>
          <span>{{ mode === 'live' ? '实时监测' : clock(currentTime) + ' / ' + clock(data.duration) }}</span>
          <button v-if="mode === 'local'" @click="replay">重新分析</button>
        </div>
      </div>
      <section class="analysis-panel" aria-labelledby="analysis-title" aria-live="polite">
        <div class="analysis-heading"><h2 id="analysis-title">视频分析</h2><span>{{ phase < 0 ? (mode === 'live' ? '监测中' : '等待分析') : phase < 3 ? '正在分析' : '分析完成' }}</span></div>
        <p>{{ text || (phase < 0 ? '正在监测画面，等待事件分析。' : phase === 0 ? '正在提取关键事件…' : phase === 1 ? '正在传输事件数据…' : '正在分析事件…') }}<span v-if="phase === 2" class="cursor">▍</span></p>
      </section>
    </div>
  </section>
  <ol class="processing" aria-label="处理流程">
    <li v-for="(stage, index) in phases" :key="stage.name">
      <div :key="round" class="stage-icon" :class="{ active: data && phase >= index, done: data && phase > index }"
        :style="{ '--duration': stage.duration + 'ms' }" aria-hidden="true"><span></span></div>
      <strong>{{ stage.name }}</strong>
      <span class="location">{{ stage.location }}</span>
      <span class="elapsed">{{ data && phase > index && stage.duration > 0 ? stage.time : '—' }}</span>
    </li>
  </ol>
</template>

<style scoped>
.panel-header { min-height: 74px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding: 16px 20px; border-bottom: 1px solid var(--border); }
.mode-switch { display: inline-flex; gap: 3px; padding: 3px; background: var(--muted); border-radius: 8px; }
button, select { font: inherit; }
button { cursor: pointer; }
.mode-switch button { padding: 7px 16px; border: 0; border-radius: 6px; background: transparent; font-size: 12px; color: var(--muted-foreground); }
.mode-switch button.selected { background: white; box-shadow: var(--shadow); color: var(--foreground); }
.mode-status { color: var(--muted-foreground); font-size: 11px; }
.auto-play-option { display: inline-flex; align-items: center; gap: 4px; color: var(--muted-foreground); cursor: pointer; white-space: nowrap; }
.upload-controls { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; padding: 0; font-size: 12px; }
select { min-width: 140px; padding: 7px 10px; border: 1px solid var(--border); border-radius: 6px; background: white; }
.primary-button { padding: 8px 14px; border: 0; border-radius: 6px; background: var(--primary); color: white; font-size: 12px; }
button:disabled { opacity: .5; cursor: wait; }
.playback-layout { display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); padding: 20px; gap: 24px; }
.video-heading, .video-footer, .analysis-heading { display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 11px; }
.video-heading { margin-bottom: 10px; }
.video-heading span:last-child, .video-footer { color: var(--muted-foreground); }
.video-frame { aspect-ratio: 16 / 9; position: relative; background: #111; border-radius: 8px; overflow: hidden; }
video { display: block; width: 100%; height: 100%; object-fit: contain; }
canvas { position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%); width: 100%; height: 100%; pointer-events: none; }
.video-footer { min-height: 28px; margin-top: 10px; flex-wrap: wrap; }
.video-footer button, .empty button { padding: 5px 9px; background: white; border: 1px solid var(--border); border-radius: 5px; font-size: 11px; }
.analysis-panel { min-width: 0; padding: 16px 18px; background: var(--muted); border: 1px solid var(--border); border-radius: 8px; }
h2 { font-size: 13px; margin: 0; font-weight: 600; }
.analysis-heading > span { font-size: 10px; color: var(--muted-foreground); }
.analysis-panel p { white-space: pre-wrap; font-size: 13px; line-height: 1.9; margin-bottom: 0; }
.upload-spinner { width: 20px; height: 20px; border: 2px solid var(--border); border-top-color: var(--primary); border-radius: 50%; animation: rotate 800ms linear infinite; }
.empty { min-height: 260px; display: flex; justify-content: center; align-items: center; gap: 12px; color: var(--muted-foreground); font-size: 12px; }
.processing { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); margin: 0; padding: 16px 8px; list-style: none; border: 1px solid var(--border); border-radius: 10px; background: white; }
.processing li { position: relative; display: grid; justify-items: center; gap: 5px; }
.processing li:not(:last-child)::after { content: ''; position: absolute; top: 11px; left: calc(100% - 10px); width: 20px; height: 1px; background: #999; }
.processing strong { font-size: 12px; font-weight: 600; }
.location { font-size: 10px; color: var(--muted-foreground); }
.elapsed { padding: 2px 8px; background: var(--muted); border-radius: 20px; font-size: 10px; font-variant-numeric: tabular-nums; color: var(--muted-foreground); }
.stage-icon { width: 22px; height: 22px; border: 2px solid #ddd; border-radius: 50%; }
.stage-icon.active { border-color: #222 #ddd #ddd; animation: rotate 800ms linear infinite; }
.stage-icon.done { display: grid; place-items: center; border-color: #222; background: #222; animation: none; }
.stage-icon.done span { width: 8px; height: 4px; border-left: 1.5px solid white; border-bottom: 1.5px solid white; transform: translateY(-1px) rotate(-45deg); }
.cursor { animation: blink 1s steps(2) infinite; }
button:focus-visible, select:focus-visible { outline: 2px solid var(--foreground); outline-offset: 3px; }
@keyframes rotate { to { transform: rotate(360deg); } }
@keyframes blink { 50% { opacity: 0; } }
@media (max-width: 760px) { .playback-layout { grid-template-columns: minmax(0, 1fr); padding: 16px; gap: 16px; } .mode-status { display: none; } .panel-header { padding: 12px 16px; } }
@media (prefers-reduced-motion: reduce) { .stage-icon.active, .cursor, .upload-spinner { animation: none; } }
</style>
