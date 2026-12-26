import { apiUrl, requestJson } from './http'

export interface PlaybackEvent {
  kind: 'frame' | 'phase' | 'token' | 'done' | 'error'
  time?: number
  detections?: { bbox: number[]; confidence: number; class_id: number; label: string }[]
  person_count?: number
  sample_interval_ms?: number
  phase?: number
  text?: string
  answer?: string
  message?: string
  timings?: { detection: number; transfer: number; inference: number } | null
}

export interface RealPlaybackMetadata {
  id: string
  width: number
  height: number
  duration: number
  video_version: string
  timeline: []
  analysis: Record<string, never>
}

export const getPlaybackConfig = () => requestJson<{ mode: 'simulation' | 'real' }>('/playback/config')

export class PlaybackConnection {
  private events: EventSource
  private abort = new AbortController()
  private closed = false
  private sampling = false
  private lastTime = -1
  private pendingFinish: number | null = null
  private interval = 0.19

  constructor(readonly metadata: RealPlaybackMetadata, onEvent: (event: PlaybackEvent) => void) {
    this.events = new EventSource(apiUrl(`/playback/sessions/${metadata.id}/events`))
    this.events.onmessage = message => {
      if (this.closed) return
      const event = JSON.parse(message.data) as PlaybackEvent
      if (event.sample_interval_ms) this.interval = event.sample_interval_ms / 1000 - 0.01
      onEvent(event)
    }
    this.events.onerror = () => {
      if (!this.closed) onEvent({ kind: 'error', message: '实时分析连接中断，请重新加载。' })
    }
    this.onEvent = onEvent
  }

  private onEvent: (event: PlaybackEvent) => void

  static async create(source: string, onEvent: (event: PlaybackEvent) => void) {
    const metadata = await requestJson<RealPlaybackMetadata>('/playback/sessions', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ source }),
    })
    return new PlaybackConnection(metadata, onEvent)
  }

  sample(seconds: number, finished = false) {
    if (this.closed) return
    if (finished) this.pendingFinish = seconds
    if (this.sampling || (!finished && Math.abs(seconds - this.lastTime) < this.interval)) return
    this.lastTime = seconds
    this.sampling = true
    if (finished) this.pendingFinish = null
    void requestJson(`/playback/sessions/${this.metadata.id}/sample`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ time: seconds, finished }), signal: this.abort.signal,
    }).catch(error => {
      if (!this.closed) this.onEvent({ kind: 'error', message: String(error) })
    }).finally(() => {
      this.sampling = false
      if (this.pendingFinish != null && !this.closed) this.sample(this.pendingFinish, true)
    })
  }

  close() {
    if (this.closed) return
    this.closed = true
    this.events.close()
    this.abort.abort()
    void fetch(apiUrl(`/playback/sessions/${this.metadata.id}`), { method: 'DELETE', keepalive: true })
      .catch(() => {})
  }
}
