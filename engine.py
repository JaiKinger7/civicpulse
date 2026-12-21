"""Cascading risk engine (NetworkX).

MODEL (all assumptions, documented so they can be defended and changed)
----------------------------------------------------------------------
Graph: directed edge  provider -> dependent  with weight D in (0, 1]
       ("how strongly does the dependent need the provider?").

1. The failed asset s starts with impact S = severity value (Low .25 ... Critical 1.0).
2. Impact flowing along an edge (i -> j) is:  carried_i * D_ij
   where carried_i = raw_i * (1 - redundancy_i)   (backup power/supply absorbs impact)
   and carried_source = S.
3. Raw impact of j combines all ways the failure can reach j:
     max_path : raw_j = max over paths of the product of the factors above
                (conservative; a path is counted once, nothing is double counted)
     noisy_or : raw_j = 1 - prod_i (1 - carried_i * D_ij) over incoming edges
                (several independent dependencies make j more exposed; bounded by 1)
4. effective_j = raw_j * (1 - redundancy_j)
5. risk_j      = effective_j * criticality_j          (the ranking score)

Every factor is <= 1, so impact never grows along a path and never exceeds the
incident severity. The scores are model estimates, NOT real-world predictions.
"""
import heapq

import networkx as nx

from . import config

METHODS = list(config.METHODS)

CATEGORY_ACTIONS = {
    "Electricity": "Check alternate feeds and load transfer for {name}.",
    "Healthcare": "Verify backup power and generator fuel at {name}.",
    "Water": "Check operating status and standby supply of {name}.",
    "Transport": "Prepare manual/alternative arrangements for {name}.",
    "Communication": "Verify connectivity and backup links for {name}.",
    "Emergency": "Confirm response capability and alternate coordination for {name}.",
}


def risk_level(risk: float) -> str:
    for label, threshold in config.LEVEL_THRESHOLDS:
        if risk >= threshold:
            return label
    return "Low"


def build_graph(assets: list[dict], deps: list[dict]) -> nx.DiGraph:
    G = nx.DiGraph()
    for a in assets:
        G.add_node(
            a["id"],
            name=a["name"],
            category=a["category"],
            criticality=float(a["criticality"]),
            redundancy=float(a["redundancy"]),
        )
    for d in deps:
        G.add_edge(d["source"], d["target"], strength=float(d["strength"]))
    return G


def _max_path(G, source, severity, min_impact):
    """Dijkstra-style search maximising the product of factors (all <= 1)."""
    raw = {source: severity}
    parent = {source: None}
    heap = [(-severity, source)]
    done = set()
    while heap:
        neg, u = heapq.heappop(heap)
        if u in done:
            continue
        done.add(u)
        carried = severity if u == source else -neg * (1 - G.nodes[u]["redundancy"])
        for v in G.successors(u):
            if v == source:
                continue
            cand = carried * G[u][v]["strength"]
            if cand < min_impact:
                continue
            if cand > raw.get(v, 0.0):
                raw[v] = cand
                parent[v] = u
                heapq.heappush(heap, (-cand, v))
    return raw, parent


def _noisy_or(G, source, severity, nodes):
    """Fixed-point iteration of the noisy-OR combination over the reachable nodes."""
    raw = {n: 0.0 for n in nodes}
    carried = {n: 0.0 for n in nodes}
    carried[source] = severity
    for _ in range(200):
        changed = False
        for n in nodes:
            if n == source:
                continue
            prod = 1.0
            for p in G.predecessors(n):
                c = carried.get(p, 0.0)
                if c > 0:
                    prod *= 1 - c * G[p][n]["strength"]
            new = 1 - prod
            if abs(new - raw[n]) > 1e-12:
                changed = True
            raw[n] = new
            carried[n] = new * (1 - G.nodes[n]["redundancy"])
        if not changed:
            break
    return raw


def _path_to(parent, node):
    path = []
    while node is not None:
        path.append(node)
        node = parent[node]
    return path[::-1]


def _explain(G, path, severity, sev_label, raw, eff, risk, method):
    parts = [f"{sev_label} severity = {severity:.2f}"]
    for k, (u, v) in enumerate(zip(path, path[1:])):
        parts.append(f"× {G[u][v]['strength']:.2f} ({G.nodes[u]['name']} → {G.nodes[v]['name']})")
        if v != path[-1]:
            red = G.nodes[v]["redundancy"]
            if red > 0:
                parts.append(f"× {1 - red:.2f} (backup at {G.nodes[v]['name']})")
    text = " ".join(parts) + f" → impact {raw:.3f}"
    if method == "noisy_or":
        text += " (combined over all incoming dependencies)"
    red = G.nodes[path[-1]]["redundancy"]
    crit = G.nodes[path[-1]]["criticality"]
    text += f" | backup {red:.0%} → {eff:.3f} | × criticality {crit:.2f} → risk {risk:.3f}"
    return text


def analyze(
    assets: list[dict],
    deps: list[dict],
    asset_id: str,
    severity: str,
    anomalies: dict | None = None,
    method: str = "max_path",
    min_impact: float = config.MIN_IMPACT,
) -> dict:
    if severity not in config.SEVERITY_LEVELS:
        raise ValueError(f"unknown severity: {severity}")
    if method not in METHODS:
        raise ValueError(f"unknown method: {method}")
    G = build_graph(assets, deps)
    if asset_id not in G:
        raise KeyError(asset_id)

    anomalies = anomalies or {}
    sev = config.SEVERITY_LEVELS[severity]
    raw, parent = _max_path(G, asset_id, sev, min_impact)
    if method == "noisy_or":
        nor = _noisy_or(G, asset_id, sev, set(raw))
        raw = {n: nor[n] for n in raw if n == asset_id or nor[n] >= min_impact}

    affected = []
    for node, r in raw.items():
        if node == asset_id:
            continue
        data = G.nodes[node]
        eff = r * (1 - data["redundancy"])
        risk = eff * data["criticality"]
        path = _path_to(parent, node)
        affected.append(
            {
                "asset_id": node,
                "name": data["name"],
                "category": data["category"],
                "depth": len(path) - 1,
                "path": path,
                "path_names": [G.nodes[p]["name"] for p in path],
                "raw_impact": round(r, 4),
                "redundancy": data["redundancy"],
                "effective_impact": round(eff, 4),
                "criticality": data["criticality"],
                "risk_score": round(risk, 4),
                "level": risk_level(risk),
                "anomaly": bool(anomalies.get(node)),
                "explanation": _explain(G, path, sev, severity, r, eff, risk, method),
            }
        )
    affected.sort(key=lambda a: (-a["risk_score"], a["asset_id"]))

    recommendations = []
    for a in affected:
        if a["level"] == "Low":
            continue
        text = CATEGORY_ACTIONS.get(a["category"], "Check the status of {name}.").format(name=a["name"])
        if a["redundancy"] == 0:
            text += " No backup is recorded for this asset."
        if a["anomaly"]:
            text += " Its latest telemetry is also flagged as unusual - inspect it."
        recommendations.append(
            {"priority": len(recommendations) + 1, "asset_id": a["asset_id"], "level": a["level"], "text": text}
        )

    max_risk = max((a["risk_score"] for a in affected), default=0.0)
    src = G.nodes[asset_id]
    return {
        "method": method,
        "method_description": config.METHODS[method],
        "severity": severity,
        "severity_value": sev,
        "source": {"asset_id": asset_id, "name": src["name"], "category": src["category"]},
        "affected": affected,
        "recommendations": recommendations,
        "summary": {
            "affected_count": len(affected),
            "critical_count": sum(a["level"] == "Critical" for a in affected),
            "high_count": sum(a["level"] == "High" for a in affected),
            "medium_count": sum(a["level"] == "Medium" for a in affected),
            "low_count": sum(a["level"] == "Low" for a in affected),
            "high_priority_count": sum(a["level"] in ("Critical", "High") for a in affected),
            "categories_affected": sorted({a["category"] for a in affected}),
            "total_risk": round(sum(a["risk_score"] for a in affected), 4),
            "max_risk": round(max_risk, 4),
            "overall_level": risk_level(max_risk) if affected else "Low",
        },
        "formula": "risk_j = impact_j × (1 − backup_j) × criticality_j ; impact flows along dependencies "
        "multiplied by strength and (1 − backup) of intermediate assets",
        "disclaimer": "Model estimate on demo data - not a prediction of real-world outcomes.",
    }
