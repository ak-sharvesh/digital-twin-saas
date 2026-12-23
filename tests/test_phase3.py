from pathlib import Path


def test_dashboard_root_static_assets_and_health(client):
    redirect = client.get("/", follow_redirects=False)
    assert redirect.status_code == 302
    assert redirect.headers["location"] == "/static/index.html"

    dashboard = client.get("/static/index.html")
    assert dashboard.status_code == 200
    assert "Factory lines" in dashboard.text
    assert "AI agents" in dashboard.text
    assert client.get("/static/styles.css").status_code == 200
    script = client.get("/static/app.js")
    assert script.status_code == 200
    assert "sessionStorage" in script.text
    assert ".innerHTML" not in script.text
    assert "console.log" not in script.text

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}
    assert client.get("/docs").status_code == 200


def test_static_assets_exist_in_project():
    static_dir = Path(__file__).resolve().parents[1] / "static"
    assert (static_dir / "index.html").is_file()
    assert (static_dir / "styles.css").is_file()
    assert (static_dir / "app.js").is_file()
