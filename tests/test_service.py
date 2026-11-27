import json
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.documents import to_chunks
from app.service import LegalRAG
from app.store import SQLiteStore


class FakeClient:
    def __init__(self):
        self.embed_calls = []
        self.chat_calls = []

    def chat(self, **kwargs):
        self.chat_calls.append(kwargs)
        if kwargs.get("format") == "json":
            message = kwargs["messages"][1]["content"].lower()
            category = "juridico" if "contrato" in message else "geral"
            return SimpleNamespace(message=SimpleNamespace(content=json.dumps({"categoria": category})))
        if "CONTEXTO DOCUMENTAL" in kwargs["messages"][1]["content"]:
            content = "O regulamento fictício prevê cinco dias úteis [1]."
        else:
            content = "Olá! Como posso ajudar?"
        return SimpleNamespace(message=SimpleNamespace(content=content))

    def embed(self, **kwargs):
        self.embed_calls.append(kwargs)
        input_text = kwargs["input"]
        vectors = [[1.0, 0.0] for _ in input_text] if isinstance(input_text, list) else [[1.0, 0.0]]
        return SimpleNamespace(embeddings=vectors)


@pytest.fixture
def setup_rag(tmp_path):
    fake = FakeClient()
    store = SQLiteStore(str(tmp_path / "test.sqlite3"))
    settings = Settings(db_path=str(tmp_path / "test.sqlite3"), min_score=0.3)
    return LegalRAG(settings, client=fake, store=store), fake


def test_pergunta_geral_nao_acessa_base_vetorial(setup_rag):
    rag, fake = setup_rag
    result = rag.answer("Oi, você gosta de basquete?")
    assert result["tipo"] == "geral"
    assert result["fontes"] == []
    assert fake.embed_calls == []
    assert len(fake.chat_calls) == 2


def test_juridica_sem_documentos_nao_inventa_fontes(setup_rag):
    rag, fake = setup_rag
    result = rag.answer("Qual prazo legal do meu contrato?")
    assert result["tipo"] == "juridico"
    assert result["fontes"] == []
    assert "vazia" in result["resposta"]
    assert fake.embed_calls == []


def test_juridica_com_documentos_faz_rag(setup_rag):
    rag, fake = setup_rag
    first = rag.ingest("regulamento.txt", b"O contrato sera revisado em cinco dias uteis.")
    assert first["status"] == "indexado"
    assert rag.ingest("regulamento.txt", b"O contrato sera revisado em cinco dias uteis.")["status"] == "sem_alteracoes"
    result = rag.answer("Quando meu contrato sera revisado?")
    assert result["tipo"] == "juridico"
    assert result["fontes"][0]["arquivo"] == "regulamento.txt"
    assert "[1]" in result["resposta"]
    assert len(fake.embed_calls) == 2  # uma indexação, uma busca jurídica


def test_reindexacao_atualiza_documento(setup_rag):
    rag, _ = setup_rag
    rag.ingest("a.txt", b"Versao um sobre contrato.")
    rag.ingest("a.txt", b"Versao dois sobre contrato.")
    assert len(rag.store.documents()) == 1
    assert rag.store.count_chunks() == 1


def test_extensao_invalida(setup_rag):
    rag, _ = setup_rag
    with pytest.raises(ValueError, match="Formato"):
        rag.ingest("malware.exe", b"conteudo")


def test_paginacao_texto_pdf_nao_aplicavel():
    chunks = to_chunks("texto.txt", "Direitos do consumidor. " .encode())
    assert chunks[0].page is None
