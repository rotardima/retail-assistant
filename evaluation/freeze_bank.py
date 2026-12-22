"""Freeze a reproducible question bank before exposing it to search."""
import re, json, random, hashlib
from collections import Counter
from evaluation.review_questions import FLAGS,FINAL,read,ROOT,SKIP,PERSON,RISK,BAD
from evaluation.make_questions import records,NUMBER,clean,LABELS,CONDITION
from backend.store import db

SKETCHY=re.compile(r'сколько дней возврат|ширина зон проходов|по сравнению|по регламенту A4|иммобилизац|«[^»]+$|течение какого времени.*како|сколько раз в три дня|в регионе (?:январ|феврал|апрел|июн|июл|август|сентябр|март|ма[ея]|ноябр|декабр|октябр)|[, ]согласно представлен|данн\w* регламент|согласно привед|^[^а-яё]{0,3}\d|какая величина времени|как происходит процесс|какие шаги|почему|для чего|^\S+\s+\S+.* (?:сотрудник|магазин|РЦ) (?:обязан|должен) .+при этом',re.I)
def norm(s):return re.sub(r'\W+',' ',s.casefold().replace('ё','е')).strip()
def ref_ok(row):
    q=row["question"]
    if re.search(r'сколько времени [А-Яа-яЁё ]+долж[а-я]+ ',q,re.I):
        q=re.sub('^Сколько времени ','В течение какого времени ',q)
        row["question"]=q
    if row['anchor'] and '%' in row['anchor'] and not re.search(r'процент|дол[яюи]|уровень|норм|отклонен|порог|величин|показател|вероятност|часть|коэффициент|допуск',q,re.I):return False
    if row['anchor'] and row['kind']==LABELS[0] and not '%' in row['anchor'] and not re.search(r'срок|время|времени|час|дн[ея]|день|минут|быстро|период|долго|сумм|рубл|через|когда|продолжительност|величина задержки|как часто|как скоро|длительност|как (?:рано|поздно)|недель|суток|длится|как долго',q,re.I):return False
    if row['kind']==LABELS[1] and not q.startswith('Кто '):return False
    return not SKETCHY.search(q) and not RISK.search(q+row['evidence']) and q.count('"')%2==0 and q.count('(')==q.count(')') and q.count('«')==q.count('»')

def alternatives(c,seed):
    opts=[]
    rng=random.Random(seed['doc'])
    for s in c.execute("SELECT num,heading,content FROM sections WHERE doc=? AND content<>'' ORDER BY num",(seed["doc"],)).fetchall():
        h=s["heading"]
        for line in s['content'].splitlines():
            t=clean(line)
            if not 50<=len(t)<=234 or SKIP.search(t) or RISK.search(t) or PERSON.search(t) or t.endswith((':',';','—',',')) or '---' in t or '___' in t:continue
            key,q,kind='','',''
            if '|' in t:
                f=[v.strip() for v in t.strip('|').split('|')]
                if len(f)!=2 or not (4<=len(f[0])<64 and len(f[1])>=36) or not re.search('рол|ответствен',h,re.I):continue
                key=f[0]
                duty=f[1].rstrip('.')
                if key.casefold() in duty.casefold():continue
                q=rng.choice(['Чья это обязанность','Кому поручена эта работа','Кто отвечает за выполнение этой задачи'])+' — «'+duty+'»?'
                kind=1
            elif (m:=re.match(r'^(?:[\w\s-]{2,32}: )?((?:Если|В случае|При (?:отсутствии|повреждении|выявлении|нарушении|обнаружении|задержке)) [^,;:]{23,136}), (.{35,})$',t,re.I)) and not re.search(' (?:что|которые|для того|включая|когда|при которых|содержащ|за исключением|например|такие|как|т.е.) ',m[2].lower()) and not re.search(r'(?:^то |^котор|^где |^включая |^но |^например |^а также )',m[2],re.I):
                lead=m[1][0].lower()+m[1][1:]
                if lead.count('(')!=lead.count(')') or lead.count('«')!=lead.count('»'):continue
                q='Что предусмотрено, '+lead+'?'
                kind=2
            elif len(ms:=list(NUMBER.finditer(t)))==1 and '…' not in t and not re.search(r'от \d+ (?:до|–)|\d\s*[-–—]\s*\d|(?:например|образец|дата:|версия:|телефон|E-mail)',t,re.I):
                m=ms[0]
                key=m[0]
                if not 0<float(re.match(r"[\d,.]+",key)[0].replace(',','.'))<100001:continue
                if '%' in key:unit="процент"
                elif 'руб' in key:unit="размер суммы"
                else:unit="срок"
                clause=(t[:m.start()]+'[…]' +t[m.end():]).strip().rstrip('.')
                q=f'Какой {unit} указан в этом требовании — «{clause}»?'
                kind=0
            if q:
                priority={2:0,1:1,0:2}[kind]
                opts.append((priority+rng.random(),dict(seed,question=q,num=s['num'],heading=h,kind=LABELS[kind],evidence=t,anchor=key,style='Условие' if kind==2 else 'Обязанность' if kind==1 else 'Пропуск')))
    return [r for score,r in sorted(opts,key=lambda x:x[0])]

EDITS={
 47:(1,10,1,'Кому нужно сообщить, если во время работы обнаружилась неисправность компактора?'),
 71:(1,2,1,'Кто в жёлтом шаблоне происшествия принимает заявку, определяет её приоритет и следит за SLA?'),
 290:(0,5,1,'На ком лежит ответственность за организацию условий труда при работах на высоте по ИОТ-013-2025?'),
 611:(1,2,1,'Кто назначает ответственного руководителя работ на высоте по ИОТ-013-2023 и каким документом?'),
 626:(0,4,3,'Как соотносятся внутренняя инструкция компании по охране труда для логистических операций и законодательные акты?'),
 826:(0,6,1,'Кто в подразделении отвечает за соблюдение требований охраны труда при эксплуатации ЭТС?'),
 878:(1,6,0,'Какой минимальный возраст установлен для сотрудников кросс-докинга в ИОТ-030-2025?'),
 1060:(1,4,1,'Кто назначает регулировщика при маневрировании грузового автомобиля на складе или РЦ?'),
 1183:(0,6,2,'Может ли сотрудник приступить к работе с прессом, если не прошёл инструктаж по ИОТ-010-2024?'),
 1192:(5,2,0,'Как часто специалист по охране труда проверяет соблюдение инструкции ИОТ-046-2023 для оператора пресса?'),
 1221:(1,5,2,'В каких случаях требования к личной гигиене сотрудников РЦ не распространяются на административный персонал?'),
}
def build():
    raw={x['id']:x for x in read()}
    grade={x['id']:x['grade'] for x in read(FLAGS)}
    seen=set()
    out=[]
    custom=ROOT/"edits.json"
    edits=json.loads(custom.read_text(encoding="utf-8")) if custom.exists() else {}
    with db() as c:
        for seed in records():
            i=seed["id"]
            r=raw.get(i)
            if int(i[1:]) in EDITS:
                num,j,kind,q=EDITS[int(i[1:])]
                s=c.execute("SELECT heading,content FROM sections WHERE doc=? AND num=?",(seed['doc'],num)).fetchone()
                r=dict(seed,num=num,heading=s['heading'],evidence=clean(s['content'].splitlines()[j]),
                       kind=LABELS[kind],question=q,anchor='',style='Редакторский')
            elif i in edits:
                r=dict(seed,**edits[i],style="Редакторский")
            elif r and grade.get(i)==1 and ref_ok(r):
                r=dict(r,style="Перефразировка")
            else:r=None
            if r is None or norm(r['question']) in seen:
                r=next((x for x in alternatives(c,seed) if norm(x["question"]) not in seen),None)
            if not r:
                print("Missing",i,seed["doc"],seed['title'][:72])
                continue
            if i=='R0562':r["question"]="За сколько часов до отгрузки менеджер по закупкам должен предоставить прогнозы поставок?"
            r["question"]=r["question"].replace("Что предусмотрено, в случае","Что предусмотрено в случае").replace("Что предусмотрено, при ","Что предусмотрено при ")
            assert norm(r['question']) not in seen and r['question'].endswith('?')
            seen.add(norm(r['question']))
            b=c.execute("SELECT content FROM sections WHERE doc=? AND num=?",(r['doc'],r['num'])).fetchone()[0]
            assert r["evidence"] in [clean(l) for l in b.splitlines()],i
            assert not r['anchor'] or r['anchor'] in r['evidence'],i
            out.append(r)
    print(len(out),Counter(r['style'] for r in out),Counter(r['kind'] for r in out))
    encoded="".join(json.dumps(r,ensure_ascii=False)+"\n" for r in out).encode()
    FINAL.write_bytes(encoded)
    print('sha256',hashlib.sha256(encoded).hexdigest())
if __name__=="__main__":build()
