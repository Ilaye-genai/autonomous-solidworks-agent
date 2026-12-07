"""Web server. Run:  uvicorn main:app      (the agent itself lives in the cad/ package)."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from cad import lifecycle
from cad.config import MODELS, ROOT
from cad.routes import router


@asynccontextmanager
async def lifespan(app):
    lifecycle.start()
    yield
    lifecycle.stop()


app = FastAPI(lifespan=lifespan)

# index() serves static/index.html directly; this mount is also required for
# its JavaScript, CSS, icons and other /static/... assets to load in production.
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
app.mount("/models", StaticFiles(directory=MODELS), name="models")
app.include_router(router)
