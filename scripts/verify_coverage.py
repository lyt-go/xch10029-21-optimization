#!/usr/bin/env python3
"""覆盖筛选 / 演练补招场景的端到端验收脚本（仅用标准库）。

按任务口径执行并核对：
  1. 初始筛选：演练范围单 5 人可检出；学校 3 名从未参训、居民 2 名从未签到；
     CV-630 补签到已覆盖；重复签到 CV-625/626 计一次；跨 HP 签到不互抵；同名区分。
  2. 从演练工作台确认第一车一次：结论应为「余席保留给其他用途」，未真实收到学校人员，
     居民已发 2 席保留。
  3. 打开已排好的第二车，对学校三人同一批办理真实通知，逐人带原候补号。
  4. 核验第二车实际接收 3 名及每人原编号；CV-630 人员两车均无通知。
  5. 正式通知可回查原补招人与依据；科普换批次去重（12 原始行 / 11 受众 / 1 重复）。
脚本可重复运行：已办理的步骤会幂等回查，最终状态必须始终满足全部断言。

用法：python3 scripts/verify_coverage.py [base_url]
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"


def call(method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{BASE}{path}", data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise AssertionError(f"{method} {path} -> HTTP {exc.code}: {detail}") from exc


def check(cond: bool, label: str, extra: str = "") -> None:
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {label}" + (f" -- {extra}" if extra and not cond else ""))
    if not cond:
        raise AssertionError(f"断言失败：{label} {extra}")


def main() -> int:
    print(f"== 覆盖补招场景验收 @ {BASE} ==")

    # ── 0. 通用模块路由未被覆盖路由影响 ──────────────────────────────
    drill_list = call("GET", "/api/evacuation_drill?size=20")
    check(drill_list["total"] == 3, "通用演练模块列表仍可用（3 条）", f"total={drill_list['total']}")

    state = call("GET", "/api/coverage/state")
    f = state["drill_view"]
    audit = state["checkin_audit"]

    # ── 1. 初始覆盖筛选事实 ─────────────────────────────────────────
    check(f["scope_total"] == 5, "演练补招范围单两份名单共 5 个条目", f"scope_total={f['scope_total']}")
    school = next(g for g in f["groups"] if g["list_id"] == "LIST-DRILL-SCHOOL")
    resident = next(g for g in f["groups"] if g["list_id"] == "LIST-DRILL-RESIDENT")
    check(school["verified"] and school["verify_status"] == "已核", "学校名单已核")
    check(resident["verified"] and resident["verify_status"] == "已核", "居民名单已核（两份名单均已核）")

    school_entries = {e["entry_id"]: e for e in school["entries"]}
    expect_wait = {"SE-DS-01": "HB-LTZX-L62-01", "SE-DS-02": "HB-LTZX-L62-02", "SE-DS-03": "HB-LTZX-L62-03"}
    check(set(school_entries) == set(expect_wait), "学校恰好 3 名从未参训者", str(list(school_entries)))
    for eid, wait in expect_wait.items():
        check(school_entries[eid]["original_wait_no"] == wait, f"{eid} 原候补号 {wait}")
        check(school_entries[eid]["never_reason"] == "从未参加演练参训", f"{eid} 从未参训")

    res_entries = {e["entry_id"]: e for e in resident["entries"]}
    check(len(res_entries) == 2, "居民恰好 2 名从未签到者", str(list(res_entries)))
    check(all(e["never_reason"] == "从未签到" for e in res_entries.values()), "居民条目依据为从未签到")
    check({e["notification_no"] for e in res_entries.values()} == {"NTF-DRILL-20261203-001", "NTF-DRILL-20261203-002"},
          "居民已发 2 份正式通知编号保留")

    # CV-630 补签到已覆盖
    cv630 = next(c for c in audit["late_checkins"] if c["checkin_no"] == "CV-630")
    check(cv630["person_code"] == "AU-R-003" and cv630["name"] == "郑安平", "CV-630 为郑安平晚到补签到")
    covered_codes = {p["person_code"] for p in f["covered_outside_scope"]}
    check("AU-R-003" in covered_codes, "CV-630 人员在已覆盖名单中")
    cv_notices = call("GET", "/api/coverage/notifications?person_code=AU-R-003")
    check(cv_notices["total"] == 0, "CV-630 人员通知台账为 0（两车都不收通知）")

    # 重复签到只计一次
    merged_nos = {d["checkin_no"] for d in audit["merged_duplicates"]}
    check("CV-626" in merged_nos, "重复扫码 CV-626 被合并")
    check(audit["unique_actual_checkins"] == 6, "本活动去重后实际签到 6 条（CV-625/626 计一次）",
          f"unique={audit['unique_actual_checkins']}")

    # 跨隐患点不互抵
    cross = {(d["checkin_no"], d["hazard_point"]) for d in audit["cross_hp_ignored"]}
    check(("CV-102", "HP-25001") in cross and ("CV-118", "HP-25001") in cross,
          "跨 HP-25001 签到 CV-102/CV-118 被剔除不互抵")
    s3 = school_entries["SE-DS-03"]
    check(any(i["checkin_no"] == "CV-102" for i in s3["coverage"]["ignored_checkins"]),
          "孙浩然(SE-DS-03) 的跨点 CV-102 未抵扣其从未参训状态")

    # 同名区分
    guard_names = {g["name"] for g in state["name_guards"]}
    check("王梓涵" in guard_names, "同名王梓涵群体被识别并按受众编号区分")

    # 科普换批次去重
    edu = state["education_view"]
    check(edu["raw_rows"] == 12 and edu["unique_persons"] == 11 and edu["duplicate_rows_removed"] == 1,
          "科普 PE2 换批次：12 原始行 → 11 受众，剔除 1 条跨批次重复",
          f"{edu['raw_rows']}/{edu['unique_persons']}/{edu['duplicate_rows_removed']}")
    overlap = next((o for o in edu["batch_overlaps"] if o["person_code"] == "AU-R-001"), None)
    check(overlap is not None and set(overlap["batches"]) == {"PE2-B1", "PE2-B2"}, "周桂兰跨第1/2批重复被合并保留轨迹")

    # 居民旧通知依据可回查且不可变
    for nno in ("NTF-DRILL-20261203-001", "NTF-DRILL-20261203-002"):
        detail = call("GET", f"/api/coverage/notifications/{nno}")
        n = detail["notification"]
        check(n["immutable"] is True and n["status"] == "已发出", f"{nno} 为不可变正式通知")
        check(n["basis"]["scope_doc_no"] == "SCOPE-DRILL-20261205" and n["basis"]["entry_id"],
              f"{nno} 可回查范围单与原补招条目")
        check(n["basis"]["原候补号"] == n["original_wait_no"], f"{nno} 原候补号与依据一致")

    # ── 2. 确认第一车一次 ───────────────────────────────────────────
    bus1_before = next(b for b in state["buses"] if b["bus_id"] == "BUS-1")
    if bus1_before["latest_confirm"] is None:
        confirm = call("POST", "/api/coverage/buses/BUS-1/confirm", {"operator": "验收脚本"})
        vrf = confirm["verification"]
        check(confirm["ok"], "第一车确认接口成功")
    else:
        vrf = bus1_before["latest_confirm"]
        print(f"[INFO] 第一车已确认过，回查结论：{vrf.get('finding')}")
    check(vrf["finding"] == "seat_reserved_other_use",
          "第一车核验结论＝余席保留给其他用途（未真实收到学校一名）", f"finding={vrf.get('finding')}")
    check(vrf.get("school_received_count") == 0, "第一车真实收到学校人员数为 0")
    check(vrf.get("resident_received_count") == 2, "第一车居民已收 2 名（两席保留）")
    check(vrf["seat_accounting"]["free_seats"] == 1 and vrf["seat_accounting"]["hold_seats"] == 1,
          "第一车余 1 席且由 HOLD-BUS1-01 预留")

    # ── 3. 第二车办理学校同一批 ─────────────────────────────────────
    state = call("GET", "/api/coverage/state")
    bus2 = next(b for b in state["buses"] if b["bus_id"] == "BUS-2")
    pending_ids = [e["entry_id"] for g in state["drill_view"]["groups"]
                   if g["list_id"] == "LIST-DRILL-SCHOOL" for e in g["entries"] if e["actionable"]]
    if pending_ids:
        notify = call("POST", "/api/coverage/buses/BUS-2/notify",
                      {"entry_ids": pending_ids, "operator": "验收脚本"})
        print("[INFO] 办理结果：", notify["message"])
        check(len(notify["sent"]) == len(pending_ids), f"第二车为待办 {len(pending_ids)} 人发出真实通知")
    else:
        print("[INFO] 学校批次已办理，跳过发送（幂等验收）")

    # 幂等：再次提交同样条目不得产生新通知
    again = call("POST", "/api/coverage/buses/BUS-2/notify",
                 {"entry_ids": ["SE-DS-01", "SE-DS-02", "SE-DS-03"], "operator": "验收脚本"})
    check(len(again["sent"]) == 0 and len(again["skipped"]) == 3,
          "重复办理被幂等拦截（3 条跳过，不产生重复补招通知）")

    # ── 4. 核验第二车实收 ───────────────────────────────────────────
    verify = call("POST", "/api/coverage/buses/BUS-2/verify", {"operator": "验收脚本"})
    rc = verify["receipt_check"]
    check(rc["actual_received_count"] == 3, "第二车实际接收 3 名", f"count={rc['actual_received_count']}")
    check(rc["within_capacity"] and rc["capacity"] == 3, "第二车 3 人未超容量 3")
    rc_map = {p["person_code"]: p for p in rc["persons"]}
    for code, wait in zip(("AU-S-001", "AU-S-002", "AU-S-003"),
                          ("HB-LTZX-L62-01", "HB-LTZX-L62-02", "HB-LTZX-L62-03")):
        p = rc_map.get(code)
        check(p is not None and p["original_wait_no"] == wait,
              f"第二车 {code} 实收且原编号 {wait}", json.dumps(p, ensure_ascii=False) if p else "缺失")

    # 终态全局核对
    state = call("GET", "/api/coverage/state")
    check(state["stats"]["school_pending"] == 0, "学校三人全部办理完成，待办归零")
    check(state["stats"]["resident_notified"] == 2, "居民已发两席仍为 2（保留）")
    check(state["school_batch"]["status"] == "已完成", "同一批 BATCH-SCHOOL-20261204 状态已完成")
    check(len(state["school_batch"]["notification_nos"]) == 3, "批次挂接 3 个新通知编号")

    bus1_final = next(b for b in state["buses"] if b["bus_id"] == "BUS-1")
    bus2_final = next(b for b in state["buses"] if b["bus_id"] == "BUS-2")
    check(len(bus1_final["notifications"]) == 2 and {n["name"] for n in bus1_final["notifications"]} == {"周桂兰", "吴建国"},
          "第一车通知台账仍只有居民 2 份（未被学校办理污染）")
    check(len(bus2_final["notifications"]) == 3, "第二车通知台账恰为学校 3 份")
    check(all(n["original_wait_no"] for n in bus2_final["notifications"]), "第二车每条通知都带原候补号")
    check(all(n["immutable"] for n in state["workspace"]["notifications"] if n["activity_ref"] == "evacuation_drill:3"),
          "全部演练通知带不可变标记")

    # CV-630 两车都无通知（按车次再核）
    for bus_id in ("BUS-1", "BUS-2"):
        r = call("GET", f"/api/coverage/notifications?bus_id={bus_id}&person_code=AU-R-003")
        check(r["total"] == 0, f"CV-630 郑安平在 {bus_id} 无任何通知")

    # 事件留痕包含关键处理
    event_types = {e["type"] for e in state["events"]}
    for t in ("scope_verified", "notification_sent", "bus_confirmed", "receipt_verified",
              "late_checkin", "filter_optimized", "notification_dedup_skip"):
        check(t in event_types, f"事件流保留处理类型 {t}")

    print("\n== 全部验收断言通过 ==")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as exc:
        print(f"\n验收未通过：{exc}", file=sys.stderr)
        raise SystemExit(1)
