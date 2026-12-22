"""Check every source, section and Qdrant point against the supplied archive."""
from collections import Counter
import hashlib, json, os, sys, time, zipfile
from pathlib import Path
import numpy as np
from backend.ingest import normalize, sections
from backend.store import db, available, stamp, DATA
from backend import models
from backend.retrieval import Search

def check(path):
    tick=time.monotonic()
    with zipfile.ZipFile(path) as archive:
        texts={}
        for entry in archive.infolist():
            if entry.is_dir() or not entry.filename.lower().endswith(".md"):continue
            text=normalize(archive.read(entry).decode("utf-8-sig")).replace(chr(0),"")
            texts[hashlib.sha256(text.encode()).hexdigest()[:16]]=text
    with db() as c:
        library=available(c,'dataset')
        assert set(library)==texts.keys()
        status=Counter(d["status"] for d in library.values())
        for key,text in texts.items():
            body=c.execute("SELECT body FROM docs WHERE id=?",(key,)).fetchone()["body"]
            assert text==body,key
        version=stamp(c)
    expected={(k,n):(h,t) for k,text in texts.items() for n,h,t in sections(text) if t}
    print("Archive:",len(texts),"expected sections:",len(expected),flush=True)
    index=Search()
    index.load(version)
    print("Loaded:",index.count,"in",round(time.monotonic()-tick,2),"s",flush=True)
    cache=models.read_vectors()
    offset=None
    seen=set()
    dims=set()
    while True:
        batch,offset=index.index.scroll("sections",limit=128,offset=offset,with_payload=True,with_vectors=True)
        for point in batch:
            row=index.rows[point.id]
            doc=point.payload["doc"]
            assert doc==row['doc']
            if doc not in texts:continue
            key=(doc,row['num'])
            assert key not in seen and expected[key]==(row["heading"],row["content"]),key
            vec=np.array(point.vector,dtype=np.float32)
            disk=cache[models.cache_name(row)]
            dims.add(len(vec))
            assert np.isfinite(vec).all() and abs(np.linalg.norm(vec)-1)<1e-4,key
            assert np.dot(vec,disk)/np.linalg.norm(disk)>.9999,key
            seen.add(key)
        if offset is None:break
    assert seen==expected.keys() and {k for k,n in seen}==texts.keys()
    assert dims=={1024}
    result=dict(archive_sha256=hashlib.sha256(Path(path).read_bytes()).hexdigest(),documents=len(texts),
                statuses=dict(status),nonempty_sections=len(seen),front_matter=sum(h=="Сведения о документе" for h,t in expected.values()),
                points_checked=len(seen),missing=0,dimensions=dims.pop(),embedding=models.EMBED,seconds=round(time.monotonic()-tick,2))
    print(result,flush=True)
    (DATA/'verified-dataset.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=="__main__":
    check(Path(sys.argv[1]) if len(sys.argv)>1 else Path.home()/"Downloads"/"Dataset.zip")
