import json

import pytest

import core


@pytest.mark.parametrize("code", [
    "import subprocess",
    "import os, socket",
    "from urllib.request import urlopen",
    "open('x.txt', 'w')",
    "eval('1')",
    "import os\nos.remove('x')",
    "model.SaveAs3('x.step', 0, 1)",
    "import win32com.client\nwin32com.client.Dispatch('WScript.Shell')",
    "import win32com.client\nname = 'SldWorks.Application'\nwin32com.client.Dispatch(name)",
])
def test_blocks_dangerous_code(code):
    assert core.check_code(code)


@pytest.mark.parametrize("code", [
    "import math\nmodel.Extension.SelectByID2('Front Plane', 'PLANE', 0, 0, 0, False, 0, null, 0)",
    "import win32com.client\nwin32com.client.Dispatch('SldWorks.Application')",
    "print(model.GetTitle())",
])
def test_allows_solidworks_code(code):
    assert core.check_code(code) is None


def test_syntax_errors_are_left_for_python_to_report():
    assert core.check_code("def (") is None


@pytest.mark.xfail(strict=True, reason="Known gap: the code check can be bypassed")
@pytest.mark.parametrize("code", [
    "import os\nos.replace('a', 'b')",
    "import pathlib\npathlib.Path('x').write_text('')",
    "import os\ngetattr(os, 'sys' + 'tem')('dir')",
    "import os\nf = os.system\nf('dir')",
    "import importlib\nimportlib.import_module('subprocess')",
])
def test_blocks_bypass_attempts(code):
    assert core.check_code(code)


def test_blocked_script_never_runs(design, events, monkeypatch):
    def fail(*a, **k):
        raise AssertionError("a blocked script must not run")
    monkeypatch.setattr(design, "run_agent_code", fail)
    monkeypatch.setattr(design, "inspect_model", fail)

    result = json.loads(design.run_python("import subprocess"))

    assert result["ok"] is False
    assert "guardrail" in result["error"]
    assert design.STATE["ran_code"] is False
    assert design.load_runs() == []
    assert events("status")
