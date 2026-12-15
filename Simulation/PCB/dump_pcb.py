"""Dump the routed OPEN_TEMP board to pcb_geometry.json (read only).

Run with KiCad's own Python, from this folder:
    "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" dump_pcb.py

The board file is only read (never saved). The JSON is the input of
parasitics.py (copper resistance / inductance / coupling for LTspice),
power_map.py (heat sources) and ../OpenFOAM/make_case.py (geometry).
Units: mm. Zone fills are the ones stored in the .kicad_pcb: refill the
zones in KiCad (B) and save before dumping if the routing changed.
"""
import hashlib
import json
import os
import re
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
BOARD = os.path.normpath(os.path.join(HERE, "..", "..", "OPEN_TEMP.kicad_pcb"))
OUT = os.path.join(HERE, "pcb_geometry.json")
MM = 1e-6  # nm -> mm


def pt(v):
    return [round(v.x * MM, 5), round(v.y * MM, 5)]


def polyset(ps):
    """SHAPE_POLY_SET -> [{'outline': [...], 'holes': [[...], ...]}]"""
    out = []
    for i in range(ps.OutlineCount()):
        o = ps.Outline(i)
        holes = []
        for h in range(ps.HoleCount(i)):
            hc = ps.Hole(i, h)
            holes.append([pt(hc.CPoint(j)) for j in range(hc.PointCount())])
        out.append({"outline": [pt(o.CPoint(j)) for j in range(o.PointCount())], "holes": holes})
    return out


def stackup(text):
    """Copper and dielectric layers, top to bottom, from the (stackup ...) block."""
    blk = text[text.find("(stackup"):]
    blk = blk[:blk.find("(copper_finish")]
    layers = []
    for m in re.finditer(r'\(layer "([^"]+)"(.*?)\n\t\t\t\)', blk, re.S):
        name, body = m.group(1), m.group(2)
        typ = re.search(r'\(type "([^"]+)"\)', body)
        th = re.search(r'\(thickness ([\d.]+)\)', body)
        er = re.search(r'\(epsilon_r ([\d.]+)\)', body)
        if typ and th:
            layers.append({"name": name, "type": typ.group(1), "thickness": float(th.group(1)),
                           "epsilon_r": float(er.group(1)) if er else None})
    return layers


def main():
    text = open(BOARD, encoding="utf-8").read()
    b = pcbnew.LoadBoard(BOARD)
    cu = [l for l in range(pcbnew.PCB_LAYER_ID_COUNT) if pcbnew.IsCopperLayer(l) and b.IsLayerEnabled(l)]
    lname = {l: pcbnew.LayerName(l) if hasattr(pcbnew, "LayerName") else b.GetStandardLayerName(l) for l in cu}
    cu.sort(key=lambda l: (l != pcbnew.F_Cu, l == pcbnew.B_Cu, l))

    bb = b.GetBoardEdgesBoundingBox()
    edges = []
    for d in b.GetDrawings():
        if d.GetLayer() != pcbnew.Edge_Cuts:
            continue
        shp = d.GetShapeStr() if hasattr(d, "GetShapeStr") else str(d.GetShape())
        e = {"shape": shp, "start": pt(d.GetStart()), "end": pt(d.GetEnd())}
        if "Arc" in shp or shp == "2":
            e["mid"] = pt(d.GetArcMid())
        edges.append(e)

    fps = []
    for fp in b.GetFootprints():
        side = "B" if fp.IsFlipped() else "F"
        crt = fp.GetCourtyard(pcbnew.B_CrtYd if side == "B" else pcbnew.F_CrtYd)
        cbox = crt.BBox() if crt.OutlineCount() else fp.GetBoundingBox(False)
        pads = []
        for p in fp.Pads():
            layers = [lname[l] for l in cu if p.IsOnLayer(l)]
            pads.append({
                "num": p.GetNumber(), "net": p.GetNetname(), "pos": pt(p.GetPosition()),
                "size": pt(p.GetSize(pcbnew.F_Cu)),
                "rot": round(p.GetOrientationDegrees(), 3), "shape": p.ShapeType(p.GetShape()) if hasattr(p, "ShapeType") else int(p.GetShape()),
                "layers": layers,
                "drill": pt(p.GetDrillSize())[0] if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH else 0.0,
            })
        fps.append({
            "ref": fp.GetReference(), "value": fp.GetValue(), "fpid": str(fp.GetFPID().GetLibItemName()),
            "pos": pt(fp.GetPosition()), "rot": round(fp.GetOrientationDegrees(), 3), "side": side,
            "courtyard": [pt(cbox.GetOrigin()), pt(cbox.GetEnd())], "pads": pads,
        })

    segs, arcs, vias = [], [], []
    for t in b.GetTracks():
        c = t.GetClass()
        if c == "PCB_VIA":
            vias.append({"pos": pt(t.GetPosition()), "d": round(t.GetWidth(pcbnew.F_Cu) * MM, 4),
                         "drill": round(t.GetDrillValue() * MM, 4), "net": t.GetNetname(),
                         "top": lname[t.TopLayer()], "bottom": lname[t.BottomLayer()]})
        elif c == "PCB_ARC":
            arcs.append({"start": pt(t.GetStart()), "mid": pt(t.GetMid()), "end": pt(t.GetEnd()),
                         "w": round(t.GetWidth() * MM, 4), "layer": lname[t.GetLayer()], "net": t.GetNetname()})
        else:
            segs.append({"start": pt(t.GetStart()), "end": pt(t.GetEnd()), "w": round(t.GetWidth() * MM, 4),
                         "layer": lname[t.GetLayer()], "net": t.GetNetname()})

    zones = []
    for z in b.Zones():
        if z.GetIsRuleArea():
            continue
        fills = {}
        for l in cu:
            if z.IsOnLayer(l) and z.HasFilledPolysForLayer(l):
                ps = z.GetFilledPolysList(l)
                if ps.OutlineCount():
                    fills[lname[l]] = polyset(ps)
        zones.append({"name": z.GetZoneName(), "net": z.GetNetname(), "priority": z.GetAssignedPriority(),
                      "fills": fills})

    data = {
        "board": os.path.basename(BOARD),
        "sha256": hashlib.sha256(open(BOARD, "rb").read()).hexdigest(),
        "copper_layers": [lname[l] for l in cu],
        "layer_user_names": {lname[l]: b.GetLayerName(l) for l in cu},
        "stackup": stackup(text),
        "bbox": [pt(bb.GetOrigin()), pt(bb.GetEnd())],
        "edges": edges, "footprints": fps, "segments": segs, "arcs": arcs, "vias": vias, "zones": zones,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=0, ensure_ascii=False)
    print(f"{OUT}: {len(fps)} footprints, {len(segs)} segments, {len(arcs)} arcs, {len(vias)} vias, "
          f"{len(zones)} zones, bbox {data['bbox']}")


if __name__ == "__main__":
    main()
