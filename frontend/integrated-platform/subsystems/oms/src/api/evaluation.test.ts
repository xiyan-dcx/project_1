import { describe, expect, it } from 'vitest'
import { accuracyPercent, evaluationBreakdown } from './evaluation'
import type { EvaluationSuite } from './types'

function suite(overrides: Partial<EvaluationSuite>): EvaluationSuite {
  return {
    suite: 'E1', suite_id: 'E1', generated_at: null, sources: ['mock'],
    root_cause: { correct: 18, total: 20 }, primary_host: { correct: 20, total: 20 }, ...overrides,
  }
}

describe('evaluation summary', () => {
  it('rounds accuracy and has none without labelled runs', () => {
    expect(accuracyPercent({ correct: 20, total: 22 })).toBe(91)
    expect(accuracyPercent({ correct: 0, total: 0 })).toBeNull()
  })

  it('names each suite with its data source and run count', () => {
    const summary = {
      suites: [
        suite({ suite: 'E0', sources: ['real'], root_cause: { correct: 2, total: 2 }, primary_host: { correct: 2, total: 2 } }),
        suite({}),
        suite({ suite: 'E5', sources: ['mock', 'real'], root_cause: { correct: 1, total: 3 }, primary_host: { correct: 0, total: 0 } }),
      ],
      total: { root_cause: { correct: 21, total: 25 }, primary_host: { correct: 22, total: 22 } },
      warnings: [],
    }
    expect(evaluationBreakdown(summary)).toBe('E0 真实 2 次 · E1 模拟 20 次 · E5 3 次')
  })
})
