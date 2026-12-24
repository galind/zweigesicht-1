"""Isolate translator drift and the pre-existing shoulder seating exception."""

import json
import numpy as np
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.GProp import GProp_GProps
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
from OCP.gp import gp_Pnt
from assembly import STEP
from cut import read_brep
from geometry import items, place, solid
from source import AUDIT, sha, write
from verify import common


def roundtrip():
    root = AUDIT / sha(STEP)[:16]
    f = AUDIT / "plain-plate.step"
    original = read_brep(AUDIT / "195.brep")
    writer = STEPControl_Writer()
    assert "RetDone" in str(writer.Transfer(original, STEPControl_AsIs))
    assert "RetDone" in str(writer.Write(str(f)))
    reader = STEPControl_Reader()
    assert "RetDone" in str(reader.ReadFile(str(f))) and reader.TransferRoots() == 1
    control = solid(reader.OneShape())

    def area(body, index):
        props = GProp_GProps()
        BRepGProp.SurfaceProperties_s(list(items(body))[index], props, 1e-7)
        return props.Mass()

    mapping = json.loads((AUDIT / "face-map.json").read_text())["bodies"]["195"]["faceMap"]
    (k,) = [k for k, (n, _) in enumerate(mapping) if n == 375]
    areas = [area(original, 374), area(control, 374), area(read_brep(root / "195.brep"), k)]
    assert abs(areas[1] - areas[2]) < 1e-6
    joint = next(j for j in json.loads((AUDIT / "joints.json").read_text()) if j["key"] == "81")

    def residual(path):
        screw = read_brep(path / "255.brep")
        host = place(read_brep(path / "240.brep"), np.linalg.inv(joint["toHost"]))
        shoulder = BRepPrimAPI_MakeBox(gp_Pnt(-1, -1, -0.5), gp_Pnt(1, 1, 1)).Solid()
        return common(BRepAlgoAPI_Common(screw, shoulder).Shape(), host)

    before, after = residual(AUDIT), residual(root)
    assert np.allclose(before["bounds"], after["bounds"], atol=1e-6)
    assert 0 < after["volumeMm3"] <= before["volumeMm3"]
    write(
        root / "control.json",
        dict(
            plateFace375SourcePlainRoundtripAndDerived=areas,
            sourceShoulder=before,
            derivedShoulder=after,
        ),
    )


if __name__ == "__main__":
    roundtrip()
