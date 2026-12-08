#!/usr/bin/env python3
"""Campaña C2 con entradas verificadas de C1 y checkpoints por tarea."""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from functools import cache
import fcntl
from importlib.metadata import distribution, distributions
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
for variable in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[variable] = '1'

import numpy as np
from scipy.stats import spearmanr

from analyze import analyze
from audit_kernels import audit_one
from campaign import bounded, execute_jobs
from cond_estimate import kappa_requested, solve_timeout
from run_vem_batch import checkpoint_command
from run_vem_gate import check_mesh, summarize
from run_vem_pilot import save, solve_case
from supervise import record_state
from timing import one
from verify_results import digest, finite

GIB = 1024**3
BASE = Path('/home/vgonzalez/Tesis-experiments')
CAVITIES = ('cavity-ascending', 'cavity-ascending-legacy')
BASELINES = ('face-area', 'face-incircle', 'face-area-repair', 'face-incircle-repair', 'edge', 'pairs')
VEM = ('tetraedros', *CAVITIES, 'edge', 'pairs', 'face-area-repair', 'face-incircle-repair')
FAMILIES = ('random', 'poisson', 'grid', 'quality')
STAGES = ('e1-e2', 'e4', 'v0', 'e5', 'e6', 'analisis-c1', 'v2', 'v4', 'v6')
MEMORY = 13*GIB
CONDITIONING_TOOLS = ('cond_estimate.py', 'vem_solve.py', 'run_c2.py', 'run_vem_batch.py')


def read(path):
    return json.loads(path.read_text())


def link(source, target):
    if target.is_symlink() and target.resolve() == source.resolve():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.symlink_to(source.resolve())


def python_versions():
    return sorted((d.metadata['Name'], d.version) for d in distributions())


def refreeze_tools(manifest, frozen, stored, reason):
    amendment = stored.get('pending_amendment')
    if amendment is None:
        changes = {}
        for tool in CONDITIONING_TOOLS:
            name = f'tools/{tool}'
            old, new = stored['frozen'][name], digest(Path(__file__).parent.parent/name)
            if old != new:
                changes[name] = dict(old_sha256=old, new_sha256=new)
        if not changes:
            return
        amendment = dict(updated_utc=datetime.now(timezone.utc).isoformat(),
                         reason=reason, files=changes)
        stored['pending_amendment'] = amendment
        save(manifest, stored)
    for name, change in amendment['files'].items():
        if digest(Path(__file__).parent.parent/name) != change['new_sha256']:
            raise ValueError(f'Fuente de la enmienda pendiente modificada: {name}')
    for name, change in amendment['files'].items():
        dest = frozen/name
        pending = dest.with_suffix('.refreeze')
        shutil.copyfile(Path(__file__).parent.parent/name, pending)
        pending.replace(dest)
        stored['frozen'][name] = change['new_sha256']
    del stored['pending_amendment']
    stored.setdefault('amendments', []).append(amendment)
    save(manifest, stored)
    print(f'C2 herramientas recongeladas: {json.dumps(amendment, ensure_ascii=False)}', flush=True)


def retry_v2(row, vertices):
    if row.get('estado') == 'error':
        return True
    if row.get('estado') != 'resuelto' or not kappa_requested(vertices):
        return False
    value = row.get('kappa')
    return not (type(value) in (float, int) and math.isfinite(value))


class Campaign:
    def __init__(self, root, c1, executable, smoke, workers, memory, refreeze=None):
        self.root, self.c1 = root, c1
        self.frozen = root/'frozen'
        self.exe = self.frozen/'GPolyllaExperiment'
        self.tetgen = self.frozen/'tetgen'
        self.oracle = self.frozen/'oracle'
        self.smoke, self.workers, self.memory = smoke, workers, memory
        catalog = c1/'SHA256SUMS'
        self.hashes = {}
        for row in catalog.read_text().splitlines():
            checksum, name = row.split('  ', 1)
            self.hashes[name] = checksum
        manifest = root/'manifest.json'
        configuration = dict(c1=str(c1), c1_catalog_sha256=digest(catalog), smoke=smoke,
                             workers=workers, memory_bytes=memory, python=sys.version,
                             python_executable=sys.executable, packages=python_versions())
        if manifest.exists():
            stored = read(manifest)
            if stored['configuration'] != json.loads(json.dumps(configuration)):
                raise ValueError('Configuración incompatible con el manifiesto')
            pending = stored.get('pending_amendment')
            if pending and not refreeze:
                raise ValueError('Enmienda pendiente. Repetir --refreeze-tools.')
            for name, checksum in stored['frozen'].items():
                updated = pending['files'].get(name) if pending else None
                allowed = (checksum, updated['new_sha256']) if updated else (checksum,)
                if digest(self.frozen/name) not in allowed:
                    raise ValueError(f'Copia congelada modificada: {name}')
            if refreeze:
                refreeze_tools(manifest, self.frozen, stored, refreeze)
        else:
            if refreeze:
                raise ValueError('--refreeze-tools requiere un manifiesto existente')
            sources = {p: self.frozen/'tools'/p.name for p in Path(__file__).parent.glob('*.py')}
            sources.update({executable: self.exe, self.archived('frozen/tetgen'): self.tetgen})
            for name in ('mesh.py', 'PolyllaFace.py', 'PolyllaEdge.py'):
                sources[self.archived(f'runs/random_1000_s1/edge/oracle/{name}')] = self.oracle/name
            package = distribution('pypolydim')
            for item in package.files:
                if item.parts[0] in ('pypolydim', 'pypolydim.libs') and '__pycache__' not in item.parts:
                    sources[package.locate_file(item)] = self.frozen/'vendor'/item
            frozen = {}
            for src, dst in sources.items():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                frozen[str(dst.relative_to(self.frozen))] = digest(dst)
            save(manifest, dict(configuration=configuration, frozen=frozen))

    @cache
    def archived(self, name):
        path = self.c1/name
        if digest(path) != self.hashes[name]:
            raise ValueError(f'Hash C1 inconsistente: {name}')
        return path

    def synthetic(self):
        meshes = read(self.archived('synthetic-inputs.json'))
        if self.smoke:
            meshes = [m for m in meshes if m['n'] == 1000 and m['seed'] == 1]
        return [self.input_paths(m, f"meshes/{m['name']}", 'input') for m in meshes]

    def input_paths(self, mesh, folder, stem):
        return dict(mesh, **{key: str(self.archived(f'{folder}/{stem}.1.{key}')) for key in ('node', 'ele')})

    def real(self):
        models = read(self.archived('real/manifest.json'))['selected']
        if self.smoke:
            models = [min(models, key=lambda m: m['vertices'])]
        return [self.input_paths(dict(name='thingi_'+m['id'], family='real', n=m['vertices'], seed=1,
                                      stratum=m['stratum']), f"real/pool/{m['id']}", 'surface') for m in models]

    def baseline(self, mesh, variant):
        folder = f"runs/{mesh['name']}/{variant}"
        source = self.archived(f'{folder}/result.json')
        row = read(source)
        for key in ('node', 'ele'):
            if self.hashes[str(Path(mesh[key]).relative_to(self.c1))] != row['signature'][key]:
                raise ValueError(f'Entrada distinta para el resultado C1 {folder}')
        if row['status'] != 'failed':
            membership = self.archived(f'{folder}/quality_0.membership')
            if self.hashes[f'{folder}/quality_0.membership'] != row['membership_sha256']:
                raise ValueError(f'Pertenencia distinta para el resultado C1 {folder}')
            link(membership, self.root/folder/membership.name)
            audit = read(self.archived(f'{folder}/kernel-audit.json'))
            if audit['primary_result_sha256'] != self.hashes[f'{folder}/result.json']:
                raise ValueError(f'Auditoría distinta para el resultado C1 {folder}')
            row['quality'] = audit.get('corrected_quality', row['quality'])
        return dict(row, mesh=mesh, c1_result_sha256=self.hashes[f'{folder}/result.json'])

    def geometry(self, stage, meshes):
        jobs = []
        for mesh in meshes:
            variants = list(CAVITIES)
            if stage == 'e1-e2' and mesh['n'] in (1000, 10000):
                variants.extend(f'cavity-{order}{suffix}' for order in ('descending', 'index', 'random')
                                for suffix in ('', '-legacy'))
            jobs.extend((mesh, v, self.root, self.exe, '', '') for v in variants)
        rows = execute_jobs(jobs, self.root, stage+'-cavidades', self.workers)
        for row in rows:
            if row['status'] == 'failed':
                continue
            folder = self.root/'runs'/row['mesh']['name']/row['variant']
            first = folder/'quality_0.membership'
            if digest(first) != row['membership_sha256']:
                raise ValueError(f'Pertenencia C2 modificada: {first}')
            audit = audit_one(folder/'result.json')
            if audit['primary_result_sha256'] != digest(folder/'result.json'):
                raise ValueError(f'Auditoría C2 inconsistente: {folder}')
            row['quality'] = audit.get('corrected_quality', row['quality'])
            finite(row['quality'])
        rows.extend(self.baseline(mesh, v) for mesh in meshes for v in BASELINES)
        save(self.root/f'{stage}.json', sorted(rows, key=lambda r: (r['mesh']['name'], r['variant'])))

    def gate(self):
        reports = []
        output = self.root/'v0'
        output.mkdir(exist_ok=True)
        jobs = []
        for stage in ('e1-e2', 'e4'):
            groups = defaultdict(list)
            for row in read(self.root/f'{stage}.json'):
                mesh = row['mesh']
                name = mesh['name']
                for key in ('node', 'ele'):
                    source = Path(mesh[key])
                    link(source, self.root/'meshes'/name/source.name)
                groups[name].append(row)
            jobs.extend((self.root, output, name, tasks) for name, tasks in groups.items())
        with ProcessPoolExecutor(max_workers=self.workers) as pool:
            list(pool.map(check_mesh, jobs))
        for _, _, name, _ in jobs:
            reports.extend(read(output/f'{name}.json'))
        save(self.root/'v0.json', summarize(reports))

    def timings(self, flat=False):
        stage = 'e6' if flat else 'e5'
        rows = []
        sizes = ((500 if self.smoke else 50000),) if flat else (
            (500,) if self.smoke else
            (500, 1000, 5000, 10000, 50000, 100000, 250000, 500000, 1000000, 2000000, 4000000))
        archived_timing = [] if flat else read(self.archived('timing-results.json'))
        timing_memory = int(next(line.split()[1] for line in Path('/proc/meminfo').read_text().splitlines()
                                 if line.startswith('MemTotal:')))*1024*3//4
        for family in (FAMILIES if flat else ('random', 'quality')):
            active = list(CAVITIES)
            for n in sizes:
                name = f'{family}_{n}_s1'
                mesh = self.input_paths({'name': name}, f'meshes/{name}', 'input')
                folder = self.root/stage/name
                folder.mkdir(parents=True, exist_ok=True)
                measured = False
                rounds = range(-1, 10) if not flat else range(1)
                for repetition in rounds:
                    offset = max(repetition, 0) % len(active) if active else 0
                    for v in active[offset:]+active[:offset]:
                        prefix = folder/f'{v}_{repetition:02d}'
                        result = prefix.with_suffix('.result.json')
                        if result.exists():
                            row = read(result)
                            if row['status'] == 'complete' and digest(prefix.with_suffix('.membership')) != row['membership_sha256']:
                                raise ValueError(f'Pertenencia E5/E6 modificada: {prefix}')
                        else:
                            measured = True
                            row = dict(family=family, n=n, variant=v, repetition=repetition)
                            try:
                                row.update(one(self.exe, mesh['node'], mesh['ele'], v, prefix, min(self.memory, timing_memory), flat),
                                           status='complete')
                            except (RuntimeError, TimeoutError, OSError) as exc:
                                row.update(status='failed', cause=str(exc))
                            save(result, row)
                        if row['status'] == 'failed':
                            active.remove(v)
                        if repetition >= 0 or row['status'] == 'failed':
                            rows.append(row)
                if not flat:
                    for row in archived_timing:
                        if row['family'] != family or row['n'] != n or row['variant'] in CAVITIES:
                            continue
                        if row['status'] == 'complete':
                            prefix = f"timing/{name}/{row['variant']}_r{row['repetition']:02d}"
                            if read(self.archived(prefix+'.result.json')) != row:
                                raise ValueError(f'Resultado E5 C1 inconsistente: {prefix}')
                            self.archived(prefix+'.membership')
                            if self.hashes[prefix+'.membership'] != row['membership_sha256']:
                                raise ValueError(f'Pertenencia E5 C1 inconsistente: {prefix}')
                        rows.append(dict(row, c1_timing_sha256=self.hashes['timing-results.json']))
                    if n <= 50000:
                        for v in active:
                            prefix = folder/f'{v}_statistics'
                            result = prefix.with_suffix('.statistics-timing.json')
                            if not result.exists():
                                try:
                                    bounded(['/usr/bin/time', '-f', '%M', '-o', prefix.with_suffix('.rss_kib'),
                                             sys.executable, self.frozen/'tools/evaluate_timed.py',
                                             '--node', mesh['node'], '--ele', mesh['ele'],
                                             '--membership', folder/f'{v}_-1.membership', '--out', prefix],
                                            prefix.with_suffix('.log'), memory=self.memory)
                                except (RuntimeError, TimeoutError, OSError) as exc:
                                    save(result, dict(status='failed', cause=str(exc)))
                    if measured and not self.smoke:
                        time.sleep(120)
                save(self.root/f'{stage}.json', rows)

    def analyze_geometry(self):
        rows = read(self.root/'e1-e2.json')+read(self.root/'e4.json')
        result = analyze(self.root, self.root/'analisis-c1', geometry_rows=rows,
                         timing_rows=read(self.root/'e5.json'), flat=read(self.root/'e6.json'), legacy=True)
        save(self.root/'analisis-c1.json', result)

    def prepare_v2(self, family, n, seed):
        name = f'{family}_{n}_s{seed}'
        folder = self.root/'v2'/name
        folder.mkdir(parents=True, exist_ok=True)
        if n == 1000:
            mesh = self.input_paths({'name': name}, f'meshes/{name}', 'input')
        else:
            generated = folder/'entrada'
            manifest = generated/'manifest.json'
            if not manifest.exists():
                bounded([sys.executable, self.frozen/'tools/gen_mesh.py', '--family', family, '--n', n,
                         '--seed', seed, '--out', generated, '--tetgen', self.tetgen],
                        folder/'generacion.log', timeout=7200, memory=self.memory)
            metadata = read(manifest)
            mesh = dict(name=name)
            for key in ('node', 'ele'):
                file = f'input.1.{key}'
                mesh[key] = str(generated/file)
                if digest(mesh[key]) != metadata['hashes'][file]:
                    raise ValueError(f'Entrada V2 modificada: {mesh[key]}')
        node, ele = Path(mesh['node']), Path(mesh['ele'])
        entry = folder/'entrada.json'
        from gen_mesh import first_header_count
        metadata = dict(familia=family, objetivo=n, semilla=seed, nodos=str(node), elementos=str(ele),
                        vertices=first_header_count(node), tetraedros=first_header_count(ele),
                        sha256_nodos=digest(node), sha256_elementos=digest(ele))
        if entry.exists() and read(entry) != metadata:
            raise ValueError(f'Checkpoint incompatible: {entry}')
        save(entry, metadata)
        for variant in VEM:
            prefix = folder/variant
            report = prefix.with_suffix('.preparacion.json')
            membership = prefix.with_suffix('.membership')
            if report.exists():
                old = read(report)
                if old['estado'] == 'listo' and digest(membership) != old['sha256_pertenencia']:
                    raise ValueError(f'Pertenencia V2 modificada: {membership}')
                continue
            row = dict(malla=name, variante=variant, estado='listo', membresia=str(membership))
            try:
                if n == 1000 and variant in BASELINES:
                    baseline = self.baseline(mesh, variant)
                    if baseline['status'] == 'failed':
                        raise RuntimeError(baseline['cause'])
                    link(self.root/'runs'/name/variant/'quality_0.membership', membership)
                elif variant == 'tetraedros':
                    np.savetxt(membership, np.arange(metadata['tetraedros']), fmt='%d')
                else:
                    cmd = [self.exe, node, ele, variant, prefix]
                    if variant == 'edge':
                        cmd = [sys.executable, self.frozen/'tools/run_baseline.py',
                               '--node', node, '--ele', ele, '--variant', variant, '--out', membership,
                               '--reference', self.oracle, '--cache', folder/'oraculo']
                    bounded(cmd, prefix.with_suffix('.preparacion.log'), timeout=7200, memory=self.memory)
                row['sha256_pertenencia'] = digest(membership)
            except (RuntimeError, TimeoutError) as exc:
                row.update(estado='sin_particion', causa=str(exc))
            save(report, row)
        return folder

    def vem(self):
        sizes = (1000, 4000) if self.smoke else (1000, 4000, 16000, 64000, 256000)
        rows = []
        # One solver process at a time. V6 reuses these uncontended measurements.
        for n in sizes:
            for family in (('random',) if self.smoke and n == 4000 else FAMILIES):
                seeds = (1,) if self.smoke or family in ('grid', 'quality') else (1, 2, 3)
                for seed in seeds:
                    folder = self.prepare_v2(family, n, seed)
                    for variant in VEM:
                        solvers = ('p1', 'builtin', 'polydim') if variant == 'tetraedros' else ('builtin', 'polydim')
                        for solver in solvers:
                            report = folder/f'{variant}.{solver}.json'
                            context = dict(malla=folder.name, variante=variant, solver=solver)
                            cmd = [sys.executable, '-I', __file__, '--solve', str(folder), variant, solver]
                            retry = report.exists() and retry_v2(read(report), n)
                            checkpoint_command(cmd, report, context, timeout=solve_timeout(n),
                                               memory=self.memory, replace=retry)
                            rows.append(read(report))
                    save(self.root/'v2.json', rows)

    def correlations(self):
        groups = defaultdict(list)
        rows = read(self.root/'v2.json')
        geometry_results = {}
        failures = []
        archived = self.root/'e1-e2.json'
        archived_rows = ({(r['mesh']['name'], r['variant']): r for r in read(archived)}
                         if (self.root/'e1-e2.done.json').exists() else {})
        for row in rows:
            if row['estado'] != 'resuelto':
                continue
            key = row['malla'], row['variante']
            if key not in geometry_results:
                folder = self.root/'v2'/row['malla']
                prefix = folder/f'{row["variante"]}-geometria'
                checkpoint = prefix.with_suffix('.quality.json')
                entry = read(folder/'entrada.json')
                membership = read(folder/f'{row["variante"]}.preparacion.json')
                earlier = archived_rows.get(key, {})
                if digest(membership['membresia']) != membership['sha256_pertenencia']:
                    raise ValueError(f'Pertenencia modificada: {membership["membresia"]}')
                if earlier.get('membership_sha256') == membership['sha256_pertenencia']:
                    q = earlier['quality']
                else:
                    try:
                        if not checkpoint.exists():
                            bounded([sys.executable, self.frozen/'tools/evaluate.py',
                                     '--node', entry['nodos'], '--ele', entry['elementos'],
                                     '--membership', membership['membresia'], '--out', prefix],
                                    prefix.with_suffix('.log'), timeout=14400, memory=self.memory)
                        q = read(checkpoint)
                    except (RuntimeError, TimeoutError) as exc:
                        failures.append(dict(malla=key[0], variante=key[1], causa=str(exc)))
                        geometry_results[key] = None
                        continue
                geometry = {k: q[k] for k in ('rho_triangles', 'rho_merged',
                                              'kernel_fraction_lower', 'kernel_fraction_upper')}
                geometry['kernel_fraction_median'] = q['metrics'].get('kernel_fraction', {}).get('median')
                geometry_results[key] = geometry
            geometry = geometry_results[key]
            if geometry is not None:
                groups[row['solver']].append(dict(row, **geometry))
        summary = []
        for solver, records in groups.items():
            for metric in ('rho_triangles', 'rho_merged', 'kernel_fraction_lower',
                           'kernel_fraction_upper', 'kernel_fraction_median'):
                for outcome in ('l2', 'h1', 'linf', 'kappa'):
                    pairs = [(r[metric], r[outcome]) for r in records
                             if r[metric] is not None and r[outcome] is not None]
                    x, y = zip(*pairs) if pairs else ((), ())
                    rho = spearmanr(x, y).statistic if len(set(x)) > 1 and len(set(y)) > 1 else None
                    summary.append(dict(solver=solver, geometria=metric, resultado=outcome,
                                        n=len(pairs), spearman=rho))
        save(self.root/'v4-pares.json', dict(grupos=dict(groups), fallos=failures))
        save(self.root/'v4.json', summary)

    def resources(self):
        keys = ('malla', 'variante', 'solver', 'estado', 'ensamblaje_s', 'solucion_s', 'posproceso_s',
                'kappa_s', 'total_s', 'rss_kib', 'iteraciones_pcg', 'causa')
        save(self.root/'v6.json', [{k: row[k] for k in keys if k in row} for row in read(self.root/'v2.json')])

    def run(self, selected):
        actions = {
            'e1-e2': lambda: self.geometry('e1-e2', self.synthetic()),
            'e4': lambda: self.geometry('e4', self.real()),
            'v0': self.gate, 'e5': self.timings, 'e6': lambda: self.timings(flat=True),
            'analisis-c1': self.analyze_geometry, 'v2': self.vem, 'v4': self.correlations, 'v6': self.resources,
        }
        dependencies = {'v0': ('e1-e2', 'e4'), 'analisis-c1': ('e1-e2', 'e4', 'e5', 'e6'),
                        'v4': ('v2',), 'v6': ('v2',)}
        state = self.root/'supervisor.json'
        for stage in selected:
            output = self.root/f'{stage}.json'
            marker = self.root/f'{stage}.done.json'
            if marker.exists():
                if digest(output) != read(marker)['sha256']:
                    raise ValueError(f'Resultado modificado: {output}')
                continue
            for dependency in dependencies.get(stage, ()):
                if not (self.root/f'{dependency}.done.json').exists():
                    raise ValueError(f'Completar {dependency} antes de {stage}')
                if digest(self.root/f'{dependency}.json') != read(self.root/f'{dependency}.done.json')['sha256']:
                    raise ValueError(f'Resultado modificado: {dependency}')
            print(f'C2 {stage}', flush=True)
            record_state(state, stage, 'en_curso')
            started = time.monotonic()
            try:
                actions[stage]()
                save(marker, dict(sha256=digest(output), segundos=time.monotonic()-started))
                record_state(state, stage, 'terminada')
            except Exception as exc:
                record_state(state, stage, 'interrumpida', causa=str(exc))
                raise
        if all((self.root/f'{stage}.done.json').exists() for stage in STAGES):
            markers = {}
            for stage in STAGES:
                marker = read(self.root/f'{stage}.done.json')
                if digest(self.root/f'{stage}.json') != marker['sha256']:
                    raise ValueError(f'Resultado modificado: {stage}')
                markers[stage] = marker
            save(self.root/'COMPLETADO.json', markers)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path)
    parser.add_argument('--c1', type=Path, default=BASE/'campaign-20261103')
    parser.add_argument('--exe', type=Path)
    parser.add_argument('--stage', choices=('all', *STAGES), default='all')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--refreeze-tools', metavar='MOTIVO',
                        help='Recongelar las herramientas de κ₂ y registrar la enmienda')
    parser.add_argument('--status', action='store_true')
    parser.add_argument('--smoke', action='store_true', help='Tamaños mínimos y una semilla por familia')
    parser.add_argument('--workers', type=int, choices=range(1, 5), default=4)
    parser.add_argument('--solve', nargs=3, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.refreeze_tools is not None and (not args.refreeze_tools.strip() or not args.resume
                                          or args.stage not in ('all', 'v2')
                                          or args.status or args.solve):
        parser.error('--refreeze-tools requiere un motivo y --resume con --stage v2 o all')
    if args.solve:
        name, variant, solver = args.solve
        folder = Path(name)
        estimate = kappa_requested(read(folder/'entrada.json')['objetivo'])
        vendor = Path(__file__).resolve().parents[1]/'vendor'
        if vendor.exists():
            sys.path.insert(0, str(vendor))
        stdout = os.dup(sys.stdout.fileno())
        try:
            os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
            report = solve_case(folder, variant, solver, estimate=estimate)
            sys.stdout.flush()
        finally:
            os.dup2(stdout, sys.stdout.fileno())
            os.close(stdout)
        print(json.dumps(report, ensure_ascii=False, allow_nan=False))
        return
    root = (args.root or BASE/'vem-20261207'/('c2-smoke' if args.smoke else 'c2')).resolve()
    if args.status:
        state = root/'supervisor.json'
        print(json.dumps(dict(root=str(root), completada=(root/'COMPLETADO.json').exists(),
                              etapas=[s for s in STAGES if (root/f'{s}.done.json').exists()],
                              estado=read(state) if state.exists() else None), ensure_ascii=False, indent=2))
        return
    root.mkdir(parents=True, exist_ok=True)
    if Path(__file__).resolve() == (root/"frozen/tools/run_c2.py").resolve() and os.environ.pop("C2_CAMPAIGN_LOCK_FD", None):
        run_frozen(root, args)
        return
    with (root/'campaign.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (root/'manifest.json').exists() and not args.resume:
            parser.error('La campaña ya existe. Usar --resume.')
        # Bootstrap only copies the inputs. All stages run using the frozen scripts.
        frozen_driver = root/'frozen/tools/run_c2.py'
        if frozen_driver.resolve() != Path(__file__).resolve():
            executable = args.exe or Path(__file__).resolve().parents[1]/'build/src/exe/GPolyllaExperiment'
            Campaign(root, args.c1.resolve(), executable.resolve(), args.smoke, args.workers, MEMORY,
                     refreeze=args.refreeze_tools)
            cmd = [sys.executable, '-I', frozen_driver, '--root', root, '--c1', args.c1.resolve(),
                   '--resume', '--stage', args.stage, '--workers', str(args.workers)]
            if args.smoke:
                cmd.append('--smoke')
            # Keep the lock through exec to avoid overlapping timing campaigns
            # in the same output directory.
            os.set_inheritable(lock.fileno(), True)
            os.environ['C2_CAMPAIGN_LOCK_FD'] = str(lock.fileno())
            os.execv(sys.executable, list(map(str, cmd)))
        else:
            if args.refreeze_tools:
                parser.error('Ejecutar --refreeze-tools desde el repositorio')
            run_frozen(root, args)


def run_frozen(root, args):
    campaign = Campaign(root, args.c1.resolve(), root/'frozen/GPolyllaExperiment',
                        args.smoke, args.workers, MEMORY)
    campaign.run(STAGES if args.stage == 'all' else (args.stage,))


if __name__ == '__main__':
    main()
