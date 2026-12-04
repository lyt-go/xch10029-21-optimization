/** 覆盖筛选 / 演练补招工作台接口封装。 */
import { fetchJson, request } from './client'

export interface CoverageRule {
  code: string
  title: string
  detail: string
}

export interface CoverageEntry {
  entry_id: string
  list_id: string
  scope_doc_no: string
  activity_ref: string
  person_code: string
  name: string
  group_type: string
  class_name?: string
  school?: string
  village?: string
  original_wait_no: string
  wait_seq: number
  never_reason: string
  verified: boolean
  notify_state: string
  notification_no: string | null
  bus_id: string | null
  batch_id: string | null
  notified_at: string | null
  conflict: string | null
  coverage: {
    covered_by_checkin: boolean
    unique_checkins: { checkin_no: string; checkin_time?: string; kind?: string; source?: string }[]
    merged_duplicate_checkins: string[]
    ignored_checkins: { checkin_no: string; hazard_point: string; activity_ref: string; ignore_reason: string }[]
  }
  notifications: { notification_no: string; bus_id?: string; sent_at?: string; status: string; original_wait_no?: string }[]
  already_notified: boolean
  actionable: boolean
  coverage_state: string
}

export interface CoverageGroup {
  list_id: string
  list_name: string
  group_type: string
  class_name?: string
  school?: string
  village?: string
  teacher?: string
  verified: boolean
  verify_status?: string
  entries: CoverageEntry[]
  pending_count: number
  notified_count: number
  covered_count: number
}

export interface NotificationRecord {
  notification_no: string
  activity_ref: string
  kind: string
  status: string
  real_notice: boolean
  person_code: string
  name: string
  group_type: string
  class_name?: string
  scope_doc_no: string
  list_id: string
  entry_id: string
  original_wait_no: string
  bus_id: string
  bus_name: string
  batch_id: string
  channel: string
  sent_at: string
  sender: string
  operator: string
  usage_snapshot: Record<string, unknown>
  basis: Record<string, unknown>
  waitlist_route?: string
  waitlist_transfer?: {
    original_wait_no: string
    from_bus_id: string
    to_bus_id: string
    rule: string
  }
  immutable: boolean
}

export interface BusView {
  bus_id: string
  name: string
  alias?: string
  shift?: string
  seat_quota?: number
  seat_capacity?: number
  seat_quota_note?: string
  capacity_confirmed?: boolean
  capacity_confirmed_by?: string
  capacity_confirmed_at?: string
  escort_teacher?: string
  escort_role?: string
  class_name?: string
  driver?: string
  vehicle_no?: string
  arranged_at?: string
  status: string
  note?: string
  accounting: {
    quota?: number
    notified_seats: number
    hold_seats: number
    free_seats?: number
    available_for_supplement?: number
  }
  notifications: NotificationRecord[]
  seat_holds: { hold_id: string; seats: number; purpose: string; status: string; note?: string }[]
  verifications: VerificationRecord[]
  receipt_checks: ReceiptCheck[]
  school_receipts: NotificationRecord[]
  resident_receipts: NotificationRecord[]
  latest_confirm: VerificationRecord | null
  latest_receipt_check: ReceiptCheck | null
}

export interface VerificationRecord {
  verification_id: string
  kind: 'confirm' | 'receipt_check'
  bus_id: string
  bus_name: string
  at: string
  operator: string
  finding?: string
  conclusion?: string
  note?: string
  school_received_count?: number
  school_persons?: { name: string; person_code: string; original_wait_no: string; notification_no: string }[]
  resident_received_count?: number
  seat_accounting?: Record<string, number | string[]>
  evidence_notification_nos?: string[]
  next_action?: string
  check_id?: string
  actual_received_count?: number
  persons?: ReceiptPerson[]
  within_capacity?: boolean
  checked_at?: string
}

export interface ReceiptPerson {
  name: string
  person_code: string
  group_type: string
  class_name?: string
  original_wait_no?: string
  entry_id: string
  notification_no: string
  sent_at?: string
  channel?: string
  basis_doc?: string
}

export interface ReceiptCheck {
  check_id?: string
  kind?: string
  bus_id: string
  bus_name: string
  alias?: string
  escort_teacher?: string
  capacity?: number
  actual_received_count: number
  persons: ReceiptPerson[]
  within_capacity: boolean
  checked_at: string
  operator?: string
}

export interface CoverageEvent {
  event_id: string
  at: string
  type: string
  title: string
  detail: string
}

export interface EducationBatchView {
  activity_ref: string
  raw_rows: number
  unique_persons: number
  duplicate_rows_removed: number
  batches: {
    batch_id: string
    batch_name: string
    audience: string
    status: string
    members: { person_code: string; name: string; group_type: string; class_name?: string; village?: string }[]
    member_count: number
  }[]
  batch_overlaps: { person_code: string; name: string; batches: string[] }[]
  note: string
}

export interface CoverageState {
  ok: boolean
  rules: CoverageRule[]
  workspace: {
    filter_version: string
    scope_docs: Record<string, unknown>[]
    events: CoverageEvent[]
    [key: string]: unknown
  }
  drill: Record<string, string> | null
  education: Record<string, string> | null
  drill_view: {
    activity_ref: string
    hazard_point: string
    scope_doc: { scope_doc_no: string; title: string; verified: boolean; verifier: string; verified_at: string } | null
    groups: CoverageGroup[]
    pending_count: number
    scope_total: number
    already_notified_count: number
    covered_outside_scope: {
      person_code: string
      name: string
      group_type: string
      unique_checkins: string[]
      late_checkins: string[]
      merged_duplicates: string[]
      decision: string
    }[]
    checkin_audit: {
      raw_checkin_rows: number
      scope_checkin_rows: number
      unique_actual_checkins: number
      unique_persons: number
      merged_duplicates: { checkin_no: string; person_code: string; name: string }[]
      late_checkins: { checkin_no: string; person_code: string; name: string; checkin_time?: string }[]
      cross_hp_ignored: { checkin_no: string; person_code: string; name: string; hazard_point: string; activity_ref: string }[]
    }
    name_guards: { name: string; rule: string; distinct_persons: unknown[] }[]
    message: string
  }
  education_view: EducationBatchView | null
  checkin_audit: CoverageState['drill_view']['checkin_audit']
  name_guards: CoverageState['drill_view']['name_guards']
  buses: BusView[]
  school_batch: {
    batch_id: string
    list_id: string
    entry_ids: string[]
    status: string
    bus_id: string | null
    notification_nos: string[]
    note: string
  } | null
  events: CoverageEvent[]
  stats: {
    scope_entries_total: number
    school_pending: number
    resident_notified: number
    notifications_total: number
    checkins_total: number
  }
}

export interface ActionResult {
  ok: boolean
  message: string
  [key: string]: unknown
}

export async function loadCoverageState(): Promise<CoverageState> {
  return fetchJson<CoverageState>('/api/coverage/state')
}

async function postAction(path: string, body: Record<string, unknown>): Promise<ActionResult> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  const payload = (await response.json().catch(() => ({}))) as ActionResult & { detail?: string }
  if (!response.ok) {
    throw new Error(payload.detail || `接口返回 ${response.status}，操作未完成`)
  }
  return payload
}

export async function confirmBus(busId: string, operator = '王监测'): Promise<ActionResult> {
  return postAction(`/api/coverage/buses/${encodeURIComponent(busId)}/confirm`, { operator })
}

export async function notifyBus(
  busId: string,
  entryIds: string[],
  operator = '王监测',
): Promise<ActionResult> {
  return postAction(`/api/coverage/buses/${encodeURIComponent(busId)}/notify`, {
    entry_ids: entryIds,
    operator,
  })
}

export async function verifyBus(busId: string, operator = '王监测'): Promise<ActionResult> {
  return postAction(`/api/coverage/buses/${encodeURIComponent(busId)}/verify`, { operator })
}
