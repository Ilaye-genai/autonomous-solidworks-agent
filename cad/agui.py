"""AG-UI style events: one event format for the browser, whether it comes from the chat stream or a voice call.

AG-UI (https://github.com/ag-ui-protocol/ag-ui) is an open protocol for sending an agent's work to a web page as
small JSON events. This file writes those events by hand, so there is nothing extra to install.
Standard events are used where one fits (run start/finish/error, text messages). Everything specific to this app
(the 3D model, build steps, buttons, sliders) travels in CUSTOM events, which the protocol provides for that.

The rest of the code keeps calling emit(kind, data). translate() turns each call into AG-UI events."""
import json
import time
import uuid


def _event(kind: str, **fields) -> dict:
    return {"type": kind, "timestamp": int(time.time() * 1000), **fields}


def run_started(thread_id: str, run_id: str) -> dict:
    return _event("RUN_STARTED", threadId=thread_id, runId=run_id)


def run_finished(thread_id: str, run_id: str) -> dict:
    return _event("RUN_FINISHED", threadId=thread_id, runId=run_id)


def run_error(message: str) -> dict:
    return _event("RUN_ERROR", message=str(message))


def custom(name: str, value) -> dict:
    return _event("CUSTOM", name=name, value=value)


def message(role: str, text: str) -> list:
    """A whole message as START, CONTENT, END. A streaming agent would send many CONTENT events instead."""
    mid = uuid.uuid4().hex[:12]
    return [_event("TEXT_MESSAGE_START", messageId=mid, role=role),
            _event("TEXT_MESSAGE_CONTENT", messageId=mid, delta=text),
            _event("TEXT_MESSAGE_END", messageId=mid)]


def translate(kind: str, data) -> list:
    """Turn one emit(kind, data) call into a list of AG-UI events."""
    if kind == "text":
        return message("assistant", str(data)) if str(data).strip() else []
    if kind == "text_start":  # a message typed out live: START, many CONTENT events, END
        return [_event("TEXT_MESSAGE_START", messageId=data["id"], role=data.get("role", "assistant"))]
    if kind == "text_delta":
        return [_event("TEXT_MESSAGE_CONTENT", messageId=data["id"], delta=data["delta"])] if data.get("delta") else []
    if kind == "text_end":
        return [_event("TEXT_MESSAGE_END", messageId=data["id"])]
    if kind == "voice_text":  # a line that was spoken or typed during a voice call
        text = str(data.get("text", ""))
        return message("user" if data.get("role") == "user" else "assistant", text) if text.strip() else []
    if kind == "error":
        return [run_error(data)]
    return [custom(kind, data)]  # status, model, build_step, code_delta, text_retract, step, critic, usage, ui


def sse(event: dict) -> str:
    return f"data: {json.dumps(event)}\n\n"
