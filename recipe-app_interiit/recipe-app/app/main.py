from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app import auth, models  # noqa: F401  (importing models registers the tables)
from app.database import Base, engine
from app.routers import ingredients, recipes


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)  # create tables on startup if missing
    yield


app = FastAPI(title="Recipe Composition & Management System", lifespan=lifespan)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

app.include_router(auth.router)
app.include_router(recipes.router)
app.include_router(ingredients.router)


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}


# Serve the frontend (static/index.html) at "/" if it exists. Registered LAST so API routes win.
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
if (STATIC_DIR / "index.html").exists():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
