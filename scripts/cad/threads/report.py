"""Private, per-occurrence results and sections cut from the reopened assembly."""

import csv
import json
import math
import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cylinder
from assembly import STEP
from cut import read_brep
from geometry import P, items, place
from fit import neighbor
from sections import axial, figure, intersector
from source import AUDIT, OUT, INSTANCES, bbox, number, sha, world, write
from verify import common, withdraw


def measured(j, a, b):
    # Crossing an axial line at mid-depth measures both flanks of each
    # tooth. Use the span shared by the two trains of flank intersections.
    r = (j["diameter"] + j["minor"]) / 4
    spans = []
    for shape, (lo, hi) in ((a, j["shank"]), (b, j["bore"])):
        hit = intersector(shape)
        hits = [z for i in range(24) for z in axial(hit, r, i * math.pi / 12 + 0.061, lo, hi)]
        spans.append([min(hits), max(hits)])
    span = min(y for x, y in spans) - max(x for x, y in spans)
    assert span > 0
    return span


def report():
    digest = sha(STEP)
    path = AUDIT / digest[:16]
    data = json.loads((path / "report.json").read_text())
    reopened = json.loads((path / "reopened.json").read_text())
    comparison = json.loads((path / "comparison.json").read_text())
    fits = json.loads((path / "fits.json").read_text())
    assert data["step"] == reopened["step"] == comparison["step"] == fits["step"] == digest
    assert not data["failures"]
    face_map = json.loads((AUDIT / "face-map.json").read_text())
    assert face_map["step"] == digest
    figures = OUT / "sections"
    figures.mkdir(exist_ok=True)
    depths = {}
    for pair in data["joints"]:
        if "host" in pair:
            k = pair["screwBody"]
            depths[k] = min(depths.get(k, 1.0), pair["minor"])
    records = []
    by_key = {j["key"]: j for j in data["joints"]}
    for j in data["joints"]:
        key = j["key"]
        info = reopened["instances"][j["screw"]]
        row = dict(
            joint=key,
            occurrence=j["screw"],
            name=INSTANCES[j["screw"]]["name"],
            sourceDefinition=info["source"],
            derivedLabel=info["stepLabel"],
            axisXYZ=j["axis"],
            nominalMm=j["diameter"],
            shankFace=j["face"],
        )
        records.append(row)
        before = read_brep(AUDIT / f"{j['design']}.brep")
        if row["name"] == "010-zyl s80x140 k160x40":
            # The rounded tip contributes to the nominal length.
            bounds = bbox(before)
            head = max(
                surf.Cylinder().Radius() * 2
                for f in items(before)
                if (surf := BRepAdaptor_Surface(f)).GetType() == GeomAbs_Cylinder
            )
            seat = j["shank"][1]
            row.update(
                headDiameterMm=head,
                headHeightMm=bounds[1, 2] - seat,
                shankLengthToTipMm=seat - bounds[0, 2],
                straightShankMm=seat - j["shank"][0],
            )
            assert np.allclose(
                [head, row["headHeightMm"], row["shankLengthToTipMm"], j["diameter"]],
                [1.60, 0.40, 1.40, 0.80],
            )
        if "skip" in j:
            assert key == "67"
            proof = fits[key]
            row.update(
                status="unchanged",
                notes=j["skip"] + ". " + proof["decision"],
                sourceCommonMm3=proof["sourceAndDerivedCommonMm3"],
                seatedCommonMm3=proof["sourceAndDerivedCommonMm3"],
                headToPostAxialGapMm=proof["headToPostAxialGapMm"],
                headToRelievedPostGapMm=proof["trialHeadToPlateGapMm"],
            )
            peer = by_key["42"]
            to_screw = np.linalg.inv(world(j["screw"])) @ world(j["alignedFeatures"][0]["id"])
            figure(
                j,
                [
                    before,
                    place(
                        read_brep(AUDIT / f"{peer['receiver']}.brep"), np.linalg.inv(peer["toHost"])
                    ),
                    neighbor(path, peer, "58.1"),
                ],
                [
                    read_brep(path / "occ-67.brep"),
                    place(read_brep(path / "195.brep"), to_screw),
                    neighbor(path, j, "47"),
                ],
                figures / "joint-67.png",
            )
            continue
        p = j["pitch"]
        checks = [j["checks"][str(s)] for s in range(4)]
        seat = checks[0]
        a = read_brep(path / f"{j['screwBody']}.brep")
        m = np.linalg.inv(j["toHost"])
        b = place(read_brep(path / f"{j['hostBody']}.brep"), m)
        span = measured(j, a, b)
        assert len(checks) == 4
        notes = seat.get("exception", "")
        if "restoredBore" in j:
            assert key == "11" and seat["original"]["volumeMm3"] == 0
            notes = "Blind bore rebuilt from matching screw uses. Smooth pinion pivot preserved."
            row.update(
                sourceBoreMm=j["restoredBore"]["sourceDiameter"],
                inferredFrom=j["restoredBore"]["peers"],
                pivotRadialGapMm=fits[key]["radialClearanceMm"],
                wallAtRootMm=fits[key]["rootWallMm"],
                wallAtMouthMm=fits[key]["lipWallMm"],
            )
        else:
            assert seat["original"]["volumeMm3"] > 0
        if key in ["54.11", "54.12"]:
            notes = "Secondary conical lead, stop short of transverse drill lips"
        if key in ("48", "51"):
            alternatives = {
                v["id"].split("_")[-1]
                for v in j["alignedFeatures"]
                if v["inside"] and v["cylinder"] and np.allclose(v["diameter"], j["diameter"])
            }
            assert {"53", "66"} <= alternatives
            notes = "Both setting-spring alternatives have aligned smooth passages"
        p1, p2 = seat["pitchMm"]
        g = p * P["radialClearanceP"]
        row.update(
            status="threaded",
            receiver=INSTANCES[j["host"]]["name"],
            host=j["host"],
            boreFace=j["boreFace"],
            minorMm=j["minor"],
            pitchMm=p,
            measuredMalePitchMm=p1["median"],
            measuredFemalePitchMm=p2["median"],
            leadMm=p,
            hand=P["hand"],
            starts=P["starts"],
            phaseTurns=j["phase"],
            externalDepthMm=(j["diameter"] - depths[j["screwBody"]]) / 2 + g,
            internalDepthMm=(j["diameter"] - j["minor"]) / 2 + g,
            crestClearanceMm=g,
            rootClearanceMm=g + (j["minor"] - depths[j["screwBody"]]) / 2,
            originXYZ=world(j["screw"])[:3, 3].tolist(),
            stockOverlapMm=j["engagement"],
            boreBasis="reconstructed" if "restoredBore" in j else "measured",
            sampledMidDepthSpanMm=span,
            sampledTurns=span / p,
            notes=notes,
            sourceCommonMm3=seat["original"]["volumeMm3"],
            seatedCommonMm3=seat["derived"]["volumeMm3"],
            withdrawalLiftMm=[x["liftMm"] for x in checks[1:]],
            withdrawalCommonMm3=[x["derived"]["volumeMm3"] for x in checks[1:]],
        )
        if key in ("11", "73", "33", "54.11", "59.7", "81", "68", "50", "43"):
            old_host = place(read_brep(AUDIT / f"{j['receiver']}.brep"), m)
            original, revised = [before, old_host], [a, b]
            if key == "11":
                pinion = neighbor(path, j, "55.2")
                original.append(pinion)
                revised.append(pinion)
            if "passage" in j:
                v = j["passage"]
                pm = np.linalg.inv(world(j["screw"])) @ world(v["id"])
                body = str(number(v["id"]))
                assert v["face"] not in face_map["bodies"][body]["changed"]
                original.append(place(read_brep(AUDIT / (body + ".brep")), pm))
                passage = read_brep(path / (body + ".brep"))
                revised.append(place(passage, pm))
                (found,) = [
                    f
                    for f, (n, _) in zip(items(passage), face_map["bodies"][body]["faceMap"])
                    if n == v["face"]
                ]
                cyl = BRepAdaptor_Surface(found)
                assert cyl.GetType() == GeomAbs_Cylinder
                row["passageMm"] = cyl.Cylinder().Radius() * 2
                if key == "33":
                    (shoulder,) = [
                        f
                        for f, (n, _) in zip(items(a), face_map["bodies"]["180"]["faceMap"])
                        if n == 7
                    ]
                    row["shoulderMm"] = 2 * BRepAdaptor_Surface(shoulder).Cylinder().Radius()
                    assert abs(row["passageMm"] - row["shoulderMm"] - 0.02) < 1e-8
                row["passageCommonMm3"] = [
                    common(place(a, withdraw(q["liftMm"], p)), revised[-1])["volumeMm3"]
                    for q in checks
                ]
                assert max(row["passageCommonMm3"]) < 1e-8
            figure(j, original, revised, figures / f"joint-{key}.png")
        print(key, round(span, 5), row.get("passageCommonMm3"), flush=True)
    headers = list(dict.fromkeys(k for row in records for k in row))
    with (OUT / "joints.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, headers)
        writer.writeheader()
        writer.writerows(records)
    write(
        OUT / "verification.json",
        dict(
            parameters=P,
            step=digest,
            records=records,
            checks=data,
            assembly=reopened,
            comparison=comparison,
            fits=fits,
            topology=face_map,
            controls=json.loads((path / "control.json").read_text()),
        ),
    )


if __name__ == "__main__":
    report()
