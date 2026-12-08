from collections import Counter
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from face_alg4 import middle_face, partition, repair, traverse
from polylla_alvarez import FaceFan
from run_baseline import adapter


class FaceAlg4Test(unittest.TestCase):
    def ring(self, directory):
        node, ele = Path(directory)/'ring.node', Path(directory)/'ring.ele'
        node.write_text('6 3 0 0\n0 0 0 -1\n1 0 0 1\n2 1 0 0\n3 0 -1 0\n4 -1 0 0\n5 0 1 0\n')
        # El orden de IDs induce un abanico cuya mediana cambia al ordenar.
        ele.write_text('4 4 0\n0 0 1 2 5\n1 0 1 4 3\n2 0 1 5 4\n3 0 1 3 2\n')
        return adapter(node, ele)

    def test_cyclic_cut_and_subseeds(self):
        with TemporaryDirectory() as directory:
            mesh = self.ring(directory)
        fan = mesh.edge_list[0].faces
        barrier = fan[-1]
        middle = middle_face(fan, barrier)
        self.assertEqual(middle, fan[1])
        frontier = [face.is_boundary or face.i == barrier for face in mesh.face_list]
        region, boundary = traverse(mesh, 0, frontier, set(range(4)))
        stats = Counter()
        cells = list(repair(mesh, region, boundary, frontier, stats))
        self.assertTrue(frontier[middle])
        self.assertEqual(stats['caras_cortadas'], 1)
        self.assertCountEqual([len(c) for c in cells], [2, 2])
        self.assertCountEqual([t for c in cells for t in c], range(4))
        face = mesh.face_list[middle]
        self.assertEqual({cells[0][0], cells[1][0]}, {face.n1, face.n2})

    def test_no_tips_preserves_tets(self):
        with TemporaryDirectory() as directory:
            mesh = self.ring(directory)
        edge = mesh.edge_list[0]
        edge.is_boundary = True
        barrier = edge.faces[-1]
        frontier = [face.is_boundary or face.i == barrier for face in mesh.face_list]
        region, boundary = traverse(mesh, 0, frontier, set(range(4)))
        stats = Counter()
        self.assertEqual(list(repair(mesh, region, boundary, frontier, stats)), [region])
        self.assertEqual(stats['barreras_omitidas'], 1)

    def test_geometric_labeling_covers_tied_faces(self):
        with TemporaryDirectory() as directory:
            mesh = self.ring(directory)
        for criterion in ('area', 'incircle'):
            with self.subTest(criterion=criterion):
                cells = list(partition(mesh, criterion, Counter()))
                self.assertCountEqual([t for c in cells for t in c], range(4))

    def test_upstream_id_sort_changes_middle(self):
        stats = Counter()
        fan = FaceFan([0, 2, 3, 1], stats)
        barrierFace = 0  # Nombre de variable en repairPhase del fork.
        fan.sort()
        self.assertEqual(fan, [0, 1, 2, 3])
        self.assertEqual(stats['sort_cambia_cara_media'], 1)
