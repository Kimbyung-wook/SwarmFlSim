"""MA 공용 부품 패키지 (`swarm_algorithms.common`).

기존 `common.py`의 모든 심볼을 `_legacy`에서 100% 하위 호환 재노출하며,
신규 A-GRA L1 공통 헬퍼(`l1_helpers.py`)를 통합 제공한다.
"""

from ._legacy import *  # noqa: F401, F403
from .l1_helpers import (
    bearing_dist_m,
    is_in_no_strike,
    make_hsa_cmd,
    nav_to_ned_pos_vel,
    now_s,
    now_us,
    p2p_decode_json,
    p2p_encode_json,
    wez_front_range_m,
)
