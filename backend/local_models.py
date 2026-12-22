"""Use the local Ollama library even when the desktop app points to another directory."""
import atexit
import functools
import logging
import os
from pathlib import Path
import shutil
import subprocess
import time

import httpx

from backend.store import DATA

LOG = logging.getLogger("uvicorn.error")
PRIMARY = "http://127.0.0.1:11434"
SECONDARY = "http://127.0.0.1:11435"


def has_models(url, names):
    with httpx.Client(timeout=1, trust_env=False) as client:
        try:
            response = client.get(url + "/api/tags")
            response.raise_for_status()
            return names.issubset({entry["name"] for entry in response.json()["models"]})
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return False


def stop_owned(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


@functools.lru_cache(maxsize=2)
def endpoint(embed, generator=None):
    names = {embed, generator} if generator else {embed}
    for url in (PRIMARY, SECONDARY):
        if has_models(url, names):
            return url
    library = Path.home() / ".ollama" / "models"
    manifests = library / "manifests" / "registry.ollama.ai" / "library"
    exe = shutil.which("ollama")
    if not exe or not all((manifests / name.replace(":", "/")).is_file() for name in names):
        return PRIMARY
    env = dict(os.environ, OLLAMA_MODELS=str(library), OLLAMA_HOST=SECONDARY,
               OLLAMA_NO_CLOUD="1", OLLAMA_NUM_PARALLEL="1")
    try:
        with (DATA / "ollama-local.log").open("ab") as log:
            proc = subprocess.Popen([exe, "serve"], env=env, stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=subprocess.STDOUT,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        LOG.warning("Local model service could not start")
        return PRIMARY
    atexit.register(stop_owned, proc)
    for _ in range(50):
        if has_models(SECONDARY, names):
            LOG.info("Using local Ollama library on 127.0.0.1:11435")
            return SECONDARY
        if proc.poll() is not None:
            break
        time.sleep(0.2)
    stop_owned(proc)
    LOG.warning("Local Ollama library unavailable, check data/ollama-local.log")
    return PRIMARY
