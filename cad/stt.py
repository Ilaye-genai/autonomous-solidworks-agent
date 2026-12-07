"""Speech to text for the dictation button: audio from the browser in, plain text out (Groq Whisper).

This is separate from the LiveKit voice call. A call is a live conversation with the agent. Dictation only turns what
the person says into text in the message box, and they press Send themselves."""
import os

from openai import OpenAI  # installed already by langchain-openai; Groq speaks the same API

MAX_AUDIO_BYTES = 20_000_000  # Groq accepts up to 25 MB
_EXT = {"webm": "webm", "ogg": "ogg", "mp4": "mp4", "m4a": "m4a", "mpeg": "mp3", "mp3": "mp3",
        "wav": "wav", "x-wav": "wav", "flac": "flac"}


class NotConfigured(RuntimeError):
    pass


def extension(content_type: str) -> str:
    kind = (content_type or "").split(";")[0].split("/")[-1].strip().lower()
    return _EXT.get(kind, "webm")


def transcribe(audio: bytes, content_type: str) -> str:
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise NotConfigured("Speech to text is not configured: set GROQ_API_KEY.")
    client = OpenAI(api_key=key, base_url="https://api.groq.com/openai/v1", timeout=60, max_retries=2)
    options = {"model": os.getenv("STT_MODEL", "whisper-large-v3-turbo"), "temperature": 0,
               "file": (f"speech.{extension(content_type)}", audio)}
    language = os.getenv("STT_LANGUAGE", "en")  # same default as the voice worker; set it empty to auto-detect
    if language:
        options["language"] = language
    result = client.audio.transcriptions.create(**options)
    return (getattr(result, "text", None) or str(result)).strip()
