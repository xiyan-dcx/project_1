import type { RiskLevel } from '../api/risk'
import type { DiagnosisTask, EventStatus } from '../api/types'

export type SemanticTone = 'critical' | 'high' | 'watch' | 'low' | 'info'

// Presentation aliases only: keep the existing risk classification and thresholds.
export const RISK_TONES: Record<RiskLevel, SemanticTone> = {
  critical: 'critical', high: 'high', attention: 'watch', low: 'low',
}

export const EVENT_STATUS_TONES: Record<EventStatus, SemanticTone> = {
  open: 'watch', acknowledged: 'info', resolved: 'low',
}

export const TASK_STATUS_TONES: Record<DiagnosisTask['status'], SemanticTone> = {
  queued: 'watch', running: 'info', completed: 'low', failed: 'critical', stopped: 'watch',
}

const diagnosticTones: Record<string, SemanticTone> = {
  critical: 'critical', high: 'high', medium: 'watch', attention: 'watch', watch: 'watch',
  low: 'low', normal: 'low', healthy: 'low', none: 'low',
}

export function getDiagnosticTone(value: string): SemanticTone | undefined {
  // Unknown model output remains neutral rather than implying a healthy state.
  const normalizedValue = value.toLowerCase()
  return Object.hasOwn(diagnosticTones, normalizedValue) ? diagnosticTones[normalizedValue] : undefined
}
