#!/usr/bin/env python3
"""Comprueba contactos por arista en cuatro particiones archivadas de Cavidades."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys
from unittest.mock import patch

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

if __package__ is None and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from evaluate import load_mesh
from validate_vem_mesh import audit
from vem_polydim import polydim_elements
from vem_solve import linear_solution, solve

MESHES = ('random_1000_s1', 'random_1000_s2', 'quality_1000_s1', 'quality_5000_s1')


def example_edge(points, groups, cells, owners):
    for i, faces in enumerate(cells):
        edges = defaultdict(list)
        for face in faces:
            for u, v in zip(face, face[1:]+face[:1]):
                edges[tuple(sorted((u, v)))].append(face)
        for edge, incidence in edges.items():
            if len(incidence) <= 2:
                continue
            local_tets = groups[i][(np.isin(groups[i], edge).sum(axis=1) == 2)]
            link = [tuple(sorted(set(t)-set(edge))) for t in local_tets]
            ids = {v: k for k, v in enumerate(sorted({v for pair in link for v in pair}))}
            corners = np.array([[ids[v] for v in pair] for pair in link]).T
            graph = coo_matrix((np.ones(len(link)), corners), shape=(len(ids),)*2)
            sectors = connected_components(graph, directed=False, return_labels=False)
            normals = np.array([np.cross(points[b]-points[a], points[c]-points[a])
                                for a, b, c in incidence])
            normals /= np.linalg.norm(normals, axis=1)[:, None]
            report = dict(celda=int(owners[i]), arista=edge, coordenadas=points[list(edge)].tolist(),
                          caras=incidence, sectores=sectors, tetraedros_incidentes=len(link),
                          rango_normales=int(np.linalg.matrix_rank(normals, tol=1e-8)))
            return i, report
    return None, None


def patch_status(points, cells, groups, solver):
    try:
        solve(points, cells, exact=linear_solution, estimate=False, solver=solver, tetrahedra=groups)
    except (ValueError, RuntimeError) as exc:
        return str(exc)
    return 'completada'


def inspect(root, name):
    directory = root/'meshes'/name
    points, tets, _ = load_mesh(directory/'input.1.node', directory/'input.1.ele')
    membership = np.loadtxt(root/'runs'/name/'cavity-ascending/quality_0.membership', dtype=int)
    cells, report = audit(points, tets, membership)
    ids = np.argsort(membership, kind='stable')
    owners, starts = np.unique(membership[ids], return_index=True)
    groups = np.split(tets[ids], starts[1:])
    report.update(malla=name, gate_estricto=report['malla_valida'],
                  prueba_builtin=patch_status(points, cells, groups, 'builtin'),
                  prueba_polydim_con_gate=patch_status(points, cells, groups, 'polydim'))
    i, example = example_edge(points, groups, cells, owners)
    report['ejemplos'] = []
    if example is None:
        return report
    report['ejemplos'].append(example)
    try:
        native_ids, matrix, gradient, _, _, volume = next(
            polydim_elements(points, [cells[i]], [groups[i]]))
        example.update(volumen_nativo=volume, matriz_finita=bool(np.isfinite(matrix).all()),
                       defecto_gradiente_afin=float(
                           np.max(np.abs(gradient @ points[native_ids]-np.eye(3)))))
    except (ValueError, RuntimeError) as exc:
        example['rechazo_nativo'] = str(exc)
    try:
        # Las caras reconstruidas por audit ya tienen orientación exterior.
        # Esta prueba omite el gate sólo para observar el comportamiento nativo.
        with patch('vem_solve.orientation', side_effect=lambda faces, _: faces):
            observation = solve(points, cells, solver='polydim', tetrahedra=groups,
                                estimate=False, patch=True)
        report['prueba_polydim_sin_gate'] = {
            **{key: observation[key] for key in ('l2', 'h1', 'linf')},
            'parche_error_nodal_max': observation['parche']['error_nodal_max'],
        }
    except (ValueError, RuntimeError) as exc:
        report['prueba_polydim_sin_gate'] = str(exc)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('c1', type=Path)
    parser.add_argument('resumen_v0', type=Path)
    args = parser.parse_args()
    source = json.loads(args.resumen_v0.read_text())
    ascending = next(row for row in source if row['variante'] == 'cavity-ascending')
    print(json.dumps(dict(c1_ascendente=ascending,
                          muestras=[inspect(args.c1, name) for name in MESHES]),
                     ensure_ascii=False, indent=2, allow_nan=False))
