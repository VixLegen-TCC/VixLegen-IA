from types import SimpleNamespace
import json

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app
from app.service import LegalRAG
from app.store import SQLiteStore


class FakeClient:
    def chat(self, **kwargs):
        message = kwargs["messages"][-1]["content"]
        if kwargs.get("format") == "json":
            output = json.dumps({"categoria": "juridico" if "contrato" in message.lower() else "geral"})
        else:
            output = "Resposta de teste [1]" if "CONTEXTO DOCUMENTAL" in message else "Resposta geral"
        return SimpleNamespace(message=SimpleNamespace(content=output))

    def embed(self, **kwargs):
        number = len(kwargs["input"]) if isinstance(kwargs["input"], list) else 1
        return SimpleNamespace(embeddings=[[1.0, 0.0]] * number)


def test_api_end_to_end_sem_ollama(monkeypatch, tmp_path):
    settings = Settings(db_path=str(tmp_path / "api.sqlite3"))
    rag = LegalRAG(settings=settings, client=FakeClient(), store=SQLiteStore(settings.db_path))
    monkeypatch.setattr("app.main.get_rag", lambda: rag)
    api = TestClient(app)

    before = api.post("/chat", json={"mensagem": "Olá!"})
    assert before.status_code == 200
    assert before.json() == {"tipo": "geral", "resposta": "Resposta geral", "fontes": []}

    uploaded = api.post("/ingest", files={"arquivo": ("regra.txt", "O contrato dura um ano.", "text/plain")})
    assert uploaded.status_code == 200
    assert uploaded.json()["status"] == "indexado"

    legal = api.post("/chat", json={"mensagem": "Qual a duração do contrato?"})
    assert legal.status_code == 200
    assert legal.json()["tipo"] == "juridico"
    assert legal.json()["fontes"][0]["arquivo"] == "regra.txt"
    assert api.get("/documents").json()["documentos"][0]["arquivo"] == "regra.txt"
    assert api.get("/health").json()["base_trechos"] == 1
