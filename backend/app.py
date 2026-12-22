"""Local multi-profile demo. Identity selection stands in for the portal SSO."""
import asyncio, json, logging, os, re, secrets, threading, time
from datetime import date
from contextlib import asynccontextmanager
from typing import Literal
from fastapi import BackgroundTasks, FastAPI, Request, Response, HTTPException, Query, Depends
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, ConfigDict, Field
from backend.store import BASE,ROLES,db,init,active,available,stamp,bump,verify,FIELDS,readable,published
from backend.answer import answer, result
from backend.retrieval import searcher
from backend.ingest import put
from backend import models

@asynccontextmanager
async def lifespan(app):
    init()
    with db() as c:
        epoch=stamp(c)
    await asyncio.to_thread(searcher.load,epoch)
    if not models.OFFLINE:
        await asyncio.to_thread(models.ollama)
    if not models.OFFLINE and os.getenv("RETAIL_WARMUP")=="1":
        log=logging.getLogger("uvicorn.error")
        if models.ENGINE=="ollama":
            log.info("Loading %s before the first search...",models.EMBED)
            try:
                await asyncio.to_thread(models.vectorize,["Проверка поиска по базе знаний"],query=True,timeout=90)
            except Exception as exc:
                log.warning("Embedding warmup failed: %s. BM25 remains available.",type(exc).__name__)
        log.info("Warming up %s with synthetic text...",models.GEN)
        try:
            ready=await asyncio.to_thread(models.warmup)
            if ready is None:log.warning("Invalid model warmup response")
            else:log.info("%s is ready",models.GEN)
        except Exception as exc:
            log.warning("Warmup failed: %s. Fallback search remains available.",type(exc).__name__)
    yield

app=FastAPI(title="Инфоцентр",docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost","127.0.0.1","testserver"])
STATIC = BASE / "frontend" / "static"
app.mount("/static",StaticFiles(directory=STATIC),name="static")

@app.middleware("http")
async def local_headers(req:Request, call_next):
    if req.method=="POST":
        if req.headers.get('x-retail-client')!="web" or req.headers.get("sec-fetch-site","same-origin")=="cross-site":
            return JSONResponse({"detail":"Запрос отклонён"},status_code=403)
        if int(req.headers.get('content-length','0'))>2_500_000:
            return JSONResponse({"detail":"Слишком большой файл"},status_code=413)
    out=await call_next(req)
    out.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer",
        "Content-Security-Policy":"default-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"})
    return out

@app.get("/")
def index():
    return FileResponse(STATIC/"index.html")

def uid():return secrets.token_hex(16)

def identity(request:Request):
    sid=request.cookies.get('retail','')
    with db() as c:
        r=c.execute("SELECT profile FROM sessions WHERE sid=? AND created>?",(sid,time.time()-86400)).fetchone()
    if not r or r["profile"] not in ROLES: raise HTTPException(401,"Выберите профиль заново")
    return sid,r["profile"]

def editor(user=Depends(identity)):
    if user[1]!="editor": raise HTTPException(403,"Нужен профиль методолога")
    return user

def mask(s):
    s=re.sub(r"[\w.+-]+@[\w.-]+\.[\w-]+","[почта]",s)
    return re.sub(r"(?<!\d)(?:\+?[78][\s()-]*)?(?:\d[\s()-]*){10,16}(?!\d)","[номер] ",s)

class Payload(BaseModel):
    model_config=ConfigDict(extra="forbid")
class Login(Payload):
    profile:Literal["dataset","director","admin","cashier","editor"]
class Message(Payload):
    question:str=Field(min_length=1,max_length=5000)
    scope:str=Field(default="",pattern="^(?:[a-f0-9]{16})?$")
    thread:str=Field(default="",max_length=64,pattern="^[a-f0-9]*$")
class Vote(Payload):
    id:str
    reason:Literal["Помогло","Неверно","Устарело","Неполно","Не для моей роли","Долго",""]
class Ticket(Payload):
    id:str
class Publication(Payload):
    status:Literal["live","review","retired"]
    roles:list[Literal["director","admin","cashier","editor"]]
    owner:str=Field(max_length=100)
    edition:str=Field(max_length=64)
    starts:str=Field(max_length=10)
    expires:str=Field(default="",max_length=10)
    family:str=Field(min_length=1,max_length=100)
    topic:str=Field(min_length=1,max_length=100)
    replace:bool=False
class Upload(Payload):
    name:str=Field(min_length=1,max_length=240)
    content:str=Field(min_length=4,max_length=800000)

@app.post("/api/login")
def login(data:Login,req:Request,response:Response):
    sid=uid()
    with db() as c:
        c.execute("DELETE FROM sessions WHERE sid=? OR created<?",(req.cookies.get("retail",""),time.time()-86400))
        c.execute("INSERT INTO sessions VALUES (?,?,?)",(sid,data.profile,time.time()))
    response.set_cookie("retail",sid,httponly=True,samesite="strict",max_age=86400)
    return {"role":data.profile}

@app.get("/api/me")
def me(user=Depends(identity)):
    sid,role=user
    with db() as c:
        count=len(available(c,role))
        return {"role":role,"roles":ROLES,"count":count,"stamp":stamp(c),"demo":getattr(app.state,"demo",False),
                "total":c.execute("SELECT count(*) AS n FROM docs").fetchone()['n'] if role=="editor" else count,
                "engine":models.GEN if not models.OFFLINE else "Без генерации"}

def visible(out,c,role):
    if out.get("version")!=stamp(c) or not verify(c,role,out['sources']):
        return result("expired","База знаний изменилась. Задайте вопрос повторно для проверки актуальной редакции.")
    return out

def serialize(r,c,role):
    out=visible(json.loads(r["result"]),c,role)
    out.pop("context",None)
    return dict(out,id=r["id"],thread=r["thread"],question=r["query"],created=r["created"],
                ms=r["ms"],feedback=r["feedback"],ticket=r["ticket"])

@app.get("/api/threads")
def threads(user=Depends(identity)):
    with db() as c:
        rows=c.execute("SELECT thread,query,created FROM events WHERE sid=? ORDER BY created",(user[0],)).fetchall()
        found={}
        for r in rows:
            found.setdefault(r['thread'],dict(r))["created"]=r["created"]
        return sorted(found.values(),key=lambda x:-x['created'])[:50]

@app.get("/api/threads/{thread}")
def messages(thread:str,user=Depends(identity)):
    with db() as c:
        rows=c.execute("SELECT * FROM events WHERE sid=? AND thread=? ORDER BY created",(user[0],thread)).fetchall()
        if not rows: raise HTTPException(404,"Диалог не найден")
        return [serialize(r,c,user[1]) for r in rows]

@app.post("/api/chat")
def chat(data:Message,user=Depends(identity)):
    started=time.monotonic()
    question=data.question.strip()
    if not question:raise HTTPException(422,"Введите вопрос")
    sid,role=user
    thread=data.thread or uid()
    prev={}
    with db() as c:
        if data.thread:
            r=c.execute("SELECT result FROM events WHERE sid=? AND thread=? ORDER BY created DESC LIMIT 1",(sid,thread)).fetchone()
            if not r:raise HTTPException(404,"Диалог не найден")
            prior=visible(json.loads(r["result"]),c,role)
            prev=prior.get("context",{})
            if prior.get("scope",{}).get("id","")!=data.scope:
                raise HTTPException(409,"При смене документа откройте новый диалог.")
        if data.scope and data.scope not in available(c,role):
            raise HTTPException(404,"Документ недоступен.")
    out=answer(question,role,prev,scope=data.scope)
    msg=uid()
    ms=round((time.monotonic()-started)*1000)
    with db() as c:
        if not c.execute("SELECT sid FROM sessions WHERE sid=? AND profile=?",(sid,role)).fetchone():
            raise HTTPException(401,"Профиль изменён")
        out=visible(out,c,role)
        c.execute("INSERT INTO events(id,sid,thread,profile,created,query,result,mode,ms) VALUES (?,?,?,?,?,?,?,?,?)",
                  (msg,sid,thread,role,time.time(),mask(question),json.dumps(out,ensure_ascii=False),out['mode'],ms))
        return serialize(c.execute("SELECT * FROM events WHERE id=?",(msg,)).fetchone(),c,role)

@app.post("/api/feedback")
def feedback(data:Vote,user=Depends(identity)):
    with db() as c:
        if not c.execute("UPDATE events SET feedback=? WHERE id=? AND sid=?",(data.reason,data.id,user[0])).rowcount:
            raise HTTPException(404,"Ответ не найден")
    return {"feedback":data.reason}

@app.post("/api/support")
def support(data:Ticket,user=Depends(identity)):
    with db() as c:
        code='ЗП-'+data.id[:8].upper()
        if not c.execute("UPDATE events SET ticket=? WHERE id=? AND sid=?",(code,data.id,user[0])).rowcount:
            raise HTTPException(404,"Ответ не найден")
    return {"ticket":code}

def public_info(d,role):
    row=dict(d)
    row["available"]=published(d) if role=="dataset" else active(d,role)
    if role!='editor':
        for k in ('access_list','family'):row.pop(k,None)
        if role!='dataset':row.pop('filename',None)
    return row

@app.get("/api/docs")
def catalog(q:str=Query("",max_length=200),topic:str="",status:str="",offset:int=Query(0,ge=0),full:bool=False,user=Depends(identity)):
    role=user[1]
    with db() as c:
        docs=c.execute("SELECT "+FIELDS+" FROM docs ORDER BY title").fetchall() if role=='editor' else list(available(c,role).values())
        topics=sorted({d['topic'] for d in docs})
        counts={k:sum(d['status']==k for d in docs) for k in ('live','retired','review')}
        key=q.lower().replace("ё","е").split()
        results=[]
        for d in docs:
            if status and d["status"]!=status or topic and d["topic"]!=topic:continue
            s=(d['title']+" "+d["topic"]+" "+d["id"]+(" "+d['filename'] if role in ('editor','dataset') else "")).lower().replace("ё","е")
            missing=[t for t in key if t not in s]
            if missing:
                if not full: continue
                body=c.execute("SELECT body FROM docs WHERE id=?",(d['id'],)).fetchone()['body'].lower().replace("ё","е")
                if not all(t in body for t in missing):continue
            results.append(d)
        results.sort(key=lambda d: ({"live":0,"retired":1}.get(d["status"],2),d["title"]))
        return {"total":len(results),"topics":topics,"counts":counts,"rows":[public_info(d,role) for d in results[offset:offset+25]]}

def open_source(key,num,role,review=False):
    with db() as c:
        d=c.execute("SELECT "+FIELDS+" FROM docs WHERE id=?",(key,)).fetchone()
        if not d or not (review and role=="editor" or readable(c,d,role)):
            raise HTTPException(404,"Раздел недоступен. Обновите результаты поиска.")
        rows=c.execute("SELECT num,heading,content FROM sections WHERE doc=? ORDER BY num",(key,)).fetchall()
        if num is not None and not any(r['num']==num for r in rows):raise HTTPException(404,"Раздел недоступен")
        original=c.execute("SELECT body FROM docs WHERE id=?",(key,)).fetchone()["body"]
        return dict(public_info(d,role),sections=[dict(r) for r in rows],original=original)

@app.get("/api/sources/{key}/{num}")
def detail(key:str,num:int,user=Depends(identity)):return open_source(key,num,user[1])
@app.get("/api/docs/{key}")
def document(key:str,user=Depends(identity)):return open_source(key,None,user[1],True)

def record(c,doc,action):
    c.execute("INSERT INTO journal VALUES(?,?,?,?,?)",(uid(),time.time(),doc,action,'editor'))
    bump(c)

index_lock=threading.Lock()
index_error=False

def refresh_vectors():
    """Keep lexical search available while new document vectors are being written."""
    global index_error
    with index_lock:
        try:
            models.build()
            with searcher.lock:
                with db() as c:
                    epoch=stamp(c)
                searcher.version=None
                searcher.load(epoch)
            index_error=False
        except Exception as exc:
            index_error=True
            logging.getLogger("uvicorn.error").warning("Index refresh failed: %s",type(exc).__name__)

@app.post("/api/reindex")
def reindex(tasks:BackgroundTasks,user=Depends(editor)):
    if models.OFFLINE:raise HTTPException(409,"Эмбеддинги выключены в этом режиме.")
    if not index_lock.locked():
        tasks.add_task(refresh_vectors)
    return {"ok":True}

@app.post("/api/upload")
def upload(data:Upload,user=Depends(editor)):
    if not data.name.lower().endswith(".md") or not data.content.strip() or "\0" in data.content:
        raise HTTPException(422,"Загрузите текстовый Markdown в UTF-8")
    with db() as c:
        key,n=put(c,data.name,data.content,{})
        if n:record(c,key,"Импорт")
    return {"id":key,"new":bool(n)}

@app.post("/api/docs/{key}")
def publish(key:str,data:Publication,user=Depends(editor),tasks:BackgroundTasks=None):
    fields=[data.starts,data.owner,data.edition,data.family,data.topic]
    if data.status=='live' and (not data.roles or not all(v.strip() for v in fields)):
        raise HTTPException(422,"Для публикации заполните все поля и выберите роли.")
    try:
        for s in [data.starts,data.expires]:
            if s and date.fromisoformat(s).isoformat()!=s:raise ValueError
        if data.expires and data.starts>=data.expires:raise ValueError
    except ValueError:raise HTTPException(422,"Проверьте даты действия редакции")
    with db() as c:
        if not c.execute("SELECT id FROM docs WHERE id=?",(key,)).fetchone():raise HTTPException(404,"Документ не найден")
        if data.replace and data.status=='live':
            if data.starts>date.today().isoformat():raise HTTPException(422,"Для будущей редакции задайте дату окончания прежней вручную.")
            c.execute("UPDATE docs SET status='retired' WHERE family=? AND id<>? AND status='live' AND starts<=?",
                      (data.family.strip(),key,data.starts))
        c.execute("UPDATE docs SET starts=?,expires=?,status=?,access_list=?,owner=?,edition=?,family=?,topic=? WHERE id=?",
                (data.starts,data.expires,data.status,','.join(sorted(set(data.roles))),data.owner.strip(),data.edition.strip(),
                 data.family.strip(),data.topic.strip(),key))
        record(c,key,data.status)
    if data.status=='live' and tasks is not None and not models.OFFLINE:
        tasks.add_task(refresh_vectors)
    return {"ok":True}

@app.get("/api/stats")
def stats(user=Depends(identity)):
    with db() as c:
        cond,args=("",()) if user[1]=='editor' else (" WHERE sid=?",(user[0],))
        rows=c.execute("SELECT created,ms,mode,feedback,profile,ticket FROM events"+cond+" ORDER BY created DESC",args).fetchall()
        queue=[]
        if user[1]=='editor':
            queue=[dict(r) for r in c.execute("SELECT ticket,query,profile,created,feedback FROM events WHERE ticket<>'' OR feedback NOT IN ('','Помогло') ORDER BY created DESC LIMIT 30").fetchall()]
        return {"rows":[dict(r) for r in rows],"queue":queue}

@app.get("/api/system")
def system(user=Depends(editor)):
    with db() as c:
        stamp_now=stamp(c)
        recent=[dict(r) for r in c.execute("SELECT created,title,action FROM journal JOIN docs ON docs.id=journal.doc ORDER BY created DESC LIMIT 10").fetchall()]
    with searcher.lock:
        searcher.load(stamp_now)
    return dict(vectors=searcher.count,sections=len(searcher.rows),indexed_docs=len(searcher.indexed_docs),embed=models.EMBED,engine=models.ENGINE,
                indexing=index_lock.locked(),index_error=index_error,
                model=models.GEN,rank=models.RERANK,recent=recent)
