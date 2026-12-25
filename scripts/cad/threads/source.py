"""Re-establish ML-01 screw axes and thread candidates from source BReps."""

import csv
import hashlib
import json
from pathlib import Path
import re
import sys

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder
from OCP.TDF import TDF_Label, TDF_LabelSequence
from OCP.TopAbs import TopAbs_REVERSED

from geometry import P, items, solid

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/cad"))
from export_assembly import bbox, label_entry, load_xcaf, matrix, stable  # noqa: E402

SRC = ROOT / "assets/source-originals/ml01-zweigesicht.stp"
CSV = ROOT.parent / "atelier/artifacts/thread-study/screw-bores.csv"
BASE = ROOT / "explorer/public/models"
AUDIT = ROOT / "artifacts/thread-study"
OUT = ROOT / "assets/generated/threaded"
HASH = "f34148903818c273e20deeb0e70d3dc7782e08a413bc0e420f30d8c209aa4a2b"
NEIGHBORS = ("55.1", "55.2", "30.1", "31", "47", "53", "66", "69.3", "58.1")
MANIFEST = json.loads((BASE / "assembly-manifest.json").read_text())
INSTANCES = {i["id"]: i for i in MANIFEST["instances"]}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, allow_nan=False, ensure_ascii=False) + "\n")


def number(i):
    return int(INSTANCES[i]["definitionId"].split("_")[-1])


def short(i):
    return ".".join(s.split("_")[-1] for s in i.split("__")[2:])


def world(i):
    return np.asarray(INSTANCES[i]["worldTransform"])


def traversal(path):
    """Match by child path even if a variant shifted the generated XCAF labels."""
    doc, tool = load_xcaf(path)
    children = {}
    for i, record in INSTANCES.items():
        children.setdefault(record["parentId"], []).append(i)
    found = {}

    def visit(labels, parent, transform, trail):
        keys = children.get(parent, [])
        assert labels.Length() == len(keys), (parent, labels.Length(), len(keys))
        for index, key in enumerate(keys, 1):
            label = labels.Value(index)
            ref = TDF_Label()
            if not tool.GetReferredShape_s(label, ref):
                ref = label
            loc = np.array(matrix(tool.GetLocation_s(label)))
            pose = transform @ loc
            actual = stable("/".join(trail + [label_entry(label)]))
            if path == SRC:
                assert (
                    actual == key
                    and stable(label_entry(ref), "d_") == INSTANCES[key]["definitionId"]
                )
            error = float(abs(world(key) - pose).max())
            assert error < 1e-8 and np.allclose(
                loc, INSTANCES[key]["localTransform"], atol=1e-9, rtol=0
            )
            assert tool.IsAssembly_s(ref) == INSTANCES[key]["isAssembly"]
            found[key] = (ref, actual, error)
            if INSTANCES[key]["isAssembly"]:
                sub = TDF_LabelSequence()
                tool.GetComponents_s(ref, sub, False)
                visit(sub, key, pose, trail + [label_entry(label)])

    roots = TDF_LabelSequence()
    tool.GetFreeShapes(roots)
    visit(roots, None, np.eye(4), [])
    assert set(found) == set(INSTANCES)
    return doc, tool, found


def candidates(tool, found):
    cylinders = []
    screws = {}
    for i, (ref, _, _) in found.items():
        if INSTANCES[i]["isAssembly"]:
            continue
        shape = tool.GetShape_s(ref)
        m = world(i)
        screw = i.startswith("p_0_1_1_1__0_1_1_1_4__") and INSTANCES[i]["name"].startswith("010-")
        for n, face in enumerate(items(shape), 1):
            surf = BRepAdaptor_Surface(face)
            if surf.GetType() not in (GeomAbs_Cylinder, GeomAbs_Cone):
                continue
            cyl = surf.GetType() == GeomAbs_Cylinder
            surface = surf.Cylinder() if cyl else surf.Cone()
            axis = m[:3, :3] @ surface.Axis().Direction().Coord()
            origin = (m @ [*surface.Location().Coord(), 1])[:3]
            u, v, lo, hi = BRepTools.UVBounds_s(face)
            ends = np.array([surf.Value(0, t).Coord() for t in (lo, hi)])
            inside = face.Orientation() == TopAbs_REVERSED
            if screw and cyl and not inside and abs(axis @ m[:3, 2]) > 0.99999999:
                diameter = round(surface.Radius() * 2, 8)
                nominal = int(re.search(r" s(\d+)x", INSTANCES[i]["name"])[1]) / 100
                if diameter == nominal and abs(v - u - 2 * np.pi) < 1e-6:
                    assert i not in screws
                    solid(shape)
                    screws[i] = dict(
                        key=short(i),
                        screw=i,
                        design=number(i),
                        face=n,
                        shank=sorted(ends[:, 2]),
                        diameter=diameter,
                        axis=m[:3, 2].tolist(),
                        tip=bbox(shape)[0, 2],
                    )
            cylinders.append((i, n, axis, origin, ends @ m[:3, :3].T + m[:3, 3], inside, cyl))
    assert len(screws) == 49 and len({j["design"] for j in screws.values()}) == 20
    axes = np.array([c[2] for c in cylinders])
    origins = np.array([c[3] for c in cylinders])
    hypothesis = {}
    if CSV.is_file():
        with CSV.open() as stream:
            hypothesis = {row["screw_occurrence_id"]: row for row in csv.DictReader(stream)}
        assert screws.keys() == hypothesis.keys()
    for i, j in screws.items():
        m = world(i)
        axis, point = m[:3, 2], m[:3, 3]
        offset = np.linalg.norm(np.cross(origins - point, axis), axis=1)
        aligned = (abs(axes @ axis) > 1 - 1e-10) & (offset < 1e-6)
        evidence, matches = [], []
        for idx in np.where(aligned)[0]:
            h, n, _, origin, ends, inside, cyl = cylinders[idx]
            if h == i:
                continue
            z = (ends - point) @ axis
            a, b = sorted(z)
            if a > 0.3 or b < j["tip"] - 0.7:
                continue
            diam = 2 * np.linalg.norm(np.cross(ends - origin, axis), axis=1)[np.argsort(z)]
            if min(diam) > 1.65:
                continue
            overlap = min(b, j["shank"][1]) - max(a, j["shank"][0])
            d = round(diam[0], 8)
            row = dict(
                id=h,
                face=n,
                inside=inside,
                diameter=diam.tolist(),
                interval=[a, b],
                offset=offset[idx],
                cylinder=cyl,
            )
            evidence.append(row)
            if inside and cyl and 0.70 < d / j["diameter"] < 0.80 and overlap > 0.1:
                matches.append((h, n, d, a, b, overlap))
        j["alignedFeatures"] = evidence
        row = hypothesis.get(i)
        if row:
            assert int(row["shank_cylinder_face"]) == j["face"]
            assert float(row["shank_diameter_mm"]) == j["diameter"]
        if not matches:
            assert j["key"] in ("11", "67") and (not row or not row["candidate_host_id"])
            j["skip"] = "No unambiguous undersize coaxial receiver in any source configuration"
            continue
        ((h, n, d, a, b, overlap),) = matches
        if row:
            assert (h, n) == (row["candidate_host_id"], int(row["candidate_bore_face"]))
            assert abs(float(row["axial_overlap_mm"]) - overlap) < 6e-6
            assert d == float(row["bore_diameter_mm"])
        if j["key"] in ("73", "33"):
            test = (240, 53, 0.8) if j["key"] == "73" else (195, 85, 1.0)
            (passage,) = [v for v in evidence if (number(v["id"]), v["face"]) == test[:2]]
            assert passage["inside"] and np.allclose(passage["diameter"], test[2])
            j["passage"] = passage
        j.update(
            host=h,
            receiver=number(h),
            boreFace=n,
            bore=[a, b],
            minor=d,
            engagement=overlap,
            pitch=P["pitchByDiameter"][str(j["diameter"])],
            phase=P["phaseTurns"],
            toHost=(np.linalg.inv(world(h)) @ m).tolist(),
        )
    # One tapped arbor definition, two independently clocked screws.
    j1, j2 = [next(j for j in screws.values() if j["key"] == k) for k in ("49", "50")]
    rot = np.linalg.inv(j1["toHost"]) @ j2["toHost"]
    assert np.allclose(rot[:, 2:], np.eye(4)[:, 2:], atol=1e-8)
    j2["phase"] += np.arctan2(rot[1, 0], rot[0, 0]) / (2 * np.pi)
    restore_pivot_bore(screws.values())
    return list(screws.values())


def restore_pivot_bore(joints):
    """Only 11 has both a concentric blind drill and a retained pinion."""
    j = next(row for row in joints if row["key"] == "11")
    peers = [r for r in joints if r["design"] == j["design"] and r is not j]
    assert "skip" in j and len(peers) == 3
    (minor,) = {peer["minor"] for peer in peers}
    pitch = P["pitchByDiameter"][str(j["diameter"])]
    plate = {r["face"]: r for r in j["alignedFeatures"] if number(r["id"]) == 195}
    pivot, cone, cylinder = plate[1], plate[547], plate[548]
    assert cylinder["inside"] and cylinder["cylinder"]
    assert np.allclose(cylinder["diameter"], j["diameter"])
    assert cone["inside"] and not cone["cylinder"]
    assert np.allclose(cone["diameter"], [0, j["diameter"]])
    assert not pivot["inside"] and pivot["cylinder"]
    assert abs(pivot["interval"][1] - j["shank"][1]) < 1e-8
    host = cylinder["id"]
    apex, end = cone["interval"]
    assert np.isclose(end, cylinder["interval"][0])
    # Intersect the smaller cylinder with the original conical drill point.
    bottom = apex + (end - apex) * minor / j["diameter"]
    lip = j["diameter"] / 2 + pitch * P["pivotEntryExtraRadiusP"]
    entry = cylinder["interval"][1] - (lip - minor / 2)
    assert j["tip"] > bottom + 2 * pitch and pivot["diameter"][0] > 2 * lip
    j.pop("skip")
    j.update(
        host=host,
        receiver=number(host),
        boreFace=cylinder["face"],
        minor=minor,
        bore=[bottom, entry],
        pitch=pitch,
        phase=P["phaseTurns"],
        engagement=min(entry, j["shank"][1]) - max(bottom, j["shank"][0]),
        toHost=(np.linalg.inv(world(host)) @ world(j["screw"])).tolist(),
        restoredBore=dict(
            sourceInterval=cylinder["interval"],
            sourceDiameter=j["diameter"],
            apex=apex,
            lipRadius=lip,
            peers=[r["key"] for r in peers],
            pivotFace=pivot["face"],
            drillFace=cone["face"],
        ),
    )


def inspect():
    assert sha(SRC) == HASH == MANIFEST["source"]["sha256"]
    AUDIT.mkdir(exist_ok=True, parents=True)
    doc, tool, found = traversal(SRC)
    joints = candidates(tool, found)
    write(AUDIT / "joints.json", joints)
    for i, (ref, _, _) in found.items():
        if any(i in (j["screw"], j.get("host")) for j in joints) or (
            i.startswith("p_0_1_1_1__0_1_1_1_4__") and short(i) in NEIGHBORS
        ):
            shape = solid(tool.GetShape_s(ref))
            assert BRepTools.Write_s(shape, str(AUDIT / f"{number(i)}.brep"))
    print("Rechecked", len(joints), "screws and", sum("host" in j for j in joints), "receivers")


if __name__ == "__main__":
    inspect()
