# Explorer performance review, 14 December 2026

Compared production previews of develop `0ac6de1` and the performance branch
on one Apple M4 with Chromium 156 and Metal. Each profile used a new browser
context per visit, 80 ms of simulated network latency and uncapped throughput.
For startup, each preview had one warmup, then four measured visits with
alternating order. Times below are medians rounded to milliseconds.

| CSS viewport | DPR | CPU slowdown | Ready before → after | Model requests before → after |
| --- | ---: | ---: | ---: | ---: |
| 1440 × 900 | 2 | 1× | 1,109 → 831 ms | 559 → 286 ms |
| 390 × 844 | 3 | 4× | 1,550 → 1,300 ms | 665 → 360 ms |
| 820 × 1180 | 2 | 2× | 1,200 → 943 ms | 556 → 278 ms |
| 1366 × 768 | 1 | 1× | 1,108 → 844 ms | 547 → 291 ms |

Ready measures navigation to the viewer exposing the canvas after two
stable-size draws. The model interval spans the first model request through
the last model response. Both include scheduling delays. Sampling the DOM
from outside the page gave inconsistent single-run results, so the paired
runner timestamps the ready change in the page.

## Where the time goes

- The manifest and paths now load together. The overview, surface annotations,
  diamond and moving geometry then load concurrently. Each keeps its existing
  integrity checks. Optional configuration assets stay off the startup path.
- Encoded model bodies fell from 8,263,792 to 7,742,551 bytes (6.3%). The
  movement payload accounts for the difference, from 2,357,380 to 1,836,139
  bytes. Both previews had local compressed manifest and diamond files.
  Packaging also generates those siblings on clean checkouts. Hosting needs
  to negotiate gzip for these savings to reach users.
- The 4.75 MB overview remains the largest initial transfer. The optional
  catalog adds about 9 MiB compressed on first use. At 10 Mbit/s the initial
  models alone take about 6.2 seconds to transfer in ideal conditions.
  The build size script estimates about 448 kB of initial JavaScript and
  12 kB of CSS with gzip. Reducing the model payload further would warrant
  separate visual and geometry review.
- In separate single passes, the 95th percentile of animation callback
  intervals stayed between 16.7 and 16.8 ms before and after in all four
  profiles, both at rest with the movement running and during mouse drag.
  Main-thread task time varied without a consistent improvement. The 4× CPU
  run spent about 2.5 seconds of a three-second stationary sample in tasks.
  Frame callbacks do not measure displayed GPU frames or input latency.
- Camera drags can skip settled part transforms. Held spring geometry avoids
  repeated uploads. Closed finder sheets skip row construction. Automatic
  quality can now lower the pixel ratio to 1 after 36 slow intervals in
  45 samples. The previous intermittent-stall rule remains after warmup.
  Manual quality choices and contact shading are unchanged.

## Browser review

The loading suite passed 89 checks including narrow landscape and portrait
layouts, 200% text, request failure and keyboard retry. The UX suite passed
71 checks including finder scope, controls and selection behavior.

Four interaction checks also failed on unmodified develop. The assembly
manifest has 223 movement leaves. Removing six case mounts, one alternate
spring and three dial retainers leaves 213 in the default view. The old
diagnostics expected 214. Inventory also uploads source geometry on first
use. After warming both the running and inventory views, geometry and texture
counts held at 140 and 8 across the switch stress test. All 32 interaction
checks passed with these diagnostic corrections.

## Reproduction and limits

Use the [browser setup](LOCAL_ARCHITECTURE.md) and two local production
servers. The second command takes the candidate URL first and baseline second.

```sh
node scripts/review/performance.mjs http://127.0.0.1:4176/
node scripts/review/performance.mjs http://127.0.0.1:4176/ http://127.0.0.1:4177/
node scripts/review/explorer-check.mjs http://127.0.0.1:4176 ux interaction camera
```

The first command samples three seconds of animation and a 90-step drag.
Divide total task time by sample count when comparing unequal drag durations.
The second emits one JSON line per measured visit. Compare the same profiles
on an otherwise idle host. Fresh contexts share browser and GPU caches.

Every profile used the same desktop GPU. The next checks are sustained orbit,
pinch, separation, panel navigation and optional catalog loading on physical
iOS Safari and lower-end Android hardware. Check memory pressure, thermal
slowdown, real touch response and deployed cache behavior before making device
claims. No site or CAD publication is implied.
