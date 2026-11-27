"""Configurações por variáveis de ambiente."""
from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    ollama_url: str = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
    chat_model: str = os.getenv("CHAT_MODEL", "qwen2.5:7b")
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "nomic-embed-text-v2-moe")
    db_path: str = os.getenv("RAG_DB_PATH", "data/juridico.sqlite3")
    top_k: int = int(os.getenv("RAG_TOP_K", "4"))
    min_score: float = float(os.getenv("RAG_MIN_SCORE", "0.30"))
    max_file_mb: int = int(os.getenv("MAX_FILE_MB", "10"))
    allowed_origins: str = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:5173")
