from app.store import MemoryStore
from app.tools import (
    find_order_id, get_order_status, get_return_policy, get_shopper, list_orders, mask_sensitive,
    ops_metrics, p95, record_run, record_trace, recent_turns, remember_turn,
)


def test_order_status_is_returned_for_the_owning_shopper(store):
    status = get_order_status(store, "SHP-0001", "ORD-5001")
    assert status["status"] == "shipped" and status["carrier"] == "DemoExpress"


def test_order_of_another_shopper_is_not_returned(store):
    assert get_order_status(store, "SHP-0002", "ORD-5001") is None


def test_missing_order_is_not_returned(store):
    assert get_order_status(store, "SHP-0001", "ORD-9999") is None


def test_return_policy_has_a_window(store):
    assert get_return_policy(store)["window_days"] == 30


def test_return_policy_is_none_when_not_seeded(store):
    assert get_return_policy(MemoryStore()) is None


def test_shopper_lookup_and_order_listing(store):
    assert get_shopper(store, "SHP-0001")["name"] == "Test Shopper One"
    assert get_shopper(store, "SHP-9999") is None
    assert [o["order_id"] for o in list_orders(store, "SHP-0002")] == ["ORD-5003"]


def test_contact_details_and_card_numbers_are_masked():
    text = mask_sensitive("mail me at jane@example.test or call +44 7700 900123, card 4111 1111 1111 1111")
    assert "jane@example.test" not in text and "900123" not in text and "4111 1111" not in text
    assert "[email masked]" in text and "[phone masked]" in text and "**** **** **** 1111" in text


def test_dates_are_not_masked_as_phone_numbers():
    assert mask_sensitive("Expected by 2026-12-31") == "Expected by 2026-12-31"


def test_order_id_is_found_in_free_text():
    assert find_order_id("where is ORD-5001 now") == "ORD-5001"
    assert find_order_id("where is my parcel") is None


def test_session_memory_keeps_only_turns_inside_the_ttl(store):
    remember_turn(store, "s1", "user", "old question", now=100.0)
    remember_turn(store, "s1", "user", "recent question", now=1000.0)
    remember_turn(store, "s2", "user", "other session", now=1000.0)
    turns = recent_turns(store, "s1", now=1000.0, ttl_seconds=1800, limit=5)
    assert [t["text"] for t in turns] == ["old question", "recent question"]
    assert [t["text"] for t in recent_turns(store, "s1", now=100.0 + 1801, ttl_seconds=1800, limit=5)] == ["recent question"]
    assert [t["text"] for t in recent_turns(store, "s1", now=2000.0 + 1800, ttl_seconds=1800, limit=5)] == []


def test_recent_turns_respects_the_limit(store):
    for i in range(6):
        remember_turn(store, "s1", "user", f"turn {i}", now=float(i))
    assert [t["text"] for t in recent_turns(store, "s1", now=10.0, ttl_seconds=1800, limit=2)] == ["turn 4", "turn 5"]


def test_p95_and_cost_report_aggregate_without_ids(store):
    assert p95([]) == 0.0
    assert p95([float(i) for i in range(1, 21)]) == 19.0
    record_trace(store, "get_order_status", "ok", 12.5, now=1.0)
    record_trace(store, "get_order_status", "error", 40.0, now=2.0)
    record_run(store, "s1", 50.0, 1, now=1.0)
    record_run(store, "s2", 50.0, 1, now=1.0)
    metrics = ops_metrics(store, cost_model=0.001, cost_tool=0.0, cost_second=0.0)
    assert metrics["tools"]["get_order_status"] == {"calls": 2, "errors": 1, "p95_ms": 40.0}
    assert metrics["sessions"] == 2 and metrics["cost_per_1000_sessions_usd"] == 1.0
    assert "SHP-" not in str(metrics) and "s1" not in str(metrics)


def test_empty_metrics_report_zero_cost(store):
    assert ops_metrics(store, 0.001, 0.0, 0.0)["cost_per_1000_sessions_usd"] == 0.0
