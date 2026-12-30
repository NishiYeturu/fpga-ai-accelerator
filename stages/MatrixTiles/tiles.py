"""Step 15. Schedule large matrix products on a 2x2 Basys 3 array."""

import argparse
import json
from pathlib import Path
import random
import sys
from time import perf_counter

from matrix import request, unpack_reply


def shape(matrix, name):
    """Accept nonempty, rectangular rows of signed 8-bit integers."""
    if not isinstance(matrix, (list, tuple)) or not matrix:
        raise ValueError(f"{name} must have at least one row.")
    width = None
    for row in matrix:
        if not isinstance(row, (list, tuple)) or not row:
            raise ValueError(f"{name} needs nonempty rows.")
        if width is not None and width != len(row):
            raise ValueError(f"{name} must have equally sized rows.")
        width = len(row)
        if any(type(x) is not int or not -128 <= x <= 127 for x in row):
            raise ValueError(f"{name} requires integers in [-128, 127].")
    return len(matrix), width


def dimensions(a, b):
    m, k = shape(a, "A")
    k2, n = shape(b, "B")
    if k != k2:
        raise ValueError(f"A has {k} columns but B has {k2} rows.")
    return m, k, n


def block(matrix, i, j):
    # For odd sizes, pad the missing row or column with zeros on the wire.
    return [matrix[r][c] if r < len(matrix) and c < len(matrix[0]) else 0
            for r in (i, i + 1) for c in (j, j + 1)]


def tiled_matmul(a, b, exchange, on_tile=None):
    """Every 2x2 product in the result comes from a validated board reply."""
    m, k, n = dimensions(a, b)
    output = [[0] * n for _ in range(m)]
    for i in range(0, m, 2):           # output row pair
        for j in range(0, n, 2):       # output column pair
            for h in range(0, k, 2):   # two terms of each dot product
                left = block(a, i, h)
                right = block(b, h, j)
                sent = request(left, right)
                try:
                    partial = unpack_reply(sent, exchange(sent))
                except (ValueError, OSError) as exc:
                    raise ValueError(
                        f"Block starting at row {i}, column {j}, inner index {h}. {exc}"
                    ) from exc
                # The FPGA clears its sums on each request, so Python adds across h.
                for q, value in enumerate(partial):
                    r, c = i + q // 2, j + q % 2
                    if r < m and c < n:
                        output[r][c] += value
                if on_tile is not None:
                    on_tile(i, j, h, partial)
    return output


def reference(a, b):
    """Independent full-length dot products, used only to check the result."""
    columns = list(zip(*b))
    return [[sum(x * y for x, y in zip(row, col)) for col in columns] for row in a]


def demo_cases():
    # The first two blocks reproduce Step 14's familiar 22, 34, 46, 74.
    a = [[2, 4, 1, 2], [6, 8, 3, 4], [1, 0, -1, 2], [0, 1, 2, -1]]
    b = [[1, 3, 2, -1], [5, 7, 0, 1], [2, 0, 1, 0], [0, 2, 0, 1]]
    yield a, b
    rng = random.Random(15)
    yield tuple([[rng.randint(-128, 127) for _ in range(8)] for _ in range(8)]
                for _ in range(2))


def show_tile(values):
    return f"[[{values[0]}, {values[1]}], [{values[2]}, {values[3]}]]"


def run(cases, exchange):
    total = 0
    for a, b in cases:
        m, k, n = dimensions(a, b)
        count = 0
        parts = []

        def observe(i, j, h, partial):
            nonlocal count
            count += 1
            if i == j == 0:
                parts.append(partial)

        print(f"\n{m}x{k} times {k}x{n} ...", flush=True)
        start = perf_counter()
        actual = tiled_matmul(a, b, exchange, observe)
        elapsed = perf_counter() - start
        expected = reference(a, b)
        if actual != expected:
            for r in range(m):
                for c in range(n):
                    if actual[r][c] != expected[r][c]:
                        print(f"FAIL at C[{r},{c}] - got {actual[r][c]}, "
                              f"Python expected {expected[r][c]}.")
                        return 1
        if m == k == n == 4:
            print("Top-left block, two FPGA replies added by Python")
            print("  " + " + ".join(map(show_tile, parts)) +
                  " = " + show_tile(block(actual, 0, 0)))
        if m <= 8 and n <= 8:
            print("Result")
            for row in actual:
                print("  " + " ".join(f"{x:7d}" for x in row))
        print(f"PASS - {m}x{n} result matched Python ({count} FPGA requests).")
        print(f"End-to-end time including USB and host processing: {elapsed*1000:.1f} ms")
        total += count
    print(f"\nPASS - all results matched Python across {total} FPGA requests.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="choose one detected COM port")
    parser.add_argument("--list", action="store_true", help="list ports without opening them")
    parser.add_argument("--input", type=Path, help="JSON file containing arrays A and B")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Run the hardware demo in Windows.")
    from windows_uart import board_ports, session
    try:
        ports = board_ports()
        print("FTDI channel B ports:", ", ".join(ports) or "none")
        if args.list:
            return 0
        if args.input:
            data = json.loads(args.input.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict) or not {"A", "B"} <= data.keys():
                raise ValueError("Input JSON must contain A and B.")
            dimensions(data["A"], data["B"])
            cases = [(data["A"], data["B"])]
        else:
            cases = demo_cases()
        port = args.port.upper() if args.port else (ports[0] if len(ports) == 1 else None)
        if port not in ports:
            raise ValueError("Check the Basys 3 connection or select a detected port with --port COM3.")
        print(f"Using {port} at 115200 baud, 8N1.")
        with session(port) as exchange:
            return run(cases, exchange)
    except (OSError, ValueError) as exc:
        print("FAIL -", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
