import { useApi } from '../api'
import { BarList, ComplianceDots, VolumeChart } from '../charts'
import { Async, Figure, PageHeader, Panel } from '../components'
import { compliancePercent, formatDay, formatMinutes, formatNumber, formatPercent } from '../format'
import type { Count, Dashboard as Data } from '../types'

const PRIORITY_COLORS: Record<string, string> = { P1: 'var(--p1)', P2: 'var(--p2)', P3: 'var(--p3)', P4: 'var(--p4)' }

const countTable = (label: string, items: Count[]) => ({ head: [label, 'Incidents'], rows: items.map((i) => [i.label, i.count]) })

export default function Dashboard() {
  const state = useApi<Data>('/dashboard')
  return (
    <>
      <PageHeader title="Executive dashboard" asOf={state.data?.as_of} />
      <Async state={state}>
        {({ kpis, ...data }) => (
          <>
            <section className="board" aria-label="Workload">
              <h2>Workload</h2>
              <div className="figures">
                <Figure label="Total incidents" value={formatNumber(kpis.total_incidents)} detail="Last 180 days" to="/incidents" />
                <Figure label="Open incidents" value={formatNumber(kpis.open_incidents)} detail="New and unassigned" to="/incidents?status=open" />
                <Figure label="Incident backlog" value={formatNumber(kpis.backlog)} detail="Open, assigned or in progress" to="/incidents?status=active" />
                <Figure label="P1 and P2 incidents" value={formatNumber(kpis.p1_p2_total)} detail={`${kpis.p1_p2_active} still active`} to="/incidents?priority=high" />
                <Figure label="Resolved incidents" value={formatNumber(kpis.resolved_incidents)} detail="Resolved or closed" to="/incidents?status=done" />
              </div>
            </section>
            <section className="board" aria-label="Service levels">
              <h2>Service levels</h2>
              <div className="figures">
                <Figure label="First-response SLA" value={compliancePercent(kpis.response_sla)} detail={`${formatNumber(kpis.response_sla.breached)} missed, ${kpis.response_sla.pending} running`} to="/sla" />
                <Figure label="Resolution SLA" value={compliancePercent(kpis.resolution_sla)} detail={`${formatNumber(kpis.resolution_sla.breached)} missed, ${kpis.resolution_sla.pending} running`} to="/sla" />
                <Figure label="SLA breaches" value={formatNumber(kpis.breached_incidents)} detail="Incidents missing either target" to="/incidents?sla=breached" alert={kpis.breached_incidents > 0} />
                <Figure label="Average elapsed resolution time" value={formatMinutes(kpis.avg_elapsed_resolution_minutes)} detail={`Median ${formatMinutes(kpis.median_elapsed_resolution_minutes)}. Includes waiting.`} />
                <Figure label="Average hands-on time" value={formatMinutes(kpis.avg_active_handling_minutes)} detail={`Synthetic field, ${formatNumber(kpis.handling_recorded_count)} records. Not a savings measure.`} />
              </div>
            </section>

            <div className="grid-2">
              <Panel
                wide title="Incident volume over time" note="Opened per week. Hollow points are part weeks."
                table={{ head: ['Week starting', 'Days', 'Incidents'], rows: data.volume_by_week.map((p) => [formatDay(p.week_start), p.days, p.count]) }}
              >
                <VolumeChart points={data.volume_by_week} />
              </Panel>
              <Panel title="Incidents by priority" table={countTable('Priority', data.by_priority)}>
                <BarList bars={data.by_priority.map((c) => ({ key: c.key, label: c.label, value: c.count, color: PRIORITY_COLORS[c.key], to: `/incidents?priority=${c.key}` }))} />
              </Panel>
              <Panel title="Incident status distribution" table={countTable('Status', data.by_status)}>
                <BarList bars={data.by_status.map((c) => ({ key: c.key, label: c.label, value: c.count, to: `/incidents?status=${c.key}` }))} />
              </Panel>
              <Panel title="Incidents by category" table={countTable('Category', data.by_category)}>
                <BarList bars={data.by_category.map((c) => ({ key: c.key, label: c.label, value: c.count }))} />
              </Panel>
              <Panel title="Incidents by affected service" note="Ten services with the most incidents." table={countTable('Service', data.by_service)}>
                <BarList bars={data.by_service.map((c) => ({ key: c.key, label: c.label, value: c.count, to: `/incidents?service_id=${c.key}` }))} />
              </Panel>
              <Panel
                title="SLA compliance by support team" note="First response / resolution."
                table={{ head: ['Team', 'First response', 'Resolution'], rows: data.team_sla.map((t) => [t.team, formatPercent(t.response.percent), formatPercent(t.resolution.percent)]) }}
              >
                <ComplianceDots rows={data.team_sla} />
              </Panel>
              {data.engineer_workload && ((workload) => (
              <Panel
                title="Engineer workload" note="Fifteen engineers with the most active incidents."
                table={{ head: ['Engineer', 'Team', 'Active', 'Resolved'], rows: workload.map((w) => [w.name, w.team, w.active, w.resolved]) }}
              >
                <BarList bars={workload.map((w) => ({ key: String(w.engineer_id), label: w.name, value: w.active, detail: `${w.team}, ${w.level}`, to: `/incidents?assignee_id=${w.engineer_id}&status=active` }))} />
              </Panel>
              ))(data.engineer_workload)}
            </div>
          </>
        )}
      </Async>
    </>
  )
}
