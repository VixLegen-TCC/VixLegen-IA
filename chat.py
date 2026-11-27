"""Chat interativo no terminal do VS Code (sem precisar iniciar a API).

Rode a partir da raiz do projeto: python chat.py
"""
from __future__ import annotations

from pathlib import Path

from app.documents import SUPPORTED
from app.service import LegalRAG


HELP = """Comandos disponíveis:
  /add CAMINHO  indexa um PDF, DOCX, TXT, MD ou uma pasta inteira
  /docs         mostra os documentos já indexados
  /ajuda        mostra esta ajuda
  /sair         encerra o chat

Fora desses comandos, basta digitar sua pergunta: o modo jurídico é automático.
"""


def add_documents(rag: LegalRAG, raw_path: str) -> None:
    if not raw_path.strip():
        print('Uso: /add docs   ou   /add "C:\\pasta\\arquivo.pdf"')
        return

    path = Path(raw_path.strip().strip('"').strip("'"))
    if not path.exists():
        print(f"Caminho não encontrado: {path}")
        return

    files = [path] if path.is_file() else sorted(p for p in path.rglob('*') if p.is_file())
    supported = [p for p in files if p.suffix.lower() in SUPPORTED]
    if not supported:
        print("Nenhum arquivo compatível encontrado (PDF, DOCX, TXT ou MD).")
        return

    success = 0
    for file in supported:
        try:
            result = rag.ingest(file.name, file.read_bytes())
        except Exception as exc:
            # Mantenha o chat ativo mesmo se um arquivo falhar.
            print(f"[erro] {file.name}: {exc}")
        else:
            print(f"[{result['status']}] {file.name} — {result['trechos']} trechos")
            success += 1
    print(f"Arquivos processados com sucesso: {success}/{len(supported)}")


def show_documents(rag: LegalRAG) -> None:
    documents = rag.store.documents()
    if not documents:
        print("A base jurídica ainda não possui documentos. Use /add docs.")
        return
    print("Documentos jurídicos na base:")
    for document in documents:
        print(f"  - {document['arquivo']} ({document['trechos']} trechos)")


def show_answer(result: dict) -> None:
    category = result.get('tipo', 'desconhecido')
    print(f"\nIA [{category}]: {result.get('resposta', '')}")
    sources = result.get('fontes') or []
    if sources:
        print("\nFontes recuperadas para a resposta:")
        for source in sources:
            page = source.get('pagina')
            page_text = f", p. {page}" if page is not None else ''
            section = source.get('secao')
            section_text = f" — {section}" if section else ''
            semantic = source.get('similaridade')
            lexical = source.get('correspondencia_lexical')
            hybrid = source.get('pontuacao_hibrida')
            scores = []
            if semantic is not None:
                scores.append(f"semântica {semantic:.3f}")
            if lexical is not None:
                scores.append(f"palavras {lexical:.3f}")
            if hybrid is not None:
                scores.append(f"final {hybrid:.3f}")
            score_text = f" ({' | '.join(scores)})" if scores else ''
            print(
                f"  [{source.get('id', '?')}] {source.get('arquivo', 'arquivo')}"
                f"{page_text}{section_text}{score_text}"
            )


def run_chat(rag: LegalRAG | None = None) -> None:
    rag = rag if rag is not None else LegalRAG()
    print("\n=== RAG JURÍDICO — CHAT LOCAL ===")
    print("Converse livremente. Perguntas jurídicas consultam a base automaticamente.")
    print("Digite /ajuda para os comandos ou /sair para encerrar.\n")

    while True:
        try:
            message = input("Você > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nChat encerrado.")
            break

        if not message:
            continue
        cmd, _, arg = message.partition(' ')
        cmd = cmd.lower()
        if cmd in {'/sair', '/exit', '/quit'}:
            print("Chat encerrado.")
            break
        if cmd in {'/ajuda', '/help'}:
            print(HELP)
            continue
        if cmd == '/add':
            add_documents(rag, arg)
            continue
        if cmd == '/docs':
            show_documents(rag)
            continue
        if cmd.startswith('/'):
            print("Comando desconhecido. Digite /ajuda.")
            continue
        try:
            result = rag.answer(message)
            show_answer(result)
        except Exception as exc:
            print(f"\nNão consegui responder: {exc}")
            print("Confira se o Ollama está aberto e se os modelos foram baixados.")
        print()


if __name__ == '__main__':
    run_chat()
