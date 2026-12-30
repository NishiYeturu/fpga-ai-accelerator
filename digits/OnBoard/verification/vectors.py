"""Create XSim / Icarus $readmemh files in the current working directory."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def dense(row, weights, bias):
    return [b + sum(x * w for x, w in zip(row, col))
            for col, b in zip(zip(*weights), bias)]


def reference(image, model):
    first = dense(image, model["w1"], model["b1"])
    d = model["divisor"]
    hidden = [min(127, max(0, (v + d // 2) // d)) for v in first]
    return dense(hidden, model["w2"], model["b2"])


def directed(model):
    # Two more four-row batches. Force hidden unit 23 past saturation.
    # The sparse two-pixel input ties digits 0 and 8 at 915 in this model.
    return [
        [0] * 64,
        [16] * 64,
        [16 if w[23] > 0 else 0 for w in model["w1"]],
        [16] + [0] * 33 + [14] + [0] * 29,
        [16] + [0] * 63,
        [0] * 63 + [16],
        [16 * ((i + i // 8) % 2) for i in range(64)],
        [i % 17 for i in range(64)],
    ]


def write_hex(name, values, digits):
    mask = 16 ** digits - 1
    with Path(name).open("w", encoding="ascii", newline="\n") as dest:
        for v in values:
            dest.write(f"{v & mask:0{digits}x}\n")


def main():
    model = load("augmented.json")
    samples = load("test_digits.json")["samples"]
    golden = load("expected.json")
    ids = [s["index"] for s in samples]
    if len(set(ids)) != 360 or len(ids) != 360 or ids != golden["indices"]:
        raise ValueError("The 360 expected image indices must match in order")

    images = [s["pixels"] for s in samples] + directed(model)
    for i, row in enumerate(images):
        if len(row) != 64 or any(type(x) is not int or not 0 <= x <= 16 for x in row):
            raise ValueError(f"Bad pixels in image {i}")
    scores = [reference(image, model) for image in images]
    # The scores stored in test_digits.json belong to the earlier model.
    if scores[:360] != golden["scores"]:
        raise ValueError("Augmented model disagrees with expected.json")
    guesses = [row.index(max(row)) for row in scores]  # First maximum wins.
    write_hex("pixels.mem", (x for row in images for x in row), 2)
    write_hex("scores.mem", (x for row in scores for x in row), 8)
    write_hex("predictions.mem", guesses, 1)
    print(f"Generated {len(images)} images, verified 3600 held-out scores.")


if __name__ == "__main__":
    main()
