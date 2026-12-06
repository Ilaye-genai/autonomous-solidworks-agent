"""Script execution with real subprocesses, using harmless Python scripts."""
import os

import pytest


@pytest.fixture
def scripts(design, tmp_path, monkeypatch):
    monkeypatch.setattr(design, "HERE", str(tmp_path))

    def write(source):
        path = tmp_path / "script.py"
        path.write_text(source)
        return str(path)
    return write


def test_success(design, scripts):
    result = design.run_file(scripts("print('hello')"), 30)
    assert result["ok"] and result["stdout"].strip() == "hello"


def test_failure_returns_traceback(design, scripts):
    result = design.run_file(scripts("raise ValueError('boom')"), 30)
    assert not result["ok"] and "boom" in result["error"]


def test_timeout_kills_script(design, scripts):
    result = design.run_file(scripts("import time\ntime.sleep(30)"), 1)
    assert not result["ok"] and "Timed out" in result["error"]
    assert design.PROC["p"] is None


def test_output_is_truncated(design, scripts):
    result = design.run_file(scripts("print('x' * 10000)"), 30)
    assert len(result["stdout"]) == 4000


def test_stop_marks_result_as_stopped(design, scripts):
    design.STOP.set()
    result = design.run_file(scripts("print(1)"), 30)
    assert result["error"] == "Stopped by the user."


def test_agent_code_gets_prelude_and_temp_file_is_removed(design, scripts, tmp_path):
    (tmp_path / "sw_prelude.py").write_text("greeting = 'from prelude'\n")
    result = design.run_agent_code("print(greeting)")
    assert result["stdout"].strip() == "from prelude"
    assert not [n for n in os.listdir(tmp_path) if n.startswith("agent_")]


def test_inspect_model_handles_non_json(design, monkeypatch):
    monkeypatch.setattr(design, "run_file",
                        lambda *a, **k: {"ok": False, "stdout": "", "error": "no SOLIDWORKS"})
    assert design.inspect_model() == {"inspect_error": "no SOLIDWORKS"}
