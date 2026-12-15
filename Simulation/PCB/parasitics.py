"""Copper parasitics of the routed OPEN_TEMP board, for the post-layout LTspice decks.

Usage (from this folder, after dump_pcb.py):
    python parasitics.py                 # all nets
    python parasitics.py --nets VEXC GND # only these nets (quick look)

Input : pcb_geometry.json (dump_pcb.py, read from the .kicad_pcb).
Output: parasitics.json             resistance / inductance networks, couplings, copper coverage
        ../LTspice/pcb_parasitics.lib  one .subckt per net (ports = pads, named REF_PIN)

Model (DC resistance, exact within the assumptions):
  - tracks: 1-D resistors, R = rho * length / (width * thickness)
  - pads and zone fills: square grid of copper cells, one sheet square per neighbour pair
  - vias and plated holes: barrel resistor between consecutive copper layers
  - the network of each net is reduced to its pads (Kron reduction): the .subckt holds one
    resistor between every pair of pads, so currents split as on the real board
  copper resistivity 1.72e-8 ohm.m (20 C), via plating 20 um (assumption, JLCPCB gives no figure),
  layer thicknesses from the board stack-up.
Inductance (power nets, for AC decks, estimate +-30 %): partial loop inductance over the nearest
  GND plane: sheet mu0 * d per square, microstrip formula for tracks, 0.2*h*(ln(4h/d)+1) nH per via.
  The .subckt puts each branch R in series with the branch L of a separate reduction (approximation).
Coupling capacitance (estimate +-50 %):
  - same-layer tracks of two nets: C' = C0' / (1 + (D/H)^2) per length, D centre distance, H height
    over the plane (Johnson & Graham), C0' from the microstrip Z0
  - tracks running next to a fill of another net (same formula, D = gap + track width)
  - broadside overlaps between B.Cu and In2.Cu (parallel plate, 0.21 mm prepreg)
"""
import argparse
import datetime
import json
import math
import os
import re
import sys
import time

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from matplotlib.path import Path
from scipy import ndimage
from scipy.sparse.csgraph import connected_components

HERE = os.path.dirname(os.path.abspath(__file__))
GEO = os.path.join(HERE, "pcb_geometry.json")
OUT_JSON = os.path.join(HERE, "parasitics.json")
OUT_LIB = os.path.normpath(os.path.join(HERE, "..", "LTspice", "pcb_parasitics.lib"))

RHO = 1.72e-5            # ohm.mm, copper at 20 C
PLATING = 0.020          # mm, via barrel copper (assumption)
MU0 = 4e-10 * math.pi    # H/mm
EPS0 = 8.854e-15         # F/mm
C0 = 2.998e11            # mm/s
POWER_NETS = ("+3V3_J9", "+3V3_FB", "+3.3V", "+3.0VA", "VEXC", "Net-(IC1-REGCAPA)", "Net-(IC1-REGCAPD)",
              "Net-(IC1-REFIN1(+))")


# ------------------------------------------------------------------ geometry helpers
def short(net):
    return net.split("/")[-1]


def safe(name):
    s = re.sub(r"[^A-Za-z0-9]+", "_", short(name)).strip("_")
    return s or "NONET"


def pad_mask(X, Y, pad, grow=0.0):
    """Cells of the grid X, Y covered by the pad (rect, roundrect, circle, oval)."""
    px, py = pad["pos"]
    sx, sy = pad["size"][0] + 2 * grow, pad["size"][1] + 2 * grow
    a = math.radians(pad["rot"])
    c, s = math.cos(a), math.sin(a)
    dx, dy = X - px, Y - py
    u = dx * c - dy * s
    v = dx * s + dy * c
    shape = pad["shape"]
    if shape == 0:                                   # circle
        return dx * dx + dy * dy <= (sx / 2) ** 2
    if shape == 2:                                   # oval: stadium
        if sx >= sy:
            r, half = sy / 2, (sx - sy) / 2
            return (np.clip(np.abs(u) - half, 0, None) ** 2 + v * v) <= r * r
        r, half = sx / 2, (sy - sx) / 2
        return (u * u + np.clip(np.abs(v) - half, 0, None) ** 2) <= r * r
    return (np.abs(u) <= sx / 2) & (np.abs(v) <= sy / 2)


def seg_dist(X, Y, a, b):
    """Distance from points X, Y to the segment a-b."""
    ax, ay = a
    bx, by = b
    vx, vy = bx - ax, by - ay
    L2 = vx * vx + vy * vy
    if L2 == 0:
        return np.hypot(X - ax, Y - ay)
    t = np.clip(((X - ax) * vx + (Y - ay) * vy) / L2, 0, 1)
    return np.hypot(X - (ax + t * vx), Y - (ay + t * vy))


class Grid:
    def __init__(self, x0, y0, x1, y1, h):
        self.h = h
        self.x0 = math.floor(x0 / h) * h
        self.y0 = math.floor(y0 / h) * h
        self.nx = int(math.ceil((x1 - self.x0) / h)) + 1
        self.ny = int(math.ceil((y1 - self.y0) / h)) + 1

    def sub(self, x0, y0, x1, y1):
        """Index window and cell-centre coordinates covering a box."""
        i0 = max(0, int((x0 - self.x0) / self.h) - 1)
        i1 = min(self.nx, int((x1 - self.x0) / self.h) + 2)
        j0 = max(0, int((y0 - self.y0) / self.h) - 1)
        j1 = min(self.ny, int((y1 - self.y0) / self.h) + 2)
        xs = self.x0 + (np.arange(i0, i1) + 0.5) * self.h
        ys = self.y0 + (np.arange(j0, j1) + 0.5) * self.h
        X, Y = np.meshgrid(xs, ys)
        return (slice(j0, j1), slice(i0, i1)), X, Y

    def cell(self, x, y):
        return int((y - self.y0) / self.h), int((x - self.x0) / self.h)

    def paint_poly(self, m, pts):
        pts = np.asarray(pts)
        (sl, X, Y) = self.sub(pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max())
        ins = Path(pts).contains_points(np.c_[X.ravel(), Y.ravel()]).reshape(X.shape)
        m[sl] |= ins
        return ins

    def paint_pad(self, m, pad):
        r = max(pad["size"]) / 2 * 1.5
        (sl, X, Y) = self.sub(pad["pos"][0] - r, pad["pos"][1] - r, pad["pos"][0] + r, pad["pos"][1] + r)
        m[sl] |= pad_mask(X, Y, pad)
        j, i = self.cell(*pad["pos"])
        if 0 <= j < self.ny and 0 <= i < self.nx:
            m[j, i] = True                      # pads smaller than a cell keep their centre cell

    def paint_seg(self, m, a, b, w):
        r = w / 2
        (sl, X, Y) = self.sub(min(a[0], b[0]) - r, min(a[1], b[1]) - r, max(a[0], b[0]) + r, max(a[1], b[1]) + r)
        m[sl] |= seg_dist(X, Y, a, b) <= r


# ------------------------------------------------------------------ board model
class Board:
    def __init__(self, geo):
        self.geo = geo
        self.layers = geo["copper_layers"]                       # F.Cu, In1.Cu, In2.Cu, B.Cu
        st = [l for l in geo["stackup"] if l["type"] in ("copper", "core", "prepreg")]
        z, self.z, self.t, self.er = 0.0, {}, {}, {}
        prev = None
        for l in st:
            if l["type"] == "copper":
                self.z[l["name"]] = z + l["thickness"] / 2
                self.t[l["name"]] = l["thickness"]
                if prev:
                    self.er[(prev, l["name"])] = er
                prev = l["name"]
            else:
                er = l["epsilon_r"] or 4.4
            z += l["thickness"]
        self.thickness = z
        # distance to the reference plane used for inductance and microstrip formulas
        self.href = {"F.Cu": self.z["In1.Cu"] - self.z["F.Cu"], "In1.Cu": None,
                     "In2.Cu": self.z["In2.Cu"] - self.z["In1.Cu"], "B.Cu": self.z["B.Cu"] - self.z["In2.Cu"]}
        self.pads = []
        for fp in geo["footprints"]:
            for p in fp["pads"]:
                if p["net"] and p["layers"]:
                    q = dict(p)
                    q["ref"] = fp["ref"]
                    self.pads.append(q)
        self.nets = sorted({p["net"] for p in self.pads} | {s["net"] for s in geo["segments"]} |
                           {v["net"] for v in geo["vias"]} | {z["net"] for z in geo["zones"]})
        self.nets = [n for n in self.nets if n]

    def sheet(self, layer):
        return RHO / self.t[layer]

    def layer_span(self, top, bottom):
        i0, i1 = self.layers.index(top), self.layers.index(bottom)
        return self.layers[min(i0, i1):max(i0, i1) + 1]


def microstrip_L(w, h):
    """Inductance per mm of a track over a plane (Wheeler / Hammerstad, air Z0 / c)."""
    r = w / h
    if r < 1:
        return MU0 / (2 * math.pi) * math.log(8 / r + r / 4)
    return MU0 / (r + 1.393 + 0.667 * math.log(r + 1.444))


def microstrip_C(w, h, er):
    """Capacitance per mm of a microstrip (Hammerstad)."""
    r = w / h
    ee = (er + 1) / 2 + (er - 1) / 2 / math.sqrt(1 + 12 / r)
    if r < 1:
        z0 = 60 / math.sqrt(ee) * math.log(8 / r + r / 4)
    else:
        z0 = 120 * math.pi / math.sqrt(ee) / (r + 1.393 + 0.667 * math.log(r + 1.444))
    return math.sqrt(ee) / (C0 * z0)


def via_L(hh, d):
    """Partial inductance of a via barrel of length hh and diameter d (mm), in H."""
    return 0.2e-9 * hh * (math.log(4 * hh / d) + 1)


# ------------------------------------------------------------------ one net
def extract_net(B, net, h=None, inductance=False):
    geo = B.geo
    segs = [s for s in geo["segments"] if s["net"] == net]
    vias = [v for v in geo["vias"] if v["net"] == net]
    pads = [p for p in B.pads if p["net"] == net]
    fills = [(L, poly) for z in geo["zones"] if z["net"] == net for L, polys in z["fills"].items() for poly in polys]
    if len({(p["ref"], p["num"]) for p in pads}) < 2:
        return None
    pts = [p["pos"] for p in pads] + [s["start"] for s in segs] + [s["end"] for s in segs] + [v["pos"] for v in vias]
    for _, poly in fills:
        pts += poly["outline"]
    pts = np.asarray(pts)
    x0, y0 = pts.min(0) - 1.5
    x1, y1 = pts.max(0) + 1.5
    def shoelace(q):
        q = np.asarray(q)
        return abs(float(np.dot(q[:, 0], np.roll(q[:, 1], -1)) - np.dot(q[:, 1], np.roll(q[:, 0], -1)))) / 2
    area = sum(shoelace(p["outline"]) for _, p in fills)
    if h is None:
        h = 0.2 if net == "GND" else max(0.05, round(math.sqrt(area / 120000), 3) if area else 0.05)
    G = Grid(x0, y0, x1, y1, h)

    # --- raster copper (fills + pads) per layer
    cu = {L: np.zeros((G.ny, G.nx), bool) for L in B.layers}
    for L, poly in fills:
        G.paint_poly(cu[L], poly["outline"])
        for hole in poly["holes"]:
            tmp = np.zeros_like(cu[L])
            G.paint_poly(tmp, hole)
            cu[L] &= ~tmp
    for p in pads:
        for L in p["layers"]:
            G.paint_pad(cu[L], p)
    for v in vias:                               # annular rings: tracks may end anywhere on them
        for L in B.layer_span(v["top"], v["bottom"]):
            G.paint_pad(cu[L], {"pos": v["pos"], "size": [v["d"], v["d"]], "rot": 0, "shape": 0})
    ids = {}
    n = 0
    for L in B.layers:
        a = -np.ones((G.ny, G.nx), np.int64)
        k = int(cu[L].sum())
        a[cu[L]] = np.arange(n, n + k)
        ids[L] = a
        n += k
    edges = []                                   # (a, b, R, L)
    for L in B.layers:
        a = ids[L]
        rs = B.sheet(L)
        ls = MU0 * B.href[L] if B.href[L] else 0.0
        for da, db in ((a[:, :-1], a[:, 1:]), (a[:-1, :], a[1:, :])):
            m = (da >= 0) & (db >= 0)
            e = np.c_[da[m], db[m]]
            edges.append((e, rs, ls))
    grid_edges = edges
    pt_nodes = {}
    extra = []                                   # (a, b, R, L)

    def node_at(x, y, L, reach=0.0):
        j, i = G.cell(x, y)
        if 0 <= j < G.ny and 0 <= i < G.nx and ids[L][j, i] >= 0:
            return ids[L][j, i]
        if reach > 0:                            # track end touching a pad or a fill edge
            r = int(math.ceil(reach / G.h)) + 1
            best = None
            for jj in range(max(0, j - r), min(G.ny, j + r + 1)):
                for ii in range(max(0, i - r), min(G.nx, i + r + 1)):
                    if ids[L][jj, ii] >= 0:
                        d = math.hypot(G.x0 + (ii + 0.5) * G.h - x, G.y0 + (jj + 0.5) * G.h - y)
                        if d <= reach + G.h * 0.71 and (best is None or d < best[0]):
                            best = (d, ids[L][jj, ii])
            if best:
                return best[1]
        key = (L, round(x, 3), round(y, 3))
        nonlocal n
        if key not in pt_nodes:
            pt_nodes[key] = n
            n += 1
        return pt_nodes[key]

    # --- split tracks where another track of the net ends on them (T junctions)
    cuts = {i: [] for i in range(len(segs))}
    # (layer, point, extra reach): track ends and vias on the track, and pads the track runs through
    ends = [(s["layer"], s["start"], 0.0) for s in segs] + [(s["layer"], s["end"], 0.0) for s in segs] + \
           [(L, v["pos"], 0.0) for v in vias for L in B.layer_span(v["top"], v["bottom"])] + \
           [(L, p["pos"], min(p["size"]) / 2) for p in pads for L in p["layers"]]
    for i, s in enumerate(segs):
        a, b = np.asarray(s["start"]), np.asarray(s["end"])
        ab = b - a
        L2 = float(ab @ ab)
        if L2 == 0:
            continue
        for L, p, reach in ends:
            if L != s["layer"]:
                continue
            p = np.asarray(p)
            t = float((p - a) @ ab) / L2
            if 1e-6 < t < 1 - 1e-6 and np.linalg.norm(a + t * ab - p) <= s["w"] / 2 + reach + 1e-4:
                cuts[i].append(t)
    for i, s in enumerate(segs):
        a, b = np.asarray(s["start"]), np.asarray(s["end"])
        ts = [0.0] + sorted(set(round(t, 9) for t in cuts[i])) + [1.0]
        L = s["layer"]
        lpm = microstrip_L(s["w"], B.href[L]) if B.href[L] else 0.0
        for t0, t1 in zip(ts[:-1], ts[1:]):
            p0, p1 = a + t0 * (b - a), a + t1 * (b - a)
            ln = float(np.linalg.norm(p1 - p0))
            n0 = node_at(*p0, L, reach=s["w"] / 2)
            n1 = node_at(*p1, L, reach=s["w"] / 2)
            if n0 != n1:
                extra.append((n0, n1, B.sheet(L) * max(ln, 1e-4) / s["w"], lpm * max(ln, 1e-4)))

    # --- vias and plated pads: barrel between consecutive layers
    barrels = [(v["pos"], v["drill"], B.layer_span(v["top"], v["bottom"])) for v in vias]
    barrels += [(p["pos"], p["drill"], [L for L in B.layers if L in p["layers"]]) for p in pads if p["drill"] > 0]
    for pos, drill, span in barrels:
        for L0, L1 in zip(span[:-1], span[1:]):
            hh = abs(B.z[L1] - B.z[L0])
            n0, n1 = node_at(*pos, L0), node_at(*pos, L1)
            extra.append((n0, n1, RHO * hh / (math.pi * drill * PLATING), via_L(hh, drill)))

    # --- terminals: one per (ref, pad number); pads with the same number are one piece of copper
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    term = {}
    for p in pads:
        L = p["layers"][0]
        k = node_at(*p["pos"], L)
        name = f"{p['ref']}_{p['num']}"
        if name in term:
            ra, rb = find(term[name]), find(k)
            if ra != rb:
                parent[rb] = ra
        else:
            term[name] = k
    n = len(parent)

    # --- assemble the two Laplacians
    rows, cols, gR, gL = [], [], [], []
    for e, rs, ls in grid_edges:
        if len(e):
            rows.append(e[:, 0]); cols.append(e[:, 1])
            gR.append(np.full(len(e), 1 / rs)); gL.append(np.full(len(e), 1 / ls if ls else 0.0))
    if extra:
        ex = np.asarray(extra, float)
        rows.append(ex[:, 0].astype(np.int64)); cols.append(ex[:, 1].astype(np.int64))
        gR.append(1 / ex[:, 2]); gL.append(np.where(ex[:, 3] > 0, 1 / np.maximum(ex[:, 3], 1e-30), 0.0))
    rows = np.concatenate(rows); cols = np.concatenate(cols)
    rmap = np.array([find(i) for i in range(n)])
    rows, cols = rmap[rows], rmap[cols]
    keep = rows != cols
    rows, cols = rows[keep], cols[keep]
    gR = np.concatenate(gR)[keep]; gL = np.concatenate(gL)[keep]
    tnames = sorted(term, key=lambda s: (re.sub(r"\d+", "", s), [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", s)]))
    tnodes = [find(term[t]) for t in tnames]

    A = sp.coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n)).tocsr()
    ncomp, lab = connected_components(A, directed=False)
    tcomp = {lab[t] for t in tnodes}
    split = len(tcomp) > 1
    alive = np.isin(lab, list(tcomp))
    idx = -np.ones(n, np.int64)
    idx[alive] = np.arange(int(alive.sum()))
    m = idx[rows] >= 0
    rows, cols, gR, gL = idx[rows[m]], idx[cols[m]], gR[m], gL[m]
    N = int(alive.sum())
    T = idx[np.asarray(tnodes)]
    uniqT = sorted(set(T.tolist()))

    def kron(g):
        Lp = sp.coo_matrix((np.r_[-g, -g], (np.r_[rows, cols], np.r_[cols, rows])), shape=(N, N)).tocsr()
        Lp = Lp + sp.diags(-np.asarray(Lp.sum(1)).ravel())
        I = np.setdiff1d(np.arange(N), uniqT)
        Gtt = Lp[uniqT][:, uniqT].toarray()
        if len(I) == 0:
            return Gtt
        Gii = Lp[I][:, I].tocsc()
        Git = Lp[I][:, uniqT].toarray()
        lu = spla.splu(Gii + sp.identity(len(I)) * 1e-12 * abs(Gii.diagonal()).max())
        X = np.column_stack([lu.solve(Git[:, k]) for k in range(len(uniqT))])
        return Gtt - Git.T @ X

    t0 = time.time()
    Gred = kron(gR)
    Lred = kron(gL) if inductance and net != "GND" and gL.any() else None
    pos = {t: k for k, t in enumerate(uniqT)}
    branches = []
    k = len(uniqT)
    for a in range(k):
        rowmax = max(-Gred[a, b] for b in range(k) if b != a) if k > 1 else 0
        for b in range(a + 1, k):
            g = -Gred[a, b]
            if g <= 1e-9 * max(rowmax, 1e-30) or g <= 0:
                continue
            br = {"a": a, "b": b, "R": 1 / g}
            if Lred is not None and -Lred[a, b] > 0:
                br["L"] = 1 / -Lred[a, b]
            branches.append(br)
    # effective resistance between terminals (pseudo-inverse of the reduced Laplacian)
    Gp = np.linalg.pinv(Gred)
    def reff(a, b):
        return float(Gp[a, a] + Gp[b, b] - 2 * Gp[a, b])
    ports = {}
    for name, t in zip(tnames, T):
        ports[name] = pos[int(t)]
    groups = {}
    for name, kk in ports.items():
        groups.setdefault(kk, []).append(name)
    res = {
        "net": net, "grid_mm": h, "nodes": N, "terminals": tnames, "port_of": ports,
        "node_names": [sorted(groups[kk])[0] for kk in range(k)],
        "branches": branches, "split": split, "seconds": round(time.time() - t0, 2),
        "reff": {}, "copper_mm2": {L: round(float(cu[L].sum()) * h * h, 2) for L in B.layers if cu[L].any()},
    }
    names = res["node_names"]
    for a in range(k):
        for b in range(a + 1, k):
            res["reff"][f"{names[a]}|{names[b]}"] = reff(a, b)
    return res


# ------------------------------------------------------------------ couplings
def couplings(B, h=0.05):
    geo = B.geo
    out = {}

    def add(n1, n2, c, kind):
        if n1 == n2 or not n1 or not n2 or c <= 0:
            return
        key = tuple(sorted((n1, n2)))
        d = out.setdefault(key, {"C": 0.0, "kinds": {}})
        d["C"] += c
        d["kinds"][kind] = d["kinds"].get(kind, 0.0) + c

    # same-layer parallel tracks
    segs = [s for s in geo["segments"] if s["layer"] in ("F.Cu", "B.Cu", "In2.Cu")]
    for i, s1 in enumerate(segs):
        a1, b1 = np.asarray(s1["start"]), np.asarray(s1["end"])
        d1 = b1 - a1
        l1 = np.linalg.norm(d1)
        if l1 < 1e-3:
            continue
        u1 = d1 / l1
        H = B.href[s1["layer"]]
        er = 4.4
        for s2 in segs[i + 1:]:
            if s2["layer"] != s1["layer"] or s2["net"] == s1["net"]:
                continue
            a2, b2 = np.asarray(s2["start"]), np.asarray(s2["end"])
            d2 = b2 - a2
            l2 = np.linalg.norm(d2)
            if l2 < 1e-3 or abs(float(u1 @ (d2 / l2))) < math.cos(math.radians(15)):
                continue
            # overlap of the projections on s1, distance between the centre lines
            t2a, t2b = sorted((float((a2 - a1) @ u1), float((b2 - a1) @ u1)))
            ov = min(l1, t2b) - max(0.0, t2a)
            if ov <= 0.05:
                continue
            mid = a1 + u1 * (max(0.0, t2a) + ov / 2)
            D = float(seg_dist(np.array([mid[0]]), np.array([mid[1]]), a2, b2)[0])
            gap = D - (s1["w"] + s2["w"]) / 2
            if gap > 1.0 or gap < 0:
                continue
            c0 = microstrip_C((s1["w"] + s2["w"]) / 2, H, er)
            add(s1["net"], s2["net"], c0 / (1 + (D / H) ** 2) * ov, "parallel tracks")

    # rasters per layer and net (fills + pads + tracks) on the board box
    (bx0, by0), (bx1, by1) = geo["bbox"]
    G = Grid(bx0, by0, bx1, by1, h)
    ras = {L: {} for L in B.layers}

    def r(L, net):
        if net not in ras[L]:
            ras[L][net] = np.zeros((G.ny, G.nx), bool)
        return ras[L][net]
    for z in geo["zones"]:
        for L, polys in z["fills"].items():
            for poly in polys:
                G.paint_poly(r(L, z["net"]), poly["outline"])
    for p in B.pads:
        for L in p["layers"]:
            G.paint_pad(r(L, p["net"]), p)
    for s in geo["segments"]:
        G.paint_seg(r(s["layer"], s["net"]), s["start"], s["end"], s["w"])
    for v in geo["vias"]:
        for L in B.layer_span(v["top"], v["bottom"]):
            G.paint_pad(r(L, v["net"]), {"pos": v["pos"], "size": [v["d"], v["d"]], "rot": 0, "shape": 0})

    # tracks next to fills of other nets (same layer)
    fillnets = {(L, z["net"]) for z in geo["zones"] for L in z["fills"]}
    edt = {}
    for (L, net) in fillnets:
        if net == "GND":
            continue
        zm = np.zeros((G.ny, G.nx), bool)
        for z in geo["zones"]:
            if z["net"] == net:
                for poly in z["fills"].get(L, []):
                    G.paint_poly(zm, poly["outline"])
        edt[(L, net)] = ndimage.distance_transform_edt(~zm) * h
    for s in geo["segments"]:
        L = s["layer"]
        H = B.href[L]
        if not H:
            continue
        a, b = np.asarray(s["start"]), np.asarray(s["end"])
        ln = float(np.linalg.norm(b - a))
        if ln < 1e-3:
            continue
        npts = max(2, int(ln / 0.1))
        ts = (np.arange(npts) + 0.5) / npts
        P = a[None, :] + ts[:, None] * (b - a)[None, :]
        j = ((P[:, 1] - G.y0) / h).astype(int).clip(0, G.ny - 1)
        i = ((P[:, 0] - G.x0) / h).astype(int).clip(0, G.nx - 1)
        c0 = microstrip_C(s["w"], H, 4.4)
        for (LL, net), dist in edt.items():
            if LL != L or net == s["net"]:
                continue
            gap = dist[j, i] - s["w"] / 2
            ok = (gap > 0) & (gap < 1.0)
            if ok.any():
                D = gap[ok] + s["w"]
                add(s["net"], net, float((c0 / (1 + (D / H) ** 2)).sum() * ln / npts), "track next to fill")

    # broadside: B.Cu over In2.Cu (0.21 mm prepreg)
    d = B.z["B.Cu"] - B.z["In2.Cu"] - (B.t["B.Cu"] + B.t["In2.Cu"]) / 2
    er = B.er.get(("In2.Cu", "B.Cu"), 4.4)
    for n1, m1 in ras["B.Cu"].items():
        for n2, m2 in ras["In2.Cu"].items():
            if n1 == n2 or "GND" in (n1, n2):
                continue
            ov = int((m1 & m2).sum())
            if ov:
                add(n1, n2, EPS0 * er * ov * h * h / d, "B.Cu over In2.Cu")

    cov = {}
    (bx0, by0), (bx1, by1) = geo["bbox"]
    for L in B.layers:
        allm = np.zeros((G.ny, G.nx), bool)
        for m in ras[L].values():
            allm |= m
        cov[L] = round(float(allm.sum()) * h * h / ((bx1 - bx0) * (by1 - by0)), 4)
    lst = [{"a": k[0], "b": k[1], "C_pF": round(v["C"] * 1e12, 5),
            "kinds": {kk: round(vv * 1e12, 5) for kk, vv in v["kinds"].items()}} for k, v in out.items()]
    lst.sort(key=lambda x: -x["C_pF"])
    return lst, cov


# ------------------------------------------------------------------ outputs
def write_lib(geo, nets, path):
    L = [f"* OPEN_TEMP - copper parasitics of the routed board ({geo['board']}, sha256 {geo['sha256'][:12]})",
         f"* Generated by Simulation/PCB/parasitics.py on {datetime.date.today()}. Do not edit by hand.",
         "* PCB_<net>  : DC resistance between the pads of the net (ports REF_PIN), Kron-reduced.",
         "* PCBL_<net> : same, each branch in series with its loop inductance (power nets, AC decks).",
         "* Parameter k scales the copper: 0 = ideal copper (pre-layout, 1 uohm), 1 = extracted at 20 C.",
         ""]
    for r in nets:
        if r is None:
            continue
        ports = r["node_names"]
        alias = {}
        for name, k in r["port_of"].items():
            if name != ports[k]:
                alias[name] = ports[k]
        for kind in ("PCB", "PCBL"):
            if kind == "PCBL" and not any("L" in b for b in r["branches"]):
                continue
            L.append(f"* {r['net']}: {len(ports)} pads, {len(r['branches'])} branches, grid {r['grid_mm']} mm"
                     + (f"; pads on one copper piece: {alias}" if alias and kind == 'PCB' else ""))
            L.append(f".subckt {kind}_{safe(r['net'])} " + " ".join(ports) + " params: k=1")
            for i, b in enumerate(r["branches"]):
                a, c = ports[b["a"]], ports[b["b"]]
                if kind == "PCB" or "L" not in b:
                    L.append(f"R{i} {a} {c} {{100u+k*{b['R']:.6g}}}")
                else:
                    L.append(f"R{i} {a} m{i} {{100u+k*{b['R']:.6g}}}")
                    L.append(f"L{i} m{i} {c} {{1p+k*{b['L']:.6g}}}")
            L.append(".ends")
            L.append("")
    with open(path, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(L))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nets", nargs="*")
    ap.add_argument("--h", type=float, help="grid step in mm (default: 0.2 for GND, 0.05+ for others)")
    ap.add_argument("--no-coupling", action="store_true")
    args = ap.parse_args()
    geo = json.load(open(GEO, encoding="utf-8"))
    B = Board(geo)
    nets = args.nets or B.nets
    res = []
    for net in nets:
        full = next((n for n in B.nets if n == net or short(n) == net), None)
        if not full:
            print(f"  {net}: not on the board")
            continue
        r = extract_net(B, full, h=args.h, inductance=short(full) in POWER_NETS)
        if r is None:
            continue
        res.append(r)
        flag = "  NOT CONNECTED (several copper pieces)" if r["split"] else ""
        print(f"  {short(full):28s} {len(r['node_names']):3d} ports {r['nodes']:7d} nodes  grid {r['grid_mm']} mm"
              f"  {r['seconds']} s{flag}", flush=True)
    data = {"board": geo["board"], "sha256": geo["sha256"], "date": str(datetime.date.today()),
            "assumptions": {"rho_ohm_mm": RHO, "via_plating_mm": PLATING, "copper_mm": B.t,
                            "plane_distance_mm": B.href},
            "nets": res}
    if not args.no_coupling and not args.nets:
        t0 = time.time()
        data["couplings"], data["coverage"] = couplings(B)
        print(f"  couplings: {len(data['couplings'])} net pairs ({time.time() - t0:.1f} s); copper coverage {data['coverage']}")
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    if not args.nets:
        write_lib(geo, res, OUT_LIB)
        print("written:", OUT_JSON, OUT_LIB)
    else:
        print("written:", OUT_JSON, "(subset, library not rewritten)")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
