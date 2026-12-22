"""Download pinned GGUFs and CUDA runtime locally. Existing partial files are resumed."""
import concurrent.futures,hashlib,time,subprocess,zipfile,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]/'runtime'
HF="https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/3260a77d6f04ad2a5b227b1915b6a1d148140fad/UD-IQ4_XS/"
GH="https://github.com/ggml-org/llama.cpp/releases/download/b13171/"
PART="Qwen4-35B-A3B-UD-IQ4_XS-0000{}-of-00002.gguf"
targets=[
(HF,PART.format(1),20516282464,"9ac1d6d207656af457571f7acd06896f0af1a71c40cd14ea1c99d2c1d2bd1832"),
(HF,PART.format(2),11520258240,"419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4"),
(GH,"llama-b13171-bin-win-cuda-13.5-x64.zip",236039904,"a3dda258640781774c571ad944708a854f8058970c5a64494c8e9af7d13b106a"),
(GH,"cudart-llama-bin-win-cuda-13.5-x64.zip",426314199,"c2bf4cc202bfbaaa7a0b75f5082457c3811326947bb216059b72839d844e9cba")]
def fetch(item):
    base,name,size,digest=item
    p=ROOT/name
    for attempt in range(10):
        if p.exists() and p.stat().st_size==size: break
        cmd=['curl.exe','-fLsS','-C','-','--connect-timeout','30','--speed-time','90','--speed-limit','1024','-o',str(p),base+name]
        status=subprocess.run(cmd).returncode
        if status==0: break
        print(name,'status',status,flush=True)
        time.sleep(5+attempt*3)
    if not p.exists() or p.stat().st_size!=size: raise RuntimeError(name)
    with p.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=digest: raise ValueError('checksum '+name)
    print('SHA256 OK',name,flush=True)
    if p.suffix=='.zip':
        with zipfile.ZipFile(p) as z:
            z.extractall(ROOT/'cuda')
if __name__=='__main__':
    ROOT.mkdir(exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        list(pool.map(fetch,targets))
    print("Qwen4 ready",flush=True)
