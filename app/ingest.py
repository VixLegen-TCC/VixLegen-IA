"""CLI de ingestão: python -m app.ingest docs"""
from __future__ import annotations

import argparse
from pathlib import Path

from .service import LegalRAG
from .documents import SUPPORTED


def main():
    parser = argparse.ArgumentParser(description="Indexa documentos jurídicos locais no SQLite")
    parser.add_argument("caminho", help="Arquivo ou diretório com PDF, DOCX, TXT ou MD")
    args = parser.parse_args()
    path = Path(args.caminho)
    if not path.exists():
        parser.error(f"Caminho não encontrado: {path}")
    files = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
    rag = LegalRAG()
    for file in files:
        if file.suffix.lower() not in SUPPORTED:
            continue
        try:
            print(rag.ingest(file.name, file.read_bytes()))
        except ValueError as exc:
            print(f"ERRO em {file}: {exc}")


if __name__ == "__main__":
    main()
