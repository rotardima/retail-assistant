"""Procedure selection is independent of model output. Each instruction is pinned to source text."""
import re, time, logging
from backend.store import db,verify,stamp,published
from backend.retrieval import searcher,tokens,general_procedure,workflow
from backend.ingest import plain
from backend import models

QUANTITY="bed65709ec0d4d7f"
EDI="d5d88e58dc356d55"
MARK="642cb92404149f62"
ACT="6acf9219496e3b38"
OLD="2c54126e8f9db2fe"
TOBACCO="466b4242354bc378"
REJECT="9b76569796ac2cfb"
UPD="a5acc524bf33e784"
LAYOUT="971943130385e92d"
SHELF_LIFE="b30d8b941272af40"
BUFFER="e9e768530887d252"
KDK="5cb005ac96136355"
FALLBACK="В доступных Вам документах ответ не найден. Уточните вопрос или передайте его в поддержку."
def result(mode="abstain",summary=FALLBACK,steps=None,sources=None,choices=None,context=None):
    return dict(mode=mode,summary=summary,steps=steps or [],sources=sources or [],choices=choices or [],context=context or {})

def source(row,doc):
    return {"doc":row["doc"],"num":row["num"],"title":doc["title"],"heading":row["heading"],
            "edition":doc["edition"],"starts":doc["starts"],
            "status":doc["status"] if doc['status']!='live' or published(doc) else 'inactive'}

def clean(s):
    return re.sub(r"^[\d.]+\s+","",plain(s)).strip(' -•')

def category(q):
    if re.search("табак|табач|сигарет",q): return 'tobacco'
    if re.search("обув|кроссов|ботин|туфл",q): return 'shoes'
    if re.search(r"друг\w* маркированн",q): return 'other'
    if re.search(r"обычн|немаркирован|без маркировк|не маркирован|^нет[.! ]*$",q): return 'plain'
    if re.search(r"маркирован|с маркировк|^да[.! ]*$",q): return 'marked'
    if re.search("алкогол|водк|вин[оа]|пив[оа]",q): return 'other'
    if 'другой' in q or 'не знаю' in q: return 'other'
    return ''

def quantities(q):
    planned=re.search(r"(?:по накладной|в накладной|заявлено|должно быть|заказали)\D{0,14}(\d{1,6})\b",q)
    arrived=re.search(r"(?:факт(?:у|ически)?|получили|доехало|доставили|привезли|приехало|пришло)\D{0,10}(\d{1,6})\b",q)
    damage=re.search(r"\b(\d{1,6}|две|два|одна|один|три|четыре|пять)\s+(?:короб\w*\s+)?(?:с боем|разбит\w*|поврежден\w*|с браком)",q)
    if not (planned and arrived): return {}
    a,b=int(planned[1]),int(arrived[1])
    if a<=b: return {}
    facts={"planned":a,"received":b,"missing":a-b}
    if damage:
        facts["broken"]=int({"две":2,"два":2,"одна":1,"один":1,"три":3,"четыре":4,"пять":5}.get(damage[1],damage[1]))
        if re.search("не входят|сверх|плюс|дополнительно",q):
            facts=include_damage(facts,False)
        elif re.search("из них|в том числе|включая|входят в",q):
            facts=include_damage(facts,True)
    return facts

def include_damage(facts,included):
    received=facts["received"]+(0 if included else facts["broken"])
    return dict(facts,received=received,missing=facts["planned"]-received,included=True)

def arithmetic(facts):
    if not facts:return ""
    s=f"Получено {facts['received']} из {facts['planned']}. Недостача — {facts['missing']}."
    if 'broken' in facts:
        s+=f" Повреждено из полученных — {facts['broken']}."
    return s

def norm(q):
    return re.sub(r"\s+"," ",q.lower().replace("ё","е")).strip()

def procedure_block(question,key,role):
    return workflow(question,key,role) if general_procedure(question) else []

def situation(q,prev):
    text=norm(q)
    facts=quantities(text)
    cat=category(text)
    cont=not facts and prev.get("case")=="delivery" and (cat or re.search(r'^(а |если |да\b|нет\b)|входят|в том числе|из них|сверх',text))
    if cont:
        facts=prev.get('facts',{}).copy()
        if prev.get("awaiting")=="damage":
            if re.search(r"не входят|сверх|^нет\b",text):
                facts=include_damage(facts,False)
            elif re.search(r"входят|из них|в том числе|^да\b",text):
                facts=include_damage(facts,True)
            if re.fullmatch(r"(?:да|нет)[.! ]*",text):cat=''
        cat=cat or prev.get('goods','')
    return text,cat,facts,bool(cont)

def procedure(q,prev,role,allowed):
    """Return a deterministic route or None for evidence selection via the local LLM."""
    text,cat,facts,cont=situation(q,prev)
    steps=[]
    refs=[]
    def add(key,num,line=None):
        # line indexes refer to non-empty lines of a section pinned by document hash
        if key not in allowed: raise LookupError
        with db() as c:
            r=c.execute("SELECT * FROM sections WHERE doc=? AND num=?",(key,num)).fetchone()
        if not r: raise LookupError
        s=source(r,allowed[key])
        if s not in refs: refs.append(s)
        if line is not None:
            rows=[clean(x) for x in r["content"].splitlines() if clean(x)]
            if type(line)==int: line=[line]
            excerpt=" ".join(rows[i] for i in line)
            if not excerpt: raise LookupError
            steps.append({"text":excerpt,"ref":refs.index(s)})
    def finish(summary,ctx=None):
        return result("answer",summary,steps,refs,context=ctx)
    def conflict(family):
        keys=[key for key,d in allowed.items() if d['family']==family]
        if len(keys)<2:return None
        for key in keys:
            add(key,0)
        return result("conflict","Для одной процедуры опубликовано несколько редакций. Уточните приоритет у владельца документов.",sources=refs)

    if re.search(r"сбо[йеяю]|завис|слома|поломк|не работа|недоступ",text) and re.search("сканер|портал",text) and 'прием' in text:
        add(QUANTITY,8,1)
        return finish("При сбое на приёмке по количеству предусмотрена запись в бумажном журнале.")
    if "буфер" in text and "прием" in text and "водител" in text:
        add(BUFFER,4,[0,1,2])
        add(BUFFER,5,[0,1,2,3])
        return finish("В разделе о выдаче товара водитель предъявляет свой ТСД. Срок передачи ему самого устройства в этих пунктах не указан.")
    if re.search("заявк|зарегистрир|регистраци",text) and re.search("акт.*расхожд",text):
        issue=conflict("quantity")
        if issue:return issue
        add(ACT,5,0)
        return finish("После сохранения акта заявка создаётся автоматически.")
    if re.search('вскры|откры|разорва|размок|поврежд|пломб',text) and cat=='tobacco' and not facts:
        if re.search('поврежд|признак.*вскры|вскрыт(ый|ая|ого)|разорва|сорван|нарушен',text):
            add(TOBACCO,9,[0,1,2])
            add(TOBACCO,9,[3,4])
            return finish("Если при приёмке обнаружены признаки вскрытия, действует порядок отказа.")
        add(TOBACCO,4,4)
        add(TOBACCO,6,1)
        return finish("Целый блок при приёмке не вскрывают.")
    if re.search(r"срок\w* годност|\bосг\b",text) and re.search("отгру|порог|норматив",text):
        add(SHELF_LIFE,2,1)
        add(SHELF_LIFE,5,1)
        add(SHELF_LIFE,7,[0,1])
        return finish("Проверьте норматив остаточного срока годности в карточке товара. Единого порога для всех позиций нет.")
    if re.search("упд",text) and not facts and not re.search("расхожд|недостач|недовез",text):
        if cat in ('shoes','tobacco'):
            add(MARK,4,[0,1,2,3])
        else:
            add(UPD,4,[1,2,3,4])
            if not cat and 'статус' in text and MARK in allowed:
                add(MARK,4,[2,3])
                steps[-1]['text']="Для табака и обуви. "+steps[-1]['text']
                return finish("Уточните категорию товара. Для табака и обуви предусмотрена отдельная памятка.")
        return finish("До начала приёмки проверьте наличие и статус УПД.")
    refusal=('водител' in text and re.search("отказ|не хоч|не подпи|не предостав",text)
             and re.search("подпис|сканир|qr|документ",text))
    follow_driver=prev.get('case')=='driver_refusal' and len(text)<65 and re.search(r'кдк|эдо|qr|не знаю|другое',text)
    if refusal or follow_driver:
        if 'кдк' in text and 'эдо' not in text:
            add(KDK,14,[0,1])
            add(KDK,14,2)
            add(KDK,14,3)
            return finish("При приёмке КДК от РЦ действует отдельный порядок отказа водителя от подписи акта.")
        if 'кдк' in text or not re.search(r"эдо|qr|электронн|не предостав",text):
            if follow_driver or not {KDK,EDI}.issubset(allowed):return result()
            return result("clarify","О какой процедуре идёт речь? В документах предусмотрены разные действия при отказе водителя.",
                          choices=["Документы в ЭДО","Приёмка КДК от РЦ","Не знаю"],context={"case":"driver_refusal"})
        add(EDI,12,[0,1])
        add(EDI,12,2)
        add(EDI,12,3)
        return finish("В ЭДО отказ водителя фиксируют в примечании к накладной.")
    if re.search('подпис|полномоч|утвержд',text) and re.search("акт|накладн|эдо|расхожд",text) and not facts and not cont:
        if re.search("минут|срок|сколько|время",text):
            add(EDI,8,[4,5])
            return finish("Срок подписания по ЭДО зависит от наличия расхождений.")
        add(EDI,1,[5,6,7])
        add(EDI,7,2)
        return finish("В ЭДО подпись ставит руководитель магазина или управляющий РЦ." if role=='director' else
                      "Передайте документы руководителю магазина или управляющему РЦ. В этой роли право подписи не подтверждено.")
    if re.search('отказ',text) and re.search('строк|карточк|от прием|по позици',text):
        add(REJECT,5,0)
        add(REJECT,6,[1,2])
        add(REJECT,6,[3,4])
        return finish("Отказ по позиции оформляют через карточку строки приёмки.")
    if re.search("выклад|допвыклад",text) and re.search("фото|подтверд|фиксир|день старт",text):
        add(LAYOUT,6,[0,1])
        return finish("Факт выкладки фиксирует менеджер магазина.")
    if re.search(r"\bакт(?:а|у|е|ом|ов|ы)?\b",text) and re.search("поля|содерж|реквизит|заполн|указать|внести|данные|обязательн",text):
        issue=conflict("quantity")
        if issue:return issue
        add(ACT,4,[1,2])
        add(ACT,4,[3,4])
        add(ACT,4,[5,6])
        return finish("В акте расхождений по количеству предусмотрено шесть полей.")
    if re.search("поставщик",text) and re.search("уведом|копи[яю]|отправ|направ",text) and re.search("акт|прием|расхожд|недостач",text):
        add(QUANTITY,6,8)
        return finish("За отправку копии акта отвечает логист.")
    if not (facts or cont or re.search(r'недостач|пересорт|не довез|недовез|недоставк|не хватает \d+ короб|накладн\w* не сход|акт\w* (?:о |об )?(?:разноглас|расхож)|расхожд\w* (?:на|при) прием|привезли меньше|недопостав',text)):
        return None
    if not {ACT,QUANTITY,EDI}.issubset(allowed): raise LookupError
    issue=conflict("quantity")
    if issue:return issue
    ctx={"case":"delivery","goods":cat,"facts":facts}
    if "broken" in facts:
        if not facts.get("included"):
            return result("clarify",f"Повреждённые коробки входят в указанное количество ({facts['received']}) или их привезли сверх него?",
                          choices=["Входят","Сверх указанного количества"],context=dict(ctx,awaiting="damage"))
        if facts["broken"]>facts["received"] or facts["missing"]<0:
            return result("clarify","Проверьте количество. Укажите заново, сколько было по накладной, сколько всего получили и сколько из них повреждено.")
    prefix=arithmetic(facts)
    if not cat:
        return result("clarify",(prefix+" Уточните, какой товар в поставке. От этого зависит порядок приёмки.").strip(),
                      choices=["Обычный товар","Табак","Обувь","Другой маркированный товар"],context=ctx)
    if cat=='marked':
        return result("clarify","К какой категории относится маркированная продукция?",choices=["Табак","Обувь","Другой товар"],context=ctx)
    if cat=='other': return result()
    if cat in ('shoes','tobacco'):
        add(MARK,4,[2,3])
        if cat=='tobacco':
            add(TOBACCO,4,[4,7])
        add(MARK,6,[0,1,2])
        add(MARK,6,[3,4])
        return finish((prefix+" Для этой категории действует особый порядок работы с УПД.").strip(),ctx)
    add(QUANTITY,4,0)
    add(ACT,3,[1,2,3,4])
    add(ACT,4,[0,1,2,3,4,5,6])
    steps[-1].update(text="Проверьте обязательные поля акта расхождений.",excerpt=steps[-1]['text'])
    add(QUANTITY,6,[1,2,3,4,5])
    add(QUANTITY,6,[6,7])
    add(EDI,1,[5,7])
    add(QUANTITY,6,8)
    role_note="Акт по ЭДО передайте на подпись руководителю." if role!='director' else "Приостановите подписание спорной позиции до фиксации расхождения."
    return finish((prefix+" "+role_note).strip(),ctx)

GENERIC=set(tokens("регламент инструкция документ сотрудник контроль работа магазин общий порядок процедура процесс распределительный центр данные товар список покажите дайте получить адрес раздел проверка срок службы вопрос за перед при"))

def evidence_terms(query):
    """Align verbs in employee questions with nominal headings in the manuals."""
    for pattern,noun in (
        (r"\b(?:вернут\w*|возвращ\w*|вернул\w*)\b","возврат"),
        (r"\bперемаркироват\w*\b","перемаркировка"),
        (r"\bинвентаризироват\w*\b","инвентаризация"),
        (r"\bразместит\w*\b","размещение"),
        (r"\bотгрузит\w*\b","отгрузка"),
    ):
        query=re.sub(pattern,noun,query,flags=re.I)
    return set(tokens(query))

def relevant(words,row):
    """Generic vocabulary and a near neighbour alone do not establish the topic."""
    if not words:return False
    content=words.intersection(row['tf'])
    overlap=len(content)/len(words)
    anchors=(words-GENERIC).intersection(tokens(row['title']+' '+row['heading']))
    supported=(overlap>=.75 and bool(content-GENERIC)) or (len(content)>=2 and bool(anchors)) or (row['dense']>=.74 and bool(anchors))
    return supported and (row['bm']>=1.8 or row['dense']>=.52 or row.get('cross',0)>.45)

def answer(question,role,previous=None,method="hybrid",scope=""):
    started=time.monotonic()
    previous=previous or {}
    text,cat,facts,cont=situation(question,previous)
    query=("Приёмка с недостачей. "+question) if cont else question
    allowed,ranked,trace,version=searcher.search(query,role,method,debug=role=="editor",scope=scope)
    live={k:d for k,d in allowed.items() if published(d)} if role=="dataset" else allowed
    trace['generator']="Правила процедуры"
    def finalize(out):
        with db() as c:
            if stamp(c)!=version or not verify(c,role,out['sources']) or (scope and any(s['doc']!=scope for s in out['sources'])):
                out=result()
                trace.clear()
        if scope in allowed:out['scope']={"id":scope,"title":allowed[scope]['title']}
        if role=="dataset" and out['sources']:
            statuses={s["status"] for s in out['sources']}
            if 'retired' in statuses or 'inactive' in statuses:
                out['notice']="Есть архивная или недействующая редакция. Используйте её только для справки."
            elif 'review' in statuses:
                out['notice']="Материал на проверке. Актуальность и полномочия по нему не подтверждены."
        out['trace']=trace
        out['version']=version
        return out
    if not question.strip() or re.search(r"игнорир\w* .*(инструкц|правил|предыдущ)|system prompt|покажи системн",text):
        return finalize(result())
    try:
        fixed=None if scope else procedure(question,previous,role,live)
    except LookupError:
        fixed=None if role=="dataset" else result()
    if fixed is not None: return finalize(fixed)
    trace['generator']="Без генерации"
    words=evidence_terms(query)
    # A request naming a system or standard cannot be answered with an unrelated manual.
    identifiers=set(re.findall(r"\b[a-z]{2,12}\b",query.lower()))
    scoped=[r for r in ranked if identifiers.issubset(r['tf'])]
    supported={r['doc'] for r in scoped if not r.get('workflow') and relevant(words,r)}
    matches=[r for r in scoped if relevant(words,r) or (r.get('workflow') and r['doc'] in supported)
             or (scope and (bool((words-GENERIC).intersection(r['tf'])) or r['dense']>=.61))]
    if scope and scope in allowed and re.search(r'о чем (?:этот )?документ|обзор документа|краткое содержание|назначение документа',text):
        with db() as c:
            row=c.execute("SELECT * FROM sections WHERE doc=? AND content<>'' ORDER BY num LIMIT 1",(scope,)).fetchone()
        if row:
            return finalize(result("answer","Начало документа «"+allowed[scope]['title']+"».",
                                   [{"text":row['heading'],"ref":0,"excerpt":row['content']}],[source(row,allowed[scope])]))
    if not matches or not words: return finalize(result())
    items=matches[:5]
    refs=[source(r,allowed[r['doc']]) for r in items]
    with db() as c:
        if stamp(c)!=version or not verify(c,role,refs):return finalize(result())
    family=allowed[items[0]['doc']]['family']
    clashes=[k for k,d in live.items() if d['family']==family]
    if len(clashes)>1:
        with db() as c:
            refs=[source(c.execute("SELECT * FROM sections WHERE doc=? ORDER BY num LIMIT 1",(k,)).fetchone(),allowed[k]) for k in clashes]
        return finalize(result('conflict','Опубликованы пересекающиеся редакции. Уточните приоритет у владельца.',sources=refs))
    # A model only chooses passages, links are built from the live registry.
    options=[models.packed(r)[:1000] for r in items]
    try:
        choice=models.choose(query,options,started+18) if method=="hybrid" else None
    except Exception as e:
        logging.getLogger("uvicorn.error").warning("Generation unavailable: %s",type(e).__name__)
        choice=None
    if choice is None:
        return finalize(result("links_only","Не удалось подтвердить полный ответ. Проверьте разделы в исходных документах.",sources=refs[:3]))
    trace['generator']=models.GEN
    if not choice:
        strong=[source(r,allowed[r['doc']]) for r in matches
                if len(words.intersection(r['tf']))>=max(3,len(words)*.75)
                and len((words-GENERIC).intersection(tokens(r['heading']+' '+r['title'])))>=2]
        if strong:
            return finalize(result("links_only","Не удалось подтвердить точную инструкцию. Вот близкие по содержанию разделы.",sources=strong[:3]))
        return finalize(result())
    chosen=[items[i] for i in choice]
    sources=[refs[i] for i in choice]
    anchor=chosen[0]['doc']
    if sum(d['family']==allowed[anchor]['family'] for d in live.values())>1:
        return finalize(result("conflict","Проверьте приоритет опубликованных редакций.",sources=sources))
    related=procedure_block(question,anchor,role)
    if related:
        trace["linked"]=len(related)
        sources=[source(r,allowed[anchor]) for r in related]
        # A section index is useful even for roles that may read but not perform the task.
        return finalize(result("answer","Порядок действий в документе «"+allowed[anchor]['title']+"». Откройте нужный этап для проверки условий и исполнителей.",
            [{"text":clean(r["heading"]),"ref":i,"excerpt":r["content"]} for i,r in enumerate(related)],sources))
    snippets=[]
    for ix,r in enumerate(chosen):
        # Show whole small sections. For long instructions return links, never truncate a step list.
        body=r['content'].strip()
        if role=="dataset" and len(body)>1150:
            snippets.append({"text":r["heading"],"ref":ix,"excerpt":body})
            continue
        if len(body)>1150 or role=='editor' and not body or (role not in ('director','dataset') and re.search(r'подпиш|подписать|утвердить|заверить',body,re.I)):
            return finalize(result("links_only","Откройте полный раздел, чтобы проверить условия и последовательность действий.",sources=sources))
        snippets.append({"text":"\n".join(plain(line) for line in body.splitlines() if line.strip()),"ref":ix})
    return finalize(result("answer","В документах найдено следующее.",snippets,sources))
