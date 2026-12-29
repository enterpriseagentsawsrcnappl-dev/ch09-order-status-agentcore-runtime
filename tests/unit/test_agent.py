from app.agent import OrderStatusAgent
from app.config import Settings
from app.llm import OfflineModel
from app.seed import RETURN_POLICY


def test_order_status_question_is_answered_from_the_order_service(agent):
    reply = agent.handle("SHP-0001", "sess-1", "Where is ORD-5001 right now?")
    assert reply.handled and reply.intent == "order_status"
    assert "ORD-5001 is shipped" in reply.answer
    assert reply.tool_calls[0]["tool"] == "get_order_status" and reply.tool_calls[0]["outcome"] == "ok"


def test_return_policy_question_calls_the_policy_tool(agent):
    reply = agent.handle("SHP-0001", "sess-1", "What is your refund policy?")
    assert reply.intent == "return_policy"
    assert RETURN_POLICY["text"] in reply.answer
    assert [c["tool"] for c in reply.tool_calls] == ["get_return_policy"]


def test_unauthenticated_shopper_sees_no_order_and_no_tool_runs(agent, store):
    reply = agent.handle("SHP-9999", "sess-1", "Where is ORD-5001?")
    assert not reply.handled and reply.reason == "not authenticated"
    assert reply.tool_calls == [] and "ORD-5001" not in reply.answer and "shipped" not in reply.answer
    assert store.list("trace") == []


def test_shopper_cannot_see_another_shoppers_order(agent):
    reply = agent.handle("SHP-0002", "sess-2", "Where is ORD-5001?")
    assert reply.reason == "order not found"
    assert "shipped" not in reply.answer and "DemoExpress" not in reply.answer


def test_missing_order_gets_the_same_answer_as_a_foreign_order(agent):
    foreign = agent.handle("SHP-0002", "sess-2", "Where is ORD-5001?")
    missing = agent.handle("SHP-0002", "sess-3", "Where is ORD-7777?")
    assert foreign.answer == missing.answer


def test_order_question_without_an_order_number_asks_for_one(agent):
    reply = agent.handle("SHP-0001", "sess-1", "Where is my parcel?")
    assert reply.reason == "order id needed" and reply.tool_calls == []


def test_follow_up_uses_the_order_from_session_memory(agent):
    agent.handle("SHP-0001", "sess-4", "Where is ORD-5001?")
    reply = agent.handle("SHP-0001", "sess-4", "When will it arrive?")
    assert "ORD-5001" in reply.answer


def test_memory_expires_after_thirty_minutes(agent, clock):
    agent.handle("SHP-0001", "sess-5", "Where is ORD-5001?")
    clock.now += 31 * 60
    reply = agent.handle("SHP-0001", "sess-5", "When will it arrive?")
    assert reply.reason == "order id needed"
    assert reply.trace[0] == "auth:ok" and "memory:0" in reply.trace


def test_every_tool_call_is_traced_with_latency_and_outcome(agent, store):
    agent.handle("SHP-0001", "sess-6", "Where is ORD-5001?")
    agent.handle("SHP-0001", "sess-6", "Where is ORD-7777?")
    traces = store.list("trace")
    assert [t["outcome"] for t in traces] == ["ok", "not_found"]
    assert all(t["latency_ms"] >= 0 and t["tool"] == "get_order_status" for t in traces)


def test_traces_and_replies_contain_no_shopper_id_or_contact_details(agent, store):
    reply = agent.handle("SHP-0001", "sess-7", "Where is ORD-5001? email me at jane@example.test")
    text = str(reply.trace) + str(store.list("trace")) + str(store.list("run"))
    assert "SHP-0001" not in text and "jane@example.test" not in text and "shopper1" not in text


def test_contact_details_in_the_question_are_masked_in_stored_memory(agent, store):
    agent.handle("SHP-0001", "sess-8", "Where is ORD-5001? email jane@example.test")
    stored = [t["text"] for t in store.list("turn")]
    assert all("jane@example.test" not in t for t in stored)


def test_agent_cannot_call_a_tool_outside_the_gateway(agent):
    outcome, result, _ = agent._call("delete_order", "SHP-0001", {}, 0.0)
    assert outcome == "error" and result is None


def test_failed_tool_is_reported_as_an_error_not_as_success(store, settings, clock):
    class BrokenAgent(OrderStatusAgent):
        def _gateway(self, tool, shopper_id, args):
            raise TimeoutError("order service timed out")

    reply = BrokenAgent(store, OfflineModel(), settings, clock=clock).handle("SHP-0001", "s", "Where is ORD-5001?")
    assert not reply.handled and reply.reason == "tool error"
    assert "could not check" in reply.answer and "shipped" not in reply.answer
    assert reply.tool_calls[0]["outcome"] == "error"


def test_each_turn_is_recorded_for_the_cost_report(agent, store):
    agent.handle("SHP-0001", "sess-9", "Where is ORD-5001?")
    runs = store.list("run")
    assert len(runs) == 1 and runs[0]["tool_calls"] == 1


def test_max_steps_bounds_the_number_of_tool_calls(store, clock):
    agent = OrderStatusAgent(store, OfflineModel(), Settings(max_steps=0), clock=clock)
    reply = agent.handle("SHP-0001", "s", "Where is ORD-5001?")
    assert reply.tool_calls == []
