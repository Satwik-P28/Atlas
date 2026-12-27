import { render, screen, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api'
import Filings from './Filings'

vi.mock('../api', () => ({
  api: {
    companies: vi.fn(),
    knowledgeSearch: vi.fn(),
    knowledgeUnit: vi.fn(),
    knowledgeClaim: vi.fn(),
  },
}))

const company = {
  issuer_id: 'ISS-1',
  legal_name: 'Filing Fixture Co',
  securities: [],
  evidence_count: 0,
  filing_count: 0,
}

const passage = {
  unit_id: 'UNIT-1',
  document_id: 'DOC-1',
  issuer_id: 'ISS-1',
  accession: '0000000077-24-000001',
  form_type: '10-K',
  is_amendment: false,
  section_path: 'Item 1A. Risk Factors',
  heading: 'Risk Factors',
  unit_kind: 'paragraph',
  excerpt: 'Customer concentration risk is material to our results.',
  char_start: 10,
  char_end: 90,
  availability_time: '2024-03-01T12:15:00Z',
  availability_precision: 'unknown',
  filed_date: '2024-03-01',
  acceptance_time: '2024-03-01T12:00:00Z',
  rights: 'public_domain',
  relevance: 2.5,
  resolve_original: 'https://www.sec.gov/Archives/0000000077-24-000001.htm',
  localization: 'exact-span',
}

function searchPayload(overrides: Record<string, unknown>) {
  return {
    schema: 'atlas.knowledge.engine.v1',
    query: 'customer concentration risk',
    count: 0,
    results: [],
    abstained: false,
    abstention_reason: null,
    excluded: { later_than_cutoff: 0 },
    latency_ms: 1,
    plan: {
      retriever: 'sqlite-fts5-bm25',
      policy: 'public_available',
      cutoff: null,
      issuer_id: 'ISS-1',
    },
    ...overrides,
  }
}

function renderPage(entry = '/filings') {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <Filings />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.companies).mockResolvedValue({ items: [company], count: 1 } as never)
})

describe('Filings page', () => {
  it('abstains for an unsupported question using the strict support policy', async () => {
    vi.mocked(api.knowledgeSearch).mockResolvedValue(
      searchPayload({
        query: "What is the chief executive's favourite colour?",
        count: 0,
        results: [],
        abstained: true,
        abstention_reason: 'query_term_absent_from_corpus',
      }) as never,
    )
    renderPage()
    await screen.findByRole('option', { name: 'Filing Fixture Co' })
    fireEvent.change(screen.getByPlaceholderText('e.g. customer concentration risk'), {
      target: { value: "What is the chief executive's favourite colour?" },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Search filings' }))

    expect(await screen.findByText(/No supported passage for this question/, {}, { timeout: 5000 })).toBeInTheDocument()
    expect(screen.queryByRole('listitem')).not.toBeInTheDocument()
    expect(api.knowledgeSearch).toHaveBeenCalledWith(
      expect.objectContaining({
        query: "What is the chief executive's favourite colour?",
        issuer_id: 'ISS-1',
        support_policy: 'strict',
      }),
    )
  }, 15000)

  it('still returns passages for a supported question', async () => {
    vi.mocked(api.knowledgeSearch).mockResolvedValue(
      searchPayload({ count: 1, results: [passage] }) as never,
    )
    renderPage()
    await screen.findByRole('option', { name: 'Filing Fixture Co' })
    fireEvent.click(screen.getByRole('button', { name: 'Search filings' }))

    expect(
      await screen.findByText(
        'Customer concentration risk is material to our results.',
        {},
        { timeout: 5000 },
      ),
    ).toBeInTheDocument()
    expect(api.knowledgeSearch).toHaveBeenCalledWith(
      expect.objectContaining({ query: 'customer concentration risk', support_policy: 'strict' }),
    )
  }, 15000)

  it('opens a linked answer passage on the filings page', async () => {
    vi.mocked(api.knowledgeUnit).mockResolvedValue({
      unit_id: 'UNIT-1',
      body: 'Customer concentration risk is material to our results.',
      char_start: 10,
      char_end: 90,
      section_path: 'Item 1A. Risk Factors',
      accession: '0000000077-24-000001',
      form_type: '10-K',
      availability_time: '2024-03-01T12:15:00Z',
      rights: 'public_domain',
      resolve_original: passage.resolve_original,
    } as never)
    renderPage('/filings?issuer=ISS-1&unit=UNIT-1')

    const linked = await screen.findByTestId('linked-passage')
    expect(linked).toHaveTextContent('Customer concentration risk is material to our results.')
    expect(linked).toHaveTextContent('Exact span 10–90')
    expect(api.knowledgeUnit).toHaveBeenCalledWith('UNIT-1')
  }, 15000)
})
