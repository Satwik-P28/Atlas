import { describe, expect, it, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import Studio from './Studio'
import { api } from '../api'

vi.mock('../api', () => ({
  api: {
    companies: vi.fn(),
    valuationDefaults: vi.fn(),
    valuationDcf: vi.fn(),
    researchObjects: vi.fn(),
  },
}))

const mocked = api as unknown as {
  companies: ReturnType<typeof vi.fn>
  valuationDefaults: ReturnType<typeof vi.fn>
  valuationDcf: ReturnType<typeof vi.fn>
  researchObjects: ReturnType<typeof vi.fn>
}

const unresolvedStatus = {
  status: 'unresolved',
  reason_code: 'period_mismatch',
  reason: 'short-term borrowings are not reported at the requested period',
  value: null,
  evidence_derived: false,
  currency: 'USD',
  units: 'USD (one unit = one US dollar)',
  scale: 0,
}

describe('Studio unresolved debt handling', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocked.companies.mockResolvedValue({
      items: [{ issuer_id: 'ISS-CIK0000909832', legal_name: 'Costco Wholesale Corp', evidence_count: 10 }],
    })
    mocked.researchObjects.mockResolvedValue({ items: [], kinds: ['application'] })
    mocked.valuationDefaults.mockResolvedValue({
      defaults: {
        revenue: 500,
        operating_margin: 0.2,
        tax_rate: 0.21,
        da_pct_revenue: 0.04,
        capex_pct_revenue: 0.05,
        nwc_pct_revenue: 0.02,
        wacc: 0.09,
        terminal_growth: 0.025,
        cash: 50,
        debt: null,
        shares: 10,
        revenue_growth: [0.05, 0.05, 0.05, 0.04, 0.04],
        provenance: {},
        debt_status: unresolvedStatus,
      },
      debt: null,
      debt_status: unresolvedStatus,
    })
    mocked.valuationDcf.mockResolvedValue({
      outputs: { value_per_share: 12.34, equity_value: 123.4, enterprise_value: 123.4, pv_explicit: 100, pv_terminal: 23.4, fcff: [1, 2, 3, 4, 5] },
      audit: { formula: 'formula', evidence_ids: [], as_of: '2026-01-01T00:00:00Z' },
      assumptions: { debt: 123.456 },
    })
  })

  it('shows a blocking warning, leaves debt empty, labels a user assumption, and blocks again when cleared', async () => {
    render(<Studio />)
    const warning = await screen.findByTestId('studio-debt-warning')
    expect(warning.textContent).toMatch(/unresolved/i)
    expect(warning.textContent).toMatch(/period_mismatch/)
    const field = screen.getByTestId('studio-debt') as HTMLInputElement
    expect(field.value).toBe('')
    const runButton = screen.getByRole('button', { name: 'Run DCF' }) as HTMLButtonElement
    expect(runButton.disabled).toBe(true)

    fireEvent.change(field, { target: { value: '123456789' } })
    expect(await screen.findByTestId('studio-debt-assumption-note')).toHaveTextContent(
      /user-provided assumption/i,
    )
    expect(runButton.disabled).toBe(false)
    fireEvent.click(runButton)
    await waitFor(() => expect(mocked.valuationDcf).toHaveBeenCalledTimes(1))
    const request = mocked.valuationDcf.mock.calls[0][0] as {
      assumptions: Record<string, unknown>
    }
    expect(request.assumptions.debt).toBe(123456789)

    fireEvent.click(screen.getByTestId('studio-debt-clear'))
    expect(await screen.findByTestId('studio-debt-warning')).toHaveTextContent(/period_mismatch/)
    expect(field.value).toBe('')
    expect(runButton.disabled).toBe(true)
  })

  it('accepts an explicitly supplied zero only as a disclosed hypothetical assumption', async () => {
    render(<Studio />)
    await screen.findByTestId('studio-debt-warning')
    const field = screen.getByTestId('studio-debt') as HTMLInputElement
    fireEvent.change(field, { target: { value: '0' } })
    expect(await screen.findByTestId('studio-debt-assumption-note')).toHaveTextContent(
      /not a source-verified financial fact/i,
    )
    const runButton = screen.getByRole('button', { name: 'Run DCF' }) as HTMLButtonElement
    expect(runButton.disabled).toBe(false)
    fireEvent.click(runButton)
    await waitFor(() => expect(mocked.valuationDcf).toHaveBeenCalledTimes(1))
    const request = mocked.valuationDcf.mock.calls[0][0] as {
      assumptions: Record<string, unknown>
    }
    expect(request.assumptions.debt).toBe(0)
  })

  it('rejects a negative debt assumption and keeps execution blocked', async () => {
    render(<Studio />)
    await screen.findByTestId('studio-debt-warning')
    const field = screen.getByTestId('studio-debt') as HTMLInputElement
    fireEvent.change(field, { target: { value: '-5' } })
    expect(await screen.findByTestId('studio-debt-warning')).toHaveTextContent(
      /finite, non-negative/i,
    )
    expect((screen.getByRole('button', { name: 'Run DCF' }) as HTMLButtonElement).disabled).toBe(true)
  })
})
