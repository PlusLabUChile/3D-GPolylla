#!/usr/bin/env python3
"""Exporta la frontera de una partición tetraédrica válida a REGN_FACE."""
import argparse
from collections import defaultdict
from pathlib import Path
import sys

import numpy as np

if __package__ is None and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from evaluate import load_mesh
from validate_vem_mesh import audit, reachable


def merge_faces(points, cells):
    # Agrupar por vecino mantiene la misma discretización en ambos lados.
    incidence = defaultdict(list)
    for i, faces in enumerate(cells):
        for face in faces:
            incidence[tuple(sorted(face))].append(i)
    result = []
    for i, faces in enumerate(cells):
        patches = defaultdict(list)
        for face in faces:
            neighbors = incidence[tuple(sorted(face))]
            other = next((j for j in neighbors if j != i), -1)
            patches[other].append(face)
        merged = []
        for patch in patches.values():
            triangles = points[np.array(patch)]
            normals = np.cross(triangles[:, 1]-triangles[:, 0], triangles[:, 2]-triangles[:, 0])
            normals /= np.linalg.norm(normals, axis=1)[:, None]
            edges = defaultdict(list)
            for j, face in enumerate(patch):
                for u, v in zip(face, face[1:]+face[:1]):
                    edges[min(u, v), max(u, v)].append(j)
            links = [[] for _ in patch]
            for uses in edges.values():
                if len(uses) == 2:
                    a, b = uses
                    if np.linalg.norm(normals[a]-normals[b]) < 1e-10:
                        links[a].append(b)
                        links[b].append(a)
            visited = set()
            for j in range(len(patch)):
                if j in visited:
                    continue
                group = reachable(links, j)
                visited.update(group)
                exterior = set()
                for k in sorted(group):
                    face = patch[k]
                    for u, v in zip(face, face[1:]+face[:1]):
                        if (v, u) in exterior:
                            exterior.remove((v, u))
                        else:
                            exterior.add((u, v))
                if not exterior:
                    merged.extend(patch[k] for k in sorted(group))
                    continue
                successors = dict(exterior)
                first = min(successors)
                ring = [first]
                while ring[-1] in successors and successors[ring[-1]] not in ring:
                    ring.append(successors[ring[-1]])
                if len(ring) == len(exterior) and successors.get(ring[-1]) == first:
                    merged.append(tuple(ring))
                else:
                    merged.extend(patch[k] for k in sorted(group))
        result.append(merged)
    return result


def write_regn(prefix, points, cells):
    with Path(str(prefix)+'.node').open('w') as output:
        output.write(f'{len(points)} 3 0 0\n')
        for i, point in enumerate(points):
            output.write(f'{i} ' + ' '.join(format(value, '.17g') for value in point) + '\n')
    with Path(str(prefix)+'.ele').open('w') as output:
        output.write(f'{len(cells)} 0\n')
        for i, cell in enumerate(cells):
            output.write(f'{i} {len(cell)}\n')
            for j, face in enumerate(cell):
                output.write(f'{j} {len(face)} ' + ' '.join(map(str, face)) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('node', 'ele', 'membership', 'prefijo'):
        parser.add_argument(name)
    parser.add_argument('--fusionar-coplanares', action='store_true')
    parser.add_argument('--criterio-face', choices=['area', 'incircle'])
    args = parser.parse_args()
    points, tets, _ = load_mesh(args.node, args.ele)
    membership = np.loadtxt(args.membership, dtype=int, ndmin=1)
    cells, report = audit(points, tets, membership, face_rule=args.criterio_face)
    if not report['malla_valida']:
        raise SystemExit(str(report))
    if args.fusionar_coplanares:
        cells = merge_faces(points, cells)
    write_regn(args.prefijo, points, cells)
