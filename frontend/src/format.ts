import type { Compliance, Status } from './types'

const dateTime = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'UTC' })
const day = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })
const month = new Intl.DateTimeFormat('en-GB', { month: 'short', year: 'numeric', timeZone: 'UTC' })

export const formatDateTime = (value: string | null) => (value ? `${dateTime.format(new Date(value))} UTC` : 'Not yet')
export const formatDay = (value: string) => day.format(new Date(value))
export const formatMonth = (value: string) => month.format(new Date(`${value}-01T00:00:00Z`))
export const formatNumber = (value: number) => value.toLocaleString('en-GB')
export const formatPercent = (value: number | null) => (value === null ? 'No data' : `${value.toFixed(1)}%`)
export const compliancePercent = (value: Compliance) => formatPercent(value.percent)

export function formatMinutes(value: number | null): string {
  if (value === null) return 'Not recorded'
  if (value < 60) return `${Math.round(value * 10) / 10} min`
  if (value < 1440) return `${Math.floor(value / 60)} h ${Math.round(value % 60)} min`
  return `${Math.floor(value / 1440)} d ${Math.floor((value % 1440) / 60)} h`
}

export const STATUS_LABELS: Record<Status, string> = {
  open: 'Open',
  assigned: 'Assigned',
  in_progress: 'In progress',
  resolved: 'Resolved',
  closed: 'Closed',
}
