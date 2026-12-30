'use strict';
// Validate the synthesized circuit at its UART pins, one clock at a time.
const {resolve} = require('node:path');
const {tick, setup, leds} = require(resolve('net.js'));
const rows = require(resolve('vectors.json'));
const faults = require(resolve('fault_vectors.json'));
const stress = require(resolve('stress.json'));
const assert = require('node:assert/strict');
const xor = a => a.reduce((v,x) => v ^ x, 0);
const clocks = 100;

function exchange(payload, length, budget, corrupt=false, tail=[]) {
  const got=[];
  let wait=0, bit=-1, byte=0, timeout=0, firstEdge=-1;
  function sample(rx) {
    const tx = tick(rx);
    if (bit < 0) {
      if (tx === 0) {
        if (!got.length) firstEdge=timeout;
        wait = clocks/2; bit=0;
      }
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
  for (const b of [...payload, xor(payload) ^ (corrupt ? 1 : 0), ...tail]) {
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
  // The receiver recognizes the request near the center of its last stop bit.
  if (payload[0]===0xC7 && length)
    assert.ok(Math.abs(firstEdge + clocks/2 - 512*520) < 16, 'C7 capture latency '+firstEdge);
  return Buffer.from(got);
}

function classify(index, bank=rows) {
  const row=bank[index];
  const cmd=bank===rows ? 0xE1 : 0xE2;
  const bytes=exchange([cmd,...row.x],45,50000);
  assert.equal(bytes[0],cmd-0x80);
  assert.equal(bytes.readUInt16LE(1),1656);
  assert.equal(bytes[3],row.winner);
  for (let i=0;i<10;i++)
    assert.equal(bytes.readInt32LE(4+4*i),row.scores[i],'score '+i);
  assert.equal(leds(),0x8000 | 1 << row.winner);
  for (let i=0;i<10;i++) tick(1,0,1);
  assert.equal(leds(),1656,'Down button');
  for (let i=0;i<10;i++) tick(1);
  const name=bank===rows?'E1':bank===stress?'E2 stress':'E2';
  console.log('PASS', name, 'vector', index, 'class', row.winner,
              '10/10 scores, 1656 cycles and LEDs');
}

function replay(caseId, variation) {
  const index=4*caseId+variation, row=faults[index];
  const data=exchange([0xC7,caseId,variation],1028,1300000);
  assert.deepEqual([...data.subarray(0,3)], [0x5E,caseId,variation]);
  for (let i=0;i<512;i++)
    assert.equal(data.readUInt16LE(3+2*i),row.codes[i],'C7 sample '+i);
  console.log('PASS C7 case',caseId,'variation',variation,
              '512/512 samples, acquisition time and XOR framing');
  classify(index,faults);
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

// The UART line is sampled 10 times per bit. Time 0 is the falling edge
// of the test byte, after five complete FF frames. Idle and stop are high.
function uartCode(t, byte) {
  const bit = Math.floor(t / 10);
  if (bit < 0) return bit % 10 === 0 ? 0 : 4095;
  if (bit >= 10) return 4095;
  return ((byte << 1 | 512) >> bit) & 1 ? 4095 : 0;
}

function trigger(source, rate, falling, precode, level, byte) {
  const pre=128*(1+precode), logic=source===6;
  const settings=[source,rate,falling,precode,level&255,level>>8];
  const tail=logic && byte!==undefined ? [255,255,255,255,255,byte] : [];
  const data=exchange([0xC6,...settings],1033,1040000+130*1407*4**rate,false,tail);
  // In the synthetic XADC test only, deassert reset 20 clocks before
  // the request. The header ends after 61 conversions, so code 62 is n=0.
  const sample=n => source===0 ? 62+n :
                    source===5 ? (n>=700 && n<=711 ? 3072 : 1024) :
                    rows[source-1].period[n%64];
  // Compute the reference on a linear timeline independent of RAM pointers.
  let edge=-1;
  if (!logic) {
    for (let n=pre;n<=1023;n++) {
      if (falling ? sample(n-1)>level && sample(n)<=level
                  : sample(n-1)<level && sample(n)>=level) {
        edge=n;
        break;
      }
    }
  }
  const hit=logic ? tail.length>0 : edge>=0;
  assert.deepEqual([...data.subarray(0,8)],[0x5D,...settings,+hit]);
  for (let i=0;i<512;i++) {
    const expected=logic ? (hit ? uartCode(i-pre,byte) : 4095)
                         : sample((hit ? edge-pre : 512)+i);
    assert.equal(data.readUInt16LE(8+2*i),expected,'C6 sample '+i);
  }
  const description=logic ? (hit ? 'RX 0x'+byte.toString(16) : 'RX idle')
                          : 'source '+source+(falling?' falling':' rising')+' at level '+level;
  console.log('PASS C6',description,'rate',rate,'pre',pre,
              !hit?'timeout':logic?'hit':'hit at n='+edge,'512/512 samples and XOR framing');
}

setup();
assert.equal(leds(),0);
const which = process.argv[2] === undefined ? -1 : Number(process.argv[2]);
assert.ok(Number.isInteger(which) && which>=-1 && which<=17);
if (which===-1 || which===7) {
  trigger(6,0,1,1,2048,0x55);
  trigger(6,0,1,2,2048,0xA6);
  trigger(6,0,1,0,2048);
}
if (which===-1 || which===6) {
  trigger(5,0,0,0,3072);
  trigger(5,0,1,2,1024);
  trigger(5,0,0,1,3500);
}
if (which===-1 || which===8) {
  exchange([0xC6,1,0,0,0,0,8],0,140000,true);
  for (const invalid of [[7,0,0,0,0,8],[1,5,0,0,0,8],[1,0,2,0,0,8],
                         [1,0,0,3,0,8],[1,0,0,0,0,16]])
    exchange([0xC6,...invalid],0,140000);
  console.log('PASS C6 bad checksum, source, rate, edge, precode and level rejection');
  trigger(1,0,0,0,2048);
  trigger(1,1,1,1,2048);
}
if (which===-1 || which===9) {
  for (const n of [1023,1024]) {
    for (let i=0;i<20;i++) tick(1,1);
    for (let i=0;i<20;i++) tick(1);
    trigger(0,0,0,0,62+n);
  }
}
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
  if (i===2) trigger(2,0,1,2,2048);
  if (i===3) trigger(3,0,0,1,1472);
  if (i===4) trigger(4,0,0,2,2450);
  classify(i-1);
  capture(i,0);
}
if (which===-1 || which===0) {
  capture(0,0);
  capture(0,1);
}
for (let id=0;id<7;id++) if (which===-1 || which===10+id) {
  for (let variant=0;variant<4;variant++) replay(id,variant);
}
if (which===-1 || which===17) {
  const before=leds();
  exchange([0xC7,1,0],0,270000,true);
  exchange([0xC7,7,0],0,270000);
  exchange([0xC7,1,4],0,270000);
  exchange([0xE2,...faults[4].x],0,4000,true);
  exchange([0xE2,...faults[4].x.slice(0,-1),17],0,4000);
  assert.equal(leds(),before);
  console.log('PASS C7/E2 bad XOR, case, variation and feature rejection');
  // The first E2 sees no prior valid C7 in this group. Alternate E2 and E1
  // with the same hardware state to exercise the bank select in both directions.
  for (let j=0;j<stress.length;j++) {
    classify(j,stress);
    if (j<4) classify(j);
  }
  replay(3,2);
  trigger(1,0,0,0,2048);
  capture(2,0);
  classify(1);
}
console.log('PASS scope UART at 1 Mbaud',which===-1?'all cases':'group '+which);
