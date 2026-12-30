"""Integer waveform network reference. All inference uses the standard library."""
import json
from pathlib import Path
from operator import index

CLASS_NAMES = ("Sine", "Square", "Triangle", "Sawtooth")
_MODEL = json.loads(Path(__file__).with_name("model.json").read_text(encoding="utf-8"))
_W1 = list(zip(*_MODEL["w1"]))
_W2 = list(zip(*_MODEL["w2"]))


def scores(x):
    """Return all ten hardware scores for a single cycle of 64 values in 0..16."""
    x = [index(v) for v in x]
    if len(x) != 64 or min(x) < 0 or max(x) > 16:
        raise ValueError("Expected one period sampled at 64 points, each in 0..16.")
    hidden = []
    for b, row in zip(_MODEL["b1"], _W1, strict=True):
        z = b + sum(a*w for a, w in zip(x, row))
        hidden.append(max(0, min(127, (z+23)//47)))
    return [b + sum(a*w for a, w in zip(hidden, row))
            for b, row in zip(_MODEL["b2"], _W2, strict=True)]


def verify_roms():
    """Decode the memory files used by Vivado and compare to the host model."""
    root = Path(__file__).resolve().parent
    words = [bytes.fromhex(word)[::-1] for word in (root/"weights.mem").read_text().splitlines()]
    biases = [int(s,16) for s in (root/"biases.mem").read_text().splitlines()]
    if len(words)!=608 or any(len(word)!=4 for word in words) or len(biases)!=44:
        raise ValueError("Unexpected ROM length")
    if _MODEL["divisor"] != 47:
        raise ValueError("The FPGA requires hidden divisor 47")
    for layer, base, offset, depth, width in ((1,0,0,64,32),(2,512,32,32,12)):
        for col in range(width):
            bias = biases[offset + col]
            bias = bias - 65536 if bias >= 32768 else bias
            expected_b = _MODEL[f"b{layer}"][col] if layer == 1 or col < 10 else 0
            if bias != expected_b:
                raise ValueError(f"Bias mismatch in layer {layer} at {col}")
            for k in range(depth):
                v = words[base + depth*(col//4) + k][col%4]
                value = v - 256 if v >= 128 else v
                expected_w = _MODEL[f"w{layer}"][k][col] if layer==1 or col<10 else 0
                if value != expected_w:
                    raise ValueError(f"Weight mismatch in layer {layer} at ({k},{col})")


if __name__ == "__main__":
    verify_roms()
    print("PASS - 608 weight words and 44 biases match the integer model including padding.")
