from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_serves_built_frontend(tmp_path):
    (tmp_path / "index.html").write_text("<html>app</html>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "a.js").write_text("console.log(1)")
    app = create_app(Settings(static_dir=tmp_path, database_url="sqlite://", embedder="fake", llm_mode="fake", feed_autoseed=False))
    c = TestClient(app)
    assert c.get("/").text == "<html>app</html>"
    assert c.get("/grow/3").text == "<html>app</html>"  # 앱 안 경로는 index.html
    r = c.get("/assets/a.js")
    assert r.text == "console.log(1)" and "immutable" in r.headers["cache-control"]
    assert c.get("/api/health").json()["ok"] is True
    assert c.get("/api/nope").status_code == 404
    assert c.get("/../../etc/passwd").text == "<html>app</html>"
