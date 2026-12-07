"""Espacio local conforme PCC de PolyDiM para Poisson de orden uno."""
from collections import Counter
from itertools import combinations

import numpy as np


def fill_mesh(gedim, points, cells, mesh):
    edges, faces = {}, {}
    face_vertices, face_edges = [], []
    cell_vertices, cell_edges, cell_faces = [], [], []
    for cell in cells:
        region_faces = []
        region_edges = set()
        for face in cell:
            key = tuple(sorted(face))
            if key not in faces:
                faces[key] = len(faces)
                face_vertices.append(face)
                face_edges.append([edges.setdefault(tuple(sorted((u, v))), len(edges))
                                   for u, v in zip(face, face[1:]+face[:1])])
            face_id = faces[key]
            region_faces.append(face_id)
            region_edges.update(face_edges[face_id])
        cell_vertices.append(sorted({v for face in cell for v in face}))
        cell_edges.append(sorted(region_edges))
        cell_faces.append(region_faces)
    gedim.MeshUtilities.fill_mesh3_d(points.T, list(edges), face_vertices, face_edges,
                                     cell_vertices, cell_edges, cell_faces, mesh)


def polydim_elements(points, cells, tetrahedra=None, block_size=512):
    from pypolydim import gedim, polydim

    pcc = polydim.pde_tools.local_space_pcc_3_d
    projection = polydim.vem.pcc.ProjectionTypes.pi_nabla
    reference = pcc.create_reference_element(pcc.MethodTypes.vem_pcc, 1)
    config = gedim.GeometryUtilitiesConfig()
    tolerance = (1e-12, 1e-14, 1e-16)
    config.tolerance1_d, config.tolerance2_d, config.tolerance3_d = tolerance
    geometry = gedim.GeometryUtilities(config)
    for start in range(0, len(cells), block_size):
        block = cells[start:start+block_size]
        global_ids = np.array(sorted({v for cell in block for face in cell for v in face}))
        mapping = {v: i for i, v in enumerate(global_ids)}
        faces = [[[mapping[v] for v in face] for face in cell] for cell in block]
        storage = gedim.MeshMatrices()
        mesh = gedim.MeshMatricesDAO(storage)
        fill_mesh(gedim, points[global_ids], faces, mesh)
        if tetrahedra is None:
            data = polydim.pde_tools.mesh.pde_mesh_utilities.compute_mesh_3_d_geometry_data(geometry, mesh)
        else:
            gedim.MeshUtilities.compute_cell2_d_cell3_d_neighbours(mesh)
            subs = []
            face_triangles = {}
            for cell, group in zip(block, tetrahedra[start:start+len(block)]):
                subs.append([points[tet].T for tet in group])
                if all(len(face) == 3 for face in cell):
                    continue
                counts = Counter(tuple(sorted(tri)) for tet in group for tri in combinations(tet, 3))
                boundary = [set(tri) for tri, count in counts.items() if count == 1]
                for face in cell:
                    if len(face) > 3:
                        face_triangles[tuple(sorted(face))] = [sorted(tri) for tri in boundary if tri <= set(face)]
            triangles = []
            for i in range(mesh.cell2_d_total_number()):
                face = global_ids[mesh.cell2_d_vertices(i)]
                facets = [face] if len(face) == 3 else face_triangles[tuple(sorted(face))]
                triangles.append([points[tri].T for tri in facets])
            try:
                data = gedim.MeshUtilities.fill_mesh3_d_geometric_data(geometry, mesh, subs, triangles)
            except RuntimeError as exc:
                exc.add_note(f'Bloque que comienza en la celda {start}')
                raise
        for i in range(len(block)):
            ids = global_ids[mesh.cell3_d_vertices(i)]
            local = pcc.create_local_space(*tolerance, data, i, reference)
            vem = local.vem_local_space_data
            derivatives = pcc.basis_functions_derivative_values(reference, local, projection)
            gradient = np.stack([d[0] for d in derivatives])
            center = points[ids].mean(axis=0)
            projected = vem.dmatrix @ vem.pi_nabla
            intercept = projected.mean(axis=0)
            volume = vem.measure
            stiffness = volume*(gradient.T @ gradient)
            stiffness += np.cbrt(volume)*pcc.stabilization_matrix(reference, local, projection)
            yield ids, stiffness, gradient, center, intercept, volume
