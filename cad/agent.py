"""The agent: model + tools, the reviewer loop, and the function that runs one user message."""
import base64
import json
import os
import time
import uuid

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.errors import GraphRecursionError

from .codestream import partial_code
from .config import MAX_CRITIC_ROUNDS, MAX_STEPS, critic_llm, model
from .prompts import CRITIC_PROMPT, RENDER, SYSTEM
from .state import (emitters, last_active, last_run, param_notes, ran_code, requests_log, resets, sandboxes,
                    stop_flags, timers, ui_shown)

from .tools import get_design_principles, run_cadquery, show_choices


def repair_messages(messages):
    """If a build is interrupted (Stop, closed tab, user talking over the agent), a tool call is left without
    a result and the model API rejects every later turn. Fill in the missing result."""
    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    fixed = []
    for m in messages:
        fixed.append(m)
        if isinstance(m, AIMessage):
            for call in m.tool_calls:
                if call["id"] not in answered:
                    fixed.append(ToolMessage("Interrupted before it finished.", tool_call_id=call["id"]))
    return fixed


class RepairInterruptedTools(AgentMiddleware):
    def wrap_model_call(self, request, handler):
        return handler(request.override(messages=repair_messages(request.messages)))

    async def awrap_model_call(self, request, handler):
        return await handler(request.override(messages=repair_messages(request.messages)))


def make_agent(checkpointer=None, system=SYSTEM, middleware=()):
    return create_agent(model, [run_cadquery, show_choices, get_design_principles], system_prompt=system,
                        checkpointer=checkpointer, middleware=[RepairInterruptedTools(), *middleware])


agent = make_agent(MemorySaver())  # history lives in server memory only
studio_graph = make_agent()        # for LangGraph Studio, which brings its own persistence


def text_of(content):
    """Extract only user-facing text; never mistake a reasoning block for the final answer."""
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        if content.get("type") in ("text", "output_text"):
            return str(content.get("text") or content.get("content") or "")
        return ""
    if isinstance(content, (list, tuple)):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") in ("text", "output_text"):
                parts.append(str(block.get("text") or block.get("content") or ""))
            else:
                block_type = getattr(block, "type", None)
                if block_type in ("text", "output_text"):
                    parts.append(str(getattr(block, "text", "") or ""))
        return "".join(parts)
    return str(getattr(content, "text", "") or "")


def critique(sid, final_text, use):
    """Fails open: if anything goes wrong the reviewer is skipped so it can never block the user."""
    try:
        sb = sandboxes[sid]
        sb.fs.upload_file(RENDER.encode(), "/tmp/render.py")
        r = sb.process.exec("python /tmp/render.py", timeout=120)
        if r.exit_code != 0:
            return {"note": "Reviewer skipped: could not render views."}
        summary = (f"USER REQUESTS (word for word):\n" + "\n".join(f"- {t}" for t in requests_log.get(sid, [])) +
                   f"\n\nTHE AGENT'S FINAL MESSAGE:\n{final_text}\n\nMODEL REPORT:\n{json.dumps(last_run[sid]['metrics'])}")
        content = [{"type": "text", "text": summary}]
        for name in ("isometric", "front", "left", "top"):
            b64 = base64.b64encode(sb.fs.download_file(f"/tmp/view_{name}.jpg")).decode()
            content += [{"type": "text", "text": f"{name} view:"}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]
        reply = critic_llm.invoke([SystemMessage(content=CRITIC_PROMPT), HumanMessage(content=content)])
        t = (getattr(reply, "usage_metadata", None) or {}).get("total_tokens", 0)
        use["critic_tokens"] += t; use["total_tokens"] += t
        raw = text_of(reply.content)
        verdict = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
        if verdict.get("verdict") not in ("complete", "incomplete", "needs_user"):
            verdict["verdict"] = "complete"
        return verdict
    except Exception as e:
        return {"note": f"Reviewer skipped: {type(e).__name__}"}


def feedback_message(c):
    missing = "\n".join(f"- {m}" for m in c.get("missing", [])) or "- (not specified)"
    return ("A reviewer checked your finished work against the user's requests, using rendered views and the model report, "
            f"and says it is NOT complete yet.\n\nMissing or wrong:\n{missing}\n\nReviewer's notes: {c.get('feedback', '')}\n\n"
            "Fix these by running an updated full script, then finish again. If you believe the reviewer is wrong about "
            "something, say so in your final message instead of changing work that is already correct.")


def run_agent(sid, message, emit):
    emitters[sid] = emit
    stop_flags.discard(sid)
    ui_shown.discard(sid)
    requests_log.setdefault(sid, []).append(message)
    note = param_notes.pop(sid, None)  # the user moved sliders since the agent last built something
    if note:
        message = note + "\n" + message
    cfg = {"configurable": {"thread_id": f"{sid}-{resets.get(sid, 0)}"}, "recursion_limit": MAX_STEPS * 2 + 1}
    emit("status", "Thinking...")
    t0, timers[sid], last_active[sid] = time.time(), 0.0, time.time()
    use = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "model_calls": 0, "critic_tokens": 0}

    def stream_once(content):
        ran_code[sid], final = False, ""
        bubble = None  # the chat bubble being typed out right now: {"id", "text"}
        calls = {}     # tool call index -> what the model has written of that call so far

        def close_bubble():
            nonlocal bubble
            if bubble:
                emit("text_end", {"id": bubble["id"]})
                bubble = None

        # "messages" gives tokens as the model writes them; "updates" gives each finished message (usage, tool results).
        for mode, payload in agent.stream({"messages": [("user", content)]}, cfg, stream_mode=["updates", "messages"]):
            if sid in stop_flags:
                close_bubble()
                return None
            if mode == "messages":
                chunk = payload[0]  # like the update loop below, this does not depend on a graph node name
                if not isinstance(chunk, AIMessageChunk):
                    continue
                text = text_of(chunk.content)
                if text and (bubble or text.strip()):
                    if not bubble:
                        bubble = {"id": uuid.uuid4().hex[:12], "text": ""}
                        emit("text_start", {"id": bubble["id"], "role": "assistant"})
                    bubble["text"] += text
                    emit("text_delta", {"id": bubble["id"], "delta": text})
                for tc in chunk.tool_call_chunks or []:
                    if bubble:  # words before a tool call are narration: they become the status line, not a chat bubble
                        emit("text_retract", {"id": bubble["id"], "text": bubble["text"].strip()})
                        bubble = None
                    c = calls.setdefault(tc.get("index") or 0, {"name": "", "args": "", "sent": 0})
                    c["name"] = c["name"] or (tc.get("name") or "")
                    c["args"] += tc.get("args") or ""
                    if c["name"] == "run_cadquery":  # the page shows the code while the model is still writing it
                        code = partial_code(c["args"])
                        if code is not None and len(code) > c["sent"]:
                            emit("code_delta", {"start": c["sent"] == 0, "delta": code[c["sent"]:]})
                            c["sent"] = len(code)
                continue
            for node, update in payload.items():
                messages = (update or {}).get("messages", [])
                for m in messages:
                    # Do not depend on a particular graph node name. Middleware and
                    # LangGraph upgrades can change update keys while preserving message types.
                    if isinstance(m, AIMessage):
                        u = getattr(m, "usage_metadata", None) or {}
                        for k in ("input_tokens", "output_tokens", "total_tokens"):
                            use[k] += u.get(k, 0)
                        use["model_calls"] += 1
                        t = text_of(m.content).strip()
                        calls.clear()
                        if m.tool_calls:
                            close_bubble()
                            emit("status", t[:90] if t else "Building model...")
                        elif t:
                            if bubble:  # this reply was already typed out live
                                close_bubble()
                            else:
                                emit("text", t)
                            final = t
                        elif getattr(m, "invalid_tool_calls", None):
                            close_bubble()
                            emit("status", "The model returned an invalid tool call. Trying to recover...")
                    elif isinstance(m, ToolMessage) or node == "tools":
                        emit("status", "Fixing an error..." if '"ok": false' in str(getattr(m, "content", "")) else "Thinking...")
        close_bubble()

        # Some graph/provider combinations do not expose the final assistant text in
        # the update payload. Recover it from the checkpoint before declaring a blank turn.
        if not final:
            try:
                snapshot = agent.get_state(cfg)
                saved = (snapshot.values or {}).get("messages", [])
                for saved_message in reversed(saved):
                    if isinstance(saved_message, AIMessage) and not saved_message.tool_calls:
                        recovered = text_of(saved_message.content).strip()
                        if recovered:
                            emit("text", recovered)
                            final = recovered
                            break
            except Exception:
                pass
        return final

    try:
        content = message
        for rnd in range(MAX_CRITIC_ROUNDS + 1):
            final = stream_once(content)
            if final is None:
                emit("text", "Stopped.")
                break
            if sid in ui_shown:  # the agent asked the user something with buttons: wait for the answer
                ui_shown.discard(sid)
                break
            if not final:
                emit("text", "I finished processing, but the model did not return a readable reply. Please try again. If this continues, the model response needs checking in the server logs.")
                break
            if critic_llm is None or not ran_code.get(sid) or sid not in last_run:
                break
            emit("status", "A reviewer is checking the result...")
            c = critique(sid, final, use)
            if c.get("note"):
                emit("status", c["note"])
                break
            emit("critic", {"verdict": c.get("verdict"), "missing": c.get("missing", []), "round": rnd + 1})
            if c.get("verdict") == "incomplete" and rnd < MAX_CRITIC_ROUNDS:
                content = feedback_message(c)
                continue
            break
    except GraphRecursionError:
        emit("text", "I hit the step limit for one message. Tell me what to adjust and I'll continue.")
    finally:
        total, sandbox_s = time.time() - t0, timers.pop(sid, 0.0)
        use.update(seconds=round(total, 1), sandbox_seconds=round(sandbox_s, 1), model_seconds=round(max(total - sandbox_s, 0), 1))
        pin, pout = os.getenv("PRICE_IN_PER_M"), os.getenv("PRICE_OUT_PER_M")  # optional, USD per million tokens
        if pin and pout:
            use["cost_usd"] = round(use["input_tokens"] * float(pin) / 1e6 + use["output_tokens"] * float(pout) / 1e6, 5)
        emit("usage", use)
