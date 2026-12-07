"""Reads the "code" argument out of a tool call while the model is still writing it.

A model writes a tool call as JSON, one small piece at a time: {"code": "import cadquery...
The page wants to show that code as it appears, so this turns the half-finished JSON into the text written so far."""
import re

_START = re.compile(r'"code"\s*:\s*"')
_SIMPLE = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f"}


def partial_code(args: str):
    """The text of the "code" value written so far, or None if that key has not started yet."""
    m = _START.search(args)
    if not m:
        return None
    out, i = [], m.end()
    while i < len(args):
        c = args[i]
        if c == '"':  # the string is finished
            break
        if c == "\\":
            if i + 1 >= len(args):  # an escape that is still arriving
                break
            n = args[i + 1]
            if n == "u":
                if i + 6 > len(args):
                    break
                try:
                    out.append(chr(int(args[i + 2:i + 6], 16)))
                except ValueError:
                    pass
                i += 6
                continue
            out.append(_SIMPLE.get(n, n))
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)
