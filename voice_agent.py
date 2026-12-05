"""LiveKit voice worker: talk to the CAD agent like a phone call.
Run in a second terminal (next to uvicorn):   python voice_agent.py dev
STT: Deepgram (default) or Groq Whisper (STT_PROVIDER=groq).  TTS: Deepgram Aura."""
import asyncio, json, os

from dotenv import load_dotenv
load_dotenv()

from livekit.agents import AgentServer, AgentSession, JobContext, cli
from livekit.plugins import deepgram, groq, langchain, silero

import main  # reuses the same CAD tool, prompts and sandbox code as the web chat

VOICE_RULES = """

You are speaking out loud on a voice call. Keep replies short and natural (one to three sentences).
Never use markdown, bullet points, code or symbols. Say dimensions in words ("fifty millimetres").
Before a long build, say briefly what you are about to make. After it, say what you built and ask what to change."""

server = AgentServer()


@server.rtc_session(agent_name="cad-agent")  # explicit name: only our rooms reach this worker
async def entrypoint(ctx: JobContext):
    await ctx.connect()
    sid = main.clean(ctx.room.name.removeprefix("cad-"))
    loop = asyncio.get_running_loop()

    def emit(kind, data):  # tools run in worker threads, so hop back to the event loop
        payload = json.dumps({"type": kind, "data": data}).encode()
        asyncio.run_coroutine_threadsafe(
            ctx.room.local_participant.publish_data(payload, reliable=True, topic="cad"), loop)

    main.emitters[sid] = emit

    stt = (groq.STT(model="whisper-large-v3-turbo", language="en")
           if os.getenv("STT_PROVIDER") == "groq" else deepgram.STT(model="nova-3", language="en"))
    graph = main.make_agent(system=main.SYSTEM + VOICE_RULES)  # no checkpointer: LiveKit sends the history
    session = AgentSession(
        vad=silero.VAD.load(), stt=stt, tts=deepgram.TTS(model="aura-2-thalia-en"),
        llm=langchain.LLMAdapter(graph, config={"configurable": {"thread_id": f"{sid}-v"}, "recursion_limit": 30}),
    )

    @session.on("conversation_item_added")
    def _on_item(ev):
        text = getattr(ev.item, "text_content", None)
        if text:
            emit("voice_text", {"role": ev.item.role, "text": text})

    async def cleanup():  # free the sandbox when the call ends
        sb = main.sandboxes.pop(sid, None)
        if sb:
            await asyncio.to_thread(main.daytona.v0.delete, sb)

    ctx.add_shutdown_callback(cleanup)
    from livekit.agents import Agent
    await session.start(room=ctx.room, agent=Agent(instructions=main.SYSTEM + VOICE_RULES))
    await session.generate_reply(instructions="Greet the user in one short sentence and ask what they want to design.")


if __name__ == "__main__":
    cli.run_app(server)