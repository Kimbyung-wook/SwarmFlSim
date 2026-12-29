"""경량 5-DoF F-16 · 기총 WEZ · 규칙 기반 BFM 실험실 (1단계 독립 실험 패키지).

docs/67_dof5_f16_design.md 및 docs/68_f16_bfm_wvr_research.md 기반.
"""

from .bfm_pilot import BaselineOpponent, BfmState, RuleBasedBfmPilot
from .dof5_f16 import F16Dof5Dynamics, isa_atmosphere
from .f16_params import F16Params
from .gnc_5dof import F16GncController, GncCommand
from .gun_wez import GunWezConfig, GunWezModel, WvrGeometry, compute_wvr_geometry
from .rl_policy import MlpActorCritic, RlBfmPilot, RunningMeanStd
from .wvr_env import WvrBfmEnv

__all__ = [
    "BaselineOpponent",
    "BfmState",
    "F16Dof5Dynamics",
    "F16GncController",
    "F16Params",
    "GncCommand",
    "GunWezConfig",
    "GunWezModel",
    "MlpActorCritic",
    "RlBfmPilot",
    "RuleBasedBfmPilot",
    "RunningMeanStd",
    "WvrBfmEnv",
    "WvrGeometry",
    "compute_wvr_geometry",
    "isa_atmosphere",
]
