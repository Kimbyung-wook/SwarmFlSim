"""1:1 F-16 WVR BFM 교전 벤치마크 데모 실행기 (`nasa_tp1538_approx` + `jang_2012` 프리셋).

실행:
    .venv\\Scripts\\python.exe -m experiments.wvr_bfm_lab.run_bfm_demo
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.wvr_bfm_lab.bfm_pilot import BaselineOpponent, RuleBasedBfmPilot
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig
from experiments.wvr_bfm_lab.wvr_env import EpisodeSummary, WvrBfmEnv


def run_benchmark_suite(seed: int = 42, max_time_s: float = 90.0) -> list[tuple[str, EpisodeSummary]]:
    """규칙 기반 BFM vs 기준 상대기(3종) 및 자가대전 벤치마크를 실행한다."""
    results: list[tuple[str, EpisodeSummary]] = []
    cases: list[tuple[str, str, str, str, str]] = [
        # (label, setup, opp_mode, airframe_preset, wez_preset)
        ("ADT  | RuleBFM vs Level (off)", "offensive", "level", "nasa_tp1538_approx", "darpa_adt"),
        ("ADT  | RuleBFM vs Orbit (off)", "offensive", "orbit", "nasa_tp1538_approx", "darpa_adt"),
        ("ADT  | RuleBFM vs Evasive (neu)", "neutral", "evasive_turn", "nasa_tp1538_approx", "darpa_adt"),
        ("ADT  | RuleBFM vs Evasive (def)", "defensive", "evasive_turn", "nasa_tp1538_approx", "darpa_adt"),
        ("ADT  | RuleBFM vs RuleBFM (neu)", "neutral", "self", "nasa_tp1538_approx", "darpa_adt"),
        ("JANG | RuleBFM vs Level (off)", "offensive", "level", "jang_2012", "jang_2012"),
        ("JANG | RuleBFM vs Orbit (off)", "offensive", "orbit", "jang_2012", "jang_2012"),
        ("JANG | RuleBFM vs Evasive (neu)", "neutral", "evasive_turn", "jang_2012", "jang_2012"),
        ("JANG | RuleBFM vs RuleBFM (off)", "offensive", "self", "jang_2012", "jang_2012"),
    ]

    for idx, (label, setup, opp_mode, af_preset, wez_preset) in enumerate(cases):
        params = F16Params.jang_2012() if af_preset == "jang_2012" else F16Params.nasa_tp1538_approx()
        wez = GunWezConfig.jang_2012() if wez_preset == "jang_2012" else GunWezConfig.darpa_adt()
        env = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=max_time_s)
        blue = RuleBasedBfmPilot(env.dyn, env.wez_cfg)
        red = (
            RuleBasedBfmPilot(env.dyn, env.wez_cfg)
            if opp_mode == "self"
            else BaselineOpponent(env.dyn, mode=opp_mode)
        )
        summary = env.run_episode(blue, red, setup=setup, seed=seed + idx)
        results.append((label, summary))
    return results


def main() -> None:
    results = run_benchmark_suite()
    header = (
        f"{'Case':<32} | {'Winner':<6} | {'Reason':<14} | {'Dur(s)':>6} | "
        f"{'B_HP':>5} | {'R_HP':>5} | {'B_WEZ':>5} | {'B_Jlam':>6} | {'MinAlt(m)':>9}"
    )
    print(header)
    print("-" * len(header))
    for label, s in results:
        min_alt = min(s.blue_min_alt_m, s.red_min_alt_m)
        print(
            f"{label:<32} | {s.winner:<6} | {s.reason:<14} | {s.duration_s:6.1f} | "
            f"{s.blue_health:5.2f} | {s.red_health:5.2f} | {s.blue_wez_time_s:5.2f} | "
            f"{s.blue_avg_j_lambda:6.1f} | {min_alt:9.1f}"
        )


if __name__ == "__main__":
    main()
