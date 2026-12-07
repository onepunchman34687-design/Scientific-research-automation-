"""HTTP API tests: auth, validation, ownership, uploads, reports."""
from __future__ import annotations

import io

import pytest

from app.models import ResearchExperiment, ResearchPaper, ResearchProject


def _create(client, headers, **overrides):
    payload = {
        "research_question": "Does sleep duration affect working memory performance in adults?",
        "research_domain": "Neuroscience",
        "auto_approve": True,
    }
    payload.update(overrides)
    response = client.post("/api/research", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_health_is_public(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_research_requires_authentication(client):
    assert client.get("/api/research").status_code == 401
    assert client.post("/api/research", json={"research_question": "x" * 20}).status_code == 401
    assert client.get("/api/research/1").status_code == 401


def test_register_login_and_me(client):
    suffix = "apiuser1"
    response = client.post(
        "/api/auth/register",
        json={"username": suffix, "email": f"{suffix}@example.org", "password": "password1234"},
    )
    assert response.status_code == 201
    duplicate = client.post(
        "/api/auth/register",
        json={"username": suffix, "email": "other@example.org", "password": "password1234"},
    )
    assert duplicate.status_code == 409

    login = client.post("/api/auth/login", json={"username": suffix, "password": "password1234"})
    assert login.status_code == 200
    token = login.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["username"] == suffix

    bad = client.post("/api/auth/login", json={"username": suffix, "password": "wrong-password"})
    assert bad.status_code == 401


def test_create_validate_and_delete_project(client, auth_headers):
    too_short = client.post("/api/research", json={"research_question": "short"}, headers=auth_headers)
    assert too_short.status_code == 422

    project = _create(client, auth_headers)
    assert project["agents"] and len(project["agents"]) == 7
    assert project["status"] == "draft"
    assert [agent["agent_name"] for agent in project["agents"]][0] == "research_lead"

    listing = client.get("/api/research", headers=auth_headers)
    assert listing.status_code == 200
    assert any(item["id"] == project["id"] for item in listing.json())

    detail = client.get(f"/api/research/{project['id']}", headers=auth_headers)
    assert detail.status_code == 200
    assert detail.json()["research_question"].startswith("Does sleep")

    delete = client.delete(f"/api/research/{project['id']}", headers=auth_headers)
    assert delete.status_code == 200
    assert client.get(f"/api/research/{project['id']}", headers=auth_headers).status_code == 404


def test_projects_are_isolated_per_user(client, auth_headers):
    project = _create(client, auth_headers)
    second = client.post(
        "/api/auth/register",
        json={"username": "intruder", "email": "intruder@example.org", "password": "password1234"},
    ).json()
    other_headers = {"Authorization": f"Bearer {second['access_token']}"}

    assert client.get(f"/api/research/{project['id']}", headers=other_headers).status_code == 404
    assert client.delete(f"/api/research/{project['id']}", headers=other_headers).status_code == 404
    assert client.get(f"/api/research/{project['id']}/report", headers=other_headers).status_code == 404


def test_upload_validation(client, auth_headers):
    project = _create(client, auth_headers)
    endpoint = f"/api/research/{project['id']}/upload"

    good = client.post(
        endpoint,
        files={"file": ("data.csv", io.BytesIO(b"a,b\n1,2\n3,4\n"), "text/csv")},
        headers=auth_headers,
    )
    assert good.status_code == 201, good.text
    assert good.json()["file_format"] == "csv"

    bad_type = client.post(
        endpoint,
        files={"file": ("payload.exe", io.BytesIO(b"MZ"), "application/octet-stream")},
        headers=auth_headers,
    )
    assert bad_type.status_code == 400

    empty = client.post(
        endpoint,
        files={"file": ("empty.csv", io.BytesIO(b""), "text/csv")},
        headers=auth_headers,
    )
    assert empty.status_code == 400

    path_traversal = client.post(
        endpoint,
        files={"file": ("../../etc/passwd.csv", io.BytesIO(b"a\n1\n"), "text/csv")},
        headers=auth_headers,
    )
    assert path_traversal.status_code == 201
    assert path_traversal.json()["original_filename"] == "passwd.csv"

    listing = client.get(f"/api/research/{project['id']}/datasets", headers=auth_headers)
    assert len(listing.json()) == 2


def test_upload_size_limit(client, auth_headers, monkeypatch):
    project = _create(client, auth_headers)
    monkeypatch.setattr("app.services.storage.settings.max_upload_bytes", 32)
    response = client.post(
        f"/api/research/{project['id']}/upload",
        files={"file": ("big.csv", io.BytesIO(b"a,b\n" + b"1,2\n" * 40), "text/csv")},
        headers=auth_headers,
    )
    assert response.status_code == 413


def test_cannot_upload_during_run(client, auth_headers, db):
    project = _create(client, auth_headers)
    row = db.get(ResearchProject, project["id"])
    row.status = "running"
    db.add(row)
    db.commit()
    response = client.post(
        f"/api/research/{project['id']}/upload",
        files={"file": ("data.csv", io.BytesIO(b"a\n1\n"), "text/csv")},
        headers=auth_headers,
    )
    assert response.status_code == 409


def test_start_and_cancel_flow(client, auth_headers, monkeypatch):
    project = _create(client, auth_headers)
    started: dict[str, int] = {}

    def fake_start(research_id, **_kwargs):
        started["id"] = research_id
        return True

    monkeypatch.setattr("app.api.research.runner.start_workflow", fake_start)
    response = client.post(f"/api/research/{project['id']}/start", headers=auth_headers)
    assert response.status_code == 200, response.text
    assert started["id"] == project["id"]
    assert response.json()["status"] == "running"

    status_response = client.get(f"/api/research/{project['id']}/status", headers=auth_headers)
    assert status_response.status_code == 200
    body = status_response.json()
    assert body["status"] == "running"
    assert len(body["agents"]) == 7
    assert body["running"] is False  # the fake start never launched a thread

    cancel = client.post(f"/api/research/{project['id']}/cancel", headers=auth_headers)
    assert cancel.status_code == 200


def test_retry_requires_failed_status(client, auth_headers):
    project = _create(client, auth_headers)
    response = client.post(f"/api/research/{project['id']}/retry", headers=auth_headers)
    assert response.status_code == 409


def test_approval_validation(client, auth_headers, db):
    project = _create(client, auth_headers)
    bad = client.post(f"/api/research/{project['id']}/approve", json={"gate": "nonsense"}, headers=auth_headers)
    assert bad.status_code == 422

    # Final-report review is a recorded acknowledgement rather than a pipeline pause.
    row = db.get(ResearchProject, project["id"])
    row.status = "completed"
    db.add(row)
    db.commit()
    ok = client.post(f"/api/research/{project['id']}/approve", json={"gate": "final_report", "note": "Reviewed"}, headers=auth_headers)
    assert ok.status_code == 200, ok.text


def test_report_and_analysis_unavailable_before_run(client, auth_headers):
    project = _create(client, auth_headers)
    assert client.get(f"/api/research/{project['id']}/report", headers=auth_headers).status_code == 404
    assert client.get(f"/api/research/{project['id']}/report/pdf", headers=auth_headers).status_code == 404
    analysis = client.get(f"/api/research/{project['id']}/analysis", headers=auth_headers)
    assert analysis.status_code == 200
    assert analysis.json()["status"] == "unavailable"
    results = client.get(f"/api/research/{project['id']}/results", headers=auth_headers)
    assert results.status_code == 200
    assert results.json()["status"] == "draft"


def test_dashboard_stats_and_comparison(client, auth_headers):
    first = _create(client, auth_headers)
    second = _create(client, auth_headers, research_question="Does income predict life satisfaction across regions?")
    stats = client.get("/api/research/stats", headers=auth_headers)
    assert stats.status_code == 200
    body = stats.json()
    assert body["total"] >= 2
    assert body["draft"] >= 2

    comparison = client.get(
        f"/api/research/compare?left={first['id']}&right={second['id']}", headers=auth_headers
    )
    assert comparison.status_code == 200
    assert "highlight" in comparison.json()
    same = client.get(
        f"/api/research/compare?left={first['id']}&right={first['id']}", headers=auth_headers
    )
    assert same.status_code == 400


def test_detail_returns_stored_papers_and_experiments(client, auth_headers, db):
    project = _create(client, auth_headers)
    db.add(
        ResearchPaper(
            research_id=project["id"],
            title="Maize yield responses to rainfall and fertiliser",
            authors="A. Author",
            publication_year=2021,
            doi="10.1000/example",
            source_api="openalex",
            cited_by_count=7,
        )
    )
    db.add(
        ResearchExperiment(
            research_id=project["id"],
            experiment_name="OLS regression of yield on rainfall",
            methodology="ordinary least squares with HC3 errors",
            results={"n": 60},
            statistical_metrics={"r_squared": 0.71},
        )
    )
    db.commit()

    detail = client.get(f"/api/research/{project['id']}", headers=auth_headers)
    assert detail.status_code == 200
    body = detail.json()
    assert [paper["doi"] for paper in body["papers"]] == ["10.1000/example"]
    assert [item["experiment_name"] for item in body["experiments"]] == [
        "OLS regression of yield on rainfall"
    ]


def test_chart_endpoint_rejects_unsafe_names(client, auth_headers):
    project = _create(client, auth_headers)
    response = client.get(f"/api/research/{project['id']}/charts/..%2F..%2Fsecret.png", headers=auth_headers)
    assert response.status_code in {400, 404}


def test_llm_api_key_settings_are_masked_and_removable(client, auth_headers, db):
    from app.models import UserApiSettings

    initial = client.get("/api/settings/api", headers=auth_headers)
    assert initial.status_code == 200
    assert initial.json()["keys"] == []
    assert initial.json()["engine"]["mode"] == "deterministic-rules"
    offered = {item["id"] for item in initial.json()["providers"]}
    assert {"gemini", "groq", "openrouter", "cloudflare", "nvidia", "cohere", "sambanova"} <= offered
    routing = {item["agent"]: item["provider"] for item in initial.json()["routing"]}
    assert routing["critic"] == "nvidia" and routing["report"] == "sambanova"

    key = "gsk_test_abcdef1234567890"
    saved = client.put(
        "/api/settings/api",
        headers=auth_headers,
        json={"provider": "groq", "api_key": key},
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert [item["provider"] for item in body["keys"]] == ["groq"]
    groq = body["keys"][0]
    assert groq["model"] == "llama-3.3-70b-versatile"
    assert groq["base_url"] == "https://api.groq.com/openai/v1"
    assert groq["key_hint"] == "gsk_…7890"
    assert groq["is_active"] is True
    assert body["engine"] == {
        "mode": "llm",
        "provider": "groq",
        "model": "llama-3.3-70b-versatile",
        "credential_source": "user",
    }
    # The full secret never leaves the server, and it is not stored in clear text.
    assert "abcdef1234567890" not in saved.text
    row = db.query(UserApiSettings).order_by(UserApiSettings.id.desc()).first()
    assert row is not None and key not in row.api_key_encrypted

    # A second provider keeps its own key and becomes the active one.
    second = client.put(
        "/api/settings/api",
        headers=auth_headers,
        json={"provider": "gemini", "api_key": "AIzaTestKey1234567890"},
    )
    assert second.status_code == 200, second.text
    both = second.json()
    assert {item["provider"] for item in both["keys"]} == {"groq", "gemini"}
    assert sum(item["is_active"] for item in both["keys"]) == 1
    assert both["engine"]["provider"] == "gemini"
    assert both["engine"]["model"] == "gemini-3.5-flash-lite"
    gemini = next(item for item in both["keys"] if item["provider"] == "gemini")
    assert gemini["base_url"] == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert gemini["key_hint"] == "AIza…7890"

    activated = client.post("/api/settings/api/groq/activate", headers=auth_headers)
    assert activated.status_code == 200
    assert activated.json()["engine"]["provider"] == "groq"

    removed = client.delete("/api/settings/api/gemini", headers=auth_headers)
    assert removed.status_code == 200
    assert [item["provider"] for item in removed.json()["keys"]] == ["groq"]

    cleared = client.delete("/api/settings/api/groq", headers=auth_headers)
    assert cleared.status_code == 200
    assert cleared.json()["keys"] == []
    assert cleared.json()["engine"]["mode"] == "deterministic-rules"

    # Activating a provider that has no saved key is a 404, not a crash.
    assert client.post("/api/settings/api/groq/activate", headers=auth_headers).status_code == 404


def test_llm_api_settings_reject_unknown_provider(client, auth_headers):
    response = client.put(
        "/api/settings/api",
        headers=auth_headers,
        json={"provider": "not-a-provider", "api_key": "sk-test-1234567890"},
    )
    assert response.status_code == 422


def test_llm_api_key_settings_reject_unsafe_endpoints(client, auth_headers):
    for base_url in ("http://127.0.0.1:9999/v1", "http://example.com/v1", "https://localhost/v1"):
        response = client.put(
            "/api/settings/api",
            headers=auth_headers,
            json={"provider": "custom", "api_key": "sk-test-1234567890", "base_url": base_url, "model": "m"},
        )
        assert response.status_code == 422, base_url

    missing_model = client.put(
        "/api/settings/api",
        headers=auth_headers,
        json={"provider": "custom", "api_key": "sk-test-1234567890", "base_url": "https://api.example.com/v1"},
    )
    assert missing_model.status_code == 422


def test_llm_api_settings_require_authentication(client):
    assert client.get("/api/settings/api").status_code == 401
    assert client.put("/api/settings/api", json={"provider": "groq", "api_key": "gsk_x1234567"}).status_code == 401
    assert client.delete("/api/settings/api/groq").status_code == 401
    assert client.post("/api/settings/api/groq/activate").status_code == 401
