"""Genera Voro++ recortado al cubo y calibra vértices del espacio VEM."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np
from scipy.spatial import cKDTree

if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from export_regn_face import write_regn
from validate_vem_mesh import audit_convex_cells


def weld_vertices(points, tolerance):
    """Unifica IDs separados por redondeo de un mismo vértice."""
    parents = np.arange(len(points))
    for a, b in cKDTree(points).query_pairs(tolerance, output_type='ndarray'):
        while parents[a] != a:
            a = parents[a]
        while parents[b] != b:
            b = parents[b]
        parents[max(a, b)] = min(a, b)
    for i, parent in enumerate(parents):
        parents[i] = parents[parent]
    unique, ids = np.unique(parents, return_inverse=True)
    return points[unique], ids


def parse_cells(lines):
    vertices, cells = [], []
    for line in lines:
        coords, counts = line.split('|')
        local = np.fromstring(coords, sep=' ').reshape(-1, 3)
        indices = np.fromstring(counts, sep=' ', dtype=int)
        cell = []
        i = 0
        while i < len(indices):
            n = indices[i]
            face = indices[i+1:i+n+1]
            if n < 3 or len(face) != n or min(face) < 0 or max(face) >= len(local):
                raise ValueError('Cara Voro++ inválida')
            cell.append(tuple(face+len(vertices)))
            i += n+1
        cells.append(cell)
        vertices.extend(local)
    points = np.array(vertices)
    points, ids = weld_vertices(points, 1e-11)
    return points, [[tuple(map(int, ids[list(face)])) for face in cell] for cell in cells]


def generate(exe, target, seed, prefix, attempts=6):
    count = max(1, round(target/6))
    best = None
    history = []
    for _ in range(attempts):
        coords = np.random.default_rng(seed).random((count, 3))
        raw = prefix.with_suffix('.cells')
        started = perf_counter()
        with raw.open('w') as output:
            subprocess.run([exe, str(max(1, round((count/6)**(1/3))))],
                           input=''.join(f'{i} {x:.17g} {y:.17g} {z:.17g}\n'
                                         for i, (x, y, z) in enumerate(coords)),
                           text=True, stdout=output, check=True, timeout=3600)
        elapsed = perf_counter()-started
        with raw.open() as source:
            points, cells = parse_cells(source)
        if len(cells) != count:
            raise ValueError('Voro++ omitió semillas')
        error = abs(len(points)-target)/target
        history.append(dict(semillas=count, vertices=len(points), mallado_s=elapsed))
        if best is None or error < best[0]:
            best = error, points, cells, history[-1]
        adjusted = max(1, round(count*target/len(points)))
        if error <= .05 or adjusted == count:
            break
        count = adjusted
    error, points, cells, chosen = best
    gate = audit_convex_cells(points, cells)
    write_regn(prefix, points, cells)
    return dict(chosen, historial=history, desviacion_gdl=error, **gate)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('target', type=int)
    parser.add_argument('prefix', type=Path)
    parser.add_argument('--seed', type=int, default=20261207)
    args = parser.parse_args()
    print(json.dumps(generate(args.exe, args.target, args.seed, args.prefix)))
