import { describe, expect, it } from 'vitest'
import {
  changedAssumptions, dcfFields, growthText, missingFields, parseField, parseGrowth,
} from './dcfInputs'

const DEFAULTS = {
  revenue: 100, operating_margin: 0.2, tax_rate: 0.21, da_pct_revenue: 0.04,
  capex_pct_revenue: 0.05, nwc_pct_revenue: 0.02, wacc: 0.09, terminal_growth: 0.025,
  cash: 5, debt: 10, shares: 10, revenue_growth: [0.0412345, 0.0412345], horizon: 2,
}

describe('Studio DCF inputs', () => {
  it.each(['operating_margin', 'debt', 'cash', 'capex_pct_revenue', 'shares', 'revenue'])(
    'leaves a missing %s blank and blocks the run', (key) => {
      const defaults = { ...DEFAULTS, [key]: null }
      const fields = dcfFields(defaults)
      expect(fields[key]).toBeNull()
      expect(missingFields(fields, growthText(defaults))).toEqual([key])
      expect(changedAssumptions(fields, growthText(defaults), defaults)).toEqual({})
    })

  it('treats a missing growth rate the same way', () => {
    const defaults = { ...DEFAULTS, revenue_growth: null }
    expect(growthText(defaults)).toBe('')
    expect(missingFields(dcfFields(defaults), '')).toEqual(['revenue_growth'])
  })

  it('keeps a reported zero as a figure', () => {
    const defaults = { ...DEFAULTS, debt: 0 }
    expect(missingFields(dcfFields(defaults), growthText(defaults))).toEqual([])
  })

  it('sends nothing the user did not change', () => {
    expect(changedAssumptions(dcfFields(DEFAULTS), growthText(DEFAULTS), DEFAULTS)).toEqual({})
  })

  it('sends what the user changed or supplied, zero included', () => {
    const defaults = { ...DEFAULTS, debt: null }
    const fields = { ...dcfFields(defaults), debt: 0, wacc: 0.08 }
    expect(changedAssumptions(fields, '5, 4, 3', defaults)).toEqual({
      debt: 0, wacc: 0.08, revenue_growth: [0.05, 0.04, 0.03], horizon: 3,
    })
  })

  it('does not read an empty or unfinished entry as zero', () => {
    expect([parseField(''), parseField('  '), parseField('abc'), parseField('0')]).toEqual([null, null, null, 0])
    expect([parseGrowth(''), parseGrowth('5, , 4'), parseGrowth('5, x')]).toEqual([null, null, null])
  })
})
