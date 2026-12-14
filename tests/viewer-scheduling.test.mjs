/** Exercise the actual homepage frame owner with real OrbitControls and a deterministic RAF queue. */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {createRequire} from 'node:module';
import * as THREE from '../explorer/node_modules/three/build/three.module.js';
import {OrbitControls} from '../explorer/node_modules/three/examples/jsm/controls/OrbitControls.js';
import {RunningHands} from '../explorer/src/viewer/RunningMovement.ts';
import {initialState} from '../explorer/src/experience/state.ts';
import {motionEase, MOTION} from '../explorer/src/experience/motion.ts';
const require = createRequire(import.meta.url);
const ts = require('../explorer/node_modules/typescript');
const source = ts.createSourceFile('MovementViewer.ts', fs.readFileSync(new URL('../explorer/src/viewer/MovementViewer.ts', import.meta.url), 'utf8'), ts.ScriptTarget.Latest, true);
const declaration = source.statements.find(ts.isClassDeclaration);
function actual(name, fixture, globals) {
  const member = declaration.members.find(node => node.name?.getText(source) === name);
  const arrow = ts.isPropertyDeclaration(member);
  const code = arrow ? `module.exports = function() { return ${member.initializer.getText(source)}; };` : `module.exports = function ${member.getText(source)};`;
  const module = {exports: {}};
  vm.runInNewContext(ts.transpileModule(code, {compilerOptions: {target: ts.ScriptTarget.ES2022}}).outputText, {module, THREE, performance, motionEase, MOTION, ...globals});
  return arrow ? module.exports.call(fixture) : module.exports.bind(fixture);
}
function fixture() {
  const callbacks = new Map(), document = {hidden: false};
  let serial = 0, now = 1000, draws = 0, snapshots = 0;
  const globals = {
    document,
    requestAnimationFrame(callback) {callbacks.set(++serial, callback); return serial;},
    cancelAnimationFrame(id) {callbacks.delete(id);},
  };
  const camera = new THREE.PerspectiveCamera(33, 1, .01, 2000);
  camera.position.set(0, 0, 80);
  const domDocument = {addEventListener() {}, removeEventListener() {}};
  const element = {style: {}, getRootNode: () => domDocument, ownerDocument: domDocument, addEventListener() {}, removeEventListener() {}};
  const controls = new OrbitControls(camera, element);
  controls.enableDamping = true;
  const v = {
    frame: 0, dead: false, contextLost: false, contextLosses: 0, loadStage: 'ready', ready: true,
    needsRender: false, lastFrame: 0, lastNotify: 0, renderCount: 0, frameIntervals: [], snapshotPending: false,
    host: {clientWidth: 800, clientHeight: 800}, firstFrameSize: '', initialFraming: false,
    state: {quality: 'high', phase: 'whole'}, scene: new THREE.Scene(), camera, controls,
    presentationMoving: false, travel: null, benchmark: null,
    applyPose() {return false;}, updateSelectionBox() {}, retargetVisibility() {}, ensureFramingRange() {}, adjustQuality() {},
    renderer: {getSize(out) {return out.set(800, 800);}, render() {draws++;}, info: {render: {triangles: 1, calls: 1}}},
    surfaceOcclusion: {render() {}}, emit() {snapshots++; this.snapshotPending = false;},
  };
  for (const name of ['scheduleFrame', 'requestRender', 'invalidate', 'cameraChanged', 'tick', 'onVisibility', 'onContextLost'])
    v[name] = actual(name, v, globals);
  const accessors = declaration.members.filter(node => (ts.isGetAccessor(node) || ts.isSetAccessor(node)) && node.name?.getText(source) === 'inspectionFrame');
  const module = {exports: {}};
  vm.runInNewContext(ts.transpileModule(`module.exports = class {${accessors.map(node => node.getText(source)).join('\n')}}`, {compilerOptions: {target: ts.ScriptTarget.ES2022}}).outputText, {module});
  Object.defineProperty(v, 'inspectionFrame', Object.getOwnPropertyDescriptor(module.exports.prototype, 'inspectionFrame'));
  controls.addEventListener('change', v.cameraChanged);
  function frame() {
    now += 16;
    const pending = [...callbacks.values()]; callbacks.clear();
    for (const callback of pending) callback(now);
  }
  function settle() {
    let count = 0;
    while (callbacks.size && count < 500) {frame(); count++;}
    assert.equal(callbacks.size, 0, `Frames must settle within 500 callbacks (ran ${count})`);
    return count;
  }
  return {v, document, callbacks, frame, settle, draws: () => draws, snapshots: () => snapshots};
}

test('homepage coalesces redraws, publishes its terminal state and schedules no idle callback', () => {
  const f = fixture();
  for (let i = 0; i < 20; i++) f.v.invalidate();
  assert.equal(f.callbacks.size, 1);
  f.settle();
  assert.equal(f.draws(), 1);
  assert.equal(f.snapshots(), 1);
  assert.equal(f.v.frame, 0); assert.equal(f.v.lastFrame, 0);
  f.v.invalidate(); f.settle();
  assert.equal(f.draws(), 2); assert.equal(f.snapshots(), 2);
  f.v.dead = true; f.v.invalidate();
  assert.equal(f.callbacks.size, 0);
  f.v.controls.dispose();
});

test('real homepage orbit inertia and pose transitions finish exactly before sleeping', () => {
  const f = fixture();
  f.v.controls._sphericalDelta.theta = .6;
  f.v.controls.update();
  const position = f.v.camera.position.clone();
  const tail = f.settle();
  assert.ok(tail > 5 && tail < 500);
  assert.ok(f.v.camera.position.distanceTo(position) > 1);
  assert.equal(f.v.frame, 0);
  let poses = 4;
  f.v.applyPose = () => --poses > 0;
  f.v.requestRender(); f.settle();
  assert.equal(poses, 0);
  assert.equal(f.v.presentationMoving, false);
  assert.equal(f.v.snapshotPending, false);
  // Start the independent guided-camera check without the earlier orbit's residual delta.
  f.v.controls.enableDamping = false; f.v.controls.update(); f.v.controls.enableDamping = true;
  const target = f.v.camera.position.clone().multiplyScalar(.8);
  f.v.travel = {position: target, target: f.v.controls.target.clone(), duration: .1};
  f.v.requestRender(); f.settle();
  assert.equal(f.v.travel, null);
  assert.ok(f.v.camera.position.distanceTo(target) < 1e-8);
  f.v.controls.dispose();
});

test('hidden and lost-context viewers suspend callbacks and wake for a new visible request', () => {
  const f = fixture();
  f.v.invalidate(); f.document.hidden = true; f.v.onVisibility();
  assert.equal(f.callbacks.size, 0); assert.equal(f.v.frame, 0);
  f.v.invalidate(); assert.equal(f.callbacks.size, 0);
  f.document.hidden = false; f.v.onVisibility(); f.settle();
  assert.equal(f.draws(), 1);
  f.v.invalidate(); f.v.onContextLost({preventDefault() {}});
  assert.equal(f.callbacks.size, 0); assert.equal(f.v.frame, 0);
  f.v.invalidate(); assert.equal(f.callbacks.size, 0);
  f.v.contextLost = false; f.v.loadStage = 'recovering'; f.v.awaitingFirstFrame = true;
  f.v.requestRender(); f.settle();
  assert.equal(f.v.ready, true); assert.equal(f.v.loadStage, 'ready');
  assert.equal(f.draws(), 3); f.v.controls.dispose();
});

test('render failure cancels a queued damping tail and a successful retry returns to sleep', () => {
  const f = fixture();
  f.v.controls._sphericalDelta.theta = .5;
  f.v.controls.update();
  f.v.surfaceOcclusion.render = () => {throw Error('Injected contact failure');};
  f.frame();
  assert.equal(f.v.loadStage, 'error'); assert.equal(f.v.ready, false);
  assert.equal(f.callbacks.size, 0); assert.equal(f.v.frame, 0);
  f.v.invalidate(); assert.equal(f.callbacks.size, 0);
  f.v.surfaceOcclusion.render = () => {};
  f.v.loadStage = 'preparing'; f.v.awaitingFirstFrame = true; f.v.loadStart = performance.now();
  f.v.requestRender(); f.settle();
  assert.equal(f.v.ready, true); assert.equal(f.callbacks.size, 0);
  f.v.controls.dispose();
});

test('opt-in inspection wakes a sleeping viewer and benchmarks sustain only their active interval', () => {
  const f = fixture();
  let samples = 0;
  f.v.inspectionFrame = () => { if (++samples === 4) f.v.inspectionFrame = undefined; };
  assert.equal(f.callbacks.size, 1);
  f.settle(); assert.equal(samples, 4);
  assert.equal(f.draws(), 0, 'Inspection callbacks alone need no GPU redraw');
  let benchmarkFrames = 0;
  f.v.benchmark = {done: false, onFrame(viewer) {
    if (this.done) return;
    benchmarkFrames++;
    viewer.requestRender();
    if (benchmarkFrames === 5) this.done = true;
  }};
  f.v.requestRender(); f.settle();
  assert.equal(benchmarkFrames, 5);
  f.v.controls.dispose();
});

test('first reveal waits for stable dimensions and refits before exposing a resized startup frame', () => {
  const f = fixture(), v = f.v;
  v.ready = false;
  v.contentPrepared = true;
  v.initialFraming = true;
  v.awaitingFirstFrame = true;
  v.loadStage = 'preparing';
  v.loadStart = performance.now();
  v.controls.enabled = false;
  v.homeCamera = (immediate) => {
    assert.equal(immediate, true, 'Startup corrections must not animate after reveal');
    v.camera.position.set(0, 0, 80 / Math.min(1, v.camera.aspect));
    v.controls.update();
    v.requestRender();
  };
  v.renderer.getSize = out => out.copy(size);
  v.renderer.setSize = (width, height) => size.set(width, height);
  v.surfaceOcclusion.resize = () => {};
  const size = new THREE.Vector2(800, 800);
  v.resize = actual('resize', v, {});
  v.requestRender();
  f.frame();
  assert.equal(v.ready, false, 'One draw is not enough to reveal the canvas');
  assert.equal(v.controls.enabled, false);
  // Simulate browser layout settling between WebGL's first draw and ResizeObserver.
  v.host.clientWidth = 390;
  v.host.clientHeight = 844;
  f.frame();
  assert.equal(v.ready, false, 'Changed dimensions require a fresh stable draw');
  assert.equal(v.camera.aspect, 390 / 844);
  assert.ok(Math.abs(v.camera.position.z - 80 * 844 / 390) < 1e-8);
  assert.equal(v.travel, null);
  const prepared = v.camera.position.clone();
  f.settle();
  assert.equal(v.ready, true);
  assert.equal(v.initialFraming, false);
  assert.equal(v.controls.enabled, true);
  assert.ok(v.camera.position.distanceTo(prepared) < 1e-8);
  assert.equal(v.frame, 0, 'The extra preparation draw must return to idle');
  v.controls.dispose();
});

test('inspection sustains RAF; disassembly, inventory and hidden tabs release it', () => {
  const f = fixture();
  Object.assign(f.v.state, {layout: 'assembly', separation: 0, partSpread: 0, reveal: 0, isolated: false, part: null});
  f.v.contentPrepared = true;
  let updates = 0, suspensions = 0;
  f.v.runningMovement = {restore() {}, update(now, eligible) {updates++; return eligible;}, clock: {suspend() {suspensions++;}}};
  f.v.requestRender();
  for (let i = 0; i < 10; i++) f.frame();
  assert.equal(f.draws(), 10); assert.equal(f.callbacks.size, 1);
  f.document.hidden = true; f.v.onVisibility();
  assert.equal(f.callbacks.size, 0); assert.equal(suspensions, 1);
  f.document.hidden = false; f.v.onVisibility(); f.frame();
  assert.equal(f.callbacks.size, 1);
  for (const patch of [
    {part: 'inspected-part'}, {isolated: true}, {reveal: 1},
    {side: 'back'},
  ]) {
    Object.assign(f.v.state, patch);
    f.v.presentationMoving = true;
    f.v.requestRender();
    const before = f.draws();
    for (let i = 0; i < 3; i++) f.frame();
    assert.equal(f.draws() - before, 3);
    assert.equal(f.callbacks.size, 1, JSON.stringify(patch));
  }
  assert.ok(updates >= 23);
  for (const key of ['separation', 'partSpread']) {
    f.v.state[key] = .5; f.v.requestRender(); f.settle();
    assert.equal(f.callbacks.size, 0, `${key} suspends motion`);
    f.v.state[key] = 0;
    f.v.displayedExplosionState = {[key]: .25};
    f.v.requestRender(); f.settle();
    assert.equal(f.callbacks.size, 0, 'Reassembly target alone must not resume motion');
    f.v.displayedExplosionState[key] = 0;
    f.v.requestRender(); f.frame();
    assert.equal(f.callbacks.size, 1, 'Resumes after displayed separation reaches zero');
  }
  f.v.state.layout = 'spread'; f.v.requestRender(); f.settle();
  assert.equal(f.callbacks.size, 0);
  f.v.state.layout = 'assembly'; f.v.requestRender(); f.frame();
  assert.equal(f.callbacks.size, 1);
  f.v.controls.dispose();
});


test('clock-only frames render without React polling; camera changes, quality and inspection remain live', () => {
  const f = fixture();
  let qualityChecks = 0;
  f.v.adjustQuality = () => qualityChecks++;
  f.v.contentPrepared = true;
  f.v.runningMovement = {restore() {}, update() {return true;}};
  f.v.requestRender(); f.frame();
  const initial = f.snapshots();
  for (let i = 0; i < 100; i++) f.frame();
  assert.equal(f.draws(), 101);
  assert.equal(f.snapshots(), initial, 'Train and hand movement alone do not change UI state');
  assert.ok(qualityChecks >= 4, 'Auto quality still samples continuous rendering');
  f.v.controls._sphericalDelta.theta = .6;
  f.v.controls.update();
  for (let i = 0; i < 100; i++) f.frame();
  assert.ok(f.snapshots() > initial, 'Camera/Reset availability reaches React');
  const cameraSnapshots = f.snapshots();
  f.v.inspect = true;
  for (let i = 0; i < 100; i++) f.frame();
  assert.ok(f.snapshots() > cameraSnapshots, 'Explicit inspection still refreshes counters');
  f.v.controls.dispose();
});

test('ordinary UI notifications skip diagnostics while explicit snapshots retain the API contract', () => {
  let audits = 0;
  const v = {state: {}, renderParts: new Map(), history: [], selectionContext: () => ({}),
    caseEffective: () => false, canReset: () => false,
    stats: () => { audits++; return {triangles: 42}; }, notify() {}, inspect: false,
  };
  v.snapshot = actual('snapshot', v);
  v.emit = actual('emit', v);
  v.emit(); assert.equal(audits, 0);
  assert.equal(v.snapshot().stats.triangles, 42);
  assert.equal(audits, 1);
  v.inspect = true; v.emit(); assert.equal(audits, 2);
});


test('raw catalog assembly inspection keeps source hand poses and returning restores live fitted hands', () => {
  const poses = JSON.parse(fs.readFileSync(new URL('../assets/authored/hand-display-poses.json', import.meta.url)));
  const id = poses.hands[0].leafId, parent = id.slice(0, id.lastIndexOf('__'));
  const geometry = new THREE.BoxGeometry(), material = new THREE.MeshStandardMaterial();
  material.userData.configurationOverride = {value: 0};
  const mesh = new THREE.Mesh(geometry, material);
  mesh.matrixAutoUpdate = false;
  const assembled = new THREE.Matrix4().makeTranslation(1, 2, 3);
  const display = new THREE.Matrix4().makeTranslation(4, 5, 6);
  const part = {source: {id, name: 'hand', definitionId: 'hand'}, mesh, material, assembled,
    center: new THREE.Vector3(), offset: new THREE.Vector3(), target: new THREE.Vector3(),
    rotation: new THREE.Quaternion(), targetRotation: new THREE.Quaternion()};
  const hands = new RunningHands();
  const v = {state: {...initialState, dialsVisible: true, centralVisible: true, smallVisible: true},
    fitted: new Set(), fittedCase: new Set(), renderParts: new Map([[id, part]]), parts: [],
    caseTurn: 1, reduced: true, renderableDials: () => new Set([id]), caseEffective: () => false,
    requestRender() {}, runningMovement: {hands, restore: () => hands.restore()},
  };
  const globals = {ROOT: 'movement', PREFIX: 'movement__', GROUPS: [], CASE_LEAVES: new Set(), CASE_CRYSTALS: new Set(),
    belongs: (id, ancestor) => id === ancestor || id.startsWith(ancestor + '__'),
    DIALS: {presentationOverrides: []},
    explosionOffsets: () => new Map(), handDisplayMatrix: () => display.clone(), wheelDisplayMatrix: () => undefined,
    finishFor: () => ({color: 0xffffff, metalness: 0, roughness: .5}),
    setFinishEnabled() {}, setEmphasis() {}, focusRole: () => 'normal', focusCover: () => false,
    displayHostPart: id => id, assemblyFittingPresent: () => true,
  };
  for (const name of ['selectionContext', 'partVisible', 'retarget', 'applyPose']) v[name] = actual(name, v, globals);
  const render = () => {v.retarget(); v.applyPose(0); hands.update(true, 0, 0, new Date(2026, 0, 1, 3, 15));};
  render(); assert.equal(mesh.visible, true); assert.ok(!mesh.matrix.equals(display));
  v.state.part = parent; render();
  assert.equal(mesh.visible, true, 'The selected catalog subtree remains inspectable');
  assert.ok(mesh.matrix.equals(assembled), 'Raw hands must not be registered with the live clock');
  v.state.part = null; render();
  assert.ok(!mesh.matrix.equals(display), 'Returning restores live fitted hands');
  hands.dispose(); geometry.dispose(); material.dispose();
});

test('camera redraws skip settled poses without swallowing a simultaneous presentation change', () => {
  const f = fixture();
  let poses = 0, visibility = 0;
  f.v.applyPose = () => { poses++; return false; };
  f.v.retargetVisibility = () => visibility++;
  f.v.controls._sphericalDelta.theta = .5;
  f.v.controls.update();
  f.settle();
  assert.ok(f.draws() > 5);
  assert.equal(poses, 0);
  assert.equal(visibility, 0);
  f.v.requestRender();
  f.v.cameraChanged();
  f.settle();
  assert.equal(poses, 1);
  assert.equal(visibility, 1);
  f.v.controls.dispose();
});

test('automatic resolution responds early only to sustained slow frames and respects overrides', () => {
  let ratio = 1.5, resizes = 0;
  const v = {
    state: {quality: 'auto'}, qualityChanged: 0,
    renderer: {getPixelRatio: () => ratio, setPixelRatio(value) {ratio = value;}},
    resize() {resizes++;},
    frameIntervals: Array(44).fill(50),
  };
  const adjust = actual('adjustQuality', v, {devicePixelRatio: 3});
  adjust(2300);
  assert.equal(resizes, 0);
  v.frameIntervals = [...Array(35).fill(50), ...Array(10).fill(16)];
  adjust(2800);
  assert.equal(resizes, 0);
  v.frameIntervals.push(50, ...Array(35).fill(50));
  adjust(4800);
  assert.equal(ratio, 1);
  adjust(5300);
  assert.equal(resizes, 1);
  v.state.quality = 'high';
  adjust(6000);
  assert.equal(ratio, 2);
  v.state.quality = 'auto';
  v.frameIntervals = [...Array(116).fill(16), ...Array(5).fill(40)];
  adjust(16000);
  assert.equal(ratio, 2);
  v.frameIntervals.push(40);
  adjust(16500);
  assert.equal(ratio, 1);
});
