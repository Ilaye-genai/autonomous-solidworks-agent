# The VOICE WORKER only. The website is deployed separately.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN adduser --disabled-password --gecos "" --uid 10001 appuser
WORKDIR /app

COPY requirements-cloud.txt .
RUN pip install -r requirements-cloud.txt

COPY --chown=appuser:appuser voice_agent.py skills.md ./
COPY --chown=appuser:appuser cad ./cad
# cad/config.py creates and writes models/, so the non-root user must own it
RUN mkdir models && chown appuser:appuser models

# Fail the BUILD, not the first call, if a package is missing
RUN python -c "import langchain.agents, langchain_openai, daytona.v0, livekit.plugins.langchain, livekit.plugins.silero, livekit.plugins.groq"

USER appuser
CMD ["python", "voice_agent.py", "start"]
