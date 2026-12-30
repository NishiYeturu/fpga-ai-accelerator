'use strict';
// Validate the synthesized circuit at its UART pins, one clock at a time.
const {resolve} = require('node:path');
const {tick, setup, leds} = require(resolve('net.js'));
const rows = require(resolve('vectors.json'));
const assert = require('node:assert/strict');
const xor = a => a.reduce((v,x) => v ^ x, 0);
const clocks = 100;

function exchange(payload, length, budget, corrupt=false) {
  const got=[];
  let wait=0, bit=-1, byte=0, timeout=0;
  function sample(rx) {
    const tx = tick(rx);
    if (bit < 0) {
      if (tx === 0) { wait = clocks/2; bit=0; }
    } else if (--wait === 0) {
      wait = clocks;
      if (bit === 0) assert.equal(tx, 0, 'UART start');
      if (bit > 0 && bit < 9) byte |= tx << (bit-1);
      if (bit === 9) {
        assert.equal(tx, 1, 'UART stop');
        got.push(byte);
        bit=-1; byte=0;
      } else bit++;
    }
  }
  for (const b of [...payload, xor(payload) ^ (corrupt ? 1 : 0)]) {
    for (let i=0; i<10; i++) {
      const level = ((b << 1 | 512) >> i) & 1;
      for (let j=0; j<clocks; j++) sample(level);
    }
  }
  if (length) {
    while (got.length < length && timeout++ < budget) sample(1);
    assert.equal(got.length, length, 'missing reply bytes');
  } else {
    while (timeout++ < budget) sample(1);
  }
  for (let i=0; i<1300; i++) sample(1);
  assert.equal(got.length, length, 'unexpected reply');
  assert.equal(bit, -1, 'incomplete UART byte');
  assert.equal(xor(got), 0, 'reply checksum');
  return Buffer.from(got);
}

function classify(index) {
  const row=rows[index];
  const bytes=exchange([0xE1,...row.x],45,50000);
  assert.equal(bytes[0],0x61);
  assert.equal(bytes.readUInt16LE(1),1656);
  assert.equal(bytes[3],row.winner);
  for (let i=0;i<10;i++)
    assert.equal(bytes.readInt32LE(4+4*i),row.scores[i],'score '+i);
  assert.equal(leds(),0x8000 | 1 << row.winner);
  for (let i=0;i<10;i++) tick(1,0,1);
  assert.equal(leds(),1656,'Down button');
  for (let i=0;i<10;i++) tick(1);
  console.log('PASS E1 class',index,'10/10 scores, 1656 cycles and LEDs');
}

function capture(source, divider) {
  const stride = 4 ** divider;
  const data=exchange([0xC5,source,divider],1028,1033000+130*512*stride);
  assert.deepEqual([...data.subarray(0,3)], [0x5C,source,divider]);
  const first=data.readUInt16LE(3);
  for (let i=0;i<512;i++) {
    const expected = source ? rows[source-1].period[i%64] : (first+i*stride) % 4096;
    assert.equal(data.readUInt16LE(3+2*i),expected,'sample '+i);
  }
  console.log('PASS C5',source?'internal waveform '+source:'synthetic XADC ramp',
              'stride',stride,'512/512 samples and XOR framing');
}

setup();
assert.equal(leds(),0);
const which = process.argv[2] === undefined ? -1 : Number(process.argv[2]);
assert.ok(Number.isInteger(which) && which>=-1 && which<=5);
if (which===-1 || which===5) {
  exchange([0xC5,1,0],0,70000,true);
  exchange([0xC5,5,0],0,70000);
  exchange([0xC5,1,5],0,70000);
  exchange([0xE1,...rows[0].x],0,4000,true);
  exchange([0xE1,...rows[0].x.slice(0,-1),17],0,4000);
  assert.equal(leds(),0);
  console.log('PASS bad XOR, source, rate and pixel rejection');
  classify(0);
}
for (let i=1;i<=4;i++) if (which===-1 || which===i) {
  classify(i-1);
  capture(i,0);
}
if (which===-1 || which===0) {
  capture(0,0);
  capture(0,1);
}
console.log('PASS scope UART at 1 Mbaud',which===-1?'all cases':'group '+which);
