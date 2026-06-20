import requests
from datetime import datetime, timedelta, timezone

BASE = "http://localhost:8000/api/v1"


def _now():
    return datetime.now(timezone.utc)


def test_all():
    print("=" * 70)
    print("调度工作台能力 + 接口口径收尾 - 验证测试")
    print("=" * 70)

    print("\n" + "=" * 70)
    print("准备数据：2辆车各2张在途运单，上报超温遥测触发预警")
    print("=" * 70)

    plates = ["工作台A01", "工作台B02"]
    waybill_ids = {}
    for plate in plates:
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
                "planned_route": f"{plate}测试路线",
                "loading_point": "起点",
                "loading_latitude": 39.9,
                "loading_longitude": 116.4,
                "unloading_point": "终点",
                "unloading_latitude": 31.2,
                "unloading_longitude": 121.5,
                "eta": eta,
            })
            wb = r.json()
            waybill_ids.setdefault(plate, []).append(wb["id"])
            requests.patch(f"{BASE}/waybills/{wb['id']}/status?status=in_transit")

    print(f"  创建运单: {waybill_ids}")

    now = _now()
    for plate in plates:
        for i in range(6):
            ts = now + timedelta(minutes=i)
            requests.post(f"{BASE}/telemetry", json={
                "license_plate": plate,
                "latitude": 39.9 + 0.01 * i,
                "longitude": 116.4 + 0.01 * i,
                "compartment_temp": -16.0 + i * 0.5 if plate == "工作台A01" else 3.0 + i * 0.5,
                "speed_kmh": 50.0,
                "timestamp": ts.isoformat(),
            })

    print("  遥测上报完成，预警已触发")

    print("\n" + "=" * 70)
    print("需求1：按车辆聚合的待办视图")
    print("=" * 70)

    r = requests.get(f"{BASE}/alerts/todo/vehicles")
    todo = r.json()
    print(f"  全部车辆待办: {len(todo)} 辆车")
    for item in todo:
        print(f"    {item['license_plate']}: 未关闭={item['unclosed_alert_count']}, "
              f"最新温度={item['latest_temp']}°C, "
              f"最紧急预警={item['most_urgent_alert']['alert_level'] if item['most_urgent_alert'] else '无'}")
    assert len(todo) >= 2

    r = requests.get(f"{BASE}/alerts/todo/vehicles?license_plate=工作台A01")
    todo_filtered = r.json()
    print(f"  按车牌筛选 '工作台A01': {len(todo_filtered)} 辆车")
    assert len(todo_filtered) == 1
    assert todo_filtered[0]["license_plate"] == "工作台A01"

    wb_id_a01 = waybill_ids["工作台A01"][0]
    r = requests.get(f"{BASE}/alerts/todo/vehicles?waybill_id={wb_id_a01}")
    todo_by_wb = r.json()
    print(f"  按运单号筛选 '{wb_id_a01}': {len(todo_by_wb)} 辆车")
    assert len(todo_by_wb) >= 1

    r = requests.get(f"{BASE}/alerts/todo/vehicles?alert_level=critical")
    todo_critical = r.json()
    print(f"  按预警等级筛选 critical: {len(todo_critical)} 辆车")

    r = requests.get(f"{BASE}/alerts/todo/vehicles?process_status=pending")
    todo_pending = r.json()
    print(f"  按处理状态筛选 pending: {len(todo_pending)} 辆车")
    assert len(todo_pending) >= 2
    print("  ✓ 车辆待办视图接口正常，支持多维度筛选")

    print("\n" + "=" * 70)
    print("需求2：预警处理流水")
    print("=" * 70)

    r = requests.get(f"{BASE}/alerts?license_plate=工作台A01&process_status=pending&limit=1")
    alert = r.json()[0]
    alert_id = alert["id"]
    print(f"  选取预警: {alert_id}, 当前状态: {alert['process_status']}")

    transitions = [
        ("acknowledged", "已确认，联系司机中", "调度员张三"),
        ("processing", "已安排检修", "调度员张三"),
        ("closed", "温度恢复正常，关闭", "调度员张三"),
    ]
    for status, note, by in transitions:
        r = requests.patch(f"{BASE}/alerts/{alert_id}/process", json={
            "process_status": status,
            "process_note": note,
            "processed_by": by,
        })
        updated = r.json()
        print(f"  -> {status}: 备注='{note}', 处理人='{by}'")
        assert updated["process_status"] == status

    r = requests.get(f"{BASE}/alerts/{alert_id}/detail")
    detail = r.json()
    logs = detail["process_logs"]
    print(f"  预警详情中处理流水: {len(logs)} 条")
    for log in logs:
        print(f"    {log['from_status']} -> {log['to_status']}, "
              f"备注='{log['note']}', 处理人='{log['processed_by']}', "
              f"时间={log['created_at']}")
    assert len(logs) == 3
    assert logs[0]["from_status"] == "pending"
    assert logs[0]["to_status"] == "acknowledged"
    assert logs[1]["from_status"] == "acknowledged"
    assert logs[1]["to_status"] == "processing"
    assert logs[2]["from_status"] == "processing"
    assert logs[2]["to_status"] == "closed"
    assert logs[2]["note"] == "温度恢复正常，关闭"

    r = requests.get(f"{BASE}/alerts/{alert_id}")
    alert_after = r.json()
    print(f"  列表中展示最新状态: process_status={alert_after['process_status']}, "
          f"process_note='{alert_after['process_note']}', "
          f"processed_by='{alert_after['processed_by']}'")
    assert alert_after["process_status"] == "closed"
    assert alert_after["processed_by"] == "调度员张三"
    print("  ✓ 处理流水完整记录，列表只展示最新状态")

    print("\n" + "=" * 70)
    print("需求3：阈值路径稳定 + 按运单号查车辆概览")
    print("=" * 70)

    for ct in ["frozen", "chilled", "fresh"]:
        r = requests.put(f"{BASE}/thresholds/{ct}", json={
            "continuous_overtemp_seconds": 250,
            "max_temp_offset": 1.5,
        })
        assert r.status_code == 200
        assert r.json()["cargo_type"] == ct
        assert r.json()["continuous_overtemp_seconds"] == 250
        assert r.json()["max_temp_offset"] == 1.5

        r2 = requests.get(f"{BASE}/thresholds/{ct}")
        assert r2.json()["continuous_overtemp_seconds"] == 250
        assert r2.json()["max_temp_offset"] == 1.5
        print(f"  PUT/GET {ct}: 连续超温=250s, 偏移=1.5°C ✓")

    r = requests.put(f"{BASE}/thresholds/invalid", json={"max_temp_offset": 1.0})
    assert r.status_code == 400
    print(f"  PUT /thresholds/invalid: 400 ✓")

    wb_id_b02 = waybill_ids["工作台B02"][0]
    r = requests.get(f"{BASE}/alerts/overview/waybill/{wb_id_b02}")
    ov = r.json()
    print(f"  按运单号查车辆概览 (waybill_id={wb_id_b02}):")
    print(f"    车牌={ov['license_plate']}, 最新温度={ov['latest_temp']}, "
          f"在途运单={ov['in_transit_waybill_count']}, 最高等级={ov['highest_alert_level']}")
    assert ov["license_plate"] == "工作台B02"
    assert ov["in_transit_waybill_count"] == 2

    r2 = requests.get(f"{BASE}/alerts/overview/vehicle/工作台B02")
    ov2 = r2.json()
    assert ov["license_plate"] == ov2["license_plate"]
    assert ov["unhandled_alert_count"] == ov2["unhandled_alert_count"]
    print(f"  与按车牌查询结果一致 ✓")
    print("  ✓ 阈值路径稳定 + 运单号查概览正常")

    print("\n" + "=" * 70)
    print("需求4：客户侧未关闭数按全量计算，列表独立截取")
    print("=" * 70)

    wb_id_a01_frozen = waybill_ids["工作台A01"][0]

    r = requests.get(f"{BASE}/alerts?waybill_id={wb_id_a01_frozen}")
    all_alerts_for_wb = r.json()
    print(f"  运单 {wb_id_a01_frozen} 全部预警: {len(all_alerts_for_wb)} 条")

    for i, a in enumerate(all_alerts_for_wb):
        if a["process_status"] != "closed":
            requests.patch(f"{BASE}/alerts/{a['id']}/process", json={
                "process_status": "closed",
                "process_note": f"批量关闭{i}",
                "processed_by": "测试",
            })
    print(f"  已全部关闭")

    now2 = _now()
    for i in range(15):
        ts = now2 + timedelta(minutes=i)
        requests.post(f"{BASE}/telemetry", json={
            "license_plate": "工作台A01",
            "latitude": 39.9 + 0.01 * i,
            "longitude": 116.4 + 0.01 * i,
            "compartment_temp": -14.0 + i * 0.3,
            "speed_kmh": 40.0,
            "timestamp": ts.isoformat(),
        })
    print(f"  又上报15条超温遥测，触发更多预警")

    r = requests.get(f"{BASE}/alerts/summary/waybill/{wb_id_a01_frozen}")
    summary = r.json()
    print(f"  运单摘要:")
    print(f"    未关闭预警数: {summary['unclosed_alert_count']}")
    print(f"    has_unclosed_alert: {summary['has_unclosed_alert']}")
    print(f"    最近预警列表条数: {len(summary['latest_alerts'])}")
    assert summary["unclosed_alert_count"] > len(summary["latest_alerts"]), \
        f"未关闭数({summary['unclosed_alert_count']})应大于列表截取数({len(summary['latest_alerts'])})"
    assert summary["has_unclosed_alert"] is True
    assert len(summary["latest_alerts"]) <= 5
    print("  ✓ 未关闭数按全量计算，列表只截取5条，互不影响")

    print("\n" + "=" * 70)
    print("全部 4 项功能验证通过！")
    print("=" * 70)


if __name__ == "__main__":
    test_all()
