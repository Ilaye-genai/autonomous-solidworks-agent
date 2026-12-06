"""Web server. Run:  uvicorn main:app      (the agent itself lives in the cad/ package)."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from cad import lifecycle
from cad.config import MODELS
from cad.routes import router


@asynccontextmanager
async def lifespan(app):
    lifecycle.start()
    yield
    lifecycle.stop()


app = FastAPI(lifespan=lifespan)
app.include_router(router)
app.mount("/models", StaticFiles(directory=MODELS), name="models")
