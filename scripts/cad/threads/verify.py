"""Fresh solid Boolean commons along the unfastening helix (local +Z)."""

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
import traceback

import numpy as np
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common

from assembly import STEP
from cut import groups, read_brep
from geometry import items, place, volume
from sections import pitch
from source import AUDIT, bbox, sha, write


def common(a, b):
    op = BRepAlgoAPI_Common(a, b)
    assert op.IsDone()
    result = op.Shape()
    n = len(list(items(result)))
    return dict(
        faces=n, volumeMm3=volume(result) if n else 0.0, bounds=bbox(result).tolist() if n else None
    )


def withdraw(dz, lead):
    angle = math.tau * dz / lead
    c, s = math.cos(angle), math.sin(angle)
    return [[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, dz], [0, 0, 0, 1]]


def check(j, root, sample):
    filename = root / "checks" / f"{j['key']}-{sample}.json"
    p = j["pitch"]
    stroke = j["bore"][1] - j["tip"] + p
    dz = [0.0, 0.343 * p, 0.523 * stroke, stroke][sample]
    row = dict(key=j["key"], sample=sample, liftMm=dz, rotationTurns=dz / p)
    if filename.exists():
        cached = json.loads(filename.read_text())
        if all(cached[k] == v for k, v in row.items()):
            return cached
    m = np.linalg.inv(j["toHost"])
    a = read_brep(root / (j["screwBody"] + ".brep"))
    b = place(read_brep(root / (j["hostBody"] + ".brep")), m)
    if not sample:
        row["pitchMm"] = pitch(j, a, b)
        before = read_brep(AUDIT / f"{j['design']}.brep")
        receiving = place(read_brep(AUDIT / f"{j['receiver']}.brep"), m)
        row["original"] = common(before, receiving)
    row["derived"] = common(place(a, withdraw(dz, p)) if dz else a, b)
    write(filename, row)
    return row


def verify(workers=5):
    root = AUDIT / sha(STEP)[:16]
    assert json.loads((root / "reopened.json").read_text())["step"] == sha(STEP)
    (root / "checks").mkdir(exist_ok=True)
    js = json.loads((AUDIT / "joints.json").read_text())
    groups(js)
    rows = {j["key"]: j for j in js}
    checked = [j for j in js if "host" in j]
    checked.sort(key=lambda j: j["key"] not in ("11", "73", "33", "54.11", "54.12", "81"))
    with ProcessPoolExecutor(workers) as pool:
        futures = {
            pool.submit(check, j, root, sample): (j["key"], sample)
            for sample in range(4)
            for j in checked
        }
        failures = []
        for future in as_completed(futures):
            k, s = futures[future]
            try:
                row = future.result()
                print(k, s, row["derived"]["volumeMm3"], flush=True)
                rows[k].setdefault("checks", {})[s] = row
                result = row["derived"]
                if result["faces"]:
                    assert k == "81" and s == 0 and result["bounds"][0][2] >= -0.50001
                    row["exception"] = "Inherited shoulder/seat overlap, outside threaded span"
            except Exception:
                failures.append((k, s))
                traceback.print_exc()
    write(root / "report.json", dict(step=sha(STEP), joints=js, failures=failures))
    assert not failures, failures


if __name__ == "__main__":
    verify()
