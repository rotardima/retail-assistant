"""Import markdown directly from ZIP without executing or extracting any entries."""
import sys, hashlib, re, zipfile, unicodedata, json
from pathlib import Path
from backend.store import db,init,bump

# Hash-pinned demo metadata for the supplied archive, not corporate approval.
def manifest():
    return json.loads(Path(__file__).with_name('manifest.json').read_text(encoding="utf-8"))

def normalize(text):
    return unicodedata.normalize("NFC", text.replace("\r\n","\n").replace("\r","\n").strip())

def filename(info):
    value=info.filename
    if not info.flag_bits & 0x800:
        try:
            value=value.encode("cp437").decode("utf8")
        except UnicodeError:
            try: value=value.encode("cp437").decode("cp866")
            except UnicodeError: pass
    return normalize(value.split("/")[-1])

def plain(s):
    return re.sub(r'\s+',' ', re.sub(r'[*_#\x00]',' ',s)).strip()

def sections(t):
    matches=list(re.finditer(r'^(#{2,6})[ \t]+(.+)$',t,re.M))
    if not matches:
        yield (0,"Текст документа",t)
    for n,m in enumerate(matches):
        end=matches[n+1].start() if n+1<len(matches) else len(t)
        yield n,plain(m[2]),t[m.end():end].strip()
    if matches:
        # Append front matter without renumbering existing citations.
        preface=t[:matches[0].start()].strip()
        if preface.startswith("# "):preface=preface.partition("\n")[2].strip()
        if preface:yield len(matches),"Сведения о документе",preface

def put(c, name, text, presets):
    t=normalize(text).replace('\x00','')
    if not t: raise ValueError('Пустой документ')
    key=hashlib.sha256(t.encode()).hexdigest()[:16]
    p=presets.get(key,{})
    title=plain(t.splitlines()[0])[:220] if t.startswith('# ') else plain(Path(name).stem)
    topic=p.get("topic","Прочее")
    if not p:
        for pattern,label in [('при[её]м|расхожд|поставк','Приёмка'),('травм|инструктаж|охран[аеы] труда|безопасност|иот-','Охрана труда'),('инвентар|остатк','Учёт'),('рц|склад|отгруз','Склад'),('маркир|кыз|киз','Маркировка')]:
            if re.search(pattern,title,re.I):
                topic=label
                break
    fields=(key,title,name,p.get('family',key),p.get('edition',''),p.get('starts',''),p.get('expires',''),
            p.get('status','review'),','.join(p.get('roles',[])),topic,p.get('owner',''),t)
    cur=c.execute("INSERT INTO docs VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING",fields)
    if not cur.rowcount: return key,0
    values=[(key,*s) for s in sections(t)]
    c.many("INSERT INTO sections(doc,num,heading,content) VALUES (?,?,?,?)",values)
    return key,len(values)

def ingest(path, *, presets=None):
    init()
    if presets is None:
        presets=manifest()
    counts=[0,0]
    attached=0
    with zipfile.ZipFile(path) as archive, db() as c:
        if sum(i.file_size for i in archive.infolist())>256_000_000: raise ValueError("Архив слишком большой")
        for info in archive.infolist():
            if info.is_dir() or not info.filename.lower().endswith(".md"): continue
            if info.file_size>5_000_000: raise ValueError("Слишком большой документ")
            text=archive.read(info).decode("utf-8-sig")
            key,n=put(c,filename(info),text,presets)
            attached+=c.execute("INSERT INTO dataset_docs(doc) VALUES (?) ON CONFLICT(doc) DO NOTHING",(key,)).rowcount
            if not n:
                # Upgrade archives imported before the dataset profile was introduced.
                for num,heading,content in sections(normalize(text).replace('\x00','')):
                    if heading=="Сведения о документе":
                        counts[1]+=c.execute("INSERT INTO sections VALUES (?,?,?,?) ON CONFLICT(doc,num) DO NOTHING",
                                             (key,num,heading,content)).rowcount
            counts[0]+=int(n>0)
            counts[1]+=n
        if counts[0] or counts[1] or attached:bump(c)
        live=c.execute("SELECT id FROM docs WHERE status='live'").fetchall()
        found={r['id'] for r in c.execute("SELECT id FROM docs").fetchall()}
    print("Добавлено документов и разделов:",*counts,"Включено в датасет:",attached,"Опубликовано:",len(live),"Не найдено из манифеста:",set(presets)-found)
if __name__=="__main__":
    ingest(sys.argv[1])
