/** Remote HTTP verification, intended to run on a GitHub-hosted runner. */
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import movement from "../../explorer/public/models/movement-runtime.json" with { type: "json" };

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
for (const path of [
  "/workshop",
  "/bench",
  "/bench-local/movement.glb",
  "/bench-local/dial.glb",
  "/bench-local/environment.glb",
]) {
  const response = await fetch(origin + path, {
    redirect: "manual",
    signal: AbortSignal.timeout(30000),
  });
  await response.body?.cancel();
  assert.ok([404, 410].includes(response.status), path + " should be unavailable");
}
for (const name of ["movement.stl", "dial.stl"]) {
  for (const base of [
    origin + "/bench-local/",
    ...(process.argv[2]
      ? []
      : [
          "https://juxa6femshouoyvs.public.blob.vercel-storage.com/bench-20261025/",
          "https://zweigesicht-aqwlmf8cs-guillem-galindos-projects.vercel.app/bench-local/",
        ]),
  ]) {
    const response = await fetch(base + name, {
      redirect: "manual",
      signal: AbortSignal.timeout(30000),
    });
    await response.body?.cancel();
    assert.ok(
      [404, 410].includes(response.status),
      `Legacy STL is still accessible: ${base}${name} (HTTP ${response.status})`,
    );
    console.log(`${new URL(base).host}/${name}: HTTP ${response.status}, original unavailable`);
  }
}
console.log(
  "Explorer delivery verified. This HTTP check does not execute WebGL or browser interaction.",
);
