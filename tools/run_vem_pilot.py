#!/usr/bin/env python3
"""Ejecuta el piloto V2 en una malla de cada familia y tamaño."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

if __package__ is None and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from evaluate import load_mesh
from gen_mesh import generate, sha
from run_baseline import run as run_edge
from validate_vem_mesh import audit, topology
from vem_solve import solve

VARIANTS = ('tetraedros', 'cavity-ascending', 'edge', 'pairs', 'face-area-repair', 'face-incircle-repair')


def save(path, report):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+'\n')
    temporary.replace(path)


def prepare(c1, output, executable):
    for family in ('random', 'quality'):
        for target in (1000, 4000):
            name = f'{family}_{target}_s1'
            archived = c1/'meshes'/name
            folder = output/name
            folder.mkdir(parents=True, exist_ok=True)
            if archived.exists():
                source = archived
            else:
                source = folder/'entrada'
                generate(family, target, 1, source, c1/'frozen/tetgen')
            node, ele = source/'input.1.node', source/'input.1.ele'
            points, tets, _ = load_mesh(node, ele)
            save(folder/'entrada.json', dict(familia=family, objetivo=target, semilla=1,
                                            nodos=str(node), elementos=str(ele), vertices=len(points),
                                            tetraedros=len(tets), sha256_nodos=sha(node),
                                            sha256_elementos=sha(ele)))
            for variant in VARIANTS:
                prefix = folder/variant
                membership = prefix.with_suffix('.membership')
                outcome = prefix.with_suffix('.preparacion.json')
                if outcome.exists():
                    continue
                record = dict(variante=variant, malla=name, membresia=str(membership), estado='listo')
                try:
                    archive_membership = c1/'runs'/name/variant/'quality_0.membership'
                    if variant == 'tetraedros':
                        np.savetxt(membership, np.arange(len(tets)), fmt='%d')
                    elif archive_membership.is_file():
                        membership.write_bytes(archive_membership.read_bytes())
                    elif variant == 'edge':
                        reference = c1/'runs/random_1000_s1/edge/oracle'
                        run_edge(node, ele, variant, membership, reference, folder/'oraculo')
                    else:
                        trace = prefix.with_suffix('.log')
                        with trace.open('w') as log:
                            result = subprocess.run([executable, str(node), str(ele), variant, str(prefix)],
                                                    stdout=log, stderr=subprocess.STDOUT, timeout=180)
                        if result.returncode:
                            raise ValueError(trace.read_text().strip())
                    record['sha256_pertenencia'] = sha(membership)
                except (ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                    record.update(estado='sin_particion', causa=str(exc))
                save(outcome, record)


def solve_case(folder, variant, solver, estimate=True):
    metadata = json.loads((folder/'entrada.json').read_text())
    points, tets, _ = load_mesh(metadata['nodos'], metadata['elementos'])
    record = json.loads((folder/f'{variant}.preparacion.json').read_text())
    report = dict(malla=folder.name, variante=variant, solver=solver,
                  vertices=len(points), tetraedros=len(tets), estado=record['estado'])
    if report['estado'] != 'listo':
        return dict(report, causa=record['causa'])
    if sha(record['membresia']) != record['sha256_pertenencia']:
        raise ValueError('Hash de pertenencia inconsistente')
    membership = np.loadtxt(record['membresia'], dtype=int, ndmin=1)
    cells, gate = audit(points, tets, membership, topology(points, tets))
    report.update(gate, gate_estricto=gate['malla_valida'])
    if not gate['malla_valida']:
        return dict(report, estado='excluido_v0')
    ids = np.argsort(membership, kind='stable')
    groups = np.split(tets[ids], np.unique(membership[ids], return_index=True)[1][1:])
    report.update(solve(points, cells, solver=solver, tetrahedra=groups, estimate=estimate), estado="resuelto")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--c1', type=Path)
    parser.add_argument('--salida', type=Path)
    parser.add_argument('--ejecutable')
    parser.add_argument('--malla', type=Path)
    parser.add_argument('--variante', choices=VARIANTS)
    parser.add_argument('--solver', choices=['p1', 'builtin', 'polydim'])
    args = parser.parse_args()
    if args.malla:
        output = args.malla/f'{args.variante}.{args.solver}.json'
        if not output.exists():
            report = solve_case(args.malla, args.variante, args.solver)
            save(output, report)
        return
    prepare(args.c1, args.salida, args.ejecutable)
    for folder in sorted(args.salida.glob('*_s1')):
        for variant in VARIANTS:
            solvers = ('p1', 'builtin', 'polydim') if variant == 'tetraedros' else ('builtin', 'polydim')
            for solver in solvers:
                output = folder/f'{variant}.{solver}.json'
                if output.exists():
                    continue
                cmd = [sys.executable, '-I', __file__, '--malla', str(folder), '--variante', variant,
                       '--solver', solver]
                log = output.with_suffix('.log')
                with log.open('w') as trace:
                    try:
                        code = subprocess.run(cmd, stdout=trace, stderr=subprocess.STDOUT,
                                              timeout=300).returncode
                    except subprocess.TimeoutExpired:
                        code = 'tiempo_agotado'
                if code != 0:
                    details = log.read_text().strip().splitlines()
                    save(output, dict(malla=folder.name, variante=variant, solver=solver,
                                      estado='error', codigo=code, traza=str(log),
                                      causa=details[-1] if details else str(code)))


if __name__ == '__main__':
    main()
