/** Loopback only. Exercise the real loader, renderer, controls and raycaster. */
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import { homedir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

const runtime = path.join(
  homedir(),
  ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules",
);
const { chromium } = await import(
  pathToFileURL(process.env.PLAYWRIGHT_MODULE || path.join(runtime, "playwright/index.mjs"))
);
const base = "http://127.0.0.1:4173";
const out = path.resolve("artifacts/thread-study/browser");
await fs.mkdir(out, { recursive: true });
const read = async (file) => JSON.parse(await fs.readFile(file, "utf8"));
const model = await read("assets/generated/threaded/assembly-manifest.json");
const stats = await read(
  "artifacts/thread-study/" + model.derived.sha256.slice(0, 16) + "/meshing.json",
);
const ids = Object.keys(stats.occurrences);
const screw = ids.find((k) => k.endsWith("83_73"));
const host = ids.find((k) => k.endsWith("194_1"));
const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.CHROME_PATH,
  args: [
    "--enable-gpu",
    "--mute-audio",
    "--disable-audio-output",
    "--disable-background-networking",
    "--disable-sync",
    "--disable-component-update",
    "--no-first-run",
    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
  ],
});
const report = { base, headless: true, muted: true, attemptsBlocked: [], errors: [], runs: [] };
async function visit(derived, inspect) {
  const name = derived ? "threaded" : "original";
  const page = await browser.newPage({
    viewport: { width: 1360, height: 920 },
    reducedMotion: "reduce",
    serviceWorkers: "block",
  });
  await page.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.origin === base && !url.pathname.startsWith("/_vercel/")) return route.continue();
    report.attemptsBlocked.push(url.origin);
    return route.abort();
  });
  page.on("pageerror", (e) => report.errors.push(String(e)));
  const snap = (label) => page.screenshot({ path: path.join(out, name + "-" + label + ".png") });
  try {
    await page.goto(base + (derived ? "/?threads=1" : "/"), { waitUntil: "domcontentloaded" });
    await page.waitForFunction(
      () => {
        for (const el of document.querySelectorAll("*")) {
          const key = Object.keys(el).find((k) => k.startsWith("__reactFiber$"));
          for (let f = key && el[key]; f; f = f.return) {
            for (let h = f.memoizedState; h; h = h.next) {
              const v = h.memoizedState?.current;
              if (v?.ready && v.renderParts?.size) {
                window.viewer = v;
                return true;
              }
            }
          }
        }
        return false;
      },
      null,
      { timeout: 60000 },
    );
    const result = await page.evaluate(
      ({ ids, screw }) => {
        const v = window.viewer;
        const parts = ids.map((i) => v.renderParts.get(i));
        return {
          durationMs: v.loadMs,
          paths: v.paths,
          side: v.state.side,
          surfaces: v.sourceSurfaces?.size,
          error: v.sourceSurfaceError,
          triangles: parts.map((p) => p.mesh.geometry.index.count / 3),
          recovered: [...v.renderParts.values()].filter((p) => p.mesh.userData.sourceRecovery)
            .length,
          shankPosition: v.renderParts.get(screw).mesh.matrix.elements.slice(12, 15),
          transfers: performance
            .getEntriesByType("resource")
            .filter((r) => r.name.includes("/models/"))
            .map((r) => [new URL(r.name).pathname, r.encodedBodySize]),
        };
      },
      { ids, screw },
    );
    report.runs.push({ name, ...result });
    console.log(name, result.durationMs, result.paths, result.error);
    assert.equal(result.paths.overview.includes("/threaded/"), derived);
    assert.ok(!result.error && result.surfaces && result.recovered);
    if (derived)
      assert.deepEqual(
        result.triangles,
        ids.map((id) => stats.occurrences[id].triangles),
      );
    if (!inspect) return;
    const settle = async () =>
      page.evaluate(
        () =>
          new Promise((resolve) =>
            requestAnimationFrame(() =>
              requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
            ),
          ),
      );
    await settle();
    await snap("back");
    await page.evaluate(() => window.viewer.flipMovement());
    await settle();
    assert.equal(await page.evaluate(() => window.viewer.state.side), "front");
    await snap("front");
    await page.evaluate(() => window.viewer.patch({ separation: 1 }));
    await settle();
    const moved = await page.evaluate(
      (id) => window.viewer.renderParts.get(id).mesh.matrix.elements.slice(12, 15),
      screw,
    );
    assert.notDeepEqual(moved, result.shankPosition);
    await snap("separated");
    const picked = [];
    for (const key of ["73", "11"]) {
      const screw = ids.find((k) => k.endsWith("83_" + key));
      const pivot = key === "11";
      await page.evaluate(async (id) => {
        const v = window.viewer;
        v.patch({ separation: 0 });
        await v.select(id);
        v.patch({ isolated: true });
      }, screw);
      await settle();
      const center = await page.evaluate(
        ({ id, pivot }) => {
          const v = window.viewer;
          const mesh = v.renderParts.get(id).mesh;
          mesh.updateWorldMatrix(true, false);
          const target = v.controls.target
            .clone()
            .set(0, 0, pivot ? -0.25 : -0.8)
            .applyMatrix4(mesh.matrixWorld);
          const eye = v.camera.position
            .clone()
            .set(pivot ? 2.24 : 3.55, pivot ? 0.81 : 1.3, pivot ? -0.78 : -1.62)
            .applyMatrix4(mesh.matrixWorld);
          v.travel = null;
          v.controls.minDistance = 0.5;
          v.controls.target.copy(target);
          v.camera.position.copy(eye);
          v.camera.up.set(0, 0, 1).transformDirection(mesh.matrixWorld);
          v.camera.lookAt(target);
          v.controls.update();
          v.requestRender();
          const rect = v.renderer.domElement.getBoundingClientRect();
          return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
        },
        { id: screw, pivot },
      );
      await settle();
      await snap("screw-" + key);
      await page.mouse.click(center.x, center.y);
      await settle();
      assert.deepEqual(
        await page.evaluate(() => [window.viewer.state.part, window.viewer.state.isolated]),
        [screw, false],
      );
      await page.evaluate(async (id) => {
        const v = window.viewer;
        await v.select(id);
        v.patch({ isolated: true });
      }, host);
      await settle();
      await page.evaluate(
        ({ id, pivot }) => {
          const v = window.viewer;
          const mesh = v.renderParts.get(id).mesh;
          mesh.updateWorldMatrix(true, false);
          v.travel = null;
          v.controls.target.set(0, 0, pivot ? -0.18 : -1.23).applyMatrix4(mesh.matrixWorld);
          v.camera.position
            .set(pivot ? 0.85 : 1.02, 0.38, pivot ? 1.6 : 1.33)
            .applyMatrix4(mesh.matrixWorld);
          v.camera.up.set(0, 1, 0).transformDirection(mesh.matrixWorld);
          v.camera.lookAt(v.controls.target);
          v.controls.update();
          v.requestRender();
        },
        { id: screw, pivot },
      );
      await settle();
      await snap("bore-" + key);
      picked.push(screw);
    }
    const catalog = await page.evaluate(async () => {
      const v = window.viewer;
      await v.loadCatalog();
      return {
        loaded: v.catalogLoaded,
        count: v.renderParts.size,
        error: v.sourceSurfaceError,
        recoveredLugs: [...v.renderParts.values()].filter(
          (p) => p.mesh.userData.caseSurfaceRecovery,
        ).length,
        smooth: [...v.renderParts.values()]
          .filter((p) => p.source.id.endsWith("83_67"))
          .map((p) => p.mesh.geometry.index.count / 3),
      };
    });
    assert.ok(
      catalog.loaded &&
        !catalog.error &&
        catalog.count === 365 &&
        catalog.recoveredLugs > 0 &&
        catalog.smooth.length === 1,
      JSON.stringify(catalog),
    );
    report.runs.at(-1).inspection = { moved, picked, catalog };
  } catch (e) {
    await snap("failure").catch(() => {});
    console.log((await page.locator("body").innerText()).slice(0, 500), report.errors);
    throw e;
  } finally {
    await page.close();
  }
}
try {
  await visit(false, true);
  await visit(true, true);
  for (const threaded of [true, false, false, true, false, true, true, false, false, true])
    await visit(threaded, false);
  for (const name of ["original", "threaded"]) {
    const samples = report.runs.filter((r) => r.name === name && !r.inspection);
    const medianMs = samples.map((r) => r.durationMs).sort((a, b) => a - b)[2];
    const transferBytes = samples[0].transfers.reduce((sum, [, n]) => sum + n, 0);
    report[name] = { medianMs, transferBytes };
  }
  assert.deepEqual(
    report.runs[0].inspection.catalog.smooth,
    report.runs[1].inspection.catalog.smooth,
  );
  assert.deepEqual(report.errors, []);
} finally {
  await fs.writeFile(path.join(out, "review.json"), JSON.stringify(report, null, 2));
  await browser.close();
}
