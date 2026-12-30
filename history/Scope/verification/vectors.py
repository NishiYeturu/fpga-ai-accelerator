"""Generate golden data for both benches from a separate waveform formula."""
import json
from math import sin, tau
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from model import scores
from acquisition import measure, BASE_RATE


def make_rows():
    for n, period in enumerate((
        [round(2048 + 1200*sin(tau*k/64)) for k in range(64)],
        [3248]*32 + [848]*32,
        [848 + 75*min(k,64-k) for k in range(64)],
        [848 + 38*k for k in range(64)]
    )):
        x = measure(period*8, BASE_RATE).x
        if x is None:
            raise ValueError(f"Signal {n} rejected in preprocessing")
        logits = list(map(int, scores(x)))
        predicted = logits.index(max(logits))
        if len(logits) != 10 or predicted != n:
            raise ValueError(f"Reference expected class {n} but got {logits}")
        yield {"period": period, "x": x, "scores": logits, "winner": predicted}


def main():
    rows = list(make_rows())
    Path("vectors.json").write_text(json.dumps(rows),encoding="ascii")
    for field, digits in [("period",3), ("x",2), ("scores",8)]:
        mask = 16**digits-1
        words = (v for row in rows for v in row[field])
        Path(field + ".mem").write_text("".join(f"{v & mask:0{digits}x}\n" for v in words),
                                        encoding="ascii")
    print("Generated four 64-sample periods and 40 expected neural scores.")


if __name__ == "__main__":
    main()
