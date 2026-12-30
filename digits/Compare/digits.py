"""Use Step 18 matrix products to classify 8x8 grayscale digits."""
import argparse
from contextlib import nullcontext
import csv
from datetime import datetime
import json
from pathlib import Path
from statistics import median
import struct
import sys
from time import perf_counter

from protocol import checksum, request, unpack_reply

ROOT = Path(__file__).resolve().parent


def load_data():
    model = json.loads((ROOT / "model.json").read_text(encoding="utf-8"))
    samples = json.loads((ROOT / "test_digits.json").read_text(encoding="utf-8"))["samples"]
    if len(samples) != 360 or len({s["index"] for s in samples}) != 360:
        raise ValueError("Expected 360 distinct test indices.")
    return model, samples


def reference(a, b):
    """Independent row-by-column dot products for verification only."""
    columns = list(zip(*b))
    return [[sum(x*y for x, y in zip(row, col)) for col in columns] for row in a]


def simulate(packet, expected_length):
    """Offline stand-in for the board. Only used when --offline is explicit."""
    if (len(packet) != 130 or packet[0] != 0xA8 or expected_length != 258
            or packet[-1] != checksum(packet[1:-1])):
        raise ValueError("Bad offline request")
    rows = list(struct.iter_unpack("8b", packet[1:-1]))
    product = reference(rows[:8], rows[8:])
    words = [product[r+i][c+j] for r, c in ((0, 0), (0, 4), (4, 0), (4, 4))
             for i in range(4) for j in range(4)]
    data = struct.pack("<64i", *words)
    return b"\x58" + data + bytes([checksum(data)])


def dense(x, weights, bias, exchange, trace):
    """Tile [8,K] @ [K,N]. Each partial product comes from an 8x8 reply."""
    n = len(bias)
    acc = [bias.copy() for _ in range(8)]
    for col in range(0, n, 8):
        width = min(8, n - col)
        for start in range(0, len(weights), 8):
            left = [row[start:start+8] for row in x]
            right = [row[col:col+width] + [0]*(8-width) for row in weights[start:start+8]]
            packet = request(left, right)
            partial = unpack_reply(packet, exchange(packet, 258))
            trace.append((left, right, partial))
            for total, part in zip(acc, partial):
                for j in range(width):
                    total[col+j] += part[j]
    return acc


def infer(pixels, model, exchange):
    """Compute one to eight digits. The hardware always receives eight rows."""
    if not 1 <= len(pixels) <= 8 or any(len(row) != 64 or
            any(type(v) is not int or not 0 <= v <= 16 for v in row) for row in pixels):
        raise ValueError("Supply 1 to 8 images of 64 integer pixels in [0, 16].")
    padded = pixels + [[0]*64 for _ in range(8-len(pixels))]
    trace = []
    d = model["divisor"]
    t0 = perf_counter()
    first = dense(padded, model["w1"], model["b1"], exchange, trace)
    hidden = [[min(127, max(0, (v + d//2)//d)) for v in row] for row in first]
    scores = dense(hidden, model["w2"], model["b2"], exchange, trace)
    elapsed = (perf_counter() - t0) * 1000
    return scores[:len(pixels)], trace, elapsed


def check_trace(trace):
    """Validate every signed word, including padding. Never repair bad replies."""
    if len(trace) != 40:
        raise ValueError(f"Expected 40 matrix replies, got {len(trace)}.")
    for number, (a, b, actual) in enumerate(trace, 1):
        expected = reference(a, b)
        if actual != expected:
            for i in range(8):
                for j in range(8):
                    if actual[i][j] != expected[i][j]:
                        raise ValueError(f"Product {number}, row {i}, column {j}: "
                                         f"received {actual[i][j]}, expected {expected[i][j]}.")


def evaluate(model, samples, exchange, mode, output_dir=ROOT):
    print("Classifying 360 held-out images, 8 at a time. Each batch uses 40 products.")
    durations = []
    results = []
    correct = 0
    for start in range(0, len(samples), 8):
        batch = samples[start:start+8]
        number = start//8 + 1
        try:
            scores, trace, ms = infer([s["pixels"] for s in batch], model, exchange)
            check_trace(trace)
        except (OSError, ValueError) as error:
            raise ValueError(f"Batch {number} stopped: {error}") from error
        durations.append(ms)
        for s, row in zip(batch, scores):
            if row != s["scores"]:
                raise ValueError(f"Image {s['index']}: ten output scores differ from the "
                                 "saved independent NumPy result.")
            guess = max(range(10), key=row.__getitem__)
            hit = int(guess == s["label"])
            correct += hit
            results.append([mode, number, f"{ms:.4f}", s["index"], s["label"], guess, hit, 1, *row])
        if start == 0:
            print("First eight labels     ", *(s["label"] for s in batch))
            print("First eight predictions", *(r[5] for r in results))
        if number % 5 == 0:
            print(f"  {len(results):3d}/360 images checked. {correct} classified correctly.", flush=True)
    print(f"PASS - {len(durations)*40:,} matrix products and {len(results)*10:,} scores matched exactly.")
    print(f"Digit accuracy: {correct}/{len(results)} ({100*correct/len(results):.2f}%).")
    if exchange is not simulate:
        print(f"Median per 8 images: {median(durations):.2f} ms including USB and host math, "
              "excluding reference checks.")
    if output_dir is not None:
        tag = "offline" if exchange is simulate else "board"
        path = output_dir / f"digits_{tag}_{datetime.now():%Y%m%d_%H%M%S_%f}.csv"
        with path.open("x", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["mode", "batch", "batch_ms", "image_index", "label", "prediction",
                             "correct", "scores_match", *[f"score_{i}" for i in range(10)]])
            writer.writerows(results)
        print("Saved", path)
    return correct


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--offline", action="store_true", help="simulate exchanges, no hardware")
    modes.add_argument("--port", help="specific Windows serial port, e.g. COM3")
    modes.add_argument("--list", action="store_true", help="list ports without opening any")
    parser.add_argument("--draw", action="store_true", help="open the drawing demo")
    args = parser.parse_args()
    if args.offline:
        mode = "Offline simulation"
        link = nullcontext(simulate)
    else:
        if sys.platform != "win32":
            raise ValueError("Use Windows for hardware or pass --offline to simulate.")
        from windows_uart import board_ports, session
        ports = board_ports()
        print("FTDI channel B ports:", ", ".join(ports) or "none")
        if args.list:
            return
        if not args.port and len(ports) != 1:
            raise ValueError("Connect one Basys 3 or specify its port with --port COM3.")
        port = args.port.upper() if args.port else ports[0]
        mode = f"Basys 3 on {port} at 1,000,000 baud"
        link = session(port)
    model, samples = load_data()
    with link as exchange:
        print(mode, flush=True)
        if args.draw:
            from draw_ui import run

            def predict(pixels):
                rows, trace, _ = infer([pixels], model, exchange)
                check_trace(trace)
                return rows[0]

            run(predict, [(s["pixels"], s["label"]) for s in samples], mode)
        else:
            evaluate(model, samples, exchange, mode)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ImportError) as exc:
        print("STOP -", exc, file=sys.stderr)
        if "--offline" not in sys.argv:
            print("Close other serial apps. Confirm basys3_grid_1m.bit is loaded, then tap Up.")
        sys.exit(1)
