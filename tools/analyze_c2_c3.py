"""Estadística prerregistrada sobre resultados exportados de C2 y C3."""
import argparse
from collections import Counter, defaultdict
import csv
import json
import os
from pathlib import Path
import re
import sys

import numpy as np
from scipy.stats import binomtest, linregress, spearmanr, t

if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

OUTCOMES = ('l2', 'h1', 'linf', 'kappa')
SEED = 20261207


def valid(value):
    return isinstance(value, (int, float)) and np.isfinite(value)


def bootstrap(values, clusters=None, replicates=10000, statistic=np.median):
    values = np.asarray(values, dtype=float)
    rng = np.random.default_rng(SEED)
    if clusters is None or len(set(clusters)) == len(values):
        samples = rng.choice(values, (replicates, len(values)))
        estimates = statistic(samples, axis=1)
    else:
        groups = defaultdict(list)
        for value, cluster in zip(values, clusters):
            groups[cluster].append(value)
        groups = list(groups.values())
        estimates = [statistic(np.concatenate([groups[i] for i in ids]))
                   for ids in rng.integers(len(groups), size=(replicates, len(groups)))]
    return list(map(float, np.quantile(estimates, (.025, .975))))


def holm(pvalues):
    order = sorted(range(len(pvalues)), key=pvalues.__getitem__)
    adjusted = [0.]*len(order)
    previous = 0.
    for rank, i in enumerate(order):
        previous = min(1., max(previous, (len(order)-rank)*pvalues[i]))
        adjusted[i] = previous
    return adjusted


def pareto(rows, x, y):
    ordered = sorted((r for r in rows if valid(r.get(x)) and valid(r.get(y))),
                     key=lambda r: (r[x], r[y]))
    frontier, best = [], float('inf')
    for row in ordered:
        if row[y] < best:
            best = row[y]
            frontier.append(row)
        elif frontier and (row[x], row[y]) == (frontier[-1][x], best):
            frontier.append(row)
    return frontier


def cost_rows(rows):
    groups = defaultdict(list)
    for r in rows:
        fields = ('mallado_s', 'aglomeracion_s', 'ensamblaje_s', 'solucion_s')
        if r.get('estado') != 'resuelto' or r.get('calentamiento') or not all(valid(r.get(k)) for k in fields):
            continue
        started = {**r, 'tiempo_total_s': sum(r[k] for k in fields),
                   'rss_total_kib': max(r.get('rss_kib', 0), r.get('mallado_rss_kib', 0),
                                         r.get('aglomeracion_rss_kib', 0)),
                   'rss_mallado_disponible': 'mallado_rss_kib' in r}
        groups[tuple(r.get(k) for k in ('malla', 'variante', 'solver', 'dominio'))].append(started)
    for group in groups.values():
        hashes = {json.dumps(r['sha256_malla'], sort_keys=True) for r in group if r.get('sha256_malla')}
        result = {**group[0], 'mediciones': len(group), 'mallas_distintas': len(hashes) or None}
        for metric in ('tiempo_total_s', 'rss_total_kib', *fields, 'l2', 'h1', 'vertices'):
            if not all(valid(r.get(metric)) for r in group):
                continue
            result[metric] = float(np.median([r[metric] for r in group]))
        yield result


def normalize(row, experiment):
    match = re.fullmatch(r'(\w+)_(\d+)_s(\d+)', row.get('malla', ''))
    context = dict(zip(('familia', 'objetivo', 'semilla'),
                       (match[1], int(match[2]), int(match[3])))) if match else {}
    return dict(dominio='cubo', **context) | row | {'experimento': experiment}


def first_solutions(rows):
    """Reserva las repeticiones de mallado y solución para el análisis de costo."""
    return [r for r in rows if r.get('estado') == 'resuelto' and r.get('repeticion', 0) == 0]


def rate_rows(rows):
    groups = defaultdict(list)
    for r in rows:
        key = tuple(r.get(k) for k in ('experimento', 'familia', 'epsilon', 'semilla', 'variante', 'solver'))
        if r['dominio'] == 'cubo':
            groups[key].append(r)
    for (experiment, family, eps, seed, variant, solver), group in groups.items():
        for metric in ('l2', 'h1', 'linf'):
            xy = [(r['h'], r[metric]) for r in group if valid(r.get('h')) and r['h'] > 0
                  and r.get('gdl') != 0 and valid(r.get(metric)) and r[metric] > 0]
            if len(xy) < 3 or len({x for x, _ in xy}) < 2:
                continue
            fit = linregress(*np.log(xy).T)
            delta = t.ppf(.975, len(xy)-2)*fit.stderr
            yield dict(experimento=experiment, familia=family, epsilon=eps, semilla=seed,
                       variante=variant, solver=solver, metrica=metric, n=len(xy), tasa=fit.slope,
                       inferior=fit.slope-delta, superior=fit.slope+delta, exploratorio=len(xy) != 5)


def contrast_rows(rows, wave):
    index = {(r['experimento'], r['malla'], r['variante'], r['solver']): r for r in rows}
    groups = defaultdict(list)
    for r in [*rows, *wave]:
        if r['variante'] != 'cavity-ascending':
            continue
        exp, name, solver = (r[k] for k in ('experimento', 'malla', 'solver'))
        if exp == 'v7':
            candidates = [('HV7', 'tetraedros', solver, 'dt_conservador', 1.)]
        else:
            candidates = []
            if exp in ('v2', 'v5'):
                candidates += [('HV2', 'tetraedros', 'p1', m, 1.25) for m in ('l2', 'h1')]
            if exp == 'v3':
                candidates.append(('HV3', 'tetraedros', solver, 'kappa', 1.))
            if exp in ('v2', 'v3'):
                candidates += [('HV4', v, solver, m, 0.) for v in ('face-area-repair', 'face-incircle-repair')
                               for m in ('l2', 'h1', 'kappa')]
            candidates += [('exploratorio', v, solver, m, 1.) for v in ('edge', 'pairs', 'tetraedros')
                           for m in ('l2', 'h1', 'kappa')]
        for hyp, other, reference_solver, metric, threshold in candidates:
            ref = index.get((exp, name, other, reference_solver))
            if ref is None or (exp != 'v7' and (r.get('vertices') != ref.get('vertices')
                                                or r.get('gdl') != ref.get('gdl')
                                                or r.get('gdl') == 0)):
                continue
            a, b = r.get(metric), ref.get(metric)
            if not valid(a) or not valid(b) or not b:
                continue
            family = r.get('familia')
            key = hyp, exp, family, r.get('epsilon'), solver, other, metric, threshold
            groups[key].append((a/b, a-b, r['dominio'] if family == 'thingi' else name))
    output = []
    for key, data in groups.items():
        hyp, exp, family, eps, solver, other, metric, threshold = key
        ratios, differences, clusters = zip(*data)
        values = np.array(differences if hyp == 'HV4' else ratios)
        lo, hi = bootstrap(values, clusters)
        rs_lo, rs_hi = (bootstrap(ratios, clusters) if hyp == 'HV4' else (lo, hi))
        signs = defaultdict(list)
        for v, cluster in zip(values, clusters):
            signs[cluster].append(v-threshold)
        deltas = np.array([np.median(group) for group in signs.values()])
        n = int(np.count_nonzero(deltas))
        p = binomtest(int((deltas < 0).sum()), n, alternative='two-sided' if hyp == 'HV4' else 'greater').pvalue if n else 1.
        output.append(dict(hipotesis=hyp, experimento=exp, familia=family, epsilon=eps, solver=solver,
                           referencia=other, metrica=metric, umbral=threshold, n=len(values),
                           clusters=len(signs), empates=len(signs)-n, mediana=float(np.median(values)),
                           inferior=lo, superior=hi, razon=float(np.median(ratios)), razon_inferior=rs_lo,
                           razon_superior=rs_hi, p=p if hyp in ('HV2', 'HV3', 'HV4') else None))
    for hyp in ('HV2', 'HV3', 'HV4'):
        primary = [r for r in output if r['hipotesis'] == hyp and r['solver'] == 'polydim'
                   and (hyp != 'HV3' or r['familia'] == 'random')]
        for row, p in zip(primary, holm([r['p'] for r in primary])):
            row['p_holm'] = p
    return output


def correlations(rows):
    groups = defaultdict(list)
    for r in rows:
        for family, level in {(None, None), (r.get('familia'), None),
                              (r.get('familia'), r.get('objetivo'))}:
            groups[r.get('solver'), family, level].append(r)
    for (solver, family, level), group in groups.items():
        for indicator in ('rho_triangles', 'rho_merged', 'rho1', 'rho2', 'rho3',
                          'kernel_fraction_lower', 'kernel_fraction_upper', 'kernel_fraction_median'):
            for outcome in OUTCOMES:
                pairs = [(r[indicator], r[outcome]) for r in group
                         if valid(r.get(indicator)) and valid(r.get(outcome))]
                if len(pairs) >= 3 and all(len(set(values)) > 1 for values in zip(*pairs)):
                    fit = spearmanr(*zip(*pairs))
                    yield dict(solver=solver, familia=family, objetivo=level, indicador=indicator,
                               metrica=outcome, n=len(pairs), rho=float(fit.statistic), p=float(fit.pvalue))


def geometry(rows):
    index = {(r['malla'], r['variante']): r for r in rows}
    groups = defaultdict(list)
    for (name, variant), row in index.items():
        old = index.get((name, variant+'-legacy'))
        if old is not None:
            groups[variant, row.get('familia')].append(
                int(row['malla_valida'])-int(old['malla_valida']))
    for (variant, family), deltas in groups.items():
        lo, hi = bootstrap(deltas, statistic=np.mean)
        yield dict(variante=variant, familia=family, n=len(deltas), ganadas=deltas.count(1),
                   perdidas=deltas.count(-1), sin_cambio=deltas.count(0), inferior=lo, superior=hi,
                   diferencia_media=float(np.mean(deltas)), diferencia_mediana=float(np.median(deltas)))


def geometry_effects(quality, timing):
    index = {(r['mesh']['name'], r['variant']): r for r in quality if r.get('quality')}
    groups = defaultdict(list)
    for (name, variant), row in index.items():
        ref = index.get((name, variant+'-legacy'))
        if ref is None:
            continue
        for metric in ('reduction', 'kernel_fraction_lower', 'kernel_fraction_upper'):
            a, b = (record['quality'].get(metric) for record in (row, ref))
            if valid(a) and valid(b):
                groups['diferencia', row['mesh'].get('family'), None, variant, metric].append(a-b)
    index = {(r['family'], r['n'], r['repetition'], r['variant']): r for r in timing
             if r.get('status') == 'complete' and r['repetition'] >= 0}
    for (family, size, repetition, variant), row in index.items():
        ref = index.get((family, size, repetition, variant+'-legacy'))
        if ref is None:
            continue
        for metric in ('algorithm_ms', 'total_ms', 'rss_kib'):
            a, b = row.get(metric), ref.get(metric)
            if valid(a) and valid(b) and b > 0:
                groups['razon', family, size, variant, metric].append(a/b)
    for (effect, family, size, variant, metric), values in groups.items():
        lo, hi = bootstrap(values)
        yield dict(efecto=effect, familia=family, objetivo=size, variante=variant, metrica=metric,
                   n=len(values), mediana=float(np.median(values)), inferior=lo, superior=hi)


def load_rows(root, name):
    path = root/f'{name}.json'
    if not path.is_file():
        return []
    rows = json.loads(path.read_text())
    if isinstance(rows, list):
        return rows
    for key in ('filas', 'rows', 'reports', 'mallas'):
        if isinstance(rows.get(key), list):
            return rows[key]
    return []


def write_tables(output, tables):
    for name, rows in tables.items():
        (output/f'{name}.json').write_text(json.dumps(rows, indent=2, ensure_ascii=False, allow_nan=False)+'\n')
        fields = list(dict.fromkeys(key for row in rows for key in row))
        with (output/f'{name}.csv').open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fields)
            writer.writeheader()
            writer.writerows(rows)


def figures(output, rows, costs):
    vendor = Path(__file__).resolve().parents[2]/'ext/matplotlib-c3/site'
    if vendor.is_dir():
        sys.path.append(str(vendor))
    cache = vendor.parent/'cache' if vendor.is_dir() else output/'.matplotlib'
    os.environ.setdefault('MPLCONFIGDIR', str(cache))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    groups = defaultdict(list)
    for row in rows:
        groups[row['dominio']].append(row)
    for domain, group in groups.items():
        fig, axes = plt.subplots(1, 3, figsize=(12, 4), layout='constrained')
        domain_costs = [r for r in costs if r['dominio'] == domain]
        for ax, x, xlabel, data in zip(axes, ('vertices', 'tiempo_total_s', 'rss_total_kib'),
                                       ('GDL totales', 'Tiempo total (s)', 'RSS máximo (KiB)'),
                                       (group, domain_costs, domain_costs)):
            series = defaultdict(list)
            for r in data:
                if valid(r.get(x)) and r[x] > 0 and valid(r.get('l2')) and r['l2'] > 0:
                    series[r['variante']].append((r[x], r['l2']))
            for label, values in sorted(series.items()):
                ax.loglog(*zip(*sorted(values)), '.', label=label)
            for solver in sorted({r['solver'] for r in data}):
                front = pareto([r for r in data if r['solver'] in (solver, 'p1')], x, 'l2')
                front = [(r[x], r['l2']) for r in front if r[x] > 0 and r['l2'] > 0]
                if len(front) >= 2:
                    ax.loglog(*zip(*front), color='0.2', linewidth=.7, alpha=.5)
            if series and ax is axes[0]:
                ax.legend(fontsize=6)
            ax.set(xlabel=xlabel, ylabel='Error relativo L²')
        stem = re.sub(r'[^\w-]', '_', domain)
        for extension in ('pdf', 'png'):
            fig.savefig(output/f'{stem}.{extension}', dpi=160)
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--c3', required=True, type=Path)
    parser.add_argument('--c2-export', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    rows = [normalize(r, stage) for stage in ('v2-polylla', 'v2-voro', 'v3', 'v5')
            for r in load_rows(args.c3, stage)]
    wave = [normalize(r, 'v7') for r in load_rows(args.c3, 'v7') if valid(r.get('dt_conservador'))]
    gates, geometric_quality, geometric_timing, indicator_rows = [], [], [], []
    cost_path = args.c3/'v6-total.json'
    cost_data = json.loads(cost_path.read_text()) if cost_path.is_file() else {}
    if isinstance(cost_data, dict):
        rows.extend(normalize(r, 'v6-total') for r in cost_data.get('mediciones', [])
                    if re.fullmatch(r'(random|poisson|grid|quality)-\d+-\d+', r.get('malla', '')))
    if args.c2_export:
        if 'c2' in args.c2_export.resolve().parts:
            parser.error('Use una exportación independiente de C2')
        rows.extend(normalize(r, 'v2') for r in load_rows(args.c2_export, 'v2'))
        gates = load_rows(args.c2_export, 'v0-mallas')
        geometric_quality = [*load_rows(args.c2_export, 'e1-e2'), *load_rows(args.c2_export, 'e4')]
        geometric_timing = load_rows(args.c2_export, 'e5')
        indicator_rows = load_rows(args.c2_export, 'v4-mallas')
        pairs = args.c2_export/'v4-pares.json'
        if pairs.is_file():
            raw = json.loads(pairs.read_text())
            indicator_rows.extend(normalize(r, 'v2') for group in raw['grupos'].values() for r in group)
    costs = list(cost_rows(rows))
    failures = Counter((r['experimento'], r.get('variante'), r.get('solver'), r.get('estado'),
                        r.get('etapa'), str(r.get('causas', r.get('causa', '')))) for r in rows)
    rows = first_solutions(rows)
    frontiers = []
    for domain in sorted({r['dominio'] for r in rows}):
        for x in ('vertices', 'tiempo_total_s', 'rss_total_kib'):
            data = rows if x == 'vertices' else costs
            for solver in sorted({r['solver'] for r in data}-{'p1'} or {'p1'}):
                for outcome in ('l2', 'h1'):
                    frontiers.extend(dict(r, eje=x, resultado=outcome, solver_vem=solver) for r in pareto(
                        [r for r in data if r['dominio'] == domain and r['solver'] in (solver, 'p1')],
                        x, outcome))
    args.output.mkdir(parents=True, exist_ok=True)
    tables = dict(tasas=list(rate_rows(rows)), contrastes=contrast_rows(rows+wave, wave),
                  spearman=list(correlations([*rows, *indicator_rows])), pareto=frontiers,
                  costos=costs, geometria=list(geometry(gates)),
                  efectos_geometricos=list(geometry_effects(geometric_quality, geometric_timing)),
                  cobertura=[dict(experimento=e, variante=v, solver=s, estado=status,
                                  etapa=stage, causa=cause, n=n)
                             for (e, v, s, status, stage, cause), n in failures.items()])
    write_tables(args.output, tables)
    figures(args.output, rows, costs)


if __name__ == '__main__':
    main()
