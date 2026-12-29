"""2단계 WVR BFM PPO 커리큘럼 학습 및 정량 비교 CLI 스크립트.

실행:
    .venv\\Scripts\\python.exe -m experiments.wvr_bfm_lab.train_rl
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.wvr_bfm_lab.bfm_pilot import BaselineOpponent, RuleBasedBfmPilot
from experiments.wvr_bfm_lab.f16_params import F16Params
from experiments.wvr_bfm_lab.gun_wez import GunWezConfig
from experiments.wvr_bfm_lab.rl_policy import MlpActorCritic, RlBfmPilot, decode_tactical_action
from experiments.wvr_bfm_lab.rl_ppo import PpoConfig, train_ppo_curriculum
from experiments.wvr_bfm_lab.wvr_env import EpisodeSummary, PilotProtocol, WvrBfmEnv

DEFAULT_CKPT = Path(__file__).resolve().parent / "checkpoints" / "bfm_ppo_jang2012.npz"


class RandomTacticalPilot:
    """학습 전(초기 미학습 랜덤 가중치 MLP) 기준 비교용 파일럿."""

    def __init__(self, dyn, wez_cfg: GunWezConfig, seed: int = 0) -> None:
        self.dyn = dyn
        self.wez_cfg = wez_cfg
        pol = MlpActorCritic(seed=seed + 999)
        # 학습 전 무작위 출력 편향을 그대로 반영 (미학습 정책의 실제 초기 거동)
        rng = np.random.default_rng(seed + 999)
        pol.actor_params["w3"] = rng.standard_normal(pol.actor_params["w3"].shape) * 0.8
        pol.actor_params["b3"] = rng.uniform(-0.85, 0.85, size=pol.actor_params["b3"].shape)
        self._pilot = RlBfmPilot(dyn, pol, obs_rms=None, wez_cfg=wez_cfg, deterministic=True, seed=seed)

    def reset(self) -> None:
        self._pilot.reset()

    def decide(self, own_x, tgt_x, own_health, own_ammo, dt=0.02):
        return self._pilot.decide(own_x, tgt_x, own_health, own_ammo, dt)


def evaluate_pilots(
    ckpt_path: Path,
    seed: int = 100,
    max_time_s: float = 60.0,
) -> list[dict[str, object]]:
    """학습 전(Random) vs 학습 후(RlBfmPilot) vs RuleBasedBfmPilot 정량 비교."""
    cases = [
        ("JANG | vs Level (off)", "offensive", "level", "jang_2012"),
        ("JANG | vs Orbit (off)", "offensive", "orbit", "jang_2012"),
        ("JANG | vs Evasive (neu)", "neutral", "evasive_turn", "jang_2012"),
        ("JANG | vs RuleBFM (off)", "offensive", "rule", "jang_2012"),
        ("ADT  | vs Level (off)", "offensive", "level", "darpa_adt"),
        ("ADT  | vs Orbit (off)", "offensive", "orbit", "darpa_adt"),
        ("ADT  | vs Evasive (def)", "defensive", "evasive_turn", "darpa_adt"),
    ]

    rows: list[dict[str, object]] = []
    for idx, (label, setup, opp_mode, wez_preset) in enumerate(cases):
        params = F16Params.jang_2012()
        wez = GunWezConfig.jang_2012() if wez_preset == "jang_2012" else GunWezConfig.darpa_adt()

        def _make_opp(env: WvrBfmEnv) -> PilotProtocol:
            if opp_mode == "rule":
                return RuleBasedBfmPilot(env.dyn, wez)
            return BaselineOpponent(env.dyn, mode=opp_mode)

        env_r = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=max_time_s)
        s_rand: EpisodeSummary = env_r.run_episode(
            RandomTacticalPilot(env_r.dyn, wez, seed=seed + idx), _make_opp(env_r), setup=setup, seed=seed + idx
        )

        env_rl = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=max_time_s)
        s_rl: EpisodeSummary = env_rl.run_episode(
            RlBfmPilot.from_npz(env_rl.dyn, ckpt_path, wez_cfg=wez, deterministic=True),
            _make_opp(env_rl),
            setup=setup,
            seed=seed + idx,
        )

        env_b = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=max_time_s)
        s_rule: EpisodeSummary = env_b.run_episode(
            RuleBasedBfmPilot(env_b.dyn, wez), _make_opp(env_b), setup=setup, seed=seed + idx
        )

        rows.append({
            "case": label,
            "rand": s_rand,
            "rl": s_rl,
            "rule": s_rule,
        })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description="WVR BFM PPO 커리큘럼 학습 및 평가")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", type=Path, default=DEFAULT_CKPT)
    ap.add_argument("--skip-train", action="store_true")
    args = ap.parse_args()

    if not args.skip_train:
        cfg = PpoConfig()
        _, _, hist = train_ppo_curriculum(cfg, seed=args.seed, save_path=args.out)
        size_kb = args.out.stat().st_size / 1024.0
        print(
            f"[TRAIN DONE] steps={hist.total_env_steps}, elapsed={hist.elapsed_s:.1f}s, "
            f"ckpt={args.out} ({size_kb:.1f} KB)"
        )
        for ph in ("phase1_basic", "phase2_tactical", "phase3_selfplay"):
            logs = [x for x in hist.phase_logs if x["phase"] == ph]
            if logs:
                last = logs[-1]
                print(
                    f"  {ph:<16} last_iter={last['iter']:2d} | ret={last['mean_return']:6.1f} | "
                    f"win={last['win_rate']:.2f} | wez={last['mean_wez_s']:.2f}s | Jlam={last['mean_j_lambda']:.1f}"
                )

    rows = evaluate_pilots(args.out)
    print("\n=== 정량 비교: 학습 전(Random) vs 학습 후(RL PPO) vs 규칙 BFM ===")
    hdr = (
        f"{'Case':<25} | {'Random (W/WEZ/J)':<18} | {'RL PPO (W/WEZ/J)':<18} | "
        f"{'RuleBFM (W/WEZ/J)':<18} | {'RL MinAlt':>9}"
    )
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        sr: EpisodeSummary = r["rand"]  # type: ignore[assignment]
        sp: EpisodeSummary = r["rl"]    # type: ignore[assignment]
        sb: EpisodeSummary = r["rule"]  # type: ignore[assignment]
        print(
            f"{r['case']:<25} | "
            f"{sr.winner:<4} {sr.blue_wez_time_s:4.1f}s {sr.blue_avg_j_lambda:5.1f} | "
            f"{sp.winner:<4} {sp.blue_wez_time_s:4.1f}s {sp.blue_avg_j_lambda:5.1f} | "
            f"{sb.winner:<4} {sb.blue_wez_time_s:4.1f}s {sb.blue_avg_j_lambda:5.1f} | "
            f"{sp.blue_min_alt_m:9.1f}"
        )


if __name__ == "__main__":
    main()
