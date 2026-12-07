#!/usr/bin/env python3
"""Ejecuta V0 sobre las salidas sintéticas de C1 con un checkpoint por entrada."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import multiprocessing
from pathlib import Path
import sys

import numpy as np

if __package__ is None and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from evaluate import load_mesh
from validate_vem_mesh import audit, topology


def check_mesh(job):
    root, output, name, tasks = job
    checkpoint = output/f'{name}.json'
    if checkpoint.exists():
        return
    mesh = tasks[0]['mesh']
    node = root/'meshes'/name/Path(mesh['node']).name
    ele = root/'meshes'/name/Path(mesh['ele']).name
    points, tets, _ = load_mesh(node, ele)
    mesh_topology = topology(points, tets)
    reports = []
    for task in tasks:
        variant = task['variant']
        folder = root/'runs'/name/variant
        report = dict(malla=name, familia=mesh['family'], variante=variant)
        if task['status'] == 'failed':
            trace = folder/Path(task['cause'].rsplit(' ', 1)[-1]).name
            detail = trace.read_text().strip() if trace.is_file() else task['cause']
            low = detail.lower()
            if 'uncovered' in low or 'incomplete' in low or 'length mismatch' in low:
                cause = 'cobertura_incompleta_c1'
            elif 'disconnect' in low:
                cause = 'celda_desconectada_c1'
            else:
                cause = 'otro_fallo_c1'
            report.update(celdas=0, celdas_validas=0, malla_valida=False, causas={cause: 1},
                          traza=str(trace), detalle=detail)
        else:
            path = folder/'quality_0.membership'
            digest = sha256(path.read_bytes()).hexdigest()
            if digest != task['membership_sha256']:
                raise ValueError(f'Hash de pertenencia inconsistente en {path}')
            membership = np.loadtxt(path, dtype=int, ndmin=1)
            rule = {'face-area': 'area', 'face-incircle': 'incircle'}.get(variant)
            _, checked = audit(points, tets, membership, mesh_topology, rule)
            report.update(checked, sha256_pertenencia=digest)
        reports.append(report)
    pending = checkpoint.with_suffix('.tmp')
    pending.write_text(json.dumps(reports, ensure_ascii=False, indent=2)+'\n')
    pending.replace(checkpoint)


def summarize(reports):
    groups = defaultdict(list)
    for report in reports:
        groups[report['variante']].append(report)
    summary = []
    for variant, group in sorted(groups.items()):
        cells = sum(r['celdas'] for r in group)
        good_cells = sum(r['celdas_validas'] for r in group)
        meshes = len(group)
        good_meshes = sum(r['malla_valida'] for r in group)
        causes = Counter()
        for report in group:
            causes.update(report['causas'])
        summary.append(dict(variante=variant, mallas=meshes, mallas_validas=good_meshes,
                            porcentaje_mallas=100*good_meshes/meshes, celdas=cells,
                            celdas_validas=good_cells, porcentaje_celdas=100*good_cells/cells if cells else None,
                            causas=dict(causes)))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('c1', type=Path)
    parser.add_argument('salida', type=Path)
    parser.add_argument('--trabajadores', type=int, default=2)
    args = parser.parse_args()
    args.salida.mkdir(parents=True, exist_ok=True)
    groups = defaultdict(list)
    for task in json.loads((args.c1/'synthetic-results.json').read_text()):
        groups[task['mesh']['name']].append(task)
    jobs = [(args.c1, args.salida, name, tasks) for name, tasks in groups.items()]
    with ProcessPoolExecutor(max_workers=args.trabajadores, mp_context=multiprocessing.get_context('fork')) as pool:
        list(pool.map(check_mesh, jobs))
    reports = [row for name in groups for row in json.loads((args.salida/f'{name}.json').read_text())]
    print(json.dumps(summarize(reports), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
