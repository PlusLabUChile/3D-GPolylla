"""Contrasta pertenencias Face con el oráculo archivado y registra V0."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from evaluate import load_mesh
from run_baseline import run
from validate_vem_mesh import audit


def canonical(membership):
    mapping = {}
    return [mapping.setdefault(int(owner), len(mapping)) for owner in membership]


def diagnose(c1, exe, output, reference=None):
    reference = reference or c1/'frozen/oracle'
    if not (reference/'PolyllaFace.py').exists():
        reference = c1/'runs/random_1000_s1/edge/oracle'
    output.mkdir(parents=True, exist_ok=True)
    for folder in sorted((c1/'meshes').iterdir()):
        if len(folder.name.split('_')) != 3 or folder.name.split('_')[1] not in ('500', '1000'):
            continue
        node, ele = (folder/f'input.1.{extension}' for extension in ('node', 'ele'))
        if not ele.exists():
            continue
        points, tets, _ = load_mesh(node, ele)
        for variant in ('face-area-repair', 'face-incircle-repair', 'edge'):
            prefix = output/f'{folder.name}-{variant}'
            row = dict(malla=folder.name, variante=variant)
            memberships = {}
            for engine in ('cpp', 'oracle') if variant != 'edge' else ('oracle',):
                try:
                    if engine == 'cpp':
                        call = subprocess.run([exe, node, ele, variant, prefix], capture_output=True,
                                              text=True, timeout=120)
                        if call.returncode:
                            raise ValueError(call.stderr or call.stdout)
                        membership = prefix.with_suffix('.membership')
                    else:
                        membership = prefix.with_suffix('.oracle')
                        run(node, ele, variant, membership, reference, output/'oracle')
                    ids = np.loadtxt(membership, dtype=int, ndmin=1)
                    memberships[engine] = canonical(ids)
                    _, row[engine] = audit(points, tets, ids)
                except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
                    row[engine] = dict(causa=str(exc).strip())
            if len(memberships) == 2:
                row['iguales'] = memberships['cpp'] == memberships['oracle']
            yield row


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('c1', 'exe', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(list(diagnose(args.c1, args.exe, args.output)), indent=2))
