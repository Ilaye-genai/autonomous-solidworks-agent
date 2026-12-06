# SOLIDWORKS Agent

An AI agent that designs 3D parts in SOLIDWORKS on its own. You describe a part in the chat (text, voice, or a reference image). The agent writes and runs code that builds the part, looks at pictures of its own work, and a second agent, the critic, checks the result against your request before it finishes.

Hackathon track: Open Track. Demo video: `https://www.youtube.com/watch?v=3skrQ1B4AmY`. More detail: `AGENT.md` (models and stack) and `SAFETY.md` (guardrails, kill switch, audit trail).

## How it works

Everything runs on **one Windows computer**: the chat page you use in the browser, the agent, and SOLIDWORKS. This can be your own PC or, better for long jobs, a cloud VM (see "Why use a VM" below). The only things that leave the computer are model calls (OpenRouter) and traces (LangSmith).

The agent follows the **evaluator-optimizer** pattern (described in Anthropic's "Building effective agents"): a generator builds, an evaluator accepts or sends it back with feedback.

```mermaid
%%{init: {"flowchart": {"htmlLabels": false}}}%%
flowchart TB
    subgraph PC["ONE WINDOWS COMPUTER (a VM is recommended)"]
        BR["Browser: chat UI<br/>text, voice, images, Stop button"]
        subgraph LOOP["Agentic loop: evaluator-optimizer"]
            GEN["Generator agent<br/>plans and writes pywin32 code"]
            CRI{"Critic agent<br/>checks rendered views<br/>and the model report"}
            GEN -->|solution| CRI
            CRI -->|rejected + feedback| GEN
        end
        TOOLS["Tools<br/>run_python, look_at_model, save_design<br/>get_build_history, get_run_code<br/>get_user_requests, get_reference_images<br/>get_design_principles"]
        SW["SOLIDWORKS"]
        STORE[("workspace: trace, runs, cost<br/>saved_designs: files you asked to save")]
        GUARD["Guardrails<br/>code check, step and cost caps, Stop button"]
        OUT(["Finished design"])
        BR -->|request| GEN
        GEN <-->|tool calls| TOOLS
        TOOLS <--> SW
        TOOLS --> STORE
        GUARD -.- TOOLS
        CRI -->|accepted| OUT
        OUT --> BR
    end
    GEN -.->|model calls| OR["OpenRouter<br/>agent, critic and speech models"]
    CRI -.->|model calls| OR
    GEN -.->|traces| LS["LangSmith"]
```

Reading the diagram, step by step:

1. You send a request in the browser chat.
2. The generator agent plans the part and builds it in small steps by calling tools. The code it writes runs in SOLIDWORKS.
3. When the agent says it is finished (and it ran code), the critic compares rendered views and a report on the model with your request.
4. If the critic finds problems, it sends feedback back to the generator (up to 3 rounds). If it accepts, the finished design is reported in the chat.
5. Everything is recorded on disk, so a long job can restart from the record instead of from memory.

| Part | What it does |
| --- | --- |
| Chat UI | Send text, voice or images. Watch every step live, see the cost, tokens and response time under each message, press Stop. |
| Generator agent | Plans the part, builds it step by step, checks a model report after each step. |
| Critic agent | Compares the rendered views and the report with your request. Accepts, or sends the agent back. |
| Tools to build | `run_python` runs the agent's code in SOLIDWORKS. |
| Tools to see | `look_at_model` renders views of the part. `get_reference_images` shows the images you attached. |
| Tools to remember | `get_build_history`, `get_run_code`, `get_user_requests`, `get_design_principles` read the saved record and the design rules. |
| Tool to save | `save_design` writes a file, only when you ask. |
| Guardrails | Block shell, network and file-deleting code. Step, session and cost caps end a run. See `SAFETY.md`. |

## What you need

- **A Windows computer with SOLIDWORKS.** Students can download and install it here: https://www.solidworks.com/product/students
- **Python 3.10 or newer.**
- **An OpenRouter API key** (https://openrouter.ai). The agent, critic and speech-to-text models run through it.
- **A LangSmith API key** (https://smith.langchain.com, free account). It records traces of every model call and tool call. Traces include prompts, code and images. To keep everything on the computer, set `LANGSMITH_TRACING=false`.

## Setup (about 10 minutes)

Do every step on the computer that has SOLIDWORKS. If that is a cloud VM, do all of it inside the VM, including opening the browser.

1. Install SOLIDWORKS from the link above, then open it once so it is signed in and activated.
2. Get this repo: `git clone https://github.com/Ilaye-genai/design-agent`, then open Command Prompt or PowerShell in the repo folder (the one that contains `src`).
3. Create an environment and install the packages:
   - `python -m venv venv`
   - `venv\Scripts\activate`
   - `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` in the repo folder, then open `.env` and set `OPENROUTER_API_KEY` and `LANGSMITH_API_KEY`.
5. Start the app: `python src\app.py`
6. Open http://127.0.0.1:8000 in the browser on the same computer.

## Using it

- **Type a request**, for example "a flange with six bolt holes on a 100 mm circle".
- **Add a reference image** (recommended). Drop, paste or click the box above the message field. The agent and the critic both look at it, and results land much closer to what you picture.
- **Speak instead of typing** with the mic button. The browser needs microphone access.
- **Watch it work.** Each step the agent takes, the code it runs and the critic's verdicts appear in the chat, with the cost, token count and response time (in seconds) under each message. Agent replies are formatted (bold, lists, code).
- **Stop** ends the run and kills the script that is running. **New design** starts a fresh part.
- **Save a design** by asking: end your request with something like "save it as a STEP file". The agent then saves into `saved_designs/` (formats: `sldprt`, `step`, `stl`). It never saves unless you ask and never overwrites an existing file.

## Models and cost

**Models.** The default is `google/gemini-4-neon` through OpenRouter, routed to Google AI Studio's Flex tier with reasoning on. In my tests it gave better results on complex designs. `google/gemini-4-hydrogen` was enough for simpler parts: set `MODEL=google/gemini-4-hydrogen` in `.env`. The critic and speech-to-text use the same model unless you set `CRITIC_MODEL` or `STT_MODEL`. The critic's model must accept images.

**What a run costs depends on the task.** A simple part takes a few steps and costs little. A complex design takes more steps, more time and more tokens, so it costs more.

- The chat shows the cost, token count and response time (in seconds) of every agent message, the totals for the design under the message box, and how long each request took when it finishes.
- The total is what OpenRouter bills, including the provider's charge if you use your own provider key. If a call reports no cost, it is estimated from token counts at the model's list price.
- A separate list-price estimate (token counts times list price, usually close to what LangSmith shows) is kept next to it. If the two differ by more than 5%, the chat shows both.
- Every call is logged in `workspace/<design>/cost_log.jsonl` (cost, tokens, seconds), with totals in `cost.json`.
- `MAX_COST_USD` (default 5 dollars) is a hard cap per design. When it is reached, the agent stops.

## Long-running jobs

A session is limited to `MAX_STEPS` steps (default 60). When it ends, a fresh session starts and rebuilds its picture from the saved record: your requests word for word, every script it ran with its result (`workspace/<design>/runs/`), and new renders of the part. The conversation never grows without limit, and exact code always comes from the saved runs, not from memory.

Optional: set `SCALEDOWN_API_KEY` and run `pip install -U langchain-scaledown` to also summarize the conversation when it passes 300,000 tokens. It is not required.

## Safety in short

- A code check blocks agent scripts that import network, shell or process modules, delete files, or open anything other than SOLIDWORKS.
- Files are written only by `save_design`, only when you ask.
- Hard caps: steps per session, sessions per request, critic rounds and cost per design.
- Stop halts the loop and kills the script that is running.
- The chat page listens on `127.0.0.1` only. Changing `HOST` needs `UI_PASSWORD`.
- Audit trail: `workspace/<design>/trace.jsonl` records every event, and every script is saved with its result.

The code check is a speed bump, not a sandbox. The isolated computer is the real boundary. Details in `SAFETY.md`.

## Configuration

Set these in `.env` (see `.env.example`).

| Setting | Default | What it does |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | none | Required. Model access. |
| `LANGSMITH_API_KEY`, `LANGSMITH_TRACING`, `LANGSMITH_PROJECT` | none, `true`, `solidworks-agent` | Required for traces. Set `LANGSMITH_TRACING=false` to turn tracing off. |
| `MODEL` | `google/gemini-4-neon` | Model for the agent. |
| `PROVIDER_ONLY`, `ALLOW_FALLBACKS` | `google-ai-studio/flex`, `true` | OpenRouter provider routing for the main model. |
| `CRITIC`, `CRITIC_MODEL`, `CRITIC_VIEWS` | `on`, same as `MODEL`, `isometric,front,left,top` | Turn the critic off, pick its model, pick the views it sees. |
| `STT_MODEL` | same as `MODEL` | Model for speech to text. |
| `MAX_COST_USD` | `5` | Hard cost cap per design. |
| `MAX_STEPS`, `MAX_SESSIONS`, `MAX_CRITIC_ROUNDS` | `60`, `8`, `3` | Steps per session, fresh sessions per request, critic send-backs. |
| `SAVE_DIR` | `saved_designs/` | Where `save_design` writes. |
| `SCALEDOWN_API_KEY`, `SUMMARIZE_AT_TOKENS` | none, `300000` | Optional summarizer. |
| `HOST`, `PORT`, `UI_PASSWORD` | `127.0.0.1`, `8000`, none | Where the chat page listens. `UI_PASSWORD` is required if you change `HOST`. |

## Why use a VM

The agent controls Windows through pywin32, so a buggy or misbehaving agent could do real damage on a computer that holds your own files. A cloud Windows VM limits the damage to a machine that holds nothing else of yours, and it keeps working if your own laptop loses power or its battery dies. It is not magic: a VM can still be stopped or deleted, so turn off auto-shutdown for long jobs, keep nothing personal on it, and restrict its outbound network access where you can.

## Project layout

```
repo folder/
  .env.example         copy to .env and add your keys
  requirements.txt
  skills.md            design principles the agent reads before each design
  langgraph.json       optional: inspect the agent in LangGraph Studio (langgraph dev)
  README.md, AGENT.md, SAFETY.md, LICENSE
  src/
    app.py             web server for the chat page
    core.py            agent, critic, tools, guardrails, event log
    costs.py           cost tracking
    sw_prelude.py      connects scripts to SOLIDWORKS
    inspect_model.py   reports on the open part
    capture_views.py   renders views of the part
    save_design.py     saves the part when asked
    static/index.html  the chat page
  workspace/           one folder per design: trace, code of every run, your requests, cost
  saved_designs/       files the agent saved when you asked
```

`workspace/` and `saved_designs/` are created when you run the app and are not committed to git.

## Limits

- SOLIDWORKS is needed to run a design from start to finish. See `https://www.youtube.com/watch?v=3skrQ1B4AmY` (a recorded run) and the demo video.
- More complicated designs take longer time and burn more tokens.
- The critic judges from pictures plus the bounding box and volume, so it cannot check fine dimensions. However, explicitly telling the generator agent about your design does the work on in most cases. 
- Built and tested for single parts, not assemblies.
- Design quality depends on the model. Weaker models may require more time to complete a design
  

## License

MIT. See `LICENSE`.
