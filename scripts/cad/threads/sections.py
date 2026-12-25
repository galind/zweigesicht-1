"""Measure longitudinal intersections of the reopened solids, in the seated screw frame."""

import math
import numpy as np
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt, gp_Pln
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopoDS import TopoDS
from geometry import items


def intersector(shape):
    hit = IntCurvesFace_ShapeIntersector()
    hit.Load(shape, 1.0e-7)
    return hit


def axial(hit, radius, angle, lo, hi):
    line = gp_Lin(gp_Pnt(radius * math.cos(angle), radius * math.sin(angle), 0), gp_Dir(0, 0, 1))
    hit.Perform(line, lo, hi)
    assert hit.IsDone()
    return [hit.WParameter(i) for i in range(1, hit.NbPnt() + 1)]


def pitch(j, screw, host):
    r = (j["diameter"] + j["minor"]) / 4
    p = j["pitch"]
    result = []
    for shape, (lo, hi) in [(screw, j["shank"]), (host, j["bore"])]:
        hit = intersector(shape)
        spacings = []
        for angle in np.arange(12) * math.pi / 6 + 0.061:
            hits = np.array(axial(hit, r, angle, lo, hi))
            spacings.extend(hits[2:] - hits[:-2])
        result.append(
            dict(
                samples=len(spacings),
                median=float(np.median(spacings)),
                min=min(spacings),
                max=max(spacings),
            )
        )
        assert abs(result[-1]["median"] - p) < 1e-4, result
    return result


def lines(shape, box):
    x0, x1, z0, z1 = box
    plane = gp_Pln(gp_Pnt(), gp_Dir(0, -1, 0))
    section = BRepAlgoAPI_Section(shape, BRepBuilderAPI_MakeFace(plane, -z1, -z0, x0, x1).Face())
    assert section.IsDone()
    for e in items(section.Shape(), TopAbs_EDGE):
        curve = BRepAdaptor_Curve(TopoDS.Edge_s(e))
        yield np.array(
            [
                curve.Value(t).Coord()
                for t in np.linspace(curve.FirstParameter(), curve.LastParameter(), 50)
            ]
        )[:, [0, 2]]


def figure(j, before, after, out):
    setting = j["key"] == "67"
    if setting:
        box = (-0.84, 0.84, j["tip"] - 0.18, 0.18)
        titles = ("42  ·  Matching seat", "67  ·  No seat")
        labels = ("Same screw design", "Bridge or plate", "Seat or lever")
        title = "ML-01   /   Screw 67   •   Original geometry compared in each screw frame"
    else:
        low = min(j["tip"], j["bore"][0]) - 0.025
        high = max(j["bore"][1] + 0.3, min(j["shank"][1], j["bore"][1] + 0.55))
        third = "Passage"
        if j["key"] == "33":
            high = -0.96
        elif j["key"] == "73":
            high = -0.27
        elif j["key"] == "11":
            low, high = j["restoredBore"]["apex"] - 0.05, 0.30
            third = "Pinion"
        box = (-0.72, 0.72, low, high)
        titles = ("Source", "Reopened STEP")
        labels = ("Screw", "Tapped part", third)
        title = f"ML-01   /   Joint {j['key']}     •     Longitudinal section     •     Reconstructed pitch {j['pitch']:.3f} mm"
    draw(box, before, after, titles, labels, title, out)


def draw(box, before, after, titles, labels, heading, out):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection

    fig, axes = plt.subplots(1, 2, figsize=(11, 7.5), layout="constrained")
    for ax, bodies, title in zip(axes, (before, after), titles):
        for shape, name, color in zip(bodies, labels, ("#164167", "#c56619", "#47867a")):
            edges = list(lines(shape, box))
            ax.add_collection(LineCollection(edges, colors=color, linewidths=1.1, label=name))
        ax.set(
            xlim=box[:2],
            ylim=box[2:],
            aspect="equal",
            xlabel="Radial position (mm)",
            ylabel="Axial position (mm)",
            title=title,
        )
        ax.axvline(0, color="#a1a1a1", linewidth=0.6, linestyle="--")
        ax.grid(alpha=0.12)
        ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle(heading)
    handles, labels = axes[1].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside lower center", ncols=len(after), frameon=False)
    fig.savefig(out, dpi=190)
    plt.close(fig)
