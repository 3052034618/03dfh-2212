import requests
from datetime import datetime, timedelta, timezone

BASE = "http://localhost:8000/api/v1"


def _now():
    return datetime.now(timezone.utc)


def test_remaining():
    print("=" * 70)
    print("需求3(续) + 需求4 快速验证")
    print("=" * 70)

    plates = ["工作台T01", "工作台T02"]

    wb_id = None
    plate = plates[0]
    r = requests.get(f"{BASE}/waybills?license_plate={plate}")
    wbs = r.json()
    print(f"\n{plate} 的运单: {[(w['id'], w['cargo_type']) for w in wbs]}")
    wb_frozen_id = [w["id"] for w in wbs if w["cargo_type"] == "frozen"][0]
    wb_chilled_id = [w["id"] for w in wbs if w["cargo_type"] == "chilled"][0]

    wb_id = wb_frozen_id

    print("\n需求3：客户摘要时间范围筛选")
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

    print("\n需求4：按运单号过滤车辆待办时统计仅限该运单")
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
        assert t["most_urgent_alert"]["waybill_id"] == wb_frozen_id, \
            f"期望={wb_frozen_id}, 实际={t['most_urgent_alert']['waybill_id']}"
        assert t["unclosed_alert_count"] <= by_plate["unclosed_alert_count"]

    r = requests.get(f"{BASE}/alerts/todo/vehicles?waybill_id={wb_chilled_id}")
    by_wb_chilled = r.json()
    print(f"  按运单chilled(id={wb_chilled_id})查: {len(by_wb_chilled)}辆车")
    if by_wb_chilled:
        t = by_wb_chilled[0]
        print(f"    车={t['license_plate']}, 未关闭数={t['unclosed_alert_count']}, "
              f"最紧急预警的waybill_id={t['most_urgent_alert']['waybill_id'] if t['most_urgent_alert'] else 'N/A'}")
        assert t["most_urgent_alert"]["waybill_id"] == wb_chilled_id, \
            f"期望={wb_chilled_id}, 实际={t['most_urgent_alert']['waybill_id']}"
        assert t["unclosed_alert_count"] <= by_plate["unclosed_alert_count"]

    r = requests.get(f"{BASE}/alerts/todo/vehicle/{plate}/detail?waybill_id={wb_frozen_id}")
    detail_frozen_only = r.json()
    print(f"  分层明细过滤frozen运单: 未关闭={detail_frozen_only['unclosed_total']}, 分组数={len(detail_frozen_only['groups'])}")
    for g in detail_frozen_only["groups"]:
        for wg in g["waybills"]:
            assert wg["waybill"]["id"] == wb_frozen_id, f"不应混入其他运单{wg['waybill']['id']}"
    print("  ✓ 按运单号过滤时，统计和最紧急风险只围绕该运单")

    print("\n" + "=" * 70)
    print("需求3、4验证通过！")
    print("=" * 70)


if __name__ == "__main__":
    test_remaining()
