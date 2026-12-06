import json
from types import SimpleNamespace

import pytest

import costs
from conftest import read_lines


@pytest.mark.parametrize("usage, estimate, expected", [
    ({"cost": 0.5}, 0.4, (0.5, "billed")),
    ({"cost": 0.1, "is_byok": True, "cost_details": {"upstream_inference_cost": 0.4}}, None,
     (pytest.approx(0.5), "byok")),
    ({"cost": 0}, 0.3, (0.3, "estimated")),
    ({}, 0.3, (0.3, "estimated")),
    ({}, None, (None, None)),
])
def test_call_cost(usage, estimate, expected):
    assert costs.call_cost(usage, estimate) == expected


def test_estimate_uses_list_price(design):
    costs.PRICES["m"] = (0.001, 0.002)
    assert costs.estimate({"prompt_tokens": 100, "completion_tokens": 50}, "m") == pytest.approx(0.2)
    assert costs.estimate({"input_tokens": 100, "output_tokens": 50}, "m") == pytest.approx(0.2)
    assert costs.estimate({}, "m") is None
    assert costs.estimate({"prompt_tokens": 1, "completion_tokens": 1}, "unknown") is None


def test_failed_price_download_is_not_retried(monkeypatch):
    calls = []

    def get(*a, **k):
        calls.append(1)
        raise OSError("offline")
    monkeypatch.setattr(costs, "PRICES", {})
    monkeypatch.setattr(costs.requests, "get", get)

    assert costs.price("m") is None
    assert costs.price("m") is None
    assert len(calls) == 1


def test_add_call_totals_and_logs(design):
    usage = {"cost": 0.25, "prompt_tokens": 10, "completion_tokens": 5}
    costs.add_call("agent", "m", usage, msg_id="a", seconds=2.0)
    costs.add_call("critic", "m", usage, seconds=1.0)
    costs.add_call("agent", "m", None)

    total = costs.summary()
    assert (total["agent"], total["critic"], total["calls"], total["missing"]) == (0.25, 0.25, 2, 1)
    assert (total["tokens"], total["critic_tokens"], total["critic_seconds"]) == (30, 15, 1.0)
    assert len(read_lines(design.dpath("cost_log.jsonl"))) == 3
    with open(design.dpath("cost.json")) as f:
        assert json.load(f)["calls"] == 2


def test_message_stats_are_returned_once(design):
    costs.add_call("agent", "m", {"cost": 0.1, "total_tokens": 7}, msg_id="x")
    message = SimpleNamespace(id="x")
    assert costs.message_stats(message)["tokens"] == 7
    assert costs.message_stats(message) == {}


def test_budget_cap(design, events):
    costs.CFG["max_cost"] = 1.0
    costs.add_call("agent", "m", {"cost": 1.0})
    assert costs.over_budget() is False  # exactly at the cap is still allowed
    costs.add_call("speech", "m", {"cost": 0.01})
    assert costs.over_budget() is True
    assert "Cost cap reached" in events("error")[0]["text"]


def test_tracker_reads_usage_from_response(design):
    tracker = costs.CostTracker("agent", "m")
    tracker.on_chat_model_start({}, [], run_id="r")
    response = SimpleNamespace(llm_output={"token_usage": {"cost": 0.2}}, generations=[])
    tracker.on_llm_end(response, run_id="r")
    assert costs.summary()["agent"] == 0.2
