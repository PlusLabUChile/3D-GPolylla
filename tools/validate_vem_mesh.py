#!/usr/bin/env python3
"""Valida fronteras de celdas reconstruidas desde una partición tetraédrica."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

if __package__ is None and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from evaluate import load_mesh

FACE_CORNERS = [[1, 2, 3], [0, 3, 2], [0, 1, 3], [0, 2, 1]]


def topology(points, tets):
    p = points[tets]
    signed = np.einsum('ij,ij->i', np.cross(p[:, 1]-p[:, 0], p[:, 2]-p[:, 0]), p[:, 3]-p[:, 0])
    oriented = tets[:, FACE_CORNERS].reshape(-1, 3)
    oriented[np.repeat(signed < 0, 4)] = oriented[np.repeat(signed < 0, 4)][:, ::-1]
    keys, inverse, counts = np.unique(np.sort(oriented, axis=1), axis=0,
                                      return_inverse=True, return_counts=True)
    if np.any(counts > 2):
        raise ValueError('Cara tetraédrica con más de dos incidencias')
    ordering = np.argsort(inverse, kind='stable')
    first = np.r_[0, counts.cumsum()[:-1]]
    paired = counts == 2
    return oriented, keys, inverse, ordering[first[paired]], ordering[first[paired]+1]


def audit(points, tets, membership, mesh_topology=None, face_rule=None):
    if len(membership) != len(tets) or np.any(membership < 0):
        raise ValueError('Cobertura de pertenencia incompleta')
    oriented, keys, inverse, left, right = (
        topology(points, tets) if mesh_topology is None else mesh_topology)
    owners, membership = np.unique(membership, return_inverse=True)
    a, b = left//4, right//4
    same = membership[a] == membership[b]
    internal = np.zeros(len(oriented), dtype=bool)
    internal[left[same]] = internal[right[same]] = True
    bad = defaultdict(set)
    triangles = oriented[left]
    other = oriented[right]
    opposite = np.any(np.column_stack([
        np.all(triangles == np.roll(other[:, ::-1], shift, axis=1), axis=1)
        for shift in range(3)]), axis=1)
    for cell in np.unique(np.r_[membership[a[~opposite]], membership[b[~opposite]]]):
        bad[int(cell)].add('incidencia_incompatible')
    graph = coo_matrix((np.ones(same.sum()), (a[same], b[same])), shape=(len(tets),)*2)
    _, components = connected_components(graph, directed=False)
    representatives = np.unique(components, return_index=True)[1]
    for cell in np.flatnonzero(np.bincount(membership[representatives], minlength=len(owners)) != 1):
        bad[int(cell)].add('tetraedros_desconectados')
    if face_rule:
        p = points[keys]
        score = np.linalg.norm(np.cross(p[:, 1]-p[:, 0], p[:, 2]-p[:, 0]), axis=1)
        if face_rule == 'incircle':
            score /= np.linalg.norm(p-np.roll(p, 1, axis=1), axis=2).sum(axis=1)
        quantized = np.floor(score/score.max()*1e12+0.5).astype(np.int64)
        ids = inverse.reshape(-1, 4)
        best = ids[np.arange(len(ids)), np.argmax(quantized[ids]*(len(keys)+1)-ids, axis=1)]
        barrier = same & (best[a] != inverse[left]) & (best[b] != inverse[left])
        for cell in np.unique(membership[a[barrier]]):
            bad[int(cell)].add('barrera_face_reconstruida')
    boundary = np.flatnonzero(~internal)
    cell_ids = membership[boundary//4]
    order = np.argsort(cell_ids, kind='stable')
    blocks = np.split(oriented[boundary[order]], np.bincount(cell_ids, minlength=len(owners)).cumsum()[:-1])
    cells = []
    for i, block in enumerate(blocks):
        faces = [tuple(map(int, face)) for face in block]
        cells.append(faces)
        edges = defaultdict(list)
        vertices = defaultdict(list)
        for j, (u, v, w) in enumerate(faces):
            for x, y, z in ((u, v, w), (v, w, u), (w, u, v)):
                edges[min(x, y), max(x, y)].append((j, x < y))
                vertices[x].append((y, z))
        if not faces or any(len(uses) != 2 for uses in edges.values()):
            bad[i].add('frontera_no_manifold_arista')
            continue
        adjacent = [[] for _ in faces]
        for (j, first), (k, second) in edges.values():
            if first == second:
                bad[i].add('orientacion_incompatible')
            adjacent[j].append(k)
            adjacent[k].append(j)
        if len(reachable(adjacent, 0)) != len(faces):
            bad[i].add('frontera_desconectada')
        for pairs in vertices.values():
            links = defaultdict(list)
            for u, v in pairs:
                links[u].append(v)
                links[v].append(u)
            if len(reachable(links, pairs[0][0])) != len(links):
                bad[i].add('frontera_no_manifold_vertice')
                break
        p = points[block] - points[block[0, 0]]
        signed = np.einsum('ij,ij->', p[:, 0], np.cross(p[:, 1], p[:, 2]))/6
        if not np.isfinite(signed) or signed <= 0:
            bad[i].add('volumen_no_positivo')
    reasons = Counter(reason for causes in bad.values() for reason in causes)
    return cells, dict(celdas=len(owners), celdas_validas=len(owners)-len(bad),
                       malla_valida=not bad, causas=dict(reasons))


def reachable(links, seed):
    seen, pending = {seed}, [seed]
    while pending:
        for other in links[pending.pop()]:
            if other not in seen:
                seen.add(other)
                pending.append(other)
    return seen


def audit_convex_cells(points, cells):
    """Ejecuta V0 con una subdivisión auxiliar conforme de poliedros convexos."""
    from vem_solve import orientation

    if not cells or not np.isfinite(points).all():
        raise ValueError('Malla vacía o coordenadas no finitas')
    centers, tetrahedra, membership = [], [], []
    incidence = Counter()
    used = set()
    for i, cell in enumerate(cells):
        ids = {v for face in cell for v in face}
        if not ids or min(ids) < 0 or max(ids) >= len(points):
            raise ValueError('Identificador de vértice inválido')
        if any(len(face) < 3 or len(set(face)) != len(face) for face in cell):
            raise ValueError('Cara degenerada')
        used.update(ids)
        center = points[sorted(ids)].mean(axis=0)
        centers.append(center)
        oriented = orientation(cell, points)
        for face in oriented:
            incidence[tuple(sorted(face))] += 1
            first = face.index(min(face))
            face = tuple(face[first:])+tuple(face[:first])
            for j in range(1, len(face)-1):
                a, b, c = face[0], face[j], face[j+1]
                if np.dot(points[a]-center, np.cross(points[b]-center, points[c]-center)) <= 0:
                    raise ValueError(f'Subdivisión no positiva en celda {i}')
                tetrahedra.append((len(points)+i, a, b, c))
                membership.append(i)
    if len(used) != len(points) or max(incidence.values()) > 2:
        raise ValueError('Vértices sin uso o incidencia de cara inválida')
    _, report = audit(np.vstack((points, centers)), np.array(tetrahedra), np.array(membership))
    if not report['malla_valida']:
        raise ValueError(str(report))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('node')
    parser.add_argument('ele')
    parser.add_argument('membership', nargs='?')
    parser.add_argument('--regn-face', action='store_true')
    parser.add_argument('--criterio-face', choices=['area', 'incircle'])
    args = parser.parse_args()
    if args.regn_face:
        from vem_solve import read_regn
        if args.membership is not None or args.criterio_face is not None:
            parser.error('REGN_FACE no usa pertenencia ni criterio Face')
        report = audit_convex_cells(*read_regn(args.node, args.ele))
    else:
        if args.membership is None:
            parser.error('Indique una pertenencia tetraédrica o use --regn-face')
        points, tets, _ = load_mesh(args.node, args.ele)
        membership = np.loadtxt(args.membership, dtype=int, ndmin=1)
        _, report = audit(points, tets, membership, face_rule=args.criterio_face)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report['malla_valida'] else 1)
