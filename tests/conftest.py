"""Shared setup. The tests never call a model, the network or SOLIDWORKS.

LangChain, LangGraph and deepagents are always replaced with small fakes, so results are
the same on every machine. FastAPI is faked only if it is not installed. The tests call
the route functions directly, so they do not cover HTTP routing.
"""
import json
import os
import sys
import types

import dotenv
import pytest

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
sys.path.insert(0, SRC)

# Never read the real .env file or real settings during tests.
dotenv.load_dotenv = lambda *a, **k: False
for _name in ("MODEL", "PROVIDER_ONLY", "ALLOW_FALLBACKS", "MAX_STEPS", "MAX_SESSIONS",
              "CRITIC", "CRITIC_MODEL", "CRITIC_VIEWS", "MAX_CRITIC_ROUNDS", "MAX_COST_USD",
              "SAVE_DIR", "STT_MODEL", "SCALEDOWN_API_KEY", "HOST", "PORT", "UI_PASSWORD", "SECRET"):
    os.environ.pop(_name, None)
os.environ["OPENROUTER_API_KEY"] = "test-key"
os.environ["LANGSMITH_TRACING"] = "false"


def _module(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


class _Anything:
    def __init__(self, *args, **kwargs):
        self.args, self.kwargs = args, kwargs


class _Message:
    def __init__(self, content=None):
        self.content = content


class _GraphRecursionError(Exception):
    pass


_module("langchain_openai", ChatOpenAI=_Anything)
_module("langchain_core")
_module("langchain_core.callbacks", BaseCallbackHandler=object)
_module("langchain_core.messages", HumanMessage=_Message, SystemMessage=_Message)
_module("langchain_core.tools", tool=lambda f: f)  # tools stay plain functions
_module("langgraph")
_module("langgraph.checkpoint")
_module("langgraph.checkpoint.memory", InMemorySaver=_Anything)
_module("langgraph.errors", GraphRecursionError=_GraphRecursionError)
_module("deepagents", GeneralPurposeSubagentProfile=_Anything, HarnessProfile=_Anything,
        create_deep_agent=_Anything, register_harness_profile=lambda *a, **k: None)

try:
    import fastapi  # noqa: F401
except ImportError:
    class _HTTPException(Exception):
        def __init__(self, status_code, detail=None):
            super().__init__(detail)
            self.status_code, self.detail = status_code, detail

    class _FastAPI:
        def get(self, *a, **k):
            return lambda f: f

        post = get

    _module("fastapi", FastAPI=_FastAPI, HTTPException=_HTTPException, UploadFile=_Anything,
            File=lambda default=None, **k: default, Form=lambda default=None, **k: default,
            Header=lambda default=None, **k: default)
    _module("fastapi.responses", FileResponse=_Anything)

import core  # noqa: E402
import costs  # noqa: E402


@pytest.fixture
def design(tmp_path, monkeypatch):
    """A fresh design in a temporary folder, with all global state reset."""
    monkeypatch.setattr(core, "WORK", str(tmp_path / "workspace"))
    monkeypatch.setattr(core, "SAVE_DIR", str(tmp_path / "saved"))
    monkeypatch.setattr(core, "S", {"design": None, "session": 1})
    monkeypatch.setattr(core, "STATE", {"busy": False, "ran_code": False, "save_ok": False})
    monkeypatch.setattr(core, "EVENTS", [])
    monkeypatch.setattr(costs, "PRICES", {"_loaded": (0.0, 0.0)})  # no price download
    monkeypatch.setitem(costs.CFG, "max_cost", 5.0)
    core.STOP.clear()
    core.new_design()
    yield core
    core.STOP.clear()
    costs.reset()


@pytest.fixture
def events(design):
    """Returns the events of one kind that were emitted so far."""
    return lambda kind: [e for e in design.EVENTS if e["kind"] == kind]


@pytest.fixture
def add_run(design):
    """Write a saved run record, as run_python would."""
    def _add(run_id, ok=True, code="pass", added=(), removed=(), error="", model=None):
        design.write_json(design.dpath("runs", f"{run_id:04d}.json"), {
            "run_id": run_id, "ok": ok, "code": code, "features_added": list(added),
            "features_removed": list(removed), "error": error, "model": model or {}})
    return _add


def read_lines(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]
