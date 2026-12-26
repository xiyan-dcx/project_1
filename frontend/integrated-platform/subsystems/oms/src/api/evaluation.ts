import { requestJson } from './client'
import type { AccuracyCount, EvaluationSuite, EvaluationSummary } from './types'

/** Offline accuracy from the scored experiment suites; it is not measured on live incidents. */
export function fetchEvaluation(): Promise<EvaluationSummary> {
  return requestJson<EvaluationSummary>('/api/evaluation')
}

export function accuracyPercent(count: AccuracyCount): number | null {
  return count.total > 0 ? Math.round((100 * count.correct) / count.total) : null
}

function sourceLabel(suite: EvaluationSuite): string {
  if (suite.sources.length === 1 && suite.sources[0] === 'real') return '真实'
  if (suite.sources.length === 1 && suite.sources[0] === 'mock') return '模拟'
  return ''
}

/** e.g. "E0 真实 2 次 · E1 模拟 20 次" */
export function evaluationBreakdown(summary: EvaluationSummary): string {
  return summary.suites
    .map((suite) => [suite.suite, sourceLabel(suite), `${Math.max(suite.root_cause.total, suite.primary_host.total)} 次`].filter(Boolean).join(' '))
    .join(' · ')
}
