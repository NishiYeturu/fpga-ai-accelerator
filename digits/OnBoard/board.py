"""Send one or four digit images to the Basys 3 onboard classifier."""
import argparse
import csv
from dataclasses import dataclass
from datetime import datetime
from functools import reduce
import json
from operator import xor
from pathlib import Path
from statistics import median
import struct
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parent
HINT = "Check the port, program basys3_digits.bit and tap Up (BTNU)."


@dataclass(frozen=True)
class Reply:
    cycles: int
    digits: tuple[int, ...]
    scores: tuple[tuple[int, ...], ...]
    elapsed_ms: float


def pixels_bytes(image):
    if (not isinstance(image, (list, tuple, bytes, bytearray)) or len(image) != 64
            or any(type(x) is not int or not 0 <= x <= 16 for x in image)):
        raise ValueError("Each image needs 64 row-major integer pixels from 0 to 16.")
    return bytes(image)


def infer(exchange, images, detailed=False):
    """One blocking transaction. Only the FPGA supplies digits and raw scores."""
    n = len(images)
    if n not in (1, 4):
        raise ValueError("Send one or four images per request.")
    payload = b"".join(pixels_bytes(image) for image in images)
    request = bytes([(0xE0 if detailed else 0xD0) + n]) + payload
    request += bytes([reduce(xor, request)])
    size = 4 + n + (40 * n if detailed else 0)
    try:
        start = perf_counter_ns()
        reply = exchange(request, size)
        elapsed = (perf_counter_ns() - start) / 1e6
    except OSError as exc:
        raise OSError(f"UART exchange failed ({exc}). {HINT}") from exc
    if len(reply) != size:
        raise ValueError(f"UART timeout or wrong length ({len(reply)}/{size} bytes). {HINT}")
    if reply[0] != (0x60 if detailed else 0x70) + n or reduce(xor, reply):
        raise ValueError(f"Invalid reply header or checksum. {HINT}")
    cycles = int.from_bytes(reply[1:3], "little")
    digits = tuple(reply[3:3 + n])
    if not cycles or any(d > 9 for d in digits):
        raise ValueError(f"Invalid cycle count or digit. {HINT}")
    scores = tuple(struct.iter_unpack("<10i", reply[3 + n:-1]))
    return Reply(cycles, digits, scores, elapsed)


def load_samples(path, replay=False):
    samples = json.loads(path.read_text(encoding="utf-8-sig"))["samples"]
    if len(samples) != (10 if replay else 360):
        raise ValueError(f"Unexpected sample count in {path.name}.")
    for item in samples:
        if type(item["label"]) is not int or item["label"] not in range(10):
            raise ValueError("Expected digit labels from 0 to 9.")
        if not any(pixels_bytes(item["pixels"])):
            raise ValueError("Found an empty drawing.")
    if replay and sorted(s["label"] for s in samples) != list(range(10)):
        raise ValueError("A handwriting round needs one image per digit.")
    return samples


def reference():
    samples = load_samples(ROOT / "test_digits.json")
    # The scores inside test_digits.json belong to an earlier model.
    data = json.loads((ROOT / "expected.json").read_text(encoding="utf-8"))
    scores = dict(zip(data["indices"], map(tuple, data["scores"]), strict=True))
    indices = {s["index"] for s in samples}
    if (len(data["indices"]) != 360 or len(indices) != 360 or indices != scores.keys()
            or any(len(row) != 10 or any(type(v) is not int for v in row)
                   for row in scores.values())):
        raise ValueError("Test data and reference scores do not match.")
    return samples, scores


def drawing(exchange, pixels):
    result = infer(exchange, [pixels], detailed=True)
    return result.digits[0], result.scores[0]


def print_cycles(name, cycles):
    print(f"{name} FPGA core at 100 MHz: {cycles} cycles ({cycles / 100:.2f} us)")


def check_modes(exchange, samples, expected):
    """Warm up, test all other formats and time 15 single compact exchanges."""
    images = [s["pixels"] for s in samples[:16]]
    rows = [expected[s["index"]] for s in samples[:16]]
    wanted = tuple(row.index(max(row)) for row in rows)  # validation only
    single = infer(exchange, images[:1], detailed=True)
    group = infer(exchange, images[:4])
    trials = [infer(exchange, [image]) for image in images]  # first is warmup
    print_cycles("Single image", median(r.cycles for r in trials[1:]))
    print(f"Single compact UART round trip, median of 15: "
          f"{median(r.elapsed_ms for r in trials[1:]):.3f} ms")
    print("One exchange per drawing (previously 40).")
    return (single.digits == wanted[:1] and single.scores == tuple(rows[:1])
            and group.digits == wanted[:4] and tuple(r.digits[0] for r in trials) == wanted)


def measure(exchange, samples, expected=None):
    """Save actual FPGA outputs, including any differences from the reference."""
    replay = expected is None
    prefix = "replay" if replay else "board"
    path = ROOT / f"{prefix}_{datetime.now():%Y%m%d_%H%M%S_%f}.csv"
    correct = digit_matches = score_matches = 0
    cycles = []
    step = 1 if replay else 4
    with path.open("x", newline="", encoding="utf-8") as stream:
        out = csv.writer(stream)
        out.writerow(["index", "label", "fpga_digit", "correct", "batch_size",
                      "batch_cycles", "batch_uart_ms", "digit_match", "scores_matched",
                      *[f"score_{d}" for d in range(10)]])
        for pos in range(0, len(samples), step):
            batch = samples[pos:pos + step]
            result = infer(exchange, [s["pixels"] for s in batch], detailed=True)
            cycles.append(result.cycles)
            for item, digit, scores in zip(batch, result.digits, result.scores, strict=True):
                label = item["label"]
                correct += digit == label
                match = hits = ""
                if replay:
                    print(f"Target {label}   FPGA {digit}", "" if digit == label else "miss")
                else:
                    ref = expected[item["index"]]
                    match = digit == ref.index(max(ref))
                    hits = sum(a == b for a, b in zip(scores, ref, strict=True))
                    digit_matches += match
                    score_matches += hits
                out.writerow([pos if replay else item["index"], label, digit, digit == label,
                              step, result.cycles, f"{result.elapsed_ms:.6f}", match, hits, *scores])
    total = len(samples)
    print_cycles(f"Median per {step}-image batch", median(cycles))
    print(f"FPGA accuracy: {correct}/{total} ({correct / total:.2%})")
    print("Results:", path)
    if not replay:
        print(f"Reference matches: {digit_matches}/{total} digits, "
              f"{score_matches}/{10 * total} raw scores")
        if digit_matches != total or score_matches != 10 * total:
            raise ValueError(f"FPGA outputs differ from expected.json. {HINT}")


def replay_path(path):
    if path:
        return Path(path)
    choices = sorted((ROOT.parent / "Handwriting").glob("handwriting_*.json"))
    if not choices:
        raise ValueError("No saved round in ../Handwriting. Use --replay PATH or --draw.")
    return choices[-1]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=str.upper, help="select a Windows port, e.g. COM3")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="list ports without opening them")
    mode.add_argument("--draw", action="store_true", help="classify drawings on the FPGA")
    mode.add_argument("--replay", nargs="?", const="", metavar="PATH",
                      help="replay a saved handwriting round (default: most recent)")
    mode.add_argument("--self-test", action="store_true", help="run host tests without hardware")
    args = parser.parse_args(argv)
    if args.self_test:
        import unittest
        import test_board
        suite = unittest.defaultTestLoader.loadTestsFromModule(test_board)
        print("Offline host tests using a simulated FPGA.", flush=True)
        return int(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
    if args.replay is not None:
        path = replay_path(args.replay)
        samples = load_samples(path, replay=True)
        print("Replaying", path)
    if sys.platform != "win32":
        raise ValueError("The serial adapter requires Windows. Use --self-test for offline tests.")
    from windows_uart import board_ports, session, BAUD
    ports = board_ports()
    if args.list:
        print("FTDI channel B ports:", ", ".join(ports) or "none")
        return 0
    if not args.port and len(ports) != 1:
        raise ValueError("Connect one Basys 3 or select a port with --list and --port COM3.")
    port = args.port or ports[0]
    print(f"Basys 3 / {port} / {BAUD:,} baud")
    if args.draw:
        from draw_ui import run
        with session(port) as exchange:
            run(lambda pixels: drawing(exchange, pixels), [], f"Basys 3 / {port}")
    elif args.replay is not None:
        with session(port) as exchange:
            measure(exchange, samples)
    else:
        samples, expected = reference()
        with session(port) as exchange:
            modes_ok = check_modes(exchange, samples, expected)
            measure(exchange, samples, expected)
        if not modes_ok:
            raise ValueError(f"Compact or single-image check failed. {HINT}")
        print("PASS - all four request formats matched the reference.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, ImportError, TypeError, KeyError) as exc:
        sys.exit(f"STOP - {exc}")
