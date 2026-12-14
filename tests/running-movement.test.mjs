import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import crypto from "node:crypto";
import * as THREE from "../explorer/node_modules/three/build/three.module.js";
import {
  MOVEMENT,
  movementPose,
  MovementClock,
  RunningMovement,
  RunningSpring,
  shaftMatrix,
  loadMovementBuffer,
} from "../explorer/src/viewer/RunningMovement.ts";
import { wheelDisplayMatrix } from "../explorer/src/viewer/WheelDisplayPose.ts";
const read = (p) => JSON.parse(fs.readFileSync(new URL(p, import.meta.url), "utf8"));
const manifest = read("../explorer/public/models/assembly-manifest.json");
const train = read("../assets/source-manifest/train-coupling-study.json");
const data = fs.readFileSync(new URL("../explorer/public" + MOVEMENT.file, import.meta.url));
const buffer = data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength);
const pose = (t) => movementPose(t, { balance: 0, pallet: 0, escape: 0 });
const close = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) < eps, `${a} ≠ ${b}`);
function fixture(staticIds = []) {
  const meshes = new Map();
  for (const id of [
    ...MOVEMENT.packets.flatMap((p) => p.members),
    MOVEMENT.spring.id,
    ...MOVEMENT.mainsprings.map(m => m.id),
    ...staticIds,
  ]) {
    const p = manifest.instances.find((p) => p.id === id),
      mesh = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial());
    const source = new THREE.Matrix4().set(...p.worldTransform.flat());
    mesh.matrixAutoUpdate = false;
    mesh.matrix.copy(wheelDisplayMatrix(id, source) ?? source);
    meshes.set(id, mesh);
  }
  return { meshes, run: new RunningMovement(buffer, meshes) };
}
test("runtime sidecar integrity and exact evidence memberships, pivots and ratios", () => {
  assert.equal(crypto.createHash("sha256").update(data).digest("hex"), MOVEMENT.sha256);
  assert.equal(data.length, MOVEMENT.byteLength);
  assert.equal(MOVEMENT.sourceSha256, manifest.source.sha256);
  assert.equal(MOVEMENT.packets[0].members.length, 9);
  assert.equal(MOVEMENT.packets[1].members.length, 6);
  for (const p of train.kinematics.packets) {
    const actual = MOVEMENT.packets.find((a) => a.name === p.name);
    assert.deepEqual(
      actual.members,
      p.members.map((m) => m.id),
    );
    assert.deepEqual(actual.pivot, p.worldPivotMm);
    const [num, den = 1] = p.ratioToEscape.split("/").map(Number);
    assert.deepEqual(actual.ratio, [num, den]);
  }
});
test("multiple cycles, turn boundary and recoil retain continuous slower-shaft phases", () => {
  for (const n of [0, 1, 19, 20, 199, 2807999]) {
    const start = pose(n * MOVEMENT.secondsPerCycle),
      end = pose((n + 1) * MOVEMENT.secondsPerCycle);
    close(end.escape - start.escape, 18, 1e-7);
    close(start.balance, end.balance);
    close(start.pallet, end.pallet);
    for (const p of MOVEMENT.packets.slice(2)) {
      close(
        ((end.escape - start.escape) * p.ratio[0]) / p.ratio[1],
        (18 * p.ratio[0]) / p.ratio[1],
        1e-7,
      );
      const before = pose((n + 1) * MOVEMENT.secondsPerCycle - 1e-6),
        after = pose((n + 1) * MOVEMENT.secondsPerCycle + 1e-6);
      close(
        (before.escape * p.ratio[0]) / p.ratio[1],
        (after.escape * p.ratio[0]) / p.ratio[1],
        1e-7,
      );
    }
  }
  let recoils = 0;
  for (let i = 1; i <= 16000; i++)
    if (
      pose((i * MOVEMENT.secondsPerCycle) / 16000).escape <
      pose(((i - 1) * MOVEMENT.secondsPerCycle) / 16000).escape - 1e-9
    )
      recoils++;
  assert.ok(recoils > 0);
});
test("nominal 3 Hz, two beats per oscillation and all shaft periods agree independently", () => {
  close(MOVEMENT.secondsPerCycle, 1 / 3);
  close((2 * 3600) / MOVEMENT.secondsPerCycle, 21600);
  // Independent expected periods from the recorded tooth counts, in active seconds.
  const periods = {
    escape: 20 / 3,
    seconds: 60,
    third: 562.5,
    center: 3600,
    transfer: 7800,
    barrel: 24000,
    arborI: 48000,
    arborII: 48000,
    cannon1: 3600,
    motion1: 10800,
    hour1: 43200,
    motion2: 10800,
    motion3: 10800,
    cannon2: 3600,
    hour2: 43200,
  };
  for (const packet of MOVEMENT.packets.slice(2)) {
    const period = periods[packet.name];
    assert.ok(period, packet.name);
    // All periods are whole cycles except third (1687.5); two turns retain local phase.
    const elapsed = packet.name === "third" ? 2 * period : period;
    const turns = packet.name === "third" ? 2 : 1;
    close(
      ((pose(elapsed).escape - pose(0).escape) * packet.ratio[0]) / packet.ratio[1],
      Math.sign(packet.ratio[0]) * turns * 360,
      1e-8,
    );
  }
});
test("clock is frame-rate independent and resumes without hidden catch-up", () => {
  for (const fps of [15, 24, 30, 60, 90, 120, 144]) {
    const c = new MovementClock();
    for (let i = 0; i <= fps * 61; i++) c.advance(1000 + (i * 1000) / fps, true);
    c.advance(62137, true); // Off-cycle endpoint catches phase errors hidden by full turns.
    close(c.seconds, 61.137);
    const expected = pose(61.137),
      actual = pose(c.seconds);
    for (const key of Object.keys(expected)) close(actual[key], expected[key], 1e-7);
  }
  const c = new MovementClock();
  c.advance(0, true);
  c.advance(16000, true);
  close(c.seconds, 16);
  c.suspend();
  c.advance(500000, true);
  close(c.seconds, 16);
  c.advance(501000, true);
  close(c.seconds, 17);
  c.advance(502000, false);
  c.advance(600000, true);
  close(c.seconds, 17);
});
test("separation holds the last barrel and train poses relative to presentation without advancing time", () => {
  const { run, meshes } = fixture();
  run.update(0, true);
  run.update(123456789, true); // Multiple output-barrel turns, not a near-zero fixture.
  const seconds = run.clock.seconds;
  const matrices = new Map([...meshes].map(([id,m]) => [id,m.matrix.clone()]));
  const spring = run.spring.geometry.getAttribute('position').array.slice();
  const version = run.spring.geometry.getAttribute('position').version;
  const bases = new Map(run['entries'].map(e => [e.id,e.base.clone()]));
  const displacement = new THREE.Matrix4().makeRotationX(.3).setPosition(2,-3,7);
  run.restore();
  for (const [id, base] of bases) meshes.get(id).matrix.copy(displacement).multiply(base);
  for (const now of [123456800, 900000000, 1e12]) {
    assert.equal(run.update(now, false, true), false, 'does not request continuous rendering');
    assert.equal(run.active, false);
    assert.equal(run.clock.seconds, seconds);
    for (const [id, base] of bases) {
      const want = displacement.clone().multiply(matrices.get(id));
      meshes.get(id).matrix.elements.forEach((v,i) => close(v,want.elements[i],1e-8));
      const diagnostic = run.presentationMatrix(id,displacement.clone().multiply(base),new THREE.Matrix4());
      diagnostic.elements.forEach((v,i) => close(v,want.elements[i],1e-8));
    }
    assert.deepEqual(run.spring.geometry.getAttribute('position').array,spring);
    assert.equal(run.spring.geometry.getAttribute('position').version, version);
  }
  run.restore();
  for (const [id,base] of bases) meshes.get(id).matrix.copy(base);
  run.update(1e12 + 1000,true);
  assert.equal(run.clock.seconds,seconds,'resume does not count separation');
  for (const [id] of bases) meshes.get(id).matrix.elements.forEach((v,i) => close(v,matrices.get(id).elements[i],1e-8));
  run.update(1e12 + 2000,false); // Inventory endpoint policy.
  for (const [id,base] of bases) assert.ok(meshes.get(id).matrix.equals(base));
  run.dispose();
});
test("delayed frames, hidden time and reassembly retain the shared pose, shafts and spring", () => {
  const { run, meshes } = fixture();
  const { run: reference, meshes: expectedMeshes } = fixture();
  run.update(1000, true);
  for (const ms of [1016, 1033, 1250, 12000, 62137]) run.update(ms, true);
  close(run.clock.seconds, 61.137);
  reference.update(0, true);
  reference.update(61137, true);
  function compare() {
    for (const key of Object.keys(run.pose)) close(run.pose[key], reference.pose[key], 1e-7);
    for (const [id, mesh] of meshes)
      mesh.matrix.elements.forEach((v, i) =>
        close(v, expectedMeshes.get(id).matrix.elements[i], 1e-7),
      );
    const actual = run.spring.geometry.getAttribute("position").array;
    const expected = reference.spring.geometry.getAttribute("position").array;
    actual.forEach((v, i) => close(v, expected[i], 1e-6));
  }
  compare();
  run.clock.suspend(); // Same visibility lifecycle used by all viewers.
  run.update(900000, true);
  compare();
  run.update(900010, false); // Original source poses while disassembled.
  assert.equal(run.active, false);
  run.update(1800000, true);
  compare();
  run.update(1800271, true);
  reference.update(61408, true);
  compare();
  run.dispose();
  reference.dispose();
});
test("wall-clock resynchronization and repeated hand fitting cannot advance a paused movement", () => {
  const hand = read('../assets/authored/hand-display-poses.json').hands[0];
  const { run, meshes } = fixture([hand.leafId]);
  const mesh = meshes.get(hand.leafId), reference = mesh.matrix.clone();
  const member = { id: hand.leafId, mesh, reference };
  let date = new Date(2026, 9, 31, 3, 15);
  const updateHands = run.hands.update.bind(run.hands);
  run.hands.update = (active, seconds, escape) => updateHands(active, seconds, escape, date);
  run.hands.configure([member], true);
  run.update(0, true);
  run.update(123456, true);
  const seconds = run.clock.seconds;
  const frozenHand = mesh.matrix.clone();
  const train = new Map(MOVEMENT.packets.flatMap(p => p.members).map(id => [id, meshes.get(id).matrix.clone()]));
  date = new Date(2027, 0, 1, 9, 45);
  for (let i = 0; i < 3; i++) {
    run.hands.configure([], true);
    assert.ok(mesh.matrix.equals(reference), 'removed fitting restores its base');
    run.hands.configure([member], true);
    run.update(900000 + i, false, true);
    assert.equal(run.clock.seconds, seconds);
    mesh.matrix.elements.forEach((v, k) => close(v, frozenHand.elements[k]));
  }
  run.update(1000000, true);
  assert.equal(run.clock.seconds, seconds, 'wall-clock catch-up never enters active train time');
  assert.ok(!mesh.matrix.equals(frozenHand), 'hands resynchronize on the first eligible frame');
  for (const [id, matrix] of train)
    meshes.get(id).matrix.elements.forEach((v, k) => close(v, matrix.elements[k]));
  run.dispose();
  assert.ok(mesh.matrix.equals(reference));
});
test("actual controller retains display phases, handles reversed axes and restores detached geometry", () => {
  const { meshes, run } = fixture(),
    bases = new Map([...meshes].map(([id, m]) => [id, m.matrix.clone()]));
  const originalSpring = meshes.get(MOVEMENT.spring.id).geometry;
  run.update(0, true);
  run.update(195000, true);
  for (const packet of MOVEMENT.packets) {
    const deg =
      packet.name === "balance"
        ? run.pose.balance
        : packet.name === "pallet"
          ? run.pose.pallet
          : (run.pose.escape * packet.ratio[0]) / packet.ratio[1];
    for (const id of packet.members) {
      const expected = shaftMatrix(new THREE.Matrix4(), packet.pivot, deg).multiply(bases.get(id));
      for (let i = 0; i < 16; i++) close(meshes.get(id).matrix.elements[i], expected.elements[i]);
    }
    const [id, ...others] = packet.members;
    for (const other of others) {
      const before = bases.get(id).clone().invert().multiply(bases.get(other));
      const after = meshes.get(id).matrix.clone().invert().multiply(meshes.get(other).matrix);
      before.elements.forEach((v, i) => close(v, after.elements[i]));
    }
  }
  assert.notEqual(meshes.get(MOVEMENT.spring.id).geometry, originalSpring);
  run.update(196000, false);
  for (const [id, m] of meshes) assert.ok(m.matrix.equals(bases.get(id)));
  assert.equal(meshes.get(MOVEMENT.spring.id).geometry, originalSpring);
  let disposals = 0;
  run.fork.addEventListener("dispose", () => disposals++);
  run.spring.geometry.addEventListener("dispose", () => disposals++);
  run.dispose();
  run.dispose();
  assert.equal(disposals, 2);
  assert.equal(run.update(200000, true), false);
});
test("spring attachment neighborhoods are rigid at interpolated angles, normals and topology remain valid", () => {
  const spring = new RunningSpring(buffer),
    g = spring.geometry,
    positions = g.getAttribute("position"),
    normals = g.getAttribute("normal");
  const weights = new Float32Array(
    buffer,
    MOVEMENT.spring.weights.offset * 4,
    MOVEMENT.spring.weights.count,
  );
  const world = new THREE.Matrix4().set(...MOVEMENT.spring.sourceMatrix.flat());
  spring.update(0);
  const source = spring.points.slice();
  for (const deg of [-177.614, -123.17, -0.47, 2.385806786849, 67.41, 181.37]) {
    spring.update(deg);
    const a = (deg * Math.PI) / 180,
      c = Math.cos(a),
      s = Math.sin(a);
    for (let i = 0; i < weights.length; i++)
      if (weights[i] === 0 || weights[i] === 1) {
        const x = source[2 * i],
          y = source[2 * i + 1] + 10;
        close(spring.points[2 * i], weights[i] ? c * x - s * y : x, 2e-6);
        close(spring.points[2 * i + 1], (weights[i] ? s * x + c * y : y) - 10, 2e-6);
      }
    for (let i = 0; i < positions.count; i++) assert.ok(Number.isFinite(positions.getX(i)));
    for (let i = 0; i < MOVEMENT.spring.pointCount * 8; i += 43)
      close(Math.hypot(normals.getX(i), normals.getY(i), normals.getZ(i)), 1, 1e-6);
    // Actual GPU ribbon retains both thickness and width under source's reversed axis.
    for (let i = 0; i < MOVEMENT.spring.pointCount; i += 71) {
      const a = new THREE.Vector3().fromBufferAttribute(positions, i * 8).applyMatrix4(world);
      const b = new THREE.Vector3().fromBufferAttribute(positions, i * 8 + 1).applyMatrix4(world);
      close(a.distanceTo(b), 0.035, 1e-6);
    }
  }
  const ps = positions.array,
    ns = normals.array;
  for (let k = 0; k < (MOVEMENT.spring.pointCount - 1) * 24; k += 3) {
    const ids = [g.index.array[k], g.index.array[k + 1], g.index.array[k + 2]];
    const [a, b, c] = ids.map((i) => new THREE.Vector3().fromArray(ps, i * 3));
    const face = b.sub(a).cross(c.sub(a));
    assert.ok(face.dot(new THREE.Vector3().fromArray(ns, ids[0] * 3)) > 0, "outward winding");
  }
  g.dispose();
});
test("loader rejects missing and corrupt motion assets", async () => {
  const old = globalThis.fetch;
  try {
    globalThis.fetch = async () => ({ ok: false });
    await assert.rejects(loadMovementBuffer(), /unavailable/);
    globalThis.fetch = async () => ({ ok: true, arrayBuffer: async () => new ArrayBuffer(16) });
    await assert.rejects(loadMovementBuffer(), /integrity/);
    globalThis.fetch = async () => ({ ok: true, arrayBuffer: async () => buffer });
    assert.equal(await loadMovementBuffer(), buffer);
  } finally {
    globalThis.fetch = old;
  }
});

// All leaves outside the explicit moving packets and deforming spring stay static.
test("unregistered catalog hands, winding, setting and excluded leaves stay static through lifecycle changes", () => {
  const moving = new Set([...MOVEMENT.packets.flatMap(p => p.members), MOVEMENT.spring.id, ...MOVEMENT.mainsprings.map(m => m.id)]);
  const ids = manifest.instances.filter(p => !p.isAssembly && !moving.has(p.id)).map(p => p.id);
  assert.ok(ids.length > 300);
  const { run, meshes } = fixture(ids);
  const bases = new Map(ids.map((id) => [id, meshes.get(id).matrix.clone()]));
  for (const [ms, active] of [
    [0, true],
    [43200137, true],
    [43200138, false],
    [90000000, true],
    [90000271, true],
  ]) {
    run.update(ms, active);
    for (const id of ids) assert.ok(meshes.get(id).matrix.equals(bases.get(id)), id);
  }
  run.dispose();
  for (const id of ids) assert.ok(meshes.get(id).matrix.equals(bases.get(id)), id);
});


test("complete display scope matches source occurrences, axes, signed ratios and independent rigid rotations", () => {
  const study = read("../assets/source-manifest/motion-works-study.json");
  const expected = { cannon1: [-1, 540], motion1: [1, 1620], hour1: [-1, 6480], motion2: [-1, 1620], motion3: [-1, 1620], cannon2: [1, 540], hour2: [1, 6480] };
  const additions = MOVEMENT.packets.slice(8, 15);
  assert.deepEqual(additions.map(p => p.name), Object.keys(expected));
  assert.equal(new Set(MOVEMENT.packets.flatMap(p => p.members)).size, 47);
  const {run, meshes} = fixture();
  const bases = new Map([...meshes].map(([id, mesh]) => [id, mesh.matrix.clone()]));
  for (const p of additions) {
    const evidence = study.packets.find(x => x.name === p.name);
    assert.deepEqual(p.members, evidence.members.map(m => m.id));
    assert.deepEqual(p.ratio, expected[p.name]);
    for (const m of evidence.members) {
      const source = manifest.instances.find(x => x.id === m.id);
      assert.equal(source.definitionId, m.definitionId);
      source.worldTransform.flat().forEach((v,i) => close(v, m.worldTransform.flat()[i]));
      close(Math.abs(m.worldTransform[2][2]), 1);
      close(p.pivot[0], m.worldTransform[0][3]);
      close(p.pivot[1], m.worldTransform[1][3]);
    }
  }
  for (const seconds of [0, .017, 1/3, 123.456, 10800, 43200, 1e9]) {
    run.restore(); run.clock.seconds = seconds; run.clock.suspend(); run.update(0, true);
    for (const p of additions) {
      // Independent world point formula, including reversed local axes. A modulo
      // applied to E before division would fail the multi-turn/long-time samples.
      const a = (run.pose.escape * expected[p.name][0] / expected[p.name][1] % 360) * Math.PI / 180;
      const c = Math.cos(a), s = Math.sin(a), [x,y] = p.pivot;
      for (const id of p.members) for (const point of [[0,0,0],[.31,.17,.09],[-.5,.4,.7]]) {
        const b = new THREE.Vector3(...point).applyMatrix4(bases.get(id));
        const want = [x+c*(b.x-x)-s*(b.y-y),y+s*(b.x-x)+c*(b.y-y),b.z];
        const actual = new THREE.Vector3(...point).applyMatrix4(meshes.get(id).matrix).toArray();
        actual.forEach((v,i) => close(v,want[i],1e-8));
        const diagnostic = run.presentationMatrix(id,bases.get(id),new THREE.Matrix4());
        diagnostic.elements.forEach((v,i) => close(v,meshes.get(id).matrix.elements[i]));
      }
      const [first,second] = p.members;
      if (second) {
        const relative = meshes.get(first).matrix.clone().invert().multiply(meshes.get(second).matrix);
        const initial = bases.get(first).clone().invert().multiply(bases.get(second));
        relative.elements.forEach((v,i) => close(v,initial.elements[i]));
      }
    }
  }
  run.dispose();
  for (const [id,m] of meshes) assert.ok(m.matrix.equals(bases.get(id)));
});


test("rear phases preserve rigid packets and the 214/217 connection remains 1:1", () => {
  const {run, meshes} = fixture();
  const id = n => manifest.instances.find(p => p.definitionId === `d_0_1_1_${n}`).id;
  const bases = new Map([...meshes].map(([id,m]) => [id,m.matrix.clone()]));
  for (const [n,angle] of [[183,-0.9228515625],[184,-0.9228515625],[187,0.27165787111074224],[188,0.27165787111074224]]) {
    const p = manifest.instances.find(p => p.id === id(n));
    const source = new THREE.Matrix4().set(...p.worldTransform.flat());
    const pivot = p.worldTransform.slice(0,3).map(row => row[3]);
    const expected = shaftMatrix(new THREE.Matrix4(),pivot,angle).multiply(source);
    expected.elements.forEach((v,i) => close(v,bases.get(id(n)).elements[i]));
  }
  const initial = bases.get(id(214)).clone().invert().multiply(bases.get(id(217)));
  for (const seconds of [0,.017,123.456,10800,43200,1e9]) {
    run.restore(); run.clock.seconds=seconds; run.clock.suspend(); run.update(0,true);
    const actual = meshes.get(id(214)).matrix.clone().invert().multiply(meshes.get(id(217)).matrix);
    actual.elements.forEach((v,i) => close(v,initial.elements[i]));
  }
  run.dispose();
});

test("displaced shafts carry motion through inspection, flipped poses and reassembly without drift", () => {
  for (const phasesAtConstruction of [false, true]) {
    const {meshes, run: initial} = fixture();
    initial.dispose();
    const displayed = new Map();
    for (const [id, mesh] of meshes) {
      const record = manifest.instances.find(p => p.id === id);
      const a = new THREE.Matrix4().set(...record.worldTransform.flat());
      displayed.set(id, wheelDisplayMatrix(id, a) ?? a);
      mesh.matrix.copy(phasesAtConstruction ? displayed.get(id) : a);
    }
    const run = new RunningMovement(buffer, meshes);
    // Off-cycle and very long phases, arbitrary tilted axes, and return to assembly.
    for (const [seconds, spread] of [[0, 0], [.017, .3], [123.456, 1], [1e9, .7], [1e9 + .25, 0]]) {
      run.restore();
      run.clock.seconds = seconds;
      run.clock.suspend();
      const presentations = new Map();
      let i = 0;
      for (const packet of MOVEMENT.packets) {
        // Members of a packet share a rigid display transform here.
        const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(.31 * spread, 2.8 * spread, -.4 * spread));
        const translation = new THREE.Vector3((i + 2) * spread, -13 * spread, 9 * spread);
        const presentation = new THREE.Matrix4().compose(translation, q, new THREE.Vector3(1, 1, 1));
        presentations.set(packet.name, {presentation, q, translation});
        for (const id of packet.members) meshes.get(id).matrix.copy(presentation).multiply(displayed.get(id));
        i++;
      }
      const bases = new Map([...meshes].map(([id, mesh]) => [id, mesh.matrix.clone()]));
      run.update(100, true);
      const p = pose(seconds);
      for (const packet of MOVEMENT.packets) {
        const degrees = packet.name === 'balance' ? p.balance : packet.name === 'pallet' ? p.pallet : p.escape * packet.ratio[0] / packet.ratio[1];
        const angle = (degrees % 360) * Math.PI / 180, c = Math.cos(angle), s = Math.sin(angle);
        const {q, translation} = presentations.get(packet.name);
        for (const id of packet.members) {
          const mesh = meshes.get(id);
          for (const local of [new THREE.Vector3(), new THREE.Vector3(.31, -.27, .19)]) {
            const expected = local.clone().applyMatrix4(displayed.get(id));
            const x = expected.x - packet.pivot[0], y = expected.y - packet.pivot[1];
            expected.set(packet.pivot[0] + c*x - s*y, packet.pivot[1] + s*x + c*y, expected.z);
            expected.applyQuaternion(q).add(translation);
            assert.ok(expected.distanceTo(local.clone().applyMatrix4(mesh.matrix)) < 1e-9, id);
          }
          const diagnostic = run.presentationMatrix(id, bases.get(id), new THREE.Matrix4());
          diagnostic.elements.forEach((v, k) => close(v, mesh.matrix.elements[k]));
        }
        // Full relative transforms, including reversed source axes, remain rigid.
        const first = packet.members[0];
        for (const id of packet.members.slice(1)) {
          const actual = meshes.get(first).matrix.clone().invert().multiply(meshes.get(id).matrix);
          const expected = displayed.get(first).clone().invert().multiply(displayed.get(id));
          actual.elements.forEach((v,k) => close(v, expected.elements[k]));
        }
      }
      const once = new Map([...meshes].map(([id, mesh]) => [id, mesh.matrix.clone()]));
      run.update(100, true);
      for (const [id, mesh] of meshes) mesh.matrix.elements.forEach((v,k) => close(v, once.get(id).elements[k]));
      run.restore();
      for (const [id, mesh] of meshes) assert.deepEqual(mesh.matrix.elements, bases.get(id).elements);
    }
    run.dispose();
  }
});

// Intersect the actual display triangles with one horizontal plane. Only
// proper crossings count, since neighboring segments share endpoints.
function section(mesh, z) {
  const { index, attributes: { position } } = mesh.geometry;
  const vertices = Array.from({ length: position.count }, (_, i) =>
    new THREE.Vector3().fromBufferAttribute(position, i).applyMatrix4(mesh.matrix));
  const result = [];
  for (let i = 0; i < index.count; i += 3) {
    const points = [];
    for (let j = 0; j < 3; j++) {
      const a = vertices[index.getX(i + j)], b = vertices[index.getX(i + (j + 1) % 3)];
      if ((a.z < z) !== (b.z < z))
        points.push(a.clone().lerp(b, (z - a.z) / (b.z - a.z)));
    }
    if (points.length === 2) result.push(points.sort((a, b) => a.x - b.x));
  }
  assert.ok(result.length, "empty section");
  return result.sort(([a], [b]) => a.x - b.x);
}

function checkCrossings(left, right, label) {
  const side = (a, b, p) => (b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x);
  const opposite = (a, b) => (a > 1e-10 && b < -1e-10) || (a < -1e-10 && b > 1e-10);
  for (let i = 0; i < left.length; i++) {
    const [a, b] = left[i];
    for (let j = left === right ? i + 1 : 0; j < right.length; j++) {
      const [c, d] = right[j];
      if (c.x > b.x) break;
      if (d.x < a.x) continue;
      if (opposite(side(a, b, c), side(a, b, d)) && opposite(side(c, d, a), side(c, d, b)))
        assert.fail(label);
    }
  }
}

test("series barrels share release and preserve the rendered strip through separation", async () => {
  const { GLTFLoader } = await import("../explorer/node_modules/three/examples/jsm/loaders/GLTFLoader.js");
  const { MeshoptDecoder } = await import("../explorer/node_modules/three/examples/jsm/libs/meshopt_decoder.module.js");
  const paths = read("../explorer/public/models/asset-paths.json");
  const bytes = fs.readFileSync(new URL("../explorer/public" + paths.overview, import.meta.url));
  const { scene } = await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
    .parseAsync(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length), "");
  const evidence = read("../assets/source-manifest/power-source.json").members;
  const { meshes, run: initial } = fixture([evidence.drumI.id]);
  initial.dispose();
  const part = key => meshes.get(evidence[key].id);
  for (const key of ["arborI", "arborII", "drumI", "drumII", "ratchetI", "ratchetII"])
    part(key).geometry = scene.getObjectByName(evidence[key].id).geometry;
  const ids = ["I", "II"].map((side, i) => {
    const packet = MOVEMENT.packets.find(p => p.name === "arbor" + side);
    assert.deepEqual(packet.members, ["arbor", "ratchet", "screw"].map(k => evidence[k + side].id));
    assert.deepEqual(packet.ratio, [i ? -1 : 1, 7200]);
    const id = evidence["spring" + side].id;
    const mesh = meshes.get(id);
    close(mesh.matrix.elements[10], -1);
    close(mesh.matrix.elements[12], packet.pivot[0]);
    close(mesh.matrix.elements[13], packet.pivot[1]);
    mesh.geometry = scene.getObjectByName(id).geometry;
    return id;
  });
  const run = new RunningMovement(buffer, meshes);
  const original = ids.map(id => meshes.get(id).geometry);
  const point = (p, i) => new THREE.Vector3().fromBufferAttribute(p, i);
  const face = (g, i) => {
    const v = j => point(g.attributes.position, g.index.getX(i + j));
    return v(1).sub(v(0)).cross(v(2).sub(v(0)));
  };
  for (const seconds of [0, 1, 600, 1200, 2000, 2400, 3000, 3334, ...Array.from({ length: 64 }, (_, i) => (i + 1) * 750), 1e9]) {
    run.clock.suspend();
    run.clock.seconds = seconds;
    run.update(0, true);
    const q = run.pose.escape / 7200;
    const teeth = key => section(part(key), -0.97).filter(([a, b]) => a.x < .3 && b.x > -.3);
    const first = teeth("ratchetI"), second = teeth("ratchetII");
    assert.ok(first.length && second.length);
    checkCrossings(first, second, `ratchet pair at ${seconds}s`);
    for (const key of ["I", "II"]) {
      const z = key === "I" ? -3.25 : -3.14;
      const strip = section(part("spring" + key), z);
      checkCrossings(strip, strip, `self intersection ${key} at ${seconds}s`);
      for (const neighbor of ["arbor", "drum"])
        checkCrossings(strip, section(part(neighbor + key), z), `${neighbor} ${key} at ${seconds}s`);
    }
    ids.forEach((id, side) => {
      const g = meshes.get(id).geometry, src = original[side];
      assert.notEqual(g, src);
      const drum = side ? -2 * q : 0;
      for (let i = 0; i < g.attributes.position.count; i++) {
        const a = point(src.attributes.position, i), b = point(g.attributes.position, i);
        const r = Math.hypot(a.x, a.y);
        assert.ok(g.boundingSphere.containsPoint(b), "animated vertex stays inside the culling sphere");
        close(r, Math.hypot(b.x, b.y), 1e-6);
        close(a.z, b.z);
        close(point(g.attributes.normal, i).length(), 1, 1e-6);
        if (r >= 5 || (r <= 1.8 && (q <= 15 || q >= 25))) {
          const angle = drum + (r >= 5 ? 0 : Math.min(q, 20));
          a.applyAxisAngle(new THREE.Vector3(0, 0, -1), angle * Math.PI / 180);
          assert.ok(a.distanceTo(b) < 1e-6);
        }
      }
      for (let i = 0; i < g.index.count; i += 3) {
        const a = face(src, i), b = face(g, i);
        if (a.lengthSq() < 1e-18) continue;
        b.applyAxisAngle(new THREE.Vector3(0, 0, 1), drum * Math.PI / 180);
        assert.ok(a.dot(b) > 0, `inverted face ${i / 3} at ${seconds}s`);
      }
    });
    const held = ids.map(id => meshes.get(id).geometry.attributes.position.array.slice());
    run.update(5000, false, true);
    ids.forEach((id, i) => assert.deepEqual(meshes.get(id).geometry.attributes.position.array, held[i]));
  }
  run.dispose();
  ids.forEach((id, i) => assert.equal(meshes.get(id).geometry, original[i]));
});
