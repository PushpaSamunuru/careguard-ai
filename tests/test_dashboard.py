from fastapi.testclient import TestClient
from careguard.api import app

client = TestClient(app)


def test_dashboard_page_and_navigation():
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "script-src 'self'" in response.headers["content-security-policy"]
    assert 'id="transcript"' in response.text
    assert 'id="summary"' in response.text
    assert 'id="verify"' in response.text
    assert 'id="export"' in response.text
    assert "/dashboard-assets/app.js" in response.text
    assert "/dashboard-assets/styles.css" in response.text
    assert "not clinically validated" in response.text


def test_dashboard_assets_are_served():
    js = client.get("/dashboard-assets/app.js")
    css = client.get("/dashboard-assets/styles.css")
    assert js.status_code == css.status_code == 200
    assert "javascript" in js.headers["content-type"]
    assert css.headers["content-type"].startswith("text/css")
    assert 'fetch("/verify"' in js.text
    assert "createTextNode" in js.text


def test_service_root_preserves_documentation_and_links_dashboard():
    data = client.get("/").json()
    assert data["status"] == "running"
    assert data["version"] == app.version == "1.0.0"
    assert data["documentation"] == "/docs"
    assert data["dashboard"] == "/dashboard"


def test_batch_dashboard_page_and_assets():
    response = client.get("/dashboard/batch")
    assert response.status_code == 200
    assert "script-src 'self'" in response.headers["content-security-policy"]
    assert 'id="batch-run"' in response.text
    assert 'id="batch-only-review"' in response.text
    assert 'id="batch-export"' in response.text
    assert "not clinically validated" in response.text
    assert "/dashboard-assets/batch.js" in response.text
    js = client.get("/dashboard-assets/batch.js")
    assert js.status_code == 200 and 'fetch("/verify/batch"' in js.text
    assert "textContent" in js.text and "innerHTML" not in js.text


def test_batch_dashboard_is_linked_and_monitored():
    assert 'href="/dashboard/batch"' in client.get("/dashboard").text
    assert client.get("/").json()["batch_dashboard"] == "/dashboard/batch"
    assert 'route="/dashboard/batch"' in client.get("/metrics").text
