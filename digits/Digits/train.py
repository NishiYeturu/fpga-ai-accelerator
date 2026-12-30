"""Optional reproducible training. Inference uses the exported integers only."""
from pathlib import Path
import argparse
import importlib.util
import json
import os

os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
import numpy as np

SEED = 19
EPOCHS = 85
SOURCE = {
    "authors": "E. Alpaydin and C. Kaynak (1998)",
    "title": "Optical Recognition of Handwritten Digits, UCI Machine Learning Repository",
    "url": "https://doi.org/10.24432/C50P49",
    "license": "CC BY 4.0 https://creativecommons.org/licenses/by/4.0/",
    "changes": "scikit-learn digits subset, reshuffled and split. Pixels unchanged. Trained and quantized a new network.",
}


def dataset(path):
    if path is None:
        spec = importlib.util.find_spec("sklearn")
        if spec is None:
            raise SystemExit("Provide --data path/to/digits.csv.gz or use Python with scikit-learn.")
        path = Path(spec.origin).parent / "datasets/data/digits.csv.gz"
    data = np.loadtxt(path, delimiter=",", dtype=np.int64)
    if data.shape != (1797, 65) or data[:, :-1].min() != 0 or data[:, :-1].max() != 16:
        raise ValueError("Expected the 1,797 row scikit-learn digits dataset.")
    return data[:, :-1], data[:, -1]


def split(y, rng):
    # Reserve 36 examples of each label, once, before training or calibration.
    test = np.concatenate([rng.permutation(np.flatnonzero(y == k))[:36] for k in range(10)])
    train = np.setdiff1d(np.arange(len(y)), test)
    assert len(train) == 1437 and len(test) == 360
    return train, rng.permutation(test)


def fit(pixels, labels, rng):
    x = pixels / 16.0
    w1 = rng.normal(0, np.sqrt(2/64), (64, 32))
    b1 = np.zeros(32)
    w2 = rng.normal(0, np.sqrt(2/32), (32, 10))
    b2 = np.zeros(10)
    params = [w1, b1, w2, b2]
    m = [np.zeros_like(p) for p in params]
    v = [np.zeros_like(p) for p in params]
    step = 0
    for epoch in range(EPOCHS):
        order = rng.permutation(len(x))
        for start in range(0, len(order), 64):
            ids = order[start:start+64]
            inputs = x[ids]
            h = np.maximum(0, inputs @ w1 + b1)
            logits = h @ w2 + b2
            p = np.exp(logits - logits.max(axis=1, keepdims=True))
            p /= p.sum(axis=1, keepdims=True)
            # Derivative of mean softmax cross entropy, then backprop through ReLU.
            p[np.arange(len(ids)), labels[ids]] -= 1
            p /= len(ids)
            dh = (p @ w2.T) * (h > 0)
            grads = [inputs.T @ dh, dh.sum(axis=0), h.T @ p, p.sum(axis=0)]
            step += 1
            for i, (param, grad) in enumerate(zip(params, grads)):
                m[i] = 0.9 * m[i] + 0.1 * grad
                v[i] = 0.999 * v[i] + 0.001 * grad**2
                m_hat, v_hat = m[i] / (1 - 0.9**step), v[i] / (1 - 0.999**step)
                param -= 0.005 * m_hat / (np.sqrt(v_hat) + 1e-8)
    return params


def quantize(params, train_pixels):
    w1, b1, w2, b2 = params
    s1, s2 = 127 / np.max(abs(w1)), 127 / np.max(abs(w2))
    # Compute in int64 in the independent reference, export byte-sized weights.
    q1, q2 = [np.rint(w * s).astype(np.int64) for w, s in ((w1, s1), (w2, s2))]
    bias1 = np.rint(b1 * 16 * s1).astype(np.int64)
    peak = int((train_pixels @ q1 + bias1).max())
    div = max(1, (peak + 126) // 127)
    bias2 = np.rint(b2 * 16 * s1 * s2 / div).astype(np.int64)
    return q1, bias1, q2, bias2, div


def export(path, output):
    rng = np.random.default_rng(SEED)
    x, y = dataset(path)
    train, test = split(y, rng)
    params = fit(x[train], y[train], rng)
    q1, bias1, q2, bias2, div = quantize(params, x[train])
    w1, b1, w2, b2 = params
    float_scores = np.maximum(0, (x[test]/16) @ w1 + b1) @ w2 + b2
    pre = x[test] @ q1 + bias1
    hidden = np.clip((pre + div//2) // div, 0, 127)
    scores = hidden @ q2 + bias2
    correct = lambda a: int((a.argmax(axis=1) == y[test]).sum())
    model = dict(source=SOURCE, seed=SEED, epochs=EPOCHS, train_n=len(train), test_n=len(test),
                 w1=q1.tolist(), b1=bias1.tolist(), w2=q2.tolist(), b2=bias2.tolist(),
                 divisor=div, float_correct=correct(float_scores), int_correct=correct(scores))
    samples = [dict(index=int(idx), pixels=x[idx].tolist(), label=int(y[idx]),
                    scores=scores[i].tolist()) for i, idx in enumerate(test)]
    output.mkdir(parents=True, exist_ok=True)
    for name, data in [("model.json", model), ("test_digits.json", dict(source=SOURCE, samples=samples))]:
        (output / name).write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Train {len(train)}, held out {len(test)}, hidden divisor {div}")
    print(f"Float {correct(float_scores)}/{len(test)}. INT8 {correct(scores)}/{len(test)}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "retrained")
    args = parser.parse_args()
    export(args.data, args.out)
