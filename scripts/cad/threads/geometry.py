"""Cut paired truncated V grooves with a solid helicoidal tool in screw coordinates."""

import json
import math
from pathlib import Path

import numpy as np
from scipy.interpolate import make_interp_spline
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Common
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_MakeSolid,
    BRepBuilderAPI_Sewing,
)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepLib import BRepLib
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone
from OCP.Geom import Geom_BSplineSurface
from OCP.GProp import GProp_GProps
from OCP.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
from OCP.TColgp import TColgp_Array2OfPnt
from OCP.TopAbs import TopAbs_SOLID, TopAbs_FACE, TopAbs_SHELL
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Pnt, gp_Trsf, gp_Ax2, gp_Dir

PARAMS = Path(__file__).with_name("parameters.json")
P = json.loads(PARAMS.read_text())
assert P["hand"] == "right" and P["starts"] == 1


def items(shape, kind=TopAbs_FACE):
    exp = TopExp_Explorer(shape, kind)
    while exp.More():
        yield TopoDS.Face_s(exp.Current()) if kind == TopAbs_FACE else exp.Current()
        exp.Next()


def solid(shape):
    (body,) = items(shape, TopAbs_SOLID)
    body = TopoDS.Solid_s(body)
    assert all(s.Closed() for s in items(body, TopAbs_SHELL))
    assert BRepCheck_Analyzer(body).IsValid(), "invalid solid"
    return body


def volume(shape):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props, 1e-7)
    return props.Mass()


def place(shape, m):
    tr = gp_Trsf()
    tr.SetValues(*np.asarray(m)[:3].flat)
    return shape.Moved(TopLoc_Location(tr))


def array(values, cls=TColStd_Array1OfReal):
    a = cls(1, len(values))
    for i, v in enumerate(values, 1):
        a.SetValue(i, v.item() if isinstance(v, np.generic) else v)
    return a


def sweep(z0, z1, p, phase, radii, half_widths, fade=0):
    """Loft straight flanks between helices. Parameter t advances in turns.

    Interpolate all four paths in one basis to keep the ruling axial/radial.
    Fade the root out of the stock near the head where there is room.
    """
    turns = (z1 - z0) / p
    t = np.linspace(0, turns, math.ceil(turns * 18) + 1)
    theta = 2 * math.pi * (t + z0 / p - phase)
    r = np.tile(radii, (len(t), 1))
    if fade:
        f = np.clip((t - turns) / fade + 1 if fade > 0 else 1 + t / fade, 0, 1)
        r[:, 0] += (radii[1] - radii[0]) * 0.985 * (f * f * (3 - 2 * f))
    x, y = r * np.cos(theta[:, None]), r * np.sin(theta[:, None])
    z = z0 + t[:, None] * p
    corners = np.array(
        [
            np.column_stack((x[:, i], y[:, i], z[:, 0] + s * half_widths[i]))
            for i, s in ((0, -1), (0, 1), (1, 1), (1, -1))
        ]
    )
    spline = make_interp_spline(t, corners.transpose(1, 0, 2), k=7)
    knots, mult = np.unique(spline.t, return_counts=True)
    sew = BRepBuilderAPI_Sewing(1e-7)
    for i in range(4):
        poles = TColgp_Array2OfPnt(1, len(spline.c), 1, 2)
        for j, row in enumerate(spline.c, 1):
            poles.SetValue(j, 1, gp_Pnt(*row[i - 1]))
            poles.SetValue(j, 2, gp_Pnt(*row[i]))
        surface = Geom_BSplineSurface(
            poles,
            array(knots),
            array([0.0, 1.0]),
            array(mult, TColStd_Array1OfInteger),
            array([2, 2], TColStd_Array1OfInteger),
            7,
            1,
        )
        limits = np.linspace(0, turns, math.ceil(turns * 2.1) + 1)
        for start, stop in zip(limits, limits[1:]):
            patch = surface.Copy()
            patch.Segment(start, stop, 0.0, 1.0)
            sew.Add(BRepBuilderAPI_MakeFace(patch, 1e-7).Face())
    for end in (0, -1):
        wire = BRepBuilderAPI_MakePolygon()
        for pt in corners[:, end]:
            wire.Add(gp_Pnt(*pt))
        wire.Close()
        sew.Add(BRepBuilderAPI_MakeFace(wire.Wire()).Face())
    sew.Perform()
    assert sew.NbFreeEdges() == 0
    body = BRepBuilderAPI_MakeSolid(TopoDS.Shell_s(sew.SewedShape())).Solid()
    assert BRepLib.OrientClosedSolid_s(body)
    return solid(body)


def cutter(j, internal):
    p, top, tip = j["pitch"], j["shank"][1], j["tip"]
    R, b = j["diameter"] / 2, j["minor"] / 2
    g = P["radialClearanceP"] * p
    depth = R - b + g
    flat = P["internalRootFlatP" if internal else "externalRootFlatP"] * p / 2
    slope = math.tan(math.radians(P["includedAngleDeg"] / 2))
    margin = 0.045 * p
    widths = [flat, flat + (depth + margin) * slope]
    assert widths[1] < p / 2
    if internal:
        a, z = j["bore"]
        # Back off before the two conical drill points. The radial dial
        # retainers break through into transverse openings instead.
        blind = j["receiver"] in (87, 160) or "restoredBore" in j
        start = a + 0.51 * p if blind else a - 1.3 * p
        tool = sweep(
            start,
            z + 1.3 * p,
            p,
            j["phase"] + 0.5,
            [R + g, b - margin],
            widths,
            -P["runoutP"] if blind else 0,
        )
        if j["design"] == 201:
            # Stop before the drill-point remnants at the transverse hole.
            box = BRepPrimAPI_MakeBox(gp_Pnt(-1, -1, P["radialStop"]), gp_Pnt(1, 1, 1)).Solid()
            tool = solid(BRepAlgoAPI_Common(tool, box).Shape())
        return tool
    fade = P["runoutP"]
    clipped = top - j["bore"][1] < 2 * p
    stop = top + p if clipped else top - 0.55 * p
    tool = sweep(
        tip - 0.7 * p, stop, p, j["phase"], [b - g, R + margin], widths, 0 if clipped else fade
    )
    if clipped:
        # Limit the groove by a steep conical pullout before the shoulder.
        # Where the mating countersink is smaller than the stock at the
        # shoulder itself the last thread must continue to the seat plane.
        if j["design"] in (139, 255):
            box = BRepPrimAPI_MakeBox(gp_Pnt(-1, -1, tip - 1), gp_Pnt(1, 1, top)).Solid()
            tool = solid(BRepAlgoAPI_Common(tool, box).Shape())
        else:
            start = top - 0.20 * p
            cone = BRepPrimAPI_MakeCone(
                gp_Ax2(gp_Pnt(0, 0, start), gp_Dir(0, 0, 1)),
                b - g - margin,
                b - g - margin + 8 * p,
                2 * p,
            ).Solid()
            tool = solid(BRepAlgoAPI_Cut(tool, cone).Shape())
    return tool
