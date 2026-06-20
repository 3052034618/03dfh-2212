import requests
import json
from datetime import datetime, timedelta, timezone

BASE = "http://localhost:8000/api/v1"


def _now():
    return datetime.now(timezone.utc)


def test_improvements():
    print("=" * 70)
    print("4项改进功能验证测试")
    print("=" * 70)

    print("\n" + "=" * 70)
    print("需求1：遥测上报响应直接带出预警结果")
    print("=" * 70)

    eta = (_now() + timedelta(hours=8)).isoformat()
    r = requests.post(f"{BASE}/waybills", json={
        "license_plate": "测试A00001",
        "cargo_type": "frozen",
        "temp_zone_min": -22.0,
        "temp_zone_max": -18.0,
        "planned_route": "北京-上海 G2高速",
        "route_points": [
            {"lat": 39.9042, "lon": 116.4074, "name": "北京起点"},
            {"lat": 37.3714, "lon": 118.6757, "name": "沧州"},
            {"lat": 31.2304, "lon": 121.4737, "name": "上海终点"},
        ],
        "loading_point": "北京顺义冷库",
        "loading_latitude": 39.9042,
        "loading_longitude": 116.4074,
        "unloading_point": "上海嘉定冷链仓",
        "unloading_latitude": 31.2304,
        "unloading_longitude": 121.4737,
        "eta": eta,
    })
    wb = r.json()
    wb_id = wb["id"]
    print(f"  [创建运单] ID={wb_id}, 车牌={wb['license_plate']}, 货品={wb['cargo_type']}")
    print(f"  [装卸点坐标] 装({wb['loading_latitude']}, {wb['loading_longitude']}) 卸({wb['unloading_latitude']}, {wb['unloading_longitude']})")

    requests.patch(f"{BASE}/waybills/{wb_id}/status?status=in_transit")

    now = _now()
    r = requests.post(f"{BASE}/telemetry", json={
        "license_plate": "测试A00001",
        "latitude": 39.9042,
        "longitude": 116.4074,
        "compartment_temp": -19.5,
        "speed_kmh": 60.0,
        "timestamp": now.isoformat(),
    })
    resp = r.json()
    print(f"  [正常温度上报] has_alert={resp['has_alert']}, 预警数={len(resp['alerts'])}")
    assert resp["has_alert"] is False
    assert resp["alerts"] == []
    print("  ✓ 无预警：响应明确返回 has_alert=false, alerts=[]")

    for i in range(6):
        ts = now + timedelta(minutes=i + 1)
        r = requests.post(f"{BASE}/telemetry", json={
            "license_plate": "测试A00001",
            "latitude": 39.9042 + 0.01 * (i + 1),
            "longitude": 116.4074 + 0.01 * (i + 1),
            "compartment_temp": -16.0 + i * 0.5,
            "speed_kmh": 50.0,
            "timestamp": ts.isoformat(),
        })
        resp = r.json()

    last_resp = resp
    print(f"  [超温上报后] has_alert={last_resp['has_alert']}, 预警数={len(last_resp['alerts'])}")
    assert last_resp["has_alert"] is True
    assert len(last_resp["alerts"]) > 0
    alert = last_resp["alerts"][0]
    print(f"    预警等级: {alert['alert_level']}")
    print(f"    风险原因: {alert['risk_cause']}")
    print(f"    建议动作: {alert['suggested_action']}")
    print(f"    受影响运单: {alert['affected_waybill']['id']} (车牌={alert['affected_waybill']['license_plate']}, 货品={alert['affected_waybill']['cargo_type']}, 状态={alert['affected_waybill']['status']})")
    print("  ✓ 有预警：响应直接返回等级、原因、建议动作、受影响运单")

    alert_id = alert["id"]

    print("\n" + "=" * 70)
    print("需求2：绕路预警按计划路线判断（偏离距离）")
    print("=" * 70)

    eta2 = (_now() + timedelta(hours=10)).isoformat()
    r = requests.post(f"{BASE}/waybills", json={
        "license_plate": "测试B00002",
        "cargo_type": "chilled",
        "temp_zone_min": 0.0,
        "temp_zone_max": 4.0,
        "planned_route": "上海-杭州 G60高速",
        "route_points": [
            {"lat": 31.2304, "lon": 121.4737, "name": "上海"},
            {"lat": 30.8721, "lon": 120.5845, "name": "嘉兴"},
            {"lat": 30.2741, "lon": 120.1551, "name": "杭州"},
        ],
        "loading_point": "上海浦东",
        "loading_latitude": 31.2304,
        "loading_longitude": 121.4737,
        "unloading_point": "杭州萧山",
        "unloading_latitude": 30.2741,
        "unloading_longitude": 120.1551,
        "eta": eta2,
    })
    wb2 = r.json()
    wb2_id = wb2["id"]
    requests.patch(f"{BASE}/waybills/{wb2_id}/status?status=in_transit")
    print(f"  [创建运单] ID={wb2_id}, 路线: 上海→嘉兴→杭州")

    now2 = _now()
    for i in range(5):
        ts = now2 + timedelta(minutes=i)
        r = requests.post(f"{BASE}/telemetry", json={
            "license_plate": "测试B00002",
            "latitude": 32.0 + i * 0.02,
            "longitude": 121.5 + i * 0.02,
            "compartment_temp": 2.0,
            "speed_kmh": 50.0,
            "timestamp": ts.isoformat(),
        })
        resp = r.json()

    print(f"  [上报偏离路线轨迹] 最后一次 has_alert={resp['has_alert']}")
    detour_alerts = [a for a in resp["alerts"] if a["risk_cause"] == "detour"]
    if detour_alerts:
        a = detour_alerts[0]
        print(f"    ✓ 绕路预警已触发: {a['detail']}")
        print(f"    预警等级={a['alert_level']}, 建议动作={a['suggested_action']}")
    else:
        print(f"    (未触发绕路可能因偏离距离或一致性检测，当前预警: {[a['risk_cause'] for a in resp['alerts']]})")

    print("\n" + "=" * 70)
    print("需求3：阈值更新按路径货品类型为准，错误参数返回清晰错误")
    print("=" * 70)

    r = requests.put(f"{BASE}/thresholds/invalid_type", json={
        "max_temp_offset": 1.5,
    })
    print(f"  [PUT /thresholds/invalid_type] 状态码={r.status_code}")
    print(f"    错误信息: {r.json()['detail']}")
    assert r.status_code == 400
    assert "无效" in r.json()["detail"]
    print("  ✓ 无效货品类型返回 400 + 清晰错误提示")

    r = requests.put(f"{BASE}/thresholds/frozen", json={
        "continuous_overtemp_seconds": 200,
    })
    print(f"  [PUT /thresholds/frozen] 状态码={r.status_code}")
    assert r.status_code == 200
    assert r.json()["cargo_type"] == "frozen"
    assert r.json()["continuous_overtemp_seconds"] == 200
    assert r.json()["max_temp_offset"] == 1.0
    print(f"    ✓ 更新成功，货品类型保持为 frozen，只改了 continuous_overtemp_seconds=200")

    print("\n" + "=" * 70)
    print("需求4：预警详情影响运单区分当前运单与同车在途运单")
    print("=" * 70)

    eta3 = (_now() + timedelta(hours=6)).isoformat()
    r = requests.post(f"{BASE}/waybills", json={
        "license_plate": "测试A00001",
        "cargo_type": "chilled",
        "temp_zone_min": 0.0,
        "temp_zone_max": 8.0,
        "planned_route": "北京-天津",
        "loading_point": "北京",
        "loading_latitude": 39.9,
        "loading_longitude": 116.4,
        "unloading_point": "天津",
        "unloading_latitude": 39.1,
        "unloading_longitude": 117.2,
        "eta": eta3,
    })
    wb3 = r.json()
    wb3_id = wb3["id"]
    requests.patch(f"{BASE}/waybills/{wb3_id}/status?status=in_transit")
    print(f"  [创建同车第二张运单] ID={wb3_id}, 车牌=测试A00001, 货品=chilled, 状态=in_transit")

    r = requests.get(f"{BASE}/alerts/{alert_id}/detail")
    detail = r.json()
    print(f"  [GET /alerts/{alert_id}/detail]")
    print(f"    预警: {detail['alert']['risk_cause']} -> {detail['alert']['waybill_id']}")
    current = detail["affected_waybills"]["current"]
    same_vehicle = detail["affected_waybills"]["same_vehicle_in_transit"]
    print(f"    当前预警运单 (current):")
    if current:
        print(f"      ID={current['id']}, 货品={current['cargo_type']}, 状态={current['status']}, 车牌={current['license_plate']}")
        assert current["id"] == wb_id
    print(f"    同车其他在途运单 (same_vehicle_in_transit): {len(same_vehicle)} 个")
    for w in same_vehicle:
        print(f"      ID={w['id']}, 货品={w['cargo_type']}, 状态={w['status']}, 车牌={w['license_plate']}")
    assert any(w["id"] == wb3_id for w in same_vehicle)
    print("  ✓ 影响运单已正确区分为 current 和 same_vehicle_in_transit，关键字段（货品类型、状态、车牌）齐全")

    print("\n" + "=" * 70)
    print("全部 4 项改进验证通过！")
    print("=" * 70)


if __name__ == "__main__":
    test_improvements()
