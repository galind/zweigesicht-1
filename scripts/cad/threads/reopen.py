"""Reopen through STEPCAF and validate occurrence, placement and solid identity."""

from collections import defaultdict
import json

from OCP.BRepTools import BRepTools
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Torus, GeomAbs_SurfaceOfRevolution

from assembly import STEP
from cut import groups, read_brep
from geometry import items, solid, volume
from source import (
    AUDIT,
    HASH,
    INSTANCES,
    NEIGHBORS,
    ROOT,
    SRC,
    label_entry,
    number,
    sha,
    short,
    traversal,
    write,
)


def reopen():
    digest = sha(STEP)
    face_map = json.loads((AUDIT / "face-map.json").read_text())
    assert face_map["step"] == digest and sha(SRC) == HASH == face_map["source"]
    path = AUDIT / digest[:16]
    path.mkdir(exist_ok=True)
    js = json.loads((AUDIT / "joints.json").read_text())
    groups(js)
    keys = {j[side]: j[side + "Body"] for j in js if "host" in j for side in ("screw", "host")}
    doc, tool, found = traversal(STEP)
    print("Traversed", len(found), "nodes")
    seen, report, identities = {}, {}, {}
    labels = defaultdict(set)
    baseline = json.loads((ROOT / "assets/generated/assembly-manifest.json").read_text())
    assert baseline["source"]["sha256"] == HASH
    definitions = {d["id"]: d for d in baseline["definitions"]}
    for i, (ref, occurrence, error) in found.items():
        key = keys.get(i)
        label = label_entry(ref)
        labels[number(i), key].add(label)
        identities[i] = dict(
            source=INSTANCES[i]["definitionId"],
            stepLabel=label,
            stepPath=occurrence,
            maxPoseError=error,
            body=key,
        )
        if i.startswith("p_0_1_1_1__0_1_1_1_4__") and short(i) in (*NEIGHBORS, "67"):
            neighbor = solid(tool.GetShape_s(ref))
            saved = path / f"occ-{short(i)}.brep"
            assert BRepTools.Write_s(neighbor, str(saved))
            if short(i) in ("55.1", "55.2", "67"):
                assert not key and sha(saved) == sha(AUDIT / f"{number(i)}.brep")
        if label in seen:
            assert seen[label] == (number(i), key)
            continue
        seen[label] = (number(i), key)
        if INSTANCES[i]["isAssembly"]:
            continue
        body = tool.GetShape_s(ref)
        faces = list(items(body))
        base = definitions[INSTANCES[i]["definitionId"]]
        if not key:
            assert len(faces) == base["cadFaces"], (i, len(faces), base["cadFaces"])
            continue
        print("Reopened", key, len(faces), flush=True)
        meta = face_map["bodies"][key]
        s = solid(body)
        assert len(faces) == len(meta["faceMap"]) == len(list(items(s)))
        old = read_brep(AUDIT / f"{number(i)}.brep")

        def kind(face):
            return BRepAdaptor_Surface(face).GetType()

        original_faces = list(items(old))

        def area(face):
            props = GProp_GProps()
            BRepGProp.SurfaceProperties_s(face, props, 1e-7)
            return props.Mass()

        max_area_error = 0
        for f, (original, owner) in zip(faces, meta["faceMap"]):
            if not owner:
                before = original_faces[original - 1]
                assert kind(f) == kind(before) or (kind(before), kind(f)) == (
                    GeomAbs_Torus,
                    GeomAbs_SurfaceOfRevolution,
                ), (i, original, kind(f))
                if original not in meta["changed"]:
                    delta = abs(area(f) - area(before))
                    if delta > 1e-5:
                        print("area drift", key, original, delta, area(before))
                    assert delta < 1e-3, (key, original, delta)
                    max_area_error = max(max_area_error, delta)
        removed = volume(old) - volume(s)
        assert removed > 0 and abs(removed - meta["removedMm3"]) < 0.003, (
            i,
            removed,
            meta["removedMm3"],
        )
        assert BRepTools.Write_s(s, str(path / f"{key}.brep"))
        report[key] = dict(
            valid=True,
            closed=True,
            unchangedMaxAreaErrorMm2=max_area_error,
            faces=len(faces),
            removedMm3=removed,
            threadFaces=sum(bool(t) for _, t in meta["faceMap"]),
        )
    assert all(len(s) == 1 for s in labels.values())
    assert report.keys() == face_map["bodies"].keys()
    summary = dict(
        source=HASH,
        step=digest,
        instances=identities,
        bodies=report,
        maxPoseError=max(f[2] for f in found.values()),
    )
    write(path / "reopened.json", summary)
    print("Validated", len(report), "changed definitions", summary["maxPoseError"])
    return path


if __name__ == "__main__":
    reopen()
