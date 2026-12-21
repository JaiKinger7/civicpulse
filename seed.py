"""Demo data: a fictional 'Metro City'. Not real infrastructure."""
from datetime import datetime, timezone

import numpy as np

from . import ml

# id, name, category, zone, criticality (0-1), redundancy/backup (0-1), description
ASSETS = [
    ("A01", "Central Power Station", "Electricity", "Central", 1.0, 0.0, "Main generation and grid hub"),
    ("A02", "Secondary Power Station", "Electricity", "East", 0.8, 0.0, "Second generation hub"),
    ("A03", "North Substation", "Electricity", "North", 0.8, 0.1, "Distributes power to the northern zone"),
    ("A04", "City Hospital", "Healthcare", "Central", 1.0, 0.6, "Main hospital (has backup generators)"),
    ("A05", "Water Pumping Station", "Water", "West", 0.9, 0.2, "Pumps treated water to the network"),
    ("A06", "Water Treatment Plant", "Water", "West", 0.9, 0.1, "Treats raw water"),
    ("A07", "Sewage Treatment Plant", "Water", "South", 0.6, 0.1, "Wastewater processing"),
    ("A08", "Traffic Control Centre", "Transport", "Central", 0.7, 0.3, "Signals and traffic management"),
    ("A09", "Metro Rail Network", "Transport", "Central", 0.7, 0.1, "Electric urban rail"),
    ("A10", "Communication Tower", "Communication", "North", 0.8, 0.4, "Mobile and data network hub"),
    ("A11", "Municipal Data Centre", "Communication", "East", 0.7, 0.5, "City IT systems"),
    ("A12", "Emergency Response Centre", "Emergency", "Central", 1.0, 0.5, "Fire, police and disaster coordination"),
]

# provider, dependent, strength (0-1), note
DEPENDENCIES = [
    ("A01", "A04", 0.9, "Hospital grid supply"),
    ("A01", "A05", 0.9, "Pumps need electricity"),
    ("A01", "A08", 0.8, "Signals need electricity"),
    ("A01", "A09", 0.9, "Traction power"),
    ("A01", "A10", 0.7, "Tower power"),
    ("A01", "A03", 0.6, "North substation fed from central"),
    ("A02", "A06", 0.9, "Plant power"),
    ("A02", "A11", 0.8, "Data centre power"),
    ("A02", "A12", 0.6, "Second feed to emergency centre"),
    ("A02", "A04", 0.5, "Second feed to hospital"),
    ("A03", "A12", 0.7, "Emergency centre feed"),
    ("A03", "A07", 0.8, "Plant power"),
    ("A06", "A05", 0.7, "Pumps need treated water"),
    ("A05", "A04", 0.6, "Hospital water supply"),
    ("A10", "A08", 0.6, "Signals use mobile network"),
    ("A10", "A12", 0.8, "Dispatch communication"),
    ("A10", "A11", 0.5, "Data links"),
    ("A11", "A08", 0.5, "Traffic system hosted in data centre"),
    ("A08", "A12", 0.4, "Emergency routing uses traffic control"),
    ("A08", "A09", 0.5, "Metro signalling coordination"),
]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def seed_database(conn) -> None:
    conn.executemany(
        "INSERT INTO assets (id, name, category, zone, criticality, redundancy, description) "
        "VALUES (?,?,?,?,?,?,?)",
        ASSETS,
    )
    conn.executemany(
        "INSERT INTO dependencies (source, target, strength, note) VALUES (?,?,?,?)",
        DEPENDENCIES,
    )
    # One latest telemetry reading per asset. The water pumping station gets a demo fault:
    # hot, vibrating and drawing extra power at the same time (a bearing-failure-like pattern).
    rng = np.random.default_rng(11)
    for a in ASSETS:
        injected = a[0] == "A05"
        if injected:
            fault_z = np.array([[3.5, 1.0, 4.0, 3.0]])  # standard deviations from normal
            X = ml.MEAN + fault_z * ml.STD
        else:
            X = ml.generate_normal(1, rng)
        score, flag = ml.score_reading(X[0])
        conn.execute(
            "INSERT INTO telemetry (asset_id, ts, temperature, pressure, vibration, energy, "
            "anomaly_score, is_anomaly, injected) VALUES (?,?,?,?,?,?,?,?,?)",
            (a[0], _now(), *[float(v) for v in X[0]], score, int(flag), int(injected)),
        )
