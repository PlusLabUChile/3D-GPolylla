import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy.sparse import diags

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cond_estimate import condition_number
from export_regn_face import merge_faces, write_regn
from validate_vem_mesh import audit
from vem_solve import linear_solution, read_regn, solution, solve


class VemTest(unittest.TestCase):
    def test_patch_with_free_vertex_and_polygonal_faces(self):
        points = np.array([[x, y, z] for z in (0., 1.) for y in (0., 1.) for x in (0., 1.)]
                          + [[0.5, 0.5, 0.5]])
        sides = [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4),
                 (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)]
        tets = np.array([tet for a, b, c, d in sides for tet in ((a,b,c,8), (a,c,d,8))])
        cells, report = audit(points, tets, np.repeat(np.arange(6), 2))
        self.assertTrue(report['malla_valida'], report)
        cells = merge_faces(points, cells)
        self.assertEqual(sum(len(face) == 4 for cell in cells for face in cell), 6)
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory)/'cube'
            write_regn(prefix, points, cells)
            result = solve(*read_regn(prefix.with_suffix('.node'), prefix.with_suffix('.ele')),
                           exact=linear_solution)
        self.assertEqual(result['gdl'], 1)
        self.assertLess(result['error_nodal_max'], 16*np.finfo(float).eps)
        self.assertLess(result['h1'], 16*np.finfo(float).eps)

    def test_disconnected_cell(self):
        points = np.array([[0,0,0], [1,0,0], [0,1,0], [0,0,1]], dtype=float)
        points = np.vstack((points, points+2))
        _, report = audit(points, np.arange(8).reshape(2, 4), np.array([0, 0]))
        self.assertFalse(report['malla_valida'])
        self.assertEqual(report['causas']['tetraedros_desconectados'], 1)
        self.assertEqual(report['causas']['frontera_desconectada'], 1)

    def test_condition_number(self):
        self.assertAlmostEqual(condition_number(diags([2., 3., 12.])), 6.)

    def test_manufactured_laplacian(self):
        p = np.array([[0.19, 0.23, 0.31], [0.5, 0.7, 0.9]])
        step = 1e-5
        laplacian = sum((solution(p+shift)[1][:, i] - solution(p-shift)[1][:, i])/(2*step)
                        for i, shift in enumerate(np.eye(3)*step))
        np.testing.assert_allclose(solution(p)[2], -laplacian, rtol=1e-7, atol=1e-7)
