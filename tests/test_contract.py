"""Контракт API (docs/API.md). Эти тесты — договорённость команды: не меняйте без согласования."""


def test_schema_lists_required_fields(client):
    r = client.get("/api/schema")
    assert r.status_code == 200
    names = {f["name"] for f in r.get_json()}
    assert {"full_name", "phone", "passport", "car_price", "down_payment", "loan_term_months"} <= names


def test_extract_response_shape(client, control_case):
    r = client.post("/api/extract", json={"messages": control_case["messages"]})
    assert r.status_code == 200
    body = r.get_json()
    assert set(body) >= {"fields", "errors", "missing", "low_confidence", "question", "needs_human"}
    for f in body["fields"].values():
        assert set(f) == {"value", "source", "confidence"}
        assert "message" in f["source"] and "quote" in f["source"]


def test_extract_rejects_empty(client):
    assert client.post("/api/extract", json={"messages": []}).status_code == 400
    assert client.post("/api/extract", json={"messages": [{"role": "client", "text": "x"}], "extractor": "nope"}).status_code == 400


def test_application_saved_and_listed(client, control_case):
    r = client.post("/api/applications", json={"messages": control_case["messages"], "fields": {}})
    assert r.status_code == 201
    app_id = r.get_json()["id"]
    assert r.get_json()["status"] == "draft"
    assert client.get(f"/api/applications/{app_id}").status_code == 200
    assert app_id in [a["id"] for a in client.get("/api/applications").get_json()]
    assert client.get("/api/applications/9999").status_code == 404


def test_submit_requires_human_confirmation(client, control_case):
    app_id = client.post("/api/applications", json={"messages": control_case["messages"]}).get_json()["id"]
    r = client.post(f"/api/applications/{app_id}/submit", json={"fields": control_case["expected"]})
    assert r.status_code == 400  # без confirmed_by отправка невозможна


def test_submit_rejects_incomplete_form(client, control_case):
    app_id = client.post("/api/applications", json={"messages": control_case["messages"]}).get_json()["id"]
    r = client.post(f"/api/applications/{app_id}/submit", json={"fields": {"full_name": "Иванов"}, "confirmed_by": "manager-1"})
    assert r.status_code == 422
    assert "phone" in r.get_json()["missing"]


def test_submit_complete_form(client, control_case):
    app_id = client.post("/api/applications", json={"messages": control_case["messages"]}).get_json()["id"]
    r = client.post(f"/api/applications/{app_id}/submit", json={"fields": control_case["expected"], "confirmed_by": "manager-1"})
    assert r.status_code == 200
    assert r.get_json()["status"] == "submitted"
    assert r.get_json()["confirmed_by"] == "manager-1"
