// Number and date formatting, British English conventions.

const nf = (d: number) => new Intl.NumberFormat('en-GB', { minimumFractionDigits: d, maximumFractionDigits: d })
const cache = new Map<number, Intl.NumberFormat>()
export function num(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '–'
  let f = cache.get(digits)
  if (!f) {
    f = nf(digits)
    cache.set(digits, f)
  }
  return f.format(v)
}

export function smart(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '–'
  const a = Math.abs(v)
  if (a === 0) return '0'
  // Whole numbers (period numbers, days, units, headcount) show no decimals, as in Excel's General format.
  if (a >= 1000 || Number.isInteger(v)) return num(v, 0)
  if (a >= 100) return num(v, 1)
  if (a >= 1) return num(v, 2)
  return num(v, 4)
}

export function money(v: number | null | undefined, currency = 'AUD', compact = false): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '–'
  if (compact) {
    const a = Math.abs(v)
    if (a >= 1e9) return `${currency} ${num(v / 1e9, 2)} bn`
    if (a >= 1e6) return `${currency} ${num(v / 1e6, 2)} m`
    if (a >= 1e3) return `${currency} ${num(v / 1e3, 1)} k`
  }
  return `${currency} ${num(v, 0)}`
}

export function pct(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '–'
  return `${v > 0 ? '+' : ''}${num(v, digits)}%`
}

export function when(iso: string | null | undefined): string {
  if (!iso) return '–'
  const d = new Date(iso)
  return d.toLocaleString('en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export function unitLabel(u: string): string {
  return u.replace(/\*\*2/g, '²').replace(/\*\*3/g, '³').replace(/\*/g, '·')
}
