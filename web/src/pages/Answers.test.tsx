import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api'
import Answers from './Answers'

vi.mock('../api', () => {
  class ApiError extends Error {
    status: number
    code: string
    context: unknown
    constructor(status: number, code: string, message: string, context: unknown = {}) {
      super(message)
      this.status = status
      this.code = code
      this.context = context
    }
  }
  return {
    ApiError,
    api: {
      companies: vi.fn(),
      answerConcepts: vi.fn(),
      resolveAnswer: vi.fn(),
      answerCertificate: vi.fn(),
      verifyCertificate: vi.fn(),
    },
  }
})

const demoCompany = {
  issuer_id: 'ISS-CIK0001900003',
  legal_name: 'Atlas Demonstration Industries, Inc. (synthetic)',
  securities: [],
  evidence_count: 0,
  filing_count: 0,
}
const appleCompany = {
  issuer_id: 'ISS-CIK0000320193',
  legal_name: 'Apple Inc.',
  securities: [],
  evidence_count: 0,
  filing_count: 0,
}

const resolution = {
  question: {
    issuer_id: 'ISS-CIK0001900003',
    concept: 'gross_profit',
    period: '2023',
    as_of: '2024-02-15T21:45:00Z',
    scope: 'consolidated',
  },
  resolution: {
    status: 'resolved',
    concept: 'gross_profit',
    period: '2023',
    reason: null,
    candidates: [],
    score: 1,
    resolver_version: 'test',
    xbrl_status: 'not_xbrl',
    cell: null,
  },
  resolver: { version: 'test', xbrl_status: 'not_xbrl' },
  answer: {
    outcome: 'answered',
    value: '21690',
    unit: 'USD',
    formula: 'net_sales - cost_of_sales',
    limitations: ['synthetic fixture'],
  },
  evidence: {
    document_id: 'DOC-1cc9ee8308af4d86',
    accession: '0000000000-24-000900',
    table_id: 'TAB-1',
    unit_id: 'UNIT-1',
    cell_id: 'CELL-1ee48c5fbd5816cf',
    row: 3,
    column: 2,
    row_label: 'Gross profit',
    column_label: '2023',
    statement_title: 'Consolidated statements of income',
    statement_family: 'income',
    entity_scope: 'consolidated',
    period: '2023',
    currency: 'USD',
    scale: 6,
    raw: '21,690',
    value: '21690',
    source_table_sha256: 'abc',
    rights: 'project_authored',
    rationale: null,
  },
  availability: {
    availability_time: '2024-02-15T21:45:00Z',
    availability_precision: 'unknown',
    is_estimated: true,
    note: 'modelled upper bound on public release',
  },
  semantics: {
    verified_but_not_proven_correct: true,
    note: 'the arithmetic is checked; the interpretation remains the analyst judgement',
  },
}

const certificate = {
  ...resolution,
  schema: 'atlas.research_certificate.v1',
  certificate: {
    certificate_version: '1',
    certificate_fingerprint: '868661abcdef1234567890',
    input_bindings: [
      {
        row_label: 'Gross profit',
        column_label: '2023',
        cell_id: 'CELL-1ee48c5fbd5816cf',
        period: '2023',
        currency: 'USD',
        scale: 6,
        availability_precision: 'unknown',
        availability_is_estimated: true,
      },
    ],
    limitations: ['synthetic fixture'],
  },
}

function renderPage(entry = '/answers?concept=gross_profit') {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <Answers />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.companies).mockResolvedValue({ items: [demoCompany, appleCompany], count: 2 } as never)
  vi.mocked(api.answerConcepts).mockResolvedValue({
    items: [
      {
        key: 'gross_profit',
        aliases: ['Gross profit'],
        statement: 'Income statement',
        kind: 'flow',
        segment_sensitive: false,
      },
    ],
    count: 1,
    policy: 'test',
  } as never)
  vi.mocked(api.resolveAnswer).mockResolvedValue(resolution as never)
  vi.mocked(api.answerCertificate).mockResolvedValue(certificate as never)
  vi.mocked(api.verifyCertificate).mockResolvedValue({
    report: {
      level: 'arithmetic_only',
      status: 'ARITHMETIC_VERIFIED',
      recomputed_value: '21690.00',
      checks: [{ check: 'arithmetic', passed: true, detail: 'recomputed from bound cells' }],
      reasons: [],
    },
    note: 'internal consistency only',
  } as never)
})

describe('Answers page', () => {
  it('clears every stale result when an input changes and marks synthetic documents', async () => {
    renderPage()
    const period = await screen.findByPlaceholderText('e.g. 2023')
    await waitFor(() => expect(api.companies).toHaveBeenCalled())
    fireEvent.change(period, { target: { value: '2023' } })

    fireEvent.click(screen.getByRole('button', { name: 'Resolve answer' }))
    expect(await screen.findByText(/21690 USD/)).toBeInTheDocument()
    const banner = await screen.findByTestId('synthetic-banner')
    expect(banner).toHaveTextContent('Synthetic demonstration document. Every figure is invented.')

    const links = screen.getAllByRole('link', {
      name: /0000000000-24-000900|CELL-1ee48c5fbd5816cf|DOC-1cc9ee8308af4d86/,
    })
    expect(links).toHaveLength(3)
    for (const link of links) {
      expect(link).toHaveAttribute(
        'href',
        '/filings?issuer=ISS-CIK0001900003&unit=UNIT-1',
      )
    }

    fireEvent.click(screen.getByRole('button', { name: 'Build certificate' }))
    expect(await screen.findByText(/Fingerprint 868661/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Verify independently' }))
    expect(await screen.findByText(/ARITHMETIC_VERIFIED/)).toBeInTheDocument()
    expect(screen.getByText(/Recomputed 21690\.00/)).toBeInTheDocument()

    fireEvent.change(screen.getByRole('combobox', { name: /Company/i }), {
      target: { value: appleCompany.issuer_id },
    })

    expect(screen.queryByText(/Fingerprint 868661/)).not.toBeInTheDocument()
    expect(screen.queryByText(/ARITHMETIC_VERIFIED/)).not.toBeInTheDocument()
    expect(screen.queryByText(/Recomputed 21690\.00/)).not.toBeInTheDocument()
    expect(screen.queryByText(/21690 USD/)).not.toBeInTheDocument()
    expect(screen.queryByTestId('synthetic-banner')).not.toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('validates the period as a year without sending a refusal request', async () => {
    renderPage()
    const period = await screen.findByPlaceholderText('e.g. 2023')
    await waitFor(() => expect(api.companies).toHaveBeenCalled())
    fireEvent.change(period, { target: { value: 'abc' } })

    expect(await screen.findByText('Enter a year, e.g. 2023')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Resolve answer' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Build certificate' })).toBeDisabled()
    expect(api.resolveAnswer).not.toHaveBeenCalled()
    expect(api.answerCertificate).not.toHaveBeenCalled()
    expect(screen.queryByText(/No unique verified cell/i)).not.toBeInTheDocument()
  })
})
