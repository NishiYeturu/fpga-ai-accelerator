"""Preview and board transport for anomaly traces (C7) and inference (E2)."""
import struct

import acquisition as a


def _settings(case_id, variation):
    if type(case_id) is not int or not 0 <= case_id <= 6:
        raise ValueError("Select an anomaly source in 0..6.")
    if type(variation) is not int or not 0 <= variation <= 3:
        raise ValueError("Select a variation in 0..3.")


def demo(case_id, variation=0):
    """Reproduce the board generator using its eight complete 64-sample cycles."""
    _settings(case_id, variation)
    codes = a.internal(2 if case_id in (2, 5, 6) else 1)
    start = (2 + variation) * 64
    if case_id == 1:
        codes[start+40:start+43] = [4040]*3
    elif case_id == 2:
        codes[start:start+64] = [848]*64
    elif case_id == 3:
        # Add this sample's unsigned LFSR value minus 512 before advancing it.
        state = 0x2D3 ^ variation
        for i in range(a.N):
            codes[i] += state - 512
            feedback = ((state >> 9) ^ (state >> 6)) & 1
            state = ((state << 1) & 0x3FF) | feedback
    elif case_id == 4:
        codes = [max(1348, min(x, 2748)) for x in codes]
    elif case_id == 5:
        codes[start:start+64] = [848]*10 + [3248]*32 + [848]*22
    return codes


def capture(case_id, variation=0, exchange=None, port=None):
    """Return the full untriggered trace. The selected case is never a prediction."""
    _settings(case_id, variation)
    if exchange is None:
        codes = demo(case_id, variation)
        backend = "CPU preview"
    else:
        request = bytes((0xC7, case_id, variation))
        answer = a.transact(exchange, request, 2*a.N+4, 0x5E)
        if answer[1:3] != request[1:]:
            raise ValueError("Anomaly capture settings mismatch. " + a.HINT)
        codes = list(struct.unpack_from("<512H", answer, 3))
        if max(codes) > 4095:
            raise ValueError("Anomaly capture outside the 12-bit range.")
        backend = "FPGA " + str(port or "")
    return a.Record(source=7+case_id, rate_id=1, backend=backend, codes=codes,
                    metrics=a.measure(codes, a.RATES[1]), label=None, scores=None, cycles=None)


def infer(exchange, x):
    """Send only the 64 measured features. Scores are signed, first maximum wins."""
    if (not isinstance(x, (list, tuple, bytes, bytearray)) or len(x) != 64
            or any(type(v) is not int or not 0 <= v <= 16 for v in x)):
        raise ValueError("Expected 64 integer features between 0 and 16.")
    answer = a.transact(exchange, b"\xE2" + bytes(x), 45, 0x62)
    cycles, label, *scores = struct.unpack_from("<HB10i", answer, 1)
    # The mesh exports ten words, but RTL excludes four padding columns.
    if cycles != 1656 or label >= 6 or scores.index(max(scores[:6])) != label:
        raise ValueError("Unexpected anomaly network response. " + a.HINT)
    return label, scores, cycles


def board_check(exchange, port, report=None):
    """Check all 512 samples and all ten integer scores for seven board fixtures."""
    import fault_model
    for case_id, expected in enumerate((0, 1, 2, 3, 4, 5, 0)):
        rec = capture(case_id, 0, exchange, port)
        if rec.codes != demo(case_id, 0):
            raise ValueError(f"Unexpected anomaly samples for case {case_id}. {a.HINT}")
        x = fault_model.features(rec.codes)
        label, scores, cycles = infer(exchange, x)
        if scores != list(fault_model.scores(x)):
            raise ValueError(f"Anomaly score mismatch for case {case_id}. {a.HINT}")
        if label != expected:
            raise ValueError(f"Anomaly case {case_id} expected class {expected}, got {label}.")
        if report:
            report(f"PASS  {a.SOURCES[rec.source]:<18}  512 exact samples   10 exact scores   "
                   f"class {label}   {cycles} inference clocks")
