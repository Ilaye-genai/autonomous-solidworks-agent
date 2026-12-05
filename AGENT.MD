# AGENT.md

What the agent is built from. Track: Open Track.

## Models (all through OpenRouter)
- Agent, critic and speech to text: `google/gemini-4-neon` by default (multimodal), routed through OpenRouter to Google AI Studio's Flex tier with reasoning on. `google/gemini-4-hydrogen` is enough for simpler parts. Change with `MODEL`, `CRITIC_MODEL`, `STT_MODEL`, `PROVIDER_ONLY` and `ALLOW_FALLBACKS` in `.env`.
- Optional: ScaleDown (`langchain-scaledown`) to summarise long conversations.

## Stack
Python, LangChain, LangGraph and deepagents (agent loop), FastAPI (UI server), pywin32 (SOLIDWORKS COM API), Pillow, a plain HTML and JavaScript page for the UI, LangSmith for tracing. It runs on a Windows machine or Azure VM with SOLIDWORKS installed.

## Tools the agent has
`run_python` (runs its pywin32 script against SOLIDWORKS), `look_at_model` (rendered views as images), `get_reference_images`, `get_build_history`, `get_run_code`, `get_user_requests`, `get_design_principles`, `save_design` (writes sldprt, step or stl files, only when the user asks).

## How it works without a human
1. A request (text, voice or an image) arrives in the chat UI.
2. The agent plans, builds in small steps, checks a model report after each step and looks at rendered views at checkpoints.
3. When it says it is done and it ran code, a critic model compares the rendered views and the model report with the request and sends the agent back if something is missing (up to 3 rounds).
4. Long jobs restart in a fresh session that rebuilds its picture from the saved build history, so context never grows without limit.

## AI tools used to write this project
Claude (Anthropic) was used as a coding assistant.