# CAD Agent

Describe a part in chat (or by voice) and an AI agent designs it. It writes CadQuery code, runs it in an isolated
Daytona sandbox, checks the result with a reviewer model, and shows the 3D model next to the chat. Download STEP to
open it in SolidWorks or any CAD tool.

```
browser -> FastAPI (main.py + cad/) -> Gemini via OpenRouter -> CadQuery in a Daytona sandbox -> GLB + STEP
```

## Run it locally
1. `python -m venv venv`, activate it, then `pip install -r requirements.txt`
2. Copy `.env.example` to `.env` and add your OpenRouter and Daytona keys.
3. Once: `python create_snapshot.py` (makes new sandboxes start in seconds instead of minutes).
4. `uvicorn main:app` and open http://127.0.0.1:8000 (skip `--reload`, it restarts the server on every save).

## Layout
| File | What it does |
| --- | --- |
| `main.py` | the web server (FastAPI) |
| `cad/routes.py` | chat, stop, reset, voice token, file upload endpoints |
| `cad/agent.py` | the agent, the reviewer loop, one-message runner |
| `cad/tools.py` | the tools: `run_cadquery`, `get_design_principles` |
| `cad/sandbox.py` | Daytona sandboxes and the snapshot |
| `cad/stt.py` | dictation: audio from the mic button in, text out (Groq Whisper) |
| `cad/codestream.py` | reads the code out of a tool call while the model is still writing it |
| `cad/prompts.py` | every prompt and the scripts that run inside the sandbox |
| `cad/guard.py` | blocks risky code before it runs |
| `cad/config.py`, `cad/state.py`, `cad/lifecycle.py` | settings, in-memory session state, clean-up |
| `voice_agent.py` | LiveKit voice worker (`python voice_agent.py dev`, or the Dockerfile for the cloud) |
| `create_snapshot.py` | one-time Daytona snapshot builder |
| `studio.py`, `langgraph.json` | open the agent in LangGraph Studio: `langgraph dev` |

## Notes
- Live build: the agent marks stages with `snap("label", wp)`. The page replays them step by step, streams the chat
  text and shows the code as it is written. Slider rebuilds skip the stages.
- Two voice features: the dictation button (speech to text in the message box, Groq Whisper via `/api/transcribe`)
  and the LiveKit voice call (a live conversation: Groq speech to text, Deepgram voice).
- Nothing is saved to a database. Conversations and files live in server memory and are wiped after `IDLE_MINUTES`.
- The safety check is a speed bump. The Daytona sandbox is the real boundary.
- Voice: the website and the worker need the same LiveKit project. If the worker runs elsewhere, set `WEB_URL` and
  `UPLOAD_TOKEN` on both.
