import requests
import json
from datetime import datetime, timedelta

BASE = "http://localhost:8000/api/v1"


def test_full_flow():
    print("=" * 60)
    print("冷藏车路线温漂预警服务 - 集成测试")
    print("=" * 60)

    print("\n[1] 检查服务健康状态")
    r = requests.get("http://localhost:8000/health")
    print(f"  状态: {r.json()}")

    print("\n[2] 查看默认阈值规则")
    r = requests.get(f"{BASE}/thresholds")
    for rule in r.json():
        print(f"  {rule['cargo_type']}: 连续超温{rule['continuous_overtemp_seconds']}s, 升温速率{rule['max_heat_rate_per_min']}°C/min")

    print("\n[3] 创建运单 - 冷冻品")
    eta = (datetime.utcnow() + timedelta(hours=8)).isoformat()
    r = requests.post(f"{BASE}/waybills", json={
        "license_plate": "京A12345",
        "cargo_type": "frozen",
        "temp_zone_min": -22.0,
        "temp_zone_max": -18.0,
        "planned_route": "北京-上海 G2高速",
        "loading_point": "北京顺义冷库",
        "unloading_point": "上海嘉定冷链仓",
        "eta": eta,
    })
    wb = r.json()
    wb_id = wb["id"]
    print(f"  运单ID: {wb_id}, 状态: {wb['status']}")

    print("\n[4] 更新运单状态为在途")
    r = requests.patch(f"{BASE}/waybills/{wb_id}/status?status=in_transit")
    print(f"  状态: {r.json()['status']}")

    print("\n[5] 上报正常温度遥测")
    now = datetime.utcnow()
    r = requests.post(f"{BASE}/telemetry", json={
        "license_plate": "京A12345",
        "latitude": 39.9042,
        "longitude": 116.4074,
        "compartment_temp": -19.5,
        "speed_kmh": 80.0,
        "timestamp": now.isoformat(),
    })
    print(f"  遥测记录ID: {r.json()['id']}")

    print("\n[6] 上报超温遥测 (模拟持续温漂)")
    for i in range(6):
        ts = now + timedelta(minutes=i + 1)
        r = requests.post(f"{BASE}/telemetry", json={
            "license_plate": "京A12345",
            "latitude": 39.9042 + 0.01 * i,
            "longitude": 116.4074 + 0.01 * i,
            "compartment_temp": -16.0 + i * 0.5,
            "speed_kmh": 60.0,
            "timestamp": ts.isoformat(),
        })
        print(f"  第{i+1}条: 温度={-16.0 + i * 0.5}°C")

    print("\n[7] 查询预警记录")
    r = requests.get(f"{BASE}/alerts?license_plate=京A12345")
    alerts = r.json()
    print(f"  共产生 {len(alerts)} 条预警记录")
    for a in alerts:
        print(f"  [{a['alert_level']}] {a['risk_cause']}: {a['detail']}")

    if alerts:
        alert_id = alerts[0]["id"]
        print(f"\n[8] 查看预警详情 (ID: {alert_id})")
        r = requests.get(f"{BASE}/alerts/{alert_id}/detail")
        detail = r.json()
        print(f"  预警等级: {detail['alert']['alert_level']}")
        print(f"  风险原因: {detail['alert']['risk_cause']}")
        print(f"  建议动作: {detail['alert']['suggested_action']}")
        print(f"  影响运单: {len(detail['affected_waybills'])} 个")

        print(f"\n[9] 分发预警到调度大屏和司机App")
        r = requests.post(f"{BASE}/alerts/{alert_id}/distribute", json={
            "alert_id": alert_id,
            "channels": ["dispatch_screen", "driver_app"],
            "targets": {
                "dispatch_screen": "调度中心大屏01",
                "driver_app": "司机张三",
            },
        })
        for d in r.json():
            print(f"  渠道: {d['channel']}, 目标: {d['target']}, 状态: {d['status']}")

    print("\n[10] 测试冰鲜品阈值 (升温速率敏感)")
    eta2 = (datetime.utcnow() + timedelta(hours=6)).isoformat()
    r = requests.post(f"{BASE}/waybills", json={
        "license_plate": "沪B67890",
        "cargo_type": "chilled",
        "temp_zone_min": 0.0,
        "temp_zone_max": 4.0,
        "planned_route": "上海-杭州 G60高速",
        "loading_point": "上海浦东冷库",
        "unloading_point": "杭州萧山配送站",
        "eta": eta2,
    })
    wb2 = r.json()
    wb2_id = wb2["id"]

    r = requests.patch(f"{BASE}/waybills/{wb2_id}/status?status=in_transit")
    now2 = datetime.utcnow()
    for i in range(5):
        ts = now2 + timedelta(minutes=i)
        temp = 3.0 + i * 1.0
        r = requests.post(f"{BASE}/telemetry", json={
            "license_plate": "沪B67890",
            "latitude": 31.2304 + 0.005 * i,
            "longitude": 121.4737 + 0.005 * i,
            "compartment_temp": temp,
            "speed_kmh": 70.0,
            "timestamp": ts.isoformat(),
        })
    r = requests.get(f"{BASE}/alerts?license_plate=沪B67890")
    chilled_alerts = r.json()
    print(f"  冰鲜品产生 {len(chilled_alerts)} 条预警")
    for a in chilled_alerts:
        print(f"  [{a['alert_level']}] {a['risk_cause']}: {a['detail']}")

    print("\n" + "=" * 60)
    print("集成测试完成！")
    print("=" * 60)


if __name__ == "__main__":
    test_full_flow()
