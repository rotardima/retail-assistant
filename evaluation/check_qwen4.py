"""Wait for local Qwen4 and exercise the live OpenAI-compatible endpoint and RAG."""
import os, time, sys, json
from pathlib import Path
import httpx
os.environ.update(RETAIL_GEN="Qwen4-35B-A3B",RETAIL_ENGINE="llama",RETAIL_EMBED_CPU="1")
from backend.models import local
from backend.store import DATA

def main():
    address=local(os.getenv("RETAIL_LLM_PORT","8125"))
    with httpx.Client(timeout=90,trust_env=False) as c:
        for i in range(90):
            try:
                if c.get(address+"/health",timeout=3).status_code==200:break
            except httpx.HTTPError:pass
            time.sleep(2)
        else: raise RuntimeError("Local Qwen4 unavailable")
        print(c.get(address+"/v1/models").json()["data"][0]["id"],flush=True)
        request={"model":os.environ['RETAIL_GEN'],"temperature":0,"max_tokens":64,
                 "messages":[{"role":"user","content":"В магазине по накладной 40 коробок, получили 37, из них 2 с боем. Сколько не хватает и сколько повреждено? Ответьте одной строкой по-русски."}]}
        runs=[]
        for i in range(2):
            start=time.monotonic()
            r=c.post(address+"/v1/chat/completions",json=request)
            if r.status_code!=200:print(r.text[:500])
            r.raise_for_status()
            output=r.json()
            summary={"seconds":round(time.monotonic()-start,3),"text":output["choices"][0]["message"]["content"],
                     "timings":output.get("timings",{}),"usage":output["usage"]}
            print(summary,flush=True)
            runs.append(summary)
        (DATA/"qwen4-direct.json").write_text(json.dumps(runs,ensure_ascii=False,indent=2),encoding="utf-8")
    if '--direct' not in sys.argv:
        from backend import models
        models.RERANK='--rerank' in sys.argv
        from evaluation.benchmark import benchmark
        benchmark(True)

if __name__=="__main__":main()
