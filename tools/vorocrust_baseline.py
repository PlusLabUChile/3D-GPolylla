"""Convierte la conectividad de VoroCrust y calibra R_MAX por dominio."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np

if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from evaluate import rows
from export_regn_face import write_regn
from validate_vem_mesh import audit_convex_cells
from vem_solve import orientation
from voro_baseline import weld_vertices


def surface_obj(poly, output):
    records = rows(poly)
    count = int(next(records)[0])
    ids, points, faces = {}, [], []
    for _ in range(count):
        index, x, y, z, *_ = next(records)
        ids[int(index)] = len(points)+1
        points.append((float(x), float(y), float(z)))
    count = int(next(records)[0])
    for _ in range(count):
        polygons, holes, *_ = map(int, next(records))
        if polygons != 1 or holes:
            raise ValueError('Se requieren facetas simples de C1')
        n, *vertices = map(int, next(records))
        if n != 3 or len(vertices) != 3:
            raise ValueError('Se requieren facetas triangulares')
        faces.append([ids[v] for v in vertices])
    oriented = orientation([tuple(v-1 for v in f) for f in faces], np.array(points))
    write_obj(output, points, [[v+1 for v in face] for face in oriented])


def write_obj(output, points, faces):
    with output.open('w') as stream:
        for point in points:
            stream.write('v '+' '.join(format(x, '.17g') for x in point)+'\n')
        for face in faces:
            stream.write('f '+' '.join(map(str, face))+'\n')


def cube_obj(output):
    points = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
              (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
    quads = [(4, 3, 2, 1), (5, 6, 7, 8), (1, 2, 6, 5),
             (2, 3, 7, 6), (3, 4, 8, 7), (4, 1, 5, 8)]
    write_obj(output, points, [(a, b, c) for u, v, w, x in quads
                               for a, b, c in ((u, v, w), (u, w, x))])


def read_cells(path):
    cells = defaultdict(list)
    with path.open() as stream:
        vertices, faces = map(int, next(stream).split())
        points = np.array([list(map(float, next(stream).split())) for _ in range(vertices)])
        for _ in range(faces):
            n, *values = map(int, next(stream).split())
            if len(values) != n+2 or n < 3 or values[-2] == values[-1]:
                raise ValueError('Incidencia VoroCrust inválida')
            for seed in values[-2:]:
                if seed:
                    cells[seed].append(tuple(values[:n]))
    original = sorted({v for cell in cells.values() for face in cell for v in face})
    if not original or original[0] < 0 or original[-1] >= len(points):
        raise ValueError('VoroCrust no exportó una malla interior utilizable')
    points, welded = weld_vertices(points[original], 1e-11*np.linalg.norm(np.ptp(points[original], axis=0)))
    ids = dict(zip(original, map(int, welded)))
    cleaned = []
    for seed in sorted(cells):
        cell = []
        for raw in cells[seed]:
            face = tuple(ids[i] for i in raw)
            face = tuple(v for i, v in enumerate(face) if v != face[i-1])
            if len(set(face)) >= 3:
                cell.append(face)
        cleaned.append(cell)
    used = sorted({v for cell in cleaned for face in cell for v in face})
    final = {v: i for i, v in enumerate(used)}
    return points[used], [[tuple(final[v] for v in face) for face in cell] for cell in cleaned]


def generate(exe, surface, target, prefix, attempts=5, timeout=600, max_vertices=None):
    coords = np.array([tuple(map(float, row.split()[1:4]))
                       for row in surface.read_text().splitlines() if row.startswith('v ')])
    radius = 2.5*np.linalg.norm(np.ptp(coords, axis=0))/target**(1/3)
    best = None
    history = []
    for i in range(attempts):
        work = prefix.parent/f'{prefix.name}-r{i}'
        work.mkdir(exist_ok=True)
        (work/'surface.obj').write_bytes(surface.read_bytes())
        (work/'vc.in').write_text(f'INPUT_MESH_FILE = surface.obj\nR_MAX = {radius:.17g}\n'
                                  'R_MIN = 0\nNUM_THREADS = 1\nVC_ANGLE = 30\n'
                                  'LIP_CONST = 0.5\nGENERATE_VCG_FILE\n')
        raw = work/'mesh.cells'
        raw.unlink(missing_ok=True)
        started = perf_counter()
        record = dict(r_max=radius, traza=str(work/'vc.log'))
        history.append(record)
        try:
            with (work/'vc.log').open('w') as log:
                subprocess.run([exe, '-vc', 'vc.in'], cwd=work, stdout=log,
                               stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                               check=True, timeout=timeout)
            record['mallado_s'] = perf_counter()-started
            points, cells = read_cells(raw)
        except (subprocess.SubprocessError, OSError, ValueError) as exc:
            record.update(causa=str(exc), pared_s=perf_counter()-started)
            break
        record['vertices'] = len(points)
        error = abs(len(points)-target)/target
        try:
            if max_vertices is not None and len(points) > max_vertices:
                raise ValueError(f'{len(points)} vértices exceden el tope de humo {max_vertices}')
            gate = audit_convex_cells(points, cells)
        except ValueError as exc:
            record['causa'] = str(exc)
        else:
            if best is None or error < best[0]:
                best = error, points, cells, record, gate
            if error <= .10:
                break
        adjusted = radius*np.clip((len(points)/target)**(1/3), .6, 1.7)
        if abs(adjusted/radius-1) < .01:
            break
        radius = adjusted
    if best is None:
        raise ValueError(f'VoroCrust sin malla V0 válida: {history}')
    error, points, cells, chosen, gate = best
    write_regn(prefix, points, cells)
    return dict(chosen, historial=history, desviacion_gdl=error, **gate)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('surface', type=Path)
    parser.add_argument('target', type=int)
    parser.add_argument('prefix', type=Path)
    args = parser.parse_args()
    print(json.dumps(generate(args.exe.resolve(), args.surface, args.target, args.prefix)))
