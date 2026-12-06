"""Cost tracking for OpenRouter model calls.

Each call is priced from the usage block OpenRouter returns:
  1. usage.cost is what OpenRouter billed. If you bring your own provider key, the provider bills
     the real cost to you directly, so usage.cost_details.upstream_inference_cost is added.
  2. If that is missing, or zero for a model that is not free, the cost is estimated from the token
     counts and the model's list price (this is also how LangSmith prices a run).
A list-price estimate is always kept next to the billed number so the two can be compared.
Every call is logged in the design folder as cost_log.jsonl, with the totals in cost.json.
"""
import json
import os
import threading
import time

import requests
from langchain_core.callbacks import BaseCallbackHandler

LOCK = threading.Lock()
STARTS = {}     # when each model call started, by run id
BY_ID = {}      # cost of each call by message id, so the UI can show it under that message
PRICES = {}     # model id -> (prompt price, completion price) per token
CFG = {"emit": None, "max_cost": 5.0, "folder": None, "url": "https://openrouter.ai/api/v1"}
FRESH = {"agent": 0.0, "critic": 0.0, "speech": 0.0, "calls": 0, "missing": 0,
         "estimated": 0.0, "estimated_only": 0, "tokens": 0, "seconds": 0.0,
         "critic_tokens": 0, "critic_seconds": 0.0}
COST = dict(FRESH)


def configure(emit, max_cost, folder, openrouter_url):
    CFG.update(emit=emit, max_cost=max_cost, folder=folder, url=openrouter_url)


def reset():
    with LOCK:
        COST.clear()
        COST.update(FRESH)
        BY_ID.clear()


def summary():
    with LOCK:
        return dict(COST)


def price(model):
    """(prompt, completion) list price per token for a model, or None."""
    if not PRICES:
        try:
            r = requests.get(CFG["url"] + "/models", timeout=20)
            r.raise_for_status()
            for m in r.json().get("data", []):
                p = m.get("pricing") or {}
                PRICES[m["id"]] = (float(p.get("prompt") or 0), float(p.get("completion") or 0))
        except Exception:
            pass
        PRICES.setdefault("_loaded", (0.0, 0.0))  # so a failed fetch is not retried on every call
    return PRICES.get(model)


def tokens(usage):
    return (usage.get("prompt_tokens", usage.get("input_tokens")),
            usage.get("completion_tokens", usage.get("output_tokens")))


def estimate(usage, model):
    p = price(model)
    pt, ct = tokens(usage)
    if not p or not isinstance(pt, (int, float)) or not isinstance(ct, (int, float)):
        return None
    return pt * p[0] + ct * p[1]


def call_cost(usage, est):
    """Returns (dollars, how) for one call. how is billed, byok or estimated."""
    billed = usage.get("cost")
    upstream = (usage.get("cost_details") or {}).get("upstream_inference_cost")
    if isinstance(billed, (int, float)):
        if usage.get("is_byok") and isinstance(upstream, (int, float)):
            return billed + upstream, "byok"
        if billed == 0 and est:  # nothing billed for a paid model: the provider billed you directly
            return est, "estimated"
        return billed, "billed"
    if est is not None:
        return est, "estimated"
    return None, None


def add_call(source, model, usage, msg_id=None, seconds=0.0):
    usage = usage if isinstance(usage, dict) else {}
    est = estimate(usage, model)
    cost, how = call_cost(usage, est)
    pt, ct = tokens(usage)
    n = int(pt + ct) if isinstance(pt, (int, float)) and isinstance(ct, (int, float)) else int(usage.get("total_tokens") or 0)
    with LOCK:
        if cost is None:
            COST["missing"] += 1
        else:
            COST[source] += cost
            COST["calls"] += 1
            if how == "estimated":
                COST["estimated_only"] += 1
        COST["tokens"] += n
        COST["seconds"] += seconds
        if source == "critic":
            COST["critic_tokens"] += n
            COST["critic_seconds"] += seconds
        if est is not None:
            COST["estimated"] += est
        if msg_id:
            if len(BY_ID) > 200:
                BY_ID.clear()
            BY_ID[msg_id] = {"cost": cost, "tokens": n, "seconds": round(seconds, 1)}
        snapshot = dict(COST)
    try:
        folder = CFG["folder"]()
        row = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "source": source, "model": model,
               "cost": cost, "how": how, "estimated": est, "tokens": n,
               "seconds": round(seconds, 2), "usage": usage}
        with open(os.path.join(folder, "cost_log.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(row, default=str) + "\n")
        with open(os.path.join(folder, "cost.json"), "w", encoding="utf-8") as f:
            json.dump(snapshot, f, indent=2)
    except Exception:
        pass
    return cost


def over_budget():
    with LOCK:
        spent = COST["agent"] + COST["critic"] + COST["speech"]
    if spent > CFG["max_cost"]:
        CFG["emit"]("error", text=f"Cost cap reached (${spent:.2f} of ${CFG['max_cost']:.2f}) for this design, so the agent was stopped. Raise MAX_COST_USD in .env to continue.")
        return True
    return False


def message_stats(m):
    """Cost, tokens and seconds of the model call that produced this AI message ({} if unknown)."""
    with LOCK:
        return BY_ID.pop(getattr(m, "id", None), None) or {}


class CostTracker(BaseCallbackHandler):
    def __init__(self, source, model):
        self.source = source
        self.model = model

    def _start(self, run_id):
        with LOCK:
            if len(STARTS) > 200:
                STARTS.clear()
            STARTS[run_id] = time.time()

    def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
        self._start(run_id)

    def on_llm_start(self, serialized, prompts, *, run_id, **kwargs):
        self._start(run_id)

    def on_llm_end(self, response, *, run_id=None, **kwargs):
        with LOCK:
            began = STARTS.pop(run_id, None)
        seconds = time.time() - began if began else 0.0
        usage, msg_id = (response.llm_output or {}).get("token_usage"), None
        try:
            msg = response.generations[0][0].message
            msg_id = msg.id
            usage = usage or (msg.response_metadata or {}).get("token_usage") or getattr(msg, "usage_metadata", None)
        except Exception:
            pass
        add_call(self.source, self.model, usage, msg_id, seconds)