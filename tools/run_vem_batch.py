#!/usr/bin/env python3
"""Extrae entradas REGN_FACE publicadas y ejecuta corridas V1 reanudables."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
from zipfile import ZipFile

if __package__ is None and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np

from vem_solve import read_regn, solve


def paths(prefix):
    return prefix.with_suffix('.node'), prefix.with_suffix('.ele')


def extract(source, output):
    jobs = []
    for archive in sorted(source.glob('*.zip')):
        series = archive.stem
        if not re.fullmatch(r'(tet|poly|voro|hex)-[a-z0-9]+', series):
            continue
        target = output/series
        target.mkdir(parents=True, exist_ok=True)
        members = defaultdict(set)
        with ZipFile(archive) as dataset:
            for member in dataset.infolist():
                match = re.fullmatch(re.escape(series)+r'/(\d+)\.(node|ele)', member.filename)
                if not match or member.is_dir():
                    continue
                level, extension = match.groups()
                if extension in members[level] or member.file_size > 256*1024**2:
                    raise ValueError(f'Miembro duplicado o demasiado grande: {member.filename}')
                members[level].add(extension)
                file = target/f'{level}.{extension}'
                temporary = file.with_suffix('.tmp')
                if not file.exists():
                    with dataset.open(member) as incoming, temporary.open('wb') as outgoing:
                        shutil.copyfileobj(incoming, outgoing)
                    temporary.replace(file)
        for level, extensions in sorted(members.items(), key=lambda item: int(item[0])):
            if extensions != {'node', 'ele'}:
                raise ValueError(f'Nivel incompleto: {series}/{level}')
            jobs.append(target/level)
    return jobs


def source_tetrahedra(points, cells, reference_prefix):
    tet_points, tet_cells = read_regn(*paths(reference_prefix))
    vertex_ids = {tuple(p): i for i, p in enumerate(points)}
    point_map = [vertex_ids[tuple(p)] for p in tet_points]
    by_vertex = defaultdict(list)
    for tetra in tet_cells:
        ids = tuple(sorted({point_map[v] for f in tetra for v in f}))
        for v in ids:
            by_vertex[v].append(ids)
    result = []
    consumed = set()
    for cell in cells:
        facets = [set(face) for face in cell]
        vertices = set.union(*facets)
        candidates = {tet for v in vertices for tet in by_vertex[v] if vertices.issuperset(tet)}
        matches = []
        for size in (1, 2):
            for group in combinations(sorted(candidates), size):
                incidence = Counter(tri for tet in group for tri in combinations(tet, 3))
                if size == 2 and 2 not in incidence.values():
                    continue
                exterior = [set(tri) for tri, n in incidence.items() if n == 1]
                cover = [set.union(set(), *(tri for tri in exterior if tri <= face)) for face in facets]
                if cover == facets and all(any(tri <= face for face in facets) for tri in exterior):
                    matches.append(group)
        if len(matches) != 1 or consumed.intersection(matches[0]):
            raise ValueError('Subdivisión publicada ambigua')
        consumed.update(matches[0])
        result.append(np.array(matches[0]))
    if len(consumed) != len(tet_cells):
        raise ValueError('La subdivisión no cubre los tetraedros publicados')
    return result


def run_mesh(prefix, solver):
    points, cells = read_regn(*paths(prefix))
    associated = prefix.parent.parent/prefix.parent.name.replace('poly-', 'tet-', 1)/prefix.name
    subdivision = (source_tetrahedra(points, cells, associated)
                   if solver == 'polydim' and prefix.parent.name.startswith('poly-') else None)
    report = solve(points, cells, estimate=False, solver=solver, tetrahedra=subdivision, patch=True)
    return dict(serie=prefix.parent.name, nivel=int(prefix.name), vertices=len(points),
                celdas=len(cells), solver=solver,
                importacion='explicita' if solver == 'polydim' else 'regn_face', **report)


def checkpoint(job):
    prefix, solver, destination = job
    directory = destination/prefix.parent.name
    directory.mkdir(parents=True, exist_ok=True)
    report = directory/f'{prefix.name}.{solver}.json'
    args = [sys.executable, '-I', __file__, '--malla', str(prefix), '--solver', solver]
    checkpoint_command(args, report, dict(serie=prefix.parent.name, nivel=int(prefix.name), solver=solver))


def checkpoint_command(args, report, context, timeout=1200, memory=None, replace=False):
    if report.exists() and not replace:
        return
    log = report.with_suffix('.log')
    temporary = report.with_suffix('.tmp')
    # prlimit runs before Python starts, avoiding unsafe preexec_fn in workers.
    if memory is not None:
        args = ['prlimit', f'--as={memory}:{memory}', '--', *args]
    with temporary.open('w') as output, log.open('w') as errors:
        with subprocess.Popen(args, stdout=output, stderr=errors, start_new_session=True) as process:
            try:
                status = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                # C3 runs the solver as a child of /usr/bin/time.
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
                status = 'tiempo_agotado'
    if status == 0:
        try:
            json.loads(temporary.read_text())
        except json.JSONDecodeError:
            status = 'salida_no_json'
    if status != 0:
        trace = log.read_text().strip().splitlines()
        temporary.write_text(json.dumps(dict(context, estado='error', codigo=status,
                                             causa=trace[-1] if trace else str(status),
                                             traza=str(log)), indent=2)+'\n')
    temporary.replace(report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origen', type=Path)
    parser.add_argument('--datos', type=Path)
    parser.add_argument('--salida', type=Path)
    parser.add_argument('--malla', type=Path)
    parser.add_argument('--solver', choices=['builtin', 'polydim'])
    parser.add_argument('--trabajadores', type=int, default=4)
    args = parser.parse_args()
    if args.malla:
        stdout = os.dup(sys.stdout.fileno())
        try:
            os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
            report = run_mesh(args.malla, args.solver)
        finally:
            os.dup2(stdout, sys.stdout.fileno())
            os.close(stdout)
        print(json.dumps(report, indent=2, allow_nan=False))
        return
    meshes = extract(args.origen, args.datos)
    solvers = [args.solver] if args.solver else ['builtin', 'polydim']
    jobs = [(prefix, solver, args.salida) for prefix in meshes for solver in solvers]
    with ThreadPoolExecutor(max_workers=args.trabajadores) as pool:
        list(pool.map(checkpoint, jobs))


if __name__ == '__main__':
    main()
