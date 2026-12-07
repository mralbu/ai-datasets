"""Graph sampling and deterministic 2D layout helpers for scripts/sample.py.

Supports four graph dataset archetypes without adding heavy dependencies (pure numpy):
  - mode="graphs"    : one row = one graph (e.g. OGB/ogbg-molhiv, MUTAG, ZINC)
  - mode="ego"       : one large graph stored as a node table -> k-hop ego-subgraphs (e.g. Cora)
  - mode="triples"   : knowledge-graph triple list -> 1-hop directed entity neighborhoods (e.g. FB15k-237)
  - mode="adjacency" : one small graph stored as an NxN adjacency matrix (e.g. Zachary's Karate Club)
"""

from __future__ import annotations

import math
import random
from collections import defaultdict, deque

import httpx
import numpy as np

# Periodic table symbols indexed by atomic_num - 1 (OGB atom_feat[:, 0]).
ELEMENTS = [
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne",
    "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca",
    "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
    "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr",
    "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn",
    "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd",
    "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb",
    "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
    "Tl", "Pb", "Bi", "Po", "At", "Rn",
]
MUTAG_ATOMS = ["C", "N", "O", "F", "I", "Cl", "Br"]
# Standard PyG / Benchmarking-GNNs ZINC 28-type heavy-atom vocabulary mapped to element symbols.
ZINC_ATOMS = [
    "C", "O", "N", "F", "C", "S", "Cl", "O", "N", "Br",
    "N", "N", "N", "N", "S", "I", "P", "O", "N", "O",
    "S", "P", "P", "C", "P", "S", "C", "P",
]
OGB_BONDS = ["single", "double", "triple", "aromatic"]
MUTAG_BONDS = ["aromatic", "single", "double", "triple"]
ZINC_BONDS = {1: "single", 2: "double", 3: "triple"}


def _separate_overlaps(pos: np.ndarray, min_dist: float = 0.085, passes: int = 24) -> np.ndarray:
    """Gentle post-layout separation pass so rendered node circles never overlap."""
    n = len(pos)
    if n <= 1:
        return pos
    p = pos.copy()
    for _ in range(passes):
        moved = False
        for i in range(n):
            for j in range(i + 1, n):
                d = p[i] - p[j]
                dist = float(np.hypot(d[0], d[1]))
                if dist < min_dist:
                    if dist < 1e-5:
                        ux, uy = 1.0, 0.0
                    else:
                        ux, uy = d[0] / dist, d[1] / dist
                    push = (min_dist - dist) * 0.52
                    p[i, 0] += ux * push
                    p[i, 1] += uy * push
                    p[j, 0] -= ux * push
                    p[j, 1] -= uy * push
                    moved = True
        if not moved:
            break
    return p


def spring_layout(
    n: int,
    edges: list[tuple[int, int]],
    seed: int = 0,
    init_pos: np.ndarray | None = None,
    pin: int | None = None,
    iters: int = 260,
    min_dist: float = 0.08,
) -> list[tuple[float, float]]:
    """Deterministic Fruchterman-Reingold force-directed layout normalized to [0.10, 0.90]."""
    if n == 0:
        return []
    if n == 1:
        return [(0.5, 0.5)]

    rng = np.random.default_rng(seed)
    if init_pos is not None:
        pos = init_pos.astype(np.float64).copy()
    else:
        angles = np.linspace(0, 2 * math.pi, n, endpoint=False)
        pos = np.column_stack([np.cos(angles), np.sin(angles)]) * 0.4 + rng.normal(0, 0.02, (n, 2))

    pairs = list({(min(u, v), max(u, v)) for u, v in edges if 0 <= u < n and 0 <= v < n and u != v})
    k = math.sqrt(1.0 / max(n, 1))
    temp = 0.25

    for _ in range(iters):
        diff = pos[:, None, :] - pos[None, :, :]
        dist = np.linalg.norm(diff, axis=-1)
        np.fill_diagonal(dist, 1.0)
        dist = np.maximum(dist, 1e-4)

        rep = (k * k) / (dist * dist)
        np.fill_diagonal(rep, 0.0)
        disp = (diff * rep[:, :, None]).sum(axis=1)

        if pairs:
            u = np.array([p[0] for p in pairs])
            v = np.array([p[1] for p in pairs])
            dvec = pos[u] - pos[v]
            dlen = np.maximum(np.linalg.norm(dvec, axis=-1), 1e-4)
            att = (dlen / k)[:, None] * dvec
            np.add.at(disp, u, -att)
            np.add.at(disp, v, att)

        disp -= 0.06 * pos

        if pin is not None and 0 <= pin < n:
            disp[pin] = 0.0

        dnorm = np.maximum(np.linalg.norm(disp, axis=-1, keepdims=True), 1e-4)
        pos += (disp / dnorm) * np.minimum(dnorm, temp)
        temp *= 0.985

    def _normalize(pts: np.ndarray) -> np.ndarray:
        lo = pts.min(axis=0)
        hi = pts.max(axis=0)
        span = np.maximum(hi - lo, 1e-4)
        scale = 0.80 / float(span.max())
        center = (lo + hi) / 2.0
        return (pts - center) * scale + 0.5

    norm = _normalize(pos)
    if min_dist > 0:
        norm = _normalize(_separate_overlaps(norm, min_dist=min_dist))
    return [(round(float(x), 4), round(float(y), 4)) for x, y in norm]


def _decode_atom(feat, encoding: str | None) -> tuple[str, dict]:
    if encoding == "ogb_atomic_num" and isinstance(feat, list) and feat:
        z = int(feat[0])
        sym = ELEMENTS[z] if 0 <= z < len(ELEMENTS) else f"Z{z + 1}"
        meta = {}
        if len(feat) > 7:
            meta["aromatic"] = bool(feat[7])
        if len(feat) > 8:
            meta["in_ring"] = bool(feat[8])
        return sym, meta
    if encoding == "mutag_onehot" and isinstance(feat, list) and feat:
        idx = int(np.argmax(feat))
        sym = MUTAG_ATOMS[idx] if 0 <= idx < len(MUTAG_ATOMS) else f"A{idx}"
        return sym, {}
    if encoding == "zinc_atom" and isinstance(feat, list) and feat:
        idx = int(feat[0])
        sym = ZINC_ATOMS[idx] if 0 <= idx < len(ZINC_ATOMS) else "C"
        return sym, {}
    return "", {}


def _decode_bond(attr, encoding: str | None) -> str:
    if encoding == "ogb_bond_type" and isinstance(attr, list) and attr:
        b = int(attr[0])
        return OGB_BONDS[b] if 0 <= b < len(OGB_BONDS) else "single"
    if encoding == "mutag_onehot" and isinstance(attr, list) and attr:
        idx = int(np.argmax(attr))
        return MUTAG_BONDS[idx] if 0 <= idx < len(MUTAG_BONDS) else "single"
    if encoding == "zinc_bond" and isinstance(attr, list) and attr:
        return ZINC_BONDS.get(int(attr[0]), "single")
    return "single"


def _row_target(row: dict, y_col: str):
    y_raw = row.get(y_col)
    return y_raw[0] if isinstance(y_raw, list) and y_raw else y_raw


def ensure_min_positives(
    client: httpx.Client,
    fetch_rows_fn,
    src: dict,
    total: int,
    rows: list[dict],
    gcfg: dict,
    rng: random.Random,
) -> list[dict]:
    """For imbalanced binary graph datasets (e.g. OGB-MolHIV), ensure at least min_positive positives appear."""
    want_pos = int(gcfg.get("min_positive") or 0)
    if want_pos <= 0:
        return rows
    y_col = gcfg.get("target", "y")
    max_n = gcfg.get("max_nodes")
    seen_idx = {r["row_idx"] for r in rows}

    def ok(r: dict) -> bool:
        return not max_n or int(r["row"].get("num_nodes") or 0) <= max_n

    pos = [r for r in rows if _row_target(r["row"], y_col) == 1 and ok(r)]
    neg = [r for r in rows if _row_target(r["row"], y_col) != 1 and ok(r)]

    attempts = 0
    while len(pos) < want_pos and attempts < 14:
        attempts += 1
        off = rng.randint(0, max(0, total - 100))
        batch = fetch_rows_fn(client, src, off, min(100, total - off))["rows"]
        for r in batch:
            if r["row_idx"] in seen_idx or not ok(r):
                continue
            if _row_target(r["row"], y_col) == 1:
                seen_idx.add(r["row_idx"])
                pos.append(r)
                if len(pos) >= want_pos:
                    break

    # Interleave a couple of positives near the front so the default first 6 cards show both classes
    target_len = len(rows)
    neg = neg[: max(0, target_len - len(pos))]
    out: list[dict] = []
    pi, ni = 0, 0
    while pi < len(pos) or ni < len(neg):
        if pi < len(pos) and (len(out) % 3 == 1 or ni >= len(neg)):
            out.append(pos[pi])
            pi += 1
        elif ni < len(neg):
            out.append(neg[ni])
            ni += 1
    return out


def attach_graph_layouts(rows: list[dict], gcfg: dict, seed: int = 0) -> None:
    """mode='graphs': convert each sampled row's edge_index/node_feat into a laid-out _graph object."""
    ei_col = gcfg.get("edge_index", "edge_index")
    nf_col = gcfg.get("node_feat", "node_feat")
    ea_col = gcfg.get("edge_attr", "edge_attr")
    y_col = gcfg.get("target", "y")
    atom_enc = gcfg.get("atom_encoding")
    bond_enc = gcfg.get("bond_encoding")

    for idx, r in enumerate(rows):
        row = r["row"]
        ei = row.get(ei_col) or [[], []]
        nf = row.get(nf_col) or []
        ea = row.get(ea_col) or []
        n = int(row.get("num_nodes") or len(nf) or (max((max(ei[0], default=-1), max(ei[1], default=-1))) + 1))

        edge_map: dict[tuple[int, int], str] = {}
        srcs, dsts = (ei[0], ei[1]) if len(ei) == 2 else ([], [])
        for e_i, (u, v) in enumerate(zip(srcs, dsts)):
            u, v = int(u), int(v)
            if u == v or u < 0 or v < 0 or u >= n or v >= n:
                continue
            key = (min(u, v), max(u, v))
            if key not in edge_map:
                edge_map[key] = _decode_bond(ea[e_i] if e_i < len(ea) else None, bond_enc)

        pairs = list(edge_map.keys())
        coords = spring_layout(n, pairs, seed=seed + idx * 31, min_dist=0.095)

        deg = [0] * n
        for u, v in pairs:
            deg[u] += 1
            deg[v] += 1

        nodes = []
        atom_counts: dict[str, int] = defaultdict(int)
        for i in range(n):
            sym, meta = _decode_atom(nf[i] if i < len(nf) else None, atom_enc)
            if sym:
                atom_counts[sym] += 1
            node = {"id": i, "x": coords[i][0], "y": coords[i][1], "label": sym or str(i), "deg": deg[i]}
            if meta:
                node["meta"] = meta
            nodes.append(node)

        edges = [{"s": u, "t": v, "kind": kind} for (u, v), kind in edge_map.items()]
        y_val = _row_target(row, y_col)
        if isinstance(y_val, float):
            y_val = round(y_val, 3)

        formula_parts = []
        for el in ["C", "H"] + sorted(k for k in atom_counts if k not in ("C", "H")):
            if atom_counts.get(el):
                c = atom_counts[el]
                formula_parts.append(f"{el}{c if c > 1 else ''}")

        row["_graph"] = {
            "nodes": nodes,
            "edges": edges,
            "target": y_val,
            "directed": False,
            "stats": {
                "nodes": n,
                "edges": len(edges),
                "formula": "".join(formula_parts) if formula_parts else None,
            },
        }


def attach_adjacency_graph(rows: list[dict], gcfg: dict, seed: int = 0) -> None:
    """mode='adjacency': convert an NxN adjacency matrix row (e.g. Karate Club) into a laid-out _graph."""
    adj_col = gcfg.get("adj_col", "adjacency")
    groups = gcfg.get("community_groups") or []
    names = gcfg.get("community_names") or []
    highlights = set(gcfg.get("highlight_nodes") or [])

    for idx, r in enumerate(rows):
        row = r["row"]
        mat = row.get(adj_col) or []
        n = len(mat)
        pairs: list[tuple[int, int]] = []
        for i in range(n):
            for j in range(i + 1, n):
                if mat[i][j]:
                    pairs.append((i, j))

        # Seed layout slightly separated by community if groups are provided so structure is legible
        init = np.zeros((n, 2), dtype=np.float64)
        rng = np.random.default_rng(seed + idx * 13)
        for i in range(n):
            grp = groups[i] if i < len(groups) else 0
            angle = 2 * math.pi * i / max(n, 1)
            init[i] = [(-0.35 if grp == 0 else 0.35) + 0.25 * math.cos(angle), 0.25 * math.sin(angle)] + rng.normal(0, 0.02, 2)

        coords = spring_layout(n, pairs, seed=seed + idx * 13, init_pos=init, iters=300, min_dist=0.075)
        deg = [0] * n
        for u, v in pairs:
            deg[u] += 1
            deg[v] += 1

        nodes = []
        for i in range(n):
            grp = groups[i] if i < len(groups) else 0
            lbl = names[grp] if grp < len(names) else f"Group {grp}"
            nodes.append({
                "id": i + 1,  # 1-indexed member number (standard in Zachary 1977)
                "x": coords[i][0],
                "y": coords[i][1],
                "label": lbl,
                "group": grp,
                "hop": 0 if i in highlights else 1,
                "deg": deg[i],
                "meta": {"leader": i in highlights},
            })

        same_cls = sum(1 for u, v in pairs if (groups[u] if u < len(groups) else 0) == (groups[v] if v < len(groups) else 0))
        edges = [
            {
                "s": u,
                "t": v,
                "same": (groups[u] if u < len(groups) else 0) == (groups[v] if v < len(groups) else 0),
            }
            for u, v in pairs
        ]
        row["_graph"] = {
            "nodes": nodes,
            "edges": edges,
            "seed": 0,
            "directed": False,
            "stats": {
                "title": "Zachary's Karate Club (all 34 members)",
                "nodes": n,
                "edges": len(edges),
                "homophily": round(same_cls / len(edges), 3) if edges else 1.0,
            },
        }


def sample_ego_subgraphs(
    all_rows: list[dict],
    features: list[dict],
    gcfg: dict,
    n: int,
    rng: random.Random,
) -> tuple[list[dict], list[dict]]:
    """mode='ego': build k-hop ego-subgraphs from a single-graph node table (e.g. Cora)."""
    id_col = gcfg.get("id_col", "node")
    nbr_col = gcfg.get("neighbors_col", "neighbors")
    lbl_col = gcfg.get("label_col", "label")
    feat_prefix = gcfg.get("feature_prefix")
    hops = int(gcfg.get("hops", 2))
    min_nodes = int(gcfg.get("min_subgraph_nodes", 12))
    max_nodes = int(gcfg.get("max_subgraph_nodes", 36))

    label_names: list[str] = []
    for f in features:
        if f["name"] == lbl_col and f["type"].get("_type") == "ClassLabel":
            label_names = list(f["type"].get("names") or [])

    nodes_by_id: dict[str, dict] = {}
    adj: dict[str, set[str]] = defaultdict(set)
    word_cols = [f["name"] for f in features if feat_prefix and f["name"].startswith(feat_prefix)]

    for r in all_rows:
        row = r["row"]
        nid = str(row[id_col])
        active = sum(1 for c in word_cols if row.get(c)) if word_cols else None
        lbl_idx = row.get(lbl_col)
        lbl_str = (
            label_names[lbl_idx].replace("_", " ")
            if isinstance(lbl_idx, int) and 0 <= lbl_idx < len(label_names)
            else str(lbl_idx)
        )
        nodes_by_id[nid] = {
            "row_idx": r["row_idx"],
            "id": nid,
            "label_idx": lbl_idx,
            "label": lbl_str,
            "active_features": active,
        }
        for nb in row.get(nbr_col) or []:
            nb_s = str(nb)
            if nb_s != nid:
                adj[nid].add(nb_s)
                adj[nb_s].add(nid)

    for nid in list(adj.keys()):
        adj[nid] = {x for x in adj[nid] if x in nodes_by_id}

    def bfs_ego(seed_id: str) -> dict[str, int]:
        dist = {seed_id: 0}
        q = deque([seed_id])
        while q:
            u = q.popleft()
            if dist[u] >= hops:
                continue
            for v in sorted(adj[u]):
                if v not in dist:
                    dist[v] = dist[u] + 1
                    q.append(v)
        return dist

    by_class: dict[int, list[tuple[str, dict[str, int]]]] = defaultdict(list)
    all_ids = sorted(nodes_by_id.keys())
    rng.shuffle(all_ids)
    for nid in all_ids:
        ego = bfs_ego(nid)
        if min_nodes <= len(ego) <= max_nodes:
            by_class[int(nodes_by_id[nid]["label_idx"])].append((nid, ego))

    picked: list[tuple[str, dict[str, int]]] = []
    classes = sorted(by_class.keys())
    pos_in_cls = {c: 0 for c in classes}
    while len(picked) < n:
        progressed = False
        for c in classes:
            if len(picked) >= n:
                break
            if pos_in_cls[c] < len(by_class[c]):
                picked.append(by_class[c][pos_in_cls[c]])
                pos_in_cls[c] += 1
                progressed = True
        if not progressed:
            break

    sampled_rows: list[dict] = []
    for idx, (seed_id, ego_dist) in enumerate(picked):
        sub_ids = sorted(ego_dist.keys(), key=lambda x: (ego_dist[x], x))
        id_to_i = {nid: i for i, nid in enumerate(sub_ids)}
        edges_pairs: list[tuple[int, int]] = []
        same_cls = 0
        for u_id in sub_ids:
            u = id_to_i[u_id]
            for v_id in sorted(adj[u_id]):
                if v_id in id_to_i and u < id_to_i[v_id]:
                    v = id_to_i[v_id]
                    edges_pairs.append((u, v))
                    if nodes_by_id[u_id]["label_idx"] == nodes_by_id[v_id]["label_idx"]:
                        same_cls += 1

        m = len(sub_ids)
        init = np.zeros((m, 2), dtype=np.float64)
        ring1 = [i for i, nid in enumerate(sub_ids) if ego_dist[nid] == 1]
        ring2 = [i for i, nid in enumerate(sub_ids) if ego_dist[nid] == 2]
        for k, i in enumerate(ring1):
            a = 2 * math.pi * k / max(len(ring1), 1)
            init[i] = [0.28 * math.cos(a), 0.28 * math.sin(a)]
        for k, i in enumerate(ring2):
            a = 2 * math.pi * k / max(len(ring2), 1) + 0.2
            init[i] = [0.55 * math.cos(a), 0.55 * math.sin(a)]

        coords = spring_layout(m, edges_pairs, seed=100 + idx * 17, init_pos=init, pin=0, iters=200, min_dist=0.07)
        deg = [0] * m
        for u, v in edges_pairs:
            deg[u] += 1
            deg[v] += 1

        g_nodes = []
        for i, nid in enumerate(sub_ids):
            info = nodes_by_id[nid]
            g_nodes.append({
                "id": nid,
                "x": coords[i][0],
                "y": coords[i][1],
                "label": info["label"],
                "group": info["label_idx"],
                "hop": ego_dist[nid],
                "deg": deg[i],
                "meta": {"active_words": info["active_features"]} if info["active_features"] is not None else {},
            })
        g_edges = [
            {
                "s": u,
                "t": v,
                "same": nodes_by_id[sub_ids[u]]["label_idx"] == nodes_by_id[sub_ids[v]]["label_idx"],
            }
            for u, v in edges_pairs
        ]
        seed_info = nodes_by_id[seed_id]
        homophily = round(same_cls / len(edges_pairs), 3) if edges_pairs else 1.0
        sampled_rows.append({
            "row_idx": seed_info["row_idx"],
            "row": {
                "seed_node": seed_id,
                "label": seed_info["label"],
                "active_words": seed_info["active_features"],
                "neighbors": sorted(adj[seed_id]),
                "_graph": {
                    "nodes": g_nodes,
                    "edges": g_edges,
                    "seed": 0,
                    "directed": False,
                    "stats": {
                        "nodes": m,
                        "edges": len(g_edges),
                        "hops": hops,
                        "homophily": homophily,
                    },
                },
            },
            "truncated_cells": [],
        })

    compact_features = [f for f in features if not (feat_prefix and f["name"].startswith(feat_prefix))]
    if word_cols:
        compact_features.append({
            "name": f"{feat_prefix}0..{len(word_cols) - 1}",
            "type": {"dtype": "bool", "_type": f"BagOfWords({len(word_cols)})"},
        })
    return sampled_rows, compact_features


def _clean_relation(rel: str) -> str:
    """Turn '/film/actor/film./film/performance/film' into a readable short label."""
    parts = [p for p in rel.strip("/").split("/") if p]
    if not parts:
        return rel
    tail = parts[-1].replace("_", " ")
    if len(parts) >= 2 and tail in ("film", "person", "location", "name", "type", "item", "value"):
        prev = parts[-2].split(".")[-1].replace("_", " ")
        return f"{prev}: {tail}" if prev != tail else tail
    return tail


def sample_kg_neighborhoods(
    client: httpx.Client,
    get_fn,
    fetch_rows_fn,
    src: dict,
    gcfg: dict,
    n: int,
    rng: random.Random,
) -> dict:
    """mode='triples': sample entity-centered 1-hop directed neighborhoods from a KG triple list."""
    head = fetch_rows_fn(client, src, 0, 1)
    total = head["num_rows_total"]
    features = [{"name": f["name"], "type": f["type"]} for f in head["features"]]
    text_col = gcfg.get("text_col", "text")
    min_deg = int(gcfg.get("min_degree", 6))
    max_deg = int(gcfg.get("max_degree", 9))

    mid2name: dict[str, str] = {}
    names_file = gcfg.get("entity_names_file")
    if names_file:
        url = f"https://huggingface.co/datasets/{src['hf']}/resolve/main/{names_file}"
        txt = get_fn(client, url).text
        for line in txt.splitlines():
            parts = line.split("\t", 1)
            if len(parts) == 2:
                mid2name[parts[0].strip()] = parts[1].strip().replace("_", " ")

    triples: list[tuple[int, str, str, str]] = []
    triples_file = gcfg.get("triples_file")
    if triples_file:
        # Single HTTP request instead of 40 viewer pages (avoids HF viewer rate-limiting)
        url = f"https://huggingface.co/datasets/{src['hf']}/resolve/main/{triples_file}"
        txt = get_fn(client, url).text
        for idx, line in enumerate(txt.splitlines()):
            parts = line.split("\t")
            if len(parts) == 3:
                h, rel, t = (p.strip() for p in parts)
                if not mid2name or (h in mid2name and t in mid2name):
                    triples.append((idx, h, rel, t))
    else:
        pool_rows = min(int(gcfg.get("pool_rows", 1500)), total)
        page_len = 100
        pages = max(1, pool_rows // page_len)
        for j in range(pages):
            lo = round(total * j / pages)
            hi = round(total * (j + 1) / pages)
            off = rng.randint(lo, max(lo, hi - page_len))
            batch = fetch_rows_fn(client, src, off, min(page_len, total - off))["rows"]
            for r in batch:
                raw = str(r["row"].get(text_col) or "")
                parts = raw.split("\t")
                if len(parts) == 3:
                    h, rel, t = (p.strip() for p in parts)
                    if not mid2name or (h in mid2name and t in mid2name):
                        triples.append((r["row_idx"], h, rel, t))

    by_ent: dict[str, list[tuple[int, str, str, str]]] = defaultdict(list)
    for item in triples:
        _, h, rel, t = item
        if h == t:
            continue
        by_ent[h].append(item)
        by_ent[t].append(item)

    # Prefer entities with concise names and diverse relation types (more legible & informative)
    candidates = []
    for ent, items in by_ent.items():
        name = mid2name.get(ent, ent)
        if len(name) > 28:
            continue
        uniq = list({(h, rel, t): (idx, h, rel, t) for idx, h, rel, t in items}.values())
        if not (min_deg <= len(uniq) <= max_deg):
            continue
        # Keep only one edge per neighbor so spokes don't stack on top of each other
        seen_nbr = set()
        clean = []
        for it in uniq:
            _, h, rel, t = it
            nbr = t if h == ent else h
            if nbr in seen_nbr or len(mid2name.get(nbr, nbr)) > 26:
                continue
            seen_nbr.add(nbr)
            clean.append(it)
        if len(clean) < min_deg:
            continue
        rel_types = {rel for _, _, rel, _ in clean}
        out_cnt = sum(1 for _, h, _, _ in clean if h == ent)
        if out_cnt >= 2 and len(rel_types) >= 4:
            candidates.append((ent, clean))

    rng.shuffle(candidates)
    picked = candidates[:n]

    rows: list[dict] = []
    for ent, ent_triples in picked:
        other_ids = [t if h == ent else h for _, h, _, t in ent_triples]
        all_ents = [ent] + other_ids
        ent_to_i = {e: i for i, e in enumerate(all_ents)}
        m = len(all_ents)

        g_nodes = [{
            "id": ent,
            "x": 0.5,
            "y": 0.5,
            "label": mid2name.get(ent, ent),
            "group": 0,
            "deg": len(ent_triples),
        }]
        k_nbrs = m - 1
        for j, oid in enumerate(other_ids):
            angle = -math.pi / 2 + 2 * math.pi * j / max(k_nbrs, 1)
            x = 0.5 + 0.39 * math.cos(angle)
            y = 0.5 + 0.39 * math.sin(angle)
            g_nodes.append({
                "id": oid,
                "x": round(x, 4),
                "y": round(y, 4),
                "label": mid2name.get(oid, oid),
                "group": 1,
                "deg": 1,
            })

        g_edges = []
        query_idx = 0
        for e_i, (_, h, rel, t) in enumerate(ent_triples):
            if h == ent and query_idx == 0:
                query_idx = e_i
            g_edges.append({
                "s": ent_to_i[h],
                "t": ent_to_i[t],
                "label": _clean_relation(rel),
                "raw_rel": rel,
            })

        first_row_idx = ent_triples[0][0]
        rows.append({
            "row_idx": first_row_idx,
            "row": {
                "entity": mid2name.get(ent, ent),
                "mid": ent,
                "triples": [
                    {
                        "head": mid2name.get(h, h),
                        "relation": rel,
                        "tail": mid2name.get(t, t),
                    }
                    for _, h, rel, t in ent_triples
                ],
                "_graph": {
                    "nodes": g_nodes,
                    "edges": g_edges,
                    "seed": 0,
                    "query_edge": query_idx,
                    "directed": True,
                    "stats": {
                        "nodes": m,
                        "edges": len(g_edges),
                        "relations": len({e["raw_rel"] for e in g_edges}),
                    },
                },
            },
            "truncated_cells": [],
        })

    return {"total": total, "features": features, "rows": rows, "all_rows": None}
