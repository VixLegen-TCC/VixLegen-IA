"""API REST compatível com frontend React ou backend Java/Spring."""
from __future__ import annotations

from functools import lru_cache

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from ollama import ResponseError

from .config import Settings
from .service import LegalRAG

settings = Settings()
app = FastAPI(title="RAG Jurídico Local", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.allowed_origins.split(",") if origin.strip()],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@lru_cache(maxsize=1)
def get_rag() -> LegalRAG:
    return LegalRAG(settings)


class Question(BaseModel):
    mensagem: str = Field(min_length=1, max_length=8000)


def _handle_error(exc: Exception) -> None:
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if isinstance(exc, (ConnectionError, ResponseError)) or exc.__class__.__module__.startswith("httpx"):
        raise HTTPException(
            status_code=503,
            detail="Ollama indisponível ou modelo ausente. Rode ollama serve e faça pull dos modelos.",
        ) from exc
    raise exc


@app.get("/health")
def health():
    return {"status": "ok", "base_trechos": get_rag().store.count_chunks()}


@app.get("/documents")
def documents():
    return {"documentos": get_rag().store.documents()}


@app.post("/ingest")
def ingest(arquivo: UploadFile = File(...)):
    try:
        # Lê no máximo (limite + 1), não carrega arquivos gigantes em memória.
        content = arquivo.file.read(settings.max_file_mb * 1024 * 1024 + 1)
        return get_rag().ingest(arquivo.filename or "", content)
    except Exception as exc:
        _handle_error(exc)


@app.post("/chat")
def chat(body: Question):
    try:
        return get_rag().answer(body.mensagem)
    except Exception as exc:
        _handle_error(exc)
