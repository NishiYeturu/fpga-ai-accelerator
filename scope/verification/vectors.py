"""Generate golden data for both benches from a separate waveform formula."""
import json
from math import sin, tau
from pathlib import Path
from random import Random
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from model import scores, verify_roms
from acquisition import measure, BASE_RATE
import fault_model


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


def replay(case, variation, periods):
    """Independent C7 oracle. Do not call the app's demo generator here."""
    state = 0x2D3 ^ variation
    for n in range(512):
        cycle, k = divmod(n, 64)
        affected = cycle == 2 + variation
        normal = periods[0]["period"][k]
        if case in (2, 5, 6):
            if affected and case == 2:
                yield 848
            else:
                shift = 10 if affected and case == 5 else 0
                yield periods[1]["period"][(k-shift) % 64]
        elif case == 1 and affected and k in (40, 41, 42):
            yield 4040
        elif case == 3:
            yield normal + state - 512
            bit = bool(state & 512) ^ bool(state & 64)
            state = (state*2 + bit) % 1024
        elif case == 4:
            yield min(max(1348, normal), 2748)
        else:
            yield normal


def evaluate(x):
    x = list(map(int, x))
    assert len(x) == 64 and 0 <= min(x) <= max(x) <= 16
    logits = list(map(int, fault_model.scores(x)))
    winner = logits.index(max(logits))
    assert len(logits) == 10 and winner < 6
    return {"x": x, "scores": logits, "winner": winner}


def make_fault_rows(periods):
    for case in range(7):
        for variant in range(4):
            codes = list(replay(case, variant, periods))
            row = evaluate(fault_model.features(codes))
            assert row["winner"] == case % 6, (case, variant, row)
            yield {"codes": codes, **row}


def write_vectors(rows, prefix, fields):
    Path(prefix + "vectors.json").write_text(json.dumps(rows), encoding="ascii")
    for field, digits in fields:
        mask = 16**digits-1
        words = (v for row in rows for v in row[field])
        Path(prefix + field + ".mem").write_text(
            "".join(f"{v & mask:0{digits}x}\n" for v in words), encoding="ascii")


def main():
    verify_roms()
    fault_model.verify_roms()
    periods = list(make_rows())
    faults = list(make_fault_rows(periods))
    write_vectors(periods, "", [("period",3), ("x",2), ("scores",8)])
    write_vectors(faults, "fault_", [("codes",3), ("x",2), ("scores",8)])
    rng = Random(781)
    inputs = [[0]*64, [16]*64] + [[rng.randrange(17) for _ in range(64)] for _ in range(4)]
    Path("stress.json").write_text(json.dumps([evaluate(x) for x in inputs]), encoding="ascii")
    print("Generated four reference periods, 28 C7 traces and six E2 stress vectors.")


if __name__ == "__main__":
    main()
