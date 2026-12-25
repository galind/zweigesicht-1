# ML-01 movement threads

This private visualization reconstructs helical grooves in the screw and receiver
solids. The original assembly, reviewed public assets and source manifest remain
unchanged. All output paths below are local and ignored by Git.

## Inspect the assembly

Open `assets/generated/threaded/ml01-threaded.step` at millimetre scale. The local
review page gives section planes for the motion works pivot, winding bridge
and stepped setting-lever screw. Compare with the original assembly at
`assets/source-originals/ml01-zweigesicht.stp`.

Open `assets/generated/threaded/review.html` locally for ten paired sections,
matched Explorer captures and the joint table. The images use relative paths.
The same folder contains `joints.csv` and `verification.json` with occurrence
identities, measured intervals, face provenance, pitch samples, Boolean checks,
source controls and STEP hashes. Joint numbers abbreviate the movement child
path. Use the full occurrence column for joins.

For the local Explorer, start the dev server from the repository root.

```sh
NEXT_TELEMETRY_DISABLED=1 DO_NOT_TRACK=1 npm_config_offline=true \
  npm --prefix explorer run dev -- --hostname 127.0.0.1 --port 4173
```

Compare [original](http://127.0.0.1:4173/) and
[threaded](http://127.0.0.1:4173/?threads=1). Removing the query selects the
original. The dev middleware serves only runtime payloads from the derivative
folder on loopback. The STEP and reports stay outside the public directory.
Separation follows the existing presentation paths. The helical withdrawal
checks are separate CAD operations.

## Geometry and confidence

The workflow measures cylinders, shoulders, axial limits and placements
from the local source. The local joint table distinguishes straight shank
length from the overall length including a rounded tip. The available
reference imagery does not establish pitch, profile, thread direction or fit.

| Shank diameter (mm) | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Assumed pitch and lead (mm) | 0.10 | 0.12 | 0.15 | 0.17 | 0.19 |

[Parameters](../scripts/cad/threads/parameters.json) record the assumptions.
The reconstruction uses one right-hand start, a truncated 60° V, 0.035 pitch
radial clearance and root flats of 0.19 pitch externally and 0.20 internally.
Depth follows the measured radial stock plus clearance. A common external
design fits the smallest of its receivers. The helical cutters use ruled
B-spline flanks split into segments shorter than half a turn. A taper or
conical pullout limits the runout where space allows. Two short stacks
require cutting to the seat plane. Blind taps stop before drill points.
Radial dial retainers have a secondary conical lead to clear the crossing
holes. These assumptions require mechanical review before fabrication.

Screw 11 sits in a blind bore as wide as the smooth shank. The other three
uses of definition 123 agree on a smaller bore diameter. The reconstruction
uses that diameter to restore the inner wall of the mainplate post, cuts a
45° entry and taps the bore. It keeps the original drill point and the smooth
outer pivot. All four occurrences now share one threaded screw definition.

Screw 67 intersects a solid post. The two other movement uses of this screw
design, 42 and 46, have matching countersinks. A temporary clearance cut
leaves the head of 67 unsupported at its original placement. Neither setting
spring alternative provides a seat. The exported assembly preserves the
original screw and post pending evidence of the intended mounting.

The AP214 assembly retains source placements and occurrence relationships.
Only replacement shells and their dependencies come from the solid writer.
Splitting definition 9 keeps screw 67 and the dial copies smooth.
Screw 50 uses a separate phase of definition 192 for the second
instance of the shared tapped barrel arbor. The viewer keeps the original
occurrence and definition IDs and uses separate finish keys for variants.
Boolean history maps new faces to the source shank or bore for STEP colors
and reviewed Explorer surface roles.

## Checks and boundaries

- Compare plain STEP and XCAF imports, occurrence transforms, solid validity,
  topology and remapped face styles against the original. Keep existing
  [source exceptions](CAD_NOTES.md) and display recoveries.
- Check the bridge passage and the free shoulder on the first two pilots. Measure
  pitch and engagement from intersections with the reopened solids. Compare
  the seated and sampled helical withdrawal poses using solid intersections.
  These samples do not certify bearing capacity or continuous clearance.
- At 11, check seating contact, remaining wall, drill point and clearances
  to the wheel and pinion. At 67, compare the head with both known seats
  and measure the gap to surrounding components. Check the original
  interference at 67 and compare the shoulder overlap at 81 against an
  isolated source control. Keep measurements and section views local.
- Remesh only the changed definitions. The opt-in model increases the
  triangle count and transfer size. The headless check compares load costs
  and inspects both sides, separation, selection, the full catalog and
  recoveries. Captures and timing records stay outside Git.

## Reproduce locally

Use the existing `.venv-cad` with OCP, NumPy, SciPy and Matplotlib, and the
installed asset and Explorer Node dependencies. See [CAD setup](CAD_NOTES.md)
for the baseline `assets/generated/{assembly-manifest.json,zweigesicht.glb}`
and `artifacts/finishing-cad/sidecars/`. Their hashes must match the reviewed
assets. The sibling Atelier CSV is optional and is only read for comparison.

```sh
scripts/cad/threads/run.sh
# With the loopback server above running and local Playwright and Chromium available
node scripts/cad/threads/browser.mjs
.venv-cad/bin/python scripts/cad/threads/review.py
```

The driver checks the original hash and independently finds coaxial cylinders
across the source tree. It runs pilots for 73, 33 and 11 before the full cuts,
then exports, reopens, verifies and meshes the assembly. It uses the project
GLB validator, Meshopt and Three.js loader checks with `--threaded`. Work files
live in `artifacts/thread-study/`. Per-body caches include code and parameters.
Reopened solids and intersection results are keyed by the derived STEP digest.

The optional browser check uses a local Playwright installation. Set
`PLAYWRIGHT_MODULE` to its absolute `index.mjs` path and `CHROME_PATH` to a
local headless Chromium executable if needed. Audio, external requests and
service workers are disabled during verification. Captures and load records
are under `artifacts/thread-study/browser/`. Keep generated assets and
inspection evidence private. [Release gates](RELEASE_GATES.md) still apply.
