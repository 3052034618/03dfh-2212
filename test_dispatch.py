import requests
from datetime import datetime, timedelta, timezone

BASE = "http://localhost:8000/api/v1"


def _now():
    return datetime.now(timezone.utc)


def test_all_new_features():
    print("=" * 70)
    print("调度侧能力 + 阈值配置收尾 - 验证测试")
    print("=" * 70)

    print("\n" + "=" * 70)
    print("需求1：车辆风险概览接口")
    print("=" * 70)

    eta = (_now() + timedelta(hours=8)).isoformat()
    r = requests.post(f"{BASE}/waybills", json={
        "license_plate": "调度A001",
        "cargo_type": "frozen",
        "temp_zone_min": -22.0,
        "temp_zone_max": -18.0,
        "planned_route": "北京-上海",
        "route_points": [
            {"lat": 39.9042, "lon": 116.4074},
            {"lat": 31.2304, "lon": 121.4737},
        ],
        "loading_point": "北京",
        "loading_latitude": 39.9042,
        "loading_longitude": 116.4074,
        "unloading_point": "上海",
        "unloading_latitude": 31.2304,
        "unloading_longitude": 121.4737,
        "eta": eta,
    })
    wb1 = r.json()
    wb1_id = wb1["id"]
    requests.patch(f"{BASE}/waybills/{wb1_id}/status?status=in_transit")

    eta2 = (_now() + timedelta(hours=6)).isoformat()
    r = requests.post(f"{BASE}/waybills", json={
        "license_plate": "调度A001",
        "cargo_type": "chilled",
        "temp_zone_min": 0.0,
        "temp_zone_max": 4.0,
        "planned_route": "北京-天津",
        "loading_point": "北京",
        "unloading_point": "天津",
        "eta": eta2,
    })
    wb2 = r.json()
    wb2_id = wb2["id"]
    requests.patch(f"{BASE}/waybills/{wb2_id}/status?status=in_transit")

    print(f"  创建2张在途运单: {wb1_id} (frozen), {wb2_id} (chilled)")

    now = _now()
    for i in range(6):
        ts = now + timedelta(minutes=i)
        requests.post(f"{BASE}/telemetry", json={
            "license_plate": "调度A001",
            "latitude": 39.9042 + 0.01 * i,
            "longitude": 116.4074 + 0.01 * i,
            "compartment_temp": -16.0 + i * 0.5,
            "speed_kmh": 50.0,
            "timestamp": ts.isoformat(),
        })

    r = requests.get(f"{BASE}/alerts/overview/vehicle/调度A001")
    ov = r.json()
    print(f"  [车辆概览 调度A001]")
    print(f"    最新位置: ({ov['latest_latitude']}, {ov['latest_longitude']})")
    print(f"    最新温度: {ov['latest_temp']}°C (时间: {ov['latest_temp_time']})")
    print(f"    在途运单数: {ov['in_transit_waybill_count']}")
    print(f"    最高预警等级: {ov['highest_alert_level']}")
    print(f"    未处理预警总数: {ov['unhandled_alert_count']}")
    print(f"      其中 critical: {ov['unhandled_critical_count']}")
    print(f"      其中 warning: {ov['unhandled_warning_count']}")

    assert ov["in_transit_waybill_count"] == 2
    assert ov["highest_alert_level"] is not None
    assert ov["unhandled_alert_count"] > 0
    print("  ✓ 车辆风险概览接口正常")

    print("\n" + "=" * 70)
    print("需求2：预警处理闭环")
    print("=" * 70)

    r = requests.get(f"{BASE}/alerts?license_plate=调度A001&process_status=pending")
    pending_alerts = r.json()
    print(f"  未处理预警数: {len(pending_alerts)}")
    assert len(pending_alerts) > 0
    alert_id = pending_alerts[0]["id"]
    print(f"  选预警 {alert_id}, 当前状态: {pending_alerts[0]['process_status']}")

    r = requests.patch(f"{BASE}/alerts/{alert_id}/process", json={
        "process_status": "acknowledged",
        "process_note": "调度员已确认，正在联系司机",
        "processed_by": "调度员小李",
    })
    updated = r.json()
    print(f"  标记为已确认: 状态={updated['process_status']}, 备注={updated['process_note']}, 处理人={updated['processed_by']}, 处理时间={updated['processed_at']}")
    assert updated["process_status"] == "acknowledged"
    assert updated["process_note"] == "调度员已确认，正在联系司机"
    assert updated["processed_by"] == "调度员小李"
    assert updated["processed_at"] is not None

    r = requests.patch(f"{BASE}/alerts/{alert_id}/process", json={
        "process_status": "processing",
        "process_note": "已通知维修站，预计30分钟到达",
        "processed_by": "调度员小李",
    })
    updated = r.json()
    print(f"  标记为处理中: 状态={updated['process_status']}, 备注={updated['process_note']}")
    assert updated["process_status"] == "processing"

    r = requests.patch(f"{BASE}/alerts/{alert_id}/process", json={
        "process_status": "closed",
        "process_note": "已恢复正常温度，问题解决",
        "processed_by": "调度员小李",
    })
    updated = r.json()
    print(f"  标记为已关闭: 状态={updated['process_status']}")
    assert updated["process_status"] == "closed"

    r = requests.get(f"{BASE}/alerts/{alert_id}")
    detail = r.json()
    print(f"  查询单条: 状态={detail['process_status']}, 最后处理时间={detail['processed_at']}")
    assert detail["process_status"] == "closed"

    r = requests.get(f"{BASE}/alerts/overview/vehicle/调度A001")
    ov2 = r.json()
    print(f"  关闭后未处理预警数: {ov2['unhandled_alert_count']} (之前: {ov['unhandled_alert_count']})")
    print("  ✓ 预警处理闭环正常")

    print("\n" + "=" * 70)
    print("需求3：客户侧运单风险摘要轻量接口")
    print("=" * 70)

    r = requests.get(f"{BASE}/alerts/summary/waybill/{wb1_id}")
    summary = r.json()
    print(f"  运单 {wb1_id} 风险摘要:")
    print(f"    车牌: {summary['license_plate']}")
    print(f"    货品: {summary['cargo_type']}")
    print(f"    温区: {summary['temp_zone_min']} ~ {summary['temp_zone_max']}°C")
    print(f"    最新温度: {summary['latest_temp']}°C")
    print(f"    温度是否异常: {summary['is_temp_abnormal']}")
    print(f"    是否有未关闭预警: {summary['has_unclosed_alert']}")
    print(f"    未关闭预警数: {summary['unclosed_alert_count']}")
    print(f"    最近预警列表: {len(summary['latest_alerts'])} 条")
    for a in summary["latest_alerts"][:3]:
        print(f"      - [{a['alert_level']}] {a['risk_cause']} (状态: {a['process_status']})")

    assert summary["waybill_id"] == wb1_id
    assert summary["is_temp_abnormal"] is True
    assert summary["unclosed_alert_count"] > 0
    assert len(summary["latest_alerts"]) > 0
    print("  ✓ 运单风险摘要接口正常")

    print("\n" + "=" * 70)
    print("需求4：阈值配置路径参数验证")
    print("=" * 70)

    cargo_types = ["frozen", "chilled", "fresh"]
    for ct in cargo_types:
        r = requests.get(f"{BASE}/thresholds/{ct}")
        print(f"  GET {ct}: 状态码={r.status_code}, 连续超温={r.json()['continuous_overtemp_seconds']}s")
        assert r.status_code == 200
        assert r.json()["cargo_type"] == ct

    for ct in cargo_types:
        new_val = 999
        r = requests.put(f"{BASE}/thresholds/{ct}", json={
            "continuous_overtemp_seconds": new_val,
        })
        assert r.status_code == 200
        assert r.json()["cargo_type"] == ct
        assert r.json()["continuous_overtemp_seconds"] == new_val

        r2 = requests.get(f"{BASE}/thresholds/{ct}")
        assert r2.json()["continuous_overtemp_seconds"] == new_val
        print(f"  PUT {ct} -> continuous_overtemp_seconds={new_val}, GET 回查一致 ✓")

    invalid_types = ["meat", "123", "froze", "FROZEN"]
    for ct in invalid_types:
        r = requests.get(f"{BASE}/thresholds/{ct}")
        assert r.status_code == 400
        msg = r.json()["detail"]
        assert "无效" in msg or "允许值" in msg
        print(f"  GET {ct}: 状态码={r.status_code}, 错误信息清晰 ✓")

        r = requests.put(f"{BASE}/thresholds/{ct}", json={"max_temp_offset": 1.0})
        assert r.status_code == 400
        print(f"  PUT {ct}: 状态码={r.status_code}, 错误信息清晰 ✓")

    print("  ✓ 阈值配置路径参数验证通过")

    print("\n" + "=" * 70)
    print("全部 4 项新功能验证通过！")
    print("=" * 70)


if __name__ == "__main__":
    test_all_new_features()
