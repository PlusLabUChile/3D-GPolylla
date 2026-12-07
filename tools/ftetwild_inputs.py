"""Selecciona modelos C1 y convierte la salida ASCII Medit de fTetWild."""
import json
from pathlib import Path
import random
import subprocess
from time import perf_counter

import numpy as np

from evaluate import rows


def select_models(manifest, count=20, seed=20261207):
    models = [m for m in json.loads(manifest.read_text())['selected'] if m['status'] == 'accepted']
    models.sort(key=lambda m: (m['vertices'], int(m['id'])))
    if len(models) < count:
        raise ValueError('Modelos aceptados insuficientes')
    rng = random.Random(seed)
    return [rng.choice(models[i*len(models)//count:(i+1)*len(models)//count])
            for i in range(count)]


def read_medit(path):
    records = iter(rows(path))
    data = {}
    for line in records:
        section = line[0]
        if section not in ('Vertices', 'Tetrahedra'):
            continue
        count = int(line[1] if len(line) > 1 else next(records)[0])
        data[section] = [next(records) for _ in range(count)]
    points = np.array([list(map(float, r[:3])) for r in data['Vertices']])
    tetrahedra = np.array([list(map(int, r[:4])) for r in data['Tetrahedra']])-1
    if not len(tetrahedra) or tetrahedra.min() < 0 or tetrahedra.max() >= len(points):
        raise ValueError('Tetraedros Medit inválidos')
    used, index = np.unique(tetrahedra, return_inverse=True)
    return points[used], index.reshape(-1, 4)


def generate(exe, surface, length, prefix):
    raw = Path(str(prefix)+'.mesh')
    started = perf_counter()
    with prefix.with_suffix('.log').open('w') as log:
        subprocess.run([exe, '-i', surface, '-o', raw, '-l', str(length),
                        '--no-binary', '--max-threads', '1'], check=True, stdout=log,
                       stderr=subprocess.STDOUT, timeout=3600)
    elapsed = perf_counter()-started
    points, tets = read_medit(raw)
    for extension, array, header in (('node', points, f'{len(points)} 3 0 0'),
                                      ('ele', tets, f'{len(tets)} 4 0')):
        with prefix.with_suffix('.'+extension).open('w') as out:
            out.write(header+'\n')
            for i, row in enumerate(array):
                out.write(f'{i} '+' '.join(map(str, row))+'\n')
    return dict(vertices=len(points), tetraedros=len(tets), mallado_s=elapsed)
