"""Independent finite reference models for the mixed 3/4-Hart workloads."""

from functools import reduce
from operator import xor


def histogram_rows(coherent):
    samples = [[(i * 7 + hart * 3) % 17 for i in range(64)] for hart in range(3)]
    sums = [sum(row) for row in samples]
    bins = [sum(value % 4 == bin_id for row in samples for value in row) for bin_id in range(4)]
    return [[sums[h], 64, *bins, sum(sums) if coherent else sums[h], 7] for h in range(3)]


def ticket_rows(coherent):
    return [
        [2080 + 4160 * h, 4, 16, 16, 40 if coherent else 4 * (h + 1), 40, 65 * h + 1, 65 * h + 64]
        for h in range(4)
    ]


def graph_rows(coherent):
    edges = [6, 24, 40, 64, 192, 128, 129, 1]
    frontier, visited, parity = 1, 1, 0
    for _ in range(8):
        next_frontier = 0
        for hart in range(4):
            neighbors = 0
            for vertex in (hart, hart + 4):
                if frontier & (1 << vertex):
                    neighbors |= edges[vertex]
            parity ^= neighbors
            next_frontier |= neighbors
        frontier = next_frontier & ~visited
        visited |= next_frontier
    return [
        [
            edges[h] + edges[h + 4],
            2,
            visited,
            0,
            parity,
            255 if coherent else (1 << h) | (1 << (h + 4)),
            8,
            edges[h].bit_count() + edges[h + 4].bit_count(),
        ]
        for h in range(4)
    ]


def producer_rows(coherent):
    items = [(n + 1) * (n + 3) for n in range(24)]
    return [
        [
            sum((i + h + 1) * (i % 5 + 1) for i in range(64)),
            24,
            24,
            sum(items) if coherent else 0,
            sum(items[-8:]) if coherent or h == 0 else 0,
            items[16] if coherent or h == 0 else 0,
            items[23] if coherent or h == 0 else 0,
            sum(items),
        ]
        for h in range(3)
    ]


def matrix_rows(coherent):
    matrix = [
        [sum((r - k) * ((k + c) % 5 - 2) for k in range(8)) for c in range(8)] for r in range(8)
    ]
    total = sum(map(sum, matrix))
    maximum = max(max(row) for row in matrix)
    return [
        [
            sum(map(sum, matrix[2 * h : 2 * h + 2])),
            total,
            total if coherent else sum(map(sum, matrix[2 * h : 2 * h + 2])),
            255,
            maximum,
            sum(matrix[i][i] for i in (range(8) if coherent else range(2 * h, 2 * h + 2))),
            64,
            matrix[2 * h][0],
        ]
        for h in range(4)
    ]


def extrema_rows(coherent):
    samples = [
        [-1, 0, -128, 127] + [(i * 37 + h * 19) % 257 - 128 for i in range(4, 64)] for h in range(3)
    ]
    flat = [value for row in samples for value in row]
    return [
        [
            sum(row),
            min(flat),
            max(flat),
            0,
            -1,
            reduce(xor, flat),
            sum(flat) if coherent else sum(row),
            sum(flat),
        ]
        for row in samples
    ]


def stencil_rows(coherent):
    values, history = list(range(1, 17)), [0] * 4
    for _ in range(8):
        previous = values
        values = []
        for i in range(16):
            left, right = (i - 1) % 16, (i + 1) % 16
            a = previous[left] if coherent or left // 4 == i // 4 else 0
            b = previous[right] if coherent or right // 4 == i // 4 else 0
            values.append((a + 2 * previous[i] + b) % 97)
        for h in range(4):
            history[h] += sum(values[4 * h : 4 * h + 4])
    return [
        [
            sum(values[4 * h : 4 * h + 4]),
            sum(values),
            sum(values) if coherent else sum(values[4 * h : 4 * h + 4]),
            history[h],
            values[4 * h],
            values[4 * h + 3],
            8,
            128,
        ]
        for h in range(4)
    ]


def bank_rows(coherent):
    rows = []
    for h in range(3):
        accounts = [116, 102, 112] if coherent else [100, 110, 120]
        if not coherent:
            accounts[h] -= 8 * (h + 1)
            accounts[(h + 1) % 3] += 8 * (h + 1)
        rows.append(
            [
                1000 + 100 * h - 8 * (h + 1),
                *accounts,
                sum((i + 1) * value for i, value in enumerate(accounts)),
                24,
                48,
                24,
            ]
        )
    return rows


def merge_rows(coherent):
    original = [(i * 37 + 11) % 101 + 1 for i in range(64)]
    rows = []
    for h in range(4):
        own = sorted(original[16 * h : 16 * h + 16])
        if coherent:
            visible = sorted(original)
        else:
            visible = [0] * 64
            start = 48 if h == 0 else h * 16
            visible[start : start + 16] = own
        rows.append(
            [
                sum(own),
                sum(visible),
                min(visible),
                max(visible),
                sum((i + 1) * value for i, value in enumerate(visible)),
                sum(a > b for a, b in zip(visible, visible[1:], strict=False)),
                4,
                3,
            ]
        )
    return rows
