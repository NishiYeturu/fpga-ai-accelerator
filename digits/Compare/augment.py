"""Retrain the same network with a larger variety of writing styles."""
import argparse
import json
from pathlib import Path

import train
import ink
import numpy as np

ROOT = Path(__file__).resolve().parent


def jitter(images, rng):
    """Bilinear resampling around the center with a zero background, no wrap."""
    count = len(images)
    def draw(amplitude):
        return rng.uniform(-amplitude, amplitude, (count, 1))
    y, x = np.indices((8, 8)).reshape(2, 64) - 3.5
    x = (x - draw(.45)) / (1 + draw(.12))
    y = (y - draw(.25)) / (1 + draw(.08))
    x = x + y * draw(.10)
    theta = draw(np.deg2rad(9))
    u = x*np.cos(theta) - y*np.sin(theta) + 3.5
    v = x*np.sin(theta) + y*np.cos(theta) + 3.5
    cols, rows = np.floor(u).astype(int), np.floor(v).astype(int)
    dx, dy = u-cols, v-rows
    batch = np.arange(count)[:, None]
    def at(r, c):
        ok = (r >= 0) & (r <= 7) & (c >= 0) & (c <= 7)
        return images[batch, np.clip(r*8+c, 0, 63)] * ok
    top = at(rows, cols)*(1-dx) + at(rows, cols+1)*dx
    bottom = at(rows+1, cols)*(1-dx) + at(rows+1, cols+1)*dx
    result = (top*(1-dy) + bottom*dy)*(1 + draw(.12))
    return np.rint(result).clip(0, 16).astype(np.int64)


def build(data, out):
    # Preserve Step 19's evaluation split exactly. Augment only after splitting.
    rng = np.random.default_rng(train.SEED)
    x, y = train.dataset(data)
    base, test = train.split(y, rng)
    real, labels = x[base], y[base]
    pen, pen_labels = map(np.asarray, ink.generate(per_digit=120, seed=411))
    transform = np.random.default_rng(2202)
    extra = [jitter(real, transform) for _ in range(3)]
    images = np.vstack([real, *extra, pen, jitter(pen, transform)])
    targets = np.concatenate([labels]*4 + [pen_labels]*2)
    assert len(images) == len(targets) == 8148
    params = train.fit(images, targets, rng)
    q1, b1, q2, b2, divisor = train.quantize(params, images)
    model = dict(source=train.SOURCE, original_train_count=len(base), generated_count=len(pen),
                 augmented_train_count=len(images), seed=train.SEED, epochs=train.EPOCHS,
                 augmentation_seed=2202, ink_seed=411,
                 w1=q1.tolist(), b1=b1.tolist(), w2=q2.tolist(), b2=b2.tolist(),
                 divisor=divisor)
    out.mkdir(parents=True, exist_ok=True)
    (out / "augmented.json").write_text(json.dumps(model, separators=(",", ":")) + "\n",
                                        encoding="utf-8")
    # Independent 64-bit NumPy reference on the untouched images, after training.
    hidden = np.clip((x[test] @ q1 + b1 + divisor//2)//divisor, 0, 127)
    scores = hidden @ q2 + b2
    expected = dict(indices=test.tolist(), scores=scores.tolist())
    (out / "expected.json").write_text(json.dumps(expected, separators=(",", ":")) + "\n",
                                       encoding="utf-8")
    print(f"Trained with {len(images)} rows. Test {int((scores.argmax(1)==y[test]).sum())}/360.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "retrained")
    args = parser.parse_args()
    build(args.data, args.out)
