"""C3. Ejecuta tareas aisladas con artefactos congelados y checkpoints."""
import argparse
from collections import Counter
import fcntl
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter
from zipfile import ZipFile

if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
for variable in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[variable] = '1'

import numpy as np
from scipy.spatial.distance import pdist

from cond_estimate import kappa_requested, solve_timeout
from dt_critico import critical_step
from evaluate import evaluate, load_mesh
from face_diagnosis import diagnose
from ftetwild_inputs import generate as tetrahedralize, select_models
from gen_mesh import first_header_count, generate as synthetic
from polylla_alvarez import ALVAREZ, ALG4, COMMIT, SOURCES, ORACLES, copy_sources
from run_vem_batch import checkpoint_command
from run_vem_pilot import save
from validate_vem_mesh import audit
from vem_solve import read_regn, solve
from verify_results import digest
from voro_baseline import generate as voro
from vorocrust_baseline import cube_obj, generate as crust, surface_obj
from v3_inputs import minimum_dihedral

TOOLS = Path(__file__).resolve().parent
BASE = Path('/home/vgonzalez/Tesis-experiments')
DEFAULT = BASE/'vem-20261207'
STAGES = ('face-diagnosis', 'polylla-geometry', 'v2-polylla', 'v2-voro', 'v3', 'v5', 'v6-total', 'v7')
MEMORY = 13*1024**3
VARIANTS = ('tetraedros', 'cavity-ascending', 'edge', 'pairs', 'face-area-repair', 'face-incircle-repair')
ADDED = (*ALVAREZ, *ALG4)
GEOMETRY_VARIANTS = ('tetraedros', 'cavity-ascending', *ORACLES)
V5_VARIANTS = (*VARIANTS, *ADDED)
PINS = dict(alvarez=COMMIT, sergio='1c6e48879aa70166b4a3475b9e211946a271eec7',
            sorgente='8274b2e4d05c47ce65316597cd9a5377a7fdef46',
            voro='b0dac575a47af0f90b5b100e6dc199a493c7cb83',
            vorocrust='b5e0859d510e3c7134f9ec045bdbb846d15ca3db',
            ftetwild='8118f810478e0e65a7bf2d8cecdc5e203a876e97')


def read(path):
    return json.loads(path.read_text())


def timed(command, log, cwd=None):
    started = perf_counter()
    rss = log.with_suffix('.rss')
    with log.open('w') as trace:
        subprocess.run(['/usr/bin/time', '-f', '%M', '-o', rss, *command], cwd=cwd,
                       stdout=trace, stderr=subprocess.STDOUT, timeout=7200, check=True)
    return dict(segundos=perf_counter()-started, rss_kib=int(rss.read_text().strip()))


def dependency(root, stage):
    output, marker = root/f'{stage}.json', root/f'{stage}.done.json'
    if not marker.exists() or digest(output) != read(marker)['sha256']:
        raise ValueError(f'Etapa requerida pendiente o modificada: {stage}')
    return read(output)


def task(spec, frozen):
    kind = spec['tipo']
    folder = Path(spec['carpeta'])
    folder.mkdir(parents=True, exist_ok=True)
    src = folder/'input'
    archive = Path(spec['c1'])
    if kind == 'face':
        return dict(filas=list(diagnose(archive, frozen/'experiment', folder, frozen/'oracle')))
    if kind == 'voro':
        return voro(frozen/'voro', spec['objetivo'], spec['semilla'], src)
    if kind == 'vorocrust':
        surface = folder/'surface.obj'
        if spec.get('surface'):
            surface_obj(Path(spec['surface']), surface)
        else:
            cube_obj(surface)
        return crust(frozen/'vorocrust', surface, spec['objetivo'], src,
                     attempts=2 if spec['smoke'] else 5, timeout=25 if spec['smoke'] else 900,
                     max_vertices=6000 if spec['smoke'] else None)
    if kind == 'ftetwild':
        surface = folder/'surface.obj'
        surface_obj(Path(spec['surface']), surface)
        return tetrahedralize(frozen/'ftetwild', surface, spec['longitud'], src)
    if kind == 'sorgente':
        with ZipFile(frozen/'tet-anisotropic.zip') as source:
            for extension in ('node', 'ele'):
                member = f'tet-anisotropic/{spec["nivel"]}.{extension}'
                src.with_suffix('.'+extension).write_bytes(source.read(member))
        return {}
    if kind == 'synthetic':
        started = perf_counter()
        generated = synthetic(spec['familia'], spec['objetivo'], spec['semilla'], folder/'tetgen',
                              frozen/'tetgen', epsilon=spec.get('epsilon', 0.))
        for extension in ('node', 'ele'):
            shutil.copyfile(folder/'tetgen'/f'input.1.{extension}', src.with_suffix('.'+extension))
        return dict(mallado_s=perf_counter()-started, tetgen=generated)
    if kind == 'archived':
        for extension in ('node', 'ele'):
            source = Path(spec['origen']+'.'+extension)
            if digest(source) != spec['sha256_origen'][extension]:
                raise ValueError(f'Entrada C1 modificada: {source}')
            shutil.copyfile(source, src.with_suffix('.'+extension))
        return {}
    if kind == 'geometry':
        variant = spec['variante']
        prefix = folder/variant
        node, ele = (src.with_suffix('.'+e) for e in ('node', 'ele'))
        membership = prefix.with_suffix('.membership')
        started = perf_counter()
        geometry = evaluate(node, ele, membership, prefix)
        return dict(geometria=geometry, geometria_s=perf_counter()-started)
    if kind == 'partition':
        node, ele = (src.with_suffix('.'+e) for e in ('node', 'ele'))
        variant = spec['variante']
        prefix = folder/variant
        membership = prefix.with_suffix('.membership')
        log = prefix.with_suffix('.agl.log')
        if variant == 'tetraedros':
            np.savetxt(membership, np.arange(first_header_count(ele)), fmt='%d')
            timing = dict(aglomeracion_s=0.)
        elif variant in ORACLES:
            reference = frozen/('alvarez' if variant in ALVAREZ else 'oracle')
            command = [sys.executable, '-I', TOOLS/'polylla_alvarez.py', '--node', node, '--ele', ele,
                       '--variant', variant, '--out', membership, '--reference', reference,
                       '--cache', folder/'oracle'/variant]
        else:
            command = [frozen/'experiment', node, ele, variant, prefix]
        if variant != 'tetraedros':
            measurement = timed(command, log)
            timing = dict(aglomeracion_s=measurement['segundos'], aglomeracion_rss_kib=measurement['rss_kib'])
        if variant in ORACLES:
            gate = json.loads(log.read_text().splitlines()[-1])
            return dict(timing, v0=gate, estado=gate['estado'])
        if spec.get('gate_nativo'):
            points, tets, _ = load_mesh(node, ele)
            _, gate = audit(points, tets, np.loadtxt(membership, dtype=int, ndmin=1))
            gate.update(tetraedros=len(tets), sin_cobertura=0, duplicados=0, indices_invalidos=0)
            return dict(timing, v0=gate, estado='particionado' if gate['malla_valida'] else 'excluido_v0')
        return timing
    if kind in ('solve', 'wave'):
        variant = spec['variante']
        groups = marked = None
        if variant in ('voro', 'vorocrust', 'control'):
            points, cells = read_regn(src.with_suffix('.node'), src.with_suffix('.ele'))
            gate = {}
        else:
            points, tets, _ = load_mesh(src.with_suffix('.node'), src.with_suffix('.ele'))
            membership = np.loadtxt(folder/f'{variant}.membership', dtype=int, ndmin=1)
            cells, gate = audit(points, tets, membership)
            if not gate['malla_valida']:
                return dict(gate, estado='excluido_v0')
            ids = np.argsort(membership, kind='stable')
            indices = np.unique(membership[ids], return_index=True)[1][1:]
            groups = np.split(tets[ids], indices)
            if spec.get('slivers'):
                slivers = minimum_dihedral(points, tets) < 5
                marked = [mask.any() for mask in np.split(slivers[ids], indices)]
                gate['tetraedros_sliver'] = int(slivers.sum())
        if kind == 'wave':
            return dict(critical_step(points, cells, spec['solver'], verify=spec['smoke'],
                                      tetrahedra=groups), estado='resuelto', vertices=len(points))
        h = max(pdist(points[sorted({v for f in cell for v in f})]).max() for cell in cells)
        result = solve(points, cells, solver=spec['solver'], tetrahedra=groups,
                       estimate=kappa_requested(len(points)), marked_cells=marked)
        return dict(result, **gate, vertices=len(points), h=h, estado='resuelto')
    raise ValueError(kind)


class Campaign:
    def __init__(self, root, c1, smoke, resume):
        self.root, self.c1, self.smoke = root, c1, smoke
        self.frozen = root/'frozen'
        self.manifest = root/'manifest.json'
        if self.manifest.exists():
            manifest = read(self.manifest)
            if not resume or manifest['smoke'] != smoke or manifest['c1'] != str(c1):
                raise ValueError('Use --resume con la configuración original')
            for name, checksum in manifest['frozen'].items():
                if digest(self.frozen/name) != checksum:
                    raise ValueError(f'Copia modificada: {name}')
            return
        ext = DEFAULT/'ext'
        sources = {f'tools/{p.name}': p for p in TOOLS.glob('*.py')}
        sources.update({f'tools/{name}': TOOLS/name
                        for name in ('voro_cells.cpp', 'vorocrust-connectivity.patch')})
        sources.update(experiment=TOOLS.parent/'build/src/exe/GPolyllaExperiment',
                       tetgen=c1/'frozen/tetgen', voro=ext/'voro-c3/voro_cells',
                       vorocrust=ext/'vorocrust-c3/build/vc_mesh',
                       ftetwild=ext/'ftetwild-c3/build/FloatTetwild_bin')
        sources['tet-anisotropic.zip'] = ext/'sorgente-dataset/repo/tet-anisotropic.zip'
        archive_oracle = c1/'frozen/oracle'
        if not archive_oracle.exists():
            archive_oracle = c1/'runs/random_1000_s1/edge/oracle'
        for name in ('mesh.py', 'PolyllaFace.py', 'PolyllaEdge.py'):
            sources[f'oracle/{name}'] = archive_oracle/name
        copy_sources(ext/'polylla-alvarez', self.frozen/'alvarez')
        sources.update({f'alvarez/{name}': self.frozen/'alvarez'/name for name in SOURCES})
        from importlib.metadata import distribution, distributions
        package = distribution('pypolydim')
        for item in package.files:
            if item.parts[0] in ('pypolydim', 'pypolydim.libs') and '__pycache__' not in item.parts:
                sources[f'vendor/{item}'] = package.locate_file(item)
        hashes, missing = {}, []
        for name, src in sources.items():
            if not src.is_file():
                missing.append(str(src))
                continue
            dst = self.frozen/name
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src != dst:
                shutil.copy2(src, dst)
            hashes[name] = digest(dst)
        save(self.manifest, dict(c1=str(c1), smoke=smoke, frozen=hashes, commits=PINS,
                                 missing=missing, python=sys.version, system=list(os.uname()),
                                 packages=sorted((d.metadata['Name'], d.version) for d in distributions()),
                                 c1_manifest=digest(c1/'real/manifest.json'),
                                 c1_catalog=digest(c1/'SHA256SUMS'),
                                 cpu=next((line.split(':', 1)[-1].strip()
                                           for line in Path('/proc/cpuinfo').read_text().splitlines()
                                           if line.startswith('model name')), None),
                                 address_space_bytes=MEMORY, workers=1, threads_per_worker=1))

    def execute(self, stage, name, kind, folder=None, **extra):
        reports = self.root/'tasks'/stage
        reports.mkdir(parents=True, exist_ok=True)
        report = reports/f'{name}.json'
        spec = dict(tipo=kind, carpeta=str(folder or self.root/'data'/stage/name),
                    c1=str(self.c1), smoke=self.smoke, **extra)
        meta = reports/f'{name}.input.json'
        if kind in ('solve', 'wave', 'partition', 'geometry'):
            source = Path(spec['carpeta'])
            artifacts = [source/'input.node', source/'input.ele']
            if kind == 'geometry' or (kind != 'partition' and spec['variante'] in (*V5_VARIANTS, *ORACLES)):
                artifacts.append(source/f"{spec['variante']}.membership")
            spec['entradas'] = {path.name: digest(path) for path in artifacts}
        if meta.exists() and read(meta) != spec:
            raise ValueError(f'Especificación modificada: {name}')
        save(meta, spec)
        rss = reports/f'{name}.rss'
        cmd = ['/usr/bin/time', '-f', '%M', '-o', rss, sys.executable, '-I',
               self.frozen/'tools/run_c3.py', '--task', meta]
        timeout = solve_timeout(first_header_count(source/'input.node')) if kind == 'solve' else 7200
        checkpoint_command(cmd, report, spec, timeout=timeout, memory=MEMORY)
        result = read(report)
        if kind in ('voro', 'vorocrust', 'ftetwild', 'synthetic', 'sorgente', 'archived') and result.get('estado') != 'error':
            data = Path(spec['carpeta'])
            result['sha256'] = {f'input.{e}': digest(data/f'input.{e}') for e in ('node', 'ele')}
            result['mallado_rss_kib'] = int(rss.read_text().strip())
            seal = reports/f'{name}.artifacts'
            if seal.exists() and read(seal) != result['sha256']:
                raise ValueError(f'Archivos de malla modificados: {name}')
            save(seal, result['sha256'])
        return result

    def series(self, stage, name, preparation, folder, context, variants=VARIANTS):
        if preparation.get('estado') == 'error':
            yield {**preparation, **context, 'malla': name, 'etapa': 'mallado'}
            return
        repeats = 1 if self.smoke or stage in ('v3', 'v7') else (
            11 if context['objetivo'] == 64000 else 3)
        for i in range(repeats):
            label = name if i == 0 else f'{name}-rep{i}'
            target = folder if i == 0 else folder.with_name(label)
            mesh_run = preparation
            if i:
                source = read(self.root/'tasks'/stage/f'{name}.input.json')
                kind = source.pop('tipo')
                for key in ('carpeta', 'c1', 'smoke'):
                    del source[key]
                mesh_run = self.execute(stage, label, kind, target, **source)
            attempt = dict(context, malla=name, repeticion=i, calentamiento=repeats == 11 and i == 0)
            if mesh_run.get('estado') == 'error':
                yield {**mesh_run, **attempt, 'etapa': 'mallado'}
                continue
            for variant in variants:
                variant_context = dict(attempt, variante=variant)
                timings = {k: v for k, v in mesh_run.items()
                           if k in ('mallado_s', 'mallado_rss_kib', 'desviacion_gdl')}
                if 'sha256' in mesh_run:
                    timings['sha256_malla'] = mesh_run['sha256']
                if variant in V5_VARIANTS:
                    if stage == 'v7' and context['familia'] == 'thingi':
                        part = read(self.root/'tasks/v5'/f'{name}-{variant}.json')
                    else:
                        part = self.execute(stage, f'{label}-{variant}', 'partition', target, variante=variant)
                    if part.get('estado') == 'error':
                        yield dict(variant_context, etapa='aglomeracion', estado='error', causa=part['causa'])
                        continue
                    timings.update({k: v for k, v in part.items() if k.endswith(('_s', '_kib'))})
                    if part.get('v0') and not part['v0']['malla_valida']:
                        gate = part['v0']
                        yield {**gate, **variant_context, **timings, 'etapa': 'v0'}
                        continue
                else:
                    timings['aglomeracion_s'] = 0.
                solvers = ('p1', 'builtin', 'polydim') if variant == 'tetraedros' else ('builtin', 'polydim')
                if stage == 'v7':
                    solvers = ('builtin',)
                for solver in solvers:
                    kind = 'wave' if stage == 'v7' else 'solve'
                    result = self.execute(stage, f'{label}-{variant}-{solver}-0', kind, target,
                                          variante=variant, solver=solver,
                                          slivers=stage == 'v3' and context['familia'] == 'random')
                    yield {**result, **variant_context, **timings, 'solver': solver}

    def polylla_geometry(self):
        stage = 'polylla-geometry'
        sources = []
        for folder in sorted((self.c1/'meshes').iterdir()):
            fields = folder.name.split('_')
            if len(fields) != 3 or not (folder/'input.1.ele').exists():
                continue
            family, n, seed = fields
            if family not in ('random', 'poisson', 'grid', 'quality') or n not in (
                    '500', '1000', '5000', '10000', '50000'):
                continue
            if self.smoke and (family != 'random' or n in ('10000', '50000') or seed != 's1'):
                continue
            sources.append((folder.name, folder/'input.1',
                            dict(familia=family, objetivo=int(n), semilla=int(seed[1:]))))
        models = select_models(self.c1/'real/manifest.json')
        if self.smoke:
            models = sorted(models, key=lambda m: first_header_count(
                self.c1/'real/pool'/m['id']/'surface.1.ele'))[:1]
        sources.extend((f'c1-thingi-{m["id"]}', self.c1/'real/pool'/m['id']/'surface.1',
                        dict(familia='thingi', dominio=m['id'])) for m in models)
        for name, source, context in sources:
            folder = self.root/'data'/stage/name
            context = dict(context, malla=name, carpeta=str(folder))
            prep = self.execute(stage, name, 'archived', folder, origen=str(source), sha256_origen={
                ext: digest(Path(f'{source}.{ext}')) for ext in ('node', 'ele')})
            if prep.get('estado') == 'error':
                yield dict(context, **{k: prep[k] for k in ('estado', 'causa')})
                continue
            for variant in GEOMETRY_VARIANTS:
                label = f'{name}-{variant}'
                part = self.execute(stage, label, 'partition', folder, variante=variant, gate_nativo=True)
                row = {**part, **context, 'variante': variant, 'sha256_malla': prep['sha256']}
                if part.get('estado') not in ('error', 'error_oraculo', 'excluido_cobertura'):
                    geometry = self.execute(stage, label+'-quality', 'geometry', folder,
                                            variante=variant)
                    if geometry.get('estado') == 'error':
                        row['error_geometria'] = geometry['causa']
                    else:
                        row.update(geometry)
                yield row

    def v2_polylla(self):
        for row in dependency(self.root, 'polylla-geometry'):
            if row['familia'] == 'thingi' or (self.smoke and row['objetivo'] != 500):
                continue
            context = {k: row[k] for k in ('malla', 'familia', 'objetivo', 'semilla')}
            geom = row.get('geometria', {})
            for key in ('rho_triangles', 'rho_merged', 'kernel_fraction_lower', 'reduction'):
                if key in geom:
                    context[key] = geom[key]
            variant = row.get('variante')
            if not row.get('v0', {}).get('malla_valida'):
                yield dict(context, variante=variant, estado='excluido_v0', v0=row.get('v0'),
                           causa=row.get('causa') or row.get('error_geometria'))
                continue
            solvers = ('p1', 'builtin', 'polydim') if variant == 'tetraedros' else ('builtin', 'polydim')
            for solver in solvers:
                result = self.execute('v2-polylla', f'{row["malla"]}-{variant}-{solver}', 'solve',
                                      Path(row['carpeta']), variante=variant, solver=solver)
                yield {**result, **context, 'variante': variant, 'solver': solver}

    def run(self, stage):
        if stage == 'polylla-geometry':
            return list(self.polylla_geometry())
        if stage == 'v2-polylla':
            return list(self.v2_polylla())
        if stage == 'face-diagnosis':
            return self.execute(stage, 'paridad', 'face')
        if stage == 'v6-total':
            from analyze_c2_c3 import cost_rows
            rows = []
            for previous in ('v2-voro', 'v3', 'v5'):
                rows.extend(dependency(self.root, previous))
            for n in ((1000,) if self.smoke else (1000, 4000, 16000, 64000, 256000)):
                families = ('random',) if self.smoke else ('random', 'poisson', 'grid', 'quality')
                for family in families:
                    for seed in ((1,) if self.smoke or family in ('grid', 'quality') else (1, 2, 3)):
                        name = f'{family}-{n}-{seed}'
                        folder = self.root/'data'/stage/name
                        context = dict(familia=family, objetivo=n, semilla=seed, dominio='cubo')
                        prep = self.execute(stage, name, 'synthetic', folder, **context)
                        rows.extend(self.series(stage, name, prep, folder, context))
            return dict(mediciones=rows, costos=list(cost_rows(rows)))
        rows = []
        sizes = (1000, 4000) if self.smoke else (1000, 4000, 16000, 64000, 256000)
        if stage == 'v2-voro':
            for n in sizes:
                for seed in ((20261207,) if self.smoke else range(20261207, 20261210)):
                    name = f'voro-{n}-{seed}'
                    folder = self.root/'data'/stage/name
                    context = dict(familia='voro', objetivo=n, semilla=seed, dominio='cubo')
                    prep = self.execute(stage, name, 'voro', folder, objetivo=n, semilla=seed)
                    rows.extend(self.series(stage, name, prep, folder, context, ('voro',)))
        if stage in ('v3', 'v7'):
            for n in ((1000,) if self.smoke else sizes):
                families = [('random', 0.)]
                if stage == 'v3':
                    families.extend([('grid', 1e-6), ('grid', 1e-3)])
                for family, eps in families:
                    for seed in ((1,) if self.smoke or family == 'grid' else (1, 2, 3)):
                        name = f'{family}-{n}-{seed}-{eps:g}'
                        folder = self.root/'data'/stage/name
                        context = dict(familia=family, objetivo=n, semilla=seed, epsilon=eps, dominio='cubo')
                        prep = self.execute(stage, name, 'synthetic', folder, **context)
                        variants = VARIANTS if stage == 'v3' else VARIANTS[:2]
                        rows.extend(self.series(stage, name, prep, folder, context, variants))
            if stage == 'v3':
                for level in (range(1) if self.smoke else range(5)):
                    name = f'anisotropic-{level}'
                    folder = self.root/'data'/stage/name
                    prep = self.execute(stage, name, 'sorgente', folder, nivel=level)
                    context = dict(familia='tet-anisotropic', objetivo=level, dominio='cubo', semilla=0)
                    rows.extend(self.series(stage, name, prep, folder, context, ('control',)))
        if stage == 'v5':
            models = select_models(self.c1/'real/manifest.json')
            if self.smoke:
                models = sorted(models, key=lambda m: first_header_count(
                    self.c1/'real/pool'/m['id']/'surface.poly'))[:2]
            for model in models:
                surface = self.c1/'real/pool'/model['id']/'surface.poly'
                for level, length in enumerate((.18,) if self.smoke else (.03, .021, .015)):
                    name = f'thingi-{model["id"]}-{level}'
                    folder = self.root/'data'/stage/name
                    context = dict(familia='thingi', objetivo=level, semilla=20261207,
                                   dominio=model['id'], longitud=length)
                    prep = self.execute(stage, name, 'ftetwild', folder, surface=str(surface), longitud=length,
                                        sha256_superficie=digest(surface))
                    rows.extend(self.series(stage, name, prep, folder, context, V5_VARIANTS))
                    target = prep.get('vertices', model['vertices'])
                    name += '-crust'
                    folder = self.root/'data'/stage/name
                    prep = self.execute(stage, name, 'vorocrust', folder, surface=str(surface),
                                        objetivo=target, sha256_superficie=digest(surface))
                    rows.extend(self.series(stage, name, prep, folder, context, ('vorocrust',)))
            if self.smoke:
                name = 'cube-crust'
                folder = self.root/'data'/stage/name
                prep = self.execute(stage, name, 'vorocrust', folder, objetivo=1000)
                rows.extend(self.series(stage, name, prep, folder,
                                        dict(objetivo=1000, familia='voro', dominio='cubo'), ('vorocrust',)))
        if stage == 'v7':
            dependency(self.root, 'v5')
            previous = self.root/'tasks/v5'
            for spec_path in sorted(previous.glob('thingi-*.input.json')):
                spec = read(spec_path)
                name = spec_path.name.removesuffix('.input.json')
                if spec['tipo'] != 'ftetwild' or not re.fullmatch(r'thingi-\d+-\d+', name):
                    continue
                preparation = read(previous/f'{name}.json')
                context = dict(familia='thingi', objetivo=int(name.rsplit('-', 1)[1]),
                               semilla=20261207, dominio=name.split('-')[1])
                rows.extend(self.series(stage, name, preparation, Path(spec['carpeta']), context, VARIANTS[:2]))
        return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=DEFAULT/'c3')
    parser.add_argument('--c1', type=Path, default=BASE/'campaign-20261103')
    parser.add_argument('--stage', choices=('all', *STAGES), default='all')
    parser.add_argument('--smoke', action='store_true')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--status', action='store_true')
    parser.add_argument('--task', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.task:
        frozen = TOOLS.parent
        sys.path.insert(0, str(frozen/'vendor'))
        print(json.dumps(task(read(args.task), frozen), allow_nan=False))
        return
    root = args.root.resolve()
    if not (root.is_relative_to(DEFAULT/'c3') or
            (args.smoke and root != Path('/tmp') and root.is_relative_to('/tmp'))):
        parser.error('--root debe estar bajo c3/ o, con --smoke, bajo /tmp/')
    if args.smoke and root == DEFAULT/'c3':
        root /= 'smoke'
    if args.status:
        print(json.dumps({stage: (root/f'{stage}.done.json').exists() for stage in STAGES}, indent=2))
        return
    root.mkdir(parents=True, exist_ok=True)
    with (root/'execution.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        campaign = Campaign(root, args.c1.resolve(), args.smoke, args.resume)
        frozen_driver = campaign.frozen/'tools/run_c3.py'
        if Path(__file__).resolve() != frozen_driver:
            command = [sys.executable, '-I', str(frozen_driver), '--root', str(root), '--c1',
                       str(campaign.c1), '--stage', args.stage, '--resume']
            if args.smoke:
                command.append('--smoke')
            os.execv(sys.executable, command)
        for stage in STAGES if args.stage == 'all' else (args.stage,):
            output, marker = root/f'{stage}.json', root/f'{stage}.done.json'
            if marker.exists():
                if read(marker)['sha256'] != digest(output):
                    raise ValueError(f'Resultado modificado: {stage}')
                continue
            started = perf_counter()
            save(output, campaign.run(stage))
            save(marker, dict(sha256=digest(output), pared_s=perf_counter()-started))
            print(stage, read(marker)['pared_s'], flush=True)
        if all((root/f'{stage}.done.json').exists() for stage in STAGES):
            save(root/'COMPLETADO.json', {stage: read(root/f'{stage}.done.json') for stage in STAGES})


if __name__ == '__main__':
    main()
