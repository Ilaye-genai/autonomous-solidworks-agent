"""LiveKit voice worker: talk to the CAD agent like a phone call.
Local:  python voice_agent.py dev      (next to uvicorn)
Cloud:  python voice_agent.py start    (see Dockerfile)
STT: Deepgram (default) or Groq Whisper (STT_PROVIDER=groq).  TTS: Deepgram Aura.

When this worker runs on a different machine from the website (any cloud deploy), set
WEB_URL and UPLOAD_TOKEN so the 3D files it builds are copied to the website."""
import asyncio
import json
import logging
import os
import urllib.request

from dotenv import load_dotenv
load_dotenv()

from langchain.agents.middleware import wrap_model_call
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, JobProcess, cli
from livekit.plugins import deepgram, groq, langchain, silero

import main  # reuses the same CAD tool, prompts and sandbox code as the web chat

logger = logging.getLogger("cad-voice")

WEB_URL = os.getenv("WEB_URL", "").rstrip("/")
UPLOAD_TOKEN = os.getenv("UPLOAD_TOKEN", "")
MAX_PACKET = 14_000  # LiveKit reliable data packets top out at 15 KiB
GREETING = "Hi, I'm your CAD agent. What would you like to design?"

VOICE_RULES = """

You are speaking out loud on a voice call. Keep replies short and natural (one to three sentences).
Never use markdown, bullet points, code or symbols. Say dimensions in words ("fifty millimetres").
Before a long build, say briefly what you are about to make. After it, say what you built and ask what to change."""


def prewarm(proc: JobProcess):
    proc.userdata["vad"] = silero.VAD.load()


server = AgentServer()
server.setup_fnc = prewarm


@wrap_model_call
async def repair_interrupted_tools(request, handler):
    """If the user talks over a build, a tool call can be left without a result, and the model API
    then rejects every later turn. Fill in the missing result before calling the model."""
    answered = {m.tool_call_id for m in request.messages if isinstance(m, ToolMessage)}
    fixed = []
    for message in request.messages:
        fixed.append(message)
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                if call["id"] not in answered:
                    fixed.append(ToolMessage("Interrupted by the user before it finished.",
                                             tool_call_id=call["id"]))
    return await handler(request.override(messages=fixed))


def upload_model(data: dict):
    """Copy the GLB and STEP from this worker's disk to the website that serves them."""
    if not WEB_URL:
        return  # local run: the website reads the same models/ folder
    for key in ("glb", "step"):
        _, _, sid, name = data[key].split("/")  # /models/<sid>/<file>
        request = urllib.request.Request(
            f"{WEB_URL}/api/internal/upload/{sid}/{name}",
            data=(main.MODELS / sid / name).read_bytes(),
            headers={"X-Upload-Token": UPLOAD_TOKEN, "Content-Type": "application/octet-stream"},
            method="PUT",
        )
        with urllib.request.urlopen(request, timeout=60):
            pass


@server.rtc_session(agent_name="cad-agent")  # explicit name: only our rooms reach this worker
async def entrypoint(ctx: JobContext):
    await ctx.connect()
    # room name is cad-<sid>-<random>, unique per call
    sid = main.clean(ctx.room.name.removeprefix("cad-").rsplit("-", 1)[0])
    loop = asyncio.get_running_loop()

    def publish(kind, data):  # safe to call from any thread
        payload = json.dumps({"type": kind, "data": data}).encode()
        if kind == "model" and len(payload) > MAX_PACKET:
            data = {**data, "code": "# The code is too long to send over the voice call."}
            payload = json.dumps({"type": kind, "data": data}).encode()
        asyncio.run_coroutine_threadsafe(
            ctx.room.local_participant.publish_data(payload, reliable=True, topic="cad"), loop)

    def emit(kind, data):  # tools run in worker threads
        if kind == "model":
            try:
                upload_model(data)  # the files must exist on the website before the page asks for them
            except Exception as e:
                logger.exception("model upload failed")
                publish("error", f"Built the part, but could not send it to the website: {e}")
                raise
        publish(kind, data)

    main.emitters[sid] = emit

    try:
        stt = groq.STT(model="whisper-large-v3-turbo", language="en")
              # if os.getenv("STT_PROVIDER") == "groq"
              # else deepgram.STT(model="nova-3", language="en"))
        # The checkpointer keeps tool calls (and so the CadQuery code) between turns.
        # LiveKit's own history only holds the spoken words.
        graph = main.make_agent(checkpointer=MemorySaver(), system=main.SYSTEM + VOICE_RULES,
                                middleware=[repair_interrupted_tools])
        session = AgentSession(
            vad=ctx.proc.userdata["vad"],
            stt=stt,
            tts=deepgram.TTS(model="aura-2-thalia-en"),
            llm=langchain.LLMAdapter(
                graph, config={"configurable": {"thread_id": f"{sid}-v"}, "recursion_limit": 30}),
        )

        @session.on("conversation_item_added")
        def _on_item(ev):
            text = getattr(ev.item, "text_content", None)
            if text:
                publish("voice_text", {"role": ev.item.role, "text": text})

        @session.on("error")
        def _on_error(ev):
            err = getattr(ev, "error", ev)
            publish("error", f"Voice service error: {type(err).__name__}: {err}"[:400])

        async def cleanup():  # free the sandbox when the call ends
            sb = main.sandboxes.pop(sid, None)
            if sb:
                await asyncio.to_thread(main.daytona.v0.delete, sb)

        ctx.add_shutdown_callback(cleanup)
        # instructions stay empty: the system prompt already lives inside the LangGraph agent
        await session.start(room=ctx.room, agent=Agent(instructions=""))
        session.say(GREETING)
    except Exception as e:
        logger.exception("voice session failed to start")
        publish("error", f"The voice agent failed to start: {type(e).__name__}: {e}"[:400])
        raise


if __name__ == "__main__":
    cli.run_app(server)