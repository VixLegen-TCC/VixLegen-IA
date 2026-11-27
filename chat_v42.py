"""Chat local da V4.2. Rode na raiz do projeto: python chat_v42.py."""
from pathlib import Path
import shlex
from app.service_v42 import LegalRAG
from app.memory_v42 import last_reference, last_pending
from app.retrieval_v42 import register_adct, registered_scopes

HELP = '''/add "caminho/do/arquivo.pdf"  — indexar PDF, DOCX, TXT ou MD
/docs   — listar documentos
/fontes — mostrar os trechos da última resposta jurídica
/memoria — mostrar a referência jurídica ativa e pendências
/adct "arquivo.pdf" INICIO FIM — cadastrar páginas físicas do ADCT, após conferência
/normas — listar os intervalos cadastrados válidos
/limpar — apagar o histórico desta sessão
/ajuda  — listar comandos
/sair   — encerrar'''


def show_sources(result, full=False):
    sources=result.get('fontes',[])
    if not sources:
        print('Nenhuma fonte recuperada.'); return
    print('\nFontes recuperadas (citadas ≠ verificadas):')
    for s in sources:
        cited='citada' if s.get('citada') else 'não citada'
        print(f"  [{s['id']}] {s['arquivo']}, p. {s['pagina']} — {s.get('secao') or 'sem seção'} | "
              f"semântica {s['similaridade']:.3f} | lexical {s['correspondencia_lexical']:.3f} | "
              f"final {s['pontuacao_hibrida']:.3f} | {cited}")
        if full:
            print(s['trecho']+'\n')


def main():
    rag=LegalRAG()
    history=[]
    last=None
    print('\n=== RAG JURÍDICO V4.2 — CHAT LOCAL ===')
    print('Modelo:',rag.settings.chat_model,'| Contexto: 4096 | /ajuda para comandos.')
    while True:
        try:
            message=input('\nVocê > ').strip()
        except (EOFError,KeyboardInterrupt):
            print('\nAté mais!'); break
        if not message:
            continue
        command,_,arg=message.partition(' ')
        command=command.lower()
        try:
            if command=='/sair': break
            if command=='/ajuda': print(HELP); continue
            if command=='/limpar':
                history.clear(); last=None; print('Histórico e últimas fontes limpos. O banco não foi alterado.'); continue
            if command=='/memoria':
                ref=last_reference(history)
                if ref:
                    print('Referência ativa:',ref)
                else: print('Nenhuma referência jurídica ativa.')
                pending=last_pending(history)
                if pending: print('Escolha pendente:',pending)
                continue
            if command=='/normas':
                items=registered_scopes(rag.store)
                if not items: print('Nenhum intervalo cadastrado válido.')
                for name,item in items.items(): print(f"{name}: ADCT, páginas físicas {item['adct_inicio']}–{item['adct_fim']}")
                continue
            if command=='/adct':
                parts=shlex.split(arg)
                if len(parts)!=3: print('Uso: /adct "arquivo.pdf" INICIO FIM (páginas físicas conferidas no PDF)'); continue
                register_adct(rag.store,parts[0],int(parts[1]),int(parts[2]))
                history.clear(); last=None
                print('Intervalo cadastrado. Memória limpa para aplicar a identificação da norma.'); continue
            if command=='/docs':
                docs=rag.store.documents()
                if not docs: print('Nenhum documento indexado.')
                for doc in docs: print(f"{doc['arquivo']} — {doc['trechos']} trechos")
                continue
            if command=='/fontes':
                if last: show_sources(last,full=True)
                else: print('Nenhuma resposta jurídica nesta sessão.')
                continue
            if command=='/add':
                path=Path(arg.strip().strip('"').strip("'"))
                if not arg.strip() or not path.is_file():
                    print('Informe um arquivo existente. Ex.: /add "docs/cf.pdf"'); continue
                result=rag.ingest(path.name,path.read_bytes())
                print(f"[{result['status']}] {result['arquivo']} — {result['trechos']} trechos")
                history.clear(); last=None
                continue
            if command.startswith('/'):
                print('Comando desconhecido. Use /ajuda.'); continue
            streamed=False
            def token(piece):
                nonlocal streamed
                if not streamed:
                    print('\nIA > ',end='',flush=True); streamed=True
                print(piece,end='',flush=True)
            print('Processando pergunta...',flush=True)
            result=rag.answer(message,history=history,on_token=token)
            if streamed: print()
            else: print('\nIA > '+result['resposta'])
            print(f"\nTipo: {result['tipo']} | Total: {result['tempos_s']['total']:.2f}s")
            if result.get('continuacao'):
                print('Consulta contextualizada:',result['consulta'])
            times=' | '.join(f'{k}: {v:.2f}s' for k,v in result['tempos_s'].items() if k!='total')
            if times: print(times)
            if result['tipo']=='juridico':
                last=result
                if result['fontes']: show_sources(result)
            for warning in result['avisos']: print('Aviso:',warning)
            history.append({'pergunta':message,'resposta':result['resposta'],'tipo':result['tipo'],
                            'consulta':result.get('consulta'),'referencia':result.get('referencia'),
                            'pendencia':result.get('pendencia')})
            history=history[-6:]
        except KeyboardInterrupt:
            print('\nGeração interrompida; resposta parcial não foi gravada no histórico.')
        except Exception as exc:
            print(f'\nNão consegui responder: {exc}')
            print('Confira Ollama, modelos, configuração e versão da base. Resposta incompleta não gravada.')


if __name__=='__main__':
    main()
