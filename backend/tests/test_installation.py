"""安装与调试工作台测试：F3 门禁、共用接地、隔离锁定、替换重绑与局部验收、
带载阶梯/中止原因、两种安排对比、角色鉴权。"""
from tests.conftest import (
    ADMIN,
    ENGINEER,
    INSTALLER,
    OWNER,
    PROJECT,
    REPLACEMENT,
    h,
)


# ---------- 辅助函数 ----------

def _overview(client):
    return client.get(f"/api/installation/projects/{PROJECT}/overview", headers=h(ENGINEER)).json()


def _branch(client, code):
    return next(b for b in _overview(client)["branches"] if b["branch_code"] == code)


def _grounding(client, attempt, passed, resistance=0.5):
    return client.post("/api/installation/grounding", headers=h(ENGINEER), json={
        "project_no": PROJECT, "attempt": attempt, "passed": passed,
        "resistance_ohm": resistance})


def _complete(client, branch, role=INSTALLER):
    return client.post("/api/installation/complete-installation", headers=h(role),
                       json={"project_no": PROJECT, "branch_code": branch})


def _lock(client, branch, locked, reason="", role=ENGINEER):
    return client.post("/api/installation/lock", headers=h(role), json={
        "project_no": PROJECT, "branch_code": branch, "locked": locked, "reason": reason})


def _power(client, branch, kind, role=ENGINEER):
    return client.post("/api/installation/power", headers=h(role), json={
        "project_no": PROJECT, "branch_code": branch, "kind": kind, "reason": "调试窗口"})


def _receipt(client, branch, step, result="passed", role=ENGINEER, **extra):
    body = {"project_no": PROJECT, "branch_code": branch, "step": step,
            "result": result, "readings": {"voltage_v": 700}}
    body.update(extra)
    return client.post("/api/installation/receipts", headers=h(role), json=body)


def _ladder():
    return [
        {"step_no": 1, "target_power_kw": 25, "measured_power_kw": 24.8,
         "voltage_v": 700, "current_a": 36, "temp_c": 32, "ok": True},
        {"step_no": 2, "target_power_kw": 50, "measured_power_kw": 49.7,
         "voltage_v": 698, "current_a": 72, "temp_c": 38, "ok": True},
        {"step_no": 3, "target_power_kw": 100, "measured_power_kw": 99.2,
         "voltage_v": 695, "current_a": 144, "temp_c": 45, "ok": True},
    ]


def _commission_branch(client, branch):
    assert _power(client, branch, "power_on").status_code == 200
    assert _receipt(client, branch, "insulation").status_code == 200
    assert _receipt(client, branch, "comm").status_code == 200
    assert _receipt(client, branch, "low_power").status_code == 200
    r = _receipt(client, branch, "load", ladder=_ladder())
    assert r.status_code == 200
    return r


def _accept(client, branch, role=OWNER):
    return client.post("/api/installation/acceptances", headers=h(role),
                       json={"project_no": PROJECT, "branch_code": branch, "note": "业主签收"})


def _pass_grounding(client):
    return _grounding(client, "first", True)


# ---------- 场景布局 ----------

def test_seed_site_layout_and_f2_blocker(client):
    ov = _overview(client)
    g1, g2, g3 = (_branch(client, c) for c in ("G1", "G2", "G3"))
    assert ov["grounding_status"] == "pending"
    assert g1["f3_count"] == 2 and not g1["run_blockers"]
    assert g3["f3_count"] == 3 and not g3["run_blockers"]
    # G2 含 F2：逆变器仅支持 F3，F2 不得进入运行支路
    assert g2["f3_count"] == 1
    assert any("F3" in b and "F2" in b for b in g2["run_blockers"])
    # 当前可交付五台 F3（G1 两台 + G3 三台）
    assert ov["deliverable_f3_now"] == 5


def test_f2_branch_cannot_complete_or_power_on(client):
    r = _complete(client, "G2")
    assert r.status_code == 409 and "F3" in r.json()["message"]
    r = _power(client, "G2", "power_on")
    assert r.status_code == 409 and "F2" in r.json()["message"]


# ---------- 共用接地：全场前置 ----------

def test_grounding_first_failure_blocks_all_energization(client):
    r = _grounding(client, "first", False, resistance=8.0)
    assert r.status_code == 200
    # 即使 G1 本体合格，接地首测失败全场不得上电
    assert _complete(client, "G1").status_code == 200
    r = _power(client, "G1", "power_on")
    assert r.status_code == 409 and "接地" in r.json()["message"]
    r = _receipt(client, "G1", "insulation")
    assert r.status_code == 409 and "接地" in r.json()["message"]
    # 复测通过后共用条件满足
    assert _grounding(client, "retest", True).status_code == 200
    assert _power(client, "G1", "power_on").status_code == 200


def test_grounding_retest_failure_blocks_both_arrangements(client):
    _grounding(client, "first", False)
    _grounding(client, "retest", False)
    cmp = client.get(f"/api/installation/arrangements/{PROJECT}/compare",
                     headers=h(ENGINEER)).json()
    for plan in cmp["arrangements"]:
        assert plan["energization_allowed"] is False
        assert plan["first_batch_capacity_f3"] == 0
        assert "复测未通过" in plan["blocked_reason"]


def test_retest_not_allowed_without_first_failure(client):
    # 未失败过不能直接复测
    r = _grounding(client, "retest", True)
    assert r.status_code == 409


# ---------- 分批验收：G1/G3 当日交付五台 ----------

def test_phased_accept_g1_g3_five_f3(client):
    _pass_grounding(client)
    for branch in ("G1", "G3"):
        assert _complete(client, branch).status_code == 200
        _commission_branch(client, branch)
        assert _accept(client, branch).status_code == 200
    ov = _overview(client)
    g1, g3 = _branch(client, "G1"), _branch(client, "G3")
    assert g1["status"] == "accepted" and g3["status"] == "accepted"
    assert sum(b["accepted_capacity"] for b in ov["branches"]) == 5
    # G2 仍未验
    assert _branch(client, "G2")["accepted"] is False


def test_acceptance_requires_all_four_steps(client):
    _pass_grounding(client)
    _complete(client, "G1")
    _power(client, "G1", "power_on")
    _receipt(client, "G1", "insulation")
    # 仅一步合格不能验收
    r = _accept(client, "G1")
    assert r.status_code == 409 and "四步" in r.json()["message"]


def test_step_order_enforced(client):
    _pass_grounding(client)
    _complete(client, "G3")
    _power(client, "G3", "power_on")
    # 跳过绝缘直接通讯
    r = _receipt(client, "G3", "comm")
    assert r.status_code == 409 and "绝缘" in r.json()["message"]


def test_load_requires_ladder_and_abort_reason(client):
    _pass_grounding(client)
    _complete(client, "G3")
    _power(client, "G3", "power_on")
    _receipt(client, "G3", "insulation")
    _receipt(client, "G3", "comm")
    _receipt(client, "G3", "low_power")
    # 带载缺阶梯读数
    r = _receipt(client, "G3", "load")
    assert r.status_code == 409 and "阶梯" in r.json()["message"]
    # 中止必须给原因
    r = _receipt(client, "G3", "load", result="aborted", ladder=_ladder())
    assert r.status_code == 409 and "中止原因" in r.json()["message"]
    # 带中止原因的中止回执可保存，售后可区分现场范围
    r = _receipt(client, "G3", "load", result="aborted", abort_reason="50% 阶梯温升异常，中止带载",
                 ladder=_ladder())
    assert r.status_code == 200
    receipts = client.get(f"/api/installation/receipts/{PROJECT}", headers=h(ENGINEER)).json()
    load_rec = [x for x in receipts if x["step"] == "load"][0]
    assert load_rec["abort_reason"].startswith("50%")
    assert len(load_rec["ladder"]) == 3


def test_ladder_readings_persisted(client):
    _pass_grounding(client)
    _complete(client, "G1")
    _commission_branch(client, "G1")
    receipts = client.get(f"/api/installation/receipts/{PROJECT}", headers=h(ENGINEER)).json()
    load_rec = [x for x in receipts if x["step"] == "load"][0]
    assert [p["step_no"] for p in load_rec["ladder"]] == [1, 2, 3]
    assert load_rec["ladder"][2]["measured_power_kw"] == 99.2


# ---------- 隔离锁定 ----------

def test_locked_branch_must_stay_locked(client):
    _pass_grounding(client)
    _complete(client, "G1")
    _lock(client, "G1", True, reason="模拟隔离待复核")
    assert _branch(client, "G1")["locked"] is True
    # 锁定期间不得上电、不得调试
    assert _power(client, "G1", "power_on").status_code == 409
    assert _receipt(client, "G1", "insulation").status_code == 409
    # 解锁后恢复
    _lock(client, "G1", False)
    assert _power(client, "G1", "power_on").status_code == 200


# ---------- 替换模组：到场、重绑、重做、局部范围 ----------

def test_replace_requires_arrival_then_g2_becomes_runnable(client):
    _pass_grounding(client)
    # 替换件未到场不能替换
    r = client.post("/api/installation/replace", headers=h(INSTALLER), json={
        "project_no": PROJECT, "branch_code": "G2", "old_serial": "F2-G2-01",
        "new_serial": REPLACEMENT, "slot_no": "G2-S1",
        "harness_no": "H-G2-N1", "protector_no": "PR-G2-N1"})
    assert r.status_code == 409 and "到场" in r.json()["message"]
    # 次日到场
    assert client.post("/api/installation/modules/arrived", headers=h(INSTALLER),
                       json={"serial_no": REPLACEMENT}).status_code == 200
    # 用 F2 以外的非 F3 替换被拒绝
    r = client.post("/api/installation/replace", headers=h(INSTALLER), json={
        "project_no": PROJECT, "branch_code": "G2", "old_serial": "F2-G2-01",
        "new_serial": "F2-G2-01", "slot_no": "G2-S1",
        "harness_no": "H-G2-N1", "protector_no": "PR-G2-N1"})
    assert r.status_code == 409
    # 正式替换：旧绑定失效留痕、重新绑定实际位置
    r = client.post("/api/installation/replace", headers=h(INSTALLER), json={
        "project_no": PROJECT, "branch_code": "G2", "old_serial": "F2-G2-01",
        "new_serial": REPLACEMENT, "slot_no": "G2-S1",
        "harness_no": "H-G2-N1", "protector_no": "PR-G2-N1"})
    assert r.status_code == 200 and r.json()["binding"]["module_serial"] == REPLACEMENT
    g2 = _branch(client, "G2")
    assert g2["run_blockers"] == [] and g2["f3_count"] == 2
    # 旧绑定保留为 superseded
    bindings = client.get(f"/api/installation/bindings?project_no={PROJECT}",
                          headers=h(INSTALLER)).json()
    old = [b for b in bindings if b["module_serial"] == "F2-G2-01"][0]
    assert old["state"] == "superseded" and old["superseded_at"]
    # G2 现在可以收尾、调试、验收
    assert _complete(client, "G2").status_code == 200
    _commission_branch(client, "G2")
    assert _accept(client, "G2").status_code == 200


def test_replace_reworks_receipts_and_only_revokes_local_branch(client):
    _pass_grounding(client)
    # G1、G3 都完成调试验收
    for branch in ("G1", "G3"):
        _complete(client, branch)
        _commission_branch(client, branch)
        _accept(client, branch)
    # 登记一台新 F3 用于替换 G1 模组
    client.post("/api/installation/modules", headers=h(INSTALLER), json={
        "project_no": PROJECT, "serial_no": "F3-RPL-G1", "model": "F3", "on_site": True})
    r = client.post("/api/installation/replace", headers=h(INSTALLER), json={
        "project_no": PROJECT, "branch_code": "G1", "old_serial": "F3-G1-01",
        "new_serial": "F3-RPL-G1", "slot_no": "G1-S1",
        "harness_no": "H-G1-N1", "protector_no": "PR-G1-N1"})
    assert r.status_code == 200
    # G1 历史回执全部 voided，必须重做
    receipts = client.get(f"/api/installation/receipts/{PROJECT}", headers=h(ENGINEER)).json()
    g1_id = _branch(client, "G1")["id"]
    assert all(x["voided"] for x in receipts if x["branch_id"] == g1_id)
    # G3 回执仍生效、验收仍生效——局部范围，不整项目回滚
    g3_receipts = [x for x in receipts if x["branch_id"] == _branch(client, "G3")["id"]]
    assert g3_receipts and all(not x["voided"] for x in g3_receipts)
    g3 = _branch(client, "G3")
    assert g3["accepted"] is True and g3["status"] == "accepted"
    # G1 验收被撤销，重新调试前不能再次签收
    assert _accept(client, "G1").status_code == 409


def test_revoke_g1_does_not_touch_g3(client):
    _pass_grounding(client)
    for branch in ("G1", "G3"):
        _complete(client, branch)
        _commission_branch(client, branch)
        _accept(client, branch)
    r = client.post("/api/installation/acceptances/revoke", headers=h(OWNER), json={
        "project_no": PROJECT, "branch_code": "G1", "reason": "业主要求退回 G1 复核"})
    assert r.status_code == 200
    assert _branch(client, "G1")["accepted"] is False
    # 退回 G1 不能撤销 G3 已生效的验收
    g3 = _branch(client, "G3")
    assert g3["accepted"] is True and g3["status"] == "accepted"


# ---------- 安装扫码约束 ----------

def test_duplicate_module_and_slot_binding_blocked(client):
    # 同一模组重复绑定
    r = client.post("/api/installation/bindings", headers=h(INSTALLER), json={
        "project_no": PROJECT, "branch_code": "G1", "module_serial": "F3-G1-02",
        "slot_no": "G1-S9", "harness_no": "H-X", "protector_no": "PR-X"})
    assert r.status_code == 409 and "已在支路" in r.json()["message"]
    # 同槽位重复占用（先登记新模组）
    client.post("/api/installation/modules", headers=h(INSTALLER), json={
        "project_no": PROJECT, "serial_no": "F3-NEW-1", "model": "F3"})
    r = client.post("/api/installation/bindings", headers=h(INSTALLER), json={
        "project_no": PROJECT, "branch_code": "G1", "module_serial": "F3-NEW-1",
        "slot_no": "G1-S1", "harness_no": "H-X", "protector_no": "PR-X"})
    assert r.status_code == 409 and "占用" in r.json()["message"]


# ---------- 两种安排对比 ----------

def test_arrangement_comparison_metrics(client):
    # 接地未合格：两种安排首批容量均为 0
    cmp0 = client.get(f"/api/installation/arrangements/{PROJECT}/compare",
                      headers=h(ENGINEER)).json()
    assert all(p["first_batch_capacity_f3"] == 0 for p in cmp0["arrangements"])

    _pass_grounding(client)
    cmp = client.get(f"/api/installation/arrangements/{PROJECT}/compare",
                     headers=h(ENGINEER)).json()
    plan_a, plan_b = cmp["arrangements"]
    # 安排 A：等替换件单窗口，次日一次交付 7 台，1 次停送电、全场 1 次通知
    assert plan_a["key"] == "wait_single_window"
    assert plan_a["first_batch_capacity_f3"] == 7
    assert plan_a["power_cycles"] == 1
    assert plan_a["notification_scope"] == "site_wide"
    assert plan_a["unaccepted_branches_at_first_batch"] == []
    # 安排 B：隔离 G2，当日先交付 G1/G3 五台，2 次停送电、分批通知、两次交接
    assert plan_b["key"] == "isolate_g2_phased"
    assert plan_b["first_batch_capacity_f3"] == 5
    assert plan_b["first_batch_branches"] == ["G1", "G3"]
    assert plan_b["unaccepted_branches_at_first_batch"] == ["G2"]
    assert plan_b["power_cycles"] == 2
    assert plan_b["notification_scope"] == "branch"
    assert plan_b["site_handovers"] == 2
    # 对比表含四个规定维度
    metrics = {row["metric"] for row in cmp["comparison_table"]}
    assert {"首批可用 F3 容量（台）", "停送电循环（次）", "首批未验支路", "通知范围"} <= metrics


def test_power_events_counted(client):
    _pass_grounding(client)
    _complete(client, "G1")
    _power(client, "G1", "power_on")
    _power(client, "G1", "power_off")
    events = client.get(f"/api/installation/power-events/{PROJECT}",
                        headers=h(ENGINEER)).json()
    kinds = [e["kind"] for e in events]
    assert kinds.count("power_on") == 1 and kinds.count("power_off") == 1


# ---------- 角色鉴权 ----------

def test_role_enforcement(client):
    # 安装队不能签接地/调试回执
    r = client.post(
        "/api/installation/grounding", headers=h(INSTALLER),
        json={"project_no": PROJECT, "attempt": "first", "passed": True})
    assert r.status_code == 401
    # 业主不能扫码绑定
    r = client.post("/api/installation/bindings", headers=h(OWNER), json={
        "project_no": PROJECT, "branch_code": "G1", "module_serial": "F3-G1-01",
        "slot_no": "G1-S1", "harness_no": "H", "protector_no": "PR"})
    assert r.status_code == 401
    # 工程师不能替业主验收
    r = client.post("/api/installation/acceptances", headers=h(ENGINEER),
                    json={"project_no": PROJECT, "branch_code": "G1"})
    assert r.status_code == 401
    # admin 具备工程师能力
    r = client.post("/api/installation/grounding", headers=h(ADMIN),
                    json={"project_no": PROJECT, "attempt": "first", "passed": True})
    assert r.status_code == 200


def test_notification_scope_records(client):
    r = client.post("/api/installation/notifications", headers=h(ENGINEER), json={
        "project_no": PROJECT, "scope": "site_wide",
        "message": "统一调试窗口通知：三支一次验收"})
    assert r.status_code == 200 and r.json()["notification"]["scope"] == "site_wide"
    r = client.post("/api/installation/notifications", headers=h(ENGINEER), json={
        "project_no": PROJECT, "scope": "branch", "branch_code": "G2",
        "message": "G2 保持锁定，次日补充验收"})
    assert r.status_code == 200 and r.json()["notification"]["branch_id"] is not None
    notes = client.get(f"/api/installation/notifications/{PROJECT}", headers=h(ENGINEER)).json()
    assert len(notes) == 2
