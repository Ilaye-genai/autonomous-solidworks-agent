"""The request loop, session restarts and the critic, with a scripted fake agent."""
from types import SimpleNamespace

import pytest

import costs


def ai(text="", calls=()):
    return SimpleNamespace(type="ai", content=text, tool_calls=list(calls), id=None)


class FakeAgent:
    def __init__(self, *sessions):
        self.sessions, self.inputs = list(sessions), []

    def stream(self, payload, config, stream_mode):
        self.inputs.append(payload["messages"][0]["content"])
        step = self.sessions.pop(0)
        if isinstance(step, Exception):
            raise step
        yield {"model": {"messages": step}}


def test_text_of(design):
    assert design.text_of("a") == "a"
    assert design.text_of([{"type": "text", "text": "a"}, {"type": "image"}]) == "a[image]"
    assert design.text_of(None) == ""


def test_only_a_message_without_tool_calls_is_final(design, events):
    call = {"name": "run_python", "args": {"code": "x"}}
    assert design.handle_update({"m": {"messages": [ai("plan", [call])]}}) is None
    assert design.handle_update({"m": {"messages": [ai("done")]}}) == "done"
    assert events("tool_call")[0]["args"] == {"code": "x"}


def test_step_limit_starts_a_new_session_with_handoff(design, monkeypatch):
    agent = FakeAgent(design.GraphRecursionError(), [ai("finished")])
    monkeypatch.setattr(design, "agent", agent)
    design.save_request("a flange", 0)

    assert design.stream_agent("a flange") == ("done", "finished")
    assert design.S["session"] == 2
    assert "do not create a new part" in agent.inputs[1]
    assert "a flange" in agent.inputs[1]


def test_gives_up_after_max_sessions(design, monkeypatch):
    errors = [design.GraphRecursionError() for _ in range(design.MAX_SESSIONS)]
    monkeypatch.setattr(design, "agent", FakeAgent(*errors))
    assert design.stream_agent("x") == ("gave_up", None)


def test_stop_and_cost_cap_end_the_stream(design, monkeypatch):
    monkeypatch.setattr(design, "agent", FakeAgent([ai("a")]))
    design.STOP.set()
    assert design.stream_agent("x") == ("stopped", None)
    design.STOP.clear()
    costs.add_call("agent", "m", {"cost": 100})
    assert design.stream_agent("x") == ("capped", None)


@pytest.fixture
def critic(design, monkeypatch):
    """Make the critic model reply with the given text."""
    monkeypatch.setattr(design, "capture", lambda names: ({"top": "abc"}, {}))

    def reply_with(text):
        monkeypatch.setattr(design, "critic_llm",
                            SimpleNamespace(invoke=lambda messages: SimpleNamespace(content=text)))
    return reply_with


def test_critic_parses_json_inside_other_text(design, critic):
    critic('Sure:\n```json\n{"verdict": "incomplete", "missing": ["hole"]}\n```')
    assert design.critique("done") == {"verdict": "incomplete", "missing": ["hole"]}


# The next three record current behaviour: the critic "fails open".
def test_unknown_verdict_counts_as_complete(design, critic):
    critic('{"verdict": "maybe"}')
    assert design.critique("done")["verdict"] == "complete"


def test_unreadable_reply_skips_critic(design, critic):
    critic("no json here")
    result = design.critique("done")
    assert result["verdict"] == "complete" and "Critic skipped" in result["note"]


def test_no_images_skips_critic(design, monkeypatch):
    monkeypatch.setattr(design, "capture", lambda names: ({}, {"all": "x"}))
    assert "no images" in design.critique("done")["note"]


@pytest.fixture
def loop(design, monkeypatch):
    """Run one request with a fake agent and a list of critic verdicts."""
    def run(verdicts, ran_code=True, text="a flange"):
        sent, queue = [], list(verdicts)

        def stream(content):
            sent.append(content)
            design.STATE["ran_code"] = ran_code
            return "done", "finished"
        monkeypatch.setattr(design, "stream_agent", stream)
        monkeypatch.setattr(design, "critique", lambda final: queue.pop(0))
        design.run_request(text, [])
        return sent
    return run


def test_rejection_sends_feedback_to_agent(loop, events):
    sent = loop([{"verdict": "incomplete", "missing": ["no holes"]}, {"verdict": "complete"}])
    assert len(sent) == 2
    assert "no holes" in sent[1]
    assert len(events("final")) == 1


def test_critic_rounds_are_capped(design, loop):
    rejections = [{"verdict": "incomplete"}] * (design.MAX_CRITIC_ROUNDS + 1)
    assert len(loop(rejections)) == design.MAX_CRITIC_ROUNDS + 1


def test_critic_skipped_when_no_code_ran(loop, events):
    assert len(loop([], ran_code=False)) == 1
    assert events("critic") == []


@pytest.mark.parametrize("text, allowed", [
    ("make a gear and save it as STEP", True),
    ("EXPORT the part", True),
    ("make a gear", False),
    ("make a screensaver bracket", False),
])
def test_save_permission_comes_from_request_words(design, loop, text, allowed):
    loop([], ran_code=False, text=text)
    assert design.STATE["save_ok"] is allowed


def test_crash_is_reported_and_agent_freed(design, events, monkeypatch):
    def boom(content):
        raise RuntimeError("model down")
    monkeypatch.setattr(design, "stream_agent", boom)
    design.STATE["busy"] = True

    design.run_request("x", [])

    assert "model down" in events("error")[0]["text"]
    assert design.STATE["busy"] is False
    assert events("idle")


def test_busy_agent_rejects_new_work(design):
    design.STATE["busy"] = True
    assert design.start_task("x", []) is False
    assert design.reset_design() is False
