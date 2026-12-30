import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { api } from '../api'
import Studio from './Studio'

vi.mock('../api', () => ({
  api: {
    companies: async () => ({ items: [
      { issuer_id: 'A', legal_name: 'First', evidence_count: 2 },
      { issuer_id: 'B', legal_name: 'Second', evidence_count: 1 },
    ] }),
    researchObjects: async () => ({ items: [] }),
    valuationDefaults: vi.fn(),
    valuationDcf: vi.fn(),
  },
}))

const complete = { operating_margin: 0.18, tax_rate: 0.21, wacc: 0.09, terminal_growth: 0.025,
  da_pct_revenue: 0.04, capex_pct_revenue: 0.05, nwc_pct_revenue: 0.02,
  revenue_growth: [0.05, 0.05, 0.05, 0.04, 0.04], cash: 0, debt: 0, revenue: 100, shares: 20 }
const run = () => screen.getByRole('button', { name: 'Run DCF' })
function blocked() {
  expect(run()).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Scenarios + sensitivity' })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Solve implied growth' })).toBeDisabled()
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(api.valuationDefaults).mockResolvedValue({ defaults: complete })
})

it.each(['debt', 'cash', 'revenue', 'shares'])('keeps missing %s blank and blocks valuation', async (key) => {
  vi.mocked(api.valuationDefaults).mockResolvedValue({ defaults: { ...complete, [key]: null } })
  render(<Studio />)
  await screen.findByText(/Enter missing inputs/, {}, { timeout: 5000 })
  expect(screen.getByDisplayValue(key === 'shares' ? '100' : '20')).toBeEnabled()
  blocked()
  expect(screen.getByRole('spinbutton', { name: key })).toHaveValue(null)
  expect(screen.getByRole('status')).toHaveTextContent(key)
  fireEvent.click(run())
  expect(api.valuationDcf).not.toHaveBeenCalled()
})

it('preserves explicit zeros, blocks a cleared field and sends only explicit inputs', async () => {
  render(<Studio />)
  await waitFor(() => expect(run()).toBeEnabled())
  const debt = await screen.findByRole('spinbutton', { name: 'debt' })
  expect(debt).toHaveValue(0)
  fireEvent.change(debt, { target: { value: '' } })
  blocked()
  fireEvent.change(debt, { target: { value: '0' } })
  fireEvent.change(screen.getByRole('spinbutton', { name: 'revenue' }), { target: { value: '0' } })
  fireEvent.click(run())
  await waitFor(() => expect(api.valuationDcf).toHaveBeenCalledWith(expect.objectContaining({
    assumptions: expect.objectContaining({ ...complete, revenue: 0 }),
  })))
})

it('cannot run with the last issuer’s defaults when loading fails', async () => {
  render(<Studio />)
  await screen.findByDisplayValue('100', {}, { timeout: 5000 })
  expect(run()).toBeEnabled()
  vi.mocked(api.valuationDefaults).mockRejectedValueOnce(new Error('Missing revenue'))
  fireEvent.change(screen.getByLabelText('Company'), { target: { value: 'B' } })
  await screen.findByText('Missing revenue')
  blocked()
  expect(screen.getByRole('spinbutton', { name: 'revenue' })).toHaveValue(null)
})

it.each(['', '3,,5', 'oops', '2, '])('blocks incomplete growth %j', async (growth) => {
  render(<Studio />)
  await screen.findByDisplayValue('5.00, 5.00, 5.00, 4.00, 4.00')
  await waitFor(() => expect(run()).toBeEnabled())
  const input = screen.getByDisplayValue('5.00, 5.00, 5.00, 4.00, 4.00')
  fireEvent.change(input, { target: { value: growth } })
  blocked()
  fireEvent.change(input, { target: { value: '0' } })
  expect(run()).toBeEnabled()
})

it.each([[null], [[]], [[0.05, null]]])('resets missing growth after issuer change (%j)', async (growth) => {
  vi.mocked(api.valuationDefaults).mockResolvedValueOnce({ defaults: { ...complete, revenue_growth: [0.12] } })
    .mockResolvedValueOnce({ defaults: { ...complete, revenue_growth: growth, revenue: 777 } })
  render(<Studio />)
  await screen.findByDisplayValue('12.00', {}, { timeout: 5000 })
  fireEvent.change(screen.getByLabelText('Company'), { target: { value: 'B' } })
  await screen.findByDisplayValue('777', {}, { timeout: 5000 })
  blocked()
})

it.each(['operating_margin', 'wacc', 'tax_rate', 'da_pct_revenue', 'capex_pct_revenue',
  'nwc_pct_revenue', 'terminal_growth'])('requires an explicit %s when missing', async key => {
  vi.mocked(api.valuationDefaults).mockResolvedValue({ defaults: { ...complete, [key]: null } })
  render(<Studio />)
  await screen.findByDisplayValue('100', {}, { timeout: 5000 })
  blocked()
  expect(screen.getByRole('spinbutton', { name: key.replaceAll('_', ' ') })).toHaveValue(null)
})

it('clears a reverse target when issuer changes', async () => {
  render(<Studio />)
  await screen.findByDisplayValue('100', {}, { timeout: 5000 })
  const target = screen.getByPlaceholderText('Observed price')
  fireEvent.change(target, { target: { value: '150' } })
  fireEvent.change(screen.getByLabelText('Company'), { target: { value: 'B' } })
  await waitFor(() => expect(target).toHaveValue(''))
})
