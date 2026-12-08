"""Adaptador de malla y auditoría de oráculos Polylla. Ejecutar con Python -I."""
import argparse
from collections import Counter
from contextlib import redirect_stdout
import hashlib
import json
from pathlib import Path
import sys
from types import ModuleType

if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np

from evaluate import load_mesh
from face_alg4 import partition, middle_face
from run_baseline import adapter, reference_partition
from validate_vem_mesh import audit

COMMIT = 'c1158b1345584dde909834d9cd298aeb3f2c181d'
SOURCES = {
    'PolyllaFace.py': '7bdc20d3b75bbecd1f966bb236910b9a0ef56e1f2b130a5e217f00754abd99d7',
    'PolyllaEdge.py': 'afc595ee0ec036a96a6f6c2f258cb8d0f8b979a9de25e492ef70e87dab69cca8',
    'mesh.py': '21f5ca7186f462043cc40b141835ad01f70b0fca5e9902cb9f53bbe58d7d5485',
    'newMesh.py': 'cc076413da1f70178f489679e4e1c4b20d937229a3595db668460f0bb5f14e9d',
    'utils.py': 'a054be42844565704876d3bd438309536bc0c58b88a7e15ef44fcef3090a3bb9',
}
FACE_FLAGS = dict(area='a', incircle='r', circumcircle='R', tra='tra', are1='are1', are2='are2')
ALVAREZ = (*('face-alvarez-'+name+'-repair' for name in FACE_FLAGS), 'edge-alvarez-longest')
ALG4 = ('face-alg4-area', 'face-alg4-incircle')
SERGIO = ('face-area-repair', 'face-incircle-repair', 'face-incircle-legacy-repair', 'edge')
ORACLES = (*ALVAREZ, *ALG4, *SERGIO)


def copy_sources(reference, target):
    target.mkdir(parents=True, exist_ok=True)
    for name, checksum in SOURCES.items():
        data = (reference/name).read_bytes()
        if hashlib.sha256(data).hexdigest() != checksum:
            raise ValueError(f'Fuente Álvarez fuera del pin: {name}')
        (target/name).write_bytes(data)


class FaceFan(list):
    """Registra la decisión de reparación y conserva el sort nativo."""
    def __init__(self, values, stats):
        super().__init__(values)
        self.original = tuple(values)
        self.stats = stats

    def sort(self):
        # El llamador calcula la barrera antes de ordenar y la usa después.
        barrier = sys._getframe(1).f_locals['barrierFace']
        super().sort()
        self.stats['ordenamientos'] += 1
        self.stats['orden_cambiado'] += tuple(self) != self.original
        k = len(self)
        if k > 1:
            idx = self.index(barrier)
            n = k - 1
            advance = n//2 - (n % 2 == 0)
            picked = self[(idx + 1 + advance) % n]
            self.stats['sort_cambia_cara_media'] += picked != sorted_original_choice(
                self.original, barrier)
            self.stats['distinto_de_alg4'] += picked != middle_face(self.original, barrier)


def sorted_original_choice(fan, barrier):
    """Control pareado: conserva el módulo y avance del fork con el orden físico."""
    n = len(fan) - 1
    advance = n//2 - (n % 2 == 0)
    return fan[(fan.index(barrier) + 1 + advance) % n]


def alvarez(mesh, variant, reference, cache, stats):
    if not sys.flags.isolated:
        raise RuntimeError('Ejecute el oráculo de Álvarez con Python -I')
    copy_sources(reference, cache)
    sys.path.insert(0, str(cache.resolve()))
    try:
        if variant.startswith('edge-'):
            from PolyllaEdge import PolyllaEdge
            return PolyllaEdge(mesh)
        # Imports de visualización y retetraedrización sin uso en el constructor.
        sys.modules['matplotlib'] = ModuleType('matplotlib')
        sys.modules['matplotlib.pyplot'] = ModuleType('matplotlib.pyplot')
        sys.modules['matplotlib'].pyplot = sys.modules['matplotlib.pyplot']
        sys.modules['tetgen'] = ModuleType('tetgen')
        from PolyllaFace import PolyllaFace
        # Distancia al cuadrado, como FaceTetrahedronMesh.save_edges.
        for e in mesh.edge_list:
            a, b = (mesh.node_list[i] for i in (e.v1, e.v2))
            e.length = (a.x-b.x)**2 + (a.y-b.y)**2 + (a.z-b.z)**2
            e.faces = FaceFan(e.faces, stats)
        return PolyllaFace(mesh, FACE_FLAGS[variant.removeprefix('face-alvarez-').removesuffix('-repair')])
    finally:
        sys.path.pop(0)


def report(node, ele, variant, out, reference, cache):
    points, tets, _ = load_mesh(node, ele)
    stats = Counter()
    result = dict(variante=variant, tetraedros=len(tets), malla_valida=False, diagnostico=stats)
    barrier_cells = 0
    with redirect_stdout(sys.stderr):
        try:
            sys.setrecursionlimit(100000)
            if variant in ALG4:
                regions = list(partition(adapter(node, ele), variant.rsplit('-', 1)[1], stats))
            else:
                if variant in ALVAREZ:
                    algorithm = alvarez(adapter(node, ele, alvarez_order=True),
                                        variant, reference, cache, stats)
                    result.update(commit=COMMIT, source_sha256=SOURCES)
                else:
                    algorithm, hashes = reference_partition(node, ele, variant, reference, cache)
                    result['source_sha256'] = hashes
                regions = [cell.tetras for cell in algorithm.polyhedral_mesh]
                if variant.startswith('face-'):
                    barrier_cells = sum(len(set(cell.faces)) != len(cell.faces)
                                        for cell in algorithm.polyhedral_mesh)
                    stats['detecciones_con_barreras'] = algorithm.polyhedra_with_barriers if hasattr(
                        algorithm, 'polyhedra_with_barriers') else None
        except (SystemExit, ArithmeticError, RuntimeError, ValueError, IndexError) as exc:
            return dict(result, estado='error_oraculo', causa=f'{type(exc).__name__}: {exc}')
    owner = np.full(len(tets), -1, dtype=np.int64)
    counts = np.zeros(len(tets), dtype=np.int64)
    invalid = 0
    for pi, region in enumerate(regions):
        if any(ti < 0 or ti >= len(tets) for ti in region):
            invalid += sum(ti < 0 or ti >= len(tets) for ti in region)
        for ti in region:
            if 0 <= ti < len(tets):
                owner[ti] = pi
                counts[ti] += 1
    missing = int(np.count_nonzero(counts == 0))
    duplicated = int(np.count_nonzero(counts > 1))
    result.update(sin_cobertura=missing, duplicados=duplicated, indices_invalidos=invalid,
                  celdas_con_barreras=barrier_cells)
    if missing or duplicated or invalid:
        return dict(result, estado='excluido_cobertura')
    _, gate = audit(points, tets, owner)
    result.update(gate)
    if barrier_cells:
        result['malla_valida'] = False
        result['causas']['barrera_face_emitida'] = barrier_cells
    # La numeración final sigue la primera aparición de cada celda.
    mapping = {}
    np.savetxt(out, [mapping.setdefault(int(pi), len(mapping)) for pi in owner], fmt='%d')
    return dict(result, estado='particionado' if result['malla_valida'] else 'excluido_v0')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('node', 'ele', 'out', 'reference', 'cache'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--variant', choices=ORACLES, required=True)
    args = parser.parse_args()
    print(json.dumps(report(args.node, args.ele, args.variant, args.out, args.reference, args.cache),
                     allow_nan=False))
