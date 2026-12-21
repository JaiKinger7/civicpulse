"""Unit tests for the cascading risk engine, using small hand-checkable graphs."""
import pytest

from app import engine
from app.seed import ASSETS, DEPENDENCIES


def A(id, crit=1.0, red=0.0, cat="Electricity"):
    return {"id": id, "name": f"Asset {id}", "category": cat, "criticality": crit, "redundancy": red}


def D(s, t, w):
    return {"source": s, "target": t, "strength": w}


def by_id(result):
    return {a["asset_id"]: a for a in result["affected"]}


def test_chain_math_is_exact():
    # X(High .75) -> Y (0.8) -> Z (0.5); Y has 25% backup
    assets = [A("X"), A("Y", crit=0.9, red=0.25), A("Z", crit=0.6, red=0.0)]
    deps = [D("X", "Y", 0.8), D("Y", "Z", 0.5)]
    r = by_id(engine.analyze(assets, deps, "X", "High"))
    assert r["Y"]["raw_impact"] == pytest.approx(0.75 * 0.8)            # 0.6
    assert r["Y"]["effective_impact"] == pytest.approx(0.6 * 0.75)      # 0.45
    assert r["Y"]["risk_score"] == pytest.approx(0.45 * 0.9)            # 0.405
    assert r["Z"]["raw_impact"] == pytest.approx(0.45 * 0.5)            # carried through Y's backup
    assert r["Z"]["risk_score"] == pytest.approx(0.225 * 0.6)
    assert r["Z"]["depth"] == 2 and r["Z"]["path"] == ["X", "Y", "Z"]


def test_source_is_not_in_affected_and_unrelated_assets_are_unaffected():
    assets = [A("X"), A("Y"), A("Q")]
    r = by_id(engine.analyze(assets, [D("X", "Y", 0.9)], "X", "Critical"))
    assert set(r) == {"Y"}


def test_diamond_does_not_double_count_in_max_path():
    # X -> B -> D and X -> C -> D. max_path must take the best path, not add them.
    assets = [A("X"), A("B"), A("C"), A("D")]
    deps = [D("X", "B", 0.8), D("X", "C", 0.6), D("B", "D", 0.5), D("C", "D", 0.9)]
    r = by_id(engine.analyze(assets, deps, "X", "Critical", method="max_path"))
    assert r["D"]["raw_impact"] == pytest.approx(max(1 * 0.8 * 0.5, 1 * 0.6 * 0.9))  # 0.54
    assert r["D"]["path"] == ["X", "C", "D"]


def test_noisy_or_combines_multiple_dependencies_and_is_bounded():
    assets = [A("X"), A("B"), A("C"), A("D")]
    deps = [D("X", "B", 0.8), D("X", "C", 0.6), D("B", "D", 0.5), D("C", "D", 0.9)]
    r = by_id(engine.analyze(assets, deps, "X", "Critical", method="noisy_or"))
    expected = 1 - (1 - 0.8 * 0.5) * (1 - 0.6 * 0.9)  # 0.724
    assert r["D"]["raw_impact"] == pytest.approx(expected)
    assert r["D"]["raw_impact"] <= 1.0


def test_noisy_or_equals_max_path_on_a_simple_chain():
    assets = [A("X"), A("Y"), A("Z")]
    deps = [D("X", "Y", 0.7), D("Y", "Z", 0.6)]
    a = by_id(engine.analyze(assets, deps, "X", "High", method="max_path"))
    b = by_id(engine.analyze(assets, deps, "X", "High", method="noisy_or"))
    for k in a:
        assert a[k]["risk_score"] == pytest.approx(b[k]["risk_score"])


def test_noisy_or_never_below_max_path_on_demo_data():
    assets = [dict(id=a[0], name=a[1], category=a[2], criticality=a[4], redundancy=a[5]) for a in ASSETS]
    deps = [dict(source=d[0], target=d[1], strength=d[2]) for d in DEPENDENCIES]
    for src in [a["id"] for a in assets]:
        m = by_id(engine.analyze(assets, deps, src, "High", method="max_path"))
        n = by_id(engine.analyze(assets, deps, src, "High", method="noisy_or"))
        for k in m:
            assert n[k]["raw_impact"] >= m[k]["raw_impact"] - 1e-9


def test_impact_never_exceeds_severity_and_is_monotonic_in_severity():
    assets = [dict(id=a[0], name=a[1], category=a[2], criticality=a[4], redundancy=a[5]) for a in ASSETS]
    deps = [dict(source=d[0], target=d[1], strength=d[2]) for d in DEPENDENCIES]
    prev = {}
    for sev, val in [("Low", .25), ("Medium", .5), ("High", .75), ("Critical", 1.0)]:
        r = by_id(engine.analyze(assets, deps, "A01", sev))
        for k, v in r.items():
            assert v["raw_impact"] <= val + 1e-9
            assert v["risk_score"] >= prev.get(k, 0) - 1e-9
        prev = {k: v["risk_score"] for k, v in r.items()}


def test_redundancy_lowers_risk():
    deps = [D("X", "Y", 0.9)]
    no_backup = by_id(engine.analyze([A("X"), A("Y", red=0.0)], deps, "X", "High"))["Y"]["risk_score"]
    backup = by_id(engine.analyze([A("X"), A("Y", red=0.6)], deps, "X", "High"))["Y"]["risk_score"]
    assert backup == pytest.approx(no_backup * 0.4)


def test_cycles_terminate():
    assets = [A("X"), A("Y"), A("Z")]
    deps = [D("X", "Y", 0.9), D("Y", "Z", 0.9), D("Z", "Y", 0.9), D("Z", "X", 0.9)]
    for m in engine.METHODS:
        r = by_id(engine.analyze(assets, deps, "X", "High", method=m))
        assert set(r) == {"Y", "Z"}


def test_small_impacts_are_pruned():
    assets = [A("X"), A("Y")]
    r = engine.analyze(assets, [D("X", "Y", 0.1)], "X", "Low")  # 0.025 < 0.05
    assert r["affected"] == []
    assert r["summary"]["overall_level"] == "Low"


def test_demo_scenario_central_power_failure():
    assets = [dict(id=a[0], name=a[1], category=a[2], criticality=a[4], redundancy=a[5]) for a in ASSETS]
    deps = [dict(source=d[0], target=d[1], strength=d[2]) for d in DEPENDENCIES]
    res = engine.analyze(assets, deps, "A01", "High", anomalies={"A05": True})
    r = by_id(res)
    assert "A02" not in r                       # second power station does not depend on A01
    assert r["A05"]["level"] == "High" and r["A05"]["anomaly"] is True
    assert res["affected"][0]["asset_id"] == "A05"   # highest risk first
    assert r["A04"]["risk_score"] < r["A05"]["risk_score"]  # hospital backup reduces its risk
    assert res["recommendations"] and res["recommendations"][0]["priority"] == 1


def test_invalid_inputs():
    with pytest.raises(KeyError):
        engine.analyze([A("X")], [], "NOPE", "High")
    with pytest.raises(ValueError):
        engine.analyze([A("X")], [], "X", "Huge")
    with pytest.raises(ValueError):
        engine.analyze([A("X")], [], "X", "High", method="magic")
