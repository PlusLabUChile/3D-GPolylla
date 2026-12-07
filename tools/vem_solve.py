#!/usr/bin/env python3
"""Poisson 3D con VEM k=1 y estabilización dofi-dofi."""
import argparse
from collections import Counter
import json
import resource
import sys
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import cg

if __package__ is None and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from cond_estimate import condition_number
from evaluate import rows
from validate_published import regn_regions


def solution(points):
    x, y, z = points.T
    a = 2 * np.pi
    phases = a * np.column_stack((x*y, y*z, z))
    s, c = np.sin(phases).T, np.cos(phases).T
    phase_grad = a * np.stack((np.column_stack((y, x, 0*x)),
                               np.column_stack((0*x, z, y)),
                               np.column_stack((0*x, 0*x, 1+0*x))))
    products = np.array([s[(i+1)%3]*s[(i+2)%3] for i in range(3)])
    grad_s = np.einsum('in,inj->nj', c*products, phase_grad)
    lap_s = -np.einsum('n,inj,inj->n', s.prod(axis=0), phase_grad, phase_grad)
    for i, j, k in ((0, 1, 2), (0, 2, 1), (1, 2, 0)):
        lap_s += 2*c[i]*c[j]*s[k]*np.einsum('ij,ij->i', phase_grad[i], phase_grad[j])
    value = x**3*y**2*z + x*s.prod(axis=0)
    grad = np.column_stack((3*x*x*y*y*z, 2*x**3*y*z, x**3*y*y)) + x[:, None]*grad_s
    grad[:, 0] += s.prod(axis=0)
    return value, grad, -(6*x*y*y*z + 2*x**3*z + x*lap_s + 2*grad_s[:, 0])


def linear_solution(points):
    grad = np.broadcast_to([2., -3., 0.5], points.shape)
    return 1 + points @ grad[0], grad, np.zeros(len(points))


def read_regn(node, ele):
    source = rows(node)
    count, dimension, *_ = map(int, next(source))
    if dimension != 3:
        raise ValueError('Se requieren coordenadas 3D')
    ids, points = {}, []
    for row in source:
        ids[int(row[0])] = len(points)
        points.append(tuple(map(float, row[1:4])))
    if count != len(ids) or count != len(points) or not np.isfinite(points).all():
        raise ValueError('Cantidad de vértices inconsistente')
    cells = [[tuple(ids[v] for v in f) for f in cell] for cell in regn_regions(rows(ele))]
    return np.array(points), cells


def orientation(faces, points):
    """Orienta una frontera por propagación a través de sus aristas."""
    edges = {}
    for i, face in enumerate(faces):
        for j, u in enumerate(face):
            v = face[(j+1) % len(face)]
            edges.setdefault(tuple(sorted((u, v))), []).append((i, 1 if u < v else -1))
    links = [[] for _ in faces]
    for incident in edges.values():
        if len(incident) != 2:
            raise ValueError('Incidencia de arista distinta de dos')
        (i, a), (j, b) = incident
        links[i].append((j, -a*b))
        links[j].append((i, -a*b))
    signs, stack = {0: 1}, [0]
    while stack:
        i = stack.pop()
        for j, relative in links[i]:
            sign = signs[i]*relative
            if j not in signs:
                signs[j] = sign
                stack.append(j)
            elif signs[j] != sign:
                raise ValueError('Frontera no orientable')
    if len(signs) != len(faces):
        raise ValueError('Frontera desconectada')
    oriented = [face if signs[i] == 1 else face[::-1] for i, face in enumerate(faces)]
    triangles = points[[[f[0], f[j], f[j+1]] for f in oriented for j in range(1, len(f)-1)]]
    triangles -= triangles[0, 0].copy()
    volume = np.einsum('ij,ij->', triangles[:, 0], np.cross(triangles[:, 1], triangles[:, 2]))
    if volume == 0 or not np.isfinite(volume):
        raise ValueError('Volumen nulo o no finito')
    return oriented if volume > 0 else [f[::-1] for f in oriented]


def local_system(points, faces):
    """Calcula la proyección lineal usando el flujo integrado en las caras."""
    center = points.mean(axis=0)
    gradient = np.zeros((3, len(points)))
    tetrahedra = []
    triangles = np.array([face for face in faces if len(face) == 3], dtype=int).reshape(-1, 3)
    triangle_points = points[triangles]
    area_vectors = np.cross(triangle_points[:, 1]-triangle_points[:, 0],
                            triangle_points[:, 2]-triangle_points[:, 0])/2
    if np.any(np.all(area_vectors == 0, axis=1)):
        raise ValueError('Cara de área nula')
    np.add.at(gradient.T, triangles, area_vectors[:, None, :]/3)
    for face in faces:
        if len(face) == 3:
            continue
        p = points[list(face)]
        next_p = np.roll(p, -1, axis=0)
        centered = p - p[0]
        area_vector = np.cross(centered, np.roll(centered, -1, axis=0)).sum(axis=0)/2
        area = np.linalg.norm(area_vector)
        if area == 0:
            raise ValueError('Cara de área nula')
        weights = np.full(len(face), 1/len(face))
        if len(face) > 3:
            # Media de la proyección lineal de la cara, fijada por su media nodal.
            normal = area_vector/area
            flux = np.cross(next_p-p, normal)/2
            face_gradient = (flux + np.roll(flux, 1, axis=0))/area
            signed_areas = np.cross(p[1:-1]-p[0], p[2:]-p[0]) @ normal
            centroid_offset = signed_areas @ ((p[0]+p[1:-1]+p[2:])/3-p.mean(axis=0))/(2*area)
            weights += face_gradient @ centroid_offset
        gradient[:, list(face)] += area_vector[:, None]*weights
        tetrahedra.extend([center, p[0], p[i], p[i+1]] for i in range(1, len(face)-1))
    triangle_tets = np.concatenate((np.broadcast_to(center, (len(triangles), 1, 3)),
                                   triangle_points), axis=1)
    tets = np.concatenate((triangle_tets, np.array(tetrahedra).reshape(-1, 4, 3)))
    volumes = np.linalg.det(tets[:, 1:]-tets[:, :1])/6
    volume = volumes.sum()
    if volume <= 0:
        raise ValueError('Volumen orientado no positivo')
    gradient /= volume
    residual = np.eye(len(points)) - (1/len(points) + (points-center) @ gradient)
    stiffness = volume*(gradient.T @ gradient)
    stiffness += np.cbrt(volume)*(residual.T @ residual)
    return stiffness, gradient, center, tets, volumes


def quadrature(tets, volumes):
    # Transformación de Duffy con Gauss-Legendre tensorial de orden cuatro.
    a, b, c = QUAD_COORDS
    bary = np.array([1-a, a*(1-b), a*b*(1-c), a*b*c]).T
    weights = 6*QUAD_WEIGHTS*a*a*b
    return (bary @ tets).reshape(-1, 3), (volumes[:, None]*weights).ravel()


roots, weights = np.polynomial.legendre.leggauss(4)
QUAD_COORDS = np.array(np.meshgrid(*([(roots+1)/2]*3), indexing='ij')).reshape(3, -1)
QUAD_WEIGHTS = np.prod(np.meshgrid(*([weights/2]*3), indexing='ij'), axis=0).ravel()


def p1_element(points):
    center = points.mean(axis=0)
    jacobian = points[1:]-points[0]
    slopes = np.linalg.solve(jacobian, np.eye(3))
    gradient = np.column_stack((-slopes.sum(axis=1), slopes))
    volumes = np.array([abs(np.linalg.det(jacobian))/6])
    stiffness = volumes[0]*(gradient.T @ gradient)
    return stiffness, gradient, center, points[None, :, :], volumes


def element_data(points, cells, solver, tetrahedra):
    if solver == 'polydim':
        from vem_polydim import polydim_elements

        native = polydim_elements(points, cells, tetrahedra)
    for i, cell in enumerate(cells):
        if solver == 'polydim':
            ids, stiffness, gradient, center, intercept, volume = next(native)
        else:
            ids = np.array(sorted({v for f in cell for v in f}))
        faces = orientation(cell, points)
        if solver != 'polydim':
            local_faces = [np.searchsorted(ids, face) for face in faces]
            if solver == 'p1' and (len(ids) != 4 or len(faces) != 4):
                raise ValueError('P1 requiere una malla tetraédrica')
            if solver == 'p1':
                stiffness, gradient, center, tets, volumes = p1_element(points[ids])
            else:
                stiffness, gradient, center, tets, volumes = local_system(points[ids], local_faces)
            intercept = np.full(len(ids), 1/len(ids))
        else:
            tets = np.array([[center, points[f[0]], points[f[j]], points[f[j+1]]]
                             for f in faces for j in range(1, len(f)-1)])
            volumes = np.linalg.det(tets[:, 1:]-tets[:, :1])/6
            if abs(volumes.sum()-volume) > 1e-8*volumes.sum():
                raise ValueError(f'Volumen PolyDiM incompatible con la frontera en celda {i}')
        if tetrahedra is not None:
            tets = points[tetrahedra[i]]
            volumes = np.abs(np.linalg.det(tets[:, 1:]-tets[:, :1]))/6
        if not np.isfinite(stiffness).all() or not np.isfinite(gradient).all():
            raise ValueError(f'Matriz local no finita en celda {i}')
        yield ids, stiffness, gradient, center, intercept, tets, volumes


def solve_system(matrix, load, exact):
    iterations = 0

    def count(_):
        nonlocal iterations
        iterations += 1

    if not len(load):
        return np.empty(0), iterations
    preconditioner = sparse.diags(1/matrix.diagonal())
    values, info = cg(matrix, load, M=preconditioner,
                      rtol=5e-16 if exact is linear_solution else 1e-13, atol=0,
                      maxiter=max(1000, len(load)), callback=count)
    if info:
        raise RuntimeError(f'PCG no convergió ({info})')
    return values, iterations


def peak_rss_kib():
    status = Path('/proc/self/status')
    if status.is_file():
        for line in status.read_text().splitlines():
            if line.startswith('VmHWM:'):
                return int(line.split()[1])
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


def solve(points, cells, exact=solution, estimate=True, solver='builtin',
          tetrahedra=None, patch=False, marked_cells=None):
    if solver not in ('builtin', 'polydim', 'p1'):
        raise ValueError(f'Solver desconocido: {solver}')
    started = perf_counter()
    rhs = np.zeros(len(points))
    size = sum(len({v for f in cell for v in f})**2 for cell in cells)
    row, col = np.empty(size, dtype=np.int32), np.empty(size, dtype=np.int32)
    values = np.empty(size)
    elements = []
    offset = 0
    face_counts = Counter(tuple(sorted(face)) for cell in cells for face in cell)
    for ids, stiffness, gradient, center, intercept, tets, volumes in element_data(
            points, cells, solver, tetrahedra):
        if exact is not linear_solution:
            q, w = quadrature(tets, volumes)
            force = w*exact(q)[2]
            if solver == 'p1':
                rhs[ids] += force @ (intercept + (q-center) @ gradient)
            else:
                rhs[ids] += force.sum()/len(ids)
        end = offset + stiffness.size
        row[offset:end] = np.repeat(ids, len(ids))
        col[offset:end] = np.tile(ids, len(ids))
        values[offset:end] = stiffness.ravel()
        offset = end
        elements.append((ids, gradient, center, intercept, tets, volumes))
    matrix = sparse.coo_matrix((values, (row, col)), shape=(len(points),)*2).tocsr()
    active = np.flatnonzero(matrix.diagonal())
    del row, col, values
    boundary = np.unique([v for f, n in face_counts.items() if n == 1 for v in f]).astype(int)
    free = np.setdiff1d(active, boundary)
    reduced = matrix[free][:, free]
    coupling = matrix[free][:, boundary]
    del matrix
    assembled = perf_counter()
    exacts = [exact, linear_solution] if patch else [exact]
    results, solutions = [], []
    for function in exacts:
        started_solve = perf_counter()
        uh = np.zeros(len(points))
        uh[boundary] = function(points[boundary])[0]
        load = (0 if function is linear_solution else rhs[free]) - coupling @ uh[boundary]
        uh[free], iterations = solve_system(reduced, load, function)
        solutions.append(uh)
        results.append(dict(gdl=len(free), nnz=reduced.nnz, iteraciones_pcg=iterations,
                            solucion_s=perf_counter()-started_solve))
    started_postprocess = perf_counter()
    accum = np.zeros((len(results), 7))
    marked = np.zeros((len(results), 4))
    for cell_index, (ids, gradient, center, intercept, tets, volumes) in enumerate(elements):
        q, w = quadrature(tets, volumes)
        for i, (function, uh) in enumerate(zip(exacts, solutions)):
            u, grad, _ = function(q)
            cell_value = intercept @ uh[ids]
            projected_gradient = gradient @ uh[ids]
            projected = cell_value + (q-center) @ projected_gradient
            norms = [w @ ((u-projected)**2), w @ (u*u),
                     w @ np.sum((grad-projected_gradient)**2, axis=1),
                     w @ np.sum(grad*grad, axis=1)]
            accum[i, :4] += norms
            if marked_cells is not None and marked_cells[cell_index]:
                marked[i] += norms
            vertex_values = function(points[ids])[0]
            vertex_projection = cell_value+(points[ids]-center)@projected_gradient
            accum[i, 4:] = np.maximum(accum[i, 4:], [np.max(np.abs(vertex_values-vertex_projection)),
                                                     np.max(np.abs(vertex_values)),
                                                     np.max(np.abs(vertex_values-uh[ids]))])
    started_conditioning = perf_counter()
    kappa = condition_number(reduced) if estimate else None
    kappa_method = None
    if kappa is not None:
        if len(free) == 1:
            kappa_method = 'exacta_1_gdl'
        else:
            kappa_method = 'lanczos_shift_invert' if len(free) <= 5000 else 'lanczos'
    ended = perf_counter()
    for report, (err_l2, norm_l2, err_h1, norm_h1, linf, scale, nodal) in zip(results, accum):
        report.update(l2=np.sqrt(err_l2/norm_l2), h1=np.sqrt(err_h1/norm_h1), linf=linf/scale,
                      error_nodal_max=nodal, ensamblaje_s=assembled-started, kappa=kappa,
                      kappa_metodo=kappa_method,
                      posproceso_s=started_conditioning-started_postprocess,
                      kappa_s=ended-started_conditioning if estimate else None,
                      total_s=ended-started,
                      rss_kib=peak_rss_kib())
    if marked_cells is not None:
        for report, (l2, norm_l2, h1, norm_h1) in zip(results, marked):
            report.update(celdas_sliver=int(np.count_nonzero(marked_cells)),
                          sliver_l2=float(np.sqrt(l2/norm_l2)) if norm_l2 > 0 else None,
                          sliver_h1=float(np.sqrt(h1/norm_h1)) if norm_h1 > 0 else None)
    if patch:
        results[0]['parche'] = results[1]
    return results[0]


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('node')
    parser.add_argument('ele')
    parser.add_argument('--solver', choices=['polydim', 'builtin', 'p1'], default='builtin')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--parche', action='store_true')
    mode.add_argument('--con-parche', action='store_true')
    parser.add_argument('--sin-kappa', action='store_true')
    args = parser.parse_args()
    print(json.dumps(solve(*read_regn(args.node, args.ele),
                           exact=linear_solution if args.parche else solution,
                           estimate=not args.sin_kappa, solver=args.solver,
                           patch=args.con_parche), indent=2, allow_nan=False))
