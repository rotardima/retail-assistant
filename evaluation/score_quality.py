"""Score the fixed retail benchmark with and without expanding the inline excerpt."""
from collections import Counter, defaultdict
import json, hashlib, re, sys, zipfile
from backend.store import db, available, DATA
from backend.ingest import plain
from evaluation.evaluate_archive import RUN, RANKS, ANSWERS, cases, read, FINAL, DIGEST
from evaluation.make_questions import clean
from backend.answer import relevant,evidence_terms
from backend.retrieval import tokens
from backend.models import packed

METRICS=('doc1','doc5','doc20','sec1','sec5','sec20','answer','answer_doc','answer_sec','visible','strict','any_quote','abstain','links','clarify','conflict')
MODES={'answer':'Ответ','abstain':'Отказ','clarify':'Уточнение','links_only':'Только ссылки','conflict':'Конфликт версий'}
def norm(s):
    return plain(s).casefold().replace('ё','е')
def jl(data):
    return ''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in data)
def snap(file,partial):
    if not file.exists() and partial:return {}
    raw=file.read_bytes()
    if partial:raw=raw[:raw.rfind(b'\n')+1]
    records=[json.loads(line) for line in raw.splitlines() if line.strip()]
    idx={r['id']:r for r in records}
    assert len(records)==len(idx)
    return idx
def histogram(rows):
    return dict(n=len(rows),outcomes=dict(Counter(r['verdict'] for r in rows)),
                **{k:sum(r[k] for r in rows) for k in METRICS})
def split(rows,k):
    return {v:histogram([r for r in rows if r[k]==v]) for v in sorted(set(r[k] for r in rows))}
def sample_ids(bank,n=40):
    eligible=(r['id'] for r in bank if r['style']=='Перефразировка')
    return sorted(sorted(eligible,key=lambda k:hashlib.sha256(('Team17-v1:'+k).encode()).digest())[:n])

def selection_stage(row,rank,sec,library,term_cache):
    """Reconstruct the first 5 eligible inputs of answer.py from the saved search, never re-grade with a model."""
    if not row['doc']:return 'Вне базы'
    if row['generator']=='Правила процедуры':return 'Готовая процедура'
    question=row['question']
    words=evidence_terms(question)
    codes=set(re.findall(r"\b[a-z]{2,12}\b",question.lower()))
    target=(row['doc'],row['num'])
    choices=[]
    relevant_docs=set()
    for r in rank['rank']:
        key=r['doc'],r['num']
        head,body=sec[key]
        title=library[key[0]]['title']
        if key not in term_cache:
            term_cache[key]=set(tokens(title+' '+head+' '+body))
        item=dict(r,title=title,heading=head,content=body,tf=term_cache[key])
        if not codes.issubset(item['tf']):continue
        fits=relevant(words,item)
        if fits and not r.get('workflow'):relevant_docs.add(key[0])
        choices.append((key,item,fits))
    eligible=[(k,v) for k,v,f in choices if f or (v.get('workflow') and k[0] in relevant_docs)]
    shortlist=dict(eligible[:5])
    if row['generator']=='Qwen4-35B-A3B':
        assert shortlist
        if row['answer'] and not row['preview'].startswith('Порядок действий'):
            assert not row['sources'] or row['sources'][0]['doc'] in [s[0] for s in shortlist]
    if not row['sec20']:return 'Раздел вне первых 20'
    if target not in dict(eligible):return 'Раздел исключён фильтром'
    if target not in shortlist:return 'Раздел за пределами 5 кандидатов'
    if row['generator']!='Qwen4-35B-A3B':return 'Выбор модели недоступен'
    if norm(row['evidence']) not in norm(packed(shortlist[target])[:1000]):return 'Цитата обрезана'
    return 'Модель получила цитату'
def excerpt(a,q,matched):
    if not a['steps']:return a['summary']
    if matched is not None:
        step=a['steps'][matched]
        body=plain(step['text']+' '+step.get('excerpt',''))
        pos=norm(body).find(norm(q['evidence']))
        assert pos>=0
        # The line is copied from the answer, not the reference.
        return body[pos:pos+len(q['evidence'])]
    body=plain(' '.join(s['text']+' '+s.get('excerpt','') for s in a['steps']))
    return body if len(body)<=280 else body[:277].rsplit(' ',1)[0]+'…'

def compute(partial=False):
    bank=cases()
    assert len({q['question'] for q in bank})==len({q['id'] for q in bank})==1256
    answers=snap(ANSWERS,partial)
    ranks=snap(RANKS,partial)
    assert answers.keys()<=ranks.keys()<={q['id'] for q in bank}
    if not partial:assert len(answers)==len(ranks)==1256
    with db() as c:
        library=available(c,'dataset')
        sec={(s['doc'],s['num']):(s['heading'],s['content']) for s in c.execute("SELECT doc,num,heading,content FROM sections WHERE content<>''") if s['doc'] in library}
    assert set(library)=={q['doc'] for q in bank if q['doc']} and len(sec)==15546
    needles={norm(q['evidence']) for q in bank if q['doc']}
    locations=defaultdict(set)
    for (d,num),(_,body) in sec.items():
        for line in body.splitlines():
            val=norm(clean(line))
            if val in needles:locations[val].add(d)
    checked=sample_ids(bank)
    rows=[]
    term_cache={}
    for q in bank:
        key=q['id']
        pos=bool(q['doc'])
        target=(q['doc'],q['num'])
        if pos:
            head,body=sec[target]
            assert head==q['heading'] and q['evidence'] in {clean(line) for line in body.splitlines()},key
            expect=norm(q['evidence'])
            assert q['doc'] in locations[expect]
            q['filename']=library[q['doc']]['filename']
        if key not in answers:continue
        a,rank=answers[key],ranks[key]
        assert a['question']==rank['query']==q['question']
        assert rank['epoch'].split(':')[1:]==a['epoch'].split(':')[1:]
        t=rank['trace']
        assert (t['allowed'],t['sections'],t['reranked'])==(1244,15546,True) and 'Embedding' in t['search']
        ranked=[(p['doc'],p['num']) for p in rank['rank']]
        assert len(set(ranked))==len(ranked)==20 and all(p in sec for p in ranked)
        refs=list(map(tuple,a['refs']))
        assert all(p in sec for p in refs)
        produced=a['mode']=='answer'
        if produced:assert refs and a['steps']
        direct,inline,alternate=[],[],[]
        for ix,s in enumerate(a['steps']):
            assert 0<=s['ref']<len(refs)
            link=refs[s['ref']]
            if not (pos and produced):continue
            vis=expect in norm(s['text'])
            expanded=expect in norm(s.get('excerpt',''))
            if vis or expanded:
                if link==target:
                    (direct if vis else inline).append(ix)
                elif expect in norm(sec[link][1]):alternate.append(ix)
        visible=bool(direct)
        strict=bool(direct or inline)
        any_quote=bool(strict or alternate)
        best=(direct+inline+alternate+[None])[0]
        if pos:
            if not produced:verdict=MODES[a['mode']]
            elif visible:verdict='Цитата видна'
            elif strict:verdict='Цитата при раскрытии'
            elif alternate:verdict='Та же цитата в другом месте'
            elif target in refs:verdict='Раздел без цитаты'
            elif any(d==q['doc'] for d,_ in refs):verdict='Другой раздел'
            else:verdict='Другой документ'
        else:
            verdict='Ожидаемый отказ' if a['mode']=='abstain' else 'Нужна проверка'
        docrank=next((i for i,(d,n) in enumerate(ranked,1) if d==q['doc']),None)
        secrank=ranked.index(target)+1 if target in ranked else None
        row=dict(q,verdict=verdict,mode=MODES[a['mode']],generator=a['generator'],doc_rank=docrank,sec_rank=secrank,
                 preview=excerpt(a,q,best),preview_ref=a['steps'][best]['ref'] if best is not None else (0 if refs else None),
                 sources=[dict(doc=d,num=n,title=library[d]['title'],heading=sec[d,n][0],filename=library[d]['filename']) for d,n in refs],
                 answer=int(produced), answer_doc=int(produced and any(d==q['doc'] for d,n in refs)),
                 answer_sec=int(produced and target in refs),visible=int(visible),strict=int(strict),any_quote=int(any_quote),
                 quote_docs=len(locations[expect]) if pos else None,
                 abstain=int(a['mode']=='abstain'),links=int(a['mode']=='links_only'),clarify=int(a['mode']=='clarify'),conflict=int(a['mode']=='conflict'),
                 retries=a['retries'],notice=a['notice'],sample=key in checked,search_epoch=rank['epoch'])
        for k,rk in [('doc',docrank),('sec',secrank)]:
            for n in (1,5,20):row[k+str(n)]=int(bool(rk and rk<=n))
        assert not strict or row['answer_sec']
        row['stage']=selection_stage(row,rank,sec,library,term_cache)
        rows.append(row)
    positive=[x for x in rows if x['doc']]
    negative=[x for x in rows if not x['doc']]
    report=dict(bank_sha256=hashlib.sha256(FINAL.read_bytes()).hexdigest(),
                positive=histogram(positive),negative=histogram(negative),
                by_style=split(positive,'style'),by_kind=split(positive,'kind'),by_topic=split(positive,'topic'),by_stage=split(positive,'stage'),
                by_search_epoch=split(positive,'search_epoch'),
                sample=histogram([x for x in positive if x['sample']]),
                without_cloze=histogram([x for x in positive if x['style']!='Пропуск']),
                duplicate_quote=histogram([x for x in positive if x['quote_docs']>1]),
                matched_top5=histogram([x for x in positive if x['sec5']]),
                without_top5=histogram([x for x in positive if not x['sec5']]),
                generators=dict(Counter(x["generator"] for x in rows)),
                retries=sum(x['retries'] for x in rows),sample_ids=checked)
    folder=RUN/'preview' if partial else RUN
    folder.mkdir(exist_ok=True)
    (folder/'cases.jsonl').write_text(jl(bank),encoding='utf-8')
    (folder/'metrics.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    (folder/'results.jsonl').write_text(jl(rows),encoding='utf-8')
    print(len(ranks),'ranks',len(rows),'results',report['positive'],report['negative'])
    print('By style',[(k,v['n'],v['sec5'],v['strict']) for k,v in report['by_style'].items()])
    print('Generators',report['generators'],'retries',report['retries'])
    return report

if __name__=='__main__':compute('--partial' in sys.argv)
