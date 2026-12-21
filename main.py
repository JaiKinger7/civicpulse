"""CivicPulse FastAPI application."""
import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config, database, engine, ml
from .schemas import IncidentCreate, TelemetrySimulate


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db()
    ml.get_model()  # train once at start-up
    yield


app = FastAPI(
    title="CivicPulse API",
    description="Smart-city infrastructure dependency and cascading risk simulation (demo data).",
    version="1.0.0",
    lifespan=lifespan,
)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _rows(cur):
    return [dict(r) for r in cur.fetchall()]


def _latest_telemetry(conn):
    return _rows(
        conn.execute(
            "SELECT t.* FROM telemetry t JOIN "
            "(SELECT asset_id, MAX(id) mid FROM telemetry GROUP BY asset_id) m ON t.id = m.mid "
            "ORDER BY t.asset_id"
        )
    )


def _assets(conn):
    assets = _rows(conn.execute("SELECT * FROM assets ORDER BY id"))
    failed = {r[0] for r in conn.execute("SELECT DISTINCT asset_id FROM incidents WHERE status='Open'")}
    anomalous = {t["asset_id"] for t in _latest_telemetry(conn) if t["is_anomaly"]}
    for a in assets:
        a["health"] = "Failed" if a["id"] in failed else ("Anomalous" if a["id"] in anomalous else "Operational")
    return assets


def _deps(conn):
    return _rows(conn.execute("SELECT * FROM dependencies ORDER BY id"))


# ------------------------------------------------------------------ basics
@app.get("/api/health")
def health():
    return {"status": "ok", "time": _now()}


@app.get("/api/meta")
def meta():
    return {
        "severities": config.SEVERITY_LEVELS,
        "incident_types": config.INCIDENT_TYPES,
        "methods": config.METHODS,
        "level_thresholds": config.LEVEL_THRESHOLDS,
        "features": ml.FEATURES,
        "units": ml.UNITS,
    }


@app.post("/api/reset")
def reset():
    database.init_db(reset=True)
    return {"status": "reset", "message": "Demo data restored."}


@app.get("/api/assets")
def list_assets():
    with database.get_conn() as conn:
        return _assets(conn)


@app.get("/api/graph")
def graph():
    with database.get_conn() as conn:
        assets = _assets(conn)
        deps = _deps(conn)
    return {
        "nodes": assets,
        "edges": [
            {"source": d["source"], "target": d["target"], "strength": d["strength"], "note": d["note"]}
            for d in deps
        ],
    }


@app.get("/api/overview")
def overview():
    with database.get_conn() as conn:
        assets = _assets(conn)
        return {
            "assets": len(assets),
            "dependencies": conn.execute("SELECT COUNT(*) FROM dependencies").fetchone()[0],
            "open_incidents": conn.execute("SELECT COUNT(*) FROM incidents WHERE status='Open'").fetchone()[0],
            "total_incidents": conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0],
            "analyses": conn.execute("SELECT COUNT(*) FROM analysis_runs").fetchone()[0],
            "anomalous_assets": sum(a["health"] == "Anomalous" for a in assets),
            "failed_assets": sum(a["health"] == "Failed" for a in assets),
        }


# ------------------------------------------------------------------ incidents
@app.get("/api/incidents")
def list_incidents():
    with database.get_conn() as conn:
        return _rows(
            conn.execute(
                "SELECT i.*, a.name AS asset_name, "
                "(SELECT MAX(id) FROM analysis_runs r WHERE r.incident_id = i.id) AS latest_analysis_id "
                "FROM incidents i JOIN assets a ON a.id = i.asset_id ORDER BY i.id DESC"
            )
        )


@app.post("/api/incidents", status_code=201)
def create_incident(body: IncidentCreate):
    with database.get_conn() as conn:
        if not conn.execute("SELECT 1 FROM assets WHERE id=?", (body.asset_id,)).fetchone():
            raise HTTPException(404, f"Asset {body.asset_id} not found")
        cur = conn.execute(
            "INSERT INTO incidents (asset_id, incident_type, severity, description, created_at) "
            "VALUES (?,?,?,?,?)",
            (body.asset_id, body.incident_type, body.severity, body.description, _now()),
        )
        return _rows(conn.execute("SELECT * FROM incidents WHERE id=?", (cur.lastrowid,)))[0]


@app.post("/api/incidents/{incident_id}/resolve")
def resolve_incident(incident_id: int):
    with database.get_conn() as conn:
        cur = conn.execute("UPDATE incidents SET status='Resolved' WHERE id=?", (incident_id,))
        if cur.rowcount == 0:
            raise HTTPException(404, "Incident not found")
    return {"id": incident_id, "status": "Resolved"}


@app.post("/api/incidents/{incident_id}/analyze")
def analyze_incident(incident_id: int, method: str = "max_path"):
    if method not in engine.METHODS:
        raise HTTPException(422, f"method must be one of {engine.METHODS}")
    with database.get_conn() as conn:
        inc = conn.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
        if not inc:
            raise HTTPException(404, "Incident not found")
        anomalies = {t["asset_id"]: bool(t["is_anomaly"]) for t in _latest_telemetry(conn)}
        result = engine.analyze(
            _rows(conn.execute("SELECT * FROM assets ORDER BY id")),
            _deps(conn),
            inc["asset_id"],
            inc["severity"],
            anomalies=anomalies,
            method=method,
        )
        result["incident"] = dict(inc)
        created = _now()
        cur = conn.execute(
            "INSERT INTO analysis_runs (incident_id, method, created_at, result_json) VALUES (?,?,?,?)",
            (incident_id, method, created, json.dumps(result)),
        )
        result["analysis_id"] = cur.lastrowid
        result["created_at"] = created
    return result


def _load_run(row):
    result = json.loads(row["result_json"])
    result["analysis_id"] = row["id"]
    result["created_at"] = row["created_at"]
    return result


@app.get("/api/analysis")
def analysis_history():
    with database.get_conn() as conn:
        rows = conn.execute("SELECT * FROM analysis_runs ORDER BY id DESC").fetchall()
    out = []
    for row in rows:
        r = _load_run(row)
        out.append(
            {
                "analysis_id": r["analysis_id"],
                "incident_id": r["incident"]["id"],
                "created_at": r["created_at"],
                "asset_name": r["source"]["name"],
                "severity": r["severity"],
                "method": r["method"],
                **r["summary"],
            }
        )
    return out


@app.get("/api/analysis/latest")
def analysis_latest():
    with database.get_conn() as conn:
        row = conn.execute("SELECT * FROM analysis_runs ORDER BY id DESC LIMIT 1").fetchone()
    return _load_run(row) if row else None


@app.get("/api/analysis/{analysis_id}")
def analysis_get(analysis_id: int):
    with database.get_conn() as conn:
        row = conn.execute("SELECT * FROM analysis_runs WHERE id=?", (analysis_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Analysis not found")
    return _load_run(row)


# ------------------------------------------------------------------ ML / telemetry
@app.get("/api/telemetry/latest")
def telemetry_latest():
    with database.get_conn() as conn:
        tel = {t["asset_id"]: t for t in _latest_telemetry(conn)}
        assets = _rows(conn.execute("SELECT id, name, category FROM assets ORDER BY id"))
    model = ml.get_model()
    return [{**a, "reading": tel.get(a["id"]), "threshold": round(model.threshold, 4)} for a in assets]


@app.post("/api/telemetry/simulate", status_code=201)
def telemetry_simulate(body: TelemetrySimulate):
    rng = np.random.default_rng()
    if body.inject_anomaly:
        X, _ = ml.generate_anomalies(1, rng, kind=str(rng.choice(ml.ANOMALY_TYPES)))
    else:
        X = ml.generate_normal(1, rng)
    score, flag = ml.score_reading(X[0])
    with database.get_conn() as conn:
        if not conn.execute("SELECT 1 FROM assets WHERE id=?", (body.asset_id,)).fetchone():
            raise HTTPException(404, f"Asset {body.asset_id} not found")
        values = [float(v) for v in X[0]]
        conn.execute(
            "INSERT INTO telemetry (asset_id, ts, temperature, pressure, vibration, energy, "
            "anomaly_score, is_anomaly, injected) VALUES (?,?,?,?,?,?,?,?,?)",
            (body.asset_id, _now(), *values, score, int(flag), int(body.inject_anomaly)),
        )
    return {
        "asset_id": body.asset_id,
        "values": dict(zip(ml.FEATURES, values)),
        "anomaly_score": score,
        "threshold": ml.get_model().threshold,
        "is_anomaly": flag,
        "injected": body.inject_anomaly,
    }


@app.get("/api/ml/evaluation")
def ml_evaluation():
    return ml.evaluate()


# ------------------------------------------------------------------ frontend
@app.get("/", include_in_schema=False)
def index():
    return FileResponse(config.STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")
