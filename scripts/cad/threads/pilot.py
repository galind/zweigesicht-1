"""Pilot gate. Reopen individual STEP solids before cutting the whole movement."""

import json
import numpy as np
from OCP.STEPControl import STEPControl_Reader
from cut import cut, groups, read_brep
from geometry import solid, place
from sections import figure, pitch
from source import AUDIT, write
from verify import common, withdraw


def pilot():
    js = json.loads((AUDIT / "joints.json").read_text())
    for key in ("73", "33", "11"):
        # 73 and 11 make different cuts in the same mainplate definition.
        path = AUDIT / "pilots" / key
        path.mkdir(parents=True, exist_ok=True)
        j = next(row for row in js if row["key"] == key)
        tasks = groups([j])
        pair, originals = [], []
        for body in (j["screwBody"], j["hostBody"]):
            cut(body, tasks[body], path)
            reader = STEPControl_Reader()
            assert "RetDone" in str(reader.ReadFile(str(path / (body + ".step"))))
            assert reader.TransferRoots() == 1
            inverse = np.linalg.inv(j["toHost"]) if pair else np.eye(4)
            pair.append(place(solid(reader.OneShape()), inverse))
            originals.append(place(read_brep(AUDIT / (body + ".brep")), inverse))
        spacings = pitch(j, *pair)
        checks = [
            common(place(pair[0], withdraw(d, j["pitch"])), pair[1])
            for d in (0, 0.061, 0.284, 0.57, 1.1)
        ]
        assert all(not c["faces"] for c in checks)
        figure(j, originals, pair, path / f"{key}.png")
        write(path / f"{key}.json", dict(spacings=spacings, checks=checks))


if __name__ == "__main__":
    pilot()
