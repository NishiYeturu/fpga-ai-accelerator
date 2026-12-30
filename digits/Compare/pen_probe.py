"""Fixed synthetic mouse paths for smoke tests only. No training or model inputs."""

from math import cos, dist, sin
from random import Random


def _paths(digit, style):
    # Nominal 100-unit square. Pairs mark line endpoints, six-tuples are cubic
    # control points followed by an endpoint. Each returned path is a pen-down.
    if digit == 0:
        w = [17, 22, 26, 18][style]
        return [[(55, 5), (w, 1, w - 4, 48, w, 69),
                 (w + 5, 110, 96 - w, 101, 100 - w, 58),
                 (105 - w, 19, 70, 3, 52, 6)]]
    if digit == 1:
        if style < 2:
            return [[(50, 6), (51, 33, 49, 68, 50, 95)]]
        paths = [[(28, 30), (53, 6), (53, 95)]]
        if style == 3:
            paths.append([(29, 95), (79, 95)])
        return paths
    if digit == 2:
        top = [(18, 29), (30, -10, 96, 1, 74, 38)]
        if style == 3:
            return [top + [(59, 65, 5, 84, 19, 94), (32, 105, 49, 77, 38, 77),
                           (25, 77, 61, 99, 86, 89)]]
        return [top + [(65, 54, 25, 84, 17, 94), (83, 94 - 3 * style)]]
    if digit == 3:
        top = ([(20, 21), (33, -7, 104, 6, 69, 36), (56, 46, 46, 47, 37, 49)]
               if style < 3 else [(18, 9), (78, 8), (39, 49)])
        return [top + [(95, 37, 96, 98, 46, 95), (29, 94, 23, 90, 15, 81)]]
    if digit == 4:
        start = [(28, 6), (42, 4), (20, 6), (66, 5)][style]
        return [[start, (13, 62), (85, 61)], [(66, 5 if style == 3 else 16), (65, 96)]]
    if digit == 5:
        bowl = [(23, 44), (90, 14, 105, 101, 39, 94), (29, 93, 20, 88, 15, 81)]
        if style < 2:
            return [[(79, 7), (27, 7)] + bowl]
        return [[(30, 8)] + bowl, [(27, 8), (79, 6)]]
    if digit == 6:
        start = ([(75, 10), (48, -7, 17, 31, 19, 65)]
                 if style < 2 else [(64, 4), (38, 19, 18, 44, 19, 65)])
        return [start + [(19, 104, 78, 104, 80, 68), (82, 35, 34, 34, 20, 64)]]
    if digit == 7:
        paths = [[(16, 7), (82, 7), (30, 95)]]
        if style == 2:
            paths[0] = [(15, 17), (14, 6), (82, 7), (58, 38, 40, 70, 36, 95)]
        if style == 3:
            paths.append([(32, 53), (77, 52)])
        return paths
    if digit == 8:
        if style == 3:
            return [[(50, 47), (13, 47, 15, 4, 49, 5), (83, 5, 83, 45, 50, 47)],
                    [(50, 47), (90, 48, 91, 96, 49, 95), (6, 94, 11, 48, 50, 47)]]
        return [[(54, 5), (18, 2, 11, 34, 50, 48), (96, 65, 85, 97, 49, 95),
                 (11, 94, 9, 63, 50, 48), (87, 34, 81, 5, 52, 5)]]
    if digit == 9:
        loop = [(78, 26), (72, -6, 17, 0, 19, 35), (20, 65, 74, 58, 78, 26)]
        tail = (73, 96) if style < 2 else (76, 57, 61, 90, 30, 96)
        return [loop, [(78, 19), tail]] if style == 1 else [loop + [tail]]
    raise ValueError(digit)


def _trace(path, rng):
    # Jitter controls once per segment and share the joint with the next one.
    def jitter(x, y):
        return x + rng.uniform(-2.8, 2.8), y + rng.uniform(-2.8, 2.8)

    p = jitter(*path[0])
    yield p
    for command in path[1:]:
        pts = [p] + [jitter(x, y) for x, y in zip(command[::2], command[1::2])]
        steps = max(2, round(sum(dist(a, b) for a, b in zip(pts, pts[1:])) / 2.1))
        for i in range(1, steps + 1):
            t = i / steps
            u = 1 - t
            weights = (u, t) if len(pts) == 2 else (u**3, 3*u*u*t, 3*u*t*t, t**3)
            yield tuple(sum(v*w for v, w in zip(axis, weights)) for axis in zip(*pts))
        p = pts[-1]


def samples():
    """Yield 20 (strokes, label) pairs per digit in 320 x 320 canvas coordinates."""
    rng = Random(43107)
    for label in range(10):
        for index in range(20):
            height = rng.uniform(1.55, 2.40)
            width = height * rng.uniform(0.77, 1.17)
            slant, angle = rng.uniform(-0.10, 0.23), rng.uniform(-0.13, 0.13)
            ox, oy = rng.uniform(141, 179), rng.uniform(141, 179)
            bend, phase = rng.uniform(1, 4), rng.uniform(0, 6.28)
            c, s = cos(angle), sin(angle)
            strokes = []
            for path in _paths(label, index % 4):
                stroke = []
                for x, y in _trace(path, rng):
                    dy = (y - 50) * height
                    dx = (x - 50) * width - slant*dy + bend*sin(y/14 + phase)
                    xy = (round(ox + dx*c - dy*s + rng.uniform(-0.65, 0.65)),
                          round(oy + dx*s + dy*c + rng.uniform(-0.65, 0.65)))
                    if not stroke or xy != stroke[-1]:
                        stroke.append(xy)
                strokes.append(stroke)
            yield strokes, label


if __name__ == "__main__":
    from collections import Counter

    pairs = list(samples())
    assert pairs == list(samples())
    assert Counter(label for _, label in pairs) == {i: 20 for i in range(10)}
    assert len({tuple(map(tuple, strokes)) for strokes, _ in pairs}) == 200
    for strokes, _ in pairs:
        assert strokes and all(len(stroke) >= 2 for stroke in strokes)
        assert all(0 <= x < 320 and 0 <= y < 320 for stroke in strokes for x, y in stroke)
    print("200 distinct, repeatable paths, 20 per digit. All coordinates in bounds.")
