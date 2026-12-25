"""Preserve original AP214 graph, including invalid/empty exceptions.

Only the hash-locked source and OCCT single-solid writer output are accepted.
Transfer each changed CLOSED_SHELL with its complete surface/pcurve graph.
Re-exporting the entire XCAF document would reprocess unrelated fragile BReps.
"""

from collections import defaultdict
import json
import re

from cut import groups
from source import AUDIT, OUT, SRC, HASH, sha, write

STEP = OUT / "ml01-threaded.step"
ENTITY = re.compile(rb"^#(\d+)\s*=\s*(.+?);[ \t]*\r?$", re.M | re.S)
LINK = re.compile(rb"#(\d+)")


def parse(path):
    return {int(i): v for i, v in ENTITY.findall(path.read_bytes())}


def refs(expr):
    return [int(i) for i in LINK.findall(expr)]


def ref(i):
    return b"#" + str(i).encode()


def replace(expr, changes):
    return LINK.sub(lambda m: ref(changes.get(int(m[1]), int(m[1]))), expr)


def closure(data, roots):
    todo = list(roots)
    seen = set()
    while todo:
        k = todo.pop()
        if k not in seen:
            seen.add(k)
            todo.extend(refs(data[k]))
    return seen


# Keep screw 67 and the dial occurrences smooth. All occurrences of d123
# now share a single threaded definition, including the motion works pivot.
VARIANTS = {"9": [3370, 3374], "192b": [3378]}


def assemble(joints, folder=AUDIT / "bodies"):
    assert sha(SRC) == HASH
    tasks = groups(joints)
    data = parse(SRC)
    assert len(data) == 812585 and min(data) == 10 and max(data) == 812594
    idx = defaultdict(dict)
    for k, v in data.items():
        name = v.partition(b"(")[0]
        if name in (
            b"PRODUCT_DEFINITION_SHAPE",
            b"SHAPE_DEFINITION_REPRESENTATION",
            b"SHAPE_REPRESENTATION_RELATIONSHIP",
            b"CONTEXT_DEPENDENT_SHAPE_REPRESENTATION",
            b"PRODUCT_RELATED_PRODUCT_CATEGORY",
            b"STYLED_ITEM",
        ):
            links = refs(v)
            idx[name][
                links[
                    -1 if name in (b"CONTEXT_DEPENDENT_SHAPE_REPRESENTATION", b"STYLED_ITEM") else 0
                ]
            ] = k
    orig = data.copy()
    new_id = max(data)
    drop, add_styles, old_styles = set(), [], set()
    report = {}
    for key in tasks:
        part = int(key.rstrip("b"))
        meta = json.loads((folder / f"{key}.json").read_text())
        assert sha(folder / f"{key}.step") == meta["stepHash"]
        body = parse(folder / f"{key}.step")
        (shell,) = [k for k, v in body.items() if v.startswith(b"CLOSED_SHELL(")]
        product = 810800 + part
        pds = idx[b"PRODUCT_DEFINITION_SHAPE"][product]
        sdr = idx[b"SHAPE_DEFINITION_REPRESENTATION"][pds]
        rep = refs(orig[sdr])[1]
        link = idx[b"SHAPE_REPRESENTATION_RELATIONSHIP"][rep]
        brep = refs(orig[link])[1]
        oldsolid, context = refs(orig[brep])
        (oldshell,) = refs(orig[oldsolid])
        assert orig[oldshell].startswith(b"CLOSED_SHELL(")
        oldfaces = refs(orig[oldshell])
        assert len(oldfaces) == meta["sourceFaces"], (key, len(oldfaces), meta["sourceFaces"])
        # Duplicate only the definition, keeping both transformation operands
        # and the original occurrence and component relationship identifiers.
        if key in VARIANTS:
            formation = refs(orig[product])[0]
            prod = refs(orig[formation])[0]
            category = idx[b"PRODUCT_RELATED_PRODUCT_CATEGORY"][prod]
            clone = {}
            for k in (prod, category, formation, product, pds, sdr, rep, link, brep, oldsolid):
                new_id += 1
                clone[k] = new_id
            for k, dest in clone.items():
                data[dest] = replace(orig[k], clone)
            for usage in VARIANTS[key]:
                assert refs(orig[usage])[1] == product
                dep = idx[b"CONTEXT_DEPENDENT_SHAPE_REPRESENTATION"][
                    idx[b"PRODUCT_DEFINITION_SHAPE"][usage]
                ]
                placement = refs(orig[dep])[0]
                assert refs(orig[placement])[0] == rep
                for k in (placement, usage):
                    data[k] = replace(orig[k], clone)
            dest_solid = clone[oldsolid]
        else:
            dest_solid = oldsolid
            drop.update(closure(orig, [oldshell]))
        imported = {}
        for k in sorted(closure(body, [shell])):
            new_id += 1
            imported[k] = new_id
        for k, dest in imported.items():
            data[dest] = replace(body[k], imported)
        data[dest_solid] = replace(orig[oldsolid], {oldshell: imported[shell]})
        faces = refs(data[imported[shell]])
        assert len(faces) == len(meta["mapping"])
        for face, (source_index, thread) in zip(faces, meta["mapping"]):
            original = oldfaces[source_index - 1]
            style = idx[b"STYLED_ITEM"].get(original)
            if style:
                new_id += 1
                data[new_id] = replace(orig[style], {original: face})
                add_styles.append(new_id)
        if key not in VARIANTS:
            old_styles.update(idx[b"STYLED_ITEM"][f] for f in oldfaces if f in idx[b"STYLED_ITEM"])
        report[key] = dict(
            sourceSolid=oldsolid,
            derivedSolid=dest_solid,
            shell=imported[shell],
            faceMap=meta["mapping"],
            stepFaces=faces,
            newFaces=meta["newFaces"],
            changed=meta["changed"],
            removedMm3=meta["removed"],
            restoredMm3=meta["restoredMm3"],
        )
    presentation = refs(orig[809652])
    styles = [i for i in presentation[:-1] if i not in old_styles] + add_styles
    data[809652] = (
        b"MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',("
        + b",\n".join(b",".join(map(ref, styles[i : i + 9])) for i in range(0, len(styles), 9))
        + b"),"
        + ref(presentation[-1])
        + b")"
    )
    # Prune superseded geometry while retaining every shared dependency.
    drop.update(old_styles)
    keep = {r for k, v in data.items() if k not in drop for r in refs(v) if r in drop}
    drop.difference_update(closure(data, keep))
    assert old_styles <= drop
    OUT.mkdir(exist_ok=True, parents=True)
    header = SRC.read_bytes().split(b"DATA;")[0]
    header = header.replace(
        b"'Unknown'),\r\n/* implementation_level",
        b"'Private illustrative thread reconstruction'),\r\n/* implementation_level",
    )
    header = header.replace(b"'ml01 zweigesicht',", b"'ml01 threaded reconstruction',")
    tmp = STEP.with_suffix(".tmp")
    with tmp.open("wb") as stream:
        stream.write(header + b"DATA;\n")
        for k, v in data.items():
            if k not in drop:
                stream.write(ref(k) + b"=" + v + b";\n")
        stream.write(b"ENDSEC;\nEND-ISO-10303-21;\n")
    tmp.replace(STEP)
    write(AUDIT / "face-map.json", dict(source=HASH, step=sha(STEP), bodies=report))
    print(STEP, STEP.stat().st_size, sha(STEP))


if __name__ == "__main__":
    assemble(json.loads((AUDIT / "joints.json").read_text()))
