"""Independent cross-check on raw JSONL files, SQLite sections and cached workbook values."""
import json,re,sqlite3,sys,hashlib,zipfile
from collections import Counter
import xml.etree.ElementTree as ET
from backend.store import BASE as base, DATA

root=DATA/'quality'
folder=root/hashlib.sha256((root/'bank.jsonl').read_bytes()).hexdigest()[:12]
out=base/'outputs'

def indexed(path):
    xs=[json.loads(line) for line in path.read_bytes().splitlines()]
    result={x['id']:x for x in xs}
    assert len(result)==len(xs)
    return result

def compact(t):
    return ' '.join(t.replace('_',' ').replace('*',' ').replace('#',' ').lower().replace('ё','е').split())

def independent():
    bank=indexed(folder.parent/'bank.jsonl')
    answers=indexed(folder/'answers.jsonl')
    ranks=indexed(folder/'ranks.jsonl')
    all_cases=indexed(folder/'cases.jsonl')
    results=indexed(folder/'results.jsonl')
    assert set(answers)==set(all_cases)==set(ranks)==set(results)
    assert len(answers)==1256 and len(bank)==1244
    stats=json.loads((folder/'metrics.json').read_text(encoding='utf-8'))
    assert stats['bank_sha256']==hashlib.sha256((folder.parent/'bank.jsonl').read_bytes()).hexdigest()
    keys=set(bank)
    control=set(all_cases)-keys
    assert len(control)==12 and all(k.startswith('N') for k in control)
    with sqlite3.connect((DATA/'retail.db').resolve().as_uri()+'?mode=ro',uri=True) as db:
        docs={d[0] for d in db.execute('select doc from dataset_docs')}
        sections={(k,n):s for k,n,s in db.execute("SELECT doc,num,content FROM sections WHERE content<>''")}
    assert {q['doc'] for q in bank.values()}==docs
    assert sum(1 for k,n in sections if k in docs)==15546
    cnt=Counter()
    for k,item in all_cases.items():
        a=answers[k]
        assert a['question']==item['question']==ranks[k]['query']
        assert all(tuple(p) in sections and p[0] in docs for p in a['refs'])
        if k not in keys:continue
        row=bank[k]
        target=[row['doc'],row['num']]
        line=compact(row['evidence'])
        assert line in compact(sections[tuple(target)])
        top=[[p['doc'],p['num']] for p in ranks[k]['rank']]
        for n in [1,5,20]:
            cnt['doc'+str(n)]+=int(any(p[0]==target[0] for p in top[:n]))
            cnt['sec'+str(n)]+=int(target in top[:n])
        mode={'abstain':'abstain','answer':'answer','clarify':'clarify','links_only':'links','conflict':'conflict'}[a['mode']]
        cnt[mode]+=1
        scored=False
        visible=False
        if mode=='answer':
            cnt['answer_doc']+=int(any(r[0]==target[0] for r in a['refs']))
            cnt['answer_sec']+=int(target in a['refs'])
            for j,ref in enumerate(a['refs']):
                if ref!=target:continue
                for s in a['steps']:
                    if s['ref']!=j:continue
                    if line in compact(s['text']):visible=True
                    if visible or line in compact(s.get('excerpt','')):scored=True
        assert int(scored)==results[k]['strict'] and int(visible)==results[k]['visible']
        cnt['strict']+=int(scored)
        cnt['visible']+=int(visible)
    for k,v in cnt.items():assert v==stats['positive'][k],k
    assert stats['negative']['abstain']==sum(answers[k]['mode']=='abstain' for k in control)
    assert stats['positive']['n']==1244 and stats['negative']['n']==12
    print('Independent counters',dict(cnt))
    return stats

def audit_workbook(stats):
    file=out/'Team17_quality.xlsx'
    with zipfile.ZipFile(file) as z:
        assert z.testzip() is None
        book=ET.fromstring(z.read('xl/workbook.xml'))
        assert [x.get('name') for x in book.findall('.//{*}sheet')]==['Итоги','Вопросы']
        for n in (1,2):
            xml=ET.fromstring(z.read('xl/worksheets/sheet%d.xml'%n))
            assert not xml.findall('.//{*}c[@t="e"]')
            for tag in ('pageSetup','printOptions','pageMargins','hyperlinks','pane'):
                assert len(xml.findall('.//{*}'+tag))<=1
            if n==1:
                cell={c.get('r'):float(c.findtext('{*}v')) for c in xml.findall('.//{*}c') if c.find('{*}f') is not None and c.get('t') not in ('str','s')}
                vals=stats['positive']
                assert cell['C8']==1244 and cell['G30']==12 and cell['C12']==vals['strict'] and cell['G8']==vals['answer']
                assert abs(cell['D12']-vals['strict']/1244)<1e-8
                assert sum(cell['C'+str(i)] for i in range(30,37))==1244
                assert sum(cell['D'+str(i)] for i in range(30,37))==1244-vals['strict']
                assert sum(cell['C'+str(i)] for i in range(20,25))==1244
            else:
                pane=xml.find('.//{*}pane')
                assert pane is not None and pane.get('topLeftCell')=='C6' and pane.get('state')=='frozen'
                assert not xml.findall('.//{*}f')
                assert len([r for r in xml.findall('.//{*}row') if int(r.get('r'))>=6])==1256
                table=ET.fromstring(z.read('xl/tables/table1.xml'))
                assert table.find('{*}autoFilter').get('ref')=='B5:V1261'
        print('Workbook OK')
def pack(stats):
    review=json.loads((folder/'review.json').read_text(encoding='utf-8'))
    assert set(review)==set(stats['sample_ids'])
    print(Counter(x[0] for x in review.values()))
    dest=out/'Team17_evaluation.zip'
    with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as z:
        for name in ['cases.jsonl','answers.jsonl','ranks.jsonl','results.jsonl','metrics.json','review.json','README.md']:
            z.write(folder/name,name)
        z.write(folder.parent/'bank.jsonl','data/quality/bank.jsonl')
        z.write(base/'scripts/test-qwen4.ps1','scripts/test-qwen4.ps1')
        for script in sorted((base/'evaluation').glob('*.py')):
            z.write(script,'evaluation/'+script.name)
    with zipfile.ZipFile(dest) as z:assert z.testzip() is None
    print('Packed',dest,dest.stat().st_size)
if __name__=='__main__':
    stats=independent()
    if '--data-only' not in sys.argv:
        audit_workbook(stats)
        pack(stats)
