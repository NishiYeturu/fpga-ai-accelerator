"use strict";
// Synthetic camera frames only. Run with node test_vision.js.
const assert = require("node:assert/strict");
const GestureVision = require("./vision.js");
const N = 160;
let seed = 123;
function randomNoise() {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
  return (seed >>> 28) - 8;
}
function image(inside = () => false, offsets = [0,0,0]) {
  const frame = new Uint8ClampedArray(4*N*N);
  for (let i = 0; i < N*N; i++) {
    const x = i % N, y = Math.floor(i / N);
    const color = inside(x, y) ? [188, 120, 81] : [75 + x/5, 99 + y/6, 137];
    for (let c = 0; c < 3; c++) frame[4*i+c] = color[c] + offsets[c] + randomNoise();
    frame[4*i+3] = 255;
  }
  return frame;
}
function pose(name, dx = 80, dy = 100, scale = 1) {
  return (x, y) => {
    x = (x-dx)/scale;
    y = (y-dy)/scale;
    if (y >= 0) return Math.abs(x) < 13; // forearm
    if (y >= -44) return Math.abs(x) < 29;
    if (name === "fist") return y > -56 && Math.abs(x) < 26;
    if (name === "v") return y > -95 && Math.abs(Math.abs(x) - (-y*0.4-10)) < 5;
    return [-2,-1,0,1,2].some(n => y > -89+n*n*5 &&
      Math.abs(x - n*(13+(-y-44)*0.17)) < 5);
  };
}
function distance(a,b) {
  return Math.sqrt(a.reduce((s,v,i) => s + (v - b[i])**2, 0) / 64);
}
const camera = new GestureVision();
assert.equal(camera.extract(image()).status, "adjust");
assert.throws(() => camera.learn([]), /RGBA/);
for (let n = 1; n <= 12; n++) assert.equal(camera.learn(image()), n);
for (const offset of [[0,0,0], [45,27,21], [-35,-17,-18]]) {
  const empty = camera.extract(image(undefined, offset));
  assert.equal(empty.status, "empty");
  assert.equal(empty.features, null);
}
const prototypes = [];
for (const name of ["palm", "fist", "v"]) {
  const result = camera.extract(image(pose(name)));
  assert.equal(result.status, "ok", name + " " + result.hint);
  assert.equal(result.mask.length, N*N);
  assert(result.mask.every(n => n === 0 || n === 1));
  assert(result.box[1] + result.box[3] < 108, "wrist retained");
  assert.equal(result.features.length, 64);
  assert(result.features.every(n => Number.isInteger(n) && n >= 0 && n <= 127));
  const moved = camera.extract(image(pose(name, 60, 121, 0.85), [-21,-13,-20]));
  assert.equal(moved.status, "ok", name + " " + moved.hint);
  assert(distance(result.features, moved.features) < 12, "translation and scale");
  for (const earlier of prototypes)
    assert(distance(earlier, moved.features) > 25, "different poses should separate");
  prototypes.push(result.features);
}
for (const example of [pose("palm", 18), pose("v", 80, 75), pose("fist", 80, 115, 0.32),
    (x,y) => pose("fist", 42)(x,y) || pose("fist", 121)(x,y),
    (x,y) => x > 14 && x < 145 && y > 12]) {
  const bad = camera.extract(image(example));
  assert.equal(bad.status, "adjust");
  assert.equal(bad.features, null);
}
camera.reset();
assert.equal(camera.extract(image(pose("palm"))).features, null);
console.log("PASS: synthetic silhouettes, noise, exposure, scale, wrist, clipping, two hands, reset.");
