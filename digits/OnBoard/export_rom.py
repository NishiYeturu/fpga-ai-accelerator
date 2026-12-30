"""Pack the frozen augmented classifier into the onboard ROMs. Standard library."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def pack(model):
    if model["divisor"] != 47:
        raise ValueError("This hardware implements divisor 47. Recheck the requantizer for other models.")
    weights, biases = [], []
    for layer, k, n in [(1, 64, 32), (2, 32, 10)]:
        w = model[f"w{layer}"]
        b = model[f"b{layer}"]
        assert len(w) == k and all(len(row) == n for row in w) and len(b) == n
        for col in range(0, n, 4):
            for row in w:
                chunk = row[col:col+4] + [0]*(4-len(row[col:col+4]))
                assert all(-128 <= x <= 127 for x in chunk)
                weights.append(sum((x & 255) << (8*i) for i, x in enumerate(chunk)))
        assert all(-32768 <= v <= 32767 for v in b)
        biases.extend([v & 65535 for v in b] + [0]*(-n % 4))
    assert len(weights) == 608 and len(biases) == 44
    # Exhaust every possible numerator after clamping. Truncation must match
    # integer division exactly even one unit either side of each threshold.
    assert all((v*2789 >> 17) == v//47 for v in range(127*47+1))
    return weights, biases


if __name__ == "__main__":
    model = json.loads((ROOT/"augmented.json").read_text(encoding="utf-8"))
    w, b = pack(model)
    (ROOT/"weights.mem").write_text("".join(f"{x:08x}\n" for x in w), encoding="ascii")
    (ROOT/"biases.mem").write_text("".join(f"{x:04x}\n" for x in b), encoding="ascii")
    print("608 weight words and 44 signed biases. All 5,970 requantizer inputs passed.")
