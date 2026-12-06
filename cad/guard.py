"""Safety check for the code the agent writes. A speed bump, not a sandbox: Daytona is the real boundary."""
import ast

BLOCKED_MODULES = {"os", "sys", "subprocess", "socket", "requests", "urllib", "http", "ftplib", "smtplib", "shutil",
                   "ctypes", "multiprocessing", "asyncio", "webbrowser", "paramiko", "pathlib", "importlib",
                   "builtins", "pickle", "tempfile", "threading"}
BLOCKED_CALLS = {"eval", "exec", "compile", "__import__", "open", "system", "popen", "unlink", "rmdir", "getattr", "setattr"}


def check_code(code):
    """Speed bump, not a sandbox: the Daytona sandbox is the real boundary."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None  # Python will report the syntax error itself
    for n in ast.walk(tree):
        mods = []
        if isinstance(n, ast.Import):
            mods = [x.name.split(".")[0] for x in n.names]
        elif isinstance(n, ast.ImportFrom):
            mods = [(n.module or "").split(".")[0]]
        for m in mods:
            if m in BLOCKED_MODULES:
                return f"import of '{m}' is not allowed"
        if isinstance(n, ast.Call):
            f = n.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            if name in BLOCKED_CALLS:
                return f"call to '{name}' is not allowed"
    return None
