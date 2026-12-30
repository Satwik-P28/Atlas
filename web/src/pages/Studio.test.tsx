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

const complete = { cash: 0, debt: 0, revenue: 100, shares: 20 }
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
  await screen.findByText('operating margin')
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
  await screen.findByText('operating margin')
  vi.mocked(api.valuationDefaults).mockRejectedValueOnce(new Error('Missing revenue'))
  fireEvent.change(screen.getByLabelText('Company'), { target: { value: 'B' } })
  await screen.findByText('Missing revenue')
  blocked()
  expect(screen.getByRole('spinbutton', { name: 'revenue' })).toHaveValue(null)
})
