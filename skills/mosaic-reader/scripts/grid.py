"""Find patches of repeated rectangular runs. Never label an avatar as text."""

from collections import defaultdict

import numpy as np


def repeats(row, minimum, maximum):
    # A run may span multiple cells if neighbouring cells have identical ink.
    cuts = np.r_[0, np.flatnonzero(np.diff(row)) + 1, len(row)]
    widths = np.diff(cuts)
    j = 0
    while j < len(widths) - 1:
        d = int(widths[j])
        if minimum <= d <= maximum and widths[j + 1] == d:
            a, b = j, j + 2
            while a and widths[a - 1] % d == 0 and widths[a - 1] <= 4 * d:
                a -= 1
            while b < len(widths) and widths[b] % d == 0 and widths[b] <= 4 * d:
                b += 1
            if b - a >= 3:
                yield (int(cuts[a]), int(cuts[b]), d)
            j = b
        else:
            j += 1


def scan(rgb, minimum=4, maximum=96):
    packed = rgb.astype(np.uint32) @ np.array([65536, 256, 1], np.uint32)
    rows = defaultdict(list)
    for y, row in enumerate(packed):
        for k in repeats(row, minimum, maximum):
            rows[k].append(y)
    parts = []
    for (x, end, d), indices in rows.items():
        # Split when the run lengths coincide but the colours change.
        a = indices[0]
        for y, z in zip(indices, indices[1:] + [packed.shape[0] + 1]):
            if z != y + 1 or not np.array_equal(packed[z, x:end], packed[y, x:end]):
                if y - a + 1 >= max(3, d // 3):
                    parts.append([x, a, end, y + 1, d])
                a = z
    groups = []
    for l, t, r, b, d in sorted(parts, key=lambda p: p[1]):
        for rec in reversed(groups):
            x, y, x1, y1, step = rec
            if (
                d == step
                and (l - x) % d == 0
                and 0 <= t - y1 <= 2
                and min(x1, r) - max(x, l) >= 2 * d
            ):
                rec[:] = [min(l, x), y, max(r, x1), b, d]
                break
        else:
            groups.append([l, t, r, b, d])
    results = []
    for l, t, r, b, d in groups:
        slab = packed[t:b, l:r]
        if int(np.ptp(rgb[t:b, l:r].reshape(-1, 3).astype(int), axis=0).max()) < 6:
            continue
        changed = np.count_nonzero(slab[1:] != slab[:-1], axis=1)
        edges = np.flatnonzero(changed >= (r - l) * 0.35) + t + 1
        phase = int(np.bincount(edges % d).argmax()) if len(edges) else t % d
        results.append(
            {
                "box": [l, t, r, b],
                "pitch": d,
                "columns": (r - l) // d,
                "y_phase": phase,
                "observed_height": b - t,
                "kind": "periodic_patch",
            }
        )
    return results


def measure(a, d, mode="mean"):
    if mode == "mean":
        rows = np.arange(0, a.shape[0], d)
        cols = np.arange(0, a.shape[1], d)
        n = np.diff(np.r_[rows, a.shape[0]])[:, None] * np.diff(np.r_[cols, a.shape[1]])
        return np.add.reduceat(np.add.reduceat(a, rows, 0), cols, 1) / n
    i = d // 2 if mode == "center" else 0
    return a[i::d, i::d]


def observe(a, d, mode):
    if not d:
        return a, 0.0
    # Cell colour is estimated from all pixels even for point-sampling generators.
    cells = measure(a, d)
    flat = cells.repeat(d, 0).repeat(d, 1)[: a.shape[0], : a.shape[1]]
    noise = np.sqrt(np.mean((a - flat) ** 2))
    if mode == "center":
        cells = cells[
            : len(range(d // 2, len(a), d)), : len(range(d // 2, a.shape[1], d))
        ]
    return cells, float(noise)
