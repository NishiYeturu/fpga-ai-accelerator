"use strict";

// The browser feeds this class one mirrored 160 x 160 RGBA crop at a time.
// Only the 64 occupancy features need to leave the page.
(() => {
  const N = 160, SIZE = N * N;

  function validate(frame) {
    if (!frame || frame.length !== 4 * SIZE) {
      throw new RangeError("Expected 160 × 160 RGBA pixels.");
    }
  }

  // Camera exposure and white balance often shift when a hand enters. Estimate
  // a robust offset for each channel using the sides and top of the frame.
  function drift(frame, bg) {
    const hist = [new Uint16Array(511), new Uint16Array(511), new Uint16Array(511)];
    let n = 0;
    for (let y = 0; y < N; y += 2) {
      for (let x = 0; x < N; x += 2) {
        if (y >= 12 && x >= 12 && x < N - 12) continue;
        const i = 4 * (y * N + x);
        for (let c = 0; c < 3; c++) hist[c][255 + frame[i+c] - Math.round(bg[i+c])]++;
        n++;
      }
    }
    return hist.map(bins => {
      let cumulative = 0;
      for (let j = 0; j < bins.length; j++) {
        cumulative += bins[j];
        if (cumulative > n / 2) return j - 255;
      }
      return 0;
    });
  }

  // Majority filter preserves gaps between fingers while removing isolated
  // noisy pixels. Retain the outermost rows for clipping and wrist detection.
  function clean(raw) {
    const result = raw.slice();
    for (let y = 1; y < N - 1; y++) {
      for (let x = 1, i = y * N + 1; x < N - 1; x++, i++) {
        const count = raw[i-N-1] + raw[i-N] + raw[i-N+1] +
                      raw[i-1]   + raw[i]   + raw[i+1] +
                      raw[i+N-1] + raw[i+N] + raw[i+N+1];
        result[i] = count >= 5 ? 1 : 0;
      }
    }
    return result;
  }

  // Separate small changes elsewhere in the camera view from the hand.
  function component(raw) {
    const labels = new Uint16Array(SIZE), queue = new Uint16Array(SIZE);
    let id = 0, best = 0, area = 0, runnerUp = 0, total = 0;
    for (let p = 0; p < SIZE; p++) {
      if (!raw[p] || labels[p]) continue;
      labels[p] = ++id;
      queue[0] = p;
      let tail = 1;
      for (let head = 0; head < tail; head++) {
        const i = queue[head], x = i % N;
        for (let base = i - N; base <= i + N; base += N) {
          if (base < 0 || base >= SIZE) continue;
          for (let j = base - (x > 0); j <= base + (x < N - 1); j++) {
            if (raw[j] && !labels[j]) {
              labels[j] = id;
              queue[tail++] = j;
            }
          }
        }
      }
      total += tail;
      if (tail > area) {
        runnerUp = area;
        area = tail;
        best = id;
      } else runnerUp = Math.max(runnerUp, tail);
    }
    const mask = new Uint8Array(SIZE), widths = new Uint16Array(N);
    if (best) {
      for (let p = 0; p < SIZE; p++) {
        if (labels[p] === best) {
          mask[p] = 1;
          widths[Math.floor(p / N)]++;
        }
      }
    }
    return {mask, widths, area, runnerUp, total};
  }

  function bounds(mask, widths) {
    const top = widths.findIndex(v => v > 0);
    let bottom = N - 1;
    while (bottom > top && !widths[bottom]) bottom--;
    // After the broad palm, cut off a sustained narrowing into the wrist.
    // This keeps a long forearm from shrinking the fingers in the 8 x 8 grid.
    const peak = Math.max(...widths);
    const palm = widths.findIndex(v => v >= 0.90 * peak);
    let narrow = 0;
    for (let y = palm + Math.floor(peak * 0.25); y <= bottom; y++) {
      narrow = widths[y] < 0.66 * peak ? narrow + 1 : 0;
      if (narrow >= 5) {
        bottom = y - 4;
        mask.fill(0, N * (bottom + 1));
        break;
      }
    }
    let left = N, right = 0;
    for (let i = top * N; i < (bottom + 1) * N; i++) {
      if (mask[i]) {
        left = Math.min(left, i % N);
        right = Math.max(right, i % N);
      }
    }
    return [left, top, right - left + 1, bottom - top + 1];
  }

  // Center with square padding, preserving aspect ratio. Exact pixel overlap
  // with each cell avoids large rounding jumps as the hand moves slightly.
  function features(mask, [x, y, w, h]) {
    const side = Math.max(w, h), step = side / 8;
    const ox = x - (side - w) / 2, oy = y - (side - h) / 2;
    const out = [];
    for (let row = 0; row < 8; row++) {
      const y0 = oy + row * step, y1 = y0 + step;
      for (let col = 0; col < 8; col++) {
        const x0 = ox + col * step, x1 = x0 + step;
        let occupied = 0;
        for (let j = Math.max(y, Math.floor(y0)); j < Math.min(y + h, y1); j++) {
          const height = Math.min(j + 1, y1) - Math.max(j, y0);
          for (let i = Math.max(x, Math.floor(x0)); i < Math.min(x + w, x1); i++) {
            if (mask[j*N+i]) occupied += height * (Math.min(i + 1, x1) - Math.max(i, x0));
          }
        }
        out.push(Math.round(127 * occupied / (step * step)));
      }
    }
    return out;
  }

  class GestureVision {
    constructor() { this.reset(); }

    reset() {
      this.frames = 0;
      this.bg = new Float32Array(4 * SIZE);
      this.noise = new Float32Array(SIZE);
    }

    learn(frame) {
      validate(frame);
      const n = ++this.frames;
      for (let p = 0; p < SIZE; p++) {
        for (let i = 4*p; i < 4*p+3; i++) {
          const delta = frame[i] - this.bg[i];
          this.bg[i] += delta / n;
          this.noise[p] += delta * (frame[i] - this.bg[i]);
        }
      }
      return n;
    }

    extract(frame) {
      validate(frame);
      const raw = new Uint8Array(SIZE);
      const reject = (status, hint, mask = raw, box = null) =>
        ({status, hint, mask, box, features:null});
      if (!this.frames) return reject("adjust", "Capture the empty background first.");
      const [dr, dg, db] = drift(frame, this.bg);
      if (Math.max(Math.abs(dr), Math.abs(dg), Math.abs(db)) > 65)
        return reject("adjust", "Lighting changed. Recapture the background.");
      const varianceScale = 1 / (3 * Math.max(1, this.frames - 1));
      for (let p = 0, i = 0; p < SIZE; p++, i += 4) {
        const r = frame[i] - this.bg[i] - dr;
        const g = frame[i+1] - this.bg[i+1] - dg;
        const b = frame[i+2] - this.bg[i+2] - db;
        const chroma = Math.max(r, g, b) - Math.min(r, g, b);
        const noise = Math.sqrt(this.noise[p] * varianceScale);
        // Prefer color differences to weak monochromatic hand shadows.
        const luminance = Math.abs(r + g + b) / 3;
        raw[p] = (luminance > 31 + 2 * noise || chroma > 23 + 3 * noise) ? 1 : 0;
      }
      const {mask, widths, area, runnerUp, total} = component(clean(raw));
      if (total > SIZE * 0.65 || total - area > SIZE * 0.14)
        return reject("adjust", "Keep the background still or capture it again.", mask);
      if (area < 260) return reject("empty", "Show one hand in the square.", mask);
      if (runnerUp > Math.max(360, area * 0.30))
        return reject("adjust", "Show just one hand against a still background.", mask);
      const box = bounds(mask, widths);
      const [x, y, w, h] = box;
      if (x < 2 || y < 2 || x + w > N - 2 || w > 150 || h > 150)
        return reject("adjust", "Move back a little. Keep fingers inside the square.", mask, box);
      if (w < 24 || h < 36 || area < 850)
        return reject("adjust", "Move your hand closer to the camera.", mask, box);
      if (h > 3.3 * w || w > 1.9 * h)
        return reject("adjust", "Keep your hand upright with your wrist below.", mask, box);
      return {status:"ok", hint:"Hold still.", mask, features:features(mask, box), box};
    }
  }
  if (typeof window !== "undefined") window.GestureVision = GestureVision;
  if (typeof module !== "undefined" && module.exports) module.exports = GestureVision;
})();
