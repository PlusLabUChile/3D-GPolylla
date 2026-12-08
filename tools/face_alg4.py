"""Reconstrucción propia de la reparación descrita en P005, §3.3."""
from collections import Counter

import numpy as np


def middle_face(fan, barrier):
    """Mediana inferior de las caras interiores tras la barrera, en orden cíclico."""
    return fan[(fan.index(barrier) + len(fan)//2) % len(fan)]


def traverse(mesh, seed, frontier, remaining):
    stack = [seed]
    remaining.remove(seed)
    component, boundary = [], Counter()
    while stack:
        ti = stack.pop()
        component.append(ti)
        tetra = mesh.tetra_list[ti]
        for fi, neighbor in zip(tetra.faces, tetra.neighs):
            if frontier[fi]:
                boundary[fi] += 1
            elif neighbor in remaining:
                remaining.remove(neighbor)
                stack.append(neighbor)
    return component, boundary


def repair(mesh, region, boundary, frontier, stats):
    pending = [(region, boundary)]
    while pending:
        region, boundary = pending.pop()
        barriers = [fi for fi, count in boundary.items() if count == 2]
        if not barriers:
            yield region
            continue
        tips = {ei: fi for fi in barriers for ei in mesh.face_list[fi].edges
                if not mesh.edge_list[ei].is_boundary
                and sum(f in boundary for f in mesh.edge_list[ei].faces) == 1}
        if not tips:
            # P005, §3.3: retirar las barreras internas de la representación.
            stats['celdas_sin_puntas'] += 1
            stats['barreras_omitidas'] += len(barriers)
            yield region
            continue
        cuts = sorted({middle_face(mesh.edge_list[ei].faces, fi) for ei, fi in tips.items()})
        seeds = []
        for fi in cuts:
            frontier[fi] = True
            face = mesh.face_list[fi]
            seeds.extend((face.n1, face.n2))
        stats['caras_cortadas'] += len(cuts)
        remaining = set(region)
        for seed in seeds:
            if seed in remaining:
                pending.append(traverse(mesh, seed, frontier, remaining))
        if remaining:
            raise ValueError('Alg4: las subsemillas no cubren la región')


def partition(mesh, criterion, stats):
    points = np.array([(p.x, p.y, p.z) for p in mesh.node_list])
    p = points[[(f.v1, f.v2, f.v3) for f in mesh.face_list]]
    score = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1)
    if criterion == 'incircle':
        score /= np.linalg.norm(p - np.roll(p, 1, axis=1), axis=2).sum(axis=1)
    # Orden total global para que una propagación termine en una cara terminal.
    rank = np.floor(score/score.max()*1e12 + .5).astype(np.int64)
    best = [max(t.faces, key=lambda fi: (rank[fi], -fi)) for t in mesh.tetra_list]
    frontier, seeds = [], []
    for f in mesh.face_list:
        left = best[f.n1] == f.i
        right = f.n2 >= 0 and best[f.n2] == f.i
        frontier.append(f.n2 < 0 or not (left or right))
        if left and (right or f.n2 < 0):
            seeds.append(f.n1)
    remaining = set(range(mesh.n_tetrahedrons))
    for seed in seeds:
        if seed in remaining:
            region, boundary = traverse(mesh, seed, frontier, remaining)
            stats['regiones_iniciales'] += 1
            stats['regiones_con_barreras'] += any(c == 2 for c in boundary.values())
            yield from repair(mesh, region, boundary, frontier, stats)
    if remaining:
        raise ValueError('Alg4: las semillas terminales no cubren la malla')
