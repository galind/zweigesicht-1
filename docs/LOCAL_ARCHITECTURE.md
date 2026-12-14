# Application architecture

`explorer/` uses React/TypeScript, vinext/Vite and Three.js. `app/page.tsx` owns the explorer UI. The root `vercel.json` owns deployment packaging.

## Authority and assets

- `explorer/public/models/assembly-manifest.json`: runtime source identities and immutable occurrence matrices. Source paths become `p_` IDs; reusable definitions use `d_` IDs. Millimetres and source axes are preserved.
- `assets/authored/`: reviewed labels, scope, mechanism groups, dial/hand/case configuration and focused separation.
- `assets/derived/complete-separation.json`: generated whole-movement offsets, separate from authored mounting rules.
- `asset-paths.json` and `finish-surfaces.json` in the runtime models directory: active content-hashed GLBs and source-face buffer. The diamond STL and case recovery have explicit hashes in their loaders.
- `assets/source-manifest/`: URLs, hashes and reference provenance. Original sources, conversion caches and analysis evidence are ignored.

`MovementViewer` owns geometry, immutable source matrices, presentation transforms, camera state and resource lifetime. React sends discrete intent and receives snapshots for presentation/camera changes. The viewer uses one render scheduler with bounded damping and transition tails; an eligible assembled movement keeps that scheduler active. Separation and inventory return to on-demand rendering. Visibility, resize, interaction and recovery wake it. Clock-only frames do not notify Explorer React; inspection and explicit WebMCP snapshots retain diagnostic counters.

`GraphicsResources.ts` shares renderer settings, studio lighting, PMREM allocation and deduplicated disposal. `CameraFrame.ts`, native viewer buttons, Sheet and `useTextScalePreview` share interaction primitives.

## Explorer

`MovementViewer` opens on negative source Z with negative Y up. `mechanisms.json` supplies six groups; `explosion.json` supplies focused host/release paths. Whole-movement disassembly uses the generated complete-separation offsets. Presentation translations compose outside source matrices; zero separation returns to exact endpoints. All parts has independent framing/flip state.

One active-panel value coordinates Explorer sheets and menus. The full-viewport canvas sits behind the identity, reading/acknowledgement/settings panels and bottom controls. Phone Menu and More expose secondary actions. Search defaults to displayed physical components and can include the entire CAD hierarchy. Renderer visibility supplies search status; selection and isolation are separate actions.

Dial visibility is one shared intent, initially false. Both selected dial/hand packets must be complete before either is fitted. Legacy visibility aliases normalize to the same value; conflicting API visibility inputs are rejected. Hand shapes are independent and changing hidden preferences does not enable a dial. Reset preserves side and configuration. WebMCP uses the same validated controller actions and unregisters on unmount.

The catalog promise coalesces optional requests, including the hash-checked original-face d54 recovery. A complete case and a complete dial pair have independent gates. Failed loads retain preferences and retry; stale completion cannot restore old intent. Shared recovery geometry serves four catalog occurrences, two in the fitted case. Discarded loads and partially constructed resources are disposed.

The fitted case has 41 leaves. Focus, All parts, raw external inspection and isolation can hide it without clearing its preference. Selecting a fitted case part retains configured context. Crystals permit pointer selection through them while remaining catalog-selectable. Exterior alloy presets and Fine hand overrides are scoped to the reviewed occurrences; raw inspection retains its own finishes.

`WheelDisplayPose.ts` applies the 20 separately reviewed wheel-packet occurrence phases
without changing the source matrices, including in the spread layout. The [earlier contact review](REMAINING_WHEEL_CONTACT_REVIEW.md)
and [rear-display review](REAR_DISPLAY_ANIMATION.md) record these authored
placement phases and their evidence limits. `RunningMovement.ts` applies the separate
prescribed-motion overlay after those poses; see [running movement](RUNNING_MOVEMENT.md)
for the clock, geometry ownership, product-state policy and validation.

`CasePose.ts` stages upper withdrawal, lower withdrawal, CAD-X case turnover, lower reseating and upper reseating. Camera and attachments share an inverse rotation frame, leaving source case/movement matrices intact. Exact endpoints reuse original counterpart occurrences. Reversal continues from the displayed phase; reduced motion snaps. Hidden-case turns skip invisible withdrawal/reseating time. Lug disassembly vectors follow the current attachment frame, and camera refits defer during turnover. The four unresolved locking pins stay seated. Detailed constraints are in [CAD notes](CAD_NOTES.md).

`?inspect=1` dynamically loads the inspection panel and browser QA/benchmark modules. `?no3d=1` and `?text=200` are explicit verification modes. No database or visitor account is required.

## Extended verification

Run these commands from the repository root after the basic checks in the
[README](../README.md). Production HTTP examples use the local server at
`http://127.0.0.1:4176`.

The HTTP metadata check covers homepage social cards in the initial
HTML for X, Facebook and LinkedIn crawler user agents, clean canonical URLs for
query-string links and delivery of the preview image. The delivery check verifies
the movement payload hash and retired routes on the local build or live UAT.
Actual platform preview rendering and cache refreshes still need a deployed check.

The source/runtime regression suite additionally needs the ignored CAD inputs described in [CAD notes](CAD_NOTES.md):

```sh
node scripts/cad/review-runtime.mjs
```

See the [performance review](EXPLORER_PERFORMANCE.md) for paired startup measurements and frame sampling.

Browser runners use an existing Playwright installation and Chrome. Set `PLAYWRIGHT_MODULE` to its absolute `index.mjs` path and `CHROME_PATH` to the Chrome executable when they are not available through the defaults. No browser dependency is required by the application.

```sh
node scripts/review/loading-check.mjs http://127.0.0.1:4176
node scripts/review/explorer-check.mjs http://127.0.0.1:4176
node explorer/scripts/measure-build.mjs
```

`/?inspect=1` exposes lazy browser regression/benchmark tools and local delivery-failure fixtures. `?no3d=1` exercises fallback and `?text=200` enlarges root text. Browser viewport and synthetic touch checks do not establish physical-device or accessibility certification.

## Dependency maintenance

Keep the two npm lockfiles separate: `explorer/` is the application and
`scripts/assets/` is the offline Meshopt pipeline. The app's scoped
`overrides.oxfmt.tinypool` pins 2.1.2 to patch the formatter's exact 2.1.0
transitive dependency without a formatter upgrade. Revisit that override when
updating oxfmt. Vite 8.2.4 and source-map-js 1.2.2 are security patch updates;
no React, Three.js, vinext, Nitro or CAD package upgrades accompany this cleanup.

The upstream [Vite advisory](https://github.com/vitejs/vite/security/advisories/GHSA-rq7h-c2jc-7f22),
[tinypool advisory](https://github.com/tinylibs/tinypool/security/advisories/GHSA-85c8-ppgw-ccpr)
and [source-map-js patch](https://github.com/7rulnik/source-map-js/releases/tag/v1.2.2)
record the affected tooling paths. Audit severity alone does not establish a
visitor-reachable vulnerability in this static CAD application.

The staging cleanup removes the unused direct resvg dependency with the retired
workshop artwork generator, and updates only transitive fast-uri 3.1.8 → 3.1.9
inside Ajv's existing range. The [review](REPOSITORY_REVIEW.md) records its upstream
advisory and the dependency path. Typecheck also rejects unused locals/parameters.
