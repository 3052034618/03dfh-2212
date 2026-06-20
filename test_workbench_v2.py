import requests
from datetime import datetime, timedelta, timezone

BASE = "http://localhost:8000/api/v1"


def _now():
    return datetime.now(timezone.utc)


def test_all():
    print("=" * 70)
    print("调度工作台能力 + 待办筛选口径收尾 - 验证测试")
    print("=" * 70)

    print("\n" + "=" * 70)
    print("准备数据：2辆车，每车2张运单，都触发预警")
    print("=" * 70)

    plates_waybills = {}
    for plate in ["工作台T01", "工作台T02"]:
        plates_waybills[plate] = []
        for i, (ct, tmin, tmax) in enumerate([
            ("frozen", -22.0, -18.0),
            ("chilled", 0.0, 4.0),
        ]):
            eta = (_now() + timedelta(hours=8)).isoformat()
            r = requests.post(f"{BASE}/waybills", json={
                "license_plate": plate,
                "cargo_type": ct,
                "temp_zone_min": tmin,
                "temp_zone_max": tmax,
                "planned_route": f"{plate}路线{i}",
                "loading_point": "起点",
                "unloading_point": "终点",
                "eta": eta,
            })
            wb = r.json()
            plates_waybills[plate].append(wb["id"])
            requests.patch(f"{BASE}/waybills/{wb['id']}/status?status=in_transit")
    print(f"  创建运单: {plates_waybills}")

    now = _now()
    for plate_idx, (plate, wb_ids) in enumerate(plates_waybills.items()):
        base_temp = -16.0 if plate_idx == 0 else 3.0
        for i in range(6):
            ts = now + timedelta(minutes=i)
            requests.post(f"{BASE}/telemetry", json={
                "license_plate": plate,
                "latitude": 39.9 + 0.01 * i,
                "longitude": 116.4 + 0.01 * i,
                "compartment_temp": base_temp + i * 0.5,
                "speed_kmh": 50.0,
                "timestamp": ts.isoformat(),
            })
    print("  遥测上报完成，预警已触发")

    print("\n" + "=" * 70)
    print("需求1：车辆待办分层明细（状态分组 + 运单展开）")
    print("=" * 70)

    plate = "工作台T01"
    r = requests.get(f"{BASE}/alerts/todo/vehicle/{plate}/detail")
    detail = r.json()
    print(f"  [{plate}] 待办分层:")
    print(f"    最新温度: {detail['latest_temp']}°C")
    print(f"    汇总: 未关闭={detail['unclosed_total']}, 处理中={detail['processing_total']}, 已关闭={detail['closed_total']}")
    print(f"    状态分组数: {len(detail['groups'])}")
    for g in detail["groups"]:
        print(f"    ─ {g['status_title']} (共{g['alert_count']}条预警)")
        for wg in g["waybills"]:
            print(f"        运单 {wg['waybill']['id']} (货品={wg['waybill']['cargo_type']}):")
            print(f"          预警数={wg['alert_count']}, 最高等级={wg['highest_alert_level']}")
            print(f"          最近原因={wg['latest_risk_cause']}, 处理进度={wg['latest_process_status']}")
    assert detail["license_plate"] == "工作台T01"
    assert detail["unclosed_total"] > 0
    assert any(g["status_group"] == "unclosed" for g in detail["groups"])
    assert len(detail["groups"]) >= 1
    for g in detail["groups"]:
        for wg in g["waybills"]:
            assert wg["highest_alert_level"] is not None
            assert wg["latest_risk_cause"] is not None
            assert wg["alert_count"] > 0
    print("  ✓ 车辆待办分层明细正常")

    print("\n" + "=" * 70)
    print("需求2：协同场景 - 追加备注 + 重新打开")
    print("=" * 70)

    r = requests.get(f"{BASE}/alerts?license_plate=工作台T01&process_status=pending&limit=1")
    alert = r.json()[0]
    alert_id = alert["id"]
    print(f"  选取预警 {alert_id}, 当前状态={alert['process_status']}")

    r = requests.patch(f"{BASE}/alerts/{alert_id}/process", json={
        "process_status": "closed",
        "process_note": "先关闭一下测试",
        "processed_by": "调度员甲",
    })
    closed = r.json()
    assert closed["process_status"] == "closed"
    print(f"  -> 关闭: 状态={closed['process_status']}, 备注={closed['process_note']}")

    r = requests.post(f"{BASE}/alerts/{alert_id}/note", json={
        "process_note": "追加跟进1：司机已反馈正在检查制冷机",
        "processed_by": "调度员乙",
    })
    logs_after_note = r.json()
    print(f"  追加备注后流水数: {len(logs_after_note)}")
    last_log = logs_after_note[-1]
    print(f"    最后一条流水: from={last_log['from_status']}, to={last_log['to_status']}, note={last_log['note']}, by={last_log['processed_by']}")
    assert last_log["from_status"] == "closed"
    assert last_log["to_status"] == "closed"
    assert "正在检查制冷机" in last_log["note"]

    r = requests.post(f"{BASE}/alerts/{alert_id}/note", json={
        "process_note": "追加跟进2：温度数据回传延迟，需重新评估",
        "processed_by": "调度员丙",
    })
    logs_2 = r.json()
    print(f"  再次追加备注后流水数: {len(logs_2)}")
    last_2 = logs_2[-1]
    assert last_2["note"] == "追加跟进2：温度数据回传延迟，需重新评估"
    print(f"    ✓ 备注2记录成功")

    r = requests.patch(f"{BASE}/alerts/{alert_id}/process", json={
        "process_status": "processing",
        "process_note": "重新打开，需持续监测",
        "processed_by": "调度员甲",
    })
    reopened = r.json()
    assert reopened["process_status"] == "processing"
    print(f"  -> 重新打开为 processing: 状态={reopened['process_status']}")

    r = requests.get(f"{BASE}/alerts/{alert_id}/detail")
    final_detail = r.json()
    all_logs = final_detail["process_logs"]
    print(f"  预警详情完整流水 ({len(all_logs)} 条):")
    for idx, log in enumerate(all_logs, 1):
        print(f"    [{idx}] {log['created_at'][:19]} by {log['processed_by']}: "
              f"{log['from_status']} -> {log['to_status']} | {log['note']}")
    assert len(all_logs) >= 4
    status_flow = [(l["from_status"], l["to_status"]) for l in all_logs]
    assert any(f == "closed" and t == "closed" for (f, t) in status_flow)
    assert any(f == "closed" and t == "processing" for (f, t) in status_flow)
    print("  ✓ 协同流水完整记录：追加备注不改状态、重新打开有迹可循")

    print("\n" + "=" * 70)
    print("需求3：客户摘要时间范围筛选 + 未关闭数量独立计算")
    print("=" * 70)

    wb_id = plates_waybills["工作台T01"][0]

    r = requests.get(f"{BASE}/alerts/summary/waybill/{wb_id}")
    full = r.json()
    print(f"  运单 {wb_id} 无时间筛选:")
    print(f"    未关闭预警数={full['unclosed_alert_count']}, 最近预警列表={len(full['latest_alerts'])}条")

    old_time = (_now() - timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%S")
    r = requests.get(f"{BASE}/alerts/summary/waybill/{wb_id}?start_time={old_time}")
    filtered_old = r.json()
    print(f"  start_time=10天前: 未关闭数={filtered_old['unclosed_alert_count']}, 列表数={len(filtered_old['latest_alerts'])}")
    assert filtered_old["unclosed_alert_count"] == full["unclosed_alert_count"]

    future_start = (_now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S")
    r = requests.get(f"{BASE}/alerts/summary/waybill/{wb_id}?start_time={future_start}")
    filtered_future = r.json()
    print(f"  start_time=未来1天: 未关闭数={filtered_future['unclosed_alert_count']}, 列表数={len(filtered_future['latest_alerts'])}")
    assert filtered_future["unclosed_alert_count"] == full["unclosed_alert_count"]
    assert len(filtered_future["latest_alerts"]) == 0
    print("  ✓ 未关闭数按当前状态独立计算，最近预警列表按时间范围过滤")

    print("\n" + "=" * 70)
    print("需求4：按运单号过滤车辆待办时统计仅限该运单")
    print("=" * 70)

    plate = "工作台T01"
    wb_frozen_id = plates_waybills[plate][0]
    wb_chilled_id = plates_waybills[plate][1]

    r = requests.get(f"{BASE}/alerts/todo/vehicles?license_plate={plate}")
    by_plate = r.json()[0]
    print(f"  按车牌查该车: 未关闭数={by_plate['unclosed_alert_count']}, "
          f"最紧急运单={by_plate['most_urgent_alert']['waybill_id'] if by_plate['most_urgent_alert'] else 'N/A'}")

    r = requests.get(f"{BASE}/alerts/todo/vehicles?waybill_id={wb_frozen_id}")
    by_wb_frozen = r.json()
    print(f"  按运单frozen(id={wb_frozen_id})查: {len(by_wb_frozen)}辆车")
    if by_wb_frozen:
        t = by_wb_frozen[0]
        print(f"    车={t['license_plate']}, 未关闭数={t['unclosed_alert_count']}, "
              f"最紧急预警的waybill_id={t['most_urgent_alert']['waybill_id'] if t['most_urgent_alert'] else 'N/A'}")
        assert t["most_urgent_alert"]["waybill_id"] == wb_frozen_id
        assert t["unclosed_alert_count"] <= by_plate["unclosed_alert_count"]

    r = requests.get(f"{BASE}/alerts/todo/vehicles?waybill_id={wb_chilled_id}")
    by_wb_chilled = r.json()
    print(f"  按运单chilled(id={wb_chilled_id})查: {len(by_wb_chilled)}辆车")
    if by_wb_chilled:
        t = by_wb_chilled[0]
        print(f"    车={t['license_plate']}, 未关闭数={t['unclosed_alert_count']}, "
              f"最紧急预警的waybill_id={t['most_urgent_alert']['waybill_id'] if t['most_urgent_alert'] else 'N/A'}")
        assert t["most_urgent_alert"]["waybill_id"] == wb_chilled_id
        assert t["unclosed_alert_count"] <= by_plate["unclosed_alert_count"]

    r = requests.get(f"{BASE}/alerts/todo/vehicle/{plate}/detail?waybill_id={wb_frozen_id}")
    detail_frozen_only = r.json()
    print(f"  分层明细过滤frozen运单: 未关闭={detail_frozen_only['unclosed_total']}, 分组数={len(detail_frozen_only['groups'])}")
    for g in detail_frozen_only["groups"]:
        for wg in g["waybills"]:
            assert wg["waybill"]["id"] == wb_frozen_id, f"不应混入其他运单{wg['waybill']['id']}"
    print("  ✓ 按运单号过滤时，统计和最紧急风险只围绕该运单")

    print("\n" + "=" * 70)
    print("全部 4 项功能验证通过！")
    print("=" * 70)


if __name__ == "__main__":
    test_all()
