"""Settings, paths and the language models. Everything comes from environment variables (.env)."""
import os
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

from langchain_openai import ChatOpenAI

ROOT = Path(__file__).resolve().parent.parent
MODELS = Path("/tmp/models") if os.getenv("VERCEL") else ROOT / "models"
MODELS.mkdir(parents=True, exist_ok=True)

MODEL = os.getenv("MODEL", "google/gemini-4-neon")          # any OpenRouter model id
MAX_STEPS = int(os.getenv("MAX_STEPS", 12))                  # tool calls per user message
MAX_SANDBOXES = int(os.getenv("MAX_SANDBOXES", 5))           # users building at once (protects your credit)
IDLE_MINUTES = int(os.getenv("IDLE_MINUTES", 30))            # idle sessions are wiped
AUTO_STOP_MINUTES = int(os.getenv("AUTO_STOP_MINUTES", 15))  # Daytona stops and deletes idle sandboxes itself
SNAPSHOT_NAME = os.getenv("SNAPSHOT_NAME", "cad-agent-v1")   # made once by create_snapshot.py
SANDBOX_CPU = int(os.getenv("SANDBOX_CPU", 2))
SANDBOX_MEMORY = int(os.getenv("SANDBOX_MEMORY", 4))
CRITIC_ON = os.getenv("CRITIC", "on").lower() != "off"
MAX_CRITIC_ROUNDS = int(os.getenv("MAX_CRITIC_ROUNDS", 2))   # how often the reviewer may send work back

# gemini-4-neon endpoint: pinned to the cheap Google AI Studio Flex tier, reasoning on.
# Override in .env: PROVIDER_ONLY (comma separated, empty = let OpenRouter choose),
# ALLOW_FALLBACKS (true/false), REASONING (on/off).
PROVIDER_ONLY = os.getenv("PROVIDER_ONLY", "google-ai-studio/flex")
ALLOW_FALLBACKS = os.getenv("ALLOW_FALLBACKS", "true").lower() == "true"
REASONING_ON = os.getenv("REASONING", "on").lower() != "off"


def make_llm(name: str) -> ChatOpenAI:
    extra = {}
    only = [p.strip() for p in PROVIDER_ONLY.split(",") if p.strip()]
    if only:
        extra["provider"] = {"only": only, "allow_fallbacks": ALLOW_FALLBACKS}
    if REASONING_ON:
        extra["reasoning"] = {"enabled": True}
    return ChatOpenAI(model=name, base_url="https://openrouter.ai/api/v1", api_key=os.environ["OPENROUTER_API_KEY"],
                      max_tokens=12000, max_retries=4, timeout=180, extra_body=extra or None)


model = make_llm(MODEL)
critic_llm = make_llm(os.getenv("CRITIC_MODEL") or MODEL) if CRITIC_ON else None  # must accept images