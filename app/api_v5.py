"""API local V5: camada HTTP, sem modificar o motor jurídico V4.4."""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import queue
import secrets
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any, Callable
from uuid import UUID, uuid4

import httpx
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .anexos_v72 import UploadAnexo, Documento, extract, answer as answer_anexo

from .processos_v73 import ProcessoContexto, answer as answer_processo

LOG = logging.getLogger('rag.v5')
MODEL = 'qwen2.5:7b'
EMBED = 'nomic-embed-text-v2-moe'
CONTRACT = '5.0'
HISTORY_LIMIT = 6
SESSION_TTL = 3600
SESSION_LIMIT = 100


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    conversa_id: UUID
    mensagem: str = Field(min_length=1, max_length=4000)

    @field_validator('mensagem')
    @classmethod
    def clean(cls, value):
        value = value.strip()
        if not value:
            raise ValueError('Digite uma mensagem.')
        return value


class SavedTurn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    pergunta: str = Field(min_length=1, max_length=4000)
    resposta: str = Field(max_length=60000)
    tipo: str
    consulta: str = Field(max_length=12000)
    referencia: dict[str, Any] | None
    pendencia: dict[str, Any] | None


class SavedChatRequest(ChatRequest):
    historico: list[SavedTurn] = Field(default_factory=list, max_length=HISTORY_LIMIT)


class AnexoChatRequest(SavedChatRequest):
    anexo_id: UUID
    documento: Documento


class ProcessoChatRequest(SavedChatRequest):
    processo: ProcessoContexto


class Source(BaseModel):
    model_config = ConfigDict(extra='allow')
    id: int
    arquivo: str
    pagina: int | None = None
    pagina_fim: int | None = None
    secao: str | None = None
    diploma: str | None = None
    norma: str | None = None
    artigo: str | None = None
    paragrafo: str | None = None
    inciso: str | None = None
    alinea: str | None = None
    ocorrencia: int | None = None
    trecho: str
    citada: bool = False
    similaridade: float | None = None
    correspondencia_lexical: float | None = None
    pontuacao_hibrida: float | None = None


class ChatResponse(BaseModel):
    model_config = ConfigDict(extra='allow')
    conversa_id: UUID
    requisicao_id: UUID
    versao_api: str = CONTRACT
    versao_contrato: str
    tipo: str
    modelo: str
    resposta: str
    consulta: str
    continuacao: bool
    fontes: list[Source]
    texto_legal: list[dict[str, Any]]
    explicacao: str
    afirmacoes: list[dict[str, Any]]
    referencia: dict[str, Any] | None
    pendencia: dict[str, Any] | None
    avisos: list[str]
    citacoes: dict[str, Any]
    validacao: str
    status_resposta: str
    interrompida_por_limite: bool
    tempos_s: dict[str, float]


class SessionResponse(BaseModel):
    conversa_id: UUID
    turnos_em_memoria: int
    expira_apos_inatividade_s: int
    ocupada: bool


@dataclass
class Session:
    history: list[dict] = field(default_factory=list)
    touched: float = field(default_factory=time.monotonic)
    busy: bool = False


class Sessions:
    """Histórico em RAM: TTL ocioso, limite e isolamento por UUID."""
    def __init__(self, ttl=SESSION_TTL, limit=SESSION_LIMIT, clock=time.monotonic):
        self.ttl, self.limit, self.clock = ttl, limit, clock
        self.items: dict[UUID, Session] = {}
        self.lock = threading.Lock()

    def _prune(self):
        now = self.clock()
        for key, s in list(self.items.items()):
            if not s.busy and now - s.touched >= self.ttl:
                del self.items[key]

    def _get(self, key):
        self._prune()
        if key not in self.items:
            raise HTTPException(404, 'Conversa inexistente ou expirada. Crie uma nova sessão.')
        return self.items[key]

    def _info(self, key, s):
        return SessionResponse(conversa_id=key, turnos_em_memoria=len(s.history),
                               expira_apos_inatividade_s=self.ttl, ocupada=s.busy)

    def create(self):
        with self.lock:
            self._prune()
            if len(self.items) >= self.limit:
                raise HTTPException(429, 'Limite de sessões atingido. Exclua uma sessão ou aguarde sua expiração.')
            key = uuid4()
            s = self.items[key] = Session(touched=self.clock())
            return self._info(key, s)

    def info(self, key):
        with self.lock:
            return self._info(key, self._get(key))

    def reserve(self, key):
        with self.lock:
            s = self._get(key)
            if s.busy:
                raise HTTPException(409, 'Conversa ocupada.')
            s.busy = True
            s.touched = self.clock()
            return copy.deepcopy(s.history)

    def complete(self, key, turn=None):
        with self.lock:
            s = self.items[key]  # ocupado: não expira nem pode ser apagado
            if turn is not None:
                s.history.append(copy.deepcopy(turn))
                s.history = s.history[-HISTORY_LIMIT:]
            s.busy = False
            s.touched = self.clock()

    def delete(self, key):
        with self.lock:
            s = self._get(key)
            if s.busy:
                raise HTTPException(409, 'Conversa ocupada.')
            del self.items[key]

    def reset(self, key):
        with self.lock:
            s = self._get(key)
            if s.busy:
                raise HTTPException(409, 'Conversa ocupada.')
            s.history.clear()
            s.touched = self.clock()
            return self._info(key, s)

    def reset_all(self):
        with self.lock:
            self._prune()
            for s in self.items.values():
                s.history.clear()


class Runtime:
    def __init__(self, rag, sessions):
        self.rag, self.sessions = rag, sessions
        self.gpu = threading.Lock()

    def acquire(self):
        if not self.gpu.acquire(blocking=False):
            raise HTTPException(429, 'IA ocupada. Tente novamente após a requisição atual.',
                                headers={'Retry-After': '2'})

    @contextmanager
    def exclusive(self):
        self.acquire()
        try:
            yield
        finally:
            self.gpu.release()

    def start(self, key):
        self.acquire()
        try:
            return self.sessions.reserve(key)
        except BaseException:
            self.gpu.release()
            raise

    def finish(self, key, turn=None):
        try:
            self.sessions.complete(key, turn)
        finally:
            self.gpu.release()

    def answer(self, request, request_id, history, callback=None):
        result = self.rag.answer(request.mensagem, history=history, on_token=callback)
        # Valida contrato antes de gravar a memória; preserva avisos e status V4.4.
        payload = ChatResponse.model_validate({**result, 'conversa_id': request.conversa_id,
                                               'requisicao_id': request_id, 'versao_api': CONTRACT})
        turn = {'pergunta': request.mensagem, **{k: result[k] for k in
                ('resposta', 'tipo', 'consulta', 'referencia', 'pendencia')}}
        # Não armazena resposta geral truncada como se fosse completa.
        if payload.status_resposta == 'interrompida':
            turn = None
        return payload, turn


def _error(exc):
    # Não devolve stack traces, caminhos locais, prompt ou resposta bruta do Ollama.
    if isinstance(exc, (httpx.HTTPError, ConnectionError, TimeoutError)) or getattr(exc, 'status_code', None) in (404, 502, 503, 504):
        return 503, 'ollama_indisponivel', 'Ollama ou modelo indisponível. Confira o serviço local e os modelos.'
    return 500, 'falha_processamento', 'Não foi possível concluir a operação. Consulte o terminal da API.'


def _sse(event, value):
    return f'event: {event}\ndata: {json.dumps(value, ensure_ascii=False, separators=(",", ":"))}\n\n'


class StreamCancelled(Exception):
    pass


class LocalGuard:
    """Impede Origin de outro site e limita o corpo HTTP antes do multipart."""
    def __init__(self, app, max_bytes=12*1024*1024):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        headers = dict(scope.get('headers', []))
        origin = headers.get(b'origin')
        host = headers.get(b'host', b'')
        if origin and origin != scope['scheme'].encode() + b'://' + host:
            return await JSONResponse({'detail': 'Origem não autorizada.'}, 403)(scope, receive, send)
        # Somente ingestão pode ter um corpo grande; chat tem limite bem menor.
        limit = self.max_bytes if scope['path'] == '/ingest' else (8*1024*1024 if scope['path'] == '/anexos/extrair' else 2*1024*1024 if scope['path'] in ('/chat/historico','/chat/anexo','/chat/processo','/chat/historico/stream','/chat/anexo/stream','/chat/processo/stream') else 64*1024)
        try:
            size = int(headers.get(b'content-length', b'0'))
            if size < 0:
                raise ValueError()
        except ValueError:
            return await JSONResponse({'detail': 'Content-Length inválido.'}, 400)(scope, receive, send)
        if size > limit:
            return await JSONResponse({'detail': 'Corpo da requisição acima do limite.'}, 413)(scope, receive, send)
        seen = 0
        async def bounded_receive():
            nonlocal seen
            msg = await receive()
            if msg['type'] == 'http.request':
                seen += len(msg.get('body', b''))
                if seen > limit:
                    raise HTTPException(413, 'Corpo da requisição acima do limite.')
            return msg
        return await self.app(scope, bounded_receive, send)


def check_ollama(rag):
    """Probe curto, independente do timeout de 300 s da geração."""
    try:
        with httpx.Client(timeout=2.0, trust_env=False) as client:
            r = client.get(rag.settings.ollama_url.rstrip('/') + '/api/tags')
            r.raise_for_status()
            names = {m.get('name') or m.get('model') for m in r.json().get('models', [])}
        return {'disponivel': True, 'chat_instalado': MODEL in names,
                'embeddings_instalado': EMBED in names or EMBED + ':latest' in names}
    except (httpx.HTTPError, ValueError, AttributeError, TypeError):
        return {'disponivel': False, 'chat_instalado': False, 'embeddings_instalado': False}


def create_app(rag=None, *, api_key=None, sessions=None, probe: Callable | None=None,
               allowed_hosts=('localhost', '127.0.0.1')):
    @asynccontextmanager
    async def lifespan(app):
        engine = rag
        if engine is None:
            from .service_v44 import LegalRAG
            engine = LegalRAG()
        if engine.settings.chat_model != MODEL or engine.settings.embedding_model != EMBED:
            raise RuntimeError('A V5 exige os modelos definidos para o projeto.')
        app.state.runtime = Runtime(engine, sessions if sessions is not None else Sessions())
        yield

    app = FastAPI(title='RAG Jurídico V5', version=CONTRACT, lifespan=lifespan,
                  description='API local do motor V4.4. Validação textual não equivale a validação jurídica. '
                              'O histórico em RAM é temporário; use o Spring Boot para autenticação e persistência.')
    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        if request.url.path in ('/anexos/extrair','/chat/anexo','/chat/processo','/chat/historico/stream','/chat/anexo/stream','/chat/processo/stream'):
            return JSONResponse({'detail':'Dados do anexo inválidos ou acima dos limites.'},status_code=422)
        return await request_validation_exception_handler(request,exc)

    app.add_middleware(LocalGuard)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))
    key = os.environ.get('RAG_API_KEY', '') if api_key is None else api_key
    header = APIKeyHeader(name='X-API-Key', auto_error=False)

    def auth(provided: str | None = Depends(header)):
        if key and not secrets.compare_digest((provided or '').encode(), key.encode()):
            raise HTTPException(401, 'Chave de API ausente ou inválida.')

    def rt():
        return app.state.runtime

    @app.get('/health', tags=['Sistema'])
    def health(_=Depends(auth), runtime=Depends(rt)):
        try:
            count = runtime.rag.store.count_chunks()
            ollama = (probe or check_ollama)(runtime.rag)
            ready = all(ollama.get(k) for k in ('disponivel','chat_instalado','embeddings_instalado'))
            body = {'status': 'ok' if ready else 'indisponivel', 'versao_api': CONTRACT,
                    'modelo': MODEL, 'modelo_embeddings': EMBED, 'ollama': ollama,
                    'unidades_indexadas': count, 'base_juridica_pronta': count > 0,
                    'ocupada': runtime.gpu.locked()}
            return JSONResponse(body, status_code=200 if ready else 503)
        except Exception:
            LOG.error('Falha na verificação de saúde')
            return JSONResponse({'status':'indisponivel','versao_api':CONTRACT}, 503)

    @app.post('/sessions', response_model=SessionResponse, status_code=201, tags=['Sessões'])
    def new_session(_=Depends(auth), runtime=Depends(rt)):
        return runtime.sessions.create()

    @app.get('/sessions/{conversa_id}', response_model=SessionResponse, tags=['Sessões'])
    def session_info(conversa_id: UUID, _=Depends(auth), runtime=Depends(rt)):
        return runtime.sessions.info(conversa_id)

    @app.post('/sessions/{conversa_id}/reset', response_model=SessionResponse, tags=['Sessões'])
    def reset_session(conversa_id: UUID, _=Depends(auth), runtime=Depends(rt)):
        return runtime.sessions.reset(conversa_id)

    @app.delete('/sessions/{conversa_id}', status_code=204, tags=['Sessões'])
    def delete_session(conversa_id: UUID, _=Depends(auth), runtime=Depends(rt)):
        runtime.sessions.delete(conversa_id)

    @app.post('/chat', response_model=ChatResponse, tags=['Chat'])
    def chat(body: ChatRequest, _=Depends(auth), runtime=Depends(rt)):
        history = runtime.start(body.conversa_id)
        request_id = uuid4(); turn = None
        try:
            result, turn = runtime.answer(body, request_id, history)
            return result
        except Exception as exc:
            status, code, message = _error(exc)
            LOG.error('Requisição %s: %s (%s)', request_id, code, type(exc).__name__)
            raise HTTPException(status, {'codigo':code,'mensagem':message,'requisicao_id':str(request_id)}) from None
        finally:
            runtime.finish(body.conversa_id, turn)

    @app.post('/chat/historico', response_model=ChatResponse, tags=['Chat'])
    def saved_chat(body: SavedChatRequest, _=Depends(auth), runtime=Depends(rt)):
        # Java fornece somente histórico persistido e autorizado. Não cria sessão RAM.
        # A memória permanece responsabilidade do MySQL; usa o mesmo lock de GPU.
        if not key:
            raise HTTPException(503, 'Configure RAG_API_KEY para o chat persistente.')
        request_id = uuid4()
        with runtime.exclusive():
            try:
                payload, _turn = runtime.answer(body, request_id,
                    [t.model_dump() for t in body.historico])
                return payload
            except Exception as exc:
                status, code, message = _error(exc)
                LOG.error('Requisição persistente %s: %s (%s)', request_id, code, type(exc).__name__)
                raise HTTPException(status, {'codigo':code,'mensagem':message,'requisicao_id':str(request_id)}) from None

    @app.post('/anexos/extrair', tags=['Anexos privados'])
    def extract_attachment(body: UploadAnexo, _=Depends(auth), runtime=Depends(rt)):
        if not key: raise HTTPException(503, 'Configure RAG_API_KEY.')
        try:
            with runtime.exclusive():
                return extract(body)
        except ValueError:
            raise HTTPException(422, 'Arquivo inválido, protegido, sem texto extraível ou acima dos limites.') from None

    @app.post('/chat/anexo', response_model=ChatResponse, tags=['Anexos privados'])
    def chat_attachment(body: AnexoChatRequest, _=Depends(auth), runtime=Depends(rt)):
        if not key: raise HTTPException(503, 'Configure RAG_API_KEY.')
        if len(body.mensagem)>1800 or sum(len(p.trecho) for p in body.documento.partes)>100000:
            raise HTTPException(422, 'Limite do contexto privado excedido.')
        request_id=uuid4()
        with runtime.exclusive():
            try:
                result=answer_anexo(runtime.rag,body.mensagem,body.documento,body.anexo_id,[t.model_dump() for t in body.historico])
                return ChatResponse.model_validate({**result,'conversa_id':body.conversa_id,'requisicao_id':request_id,'versao_api':CONTRACT})
            except Exception as exc:
                status,code,message=_error(exc)
                LOG.error('Anexo %s: %s (%s)',request_id,code,type(exc).__name__)
                raise HTTPException(status,{'codigo':code,'mensagem':message,'requisicao_id':str(request_id)}) from None

    @app.post('/chat/processo', response_model=ChatResponse, tags=['Processos privados'])
    def chat_process(body: ProcessoChatRequest, _=Depends(auth), runtime=Depends(rt)):
        if not key: raise HTTPException(503, 'Configure RAG_API_KEY.')
        if len(body.mensagem)>1800 or any(len(a)>300 for a in body.processo.avisos):
            raise HTTPException(422, 'Limite do contexto de processo excedido.')
        request_id=uuid4()
        with runtime.exclusive():
            try:
                result=answer_processo(runtime.rag,body.mensagem,body.processo,[t.model_dump() for t in body.historico])
                return ChatResponse.model_validate({**result,'conversa_id':body.conversa_id,'requisicao_id':request_id,'versao_api':CONTRACT})
            except Exception as exc:
                status,code,message=_error(exc)
                LOG.error('Processo %s: %s (%s)',request_id,code,type(exc).__name__)
                raise HTTPException(status,{'codigo':code,'mensagem':message,'requisicao_id':str(request_id)}) from None

    def persistent_stream(body, runtime, mode):
        # Não cria sessão em RAM. O Java é o único responsável pela persistência.
        if not key: raise HTTPException(503, 'Configure RAG_API_KEY.')
        if mode == 'anexo' and (len(body.mensagem)>1800 or sum(len(p.trecho) for p in body.documento.partes)>100000):
            raise HTTPException(422, 'Limite do contexto privado excedido.')
        if mode == 'processo' and (len(body.mensagem)>1800 or any(len(a)>300 for a in body.processo.avisos)):
            raise HTTPException(422, 'Limite do contexto de processo excedido.')
        request_id = uuid4()
        events = queue.Queue(maxsize=128)
        cancelled = threading.Event()
        history = [t.model_dump() for t in body.historico]
        def put(item):
            while not cancelled.is_set():
                try:
                    events.put(item, timeout=.1)
                    return
                except queue.Full: pass
            raise StreamCancelled()
        def emit(piece):
            if piece: put(('delta', {'texto':piece}))
        def worker():
            terminal = None
            try:
                put(('inicio', {'conversa_id':str(body.conversa_id),'requisicao_id':str(request_id)}))
                if mode == 'historico':
                    payload, _ = runtime.answer(body, request_id, history, emit)
                else:
                    # JSON do modelo privado nunca é transmitido antes de validar.
                    put(('progresso', {'mensagem':'Analisando e validando as fontes privadas…'}))
                    if mode == 'anexo':
                        result = answer_anexo(runtime.rag,body.mensagem,body.documento,body.anexo_id,history)
                    else:
                        result = answer_processo(runtime.rag,body.mensagem,body.processo,history)
                    payload = ChatResponse.model_validate({**result,'conversa_id':body.conversa_id,'requisicao_id':request_id,'versao_api':CONTRACT})
                terminal = ('resultado',payload.model_dump(mode='json'))
            except StreamCancelled: pass
            except Exception as exc:
                status, code, message = _error(exc)
                LOG.error('Stream persistente %s: %s (%s)',request_id,code,type(exc).__name__)
                terminal = ('erro',{'status':status,'codigo':code,'mensagem':message,'requisicao_id':str(request_id)})
            finally:
                runtime.gpu.release()
                try:
                    if terminal is not None: put(terminal)
                    put(None)
                except StreamCancelled: pass
        runtime.acquire()
        try:
            threading.Thread(target=worker,name=f'rag-persist-{request_id}',daemon=True).start()
        except BaseException:
            runtime.gpu.release(); raise
        async def iterator():
            last = time.monotonic()
            try:
                while True:
                    try: item = events.get_nowait()
                    except queue.Empty:
                        if time.monotonic()-last >= 5:
                            yield ': heartbeat\n\n'; last=time.monotonic()
                        await asyncio.sleep(.02); continue
                    if item is None: break
                    yield _sse(*item); last=time.monotonic()
            finally: cancelled.set()
        return StreamingResponse(iterator(),media_type='text/event-stream',headers={'Cache-Control':'no-cache, no-transform','X-Accel-Buffering':'no'})

    @app.post('/chat/historico/stream', response_class=StreamingResponse, tags=['Streaming persistente'])
    def saved_stream(body: SavedChatRequest, _=Depends(auth), runtime=Depends(rt)):
        return persistent_stream(body,runtime,'historico')

    @app.post('/chat/anexo/stream', response_class=StreamingResponse, tags=['Streaming persistente'])
    def attachment_stream(body: AnexoChatRequest, _=Depends(auth), runtime=Depends(rt)):
        return persistent_stream(body,runtime,'anexo')

    @app.post('/chat/processo/stream', response_class=StreamingResponse, tags=['Streaming persistente'])
    def process_stream(body: ProcessoChatRequest, _=Depends(auth), runtime=Depends(rt)):
        return persistent_stream(body,runtime,'processo')

    @app.post('/chat/stream', tags=['Chat'], response_class=StreamingResponse,
              responses={200:{'content':{'text/event-stream':{}},'description':'Eventos inicio, delta, resultado ou erro.'}})
    def stream(body: ChatRequest, _=Depends(auth), runtime=Depends(rt)):
        history = runtime.start(body.conversa_id)
        request_id = uuid4()
        events = queue.SimpleQueue()
        cancelled = threading.Event()
        events.put(('inicio', {'conversa_id':str(body.conversa_id),'requisicao_id':str(request_id)}))

        def emit(piece):
            if cancelled.is_set():
                raise StreamCancelled()
            if piece:
                events.put(('delta', {'texto':piece}))

        def worker():
            turn = None; terminal = None
            try:
                payload, candidate_turn = runtime.answer(body, request_id, history, emit)
                if not cancelled.is_set():
                    terminal = ('resultado', payload.model_dump(mode='json'))
                    turn = candidate_turn
            except StreamCancelled:
                pass
            except Exception as exc:
                status, code, message = _error(exc)
                LOG.error('Stream %s: %s (%s)', request_id, code, type(exc).__name__)
                if not cancelled.is_set():
                    terminal = ('erro', {'status':status,'codigo':code,'mensagem':message,
                                         'requisicao_id':str(request_id)})
            finally:
                runtime.finish(body.conversa_id, turn)
                if terminal is not None:
                    events.put(terminal)
                events.put(None)

        try:
            threading.Thread(target=worker, name=f'rag-{request_id}', daemon=True).start()
        except BaseException:
            runtime.finish(body.conversa_id)
            raise

        async def iterator():
            last = time.monotonic()
            try:
                while True:
                    try:
                        item = events.get_nowait()
                    except queue.Empty:
                        if time.monotonic()-last >= 10:
                            yield ': heartbeat\n\n'; last=time.monotonic()
                        await asyncio.sleep(.05)
                        continue
                    if item is None:
                        break
                    yield _sse(*item); last=time.monotonic()
            finally:
                cancelled.set()

        return StreamingResponse(iterator(), media_type='text/event-stream',
                                 headers={'Cache-Control':'no-cache, no-transform','X-Accel-Buffering':'no'})

    @app.get('/documents', tags=['Documentos'])
    def documents(_=Depends(auth), runtime=Depends(rt)):
        return runtime.rag.store.documents()

    @app.get('/normas', tags=['Documentos'])
    def normas(_=Depends(auth), runtime=Depends(rt)):
        from contextlib import closing
        # Usa a mesma consulta do chat V4.4, sem alterar o banco.
        from .index_v43 import NAMES
        with closing(runtime.rag.store.connect()) as db:
            rows = db.execute('SELECT filename,scope,count(*) FROM units GROUP BY filename,scope ORDER BY filename,scope').fetchall()
        return [{'arquivo':f,'diploma':s,'norma':NAMES.get(s,'norma não identificada'),'unidades':n} for f,s,n in rows]

    @app.post('/ingest', tags=['Documentos'])
    def ingest(arquivo: UploadFile = File(...), _=Depends(auth), runtime=Depends(rt)):
        name = PurePosixPath((arquivo.filename or '').replace('\\','/')).name
        suffix = PurePosixPath(name).suffix.lower()
        if not name or len(name)>240 or any(ord(c)<32 for c in name) or suffix not in ('.pdf','.docx','.txt','.md'):
            raise HTTPException(415, 'Envie um PDF, DOCX, TXT ou MD válido.')
        max_bytes = min(10, getattr(runtime.rag.settings, 'max_file_mb',10))*1024*1024
        data = arquivo.file.read(int(max_bytes)+1)
        if not data:
            raise HTTPException(422, 'Arquivo vazio.')
        if len(data)>max_bytes:
            raise HTTPException(413, 'Arquivo acima do limite permitido.')
        with runtime.exclusive():
            try:
                result = runtime.rag.ingest(name, data)
            except ValueError:
                raise HTTPException(422, 'Não foi possível indexar o documento. Confira o formato, o texto extraível e o modelo do índice.') from None
            except Exception as exc:
                status, code, message = _error(exc)
                LOG.error('Falha de ingestão: %s (%s)', code, type(exc).__name__)
                raise HTTPException(status, {'codigo':code,'mensagem':message}) from None
            changed = result.get('status') == 'indexado'
            if changed:
                runtime.sessions.reset_all()
            return {**result, 'memorias_limpas':changed}

    return app


app = create_app()
