"""Step 18 square matrix protocol at 1,000,000 baud."""

import struct

BITSTREAM_HINT = "Load basys3_grid_1m.bit for 1,000,000 baud, then tap and release Up."


def checksum(payload):
    result = 0
    for byte in payload:
        result ^= byte
    return result


def request(a, b):
    """Send A, then B, each as signed bytes in row order."""
    n = len(a)
    if n not in (4, 8) or len(b) != n or any(
            len(row) != n for matrix in (a, b) for row in matrix):
        raise ValueError("Use two 4x4 matrices or two 8x8 matrices.")
    values = [x for matrix in (a, b) for row in matrix for x in row]
    try:
        payload = struct.pack(f"{2*n*n}b", *values)
    except struct.error as exc:
        raise ValueError("Use signed integers from -128 through 127.") from exc
    return bytes([0xA0 + n]) + payload + bytes([checksum(payload)])


def unpack_reply(sent, reply):
    """Reassemble 4x4 output tiles into a signed 32-bit result matrix."""
    n = sent[0] - 0xA0
    if reply == sent:
        raise ValueError("The board echoed the request. " + BITSTREAM_HINT)
    if not reply:
        raise ValueError("No reply. The old bitstream uses 115,200 baud. " + BITSTREAM_HINT)
    if reply[0] != 0x50 + n:
        raise ValueError(f"Unexpected header {reply[0]:02X}. " + BITSTREAM_HINT)
    if len(reply) != 4*n*n + 2:
        raise ValueError(f"Expected {4*n*n + 2} bytes, received {len(reply)}. " + BITSTREAM_HINT)
    payload = reply[1:-1]
    if checksum(payload) != reply[-1]:
        raise ValueError("Reply checksum failed. Check the USB cable. " + BITSTREAM_HINT)

    # For 8x8, the tiles arrive top left, top right, bottom left, bottom right.
    # Each tile contains four rows of four little-endian signed integers.
    tile_rows = struct.iter_unpack("<4i", payload)
    result = [[0] * n for _ in range(n)]
    for r in range(0, n, 4):
        for c in range(0, n, 4):
            for i in range(4):
                result[r + i][c:c + 4] = next(tile_rows)
    return result
