#!/usr/bin/env python3
"""Genera los resúmenes compactos del lote VEM con terminadores LF."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re

import numpy as np

NORMS = ('l2', 'h1', 'linf')


def read_reports(directory, pattern):
    return [json.loads(path.read_text()) for path in sorted(directory.glob(pattern))]


def write_csv(path, records):
    fields = list(dict.fromkeys(key for record in records for key in record))
    with path.open('w', newline='') as output:
        writer = csv.DictWriter(output, fieldnames=fields, lineterminator='\n')
        writer.writeheader()
        writer.writerows(records)


def base_series(archive):
    return re.sub(r'(?<=poisson)[12]$|(?<=random)[12]$|(?<=bcl)[12]$', '', archive)


def v1_results(data, output):
    groups = defaultdict(list)
    meshes = defaultdict(dict)
    rows = []
    for report in read_reports(data, '*/*.json'):
        row = dict(report)
        patch = row.pop('parche', None)
        if patch:
            row['estado'] = 'resuelto'
            for key in (*NORMS, 'error_nodal_max'):
                row[f'parche_{key}'] = patch[key]
            meshes[report['serie'], report['nivel']][report['solver']] = report
        groups[base_series(report['serie']), report['solver']].append(row)
        rows.append(row)
    comparison = []
    discrepancies = defaultdict(list)
    for (series, level), solvers in sorted(meshes.items()):
        if len(solvers) != 2:
            continue
        row = dict(serie=series, nivel=level, vertices=solvers['builtin']['vertices'])
        for norm in NORMS:
            a, b = solvers['builtin'][norm], solvers['polydim'][norm]
            row[f'diferencia_relativa_{norm}'] = abs(b-a)/a
        discrepancies[base_series(series)].append(row)
        comparison.append(row)
    rates = []
    for (series, solver), observations in sorted(groups.items()):
        valid = [row for row in observations if row['estado'] == 'resuelto']
        row = dict(serie=series, solver=solver, ejecutados=len(observations), resueltos=len(valid))
        if len(valid) >= 2:
            h = np.array([record['vertices']**(-1/3) for record in valid])
            for norm in NORMS:
                row[f'tasa_{norm}'] = np.polyfit(np.log(h), np.log([record[norm] for record in valid]), 1)[0]
            row['parche_nodal_max'] = max(record['parche_error_nodal_max'] for record in valid)
            row['parche_h1_max'] = max(record['parche_h1'] for record in valid)
        if discrepancies[series]:
            for norm in NORMS:
                differences = [d[f'diferencia_relativa_{norm}'] for d in discrepancies[series]]
                row[f'diferencia_mediana_{norm}'] = np.median(differences)
                row[f'diferencia_maxima_{norm}'] = max(differences)
        rates.append(row)
    write_csv(output/'v1-completo-mallas.csv', rows)
    write_csv(output/'v1-completo-tasas.csv', rates)
    write_csv(output/'v1-comparacion-solvers.csv', comparison)


def v2_results(data, output):
    rows, groups = [], defaultdict(list)
    for report in read_reports(data, '*/*.json'):
        if 'solver' not in report:
            continue
        row = dict(report, causas=json.dumps(report.get('causas', {}), ensure_ascii=False))
        if 'uncovered' in row.get('causa', '').lower():
            row['causa'] = 'La reparación dejó tetraedros sin cubrir'
        rows.append(row)
        if report['estado'] == 'resuelto':
            family = report['malla'].split('_')[0]
            groups[family, report['variante'], report['solver']].append(report)
    predictions = []
    for (family, variant, solver), measured in sorted(groups.items()):
        if len(measured) != 2:
            continue
        a, b = sorted(measured, key=lambda row: row['vertices'])
        for target in (16_000, 64_000, 256_000):
            row = dict(familia=family, variante=variant, solver=solver, vertices=target)
            for name in ('ensamblaje_s', 'solucion_s', 'posproceso_s'):
                exponent = np.log(b[name]/a[name])/np.log(b['vertices']/a['vertices'])
                row[name] = b[name]*(target/b['vertices'])**exponent
            row['total_sin_kappa_s'] = sum(row[key] for key in ('ensamblaje_s', 'solucion_s', 'posproceso_s'))
            slope = (b['rss_kib']-a['rss_kib'])/(b['vertices']-a['vertices'])
            row['rss_kib'] = b['rss_kib'] + max(0., slope)*(target-b['vertices'])
            predictions.append(row)
    write_csv(output/'v2-piloto.csv', rows)
    write_csv(output/'v2-extrapolacion.csv', predictions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('datos', type=Path)
    parser.add_argument('resultados', type=Path)
    args = parser.parse_args()
    args.resultados.mkdir(parents=True, exist_ok=True)
    v1_results(args.datos/'v1', args.resultados)
    v2_results(args.datos/'v2', args.resultados)


if __name__ == '__main__':
    main()
