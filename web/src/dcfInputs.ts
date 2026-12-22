/**
 * Studio's DCF form.
 *
 * A figure the filings do not give arrives from the API as null. It stays blank here until the
 * user enters one: a stand-in sent with the request would look like the user's own choice and
 * would get past the server's refusal.
 */
export const DCF_FIELDS = [
  'revenue', 'operating_margin', 'tax_rate', 'da_pct_revenue', 'capex_pct_revenue',
  'nwc_pct_revenue', 'wacc', 'terminal_growth', 'cash', 'debt', 'shares',
] as const

export type DcfFields = Record<string, number | null>
type Defaults = Record<string, unknown> | null | undefined

const asNumber = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) ? value : null

export function dcfFields(values: Defaults): DcfFields {
  return Object.fromEntries(DCF_FIELDS.map((key) => [key, asNumber(values?.[key])]))
}

/** The text of a number box, as a value. An empty or unfinished entry is not zero. */
export function parseField(text: string): number | null {
  return text.trim() === '' ? null : asNumber(Number(text))
}

export function growthText(values: Defaults): string {
  const rates = values?.revenue_growth
  return Array.isArray(rates) ? rates.map((rate) => (Number(rate) * 100).toFixed(2)).join(', ') : ''
}

/** Growth rates per year, or null when the text is empty or any entry is not a number. */
export function parseGrowth(text: string): number[] | null {
  const rates = text.split(',').map((part) => parseField(part))
  return rates.every((rate) => rate !== null) ? rates.map((rate) => (rate as number) / 100) : null
}

export function missingFields(fields: DcfFields, growth: string): string[] {
  const missing: string[] = DCF_FIELDS.filter((key) => fields[key] === null)
  return parseGrowth(growth) === null ? ['revenue_growth', ...missing] : missing
}

/**
 * Only what the user changed. The server fills the rest from the same defaults, at full precision,
 * and records each one as reported, standing or chosen by the user.
 */
export function changedAssumptions(
  fields: DcfFields, growth: string, defaults: Defaults,
): Record<string, number | number[]> {
  const changed: Record<string, number | number[]> = {}
  for (const key of DCF_FIELDS) {
    const value = fields[key]
    if (value !== null && value !== asNumber(defaults?.[key])) changed[key] = value
  }
  const rates = parseGrowth(growth)
  if (rates && growth !== growthText(defaults)) {
    changed.revenue_growth = rates
    changed.horizon = rates.length
  }
  return changed
}
