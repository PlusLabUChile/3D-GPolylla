import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix, diags

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cond_estimate import condition_number, condition_report
from export_regn_face import merge_faces, write_regn
from validate_vem_mesh import audit
from vem_polydim import fill_mesh
from vem_solve import linear_solution, read_regn, solution, solve


class VemTest(unittest.TestCase):
    def check_pyramid_patch(self, solver, physical_subdivision=False):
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
                           exact=linear_solution, solver=solver,
                           tetrahedra=tets.reshape(6, 2, 4) if physical_subdivision else None)
        self.assertEqual(result['gdl'], 1)
        self.assertLess(result['error_nodal_max'], 16*np.finfo(float).eps)
        self.assertLess(result['h1'], 16*np.finfo(float).eps)

    def test_patch_with_free_vertex_and_polygonal_faces(self):
        self.check_pyramid_patch('builtin')

    @unittest.skipUnless(importlib.util.find_spec('pypolydim'), 'PolyDiM no instalado')
    def test_polydim_patch_with_polygonal_faces(self):
        self.check_pyramid_patch('polydim')
        self.check_pyramid_patch('polydim', physical_subdivision=True)

    @unittest.skipUnless(importlib.util.find_spec('pypolydim'), 'PolyDiM no instalado')
    def test_polydim_preserves_distinct_faces(self):
        from pypolydim import gedim

        points = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.],
                           [0., 0., -1.]])
        cells, _ = audit(points, np.array([[0, 1, 2, 3], [0, 1, 2, 4]]), np.arange(2))
        storage = gedim.MeshMatrices()
        mesh = gedim.MeshMatricesDAO(storage)
        fill_mesh(gedim, points, [list(map(list, cell)) for cell in cells], mesh)
        self.assertEqual(mesh.cell2_d_total_number(), 7)
        for i, cell in enumerate(cells):
            expected = {tuple(sorted(face)) for face in cell}
            actual = {tuple(sorted(mesh.cell2_d_vertices(face))) for face in mesh.cell3_d_faces(i)}
            self.assertEqual(actual, expected)

    def test_p1_patch(self):
        points = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.],
                           [0., 0., 1.], [.2, .2, .2]])
        tets = np.array([[1, 2, 3, 4], [0, 2, 3, 4], [0, 1, 3, 4], [0, 1, 2, 4]])
        cells, _ = audit(points, tets, np.arange(len(tets)))
        report = solve(points, cells, exact=linear_solution, solver='p1')
        self.assertEqual(report['gdl'], 1)
        self.assertLess(report['error_nodal_max'], 16*np.finfo(float).eps)

    def test_disconnected_cell(self):
        points = np.array([[0,0,0], [1,0,0], [0,1,0], [0,0,1]], dtype=float)
        points = np.vstack((points, points+2))
        _, report = audit(points, np.arange(8).reshape(2, 4), np.array([0, 0]))
        self.assertFalse(report['malla_valida'])
        self.assertEqual(report['causas']['tetraedros_desconectados'], 1)
        self.assertEqual(report['causas']['frontera_desconectada'], 1)

    def test_condition_number(self):
        self.assertAlmostEqual(condition_number(diags([2., 3., 12.])), 6.)

    def test_condition_number_against_dense_spectrum(self):
        rng = np.random.default_rng(42)
        for spectrum in ([.2, .4, 1., 4.], np.geomspace(1e-7, 1., 32)):
            basis, _ = np.linalg.qr(rng.normal(size=(len(spectrum), len(spectrum))))
            matrix = (basis * spectrum) @ basis.T
            eigenvalues = np.linalg.eigvalsh(matrix)
            expected = eigenvalues[-1] / eigenvalues[0]
            report = condition_report(csr_matrix(matrix))
            self.assertEqual(report['kappa_precision'], 'exacta_a_tolerancia')
            self.assertLess(abs(report['kappa'] / expected - 1), report['kappa_tol'])

    def test_manufactured_laplacian(self):
        p = np.array([[0.19, 0.23, 0.31], [0.5, 0.7, 0.9]])
        step = 1e-5
        laplacian = sum((solution(p+shift)[1][:, i] - solution(p-shift)[1][:, i])/(2*step)
                        for i, shift in enumerate(np.eye(3)*step))
        np.testing.assert_allclose(solution(p)[2], -laplacian, rtol=1e-7, atol=1e-7)
