"""2단계 WVR BFM RL(PPO / TRPO / SAC) 커리큘럼 학습 및 공정 비교 CLI 스크립트.

실행:
    .venv\\Scripts\\python.exe -m experiments.wvr_bfm_lab.train_rl --algo trpo
    .venv\\Scripts\\python.exe -m experiments.wvr_bfm_lab.train_rl --algo sac
    .venv\\Scripts\\python.exe -m experiments.wvr_bfm_lab.train_rl --algo all --skip-train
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
from experiments.wvr_bfm_lab.rl_policy import MlpActorCritic, RlBfmPilot
from experiments.wvr_bfm_lab.rl_ppo import PpoConfig, train_ppo_curriculum
from experiments.wvr_bfm_lab.rl_sac import SacConfig, train_sac_curriculum
from experiments.wvr_bfm_lab.rl_trpo import TrpoConfig, train_trpo_curriculum
from experiments.wvr_bfm_lab.wvr_env import EpisodeSummary, PilotProtocol, WvrBfmEnv

CKPT_DIR = Path(__file__).resolve().parent / "checkpoints"
DEFAULT_CKPT = CKPT_DIR / "bfm_ppo_jang2012.npz"
TRPO_CKPT = CKPT_DIR / "bfm_trpo_jang2012.npz"
SAC_CKPT = CKPT_DIR / "bfm_sac_jang2012.npz"


class RandomTacticalPilot:
    """학습 전(초기 미학습 랜덤 가중치 MLP) 기준 비교용 파일럿."""

    def __init__(self, dyn, wez_cfg: GunWezConfig, seed: int = 0) -> None:
        self.dyn = dyn
        self.wez_cfg = wez_cfg
        pol = MlpActorCritic(seed=seed + 999)
        rng = np.random.default_rng(seed + 999)
        pol.actor_params["w3"] = rng.standard_normal(pol.actor_params["w3"].shape) * 0.8
        pol.actor_params["b3"] = rng.uniform(-0.85, 0.85, size=pol.actor_params["b3"].shape)
        self._pilot = RlBfmPilot(dyn, pol, obs_rms=None, wez_cfg=wez_cfg, deterministic=True, seed=seed)

    def reset(self) -> None:
        self._pilot.reset()

    def decide(self, own_x, tgt_x, own_health, own_ammo, dt=0.02):
        return self._pilot.decide(own_x, tgt_x, own_health, own_ammo, dt)


EVAL_CASES = [
    ("JANG | vs Level (off)", "offensive", "level", "jang_2012"),
    ("JANG | vs Orbit (off)", "offensive", "orbit", "jang_2012"),
    ("JANG | vs Evasive (neu)", "neutral", "evasive_turn", "jang_2012"),
    ("JANG | vs RuleBFM (off)", "offensive", "rule", "jang_2012"),
    ("ADT  | vs Level (off)", "offensive", "level", "darpa_adt"),
    ("ADT  | vs Orbit (off)", "offensive", "orbit", "darpa_adt"),
    ("ADT  | vs Evasive (def)", "defensive", "evasive_turn", "darpa_adt"),
]


def evaluate_all_algos(
    ckpts: dict[str, Path],
    seed: int = 100,
    max_time_s: float = 60.0,
) -> list[dict[str, object]]:
    """동일 7개 대진에서 Random / PPO / TRPO / SAC / RuleBFM 공정 비교."""
    rows: list[dict[str, object]] = []
    params = F16Params.jang_2012()

    for idx, (label, setup, opp_mode, wez_preset) in enumerate(EVAL_CASES):
        wez = GunWezConfig.jang_2012() if wez_preset == "jang_2012" else GunWezConfig.darpa_adt()

        def _make_opp(env: WvrBfmEnv) -> PilotProtocol:
            return RuleBasedBfmPilot(env.dyn, wez) if opp_mode == "rule" else BaselineOpponent(env.dyn, mode=opp_mode)

        row: dict[str, object] = {"case": label}

        env_r = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=max_time_s)
        row["random"] = env_r.run_episode(
            RandomTacticalPilot(env_r.dyn, wez, seed=seed + idx), _make_opp(env_r), setup=setup, seed=seed + idx
        )

        for name, path in ckpts.items():
            if path.exists():
                env_a = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=max_time_s)
                row[name] = env_a.run_episode(
                    RlBfmPilot.from_checkpoint(env_a.dyn, path, wez_cfg=wez, deterministic=True),
                    _make_opp(env_a),
                    setup=setup,
                    seed=seed + idx,
                )

        env_b = WvrBfmEnv(params=params, wez_cfg=wez, max_time_s=max_time_s)
        row["rule"] = env_b.run_episode(
            RuleBasedBfmPilot(env_b.dyn, wez), _make_opp(env_b), setup=setup, seed=seed + idx
        )
        rows.append(row)
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description="WVR BFM RL(PPO/TRPO/SAC) 커리큘럼 학습 및 공정 비교")
    ap.add_argument("--algo", choices=("ppo", "trpo", "sac", "all"), default="all")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--skip-train", action="store_true")
    args = ap.parse_args()

    if not args.skip_train:
        algos = ("ppo", "trpo", "sac") if args.algo == "all" else (args.algo,)
        for algo in algos:
            if algo == "ppo":
                _, _, h = train_ppo_curriculum(PpoConfig(), seed=args.seed, save_path=DEFAULT_CKPT)
                out = DEFAULT_CKPT
            elif algo == "trpo":
                _, _, h = train_trpo_curriculum(TrpoConfig(), seed=args.seed, save_path=TRPO_CKPT)
                out = TRPO_CKPT
            else:
                _, _, h = train_sac_curriculum(SacConfig(), seed=args.seed, save_path=SAC_CKPT)
                out = SAC_CKPT
            kb = out.stat().st_size / 1024.0
            print(f"[{algo.upper()} DONE] steps={h.total_env_steps}, elapsed={h.elapsed_s:.1f}s, ckpt={out.name} ({kb:.1f} KB)")
            for ph in ("phase1_basic", "phase2_tactical", "phase3_selfplay"):
                logs = [x for x in h.phase_logs if x["phase"] == ph]
                if logs:
                    last = logs[-1]
                    print(
                        f"  {ph:<16} iter={last['iter']:2d} | ret={last['mean_return']:6.1f} | "
                        f"win={last['win_rate']:.2f} | wez={last['mean_wez_s']:.2f}s | Jlam={last['mean_j_lambda']:.1f}"
                    )

    ckpts = {"ppo": DEFAULT_CKPT, "trpo": TRPO_CKPT, "sac": SAC_CKPT}
    rows = evaluate_all_algos(ckpts)

    cols = ["random"] + [k for k in ("ppo", "trpo", "sac") if ckpts[k].exists()] + ["rule"]
    print("\n=== 공정 비교 (jang_2012 기체, 60s 상한): 승/WEZ(s)/J_lambda ===")
    hdr = f"{'Case':<24} | " + " | ".join(f"{c.upper():<16}" for c in cols)
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        parts = []
        for c in cols:
            s: EpisodeSummary = r[c]  # type: ignore[assignment]
            parts.append(f"{s.winner:<4} {s.blue_wez_time_s:4.1f} {s.blue_avg_j_lambda:5.1f}")
        print(f"{r['case']:<24} | " + " | ".join(parts))

    print("\n=== 알고리즘별 집계 (7대진 평균) ===")
    for c in cols:
        sums = [r[c] for r in rows]
        wins = sum(1 for s in sums if s.winner == "blue")  # type: ignore[union-attr]
        avg_wez = float(np.mean([s.blue_wez_time_s for s in sums]))  # type: ignore[union-attr]
        avg_j = float(np.mean([s.blue_avg_j_lambda for s in sums]))  # type: ignore[union-attr]
        min_alt = min(s.blue_min_alt_m for s in sums)  # type: ignore[union-attr]
        min_spd = min(s.blue_min_speed_mps for s in sums)  # type: ignore[union-attr]
        stalls = sum(1 for s in sums if s.stalled)  # type: ignore[union-attr]
        nans = sum(1 for s in sums if s.nan_detected)  # type: ignore[union-attr]
        print(
            f"  {c.upper():<6}: wins={wins}/7 | avg_WEZ={avg_wez:4.2f}s | avg_Jlam={avg_j:5.1f} | "
            f"minAlt={min_alt:6.1f}m | minSpd={min_spd:5.1f}m/s | stalls={stalls} | NaN={nans}"
        )


if __name__ == "__main__":
    main()
