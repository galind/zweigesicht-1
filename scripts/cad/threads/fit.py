"""Private checks on the two screws with no undersize source bore."""

import json
import math
import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.GProp import GProp_GProps
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

from assembly import STEP
from cut import read_brep
from geometry import P, items, place, solid
from sections import axial, intersector
from source import AUDIT, INSTANCES, bbox, number, sha, short, world, write
from verify import common, withdraw


def distance(a, b):
    ds = BRepExtrema_DistShapeShape(a, b)
    assert ds.IsDone()
    return ds.Value()


def face(body, index):
    return list(items(body))[index - 1]


def neighbor(path, j, key):
    (i,) = [i for i in INSTANCES if i.startswith("p_0_1_1_1__0_1_1_1_4__") and short(i) == key]
    return place(read_brep(path / f"occ-{key}.brep"), np.linalg.inv(world(j["screw"])) @ world(i))


def pivot_fit(path, j, bodies):
    spec = j["restoredBore"]
    mapping = bodies["195"]
    screw = read_brep(path / "123.brep")
    plate = place(read_brep(path / "195.brep"), np.linalg.inv(j["toHost"]))
    pinion = neighbor(path, j, "55.2")
    wheel = neighbor(path, j, "55.1")
    mapped = list(zip(items(plate), mapping["faceMap"], strict=True))
    (pivot,) = [f for f, (n, _) in mapped if n == spec["pivotFace"]]
    (point,) = [f for f, (n, _) in mapped if n == spec["drillFace"]]
    assert spec["pivotFace"] not in mapping["changed"]
    apex = BRepAdaptor_Surface(point).Cone().Apex().Z()
    assert abs(apex - spec["apex"]) < 1e-7
    radii = [
        BRepAdaptor_Surface(f).Cylinder().Radius()
        for f, (_, owner) in mapped
        if owner == "pivot stock" and BRepAdaptor_Surface(f).GetType() == GeomAbs_Cylinder
    ]
    assert radii and np.allclose(radii, j["minor"] / 2, atol=1e-7, rtol=0)
    outer = BRepAdaptor_Surface(pivot).Cylinder().Radius()
    journal = BRepAdaptor_Surface(face(pinion, 62)).Cylinder().Radius()
    hit = intersector(plate)
    root = j["diameter"] / 2 + j["pitch"] * P["radialClearanceP"]
    wall = outer - spec["lipRadius"]
    assert outer > spec["lipRadius"] > root
    # Intersect the actual seating faces. The flat head must contact the
    # full annulus and clear the pinion.
    (seat,) = [f for f, (n, _) in mapped if n == 546]
    (head,) = [
        f for f, (n, _) in zip(items(screw), bodies["123"]["faceMap"], strict=True) if n == 4
    ]
    contact = BRepAlgoAPI_Common(seat, head)
    assert contact.IsDone()
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(contact.Shape(), props, 1e-8)
    assert abs(props.Mass() - math.pi * (outer**2 - spec["lipRadius"] ** 2)) < 1e-7
    # Axial rays outside the thread roots must pass through uninterrupted stock.
    for angle in np.linspace(0, 2 * math.pi, 48, endpoint=False):
        assert not axial(hit, root + 0.0001, angle, j["bore"][0], j["bore"][1])
    radial = journal - outer
    assert radial > 0 and abs(distance(pivot, face(pinion, 62)) - radial) < 1e-7
    # Compare moving clearances to the smooth screw including the head and slot.
    original = read_brep(AUDIT / "123.brep")
    fits = {}
    for key, body in [("pinion", pinion), ("wheel", wheel)]:
        initial = distance(original, body)
        assert initial > 0
        assert abs(initial - distance(screw, body)) < 1e-6
        gaps = []
        for lift in [
            0,
            0.343 * j["pitch"],
            0.5 * j["pitch"],
            2.25 * j["pitch"],
            -j["tip"] + j["pitch"],
        ]:
            moved = place(screw, withdraw(lift, j["pitch"]))
            gaps.append(distance(moved, body))
            assert gaps[-1] > 0 and not common(moved, body)["faces"]
        fits[key] = dict(originalGapMm=initial, gapSamplesMm=gaps)
    return dict(
        pivotOuterDiameterMm=2 * outer,
        pinionInnerDiameterMm=2 * journal,
        radialClearanceMm=radial,
        apexMm=apex,
        tipToApexMm=j["tip"] - apex,
        minorDiameterMm=2 * radii[0],
        lipWallMm=wall,
        rootWallMm=outer - root,
        seatedContactAreaMm2=props.Mass(),
        threadEnvelopeRays=48,
        neighbors=fits,
    )


def setting_fit(path, joints, mapping):
    j = joints["67"]
    assert "skip" in j and len(j["alignedFeatures"]) == 2
    boss, rim = j["alignedFeatures"]
    assert number(boss["id"]) == 195 and boss["cylinder"] and not rim["cylinder"]
    assert not any(v["inside"] or v["face"] in mapping["changed"] for v in (boss, rim))
    screw = read_brep(path / "occ-67.brep")
    cone = face(screw, 5)
    half_angle = abs(BRepAdaptor_Surface(cone).Cone().SemiAngle())
    # Positive controls. Find the countersinks on the two other movement uses.
    seats = {}
    for key in ("42", "46"):
        peer = joints[key]
        assert peer["design"] == j["design"]
        support = neighbor(path, peer, "58.1")
        (seat,) = [
            f
            for f in peer["alignedFeatures"]
            if short(f["id"]) == "58.1"
            and f["inside"]
            and not f["cylinder"]
            and math.isclose(min(f["diameter"]), j["diameter"])
            and max(f["diameter"]) > j["diameter"] * 1.4
        ]
        contact = face(support, seat["face"])
        angle = abs(BRepAdaptor_Surface(contact).Cone().SemiAngle())
        gap = distance(cone, contact)
        # These source seats have a small modeled clearance. Verify it from
        # the axial separation of the two cones at the shank diameter.
        axial_offset = peer["shank"][1] - min(seat["interval"])
        assert abs(angle - half_angle) < 1e-7
        assert abs(axial_offset * math.sin(angle) - gap) < 1e-7 and gap < peer["pitch"] / 20
        seats[key] = dict(angleDeg=math.degrees(2 * angle), gapMm=gap)
    rel = np.linalg.inv(world(j["screw"])) @ world(boss["id"])
    plate = place(read_brep(path / "195.brep"), rel)
    before = place(read_brep(AUDIT / "195.brep"), rel)
    contact = common(screw, plate)
    assert (
        contact["volumeMm3"] > 0
        and abs(contact["volumeMm3"] - common(screw, before)["volumeMm3"]) < 1e-7
    )
    # A disposable cylindrical envelope bounds any proposed thread cut. It
    # removes all shank contact, leaving only possible supports for the head.
    p = P["pitchByDiameter"][str(j["diameter"])]
    radius = j["diameter"] / 2 + P["radialClearanceP"] * p
    start = j["tip"] - p
    tool = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0, 0, start), gp_Dir(0, 0, 1)), radius, -start
    ).Solid()
    trial = solid(BRepAlgoAPI_Cut(before, tool).Shape())
    assert not common(screw, trial)["faces"]
    axial_gap = bbox(cone)[0, 2] - max(rim["interval"])
    seat_gap = distance(cone, trial)
    assert seat_gap >= axial_gap > 0
    neighbors = {}
    for key in ("30.1", "31", "47", "53", "66", "69.3"):
        part = neighbor(path, j, key)
        separation = distance(screw, part)
        assert separation > 0 and not common(screw, part)["faces"]
        neighbors[key] = dict(screwGapMm=separation, headConeGapMm=distance(cone, part))
    return dict(
        sourceAndDerivedCommonMm3=contact["volumeMm3"],
        seatControls=seats,
        includedAngleDeg=math.degrees(2 * half_angle),
        headToPostAxialGapMm=axial_gap,
        clearanceEnvelopeRadiusMm=radius,
        trialHeadToPlateGapMm=seat_gap,
        neighbors=neighbors,
        decision="No supporting seat at the original transform. Left unchanged.",
    )


def inspect():
    digest = sha(STEP)
    path = AUDIT / digest[:16]
    mapping = json.loads((AUDIT / "face-map.json").read_text())
    assert mapping["step"] == digest
    js = {j["key"]: j for j in json.loads((AUDIT / "joints.json").read_text())}
    results = dict(step=digest)
    results["11"] = pivot_fit(path, js["11"], mapping["bodies"])
    results["67"] = setting_fit(path, js, mapping["bodies"]["195"])
    print(results, flush=True)
    write(path / "fits.json", results)


if __name__ == "__main__":
    inspect()
