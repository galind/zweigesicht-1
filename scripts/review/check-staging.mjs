/** Remote HTTP verification, intended to run on a GitHub-hosted runner. */
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import movement from "../../explorer/public/models/movement-runtime.json" with { type: "json" };

const liveUat = !process.argv[2];
const origin = process.argv[2] ?? "https://zweigesicht-uat.vercel.app";
async function get(path) {
  const response = await fetch(new URL(path, origin), {
    redirect: "error",
    signal: AbortSignal.timeout(30000),
  });
  assert.equal(response.status, 200, `${path}: HTTP ${response.status}`);
  return response;
}

const home = await get("/");
assert.match(home.headers.get("content-type") ?? "", /text\/html/);
const html = await home.text();
assert.match(html, /Movement explorer/);
assert.doesNotMatch(html, /Explore it in first person|Be a watchmaker/i);
const manifest = await (await get("/models/movement-runtime.json")).json();
assert.equal(manifest.file, movement.file);
assert.equal(manifest.sha256, movement.sha256);
const bytes = await (await get(movement.file)).arrayBuffer();
assert.equal(createHash("sha256").update(Buffer.from(bytes)).digest("hex"), movement.sha256);

async function checkRemoved(url) {
  const response = await fetch(url, {
    redirect: url.pathname.endsWith("/") ? "follow" : "manual",
    signal: AbortSignal.timeout(30000),
  });
  await response.body?.cancel();
  const allowed = liveUat ? [404, 410] : [404];
  assert.ok(allowed.includes(response.status), `${url} returned HTTP ${response.status}`);
}

for (const path of [
  "/workshop",
  "/workshop?mode=hard",
  "/bench",
  "/play",
  "/play?mode=hard&utm_source=share",
  "/movement/",
  "/movement/shock-indicator/",
  "/finishing/",
  "/sources/",
  "/movement/not-a-component/",
  "/images/ml01-balance-assembly.webp",
  "/images/zweigesicht-1-shock-indicator.webp",
  "/bench-local/movement.glb",
  "/bench-local/dial.glb",
  "/bench-local/environment.glb",
  "/bench-local/movement.stl",
  "/bench-local/dial.stl",
]) {
  await checkRemoved(new URL(path, origin));
}

// Check old public copies only during the live UAT audit.
if (liveUat) {
  for (const base of [
    "https://juxa6femshouoyvs.public.blob.vercel-storage.com/bench-20261025/",
    "https://zweigesicht-aqwlmf8cs-guillem-galindos-projects.vercel.app/bench-local/",
  ]) {
    for (const name of ["movement.stl", "dial.stl"]) await checkRemoved(new URL(name, base));
  }
}
console.log(
  "Explorer delivery verified. This HTTP check does not execute WebGL or browser interaction.",
);
