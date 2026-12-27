export type Status = 'open' | 'assigned' | 'in_progress' | 'resolved' | 'closed'
export type Priority = 'P1' | 'P2' | 'P3' | 'P4'
export type SlaState = 'met' | 'breached' | 'pending'

export interface Ref { id: number; name: string }
export interface Page<T> { items: T[]; total: number; page: number; page_size: number }
export interface Compliance { met: number; breached: number; pending: number; percent: number | null }

export interface Meta {
  dataset: { synthetic: boolean; as_of: string; seed: number; generator_version: string; incident_count: number }
  database_backend: string
  database_is_fallback: boolean
  integration_mode: string
  categories: Ref[]
  services: Ref[]
  teams: Ref[]
}

export interface Count { key: string; label: string; count: number }
export interface TeamCompliance { team_id: number; team: string; response: Compliance; resolution: Compliance }
export interface Workload { engineer_id: number; name: string; team: string; level: string; active: number; resolved: number }
export interface VolumePoint { week_start: string; count: number; days: number }

export interface Dashboard {
  as_of: string
  kpis: {
    total_incidents: number
    open_incidents: number
    backlog: number
    resolved_incidents: number
    p1_p2_total: number
    p1_p2_active: number
    avg_elapsed_resolution_minutes: number | null
    median_elapsed_resolution_minutes: number | null
    avg_active_handling_minutes: number | null
    handling_recorded_count: number
    response_sla: Compliance
    resolution_sla: Compliance
    breached_incidents: number
  }
  volume_by_week: VolumePoint[]
  by_priority: Count[]
  by_category: Count[]
  by_service: Count[]
  by_status: Count[]
  team_sla: TeamCompliance[]
  engineer_workload: Workload[] | null
}

export interface IncidentSummary {
  number: string
  title: string
  status: Status
  priority: Priority
  category: string
  service: string
  team: string
  assignee: string | null
  opened_at: string
  resolution_due_at: string
  resolved_at: string | null
  elapsed_resolution_minutes: number | null
  response_sla: SlaState
  resolution_sla: SlaState
}

export interface IncidentDetail extends IncidentSummary {
  as_of: string
  description: string
  impact: string
  urgency: string
  initial_category: string
  service_id: number
  service_tier: number
  requester: string | null
  requester_department: string | null
  requester_office: string | null
  assigned_at: string | null
  first_responded_at: string | null
  closed_at: string | null
  response_due_at: string
  sla_calendar: string
  active_handling_minutes: number | null
  root_cause: string | null
  resolution_notes: string | null
  events: { event_type: string; occurred_at: string; actor: string | null; note: string }[]
  related: { number: string; title: string; status: Status; relation: 'duplicate_of' | 'duplicated_by' }[]
}

export interface ServiceSummary {
  id: number
  name: string
  kind: string
  tier: number
  category: string
  team: string
  total_incidents: number | null // null: outside your team access
  active_incidents: number | null
  resolution_sla: Compliance | null
}
export interface ServiceDetail extends ServiceSummary { depends_on: Ref[]; used_by: Ref[] }

export interface SlaReport {
  as_of: string
  response: Compliance
  resolution: Compliance
  by_priority: { priority: Priority; response_minutes: number; resolution_minutes: number; calendar: string; response: Compliance; resolution: Compliance }[]
  by_team: TeamCompliance[]
  by_month: { month: string; response: Compliance; resolution: Compliance }[]
  active_breached: number
}

export interface TeamSummary {
  id: number
  name: string
  description: string
  engineers: number
  active_incidents: number
  unassigned_incidents: number
  total_incidents: number
  response_sla: Compliance
  resolution_sla: Compliance
}
