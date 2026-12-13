/** Headless production-pose check and repeatable homepage contact close-up. */
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";
const { chromium } = await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const base = process.argv[2] || "http://127.0.0.1:4179";
export const stage = process.argv[3] || "after";
assert.ok(["before", "after"].includes(stage));

export async function reviewWheels({ study, phases, stationaryDefinitions = [], closeups }) {
  const out = path.resolve(`artifacts/${study}/browser-${stage}`);
  await fs.mkdir(out, { recursive: true });
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.CHROME_PATH,
  });
  const report = { base, stage, headless: true, checks: [], errors: [] };
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    page.on("pageerror", (e) => report.errors.push(String(e)));
    await page.goto(base + "/", { waitUntil: "networkidle" });
    // Read the existing controller ref without adding production debug APIs.
    await page.waitForFunction(
      () => {
        for (const el of document.querySelectorAll("*")) {
          const key = Object.keys(el).find((k) => k.startsWith("__reactFiber$"));
          for (let f = key && el[key]; f; f = f.return) {
            for (let h = f.memoizedState; h; h = h.next) {
              const v = h.memoizedState?.current;
              if (v?.ready && v.renderParts?.size) {
                window.wheelAuditViewer = v;
                return true;
              }
            }
          }
        }
        return false;
      },
      null,
      { timeout: 90000 },
    );
    const checks = await page.evaluate(
      async ({ phases, stationaryDefinitions }) => {
        const v = window.wheelAuditViewer;
        const manifest = await (await fetch("/models/assembly-manifest.json")).json();
        const parts = new Map(manifest.instances.map((p) => [p.id, p]));
        for (const part of parts.values()) {
          if (stationaryDefinitions.some((n) => part.definitionId === "d_0_1_1_" + n))
            phases[part.id] ??= 0;
        }
        return Object.entries(phases).map(([id, angle]) => {
          const source = parts.get(id).worldTransform;
          const rendered = v.renderParts.get(id).mesh.matrix;
          const expected = source.map((r) => [...r]);
          const c = Math.cos((angle * Math.PI) / 180),
            s = Math.sin((angle * Math.PI) / 180);
          for (let r = 0; r < 3; r++) {
            expected[r][0] = source[r][0] * c + source[r][1] * s;
            expected[r][1] = -source[r][0] * s + source[r][1] * c;
          }
          // Compare the independently phased CAD pose at the current animation frame.
          // The historical comparison builds predate the movement controller.
          const pose = rendered.clone().set(...expected.flat());
          const target = v.runningMovement
            ? v.runningMovement.presentationMatrix(id, pose, pose.clone())
            : pose;
          return {
            route: "/",
            id,
            localDegrees: angle,
            source,
            rendered: rendered.elements,
            maxError: Math.max(
              ...rendered.elements.map((n, i) => Math.abs(n - target.elements[i])),
            ),
          };
        });
      },
      { phases, stationaryDefinitions },
    );
    report.checks.push(...checks);
    assert.ok(checks.length && checks.every((c) => c.maxError < 1e-12), JSON.stringify(checks));
    await page.screenshot({ path: path.join(out, "homepage.png") });
    for (const { key, center, cameraZ, settleMs } of closeups) {
      await page.evaluate(
        ({ center, cameraZ }) => {
          const v = window.wheelAuditViewer;
          v.travel = null;
          v.controls.minDistance = 0.1;
          v.controls.target.set(...center);
          v.camera.position.set(center[0], center[1], cameraZ);
          v.camera.up.set(0, -1, 0);
          v.camera.lookAt(v.controls.target);
          v.controls.update();
          v.requestRender();
        },
        { center, cameraZ },
      );
      await page.waitForTimeout(settleMs);
      await page.screenshot({ path: path.join(out, key + "-closeup.png") });
    }
    await page.close();
    assert.deepEqual(report.errors, []);
    console.log(`${stage}: ${report.checks.length} live transform checks in Explorer passed`);
  } finally {
    await fs.writeFile(path.join(out, "report.json"), JSON.stringify(report, null, 2));
    await browser.close();
  }
}
