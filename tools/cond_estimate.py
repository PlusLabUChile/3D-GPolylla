"""Extremos espectrales de la matriz reducida simétrica definida positiva."""
import numpy as np
from scipy.sparse.linalg import ArpackError, LinearOperator, eigsh, splu

KAPPA_MAX_VERTICES = 64_000
TOL = 1e-6


def kappa_requested(vertices):
    return vertices <= KAPPA_MAX_VERTICES


def solve_timeout(vertices):
    if vertices <= 16_000:
        return 300
    if kappa_requested(vertices):
        return 600
    return 1800


def condition_report(matrix, estimate=True):
    report = dict(kappa=None, kappa_metodo=None, kappa_tol=None,
                  kappa_precision=None, kappa_estado='omitida')
    if not estimate:
        return report
    n = matrix.shape[0]
    if not n:
        return dict(report, kappa_estado='sin_gdl')
    if n == 1:
        if np.isfinite(matrix[0, 0]) and matrix[0, 0] > 0:
            return dict(report, kappa=1., kappa_metodo='exacta_1_gdl',
                        kappa_tol=0., kappa_precision='exacta', kappa_estado='calculada')
        return dict(report, kappa_estado='extremos_invalidos')
    report.update(kappa_metodo='eigsh_la_shift_invert_splu', kappa_tol=TOL)
    try:
        largest = eigsh(matrix, k=1, which='LA', return_eigenvectors=False,
                        tol=TOL, maxiter=300)[0]
        factor = splu(matrix.tocsc(), permc_spec='MMD_AT_PLUS_A',
                      diag_pivot_thresh=0., options={'SymmetricMode': True})
        inverse = LinearOperator(matrix.shape, matvec=factor.solve, dtype=matrix.dtype)
        smallest = eigsh(matrix, k=1, sigma=0., which='LM', OPinv=inverse,
                         return_eigenvectors=False, tol=TOL, maxiter=300)[0]
    except (ArpackError, RuntimeError, MemoryError) as exc:
        return dict(report, kappa_estado='error', kappa_causa=f'{type(exc).__name__}: {exc}')
    if not (np.isfinite(largest) and np.isfinite(smallest) and 0 < smallest <= largest):
        return dict(report, kappa_estado='extremos_invalidos')
    return dict(report, kappa=float(largest/smallest),
                kappa_precision='exacta_a_tolerancia', kappa_estado='calculada')


def condition_number(matrix):
    return condition_report(matrix)['kappa']
