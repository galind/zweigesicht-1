"""Cross-check STEP structure, unchanged bodies and remapped surface styles."""

import json
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_SOLID
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.Quantity import Quantity_ColorRGBA
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorSurf

from assembly import STEP
from geometry import items
from source import AUDIT, SRC, INSTANCES, number, sha, traversal, write


def plain_read(file):
    reader = STEPControl_Reader()
    assert "RetDone" in str(reader.ReadFile(str(file)))
    assert reader.NbRootsForTransfer() == 1 and reader.TransferRoots() == 1
    bodies = list(items(reader.OneShape(), TopAbs_SOLID))
    return dict(solids=len(bodies), faces=len(list(items(reader.OneShape()))))


def evidence(file, keys):
    doc, tool, found = traversal(file)
    colors = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    facts = {}
    for i, (ref, _, _) in found.items():
        owner = keys[i]["body"]
        key = "changed-" + owner if file != SRC and owner else str(number(i))
        if INSTANCES[i]["isAssembly"] or key in facts:
            continue
        shape = tool.GetShape_s(ref)
        valid = bool(BRepCheck_Analyzer(shape).IsValid())
        painted = []
        for f in items(shape):
            c = Quantity_ColorRGBA()
            if colors.GetColor(f, XCAFDoc_ColorSurf, c):
                rgb = c.GetRGB()
                painted.append(
                    tuple(round(x, 6) for x in (rgb.Red(), rgb.Green(), rgb.Blue(), c.Alpha()))
                )
            else:
                painted.append(None)
        facts[key] = dict(valid=valid, faces=painted, solids=len(list(items(shape, TopAbs_SOLID))))
    return facts


def compare():
    root = AUDIT / sha(STEP)[:16]
    audit = json.loads((root / "reopened.json").read_text())
    source, derived = plain_read(SRC), plain_read(STEP)
    assert source["solids"] == derived["solids"] and source["faces"] < derived["faces"]
    print(source, derived, flush=True)
    old = evidence(SRC, audit["instances"])
    new = evidence(STEP, audit["instances"])
    mapping = json.loads((AUDIT / "face-map.json").read_text())["bodies"]
    counts = dict(compared=0, painted=0, newThreadFaces=0)
    for i, info in audit["instances"].items():
        if INSTANCES[i]["isAssembly"]:
            continue
        original = old[str(number(i))]
        k = info["body"]
        if not k:
            assert original == new[str(number(i))], i
            continue
        assert original["valid"] and new["changed-" + k]["valid"]
        assert len(new["changed-" + k]["faces"]) == len(mapping[k]["faceMap"])
        for color, (n, thread) in zip(new["changed-" + k]["faces"], mapping[k]["faceMap"]):
            assert original["faces"][n - 1] == color, (k, n, color, original["faces"][n - 1])
            counts["compared"] += 1
            counts["painted"] += int(color is not None)
            counts["newThreadFaces"] += int(bool(thread))
    results = dict(
        step=sha(STEP),
        sourceRead=source,
        derivedRead=derived,
        invalidOriginal=[k for k, v in old.items() if not v["valid"]],
        invalidDerived=[k for k, v in new.items() if not v["valid"]],
        noSourceSolid=[k for k, v in old.items() if not v["solids"]],
        colors=counts,
    )
    assert set(results["invalidOriginal"]) == set(results["invalidDerived"])
    print(results)
    write(root / "comparison.json", results)


if __name__ == "__main__":
    compare()
