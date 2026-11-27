"""Rode na raiz do projeto: python chat_v44.py."""
from pathlib import Path
from app.service_v44 import LegalRAG,previous_ref,show_text
from app.index_v43 import NAMES
HELP='''/add "caminho/arquivo.pdf" — indexar no banco V4.3 (PDF, DOCX, TXT, MD)
/docs — listar documentos
/normas — mostrar diplomas reconhecidos
/fontes — ver excertos da última resposta jurídica
/memoria — referência ativa ou escolha pendente
/limpar — limpar a sessão
/ajuda — comandos
/sair — encerrar'''

def main():
    rag=LegalRAG(); history=[]; last=None
    print('\n=== RAG JURÍDICO V4.4 — CHAT LOCAL ===')
    print('Modelo:',rag.settings.chat_model,'| Contexto: 4096 | /ajuda para comandos.')
    print('Índice V4.3 reutilizado:',rag.store.path)
    while True:
        try:q=input('\nVocê > ').strip()
        except (EOFError,KeyboardInterrupt):break
        if not q:continue
        cmd,_,arg=q.partition(' ');cmd=cmd.lower()
        try:
            if cmd=='/sair':break
            if cmd=='/ajuda':print(HELP);continue
            if cmd=='/limpar':history.clear();last=None;print('Sessão limpa; índice preservado.');continue
            if cmd=='/memoria':
                print('Referência ativa:',previous_ref(history) or 'nenhuma')
                if history and history[-1].get('pendencia'):print('Escolha pendente:',history[-1]['pendencia'])
                if history and history[-1]['tipo']=='geral':print('Último assunto geral:',history[-1].get('consulta'))
                continue
            if cmd=='/docs':
                for d in rag.store.documents():print(f"{d['arquivo']} — {d['trechos']} unidades | perfil STF: {d['perfil_verificado']}")
                continue
            if cmd=='/normas':
                with rag.store.connect() as db:
                    rows=db.execute('SELECT filename,scope,count(*) FROM units GROUP BY filename,scope ORDER BY filename,scope').fetchall()
                for f,s,n in rows:print(f'{f} | {NAMES.get(s,"norma não identificada")} | {n} unidades')
                continue
            if cmd=='/fontes':
                print(show_text(last['fontes']) if last and last['fontes'] else 'Nenhuma fonte na última resposta jurídica.');continue
            if cmd=='/add':
                p=Path(arg.strip().strip('"').strip("'"))
                if not arg or not p.is_file():print('Informe um arquivo existente. Ex.: /add "docs/cf.pdf"');continue
                print('Indexando unidades e embeddings no banco...',flush=True)
                r=rag.ingest(p.name,p.read_bytes());print(f"[{r['status']}] {r['arquivo']} — {r['trechos']} unidades")
                if r.get('perfil_verificado'):print('Perfil STF 2024 reconhecido pelo SHA-256: CF e ADCT separados automaticamente.')
                history.clear();last=None;continue
            if cmd.startswith('/'):print('Comando desconhecido. Use /ajuda.');continue
            print('Processando pergunta...',flush=True); streamed=False
            def token(piece):
                nonlocal streamed
                if not streamed:print('\nIA > ',end='',flush=True);streamed=True
                print(piece,end='',flush=True)
            r=rag.answer(q,history=history,on_token=token)
            if not streamed:print('\nIA > '+r['resposta'])
            else:print()
            print(f"\nTipo: {r['tipo']} | Total: {r['tempos_s']['total']:.2f}s")
            if r['continuacao']:print('Consulta contextualizada:',r['consulta'])
            print(' | '.join(f'{k}: {v:.2f}s' for k,v in r['tempos_s'].items() if k!='total'))
            if r['tipo']=='juridico':
                last=r;print('Validação:',r['validacao'])
                for s in r['fontes'][:12]:print(f"  [{s['id']}] {s['arquivo']} | p. {s['pagina']} | {s['diploma'] or '?'} | {s['secao']}")
                if len(r['fontes'])>12:print('  ... use /fontes para ver todos os excertos.')
            for w in r['avisos']:print('Aviso:',w)
            history.append({'pergunta':q,**{k:r[k] for k in ('resposta','tipo','consulta','referencia','pendencia')}});history=history[-6:]
        except KeyboardInterrupt:print('\nInterrompido. Resposta não salva na sessão.')
        except Exception as exc:print('\nErro:',exc)

if __name__=='__main__':main()
