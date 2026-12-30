'use strict';
// Use the generated, design-specific net.js in a new working directory.
const {tick, setup, leds} = require(require('node:path').resolve('net.js'));
const assert = require('node:assert/strict');
const xor = arr => arr.reduce((n,x) => n ^ x, 0);
const clocks = 100;   // 100 MHz and 1 Mbaud
const row = x => Array(64).fill(x);
let seed = 12345;
const randomRow = () => Array.from({length:64}, () => {
  seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
  return seed >>> 25;
});

function exchange(request) {
  const got = [];
  let wait = 0, bit = -1, byte = 0;
  function sample(rx) {
    const tx = tick(rx);
    if (bit < 0) {
      if (tx === 0) { wait = clocks / 2; bit = 0; }
    } else if (--wait === 0) {
      wait = clocks;
      if (bit === 0) assert.equal(tx, 0, 'UART start');
      if (bit > 0 && bit < 9) byte |= tx << (bit-1);
      if (bit === 9) {
        assert.equal(tx, 1, 'UART stop');
        got.push(byte);
        bit = -1; byte = 0;
      } else { bit++; }
    }
  }
  for (const b of request) {
    for (let i=0; i<10; i++) {
      const level = ((b << 1 | 512) >> i) & 1;
      for (let j=0; j<clocks; j++) sample(level);
    }
  }
  for (let i=0; i<17000; i++) sample(1);
  assert.equal(bit, -1, 'incomplete UART byte');
  return got;
}

function check(query, templates, corruption='') {
  const request = [0xB3, ...query, ...templates.flat()];
  if (corruption === 'range') request[256] = 128;
  request.push(xor(request) ^ (corruption === 'xor' ? 1 : 0));
  const previous = leds();
  const got = exchange(request);
  if (corruption) {
    assert.deepEqual(got, []);
    assert.equal(leds(), previous);
    console.log('PASS rejected',corruption);
    return;
  }
  const ds = templates.map(t => t.reduce((n,x,i) => n + (query[i]-x)**2, 0));
  const winner = ds.indexOf(Math.min(...ds));
  const want = [0x53, winner];
  for (const d of ds) for (let i=0; i<4; i++) want.push((d >>> (8*i)) & 255);
  want.push(xor(want));
  assert.deepEqual(got, want);
  assert.equal(leds(), 0x8000 | 1 << winner);
  const all = [query, ...templates];
  let nonzero = 0;
  all.forEach((r,i) => all.forEach((c,j) => {
    if (c.some((v,k) => v*r[k] !== 0)) nonzero |= 1 << (i*4 + j);
  }));
  for (let i=0; i<8; i++) tick(1,0,1);
  assert.equal(leds(), nonzero, 'Down button Gram matrix');
  for (let i=0; i<8; i++) tick(1);
  console.log('PASS class',winner,'distances',...ds);
}
setup();
assert.equal(leds(),0);
check(row(0), [row(0),row(0),row(0)]);
check(row(127), [row(0),row(127),row(127)]);
const near = row(127);
near[63]--;
check(row(127), [row(0),near,row(127)]);
check(row(0), [row(0),row(0),row(0)], 'xor');
check(row(0), [row(0),row(0),row(0)], 'range');
for (let i=0; i<6; i++) {
  const x = randomRow();
  const templates = [randomRow(),randomRow(),randomRow()];
  if (i<3) templates[i] = x;
  check(x, templates);
}
assert.deepEqual(exchange([0xB3,0x01]), []);
for (let i=0; i<889000; i++) assert.equal(tick(1),1);
check(row(2), [row(1),row(2),row(3)]);
assert.deepEqual(exchange([0xB3,0x01]), []);
setup();
assert.equal(leds(),0);
check(row(2), [row(2),row(0),row(0)]);
console.log('PASS GESTURES 11 valid 1 Mbaud transactions, 33 distances, ties, LEDs, bad XOR, range, timeout and reset recovery');
