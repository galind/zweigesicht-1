import assert from "node:assert/strict";
import fs from "node:fs/promises";
import { reviewWheels, stage } from "./review-wheels-browser.mjs";

const baseline = JSON.parse(
  await fs.readFile("artifacts/remaining-wheel-contact/baseline-poses.json", "utf8"),
);
const proposed = JSON.parse(
  await fs.readFile("artifacts/remaining-wheel-contact/proposed.json", "utf8"),
);
const details = JSON.parse(await fs.readFile("artifacts/wheel-contact/details.json", "utf8"));
const phases = Object.fromEntries(
  [
    ...baseline.wheels,
    ...proposed.wheels.map((e) => ({
      ...e,
      localZDegrees: stage === "after" ? e.localZDegrees : 0,
    })),
  ].map((e) => [e.leafId, e.localZDegrees]),
);
const contacts = details.filter(
  (p) =>
    proposed.wheels.some((e) => [p.a, p.b].includes(e.leafId)) &&
    p.classification === "source-pose-solid-penetration",
);
assert.equal(contacts.length, 9);

await reviewWheels({
  study: "remaining-wheel-contact",
  phases,
  stationaryDefinitions: [233, 234, 235, 249, 252, 254, 131],
  closeups: contacts.map(({ key, commonBoundsWorldMm: [min, max] }) => ({
    key,
    center: min.map((v, i) => (v + max[i]) / 2),
    cameraZ: (min[2] + max[2]) / 2 + 7.5,
    settleMs: 250,
  })),
});
