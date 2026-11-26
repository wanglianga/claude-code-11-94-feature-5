"""端到端 HTTP 验证：安排 B（隔离 G2，先交付 G1/G3 五台，次日替换 G2 补充验收）。"""
import httpx

BASE = "http://127.0.0.1:8000"
H = lambda u: {"X-Username": u}
PROJECT = "SITE-01"
LADDER = [
    {"step_no": 1, "target_power_kw": 25, "measured_power_kw": 24.8, "voltage_v": 700, "current_a": 36, "temp_c": 32, "ok": True},
    {"step_no": 2, "target_power_kw": 50, "measured_power_kw": 49.7, "voltage_v": 698, "current_a": 72, "temp_c": 38, "ok": True},
    {"step_no": 3, "target_power_kw": 100, "measured_power_kw": 99.2, "voltage_v": 695, "current_a": 144, "temp_c": 45, "ok": True},
]
c = httpx.Client(base_url=BASE, timeout=30)
ok = True


def check(label, cond, extra=""):
    global ok
    print(("✅" if cond else "❌"), label, extra)
    if not cond:
        ok = False


def ov():
    return c.get(f"/api/installation/projects/{PROJECT}/overview", headers=H("u_engineer")).json()


def branch(code):
    return next(b for b in ov()["branches"] if b["branch_code"] == code)


# 0) 初始布局
d = ov()
check("初始可交付 F3 = 5（G1 两台 + G3 三台）", d["deliverable_f3_now"] == 5, str(d["deliverable_f3_now"]))
g2 = branch("G2")
check("G2 因 F2 阻塞", any("F2" in x for x in g2["run_blockers"]), str(g2["run_blockers"]))

# 1) 接地首测失败 → 全场禁上电
r = c.post("/api/installation/grounding", headers=H("u_engineer"),
           json={"project_no": PROJECT, "attempt": "first", "passed": False, "resistance_ohm": 8.0})
check("接地首测失败已记录", r.status_code == 200)
r = c.post("/api/installation/power", headers=H("u_engineer"),
           json={"project_no": PROJECT, "branch_code": "G1", "kind": "power_on"})
check("首测失败时 G1 送电被拒", r.status_code == 409 and "接地" in r.json()["message"])
# 复测通过
r = c.post("/api/installation/grounding", headers=H("u_engineer"),
           json={"project_no": PROJECT, "attempt": "retest", "passed": True, "resistance_ohm": 0.4})
check("接地复测通过", r.status_code == 200 and ov()["grounding_passed"] is True)

# 2) 锁定 G2（全部复测/替换前保持锁定）
r = c.post("/api/installation/lock", headers=H("u_engineer"),
           json={"project_no": PROJECT, "branch_code": "G2", "locked": True, "reason": "F2 待次日 F3 替换，保持锁定"})
check("G2 隔离锁定", r.status_code == 200 and branch("G2")["locked"] is True)
r = c.post("/api/installation/power", headers=H("u_engineer"),
           json={"project_no": PROJECT, "branch_code": "G2", "kind": "power_on"})
check("锁定 G2 送电被拒", r.status_code == 409)

# 3) G1/G3 安装收尾 → 送电 → 四步回执 → 业主签收（五台 F3）
for b in ("G1", "G3"):
    assert c.post("/api/installation/complete-installation", headers=H("u_installer"),
                  json={"project_no": PROJECT, "branch_code": b}).status_code == 200
    assert c.post("/api/installation/power", headers=H("u_engineer"),
                  json={"project_no": PROJECT, "branch_code": b, "kind": "power_on"}).status_code == 200
    for step in ("insulation", "comm", "low_power"):
        rr = c.post("/api/installation/receipts", headers=H("u_engineer"),
                    json={"project_no": PROJECT, "branch_code": b, "step": step, "result": "passed"})
        assert rr.status_code == 200, (b, step, rr.text)
    rr = c.post("/api/installation/receipts", headers=H("u_engineer"),
                json={"project_no": PROJECT, "branch_code": b, "step": "load", "result": "passed", "ladder": LADDER})
    assert rr.status_code == 200, (b, "load", rr.text)
    rr = c.post("/api/installation/acceptances", headers=H("u_owner"),
                json={"project_no": PROJECT, "branch_code": b, "note": "业主按支路签收"})
    check(f"{b} 业主签收", rr.status_code == 200)

d = ov()
check("累计签收容量 = 5", sum(x["accepted_capacity"] for x in d["branches"]) == 5)
check("G2 仍未签收", branch("G2")["accepted"] is False)

# 4) 带载中止原因可保存（售后区分现场范围）
rr = c.post("/api/installation/receipts", headers=H("u_engineer"),
            json={"project_no": PROJECT, "branch_code": "G1", "step": "load", "result": "aborted",
                  "abort_reason": "50% 阶梯温升异常，中止带载", "ladder": LADDER})
check("带载中止回执含原因与阶梯", rr.status_code == 200 and len(rr.json()["receipt"]["ladder"]) == 3)

# 5) 方案对比
cmp = c.get(f"/api/installation/arrangements/{PROJECT}/compare", headers=H("u_engineer")).json()
a, p = cmp["arrangements"]
check("安排A 首批 7 台 / 停送电 1 次 / 全场通知",
      a["first_batch_capacity_f3"] == 7 and a["power_cycles"] == 1 and a["notification_scope"] == "site_wide",
      str((a["first_batch_capacity_f3"], a["power_cycles"])))
check("安排B 首批 5 台 / 停送电 2 次 / 支路通知 / G2 未验",
      p["first_batch_capacity_f3"] == 5 and p["power_cycles"] == 2 and
      p["notification_scope"] == "branch" and p["unaccepted_branches_at_first_batch"] == ["G2"],
      str((p["first_batch_capacity_f3"], p["power_cycles"], p["unaccepted_branches_at_first_batch"])))

# 6) 次日：替换件到场 → 替换 G2 的 F2 → 旧绑定失效留痕、重绑、G2 可运行
r = c.post("/api/installation/modules/arrived", headers=H("u_installer"), json={"serial_no": "F3-RPL-01"})
check("替换 F3 次日到场", r.status_code == 200 and r.json()["module"]["on_site"] is True)
r = c.post("/api/installation/replace", headers=H("u_installer"), json={
    "project_no": PROJECT, "branch_code": "G2", "old_serial": "F2-G2-01", "new_serial": "F3-RPL-01",
    "slot_no": "G2-S1", "harness_no": "H-G2-N1", "protector_no": "PR-G2-N1"})
check("G2 替换重绑成功", r.status_code == 200 and r.json()["binding"]["module_serial"] == "F3-RPL-01")
check("替换后 G2 运行门禁清空", branch("G2")["run_blockers"] == [])
bindings = c.get(f"/api/installation/bindings?project_no={PROJECT}", headers=H("u_installer")).json()
old = [x for x in bindings if x["module_serial"] == "F2-G2-01"][0]
check("F2 旧绑定保留为 superseded 留痕", old["state"] == "superseded" and bool(old["superseded_at"]))

# 7) 解锁 G2 → 调试 → 补充验收
c.post("/api/installation/lock", headers=H("u_engineer"),
       json={"project_no": PROJECT, "branch_code": "G2", "locked": False})
c.post("/api/installation/complete-installation", headers=H("u_installer"),
       json={"project_no": PROJECT, "branch_code": "G2"})
c.post("/api/installation/power", headers=H("u_engineer"),
       json={"project_no": PROJECT, "branch_code": "G2", "kind": "power_on"})
for step in ("insulation", "comm", "low_power"):
    c.post("/api/installation/receipts", headers=H("u_engineer"),
           json={"project_no": PROJECT, "branch_code": "G2", "step": step, "result": "passed"})
c.post("/api/installation/receipts", headers=H("u_engineer"),
       json={"project_no": PROJECT, "branch_code": "G2", "step": "load", "result": "passed", "ladder": LADDER})
r = c.post("/api/installation/acceptances", headers=H("u_owner"),
           json={"project_no": PROJECT, "branch_code": "G2", "note": "次日补充验收"})
check("G2 补充验收通过（全场 7 台 F3）", r.status_code == 200)
check("三支全部签收", all(x["accepted"] for x in ov()["branches"]))

# 8) 局部范围：撤销 G1 不影响 G3
r = c.post("/api/installation/acceptances/revoke", headers=H("u_owner"),
           json={"project_no": PROJECT, "branch_code": "G1", "reason": "退回 G1 复核"})
check("撤销 G1 签收", r.status_code == 200 and branch("G1")["accepted"] is False)
check("G3 已生效验收不受影响", branch("G3")["accepted"] is True and branch("G3")["status"] == "accepted")

# 9) 角色鉴权抽验
r = c.post("/api/installation/grounding", headers=H("u_installer"),
           json={"project_no": PROJECT, "attempt": "first", "passed": True})
check("安装队无权签接地（401）", r.status_code == 401)

print("\n=== E2E RESULT:", "ALL PASS" if ok else "HAS FAILURE", "===")
