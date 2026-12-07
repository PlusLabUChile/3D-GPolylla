"""Cota del paso crítico de onda escalar con rigidez VEM y masa concentrada."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import eigsh

if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from vem_solve import element_data, read_regn


def critical_step(points, cells, solver='builtin', verify=False, tetrahedra=None):
    maximum = 0.
    mass = np.zeros(len(points))
    rows, cols, data = [], [], []
    for ids, stiffness, _, _, _, _, volumes in element_data(points, cells, solver, tetrahedra):
        # Diagonal positiva por celda, con suma igual a su volumen (densidad unitaria).
        weight = volumes.sum()/len(ids)
        if not np.isfinite(weight) or weight <= 0:
            raise ValueError('Masa elemental no positiva')
        maximum = max(maximum, np.linalg.eigvalsh(stiffness)[-1]/weight)
        if verify:
            mass[ids] += weight
            rows.extend(np.repeat(ids, len(ids)))
            cols.extend(np.tile(ids, len(ids)))
            data.extend(stiffness.ravel())
    if maximum <= 0 or not np.isfinite(maximum):
        raise ValueError('Autovalor elemental máximo inválido')
    result = dict(lambda_max_elemental=maximum, dt_conservador=2/np.sqrt(maximum))
    if verify:
        matrix = coo_matrix((data, (rows, cols)), shape=(len(points),)*2).tocsr()
        counts = Counter(tuple(sorted(f)) for cell in cells for f in cell)
        boundary = {v for f, count in counts.items() if count == 1 for v in f}
        free = np.array(sorted(set(np.flatnonzero(mass))-boundary), dtype=int)
        if len(free):
            inverse_root = 1/np.sqrt(mass[free])
            scaled = matrix[free][:, free].multiply(inverse_root[:, None]).multiply(inverse_root)
            largest = (scaled.toarray()[0, 0] if len(free) == 1 else
                       eigsh(scaled.tocsr(), k=1, which='LA', return_eigenvectors=False)[0])
            if largest > maximum*(1+1e-9):
                raise ValueError('El autovalor global excede la cota elemental')
            result.update(lambda_max_global=largest, dt_global=2/np.sqrt(largest))
        else:
            result.update(lambda_max_global=None, dt_global=None)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('node')
    parser.add_argument('ele')
    parser.add_argument('--solver', choices=('builtin', 'polydim', 'p1'), default='builtin')
    parser.add_argument('--verificar', action='store_true')
    args = parser.parse_args()
    print(json.dumps(critical_step(*read_regn(args.node, args.ele), args.solver, args.verificar)))
