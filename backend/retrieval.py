"""BM25 and dense search, both scoped to the current access set before scoring."""
from collections import Counter
import math, re, threading, functools, time, logging
import snowballstemmer
import numpy as np
from qdrant_client import QdrantClient, models as qm
from backend import models
from backend.store import db, available, stamp, verify, INDEX_SQL
from backend.ingest import plain

STOP = set("и в с к при из на что кто как чтобы а это надо нужно мне по ли бы вы у если об от со о для не сделать делать да нет есть или мы еще мой только там он то я можно какой какие когда без до для уже нам меня им после наш во куда раз при этом нужно пожалуйста подскажите скажи расскажи должен должна поступить".split())
LOCAL=threading.local()
STOP.update("какое какая каких какую какие каков какова кем кому зачем почему где какому сколько хочу узнать нас это этот эти этим этом эта ему поводу мне происходит делать через подскажите подсказать получить выдается чем является случая дать объясни какие требуется таком такой таком будет какой этого его когда каким моего ответ порядке предложи".split())
LOG=logging.getLogger("uvicorn.error")

@functools.lru_cache(maxsize=60000)
def stem(word):
    if not hasattr(LOCAL,"stemmer"):
        LOCAL.stemmer=snowballstemmer.stemmer("russian")
    return LOCAL.stemmer.stemWord(word)

def tokens(text):
    return [stem(t) for t in re.findall(r"[а-яa-z0-9]+",text.lower().replace("ё","е")) if len(t)>1 and t not in STOP]

def expand(question):
    extra=[]
    for pattern,terms in (
        ('не довез|недовез|не привез|не хватает|меньше|не хват|недосчит','недостача расхождение приемка'),
        ('разбил|бой|боем|помят|разбит|брак','повреждение товара'),
        ('водител|машина|привезли','приемка поставка'),
        ('не сход|разноглас','расхождение'),
        ('сигарет','табак табачная продукция'),('электронн.*наклад','эдо'),
        ('срок годн','остаточный срок годности'),('пересч','инвентаризация')):
        if re.search(pattern,question.lower().replace('ё','е')):
            extra.append(terms)
    return question+" "+" ".join(extra)

def general_procedure(q):
    q=q.lower().replace("ё","е")
    return bool(re.search(r'\bкак\b|порядок|порядке|по шагам|инструкци|этапы',q)
                and not re.search(r'\bесли\b|отказ|срок|сколько|можно ли|поломк|не работа|ошибк|отсутств|сбой|исключен|должен ли',q))

def workflow(question,key,role):
    """Resolve the single Markdown procedure with its preconditions in source order."""
    with db() as c:
        doc=c.execute('SELECT * FROM docs WHERE id=?',(key,)).fetchone()
        if not doc or not set(tokens(question)).intersection(tokens(doc['title'])):return []
        heads=list(re.finditer(r'^(#{2,6})[ \t]+(.+)$',doc['body'],re.M))
        groups=[]
        for n,h in enumerate(heads):
            if h[1]!='##' or not re.search(r'пошагов|порядок проведен|порядок приемк|алгоритм действ',h[2].lower().replace("ё","е")):continue
            start=n+1
            end=next((i for i in range(start,len(heads)) if heads[i][1]=='##'),len(heads))
            if start<end:
                prior=[j for j in range(n) if heads[j][1]=='##' and re.search(r'общие принципы',heads[j][2],re.I)]
                groups.append((prior[-1] if prior else start,end))
        if len(groups)!=1:return []
        rows=[dict(r) for r in c.execute("SELECT * FROM sections WHERE doc=? AND num>=? AND num<? ORDER BY num",(key,*groups[0])).fetchall()]
        rows=[r for r in rows if r["content"]]
        if len(rows)<2 or len(rows)>10 or not verify(c,role,rows):return []
        return rows

def prioritize_steps(question,role,top,candidates,bm,dense):
    """Keep the leading match. Add related steps only for a clear majority manual."""
    if not top:return top
    key=top[0]['doc']
    if sum(r['doc']==key for r in top[:5])<3:return top
    general=general_procedure(question)
    if not general and not re.search(r'можно ли|без\s|запре[тщ]|допустим|разрешен',question,re.I):return top
    steps=workflow(question,key,role)
    if not steps:return top
    if not general:
        # A question about permission needs the relevant checkpoint or entry condition.
        words=set(tokens(question))
        steps=[max(steps,key=lambda r:len(words.intersection(tokens(r['heading']))))]
    by_num={r['num']:r for r in candidates.values() if r['doc']==key}
    scored={r['ix']:r for r in top}
    result=[top[0]]
    used={top[0]['ix']}
    for step in steps:
        row=by_num.get(step['num'])
        if not row or row['ix'] in used:continue
        i=row['ix']
        candidate=scored.get(i) or dict(row,bm=round(bm.get(i,0),3),dense=round(dense.get(i,0),3),rrf=0)
        result.append(dict(candidate,workflow=True))
        used.add(i)
        if len(result)==5:break
    return (result+[row for row in top if row['ix'] not in used])[:20]

class Search:
    def __init__(self):
        self.lock=threading.RLock()
        self.version=None
        self.count=0

    def load(self,version):
        if self.version==version: return
        with db() as c:
            rows=[dict(r) for r in c.execute(INDEX_SQL).fetchall()]
        vecdb=QdrantClient(":memory:")
        points=[]
        vectors=models.read_vectors() if not models.OFFLINE else {}
        indexed=set()
        count=0
        dim=None
        for i,row in enumerate(rows):
            row["ix"]=i
            row["tf"]=Counter(tokens(row["title"]+" "+row["heading"]+" "+row["heading"]+" "+row["content"]))
            row["size"]=sum(row["tf"].values())
            vec=vectors.get(models.cache_name(row)) if vectors else None
            if vec is not None:
                if dim is None:
                    dim=len(vec)
                    vecdb.create_collection("sections",vectors_config=qm.VectorParams(size=dim,distance=qm.Distance.COSINE))
                points.append(qm.PointStruct(id=i,vector=vec.tolist(),payload={"doc":row["doc"]}))
                indexed.add(row["doc"])
                count+=1
                if len(points)>=128:
                    vecdb.upsert("sections",points)
                    points=[]
        if points:
            vecdb.upsert("sections",points)
        self.index=vecdb
        self.count=count
        self.indexed_docs=indexed
        self.rows=rows
        self.version=version

    def search(self,q,role,method="hybrid",debug=False,scope=""):
        start=time.monotonic()
        query=expand(q)
        words=set(tokens(query))
        with self.lock:
            with db() as c:
                version=stamp(c)
                allowed=available(c,role)
                if scope:allowed={scope:allowed[scope]} if scope in allowed else {}
            self.load(version)
            candidates={r['ix']:r for r in self.rows if r["doc"] in allowed}
            dense={}
            if method!="bm25" and self.count and allowed and not models.OFFLINE:
                try:
                    vec=models.vectorize([q[:2200]],query=True,timeout=5)[0]
                    filt=None
                    if not self.indexed_docs.issubset(allowed):
                        filt=qm.Filter(must=[qm.FieldCondition(key="doc", match=qm.MatchAny(any=list(allowed)))])
                    for p in self.index.query_points("sections",query=vec.tolist(),query_filter=filt,limit=20).points:
                        if p.id in candidates:
                            dense[p.id]=float(p.score)
                except Exception as e:
                    LOG.warning("Embedding unavailable: %s",type(e).__name__)
        n=len(candidates)
        avg=sum(r['size'] for r in candidates.values())/max(n,1) or 1
        df=Counter(w for r in candidates.values() for w in words if w in r['tf'])
        bm={}
        for i,r in candidates.items():
            score=0
            for w in words:
                f=r["tf"][w]
                if f:
                    score+=math.log(1+(n-df[w]+.5)/(df[w]+.5))*f*2.35/(f+1.35*(.25+.75*r["size"]/avg))
            if score: bm[i]=score
        lexical=sorted(bm,key=bm.get,reverse=True)[:20]
        rrf=Counter()
        for ranking in [lexical,list(dense)]:
            for rank,i in enumerate(ranking,1):
                rrf[i]+=1/(60+rank)
        top=[dict(candidates[i],bm=round(bm.get(i,0),3),dense=round(dense.get(i,0),3),
                  rrf=round(s,6)) for i,s in rrf.most_common(20)]
        ranked=False
        # A document could have been retired while the embedding was being computed.
        with db() as c:
            if stamp(c)!=version or not verify(c,role,top):
                return {},[],{"search":"Обновление базы","reranked":False,"sections":0,"allowed":0,"search_ms":0},version
        if models.RERANK and method in ("hybrid","reranked") and top:
            try:
                top=models.rerank(q[:500],top[:6])+top[6:]
                ranked=True
            except Exception as e:
                LOG.warning("Reranker unavailable: %s",type(e).__name__)
        if method=="hybrid" and top:
            top=prioritize_steps(q,role,top,candidates,bm,dense)
            with db() as c:
                if stamp(c)!=version or not verify(c,role,top):
                    return {},[],{"search":"Обновление базы","reranked":False,"sections":0,"allowed":0,"search_ms":0},version
        trace={"search":"BM25 + Qwen Embedding" if dense else "BM25","reranked":ranked,
               "workflow":sum(1 for r in top[:5] if r.get("workflow")),
               "allowed":len(allowed),"sections":n,"search_ms":round((time.monotonic()-start)*1000)}
        if debug:
            trace['ranking']=[{k:v for k,v in r.items() if k in ('title','heading','bm','rrf','dense','cross','doc','num','workflow')} for r in top[:5]]
        return allowed,top,trace,version

searcher=Search()
