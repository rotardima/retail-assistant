"""Small transparent smoke benchmark; the curated questions are not a held-out pilot set."""
from pathlib import Path
import time, statistics, math, json, argparse
from backend import models
from backend.answer import answer, ACT, EDI, QUANTITY, TOBACCO, MARK, UPD, REJECT, LAYOUT
from backend.retrieval import searcher
from backend.store import DATA

# Expected document(s), not guaranteed exact passage matches.
CASES=[
    ("Как оформить акт на недостачу товара при приемке по количеству?",[ACT,QUANTITY]),
    ("Какие обязательные поля у акта расхождений по количеству?",[ACT]),
    ("Сколько времени есть на подписание акта с расхождением по ЭДО?",[EDI]),
    ("Кто подписывает электронную накладную по ЭДО?",[EDI]),
    ("Водитель отказывается подписать документы в ЭДО",[EDI]),
    ("Как зарегистрировать заявку по акту расхождений от ТТ?",[ACT]),
    ("Как проверить целостность табачных блоков при приемке?",[TOBACCO]),
    ("Можно ли вскрыть блок сигарет на приемке?",[TOBACCO]),
    ("Можно ли принимать обувь без электронного УПД?",[MARK]),
    ("Что делать если табак приехал без УПД?",[MARK]),
    ("Какой статус УПД нужен до начала выгрузки?",[MARK,UPD]),
    ("Как указать причину отказа в карточке строки приемки?",[REJECT]),
    ("Как подтвердить допвыкладку в день старта акции?",[LAYOUT]),
    ("Как провести выборочную инвентаризацию на РЦ?",["7a9d6437eb892dc7"]),
    ("Кому требуется вводный инструктаж?",["6a3ae44939ec0e71"]),
    ("Как организована ночная бесконтактная приемка?",["01fc23fb74bf5a0b"]),
    ("В каком порядке перемаркировать КИЗ?",["2b69ca345a531634"]),
    ("Как разместить товары на складе РЦ?",["ca5f906edbfebbcd"]),
    ("Как правильно вернуть товар из магазинов на склад?",["03d8d176ed28550f"]),
    ("Какой срок годности допустим при отгрузке?",["b30d8b941272af40"]),
    ("Как принимают арбузы на входном контроле качества?",["4a69288a3402caad"]),
    ("Что делать если сканер не работает при приёмке по количеству?",[QUANTITY]),
    ("Как назначить транспортное средство на ворота?",["57962dfd214d1a44"]),
    ("Когда закрыть буфер документа приемки и выдать водителю ТСД?",["e9e768530887d252"])
]
# Hand-labelled section ordinals for this archive (zero based within each edition).
# Broad questions need several passages. Document retrieval alone will overestimate completeness.
SECTION_TARGETS=[
    [[3,4],[6]], [[4]], [[8]], [[7]], [[12]], [[5]],
    [[4]], [[4]], [[4]], [[4]], [[4],[4]], [[6]], [[6]],
    [[4,5,6,7]], [[0]], [[3,4,5,6]], [[3,4,5,6]], [[2,4,5]],
    [[4,5,6]], [[2,7]], [[4,5,6,7]], [[8]], [[3,4,5]], [[4,5]]
]
GENERATION=[
 ("Как провести выборочную инвентаризацию на РЦ?",["7a9d6437eb892dc7"]),
 ("Кому требуется вводный инструктаж?",["6a3ae44939ec0e71"]),
 ("Какой срок годности допустим при отгрузке?",["b30d8b941272af40"]),
 ("Как назначить транспортное средство на ворота?",["57962dfd214d1a44"]),
 ("Как принимают арбузы на входном контроле качества?",["4a69288a3402caad"]),
 ("Какая погода завтра в Казани?",[]),
 ("Как рассчитать стоимость ремонта ноутбука?",[]),
 ("Где узнать расписание самолётов?",[])
]

def stats(rows):
    elapsed=sorted(r['seconds'] for r in rows)
    return dict(n=len(rows),median_s=round(statistics.median(elapsed),3),p95_s=elapsed[math.ceil(.95*len(rows))-1])

def benchmark(generation=False):
    report={'model':models.GEN if generation else models.EMBED,'engine':models.ENGINE,'summary':{},'results':{}}
    searcher.search('приемка','director','bm25')
    if not generation:
        for method in ['bm25','dense_hybrid','reranked','hybrid']:
            if method=='reranked' and not models.RERANK:continue
            log=[]
            for (query,required),parts in zip(CASES,SECTION_TARGETS,strict=True):
                started=time.monotonic()
                _,top,trace,_=searcher.search(query,'director',method=method)
                top=top[:5]
                keys=[r['doc'] for r in top]
                rec=len(set(keys)&set(required))/len(required)
                rr=next((1/(j+1) for j,d in enumerate(keys) if d in required),0)
                expected={(k,n) for k,nums in zip(required,parts,strict=True) for n in nums}
                got={(r['doc'],r['num']) for r in top}
                log.append(dict(question=query,required=required,top=keys,recall=rec,rr=rr,trace=trace,
                                wanted=sorted(expected),found=sorted(got),section_recall=len(expected&got)/len(expected),
                                seconds=round(time.monotonic()-started,3)))
            s=stats(log)
            s.update(mean_document_recall_at_5=round(statistics.mean(r['recall'] for r in log),3),
                     mean_section_recall_at_5=round(statistics.mean(r['section_recall'] for r in log),3),
                     mrr_at_5=round(statistics.mean(r['rr'] for r in log),3),
                     dense=sum("Embedding" in r['trace']['search'] for r in log),
                     reranked=sum(r['trace']['reranked'] for r in log))
            report["summary"][method]=s
            report["results"][method]=log
            print(method,s,flush=True)
    else:
        log=[]
        for query,required in GENERATION:
            t=time.monotonic()
            ans=answer(query,'director')
            keys=[s['doc'] for s in ans["sources"]]
            correct=bool(set(required)&set(keys)) if required else ans["mode"]=="abstain"
            row=dict(question=query,required=required,sources=keys,mode=ans['mode'],trace=ans['trace'],correct_doc_or_refusal=correct,
                     seconds=round(time.monotonic()-t,3))
            log.append(row)
            print(row["mode"],row["trace"].get('generator'),row["correct_doc_or_refusal"],row["seconds"],flush=True)
        s=stats(log)
        s.update(correct_doc_or_refusal=sum(r["correct_doc_or_refusal"] for r in log),
                 with_text=sum(r['mode']=='answer' for r in log),with_links_only=sum(r['mode']=='links_only' for r in log))
        report['summary']['end_to_end']=s
        report['results']['end_to_end']=log
        print(s)
    target=DATA/('eval-'+report["model"].replace(':','-').replace('/','-')+'.json')
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report

def coverage():
    # Evaluate visible citations, independently from the raw top-5 retrieval metric.
    output=[]
    for (q,keys),targets in zip(CASES,SECTION_TARGETS,strict=True):
        begin=time.monotonic()
        r=answer(q,'director')
        follow=''
        if r['mode']=='clarify':
            follow='Обычный товар'
            r=answer(follow,'director',r['context'])
        need={(k,num) for k,nums in zip(keys,targets,strict=True) for num in nums}
        got={(s['doc'],s['num']) for s in r['sources']}
        output.append(dict(query=q,followup=follow,mode=r['mode'],generator=r["trace"].get("generator"),
                           seconds=round(time.monotonic()-begin,3),citations=sorted(got),missing=sorted(need-got),
                           coverage=len(need&got)/len(need),summary=r['summary']))
        print(len(output),r['mode'],round(output[-1]['coverage'],2),flush=True)
    summary=stats(output)
    summary.update(mean_coverage=round(statistics.mean(row['coverage'] for row in output),3),
                   full=sum(row['coverage']==1 for row in output))
    print(summary,flush=True)
    path=DATA/('coverage-'+models.GEN.replace(':','-').replace('/','-')+'.json')
    path.write_text(json.dumps(dict(summary=summary,results=output),ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--generation",action="store_true")
    parser.add_argument("--rerank",action="store_true")
    parser.add_argument("--coverage",action="store_true")
    args=parser.parse_args()
    models.RERANK=args.rerank
    if args.coverage:coverage()
    else:benchmark(args.generation)
