import type { EventRecord } from './types'

// Cluster risk index (0-100, higher is riskier). Each unresolved incident scores
// 100 × category × scope × confidence × recency; incidents combine like independent
// probabilities so several of them raise the index without ever passing 100.
// Repeated diagnoses of one fault count once, and incidents left open for more than
// a week are listed for follow-up instead of being scored as current risk.

export type RiskLevel = 'low' | 'attention' | 'high' | 'critical'

// Ordered like the Kubernetes scheduling guidance: evict > migrate > protect storage > check > review.
export const CATEGORY_WEIGHTS: Record<string, number> = {
  host_shutdown_or_poweroff: 1,
  host_network_partition_or_isolation: 0.9,
  storage_or_disk_failure: 0.8,
  service_process_failure: 0.6,
  config_or_env_misconfig: 0.4,
}
const UNKNOWN_CATEGORY_WEIGHT = 0.6

export const CONFIDENCE_WEIGHTS: Record<string, number> = { high: 1, medium: 0.8, low: 0.6 }
const UNKNOWN_CONFIDENCE_WEIGHT = 0.8

const FRESH_HOURS = 24
const HALF_LIFE_HOURS = 72
// An incident still open after a week no longer describes the live cluster; it needs confirming instead.
export const STALE_HOURS = 7 * 24
// Diagnoses of the same category and starting host this close together describe one fault.
const DUPLICATE_WINDOW_MINUTES = 30
// Hosts that were only affected carry half the risk of the host where the fault started.
const IMPACTED_HOST_SHARE = 0.5
const HOUR = 3_600_000

export const RISK_LEVELS: Record<RiskLevel, { label: string; advice: string }> = {
  low: { label: '低', advice: '运行平稳，保持日常巡检。' },
  attention: { label: '关注', advice: '存在未恢复的问题，请安排人员跟进。' },
  high: { label: '高', advice: '故障风险较大，请尽快处理。' },
  critical: { label: '严重', advice: '多处严重故障未恢复，请立即处理。' },
}

export interface RiskFactors {
  category: number
  scope: number
  confidence: number
  recency: number
  impactedHosts: number
  totalHosts: number
}

export interface EventRisk {
  record: EventRecord
  score: number
  factors: RiskFactors
}

export interface ClusterRisk {
  score: number
  level: RiskLevel
  events: EventRisk[]
  /** Unresolved incidents older than a week: not scored, but someone should confirm them. */
  stale: EventRecord[]
  /** Earlier diagnoses of an incident that a newer record already represents. */
  duplicates: EventRecord[]
}

export interface HostRisk {
  hostIp: string
  score: number
  level: RiskLevel
  isPrimary: boolean
  topEvent: EventRecord | null
}

export interface RiskTrendPoint {
  at: Date
  score: number
}

export function riskLevel(score: number): RiskLevel {
  if (score >= 80) return 'critical'
  if (score >= 50) return 'high'
  if (score >= 20) return 'attention'
  return 'low'
}

/** Only real incidents from the main pipeline describe the live cluster; experiments do not. */
export function isProductionRecord(record: EventRecord): boolean {
  return record.suite === null && record.source === 'real'
}

function timestamp(value: string | null | undefined): number {
  return value ? new Date(value).getTime() : Number.NaN
}

function occurredAt(record: EventRecord): number {
  return timestamp(record.occurred_at || record.generated_at)
}

export function isActiveAt(record: EventRecord, at: Date): boolean {
  const occurred = occurredAt(record)
  if (Number.isNaN(occurred) || occurred > at.getTime()) return false
  if (record.status !== 'resolved') return true
  // Resolved incidents still count for the moments before they were resolved.
  const resolved = timestamp(record.resolved_at)
  return !Number.isNaN(resolved) && resolved > at.getTime()
}

/** Still unresolved at `at`, but older than a week. */
export function isStaleAt(record: EventRecord, at: Date): boolean {
  return isActiveAt(record, at) && at.getTime() - occurredAt(record) > STALE_HOURS * HOUR
}

// Analyses of log lines that name no machine are filed under placeholders such as "unknown_host".
function isRealHost(hostIp: string): boolean {
  return Boolean(hostIp) && !hostIp.startsWith('unknown')
}

function analysedHostsOf(record: EventRecord): string[] {
  return record.hosts.map((host) => host.host_ip).filter(isRealHost)
}

export function impactedHostsOf(record: EventRecord): string[] {
  const hosts = new Set((record.impacted_hosts ?? []).filter(isRealHost))
  if (isRealHost(record.primary_failed_host)) hosts.add(record.primary_failed_host)
  return [...hosts]
}

/** Every real host named by any record: the machines the dashboard is watching. */
export function monitoredHosts(records: EventRecord[]): string[] {
  const hosts = new Set<string>()
  for (const record of records) {
    for (const hostIp of [...analysedHostsOf(record), ...impactedHostsOf(record)]) hosts.add(hostIp)
  }
  return [...hosts]
}

function isSameIncident(first: EventRecord, second: EventRecord): boolean {
  const gap = Math.abs(occurredAt(first) - occurredAt(second))
  return first.root_cause_category === second.root_cause_category
    && first.primary_failed_host === second.primary_failed_host
    && gap <= DUPLICATE_WINDOW_MINUTES * 60_000
}

/** Keeps the newest diagnosis of each fault; the older ones are returned as duplicates. */
export function dedupeIncidents(records: EventRecord[]): { incidents: EventRecord[]; duplicates: EventRecord[] } {
  const newestFirst = [...records].sort((first, second) =>
    timestamp(second.generated_at) - timestamp(first.generated_at) || first.record_id.localeCompare(second.record_id))
  const incidents: EventRecord[] = []
  const duplicates: EventRecord[] = []
  for (const record of newestFirst) {
    const known = !Number.isNaN(occurredAt(record)) && incidents.some((incident) => isSameIncident(incident, record))
    if (known) duplicates.push(record)
    else incidents.push(record)
  }
  return { incidents, duplicates }
}

/** `clusterHosts` is the number of monitored hosts; reach is measured against the whole cluster. */
export function riskFactors(record: EventRecord, at: Date, clusterHosts = 0): RiskFactors {
  const impacted = impactedHostsOf(record)
  const totalHosts = Math.max(clusterHosts, new Set([...analysedHostsOf(record), ...impacted]).size)
  // Unknown reach counts as half the cluster.
  const reach = impacted.length === 0 || totalHosts === 0 ? 0.5 : impacted.length / totalHosts
  const ageHours = (at.getTime() - occurredAt(record)) / HOUR
  const recency = ageHours <= FRESH_HOURS ? 1 : 0.5 ** ((ageHours - FRESH_HOURS) / HALF_LIFE_HOURS)
  return {
    category: CATEGORY_WEIGHTS[record.root_cause_category] ?? UNKNOWN_CATEGORY_WEIGHT,
    scope: 0.5 + 0.5 * reach,
    confidence: CONFIDENCE_WEIGHTS[(record.confidence || '').toLowerCase()] ?? UNKNOWN_CONFIDENCE_WEIGHT,
    recency,
    impactedHosts: impacted.length,
    totalHosts,
  }
}

export function eventRisk(record: EventRecord, at: Date, clusterHosts = 0): EventRisk | null {
  if (!isActiveAt(record, at) || isStaleAt(record, at)) return null
  const factors = riskFactors(record, at, clusterHosts)
  return { record, factors, score: 100 * factors.category * factors.scope * factors.confidence * factors.recency }
}

function combine(scores: number[]): number {
  return 100 * (1 - scores.reduce((remaining, score) => remaining * (1 - score / 100), 1))
}

export function clusterRisk(records: EventRecord[], at: Date): ClusterRisk {
  const { incidents, duplicates } = dedupeIncidents(records)
  const clusterHosts = monitoredHosts(records).length
  const events = incidents
    .map((record) => eventRisk(record, at, clusterHosts))
    .filter((risk): risk is EventRisk => risk !== null)
    .sort((first, second) => second.score - first.score)
  const stale = incidents.filter((record) => isStaleAt(record, at)).sort((first, second) => occurredAt(second) - occurredAt(first))
  const score = Math.round(combine(events.map((risk) => risk.score)))
  return { score, level: riskLevel(score), events, stale, duplicates }
}

/** Every host named by a record, ranked by its own risk; hosts without active incidents score 0. */
export function hostRisks(records: EventRecord[], at: Date): HostRisk[] {
  type Share = { score: number; record: EventRecord; isPrimary: boolean }
  const shares = new Map<string, { scores: number[]; top: Share | null }>()
  const entry = (hostIp: string) => {
    let current = shares.get(hostIp)
    if (!current) { current = { scores: [], top: null }; shares.set(hostIp, current) }
    return current
  }
  const clusterHosts = monitoredHosts(records).length
  for (const record of records) {
    for (const hostIp of analysedHostsOf(record)) entry(hostIp)
  }
  for (const record of dedupeIncidents(records).incidents) {
    const risk = eventRisk(record, at, clusterHosts)
    if (!risk) continue
    for (const hostIp of impactedHostsOf(record)) {
      const isPrimary = hostIp === record.primary_failed_host
      const share = risk.score * (isPrimary ? 1 : IMPACTED_HOST_SHARE)
      const current = entry(hostIp)
      current.scores.push(share)
      // The host's role and summary come from the incident that weighs most on this host.
      if (!current.top || share > current.top.score) current.top = { score: share, record, isPrimary }
    }
  }
  return [...shares.entries()]
    .map(([hostIp, current]) => {
      const score = Math.round(combine(current.scores))
      return {
        hostIp, score, level: riskLevel(score),
        isPrimary: current.top?.isPrimary ?? false, topEvent: current.top?.record ?? null,
      }
    })
    .sort((first, second) => second.score - first.score || first.hostIp.localeCompare(second.hostIp))
}

/** Index at the end of each of the last `days` days, with the current value as the final point. */
export function riskTrend(records: EventRecord[], now: Date, days = 7): RiskTrendPoint[] {
  return Array.from({ length: days }, (_, index) => {
    const offset = days - 1 - index
    const at = offset === 0
      ? now
      : new Date(new Date(now.getFullYear(), now.getMonth(), now.getDate() - offset + 1).getTime() - 1)
    return { at, score: clusterRisk(records, at).score }
  })
}
