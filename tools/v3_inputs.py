"""Identifica slivers por el menor ángulo diedro interior."""
from itertools import combinations

import numpy as np

from validate_vem_mesh import FACE_CORNERS


def minimum_dihedral(points, tetrahedra):
    p = points[tetrahedra]
    faces = p[:, FACE_CORNERS]
    normal = np.cross(faces[:, :, 1]-faces[:, :, 0], faces[:, :, 2]-faces[:, :, 0])
    lengths = np.linalg.norm(normal, axis=2)
    if np.any(lengths <= 0):
        raise ValueError('Cara tetraédrica degenerada')
    normal /= lengths[:, :, None]
    i, j = np.array(tuple(combinations(range(4), 2))).T
    dots = np.einsum('tij,tij->ti', normal[:, i], normal[:, j])
    return np.degrees(np.arccos(-np.clip(dots, -1, 1))).min(axis=1)
