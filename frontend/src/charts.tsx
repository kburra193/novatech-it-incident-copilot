import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Empty } from './components'
import { formatDay, formatNumber, formatPercent } from './format'
import type { TeamCompliance, VolumePoint } from './types'

export interface Bar { key: string; label: string; value: number; color?: string; to?: string; detail?: string; display?: string }

/** Horizontal bars with the value written at the end of each. */
export function BarList({ bars, max: scale }: { bars: Bar[]; max?: number }) {
  const max = scale ?? Math.max(0, ...bars.map((b) => b.value))
  if (max === 0) return <Empty>No incidents to chart.</Empty>
  return (
    <ul className="bars">
      {bars.map((bar) => {
        const row = (
          <>
            <span className="bar-label">{bar.label}</span>
            <span className="bar-track">
              {bar.value > 0 && <span className="bar-fill" style={{ width: `${(bar.value / max) * 100}%`, background: bar.color }} />}
            </span>
            <span className="bar-value">{bar.display ?? formatNumber(bar.value)}</span>
          </>
        )
        const title = `${bar.label}: ${bar.display ?? formatNumber(bar.value)}${bar.detail ? `. ${bar.detail}` : ''}`
        return <li key={bar.key} title={title}>{bar.to ? <Link to={bar.to}>{row}</Link> : <div>{row}</div>}</li>
      })}
    </ul>
  )
}

function useWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const element = ref.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return [ref, width] as const
}

export function VolumeChart({ points }: { points: VolumePoint[] }) {
  const [ref, width] = useWidth()
  const [active, setActive] = useState<number | null>(null)
  const height = 210
  const left = 40
  const bottom = 24
  const max = Math.max(10, ...points.map((p) => p.count))
  const top = Math.ceil(max / 50) * 50
  const x = (i: number) => left + (i / Math.max(1, points.length - 1)) * (width - left - 12)
  const y = (v: number) => 8 + (1 - v / top) * (height - bottom - 8)
  const full = points.map((p, i) => ({ p, i })).filter(({ p }) => p.days === 7)
  const path = full.map(({ p, i }, n) => `${n ? 'L' : 'M'}${x(i)},${y(p.count)}`).join('')
  const step = Math.ceil(points.length / Math.max(2, Math.floor(width / 90)))
  const point = active === null ? null : points[active]

  if (!points.length) return <Empty>No incidents to chart.</Empty>
  return (
    <div ref={ref} className="chart">
      {width > 0 && (
        <svg
          width={width} height={height} tabIndex={0} role="img"
          aria-label="Incidents opened per week. Use left and right arrow keys to read values."
          onPointerMove={(e) => {
            const offset = e.clientX - e.currentTarget.getBoundingClientRect().left
            const i = Math.round(((offset - left) / (width - left - 12)) * (points.length - 1))
            setActive(Math.min(points.length - 1, Math.max(0, i)))
          }}
          onPointerLeave={() => setActive(null)}
          onBlur={() => setActive(null)}
          onKeyDown={(e) => {
            if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
            e.preventDefault()
            const next = (active ?? points.length - 1) + (e.key === 'ArrowLeft' ? -1 : 1)
            setActive(Math.min(points.length - 1, Math.max(0, next)))
          }}
        >
          {[0, top / 2, top].map((v) => (
            <g key={v}>
              <line x1={left} x2={width - 12} y1={y(v)} y2={y(v)} className="grid" />
              <text x={left - 8} y={y(v) + 4} textAnchor="end">{v}</text>
            </g>
          ))}
          {points.map((p, i) => i % step === 0 && (
            <text key={p.week_start} x={x(i)} y={height - 6} textAnchor={i === 0 ? 'start' : 'middle'}>{formatDay(p.week_start)}</text>
          ))}
          <path d={path} className="line" />
          {points.map((p, i) => p.days < 7 && <circle key={p.week_start} cx={x(i)} cy={y(p.count)} r={4} className="partial" />)}
          {point && active !== null && (
            <g>
              <line x1={x(active)} x2={x(active)} y1={8} y2={height - bottom} className="crosshair" />
              <circle cx={x(active)} cy={y(point.count)} r={4.5} className="marker" />
            </g>
          )}
        </svg>
      )}
      {point && active !== null && (
        <div className="tooltip" style={{ left: Math.min(x(active) + 8, width - 170), top: 8 }}>
          <strong>{point.count} incidents</strong>
          <span>Week of {formatDay(point.week_start)}{point.days < 7 ? `, ${point.days} days only` : ''}</span>
        </div>
      )}
    </div>
  )
}

/** Dot plot: compliance values sit close together, so the axis need not start at zero. */
export function ComplianceDots({ rows }: { rows: TeamCompliance[] }) {
  const values = rows.flatMap((r) => [r.response.percent, r.resolution.percent]).filter((v): v is number => v !== null)
  if (!values.length) return <Empty>No completed SLA clocks yet.</Empty>
  const floor = Math.max(0, Math.floor((Math.min(...values) - 1) / 5) * 5)
  const position = (v: number) => `${((v - floor) / (100 - floor || 1)) * 100}%`
  return (
    <div className="dots">
      <div className="legend">
        <span><i className="swatch s1" /> First response</span>
        <span><i className="swatch s2 square" /> Resolution</span>
      </div>
      <ul>
        {rows.map((row) => (
          <li key={row.team_id} title={`${row.team}: first response ${formatPercent(row.response.percent)}, resolution ${formatPercent(row.resolution.percent)}`}>
            <span className="bar-label">{row.team}</span>
            <span className="dot-track">
              {row.response.percent !== null && <i className="dot s1" style={{ left: position(row.response.percent) }} />}
              {row.resolution.percent !== null && <i className="dot s2 square" style={{ left: position(row.resolution.percent) }} />}
            </span>
            <span className="dot-values">{formatPercent(row.response.percent)} / {formatPercent(row.resolution.percent)}</span>
          </li>
        ))}
      </ul>
      <div className="dot-axis"><span>{floor}%</span><span>100%</span></div>
    </div>
  )
}
