"""Combine the final CAD report and matching, local Explorer captures."""

from html import escape
import json
from assembly import STEP
from source import AUDIT, OUT, sha


def review():
    results = json.loads((OUT / "verification.json").read_text())
    assert results["step"] == sha(STEP)
    runs = json.loads((AUDIT / "browser/review.json").read_text())
    paths = json.loads((OUT / "models/asset-paths.json").read_text())
    assert not runs["errors"]
    assert all(r["paths"] == paths for r in runs["runs"] if r["name"] == "threaded")
    assert len([r for r in runs["runs"] if r.get("inspection")]) == 2
    records = results["records"]
    pairs = [r for r in records if r["status"] == "threaded"]
    assert len(pairs) == 48 and len(records) == 49
    assert all(max(r["withdrawalCommonMm3"]) == 0 for r in pairs)
    assert [r["joint"] for r in pairs if r["seatedCommonMm3"]] == ["81"]
    by_joint = {r["joint"]: r for r in pairs}
    definitions = results["assembly"]["bodies"]
    assert all(b["valid"] and b["closed"] for b in definitions.values())
    assert results["assembly"]["maxPoseError"] == 0
    designs = len({r["sourceDefinition"] for r in pairs})
    placements = len(results["assembly"]["instances"]) - 1
    withdrawals = sum(len(r["withdrawalCommonMm3"]) for r in pairs)
    x73, y73, _ = by_joint["73"]["originXYZ"]
    x33, y33, _ = by_joint["33"]["originXYZ"]
    lower, upper = results["controls"]["derivedShoulder"]["bounds"]
    sections = ["11", "67", "73", "33", "43", "54.11", "59.7", "50", "68", "81"]
    pivot, post = results["fits"]["11"], results["fits"]["67"]
    j = by_joint["11"]
    x11, y11, _ = j["originXYZ"]
    ref_gap = max(r["gapMm"] for r in post["seatControls"].values())
    nearest = min(r["headConeGapMm"] for r in post["neighbors"].values())

    def picture(src, title):
        assert (OUT / src).is_file()
        return f'<a href="{src}"><img src="{src}" alt="{title}" loading="lazy"></a>'

    def section(k):
        measured = f"sections/joint-{k}.png"
        # Optional local illustrations apply only to the STEP they were drawn from.
        annotated = f"sections/{results['step'][:16]}/joint-{k}.png"
        if (OUT / annotated).is_file():
            return (
                picture(annotated, f"Annotated section through joint {k}")
                + f'<p><a href="{measured}">View section with millimetre axes</a></p>'
            )
        return picture(measured, f"Section through joint {k}")

    def captures(name, caption):
        return "".join(
            f"<figure>{picture(f'../../../artifacts/thread-study/browser/{variant}-{name}.png', caption)}"
            f"<figcaption>{variant.title()} · {caption}</figcaption></figure>"
            for variant in ["original", "threaded"]
        )

    rows = []
    for r in records:
        k = r["joint"]
        link = f'<a href="sections/joint-{k}.png">{k}</a>' if k in sections else k
        flag = ' class="flag"' if k in ("81", "67") else ""
        dims = "".join(
            f"<td>{r[v]:.4f}</td>" if v in r else "<td>—</td>"
            for v in ("nominalMm", "minorMm", "pitchMm", "sampledMidDepthSpanMm", "sampledTurns")
        )
        rows.append(
            f"<tr{flag}><th>{link}</th><td>{escape(r.get('receiver', 'Unresolved'))}</td>"
            f"{dims}<td>{r['seatedCommonMm3']:.6f}</td>"
            f"<td>{escape(r['notes'] or 'Clear at all four samples')}</td></tr>"
        )
    (OUT / "review.html").write_text(f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>ML-01 · Movement threads</title>
<style>
body{{margin:4vw auto;padding:0 4vw;max-width:1160px;color:#183346;background:#fbfaf7;
font:16px/1.53 system-ui,sans-serif}} h1,h2{{font:normal clamp(30px,5vw,58px)/1.1 Georgia,serif;
margin:.45em 0}} h2{{font-size:30px;margin-top:1.55em;border-top:1px solid #b1b8b8;padding-top:.7em}}
p{{max-width:79ch}} a{{color:#8e4518;text-underline-offset:.2em}} small{{letter-spacing:.13em}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,440px),1fr));gap:16px}}
img{{width:100%;display:block}}figure{{margin:0}}figcaption{{margin-top:.4em}} nav{{display:flex;
gap:1.6em;flex-wrap:wrap;margin:1.8em 0}}.scroll{{overflow:auto}}table{{border-collapse:collapse;
font:14px/1.4 system-ui;font-variant-numeric:tabular-nums}}td,th{{text-align:right;padding:.65em;
border-bottom:1px solid #d5dad9}}tr>:last-child,tr>:nth-child(2){{text-align:left}}.flag{{background:#ffead1}}
code{{overflow-wrap:anywhere}}
</style>
<main><small>ML-01 &nbsp; / &nbsp; PRIVATE CAD REVIEW</small>
<h1>Movement threads</h1>
<p>{len(pairs)} screw and bore pairs across {designs} screw designs. All {len(definitions)} changed solid definitions
were closed and valid after STEP import. The assembly retained all {placements} occurrence placements.</p>
<nav><a href="{STEP.name}">Threaded STEP</a><a href="joints.csv">Joint data</a>
<a href="verification.json">Verification data</a><a href="#joints">All {len(records)} screws</a></nav>
<h2>11 · Reconstructed motion works pivot</h2>
<p>Section the STEP parallel to XZ at Y = {y11:.6f} mm, near X = {x11:.6f} mm.
The three other uses of the same screw support a Ø{pivot["minorDiameterMm"]:.3f} mm minor
diameter. The rebuilt inner wall preserves the original drill point and the smooth
Ø{pivot["pivotOuterDiameterMm"]:.3f} mm pivot. The pinion retains {pivot["radialClearanceMm"]:.3f} mm radial clearance.</p>
<p>The reopened screw and bore both measure {j["measuredMalePitchMm"]:.3f} mm median pitch.
The sampled engaged span is {j["sampledMidDepthSpanMm"]:.3f} mm ({j["sampledTurns"]:.2f} turns).
The nominal wall is {pivot["rootWallMm"]:.4f} mm at the groove root and {pivot["lipWallMm"]:.3f} mm at the entry.
The flat screw head contacts the full {pivot["seatedContactAreaMm2"]:.4f} mm² ring around the entry.</p>
{section("11")}
<div class="grid">{captures("screw-11", "Motion works screw")}{captures("bore-11", "Pivot bore")}</div>
<h2>67 · Unresolved setting mechanism screw</h2>
<p>Matching screws 42 and 46 sit within {ref_gap:.4f} mm of matching {post["includedAngleDeg"]:.0f}°
countersinks. Screw 67 has no such seat. A temporary clearance cut removed the shank interference
but left the cone {post["trialHeadToPlateGapMm"]:.4f} mm away from the plate. The nearest
of the six surrounding components remains {nearest:.4f} mm from that cone, including checks
of both setting spring alternatives.</p>
<p>The delivered model preserves the original solid post and the original
{post["sourceAndDerivedCommonMm3"]:.6f} mm³ intersection. A drawing or assembled view
showing the intended head support is needed to justify a repair.</p>
{section("67")}
<h2>Winding bridge and setting lever</h2>
<p>Open a section for a closer view. In the STEP, cut parallel to XZ at Y = {y73:.3f} mm
through screw 73, near X = {x73:.3f} mm. Screw 33 is at X = {x33:.3f} mm, Y = {y33:.3f} mm.
The green profiles show the smooth bridge passage and the mainplate shoulder bearing.</p>
<div class="grid">{section("73")}{section("33")}</div>
<h2>Explorer close-ups</h2>
<div class="grid">{captures("screw-73", "Winding bridge screw")}{captures("bore-73", "Mainplate bore")}</div>
<h2>Other sections</h2>
<p>43 shows the {by_joint["43"]["shankLengthToTipMm"]:.2f} mm shank. 54.11 and 59.7 are radial fasteners. 50 uses a separate
thread phase for the shared arbor. 68 has short engagement. 81 retains a shoulder overlap.</p>
<div class="grid">{"".join(section(k) for k in sections[4:])}</div>
<h2 id="joints">Seated and withdrawal checks</h2>
<p>The reconstructed threads are single-start, right-hand, truncated 60° V profiles.
Pitches and clearances are illustrative. No maker thread specification was found.
Span measures axial overlap of sampled flank trains at mid-depth. Turns equal span divided by pitch.
All {withdrawals} sampled withdrawals cleared their mating parts. These samples do not establish continuous
clearance, load capacity or manufacturing fit.</p>
<p>The highlighted rows need review. 67 retains its original geometry.
81 retains {upper[2] - lower[2]:.3f} mm of overlap at the shoulder outside the thread. Volume is the seated
solid intersection with the receiver or, for 67, the mainplate.</p>
<div class="scroll"><table><thead><tr><th>Joint</th><th>Receiver</th><th>Shank Ø<br>mm</th>
<th>Bore Ø<br>mm</th><th>Pitch<br>mm</th><th>Span<br>mm</th><th>Turns</th>
<th>Volume<br>mm³</th><th>Finding</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
<h2>Assembled and separated views</h2>
<div class="grid">{captures("back", "Back")}{captures("front", "Front")}{captures("separated", "Separated")}</div>
<p>STEP SHA-256 <code>{results["step"]}</code></p></main></html>""")


if __name__ == "__main__":
    review()
