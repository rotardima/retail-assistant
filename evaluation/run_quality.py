"""Resume archived dataset ranks, prefetch missing ones and run the actual answer selector locally.
Run during a stable catalogue version with Qwen4, Ollama embeddings and the local reranker running.
"""
import os
os.environ.update(RETAIL_EMBED_CPU="1", RETAIL_GEN="Qwen4-35B-A3B", RETAIL_ENGINE="llama",
                  RETAIL_RERANK="yes", OPENBLAS_NUM_THREADS="1")
import time, json, concurrent.futures as cf
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch
from threading import Event
import httpx
from evaluation.evaluate_archive import RANKS, ANSWERS, RUN, cases, append, read, models, searcher
from backend.store import db,stamp,available,verify
from backend import answer as assistant

def log(*args):
    print(time.strftime('%H:%M:%S'),*args,flush=True)

def index(path):
    rows=read(path)
    out={x["id"]:x for x in rows}
    assert len(out)==len(rows)
    return out

def main():
    bank=cases()
    with db() as c:
        epoch=stamp(c)
        library=available(c,"dataset")
    assert set(library)=={x['doc'] for x in bank if x['doc']}
    with httpx.Client(timeout=90,trust_env=False) as client:
        assert client.get('http://127.0.0.1:8125/v1/models').raise_for_status().json()["data"][0]["id"]==models.GEN
    log('Loading search',epoch,models.GEN,models.ollama())
    searcher.load(epoch)
    assert searcher.count==15546
    ranks=index(RANKS)
    done=index(ANSWERS)
    keys={r['id'] for r in bank}
    assert done.keys()<=ranks.keys()<=keys
    def hydrate(rec):
        out=[]
        for hit in rec['rank']:
            r=searcher.rows[hit['ix']]
            assert (r['doc'],r['num'])==(hit['doc'],hit['num']) and r['doc'] in library
            out.append(dict(r,**hit))
        return out
    for case in bank:
        key=case['id']
        if key in ranks:
            rec=ranks[key]
            # Archive access for 'dataset' is date independent. Verify the catalogue revision,
            # the entire question bank, ranking configuration and every section mapping.
            assert rec['epoch'].split(':')[1:]==epoch.split(':')[1:] and rec['query']==case['question']
            t=rec['trace']
            assert t['allowed']==1244 and t['sections']==15546 and t['reranked'] and 'Embedding' in t['search']
            assert len(hydrate(rec))==20
        if key in done:
            assert done[key]['question']==case['question'] and done[key]['epoch']==epoch
    pending=[r for r in bank if r['id'] not in ranks]
    log('Validated ranks',len(ranks),'done',len(done),'pending search',len(pending))
    stop=Event()
    def fill():
        with RANKS.open('a',encoding='utf-8') as f:
            for i,r in enumerate(pending):
                if stop.is_set():return
                q=r['question']
                for attempt in range(5):
                    allowed,top,trace,version=searcher.search(q,'dataset')
                    assert version==epoch and len(allowed)==1244
                    if trace['reranked'] and 'Embedding' in trace['search'] and len(top)==20:break
                    log('Incomplete search',r['id'],trace)
                    time.sleep(2+attempt)
                else:raise RuntimeError('No complete ranking '+r['id'])
                row=dict(id=r['id'],query=q,epoch=epoch,trace=trace,rank=[{k:v for k,v in x.items() if k in ('ix','doc','num','dense','bm','rrf','cross','workflow')} for x in top])
                append(f,row)
                ranks[r['id']]=row
                if i%20==0 or i==len(pending)-1:log('Ranks',len(ranks))
    if len(done)==len(bank):return
    if pending:
        assert models.vectorize(["Проверка поиска"],query=True,timeout=100).shape==(1,1024)
    log('Warmup',models.warmup())
    counts=Counter(x['mode'] for x in done.values())
    with cf.ThreadPoolExecutor(max_workers=1) as pool,ANSWERS.open("a",encoding="utf-8") as f:
        job=pool.submit(fill)
        try:
            for case in bank:
                key=case['id']
                if key in done:continue
                while key not in ranks:
                    if job.done():
                        job.result()
                        assert key in ranks
                    else:time.sleep(.2)
                record=ranks[key]
                assert record['query']==case['question']
                def cached(q,role,method,debug,scope):
                    assert q==record['query'] and not scope and role=='dataset' and method=='hybrid'
                    return library,hydrate(record),dict(record['trace']),epoch
                # Only patch the reference in answer.py. The independent search worker uses the real index.
                for attempt in range(3):
                    t0=time.monotonic()
                    with patch.object(assistant,'searcher',SimpleNamespace(search=cached)):
                        a=assistant.answer(case['question'],'dataset')
                    dt=time.monotonic()-t0
                    if a['mode']!='links_only' or a['trace'].get('generator')!='Без генерации':break
                    log('Selector fallback',key,attempt+1)
                    with httpx.Client(timeout=40,trust_env=False) as client:
                        client.get('http://127.0.0.1:8125/health').raise_for_status()
                    if attempt<2: time.sleep(1)
                with db() as c:
                    assert a["version"]==epoch==stamp(c) and verify(c,"dataset",a["sources"])
                result=dict(id=key,question=case['question'],epoch=epoch,mode=a['mode'],generator=a['trace'].get('generator'),
                       summary=a['summary'],steps=a['steps'],notice=a.get("notice",""),choices=a["choices"],
                       refs=[[s['doc'],s['num']] for s in a['sources']],select_s=round(dt,3),retries=attempt)
                append(f,result)
                done[key]=result
                counts[a['mode']]+=1
                if len(done)%20==0 or len(done)<=4:log('Answers',len(done),dict(counts),result['select_s'])
            job.result()
        finally:stop.set()
    assert len(ranks)==len(done)==len(bank)
    log('Finished',len(done),dict(counts))

if __name__=="__main__":main()
