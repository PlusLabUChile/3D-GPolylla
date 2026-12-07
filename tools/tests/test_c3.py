import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analyze_c2_c3 import bootstrap, cost_rows, holm, pareto, correlations
from dt_critico import critical_step
from face_diagnosis import canonical
from ftetwild_inputs import read_medit, select_models
from run_c3 import task
from v3_inputs import minimum_dihedral
from validate_vem_mesh import audit, audit_convex_cells
from voro_baseline import parse_cells
from vorocrust_baseline import read_cells

CORNERS = np.array([[0., 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
FACES = [(1, 2, 3), (0, 3, 2), (0, 1, 3), (0, 2, 1)]


class C3Test(unittest.TestCase):
    def test_face_partition_independent_of_labels(self):
        self.assertEqual(canonical([4, 7, 4]), canonical([0, 3, 0]))
        self.assertNotEqual(canonical([4, 7, 4]), canonical([0, 3, 3]))

    def test_regular_and_flat_dihedrals(self):
        regular = np.array([[0, 0, 0], [1, 0, 0], [.5, np.sqrt(3)/2, 0],
                            [.5, np.sqrt(3)/6, np.sqrt(2/3)]])
        self.assertAlmostEqual(minimum_dihedral(regular, [[0, 1, 2, 3]])[0],
                               np.degrees(np.arccos(1/3)))
        flat = np.vstack((CORNERS[:3], [.4, .4, .001]))
        self.assertLess(minimum_dihedral(flat, [[0, 1, 2, 3]])[0], 5)

    def test_wave_bound_for_single_free_vertex(self):
        points = np.vstack((CORNERS, [.1, .2, .3]))
        tets = np.array([(*face, 4) for face in FACES])
        cells, gate = audit(points, tets, np.arange(4))
        self.assertTrue(gate['malla_valida'])
        result = critical_step(points, cells, verify=True)
        self.assertGreater(result['lambda_max_global'], 0)
        self.assertLessEqual(result['dt_conservador'], result['dt_global'])

    def test_wave_bound_eigsh(self):
        points = np.vstack((CORNERS, [.1, .2, .3], [.275, .3, .325]))
        faces = [(1, 2, 3), (4, 3, 2), (4, 1, 3), (4, 2, 1)]
        tets = np.array([(*face, 4) for face in FACES[1:]] + [(*face, 5) for face in faces])
        cells, gate = audit(points, tets, np.arange(len(tets)))
        self.assertTrue(gate['malla_valida'])
        result = critical_step(points, cells, verify=True)
        self.assertGreater(result['lambda_max_global'], 0)
        self.assertLessEqual(result['dt_conservador'], result['dt_global'])

    def test_voro_parser_merges_conforming_face(self):
        first = '0 0 0 1 0 0 0 1 0 0 0 1'
        second = '0 0 0 1 0 0 0 1 0 0 0 -1'
        data = ' | 3 1 2 3 3 0 3 2 3 0 1 3 3 0 2 1'
        points, cells = parse_cells([first+data, second+data])
        self.assertEqual(len(points), 5)
        self.assertTrue(audit_convex_cells(points, cells)['malla_valida'])
        with self.assertRaises(ValueError):
            audit_convex_cells(points, [cells[0][:-1], cells[1]])

    def test_crust_reads_interior_incidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'mesh.cells'
            coords = '\n'.join(' '.join(map(str, p)) for p in CORNERS)
            faces = '\n'.join('3 '+' '.join(map(str, face))+' 43 0' for face in FACES)
            path.write_text(f'4 4\n{coords}\n{faces}\n')
            points, cells = read_cells(path)
        self.assertTrue(audit_convex_cells(points, cells)['malla_valida'])

    def test_medit_and_stratified_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'tet.mesh'
            path.write_text('MeshVersionFormatted 1\nDimension 3\nVertices\n4\n'
                            '0 0 0 0\n1 0 0 0\n0 1 0 0\n0 0 1 0\nTetrahedra\n1\n1 2 3 4 0\nEnd\n')
            points, tets = read_medit(path)
            np.testing.assert_array_equal(points, CORNERS)
            np.testing.assert_array_equal(tets, [[0, 1, 2, 3]])
            models = [dict(id=str(i), status='accepted', vertices=i) for i in range(58)]
            path.write_text(json.dumps(dict(selected=models[::-1])))
            self.assertEqual(select_models(path), select_models(path))
            self.assertEqual(len({m['id'] for m in select_models(path)}), 20)

    def test_analysis(self):
        self.assertEqual(holm([.02, .01, .7]), [.04, .03, .7])
        self.assertEqual(bootstrap([2., 2., 2.]), [2., 2.])
        rows = [{'x': 1, 'y': 2}, {'x': 2, 'y': 2}, {'x': 3, 'y': 1}]
        self.assertEqual(pareto(rows, 'x', 'y'), [rows[0], rows[2]])
        runs = [dict(estado='resuelto', mallado_s=2, aglomeracion_s=1,
                     ensamblaje_s=1, solucion_s=s, rss_kib=800) for s in (1, 3, 4)]
        self.assertEqual(list(cost_rows(runs))[0]['tiempo_total_s'], 7)

    def test_spearman_uses_independent_mesh_records(self):
        rows = [dict(solver='polydim', familia='random', rho_merged=i, l2=4-i) for i in range(4)]
        found = list(correlations(rows))
        self.assertTrue(found)
        self.assertAlmostEqual(found[0]['rho'], -1)

    def test_driver_extracts_control(self):
        from zipfile import ZipFile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with ZipFile(root/'tet-anisotropic.zip', 'w') as source:
                for suffix in ('node', 'ele'):
                    source.writestr(f'tet-anisotropic/0.{suffix}', suffix)
            spec = dict(tipo='sorgente', carpeta=str(root/'data'), c1=str(root), nivel=0)
            task(spec, root)
            self.assertEqual((root/'data/input.ele').read_text(), 'ele')
