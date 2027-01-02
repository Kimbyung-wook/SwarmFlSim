"""WVR/BVR 몬테카를로 평가 공통 통계 유틸리티 (`eval_utils.py`).

- `wilson_ci95(k, n)`: 이항 비율(승률·생존률·MAC률)의 Wilson 95% 신뢰구간 [p, lo, hi] 산출.
- `mean_std_ci95(values)`: 연속 지표(WEZ 시간·교전 시간·점수)의 평균·표준편차·95% 신뢰구간 산출.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

_Z95 = 1.959963984540054


def wilson_ci95(k: int, n: int) -> tuple[float, float, float]:
    """이항 성공 횟수 `k` / 전체 시행 `n`의 Wilson 95% 신뢰구간 `(p, lo, hi)`를 반환한다."""
    if n <= 0:
        return 0.0, 0.0, 0.0
    p = k / n
    z2 = _Z95 * _Z95
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (_Z95 * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    return p, max(0.0, center - half), min(1.0, center + half)


def mean_std_ci95(values: Sequence[float]) -> tuple[float, float, float, float]:
    """표본 시퀀스의 `(mean, std, lo95, hi95)`를 반환한다."""
    n = len(values)
    if n == 0:
        return 0.0, 0.0, 0.0, 0.0
    mean = sum(values) / n
    if n == 1:
        return mean, 0.0, mean, mean
    var = sum((x - mean) ** 2 for x in values) / (n - 1)
    std = math.sqrt(max(0.0, var))
    half = _Z95 * std / math.sqrt(n)
    return mean, std, mean - half, mean + half
