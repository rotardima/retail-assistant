"""Two-stage local quality run. Store ranks before running the production evidence selector.
No test answer, document ID, topic or snippet is included in a search query.
"""
import json, os, sys, time, hashlib, re
from collections import Counter
from pathlib import Path
from unittest.mock import patch
import httpx
import numpy as np
from evaluation.make_questions import ROOT,read,clean
from evaluation.review_questions import FINAL
from backend.store import db,stamp,available,verify
from backend import models
from backend.retrieval import searcher
from backend.answer import answer
NEGATIVE=[
 "Когда состоится следующий запуск космического телескопа «Джеймс Уэбб»?",
 "Кто написал музыку для фильма «Интерстеллар»?",
 "Сколько островов в архипелаге Шпицберген?",
 "Какой счёт в последнем футбольном матче между Венгрией и Японией?",
 "Чему равна масса Сатурна в килограммах?",
 "Какая погода будет в Тбилиси вечером в субботу?",
 "Как получить в прокате велосипед на набережной Сочи?",
 "Во сколько сегодня начинается балет в Мариинском театре?",
 "Сколько лет строили Эйфелеву башню?",
 "Сколько стоит проезд по маршруту Казань — Уфа в спальном вагоне?",
 "На каком языке писал свои пьесы Уильям Шекспир?",
 "Какие породы кошек были выведены в Норвегии?",
]
DIGEST=hashlib.sha256(FINAL.read_bytes()).hexdigest()[:12]
RUN=ROOT/DIGEST
RUN.mkdir(exist_ok=True)
RANKS=RUN/"ranks.jsonl"
ANSWERS=RUN/"answers.jsonl"

def cases():
    cases=read(FINAL)
    assert len(cases)==len({r["doc"] for r in cases})==len({r["question"] for r in cases})==1244
    return cases+[dict(id="N%03d"%i,question=q,doc=None,num=None,kind='Вне базы',style='Вне базы') for i,q in enumerate(NEGATIVE,1)]

def append(f,record):
    f.write(json.dumps(record,ensure_ascii=False,separators=(',',':'))+"\n")
    f.flush()

def rank():
    os.environ['RETAIL_RERANK_PORT']='8129'
    os.environ['RETAIL_BULK_PORT']='8127'
    models.RERANK=True
    with db() as c:
        epoch=stamp(c)
        assert len(available(c,'dataset'))==1244
    searcher.load(epoch)
    assert searcher.count==15546
    previous={r['id'] for r in read(RANKS)}
    todo=[r for r in cases() if r['id'] not in previous]
    start=time.monotonic()
    print('Run',DIGEST,'remaining',len(todo),flush=True)
    with httpx.Client(timeout=90,trust_env=False) as client,RANKS.open('a',encoding='utf-8') as f:
        for i in range(0,len(todo),32):
            batch=todo[i:i+32]
            texts=["Instruct: Retrieve retail procedures and policy sections answering the employee's question.\nQuery: "+r["question"] for r in batch]
            embs=models.bulk_vectors(texts,client)
            assert embs.shape==(len(batch),1024)
            for item,vec in zip(batch,embs,strict=True):
                q=item['question']
                def get_vec(texts,query,timeout):
                    assert query and texts==[q]
                    return vec[None,:]
                with patch.object(models,'vectorize',get_vec):
                    allowed,top,trace,version=searcher.search(q,'dataset')
                assert version==epoch and trace['reranked'] and 'Embedding' in trace['search'] and len(allowed)==1244
                append(f,dict(id=item['id'],query=q,epoch=epoch,trace=trace,rank=[{k:v for k,v in x.items() if k in ('ix','doc','num','dense','bm','rrf','cross','workflow')} for x in top]))
            print(i+len(batch),len(todo),round(time.monotonic()-start,1),'s',flush=True)

def replay():
    models.ENGINE="llama"
    models.GEN="Qwen4-35B-A3B"
    models.OFFLINE=False
    models.RERANK=True
    with db() as c:
        epoch=stamp(c)
        library=available(c,"dataset")
    with httpx.Client(timeout=30,trust_env=False) as client:
        info=client.get('http://127.0.0.1:8125/v1/models').raise_for_status().json()
        assert info["data"][0]["id"]==models.GEN
    searcher.load(epoch)
    ranks={x['id']:x for x in read(RANKS)}
    done={x["id"] for x in read(ANSWERS)}
    todo=[r for r in cases() if r['id'] not in done]
    print('Replay',DIGEST,len(ranks),'ranks, remaining',len(todo),flush=True)
    start=time.monotonic()
    counts=Counter()
    with ANSWERS.open('a',encoding='utf-8') as f:
        for idx,r in enumerate(todo,1):
            record=ranks[r["id"]]
            assert record["epoch"]==epoch and record["query"]==r["question"]
            def cached(q,role,method,debug,scope):
                assert q==record['query'] and not scope and role=='dataset'
                top=[]
                for stub in record['rank']:
                    row=searcher.rows[stub['ix']]
                    assert (row['doc'],row['num'])==(stub['doc'],stub['num'])
                    top.append(dict(row,**stub))
                return library,top,dict(record['trace']),epoch
            t0=time.monotonic()
            with patch.object(searcher,'search',cached):
                a=answer(r['question'],'dataset')
            counts[a['mode']]+=1
            if a['mode']=='links_only' and a['trace'].get('generator')=='Без генерации':
                with httpx.Client(timeout=40,trust_env=False) as client:
                    client.get('http://127.0.0.1:8125/health').raise_for_status()
            with db() as c:
                assert a["version"]==epoch==stamp(c) and verify(c,"dataset",a["sources"])
            append(f,dict(id=r['id'],question=r['question'],mode=a['mode'],generator=a['trace'].get('generator'),
                          summary=a['summary'],steps=a['steps'],notice=a.get("notice",""),choices=a["choices"],
                          refs=[[s['doc'],s['num']] for s in a['sources']],select_s=round(time.monotonic()-t0,3)))
            if idx%20==0 or idx==1: print(idx,len(todo),dict(counts),round(time.monotonic()-start,1),'s',flush=True)
    print('finished',dict(counts),round(time.monotonic()-start,1),flush=True)

if __name__=="__main__":
    if "--rank" in sys.argv:rank()
    if "--replay" in sys.argv:replay()
