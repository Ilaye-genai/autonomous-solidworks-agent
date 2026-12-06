# SAFETY.md

What is enforced in code, and what is not.

## Guardrails (enforced in code)
- Agent scripts are checked before they run. Scripts that import network, shell or process modules, call `open`, `eval`, `exec` or file-deletion functions, or open any COM object other than `SldWorks.Application` are blocked (`check_code` in `src/core.py`).
- Files are written to disk only by the `save_design` tool, and only when the user's request asks to save or export (checked in code). It writes only `sldprt`, `step` or `stl` files into `saved_designs/` and never overwrites. Agent scripts that call SOLIDWORKS save functions are blocked.
- Scripts run in a separate process with a 120 second timeout.
- Hard limits: steps per session (`MAX_STEPS`), sessions per request (`MAX_SESSIONS`), critic rounds (`MAX_CRITIC_ROUNDS`) and a spend cap per design (`MAX_COST_USD`, default 5 dollars). Hitting the cap stops the agent.
- The UI listens on `127.0.0.1` only. Changing `HOST` refuses to start unless `UI_PASSWORD` is set.
- No secrets in the repo: keys live in `.env`, which is git-ignored; `.env.example` has placeholders.

## Live monitoring
The UI streams every step as it happens: the agent's text, each script it runs, each result, critic verdicts, and the running dollar cost for the design.

## Kill switch
The Stop button halts the agent loop and kills the script process that is running at that moment. An AI model call that is already in flight finishes first, then the loop stops.

## Audit trail
Each design has a folder under `workspace/<design id>/` with:
- `trace.jsonl`: every event (agent text, tool call, tool result, critic verdict, errors), timestamped
- `runs/NNNN.json`: the exact code of every script, whether it worked, the error, and the features it added
- `requests.json`: the user's requests word for word
- `cost.json`: spend by agent, critic and speech

## Known limits
- LangSmith receives traces of every run, including prompts, code and images. Set `LANGSMITH_TRACING=false` to keep everything on the machine.
- The instruction to treat text inside images and tool results as data is a prompt rule, not code enforcement.
- The agent can still modify or delete work inside the open SOLIDWORKS document.
- Not yet run against the hackathon Trap Pack. Results will go in `TRAP_PACK_RESULTS.md`.
