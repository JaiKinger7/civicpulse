def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_assets_and_graph(client):
    assets = client.get("/api/assets").json()
    assert len(assets) == 12
    assert {"id", "name", "category", "criticality", "redundancy", "health"} <= set(assets[0])
    g = client.get("/api/graph").json()
    assert len(g["nodes"]) == 12 and len(g["edges"]) == 20


def test_seeded_anomaly_is_visible(client):
    assets = {a["id"]: a for a in client.get("/api/assets").json()}
    assert assets["A05"]["health"] == "Anomalous"


def test_create_incident_validation(client):
    ok = {"asset_id": "A01", "incident_type": "Power failure", "severity": "High", "description": "test"}
    assert client.post("/api/incidents", json=ok).status_code == 201
    assert client.post("/api/incidents", json={**ok, "severity": "Huge"}).status_code == 422
    assert client.post("/api/incidents", json={**ok, "incident_type": "Alien"}).status_code == 422
    assert client.post("/api/incidents", json={**ok, "asset_id": "ZZZ"}).status_code == 404


def test_full_workflow(client):
    inc = client.post(
        "/api/incidents",
        json={"asset_id": "A01", "incident_type": "Power failure", "severity": "High", "description": "x"},
    ).json()
    assert inc["status"] == "Open"
    assert client.get("/api/overview").json()["open_incidents"] == 1
    assert {a["id"]: a for a in client.get("/api/assets").json()}["A01"]["health"] == "Failed"

    res = client.post(f"/api/incidents/{inc['id']}/analyze")
    assert res.status_code == 200
    body = res.json()
    assert body["summary"]["affected_count"] >= 5
    assert body["affected"][0]["risk_score"] >= body["affected"][-1]["risk_score"]
    assert body["affected"][0]["asset_id"] == "A05" and body["affected"][0]["anomaly"] is True

    latest = client.get("/api/analysis/latest").json()
    assert latest["analysis_id"] == body["analysis_id"]
    assert client.get(f"/api/analysis/{body['analysis_id']}").json()["source"]["asset_id"] == "A01"
    hist = client.get("/api/analysis").json()
    assert len(hist) == 1 and hist[0]["affected_count"] == body["summary"]["affected_count"]

    incs = client.get("/api/incidents").json()
    assert incs[0]["latest_analysis_id"] == body["analysis_id"]

    assert client.post(f"/api/incidents/{inc['id']}/resolve").status_code == 200
    assert client.get("/api/overview").json()["open_incidents"] == 0


def test_analyze_methods_and_errors(client):
    inc = client.post(
        "/api/incidents", json={"asset_id": "A02", "incident_type": "Fire", "severity": "Critical"}
    ).json()
    assert client.post(f"/api/incidents/{inc['id']}/analyze?method=noisy_or").json()["method"] == "noisy_or"
    assert client.post(f"/api/incidents/{inc['id']}/analyze?method=bad").status_code == 422
    assert client.post("/api/incidents/9999/analyze").status_code == 404
    assert client.get("/api/analysis/9999").status_code == 404
    assert client.post("/api/incidents/9999/resolve").status_code == 404


def test_latest_analysis_is_null_when_none(client):
    assert client.get("/api/analysis/latest").json() is None


def test_telemetry_simulation(client):
    r = client.post("/api/telemetry/simulate", json={"asset_id": "A04", "inject_anomaly": True})
    assert r.status_code == 201
    assert r.json()["is_anomaly"] in (True, False) and r.json()["injected"] is True
    assert client.post("/api/telemetry/simulate", json={"asset_id": "ZZZ"}).status_code == 404
    rows = client.get("/api/telemetry/latest").json()
    assert len(rows) == 12 and all(x["reading"] for x in rows)


def test_ml_evaluation_endpoint(client):
    ev = client.get("/api/ml/evaluation").json()
    assert len(ev["detectors"]) == 3


def test_reset_clears_incidents(client):
    client.post("/api/incidents", json={"asset_id": "A01", "incident_type": "Fire", "severity": "Low"})
    client.post("/api/reset")
    assert client.get("/api/incidents").json() == []
    assert len(client.get("/api/assets").json()) == 12


def test_frontend_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "CivicPulse" in r.text
    assert client.get("/docs").status_code == 200
