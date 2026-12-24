"""Re-tessellate only verified replacements, retain source bytes for all other meshes."""

import gzip
import hashlib
import json
from pathlib import Path
import struct
import numpy as np
from OCP.BRep import BRep_Tool
from OCP.GeomLProp import GeomLProp_SLProps
from OCP.TopLoc import TopLoc_Location
from OCP.TopAbs import TopAbs_REVERSED

from assembly import STEP
from cut import read_brep
from geometry import items
from source import AUDIT, OUT, ROOT, HASH, SRC, BASE, MANIFEST, sha, write, world
from export_assembly import Glb, tessellate
from extract_movement import extract

VARIANT_IDS = {"9": 1009, "123": 1123, "192b": 1192}
MODEL = OUT / "models"
ORIGINAL = ROOT / "assets/generated"
FINISH = json.loads((BASE / "finish-surfaces.json").read_text())
SURFACE = BASE / Path(FINISH["file"]).name


def surface_id(key):
    return "d_0_1_1_" + str(VARIANT_IDS.get(key, key))


def original_block(key):
    entry = FINISH["definitions"][key]
    return np.fromfile(
        SURFACE, dtype="<f4", offset=entry["byteOffset"], count=4 * entry["vertexCount"]
    ).reshape(-1, 4)


def roles(key):
    if key not in FINISH["definitions"]:
        return {}
    # Recover the *reviewed* roles, including the manually selected pads and
    # steel faces. Refuse inference if a CAD face has multiple vertex roles.
    path = ROOT / "artifacts/finishing-cad/sidecars" / f"{key}.bin"
    assert sha(path) == FINISH["definitions"][key]["sourceSidecarSha256"]
    sidecar = np.fromfile(path, dtype="<f4").reshape(-1, 10)
    annotations = original_block(key)
    result = {}
    for i, role in np.unique(np.column_stack([sidecar[:, 9], annotations[:, 3]]), axis=0):
        assert i not in result, (key, i)
        result[int(i)] = int(role)
    return result


def mesh_body(path, key, metadata):
    body = read_brep(path / f"{key}.brep")
    original = "d_0_1_1_" + key.rstrip("b")
    lookup = roles(original)
    mesh, count, missing, _ = tessellate(body, 0.002, 0.22)
    assert count == len(metadata["faceMap"]) and not missing
    annotations = np.zeros((len(mesh.vertices), 4), dtype="<f4")
    offset = 0
    normals = mesh.vertex_normals.copy()
    thread_triangles = 0
    for face, (n, owner) in zip(items(body), metadata["faceMap"]):
        poly = BRep_Tool.Triangulation_s(face, TopLoc_Location())
        if owner:
            thread_triangles += poly.NbTriangles()
        props = GeomLProp_SLProps(BRep_Tool.Surface_s(face), 1, 1e-9)
        sign = -1 if face.Orientation() == TopAbs_REVERSED else 1
        role = lookup[n] if lookup else 0
        for index in range(1, poly.NbNodes() + 1):
            uv = poly.UVNode(index)
            props.SetParameters(uv.X(), uv.Y())
            normal = normals[offset]
            if props.IsNormalDefined():
                analytic = np.asarray(props.Normal().Coord()) * sign
                if owner or np.dot(normal, analytic) > 0.866 or np.linalg.norm(normal) < 1e-6:
                    normal = analytic
            if np.linalg.norm(normal) < 1e-6:
                normal = np.array([0, 0, sign])
            annotations[offset] = [*normal, role]
            offset += 1
    assert offset == len(mesh.vertices) and thread_triangles > 0
    assert np.max(abs(np.linalg.norm(annotations[:, :3], axis=1) - 1)) < 0.001
    # Faces with a source finish keep a separate analytic normal. For other
    # receivers the neutral material uses the new analytic normals directly.
    mesh.vertex_normals = annotations[:, :3].astype(float)
    print("Tessellated", key, len(mesh.faces), thread_triangles, flush=True)
    return mesh, annotations if lookup else None, thread_triangles


def package(file, data):
    file.write_bytes(data)
    file.with_suffix(file.suffix + ".gz").write_bytes(gzip.compress(data, compresslevel=9, mtime=0))


def assemble_assets():
    digest = sha(STEP)
    path = AUDIT / digest[:16]
    audit = json.loads((path / "reopened.json").read_text())
    faces = json.loads((AUDIT / "face-map.json").read_text())
    assert digest == audit["step"] == faces["step"]
    assert sha(SRC) == HASH == MANIFEST["source"]["sha256"] == FINISH["sourceStepSha256"]
    assert sha(SURFACE) == FINISH["sha256"]
    file = ORIGINAL / "zweigesicht.glb"
    assert sha(file) == MANIFEST["summary"]["glbSha256"]
    raw = file.read_bytes()
    (length,) = struct.unpack_from("<I", raw, 12)
    doc = json.loads(raw[20 : 20 + length])
    data = raw[28 + length :]
    glb = Glb()
    for name in ("nodes", "scenes", "scene", "asset"):
        glb.doc[name] = doc[name]
    glb.doc["asset"]["extras"]["derivedStepSha256"] = digest
    manifest = json.loads((BASE / "assembly-manifest.json").read_text())
    manifest["derived"] = dict(
        path=str(STEP.relative_to(ROOT)),
        sha256=digest,
        units="mm",
        linearDeflectionMm=0.002,
        angularDeflectionRadians=0.22,
    )
    records = {r["id"]: r for r in manifest["instances"]}
    nodes = {n["name"]: n for n in glb.doc["nodes"]}
    assert records.keys() == nodes.keys()
    blocks = {k: original_block(k) for k in FINISH["definitions"]}
    variants, meshes, counts, metrics = {}, {}, {}, {}
    for src in doc["meshes"]:
        key = src["name"]
        if key.split("_")[-1] in audit["bodies"] and key.split("_")[-1] not in VARIANT_IDS:
            continue
        # Copy unchanged exporter arrays byte-for-byte, including recovery inputs.
        primitive = src["primitives"][0]
        material = doc["materials"][primitive["material"]]
        primitive["material"] = len(glb.doc["materials"])
        glb.doc["materials"].append(material)
        for obj, field in [
            (primitive["attributes"], "POSITION"),
            (primitive["attributes"], "NORMAL"),
            (primitive, "indices"),
        ]:
            acc = doc["accessors"][obj[field]]
            view = doc["bufferViews"][acc["bufferView"]]
            start = view["byteOffset"]
            chunk = data[start : start + view["byteLength"]]
            view["byteOffset"] = len(glb.data)
            glb.data.extend(chunk)
            acc["bufferView"] = len(glb.doc["bufferViews"])
            glb.doc["bufferViews"].append(view)
            obj[field] = len(glb.doc["accessors"])
            glb.doc["accessors"].append(acc)
        meshes[key] = len(glb.doc["meshes"])
        glb.doc["meshes"].append(src)
    for key in audit["bodies"]:
        sid = surface_id(key)
        original = "d_0_1_1_" + key.rstrip("b")
        mesh, block, threaded = mesh_body(path, key, faces["bodies"][key])
        if block is not None:
            blocks[sid] = block
        mat = next(m for m in doc["materials"] if m["name"] == original)
        meshes[sid] = glb.mesh(sid, mesh, mat["pbrMetallicRoughness"]["baseColorFactor"][:3])
        metrics[key] = dict(
            triangles=len(mesh.faces),
            threadTriangles=threaded,
            degenerate=int((mesh.area_faces < 1e-14).sum()),
            vertices=len(mesh.vertices),
        )
        if key in VARIANT_IDS:
            variants[sid] = original
        for i, info in audit["instances"].items():
            if info["body"] != key:
                continue
            assert info["source"] == original
            m = world(i)
            points = mesh.vertices @ m[:3, :3].T + m[:3, 3]
            record = records[i]
            record.update(
                triangles=len(mesh.faces),
                boundsWorldMm=[points.min(0).tolist(), points.max(0).tolist()],
            )
            if key in VARIANT_IDS:
                nodes[i]["extras"]["surfaceId"] = sid
            counts[i] = metrics[key]
    for i, node in nodes.items():
        if "mesh" in node:
            node["mesh"] = meshes[node["extras"].get("surfaceId", records[i]["definitionId"])]
        if records[i]["isAssembly"]:
            records[i]["boundsWorldMm"] = None
    for i, record in reversed(records.items()):
        if record["parentId"] and record["boundsWorldMm"] is not None:
            parent = records[record["parentId"]]
            bounds = np.array((parent["boundsWorldMm"] or []) + record["boundsWorldMm"])
            parent["boundsWorldMm"] = [bounds.min(0).tolist(), bounds.max(0).tolist()]
    full = OUT / "zweigesicht.glb"
    glb.write(full)
    movement = extract(full, OUT / "zweigesicht-movement.glb")
    summary = manifest["summary"]
    summary.update(
        uniqueTriangles=sum(
            glb.doc["accessors"][m["primitives"][0]["indices"]]["count"] // 3
            for m in glb.doc["meshes"]
        ),
        instancedTriangles=sum(r.get("triangles", 0) for r in records.values()),
        renderedLeafDefinitions=len(meshes),
        uniqueLeafDefinitions=len(meshes) + 1,
        uniqueDefinitionsExcludingRoot=summary["uniqueDefinitionsExcludingRoot"] + len(variants),
        glbSha256=sha(full),
        glbBytes=full.stat().st_size,
    )
    manifest["derived"]["variants"] = variants
    write(OUT / "assembly-manifest.json", manifest)
    write(path / "meshing.json", dict(metrics=metrics, occurrences=counts, movement=movement))
    MODEL.mkdir(exist_ok=True)
    packed = bytearray()
    entries = {}
    for key, block in blocks.items():
        entries[key] = dict(byteOffset=len(packed), vertexCount=len(block))
        packed.extend(block.tobytes())
    token = hashlib.sha256(packed).hexdigest()
    filename = f"finish-surfaces-{token[:12]}.bin"
    package(MODEL / filename, packed)
    manifest = dict(
        FINISH,
        definitions=entries,
        derivedStepSha256=digest,
        file="/models/threaded/" + filename,
        sha256=token,
    )
    write(OUT / "finishes.json", manifest)


def prepare():
    manifest = json.loads((OUT / "assembly-manifest.json").read_text())
    finishes = json.loads((OUT / "finishes.json").read_text())
    digest = sha(STEP)
    assert manifest["derived"]["sha256"] == digest == finishes["derivedStepSha256"]
    assert sha(MODEL / Path(finishes["file"]).name) == finishes["sha256"]
    assets = json.loads((AUDIT / "optimization-report.json").read_text())["assets"]
    optimized = {row["output"]: row for row in assets}
    paths = {}
    for role in ("overview", "catalog"):
        file = OUT / "optimized" / f"{role}.glb"
        row = optimized[file.name]
        assert row["derivedStepSha256"] == digest
        assert sha(OUT / row["input"]) == row["inputGlbSha256"]
        assert sha(file) == row["outputGlbSha256"]
        name = f"{role}-{row['outputGlbSha256'][:12]}.glb"
        package(MODEL / name, file.read_bytes())
        paths[role] = "/models/threaded/" + name
    finishes["overview"] = paths["overview"]
    for name, obj in [
        ("assembly-manifest", manifest),
        ("finish-surfaces", finishes),
        ("asset-paths", paths),
    ]:
        package(MODEL / (name + ".json"), json.dumps(obj, separators=(",", ":")).encode())
    print(paths)


if __name__ == "__main__":
    import sys

    prepare() if "--prepare" in sys.argv else assemble_assets()
