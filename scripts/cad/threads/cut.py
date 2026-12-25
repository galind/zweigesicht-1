"""Generate replacement bodies and map their faces using Boolean history."""

from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import traceback

from OCP.BRep import BRep_Builder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeCone
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.BRepTools import BRepTools
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TopTools import TopTools_ListOfShape
from OCP.TopoDS import TopoDS_Shape

from geometry import BRepAlgoAPI_Cut, PARAMS, cutter, items, place, solid, volume
from source import AUDIT, HASH, sha, write


def read_brep(path):
    body = TopoDS_Shape()
    assert path.is_file() and BRepTools.Read_s(body, str(path), BRep_Builder()), path
    return body


def groups(joints):
    tasks = defaultdict(list)
    for j in joints:
        if "skip" in j:
            continue
        screw = str(j["design"]) + ("b" if j["key"] == "50" else "")
        host = str(j["receiver"])
        j.update(screwBody=screw, hostBody=host)
        # A shared screw must clear the closest receiver entry. A pullout
        # suited to the first occurrence can foul a shorter stack (d166).
        # Select the deepest groove independently for shared screws
        # whose receivers have different minor diameters.
        prior = tasks[screw][0] if tasks[screw] else j
        entry = max(j["bore"][1], prior["bore"][1])
        tasks[screw] = [
            dict(prior, minor=min(j["minor"], prior["minor"]), bore=[prior["bore"][0], entry])
        ]
        if j["key"] != "50":
            tasks[host].append(j)
    return tasks


def restore_stock(body, sources, j, changed):
    """Rebuild the inner wall in the plate itself, retaining the original drill tip.

    The small overlaps are entirely buried in retained stock or removed by
    the entry cone. Carry source face identities across both Booleans.
    """
    spec = j["restoredBore"]
    inner = j["minor"] / 2
    outer = spec["sourceDiameter"] / 2
    lower, entry = j["bore"]
    top = spec["sourceInterval"][1]
    margin = (spec["lipRadius"] - outer) / 4
    assert 0 < margin < (lower - spec["apex"]) / 4

    def axis(z):
        return gp_Ax2(gp_Pnt(0, 0, z), gp_Dir(0, 0, 1))

    bottom = lower - 2 * margin
    blank = BRepPrimAPI_MakeCylinder(axis(bottom), outer + margin, top - margin - bottom)
    core = BRepPrimAPI_MakeCylinder(axis(bottom - margin), inner, top - bottom + margin)
    ring = solid(BRepAlgoAPI_Cut(blank.Solid(), core.Solid()).Shape())
    mouth = BRepPrimAPI_MakeCone(
        axis(entry - margin), inner - margin, spec["lipRadius"] + margin, top - entry + 2 * margin
    ).Solid()
    for operation, tool in [(BRepAlgoAPI_Fuse, ring), (BRepAlgoAPI_Cut, mouth)]:
        tool = place(tool, j["toHost"])
        op = operation()
        args, tools = TopTools_ListOfShape(), TopTools_ListOfShape()
        args.Append(body)
        tools.Append(tool)
        op.SetArguments(args)
        op.SetTools(tools)
        op.SetNonDestructive(True)
        op.Build()
        assert op.IsDone()
        body = solid(op.Shape())
        provenance = {}
        sources.extend((face, j["boreFace"], "pivot stock") for face in items(tool))
        for face, old, owner in sources:
            modified = list(op.Modified(face))
            if not owner and (modified or op.IsDeleted(face)):
                changed.add(old)
            for f in modified or [face]:
                provenance[hash(f)] = (old, owner)
        sources = [(f, *provenance[hash(f)]) for f in items(body)]
    assert spec["pivotFace"] not in changed
    assert j["boreFace"] in changed and spec["drillFace"] in changed
    return body, sources


def cut(key, joints, folder):
    part = int(key.rstrip("b"))
    internal = part == joints[0]["receiver"]
    src = read_brep(AUDIT / f"{part}.brep")
    base = folder / key
    digest = (
        HASH
        + sha(PARAMS)
        + sha(Path(__file__))
        + sha(Path(__file__).with_name("geometry.py"))
        + json.dumps(joints, sort_keys=True)
    )
    token = hashlib.sha256(digest.encode()).hexdigest()
    if base.with_suffix(".json").exists() and base.with_suffix(".step").exists():
        old = json.loads(base.with_suffix(".json").read_text())
        if old["token"] == token and sha(base.with_suffix(".step")) == old["stepHash"]:
            return key, "cached"
    args, tools = TopTools_ListOfShape(), TopTools_ListOfShape()
    sources = [(face, i, "") for i, face in enumerate(items(src), 1)]
    changed = set()
    stock = src
    if internal:
        for j in joints:
            if "restoredBore" in j:
                stock, sources = restore_stock(stock, sources, j, changed)
    args.Append(stock)
    for j in joints:
        tool = cutter(j, internal)
        if internal:
            tool = place(tool, j["toHost"])
        tools.Append(tool)
        parent = j["boreFace" if internal else "face"]
        sources.extend((face, parent, j["key"]) for face in items(tool))
    if part == 201:
        from geometry import P

        (a, r1), (b, r2) = P["radialCone"]
        axis = gp_Ax2(gp_Pnt(0, 0, a), gp_Dir(0, 0, 1))
        envelope = BRepPrimAPI_MakeCone(axis, r1, r2, b - a).Solid()
        cylinder = BRepPrimAPI_MakeCylinder(axis, 0.45, b - a).Solid()
        relief = solid(BRepAlgoAPI_Cut(cylinder, envelope).Shape())
        tools.Append(relief)
        sources.extend((face, 3, "radial lead") for face in items(relief))
    op = BRepAlgoAPI_Cut()
    op.SetArguments(args)
    op.SetTools(tools)
    op.SetNonDestructive(True)
    op.Build()
    assert op.IsDone()
    result = solid(op.Shape())
    faces = list(items(result))
    assert len(faces) == len(list(items(op.Shape())))
    origin = {}
    for face, old, thread in sources:
        modified = list(op.Modified(face))
        if not thread and (modified or op.IsDeleted(face)):
            changed.add(old)
        for f in modified or [face]:
            origin[hash(f)] = [old, thread]
    mapping = [origin[hash(f)] for f in faces]
    new_faces = {j["key"]: sum(t == j["key"] for _, t in mapping) for j in joints}
    assert min(new_faces.values()) >= 3, new_faces
    removed = volume(src) - volume(result)
    restored = volume(stock) - volume(src) if stock is not src else 0
    assert restored >= 0 and removed + restored > 0.001 * len(joints), removed
    solidfile = base.with_suffix(".step")
    writer = STEPControl_Writer()
    assert "RetDone" in str(writer.Transfer(result, STEPControl_AsIs))
    assert "RetDone" in str(writer.Write(str(solidfile)))
    write(
        base.with_suffix(".json"),
        dict(
            token=token,
            stepHash=sha(solidfile),
            part=part,
            sourceFaces=len(list(items(src))),
            mapping=mapping,
            removed=removed,
            changed=sorted(changed),
            restoredMm3=restored,
            newFaces=new_faces,
        ),
    )
    return key, [len(faces), round(removed, 6), changed]


def build(joints, folder, workers=4):
    tasks = groups(joints)
    folder.mkdir(exist_ok=True, parents=True)
    failed = []
    with ProcessPoolExecutor(workers) as pool:
        futures = {pool.submit(cut, k, v, folder): k for k, v in tasks.items()}
        for future in as_completed(futures):
            try:
                print("BODY", *future.result(), flush=True)
            except Exception:
                print("FAIL", futures[future], flush=True)
                traceback.print_exc()
                failed.append(futures[future])
    assert not failed, failed


if __name__ == "__main__":
    build(json.loads((AUDIT / "joints.json").read_text()), AUDIT / "bodies")
