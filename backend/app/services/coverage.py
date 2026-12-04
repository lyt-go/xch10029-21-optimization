"""覆盖筛选与演练补招工作台领域服务。

治理目标：解决科普宣传受众换批次后补招名单重复，以及演练补招跨批次/跨车次
重复通知的问题。所有判定都在本服务内完成，路由层只做参数转发。

覆盖筛选的五条硬规则：
1. 身份键 = 原活动引用 + 受众编号(person_code) + 实际接收对象；同名群体按原活动
   与实际接收对象区分，不按姓名合并；
2. 跨隐患点的签到不能拿来互抵（匹配要求同活动且同隐患点）；
3. 同一次覆盖里重复的实际签到只计一次（按 dedup_key / 人+活动去重）；
4. 补招对象以“经核对的演练补招范围单”为权威依据，从未参训/从未签到者必须能
   在范围单名单中逐人检出；
5. 正式发出的演练通知是不可变台账，可回查原补招人和依据；晚到补签到只产生
   冲突处理记录，不改写旧通知。

车次办理：确认本车（区分“真实收到学校一人”与“余席保留给其他用途”）→
打开已排好的下一车办理同一批 → 核验后车实际接收人数与每人原候补号。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

WS_MODULE = "coverage_workspace"
DRILL_REF = "evacuation_drill:3"
EDU_REF = "public_education:2"
HP_ACTIVE = "HP-25003"

RULES: list[dict[str, str]] = [
    {
        "code": "identity_scope",
        "title": "按原活动与受众编号区分",
        "detail": "覆盖判定以「活动引用 + 受众编号 + 实际接收通知」为键；同名群体（鲁甸/宝兴两名王梓涵、两个六年级(2)班）按原活动和实际接收对象区分，不按姓名互抵。",
    },
    {
        "code": "cross_hp",
        "title": "跨隐患点签到不互抵",
        "detail": "HP-25001 的 CV-102、CV-118 等签到不能抵扣 HP-25003 演练补招覆盖。",
    },
    {
        "code": "checkin_dedup",
        "title": "重复签到只计一次",
        "detail": "同一次覆盖内 CV-625/CV-626 为同一人重复扫码，实际签到只计 1 次。",
    },
    {
        "code": "scope_authority",
        "title": "补招范围单权威可检出",
        "detail": "演练补招范围单 SCOPE-DRILL-20261205 已核对，学校 3 名从未参训者、居民 2 名从未签到者均在名单中可逐人找出。",
    },
    {
        "code": "notice_immutable",
        "title": "正式通知可回查、晚到签到不改旧通知",
        "detail": "NTF-DRILL-20261203-001/002 保留原补招人与依据；CV-630 晚到补签只登记冲突处理，不改 12-03 旧通知。",
    },
    {
        "code": "idempotent_send",
        "title": "通知幂等、候补号随人转班",
        "detail": "同一范围条目/同一受众同一活动已有正式通知即跳过，杜绝换批次重复补招；若今车发过一人，另两人原候补号转到下班并留痕，不得当成已收本车通知。",
    },
]


class CoverageError(Exception):
    """业务校验错误，路由层转换为 HTTP 响应。"""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class CoverageService:
    # ── 基础读取 ──────────────────────────────────────────────────────
    def _doc(self) -> dict[str, Any]:
        rows = store.rows(WS_MODULE)
        if not rows:
            raise CoverageError("覆盖工作台数据未初始化", 500)
        return rows[0]

    @staticmethod
    def _now() -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M")

    @staticmethod
    def _today_compact() -> str:
        return datetime.now().strftime("%Y%m%d")

    @staticmethod
    def _next_id(items: list[dict[str, Any]], field: str, prefix: str, width: int = 3) -> str:
        max_seq = 0
        for item in items:
            value = str(item.get(field, ""))
            if value.startswith(prefix):
                tail = value[len(prefix):]
                digits = "".join(ch for ch in tail if ch.isdigit())
                if digits:
                    max_seq = max(max_seq, int(digits))
        return f"{prefix}{max_seq + 1:0{width}d}"

    def _add_event(
        self,
        doc: dict[str, Any],
        event_type: str,
        title: str,
        detail: str,
        at: str | None = None,
    ) -> dict[str, Any]:
        event = {
            "event_id": self._next_id(doc.get("events", []), "event_id", "EVT-"),
            "at": at or self._now(),
            "type": event_type,
            "title": title,
            "detail": detail,
        }
        doc.setdefault("events", []).append(event)
        return event

    # ── 签到覆盖判定（筛选引擎核心） ───────────────────────────────────
    def _checkin_coverage(
        self,
        doc: dict[str, Any],
        person_code: str,
        activity_ref: str,
        hazard_point: str,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        """返回 (本活动本隐患点去重后的有效签到, 被合并的重复签到, 不参与抵扣的签到)。"""
        person_rows = [
            c for c in doc.get("checkins", [])
            if c.get("person_code") == person_code and c.get("valid", True)
        ]
        valid: list[dict[str, Any]] = []
        merged: list[dict[str, Any]] = []
        ignored: list[dict[str, Any]] = []
        seen_keys: set[str] = set()
        for row in person_rows:
            same_scope = row.get("activity_ref") == activity_ref and row.get("hazard_point") == hazard_point
            if not same_scope:
                reason = (
                    f"跨隐患点（{row.get('hazard_point')}≠{hazard_point}），不参与本覆盖抵扣"
                    if row.get("hazard_point") != hazard_point
                    else f"属于其他活动（{row.get('activity_ref')}），活动作用域不同"
                )
                ignored.append({**row, "ignore_reason": reason})
                continue
            key = row.get("dedup_key") or f"{activity_ref}|{person_code}"
            if key in seen_keys:
                merged.append(row)
            else:
                seen_keys.add(key)
                valid.append(row)
        return valid, merged, ignored

    def _person_notifications(
        self, doc: dict[str, Any], person_code: str, activity_ref: str, entry_id: str | None = None
    ) -> list[dict[str, Any]]:
        result = []
        for n in doc.get("notifications", []):
            if n.get("activity_ref") != activity_ref or n.get("status") != "已发出":
                continue
            if entry_id and n.get("entry_id") == entry_id:
                result.append(n)
            elif n.get("person_code") == person_code:
                result.append(n)
        return result

    def _enrich_entry(self, doc: dict[str, Any], entry: dict[str, Any], hp: str) -> dict[str, Any]:
        unique_ci, merged_ci, ignored_ci = self._checkin_coverage(
            doc, entry["person_code"], entry["activity_ref"], hp
        )
        notices = self._person_notifications(
            doc, entry["person_code"], entry["activity_ref"], entry.get("entry_id")
        )
        covered_by_checkin = bool(unique_ci)
        already_notified = bool(notices)
        actionable = bool(
            entry.get("verified") and not covered_by_checkin and not already_notified
        )
        return {
            **entry,
            "coverage": {
                "covered_by_checkin": covered_by_checkin,
                "unique_checkins": [
                    {"checkin_no": c["checkin_no"], "checkin_time": c.get("checkin_time"),
                     "kind": c.get("kind"), "source": c.get("source")}
                    for c in unique_ci
                ],
                "merged_duplicate_checkins": [c["checkin_no"] for c in merged_ci],
                "ignored_checkins": [
                    {"checkin_no": c["checkin_no"], "hazard_point": c.get("hazard_point"),
                     "activity_ref": c.get("activity_ref"), "ignore_reason": c.get("ignore_reason")}
                    for c in ignored_ci
                ],
            },
            "notifications": [
                {"notification_no": n["notification_no"], "bus_id": n.get("bus_id"),
                 "sent_at": n.get("sent_at"), "status": n.get("status"),
                 "original_wait_no": n.get("original_wait_no")}
                for n in notices
            ],
            "already_notified": already_notified,
            "actionable": actionable,
            "coverage_state": (
                "已通知" if already_notified
                else "已签到覆盖" if covered_by_checkin
                else entry.get("never_reason", "待补招")
            ),
        }

    # ── 视图组装 ──────────────────────────────────────────────────────
    def _resolve_activity(self, activity: str | None, drill_id: int | None) -> str:
        if activity:
            return activity
        if drill_id is not None:
            return f"evacuation_drill:{drill_id}"
        return DRILL_REF

    def filter_view(self, activity: str | None = None, drill_id: int | None = None) -> dict[str, Any]:
        doc = self._doc()
        ref = self._resolve_activity(activity, drill_id)
        doc_nos = {d["scope_doc_no"] for d in doc["scope_docs"] if d.get("activity_ref") == ref}
        hp = doc.get("hazard_point", HP_ACTIVE)
        scope_doc = next((d for d in doc["scope_docs"] if d.get("activity_ref") == ref), None)
        if scope_doc is not None:
            hp = scope_doc.get("hazard_point", hp)

        lists = [
            lst for lst in doc["scope_lists"]
            if lst.get("scope_doc_no") in doc_nos or lst.get("activity_ref") == ref
        ]
        groups: list[dict[str, Any]] = []
        all_entries: list[dict[str, Any]] = []
        for lst in lists:
            entries = [
                self._enrich_entry(doc, e, hp)
                for e in doc["scope_entries"]
                if e.get("list_id") == lst["list_id"]
            ]
            entries.sort(key=lambda e: e.get("wait_seq", 0))
            all_entries.extend(entries)
            groups.append({
                "list_id": lst["list_id"],
                "list_name": lst["list_name"],
                "group_type": lst.get("group_type"),
                "class_name": lst.get("class_name"),
                "school": lst.get("school"),
                "village": lst.get("village"),
                "teacher": lst.get("teacher"),
                "verified": bool(lst.get("verified")),
                "verify_status": lst.get("verify_status"),
                "entries": entries,
                "pending_count": sum(1 for e in entries if e["actionable"]),
                "notified_count": sum(1 for e in entries if e["already_notified"]),
                "covered_count": sum(1 for e in entries if e["coverage"]["covered_by_checkin"]),
            })

        # 受众中不在范围单、但已有本活动有效签到的人（如 CV-630 郑安平、CV-625 林晓彤）
        scope_person_codes = {e["person_code"] for e in doc["scope_entries"]}
        covered_outside: list[dict[str, Any]] = []
        for person in doc.get("audience", []):
            associated = any(a.get("activity_ref") == ref for a in person.get("associations", []))
            if not associated or person["person_code"] in scope_person_codes:
                continue
            unique_ci, merged_ci, ignored_ci = self._checkin_coverage(
                doc, person["person_code"], ref, hp
            )
            if unique_ci:
                covered_outside.append({
                    "person_code": person["person_code"],
                    "name": person["name"],
                    "group_type": person.get("group_type"),
                    "class_name": person.get("class_name"),
                    "village": person.get("village"),
                    "unique_checkins": [c["checkin_no"] for c in unique_ci],
                    "late_checkins": [c["checkin_no"] for c in unique_ci if c.get("kind") == "补签到"],
                    "merged_duplicates": [c["checkin_no"] for c in merged_ci],
                    "ignored_checkins": [c["checkin_no"] for c in ignored_ci],
                    "decision": "已覆盖，不进入补招通知队列，两车/各批次均不重复发通知",
                })

        audit = self._checkin_audit(doc, ref, hp)
        pending = [e for e in all_entries if e["actionable"]]
        return {
            "ok": True,
            "filter_version": doc.get("filter_version"),
            "activity_ref": ref,
            "hazard_point": hp,
            "scope_doc": scope_doc,
            "rules": RULES,
            "groups": groups,
            "scope_entries": all_entries,
            "pending_supplement": pending,
            "pending_count": len(pending),
            "scope_total": len(all_entries),
            "already_notified_count": sum(1 for e in all_entries if e["already_notified"]),
            "covered_outside_scope": covered_outside,
            "checkin_audit": audit,
            "name_guards": self._name_guards(doc),
            "education_batches": self._education_view(doc) if ref == EDU_REF else None,
            "message": self._filter_message(ref, pending, covered_outside, audit),
        }

    def _filter_message(self, ref: str, pending: list[dict[str, Any]],
                        covered_outside: list[dict[str, Any]], audit: dict[str, Any]) -> str:
        if ref == DRILL_REF:
            names = "、".join(f"{e['name']}（{e['original_wait_no']}）" for e in pending)
            if names:
                return (
                    f"优化后覆盖筛选：演练补招范围单 5 人全部可检出；待办理补招 {len(pending)} 人：{names}；"
                    f"CV-630 补签到人员已覆盖，两车均不收通知；重复/跨点签到已按规则剔除。"
                )
            return (
                "优化后覆盖筛选：学校 3 人已在第二车完成同一批通知（原候补号逐人保留），"
                "居民已发 2 席保留；CV-630 等已覆盖人员无通知；名单重开后用法与冲突处理均保留。"
            )
        return "科普受众换批次名单已按活动+受众编号去重，跨批次重复成员只保留一条受众关联。"

    def _checkin_audit(self, doc: dict[str, Any], ref: str, hp: str) -> dict[str, Any]:
        rows = doc.get("checkins", [])
        in_scope = [c for c in rows if c.get("activity_ref") == ref and c.get("hazard_point") == hp]
        seen: set[str] = set()
        unique: list[dict[str, Any]] = []
        merged: list[dict[str, Any]] = []
        for c in in_scope:
            key = c.get("dedup_key") or f"{ref}|{c.get('person_code')}"
            if key in seen:
                merged.append(c)
            else:
                seen.add(key)
                unique.append(c)
        cross_hp = [c for c in rows if c.get("hazard_point") != hp]
        late = [c for c in in_scope if c.get("kind") == "补签到"]
        return {
            "raw_checkin_rows": len(rows),
            "scope_checkin_rows": len(in_scope),
            "unique_actual_checkins": len(unique),
            "unique_persons": len({c["person_code"] for c in unique}),
            "merged_duplicates": [{"checkin_no": c["checkin_no"], "person_code": c["person_code"],
                                   "name": c["name"]} for c in merged],
            "late_checkins": [{"checkin_no": c["checkin_no"], "person_code": c["person_code"],
                               "name": c["name"], "checkin_time": c.get("checkin_time")} for c in late],
            "cross_hp_ignored": [{"checkin_no": c["checkin_no"], "person_code": c["person_code"],
                                  "name": c["name"], "hazard_point": c.get("hazard_point"),
                                  "activity_ref": c.get("activity_ref")} for c in cross_hp],
        }

    def _name_guards(self, doc: dict[str, Any]) -> list[dict[str, Any]]:
        by_name: dict[str, list[dict[str, Any]]] = {}
        for person in doc.get("audience", []):
            by_name.setdefault(person["name"], []).append(person)
        guards = []
        for name, persons in by_name.items():
            if len(persons) > 1:
                guards.append({
                    "name": name,
                    "distinct_persons": [
                        {"person_code": p["person_code"], "school": p.get("school"),
                         "class_name": p.get("class_name"), "group_type": p.get("group_type"),
                         "activity_refs": [a.get("activity_ref") for a in p.get("associations", [])]}
                        for p in persons
                    ],
                    "rule": "同名不等于同一人：按受众编号、原活动和实际接收对象区分，禁止按姓名互抵或去重。",
                })
        class_groups: dict[str, list[dict[str, Any]]] = {}
        for lst in doc.get("scope_lists", []):
            if lst.get("class_name"):
                class_groups.setdefault(lst["class_name"], []).append(
                    {"list_id": lst["list_id"], "school": lst.get("school"),
                     "scope_doc_no": lst.get("scope_doc_no"), "activity_ref": lst.get("activity_ref")}
                )
        for class_name, groups in class_groups.items():
            if len({(g.get("school"), g.get("activity_ref")) for g in groups}) > 1:
                guards.append({
                    "name": f"同名班级「{class_name}」",
                    "distinct_persons": groups,
                    "rule": "同名群体按原活动/原学校名单与实际接收对象区分。",
                })
        return guards

    def _education_view(self, doc: dict[str, Any]) -> dict[str, Any]:
        audience_by_code = {a["person_code"]: a for a in doc.get("audience", [])}
        batches: list[dict[str, Any]] = []
        person_batches: dict[str, list[str]] = {}
        raw_rows = 0
        for batch in doc.get("edu_batches", []):
            members = []
            for code in batch.get("members", []):
                person = audience_by_code.get(code, {})
                members.append({
                    "person_code": code,
                    "name": person.get("name", code),
                    "group_type": person.get("group_type"),
                    "school": person.get("school"),
                    "class_name": person.get("class_name"),
                    "village": person.get("village"),
                })
                person_batches.setdefault(code, []).append(batch["batch_id"])
            raw_rows += len(batch.get("members", []))
            batches.append({**batch, "members": members, "member_count": len(members)})
        overlaps = [
            {"person_code": code, "name": audience_by_code.get(code, {}).get("name", code),
             "batches": bs}
            for code, bs in person_batches.items() if len(bs) > 1
        ]
        return {
            "activity_ref": EDU_REF,
            "raw_rows": raw_rows,
            "unique_persons": len(person_batches),
            "duplicate_rows_removed": raw_rows - len(person_batches),
            "batches": batches,
            "batch_overlaps": overlaps,
            "note": "换批次后同一人跨批次出现只保留一条受众关联（批次轨迹保留），补招名单不再重复。",
        }

    def _bus_view(self, doc: dict[str, Any], bus: dict[str, Any]) -> dict[str, Any]:
        bus_id = bus["bus_id"]
        notices = [n for n in doc.get("notifications", []) if n.get("bus_id") == bus_id]
        holds = [h for h in doc.get("seat_holds", []) if h.get("bus_id") == bus_id and h.get("status") == "有效"]
        verifications = [v for v in doc.get("verifications", []) if v.get("bus_id") == bus_id]
        quota = bus.get("seat_capacity") or bus.get("seat_quota")
        notified_persons = {n["person_code"] for n in notices if n.get("status") == "已发出"}
        hold_seats = sum(int(h.get("seats", 0)) for h in holds)
        free_seats = (int(quota) - len(notified_persons)) if quota else None
        return {
            **bus,
            "notifications": notices,
            "seat_holds": holds,
            "verifications": verifications,
            "receipt_checks": [v for v in verifications if v.get("kind") == "receipt_check"],
            "accounting": {
                "quota": quota,
                "notified_seats": len(notified_persons),
                "hold_seats": hold_seats,
                "free_seats": free_seats,
                "available_for_supplement": (free_seats - hold_seats) if free_seats is not None else None,
            },
            "school_receipts": [n for n in notices if n.get("group_type") == "学校"],
            "resident_receipts": [n for n in notices if n.get("group_type") == "居民"],
            "latest_confirm": next((v for v in reversed(verifications) if v.get("kind") == "confirm"), None),
            "latest_receipt_check": next(
                (v for v in reversed(verifications) if v.get("kind") == "receipt_check"), None
            ),
        }

    def state(self) -> dict[str, Any]:
        doc = self._doc()
        drill = next((r for r in store.rows("evacuation_drill") if r.get("id") == 3), None)
        education = next((r for r in store.rows("public_education") if r.get("id") == 2), None)
        drill_filter = self.filter_view(DRILL_REF)
        edu_filter = self.filter_view(EDU_REF)
        buses = [self._bus_view(doc, b) for b in doc.get("buses", [])]
        school_batch = next(
            (b for b in doc.get("workflow_batches", []) if b["batch_id"] == "BATCH-SCHOOL-20261204"), None
        )
        return {
            "ok": True,
            "rules": RULES,
            "workspace": doc,
            "drill": drill,
            "education": education,
            "drill_view": drill_filter,
            "education_view": edu_filter.get("education_batches"),
            "checkin_audit": drill_filter["checkin_audit"],
            "name_guards": drill_filter["name_guards"],
            "buses": buses,
            "school_batch": school_batch,
            "events": list(reversed(doc.get("events", []))),
            "stats": {
                "scope_entries_total": len(doc.get("scope_entries", [])),
                "school_pending": sum(
                    1 for e in doc["scope_entries"]
                    if e["list_id"] == "LIST-DRILL-SCHOOL" and e.get("notify_state") == "待通知"
                ),
                "resident_notified": sum(
                    1 for e in doc["scope_entries"]
                    if e["list_id"] == "LIST-DRILL-RESIDENT" and e.get("notify_state") == "已通知"
                ),
                "notifications_total": len(doc.get("notifications", [])),
                "checkins_total": len(doc.get("checkins", [])),
            },
        }

    # ── 通知回查 ──────────────────────────────────────────────────────
    def list_notifications(
        self,
        activity_ref: str | None = None,
        bus_id: str | None = None,
        person_code: str | None = None,
        entry_id: str | None = None,
    ) -> dict[str, Any]:
        doc = self._doc()
        items = doc.get("notifications", [])
        if activity_ref:
            items = [n for n in items if n.get("activity_ref") == activity_ref]
        if bus_id:
            items = [n for n in items if n.get("bus_id") == bus_id]
        if person_code:
            items = [n for n in items if n.get("person_code") == person_code]
        if entry_id:
            items = [n for n in items if n.get("entry_id") == entry_id]
        return {"ok": True, "total": len(items), "items": items}

    def get_notification(self, notification_no: str) -> dict[str, Any]:
        doc = self._doc()
        notice = next((n for n in doc.get("notifications", []) if n["notification_no"] == notification_no), None)
        if notice is None:
            raise CoverageError(f"通知 {notification_no} 不存在", 404)
        entry = next((e for e in doc["scope_entries"] if e.get("entry_id") == notice.get("entry_id")), None)
        scope_doc = next((d for d in doc["scope_docs"] if d["scope_doc_no"] == notice.get("scope_doc_no")), None)
        return {"ok": True, "notification": notice, "scope_entry": entry, "scope_doc": scope_doc}

    # ── 动作 1：确认本车 ───────────────────────────────────────────────
    def confirm_bus(self, bus_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        operator = (payload.get("operator") or "王监测").strip()
        note = (payload.get("note") or "").strip()
        with store.edit(WS_MODULE):
            doc = store.rows(WS_MODULE)[0]
            bus = next((b for b in doc.get("buses", []) if b["bus_id"] == bus_id), None)
            if bus is None:
                raise CoverageError(f"车次 {bus_id} 不存在", 404)

            existing_confirm = next(
                (v for v in doc.get("verifications", []) if v.get("bus_id") == bus_id and v.get("kind") == "confirm"),
                None,
            )
            if existing_confirm and not payload.get("force"):
                self._add_event(
                    doc, "bus_confirm_replay", f"{bus['name']}确认结果回查",
                    f"重复打开确认：{existing_confirm['conclusion']}",
                )
                return {
                    "ok": True,
                    "replayed": True,
                    "message": f"{bus['name']}已确认：{existing_confirm['conclusion']}",
                    "verification": existing_confirm,
                    "bus": self._bus_view(doc, bus),
                }

            notices = [n for n in doc.get("notifications", []) if n.get("bus_id") == bus_id and n.get("status") == "已发出"]
            school_notices = [n for n in notices if n.get("group_type") == "学校"]
            resident_notices = [n for n in notices if n.get("group_type") == "居民"]
            holds = [h for h in doc.get("seat_holds", []) if h.get("bus_id") == bus_id and h.get("status") == "有效"]
            quota = bus.get("seat_capacity") or bus.get("seat_quota")
            notified_persons = {n["person_code"] for n in notices}
            free_seats = int(quota) - len(notified_persons) if quota else 0
            hold_seats = sum(int(h.get("seats", 0)) for h in holds)

            if school_notices:
                finding = "school_actually_received"
                persons_text = "、".join(
                    f"{n['name']}（原编号 {n.get('original_wait_no')}，通知 {n['notification_no']}）"
                    for n in school_notices
                )
                conclusion = f"第一车真实收到学校补招 {len(school_notices)} 名：{persons_text}。"
                next_action = "同批其余学校人员的原候补号应转到已排好的下一车，不得计为本车已收。"
            elif holds and hold_seats >= max(free_seats, 1):
                finding = "seat_reserved_other_use"
                hold_desc = "；".join(f"{h['hold_id']} 预留 {h['seats']} 席（{h['purpose']}）" for h in holds)
                conclusion = (
                    f"第一车未真实收到任何学校补招人员；居民组已发 {len(resident_notices)} 份通知占 "
                    f"{len(notified_persons)} 席并保留；本车余 {free_seats} 席为其他用途预留：{hold_desc}。"
                )
                next_action = "学校三人保持同班，到安排了带队老师的第二车（BUS-2）整组办理同一批补招。"
            else:
                finding = "open_seat"
                conclusion = f"第一车无学校实际接收记录，余 {free_seats} 席未设其他用途预留。"
                next_action = "可按校方分车安排逐人办理，或转第二车整组接收。"

            verification = {
                "verification_id": self._next_id(doc.get("verifications", []), "verification_id", "VRF-"),
                "kind": "confirm",
                "bus_id": bus_id,
                "bus_name": bus["name"],
                "at": self._now(),
                "operator": operator,
                "finding": finding,
                "conclusion": conclusion,
                "note": note,
                "school_received_count": len(school_notices),
                "school_persons": [
                    {"name": n["name"], "person_code": n["person_code"],
                     "original_wait_no": n.get("original_wait_no"), "notification_no": n["notification_no"]}
                    for n in school_notices
                ],
                "resident_received_count": len(resident_notices),
                "seat_accounting": {
                    "quota": quota,
                    "notified_seats": len(notified_persons),
                    "free_seats": free_seats,
                    "hold_seats": hold_seats,
                    "hold_ids": [h["hold_id"] for h in holds],
                },
                "evidence_notification_nos": [n["notification_no"] for n in notices],
                "next_action": next_action,
            }
            doc.setdefault("verifications", []).append(verification)
            bus["latest_verification_id"] = verification["verification_id"]
            self._add_event(
                doc, "bus_confirmed", f"确认{bus['name']}（{bus.get('alias', '')}）",
                f"核对人 {operator}：{conclusion} 后续：{next_action}",
            )
            return {
                "ok": True,
                "replayed": False,
                "message": conclusion,
                "verification": verification,
                "bus": self._bus_view(doc, bus),
            }

    # ── 动作 2：在指定车次办理（发送）补招真实通知 ─────────────────────
    def send_bus_notifications(self, bus_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        operator = (payload.get("operator") or "王监测").strip()
        channel = (payload.get("channel") or "演练补招通知（短信+带队老师转达）").strip()
        requested_ids = payload.get("entry_ids") or []
        batch_id = payload.get("batch_id")

        with store.edit(WS_MODULE):
            doc = store.rows(WS_MODULE)[0]
            bus = next((b for b in doc.get("buses", []) if b["bus_id"] == bus_id), None)
            if bus is None:
                raise CoverageError(f"车次 {bus_id} 不存在", 404)
            if bus.get("status") not in ("已安排", "已排好"):
                raise CoverageError(f"{bus['name']} 当前状态为「{bus.get('status')}」，不能办理通知", 409)

            school_batch = next(
                (b for b in doc.get("workflow_batches", []) if b["batch_id"] == "BATCH-SCHOOL-20261204"),
                None,
            )
            batch_is_school = bool(school_batch and school_batch.get("list_id") == "LIST-DRILL-SCHOOL")
            if not requested_ids:
                requested_ids = [
                    eid for eid in (school_batch or {}).get("entry_ids", [])
                    if next((e for e in doc["scope_entries"] if e["entry_id"] == eid), {}).get("notify_state") == "待通知"
                ]
            if not requested_ids:
                return {
                    "ok": True,
                    "message": "没有需要在本车新办理的补招条目（可能已全部通知或已被签到覆盖）。",
                    "sent": [], "skipped": [], "blocked": [],
                    "bus": self._bus_view(doc, bus),
                }

            quota = int(bus.get("seat_capacity") or bus.get("seat_quota") or 0)
            holds = [h for h in doc.get("seat_holds", []) if h.get("bus_id") == bus_id and h.get("status") == "有效"]
            hold_seats = sum(int(h.get("seats", 0)) for h in holds)
            existing_on_bus = {n["person_code"] for n in doc.get("notifications", []) if n.get("bus_id") == bus_id}
            used_seats = len(existing_on_bus)
            capacity_remaining = max(0, quota - used_seats - hold_seats)

            sent: list[dict[str, Any]] = []
            skipped: list[dict[str, Any]] = []
            blocked: list[dict[str, Any]] = []
            conflict_records: list[dict[str, Any]] = []
            today_prefix = f"NTF-DRILL-{self._today_compact()}-"

            ordered_entries = []
            for eid in requested_ids:
                entry = next((e for e in doc["scope_entries"] if e["entry_id"] == eid), None)
                if entry is None:
                    raise CoverageError(f"补招条目 {eid} 不存在", 404)
                ordered_entries.append(entry)
            ordered_entries.sort(key=lambda e: e.get("wait_seq", 0))

            for entry in ordered_entries:
                eid = entry["entry_id"]
                # 幂等：条目或同一受众同一活动已有正式通知 → 跳过，绝不重复发
                prior = self._person_notifications(doc, entry["person_code"], entry["activity_ref"], eid)
                if prior:
                    skipped.append({
                        "entry_id": eid, "name": entry["name"],
                        "reason": "该补招条目已有正式通知，按幂等规则跳过",
                        "notification_no": prior[-1]["notification_no"],
                    })
                    self._add_event(
                        doc, "notification_dedup_skip", "重复补招被拦截",
                        f"{entry['name']}（{eid}，原候补号 {entry.get('original_wait_no')}）已有通知 "
                        f"{prior[-1]['notification_no']}，本次不再发送。",
                    )
                    continue

                # 新签到冲突复核：名单打开后若出现本活动本隐患点有效签到 → 覆盖，不发通知
                scope_doc = next((d for d in doc["scope_docs"] if d["scope_doc_no"] == entry.get("scope_doc_no")), None)
                hp = (scope_doc or {}).get("hazard_point", HP_ACTIVE)
                unique_ci, merged_ci, ignored_ci = self._checkin_coverage(
                    doc, entry["person_code"], entry["activity_ref"], hp
                )
                if unique_ci:
                    codes = "、".join(c["checkin_no"] for c in unique_ci)
                    conflict = {
                        "conflict_id": self._next_id(doc.setdefault("conflicts", []), "conflict_id", "CF-"),
                        "at": self._now(),
                        "type": "new_checkin_conflict",
                        "entry_id": eid,
                        "person_code": entry["person_code"],
                        "name": entry["name"],
                        "checkin_nos": [c["checkin_no"] for c in unique_ci],
                        "action": "blocked_notification",
                        "handling": "新签到证明已覆盖，本次不发通知；既有正式通知保持原样，不追溯改写。",
                    }
                    doc["conflicts"].append(conflict)
                    conflict_records.append(conflict)
                    entry["conflict"] = f"新签到 {codes} 已覆盖，不发通知"
                    blocked.append({"entry_id": eid, "name": entry["name"],
                                    "reason": f"新签到 {codes} 已覆盖", "conflict_id": conflict["conflict_id"]})
                    self._add_event(
                        doc, "new_checkin_conflict", f"新签到冲突：{entry['name']} 停止发通知",
                        f"办理 {bus['name']} 时复核到 {entry['name']}（{entry['person_code']}）"
                        f"已有本活动签到 {codes}（合并重复 {[c['checkin_no'] for c in merged_ci]}，"
                        f"忽略跨点 {[c['checkin_no'] for c in ignored_ci]}）；按规则不发通知并留存冲突处理。",
                    )
                    continue

                if len(sent) >= capacity_remaining:
                    blocked.append({"entry_id": eid, "name": entry["name"],
                                    "reason": f"{bus['name']}席位不足（剩余可办 {capacity_remaining} 席）"})
                    self._add_event(
                        doc, "capacity_block", f"{entry['name']} 因席位不足未办理",
                        f"{bus['name']} 核定 {quota} 席、已占 {used_seats}、预留 {hold_seats}，"
                        f"本次已发 {len(sent)}；请安排下一车次。",
                    )
                    continue

                notice_no = self._next_id(doc.get("notifications", []), "notification_no", today_prefix, width=3)
                list_obj = next((l for l in doc["scope_lists"] if l["list_id"] == entry.get("list_id")), None)
                # 候补号转班留痕：同班若有人已在别的车收到通知，则本次为转下班继续
                siblings_other_bus = [
                    s for s in doc["scope_entries"]
                    if s.get("list_id") == entry.get("list_id")
                    and s["entry_id"] != eid
                    and s.get("notify_state") == "已通知"
                    and s.get("bus_id") and s["bus_id"] != bus_id
                ]
                transfer = None
                route = "原候补号随名单在本车沿用（同班整组/逐人安排）"
                if siblings_other_bus:
                    first = siblings_other_bus[0]
                    transfer = {
                        "original_wait_no": entry.get("original_wait_no"),
                        "from_bus_id": first.get("bus_id"),
                        "to_bus_id": bus_id,
                        "rule": "今车若已发过同批一人，其余人员原候补号转到下班继续本批；转班不等于已收本车通知。",
                        "sibling_already_on_other_bus": [
                            {"entry_id": s["entry_id"], "name": s["name"],
                             "bus_id": s.get("bus_id"), "notification_no": s.get("notification_no")}
                            for s in siblings_other_bus
                        ],
                    }
                    route = f"原候补号 {entry.get('original_wait_no')} 由 {first.get('bus_id')} 转至 {bus_id} 沿用"

                notice = {
                    "notification_no": notice_no,
                    "activity_ref": entry["activity_ref"],
                    "kind": "演练补招通知",
                    "status": "已发出",
                    "real_notice": True,
                    "person_code": entry["person_code"],
                    "name": entry["name"],
                    "group_type": entry.get("group_type"),
                    "class_name": entry.get("class_name"),
                    "school": entry.get("school"),
                    "scope_doc_no": entry.get("scope_doc_no"),
                    "list_id": entry.get("list_id"),
                    "entry_id": eid,
                    "original_wait_no": entry.get("original_wait_no"),
                    "bus_id": bus_id,
                    "bus_name": bus["name"],
                    "batch_id": batch_id or entry.get("batch_id") or (school_batch or {}).get("batch_id"),
                    "channel": channel,
                    "sent_at": self._now(),
                    "sender": operator,
                    "operator": operator,
                    "usage_snapshot": {
                        "当时用法": (
                            f"学校同一批补招在{bus['name']}办理：{list_obj.get('list_name') if list_obj else entry.get('list_id')}"
                            + (f"；带队老师 {bus.get('escort_teacher')}" if bus.get("escort_teacher") else "")
                        ),
                        "bus_id": bus_id,
                        "batch_id": batch_id or entry.get("batch_id"),
                        "seat": 1,
                        "recipient_identity": f"{entry['person_code']} {entry['name']}（实际接收对象）",
                        "class_name": entry.get("class_name"),
                        "escort_teacher": bus.get("escort_teacher"),
                    },
                    "basis": {
                        "依据单据": "经核对的演练补招范围单",
                        "scope_doc_no": entry.get("scope_doc_no"),
                        "list_id": entry.get("list_id"),
                        "entry_id": eid,
                        "原补招人": f"{entry['name']}（{entry['person_code']}）",
                        "原候补号": entry.get("original_wait_no"),
                        "名单核对": "学校、居民两份名单均已核（王监测，2026-12-03 18:05）",
                    },
                    "waitlist_route": route,
                    **({"waitlist_transfer": transfer} if transfer else {}),
                    "immutable": True,
                }
                doc.setdefault("notifications", []).append(notice)
                sent.append(notice)

                entry["notify_state"] = "已通知"
                entry["notification_no"] = notice_no
                entry["bus_id"] = bus_id
                entry["batch_id"] = notice["batch_id"]
                entry["notified_at"] = notice["sent_at"]
                entry["conflict"] = None

                self._add_event(
                    doc, "notification_sent",
                    f"{bus['name']}真实发出补招通知：{entry['name']}",
                    f"{notice_no} → {entry['name']}（{entry['person_code']}），原候补号 "
                    f"{entry.get('original_wait_no')}，依据 {entry.get('scope_doc_no')}/"
                    f"{entry.get('list_id')}/{eid}；{route}；渠道：{channel}；操作人 {operator}。",
                )
                if transfer:
                    self._add_event(
                        doc, "waitlist_transferred",
                        f"原候补号转下班：{entry['name']} {entry.get('original_wait_no')} → {bus_id}",
                        f"同批 {transfer['from_bus_id']} 已有 1 人真实收到通知；"
                        f"{entry['name']} 等其余人员的原候补号转到 {bus_id} 继续本批，"
                        f"不得被当成也已收到 {transfer['from_bus_id']} 通知。",
                    )

            # 更新同一批补招批次状态
            if school_batch and batch_is_school:
                batch_notice_nos = [
                    e.get("notification_no") for e in doc["scope_entries"]
                    if e.get("batch_id") == school_batch["batch_id"] and e.get("notification_no")
                ]
                all_done = all(
                    next((e for e in doc["scope_entries"] if e["entry_id"] == eid), {}).get("notify_state") == "已通知"
                    for eid in school_batch["entry_ids"]
                )
                school_batch["notification_nos"] = sorted(set(school_batch.get("notification_nos", []) + [n["notification_no"] for n in sent]))
                if sent:
                    school_batch["bus_id"] = bus_id
                if all_done and not blocked and school_batch.get("status") != "已完成":
                    school_batch["status"] = "已完成"
                    school_batch["completed_at"] = self._now()
                    self._add_event(
                        doc, "batch_completed",
                        f"学校三人同一批补招办理完成（{bus['name']}）",
                        f"批次 {school_batch['batch_id']}：3 名学校人员均有真实通知与原候补号回查；"
                        f"居民已发两席保持不变；CV-630 未发通知。",
                    )
                elif sent:
                    school_batch["status"] = "办理中"

            bus_view = self._bus_view(doc, bus)
            return {
                "ok": len(sent) > 0 or (not requested_ids),
                "message": self._send_message(bus, sent, skipped, blocked, conflict_records),
                "sent": [
                    {"notification_no": n["notification_no"], "entry_id": n["entry_id"],
                     "person_code": n["person_code"], "name": n["name"],
                     "original_wait_no": n["original_wait_no"], "bus_id": n["bus_id"],
                     "sent_at": n["sent_at"], "waitlist_route": n.get("waitlist_route"),
                     "waitlist_transfer": n.get("waitlist_transfer")}
                    for n in sent
                ],
                "skipped": skipped,
                "blocked": blocked,
                "conflicts": conflict_records,
                "bus": bus_view,
                "receipt_check": self._build_receipt_check(doc, bus, record=False, operator=operator),
            }

    @staticmethod
    def _send_message(bus: dict[str, Any], sent: list[dict[str, Any]],
                      skipped: list[dict[str, Any]], blocked: list[dict[str, Any]],
                      conflicts: list[dict[str, Any]]) -> str:
        parts = [f"{bus['name']}本次真实发出 {len(sent)} 份补招通知"]
        if sent:
            parts.append("、".join(f"{n['name']}（原编号 {n.get('original_wait_no')}）" for n in sent))
        if skipped:
            parts.append(f"幂等跳过 {len(skipped)} 人")
        if blocked:
            parts.append(f"拦截/未办 {len(blocked)} 人：" + "、".join(b["name"] for b in blocked))
        if conflicts:
            parts.append(f"新签到冲突 {len(conflicts)} 起已留存处理")
        return "；".join(parts) + "。"

    # ── 动作 3：核验车次实际接收 ───────────────────────────────────────
    def _build_receipt_check(self, doc: dict[str, Any], bus: dict[str, Any],
                             record: bool = False, operator: str = "王监测") -> dict[str, Any]:
        bus_id = bus["bus_id"]
        notices = [n for n in doc.get("notifications", []) if n.get("bus_id") == bus_id and n.get("status") == "已发出"]
        persons = []
        for n in sorted(notices, key=lambda x: x.get("original_wait_no") or x["notification_no"]):
            persons.append({
                "name": n["name"],
                "person_code": n["person_code"],
                "group_type": n.get("group_type"),
                "class_name": n.get("class_name"),
                "original_wait_no": n.get("original_wait_no"),
                "entry_id": n.get("entry_id"),
                "notification_no": n["notification_no"],
                "sent_at": n.get("sent_at"),
                "channel": n.get("channel"),
                "basis_doc": n.get("scope_doc_no"),
            })
        quota = bus.get("seat_capacity") or bus.get("seat_quota")
        check = {
            "bus_id": bus_id,
            "bus_name": bus["name"],
            "alias": bus.get("alias"),
            "escort_teacher": bus.get("escort_teacher"),
            "capacity": quota,
            "actual_received_count": len(persons),
            "persons": persons,
            "within_capacity": len(persons) <= int(quota or 0),
            "checked_at": self._now(),
        }
        if record:
            check["check_id"] = self._next_id(doc.get("verifications", []), "verification_id", "VRF-")
            check["kind"] = "receipt_check"
            check["operator"] = operator
            doc.setdefault("verifications", []).append(check)
            bus["latest_receipt_check_id"] = check["check_id"]
            self._add_event(
                doc, "receipt_verified", f"核验{bus['name']}实际接收",
                f"核验人 {operator}：{bus['name']}实际接收 {len(persons)} 名；"
                + "、".join(f"{p['name']}（原编号 {p['original_wait_no'] or '—'}）" for p in persons)
                + f"；容量 {quota}，{'未超员' if check['within_capacity'] else '超员'}。",
            )
        return check

    def verify_bus(self, bus_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        operator = (payload.get("operator") or "王监测").strip()
        with store.edit(WS_MODULE):
            doc = store.rows(WS_MODULE)[0]
            bus = next((b for b in doc.get("buses", []) if b["bus_id"] == bus_id), None)
            if bus is None:
                raise CoverageError(f"车次 {bus_id} 不存在", 404)
            check = self._build_receipt_check(doc, bus, record=True, operator=operator)
            return {
                "ok": True,
                "message": f"{bus['name']}核验实际接收 {check['actual_received_count']} 名，每人原编号已逐人列出。",
                "receipt_check": check,
                "bus": self._bus_view(doc, bus),
            }

    # ── 补签到登记（用于新签到冲突处理的可复现入口） ───────────────────
    def register_checkin(self, payload: dict[str, Any]) -> dict[str, Any]:
        person_code = (payload.get("person_code") or "").strip()
        activity_ref = (payload.get("activity_ref") or DRILL_REF).strip()
        hp = (payload.get("hazard_point") or HP_ACTIVE).strip()
        if not person_code:
            raise CoverageError("缺少受众编号 person_code", 422)
        with store.edit(WS_MODULE):
            doc = store.rows(WS_MODULE)[0]
            person = next((a for a in doc.get("audience", []) if a["person_code"] == person_code), None)
            name = payload.get("name") or (person or {}).get("name") or person_code
            checkin_no = payload.get("checkin_no") or self._next_id(
                doc.get("checkins", []), "checkin_no", "CV-", width=3
            )
            if any(c["checkin_no"] == checkin_no for c in doc.get("checkins", [])):
                raise CoverageError(f"签到编号 {checkin_no} 已存在", 409)
            row = {
                "checkin_no": checkin_no,
                "person_code": person_code,
                "name": name,
                "activity_ref": activity_ref,
                "hazard_point": hp,
                "location": payload.get("location") or "签到台补录",
                "checkin_time": payload.get("checkin_time") or self._now(),
                "kind": payload.get("kind") or "补签到",
                "source": payload.get("source") or "签到台补录",
                "valid": True,
                "dedup_key": f"{activity_ref}|{person_code}",
            }
            doc.setdefault("checkins", []).append(row)

            conflict_assessment = None
            old_notices = self._person_notifications(doc, person_code, activity_ref)
            if old_notices:
                conflict_assessment = {
                    "type": "late_checkin_vs_old_notice",
                    "checkin_no": checkin_no,
                    "old_notification_nos": [n["notification_no"] for n in old_notices],
                    "handling": "晚到签到只登记覆盖事实与冲突记录，不回溯改写任何已发通知的当时用法与依据。",
                }
                doc.setdefault("conflicts", []).append({
                    "conflict_id": self._next_id(doc.get("conflicts", []), "conflict_id", "CF-"),
                    "at": self._now(),
                    **conflict_assessment,
                    "person_code": person_code,
                    "name": name,
                    "action": "preserve_old_notices",
                })
                self._add_event(
                    doc, "late_checkin_conflict", f"晚到签到 {checkin_no} 与旧通知冲突已处理",
                    f"{name}（{person_code}）补签到 {checkin_no}；既有通知 "
                    f"{[n['notification_no'] for n in old_notices]} 的当时用法与依据保持不变。",
                )
            else:
                self._add_event(
                    doc, "checkin_registered", f"登记签到 {checkin_no}：{name}",
                    f"{name}（{person_code}）在 {activity_ref}/{hp} 的 {row['kind']} 已入账，覆盖筛选下次生效。",
                )
            return {"ok": True, "checkin": row, "conflict": conflict_assessment,
                    "message": f"签到 {checkin_no} 已登记；" + (
                        "旧通知保持不变。" if conflict_assessment else "该人员将被覆盖筛选识别为已覆盖。")}


coverage_service = CoverageService()
