"""Estimación de κ₂ para una matriz simétrica definida positiva."""
from scipy.sparse.linalg import ArpackNoConvergence, eigsh


def condition_number(matrix, limit=100_000):
    n = matrix.shape[0]
    if n == 0 or n > limit:
        return None
    if n == 1:
        return 1.0 if matrix[0, 0] > 0 else None
    try:
        smallest = eigsh(matrix, k=1, which='SA', return_eigenvectors=False, tol=1e-6)[0]
        largest = eigsh(matrix, k=1, which='LA', return_eigenvectors=False, tol=1e-6)[0]
    except ArpackNoConvergence:
        return None
    return float(largest/smallest) if smallest > 0 else None
