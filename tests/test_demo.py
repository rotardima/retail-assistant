"""Smoke test with a new database, no archive and no model server."""
import os
from pathlib import Path
import subprocess
import sys


def test_demo(tmp_path):
    # Run the actual ASGI factory before any production modules load.
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, RETAIL_DATA=str(tmp_path), RETAIL_POSTGRES="unused")
    subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "tests.test_demo"],
        cwd=root, env=env, check=True, timeout=60,
    )
    assert (tmp_path / "demo" / "retail.db").is_file()
    assert not (tmp_path / "retail.db").exists()


def check_demo():
    from fastapi.testclient import TestClient
    from backend.demo import create_app

    cases = [
        ("Сколько хранится заказ самовывоза?", "Хранение заказов самовывоза", "три календарных дня"),
        ("Как оформить возврат многооборотной тары?", "Возврат многооборотной тары", "пустые ящики"),
        ("Как проверить ценник после печати?", "Печать ценников", "единицу измерения"),
    ]
    with TestClient(create_app(), headers={"X-Retail-Client": "web"}) as client:
        assert "/static/app.js" in client.get("/").text
        for asset in ("app.js", "app.css", "mark.svg"):
            assert client.get("/static/" + asset).status_code == 200
        assert client.get("/api/me").status_code == 401
        for role in ("cashier", "dataset"):
            client.post("/api/login", json={"profile": role}).raise_for_status()
            me = client.get("/api/me").raise_for_status().json()
            assert me["demo"] and me["count"] == 3 and me["engine"] == "Без генерации"
        for question, title, text in cases:
            result = client.post("/api/chat", json={"question": question}).raise_for_status().json()
            assert result["mode"] == "links_only", result
            source = result["sources"][0]
            assert source["title"] == title, source
            url = f"/api/sources/{source['doc']}/{source['num']}"
            document = client.get(url).raise_for_status().json()
            assert text in document["original"]
            query = {"question": "О чём этот документ?", "scope": source["doc"]}
            answer = client.post("/api/chat", json=query).raise_for_status().json()
            assert answer["mode"] == "answer" and text in answer["steps"][0]["excerpt"]


if __name__ == "__main__":
    check_demo()
