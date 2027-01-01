"""1:1 WVR 교전 시뮬레이터 및 Gymnasium 호환 경량 RL 환경 (`WvrBfmEnv`).

외부 ``gymnasium`` 패키지 없이도 ``reset(seed, options)`` / ``step(action)`` 규약을
그대로 제공해 1단계 규칙 기반 BFM 검증과 2단계 RL 학습에 모두 즉시 사용할 수 있다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

from .bfm_pilot import BaselineOpponent, RuleBasedBfmPilot
from .dof5_f16 import ALT, F16Dof5Dynamics, QW, QZ, STATE_SIZE, VA, X_E, X_N, euler_to_quat, wind_euler
from .f16_params import F16Params
from .gnc_5dof import F16GncController, GncCommand
from .gun_wez import GunWezConfig, GunWezModel, compute_wvr_geometry

DEG2RAD = math.pi / 180.0


class PilotProtocol(Protocol):
    def reset(self) -> None: ...
    def decide(
        self, own_x: np.ndarray, tgt_x: np.ndarray, own_health: float, own_ammo: float, dt: float = 0.02
    ) -> tuple[GncCommand, bool, dict[str, object]]: ...


@dataclass(frozen=True)
class EpisodeSummary:
    """1:1 WVR 교전 에피소드 결과 요약."""

    setup: str
    winner: str  # "blue" | "red" | "draw"
    reason: str
    duration_s: float
    steps: int
    blue_health: float
    red_health: float
    blue_wez_time_s: float
    red_wez_time_s: float
    blue_min_alt_m: float
    red_min_alt_m: float
    blue_min_speed_mps: float
    red_min_speed_mps: float
    blue_ammo_left: float
    red_ammo_left: float
    blue_avg_j_lambda: float
    red_avg_j_lambda: float
    stalled: bool
    nan_detected: bool


class WvrBfmEnv:
    """1:1 F-16 WVR 기총 교전 환경 (Gymnasium 호환 API).

    - 관측 벡터 (18D float32): 정규화된 아군 상태 + 상대 WVR 기하학 + 내구도/탄약.
    - 연속 행동 벡터 (4D float32, [-1, 1]^4):
      ``[nz_norm, roll_rate_norm, throttle_norm, fire_norm]``
      (Hard Deck RTA 안전 래퍼가 항상 내부에서 적용됨).
    """

    observation_space_shape: tuple[int, ...] = (18,)
    action_space_shape: tuple[int, ...] = (4,)

    def __init__(
        self,
        params: F16Params | None = None,
        wez_cfg: GunWezConfig | None = None,
        dt: float = 0.02,
        max_time_s: float | None = None,
        red_pilot: PilotProtocol | None = None,
        rta_enabled: bool = True,
        red_params: F16Params | None = None,
        domain_rand: bool = False,
        obs_pos_sigma_max_m: float = 12.0,
        obs_vel_sigma_max_mps: float = 1.2,
        wide_range_bounds_m: tuple[float, float] = (1000.0, 20000.0),
        wide_speed_bounds_mps: tuple[float, float] = (160.0, 320.0),
        wide_alt_bounds_m: tuple[float, float] = (1500.0, 6500.0),
        wide_att_max_deg: float = 30.0,
    ) -> None:
        self.params = params or F16Params()
        self.red_params = red_params or self.params
        self.dyn = F16Dof5Dynamics(self.params)
        self.red_dyn = F16Dof5Dynamics(self.red_params) if red_params is not None else self.dyn
        self.wez_cfg = wez_cfg or GunWezConfig()
        self.dt = dt
        self.max_time_s = (160.0 if domain_rand else 90.0) if max_time_s is None else float(max_time_s)
        self.rta_enabled = rta_enabled
        self.domain_rand = bool(domain_rand)
        self.obs_pos_sigma_max_m = float(obs_pos_sigma_max_m)
        self.obs_vel_sigma_max_mps = float(obs_vel_sigma_max_mps)
        self.wide_range_bounds_m = (float(wide_range_bounds_m[0]), float(wide_range_bounds_m[1]))
        self.wide_speed_bounds_mps = (float(wide_speed_bounds_mps[0]), float(wide_speed_bounds_mps[1]))
        self.wide_alt_bounds_m = (float(wide_alt_bounds_m[0]), float(wide_alt_bounds_m[1]))
        self.wide_att_max_deg = float(wide_att_max_deg)
        self.ep_obs_pos_sigma_m = 0.0
        self.ep_obs_vel_sigma_mps = 0.0

        self.blue_gnc = F16GncController(self.dyn, rta_enabled=rta_enabled)
        self.red_gnc = F16GncController(self.red_dyn, rta_enabled=rta_enabled)
        self.blue_gun = GunWezModel(self.wez_cfg)
        self.red_gun = GunWezModel(self.wez_cfg)
        self.red_pilot: PilotProtocol = red_pilot or BaselineOpponent(self.red_dyn, mode="orbit")

        self.rng = np.random.default_rng(0)
        self.blue_x = np.zeros(STATE_SIZE, dtype=float)
        self.red_x = np.zeros(STATE_SIZE, dtype=float)
        self.blue_health = 1.0
        self.red_health = 1.0
        self.sim_time = 0.0
        self.step_count = 0
        self.blue_wez_time = 0.0
        self.red_wez_time = 0.0
        self.blue_min_alt = 0.0
        self.red_min_alt = 0.0
        self.blue_min_speed = 0.0
        self.red_min_speed = 0.0
        self.blue_j_lambda_sum = 0.0
        self.red_j_lambda_sum = 0.0
        self.setup_name = "neutral"

    def _init_states(self, setup: str, domain_rand: bool | None = None) -> None:
        """초기 교전 배치 생성 (offensive / neutral / defensive / head_on / random / wide_dr)."""
        use_dr = self.domain_rand if domain_rand is None else bool(domain_rand)
        if use_dr or setup == "wide_dr":
            self.setup_name = "wide_dr"
            dist = float(self.rng.uniform(self.wide_range_bounds_m[0], self.wide_range_bounds_m[1]))
            bearing = float(self.rng.uniform(0.0, 2.0 * math.pi))
            b_alt = float(self.rng.uniform(self.wide_alt_bounds_m[0], self.wide_alt_bounds_m[1]))
            r_alt = float(self.rng.uniform(self.wide_alt_bounds_m[0], self.wide_alt_bounds_m[1]))
            b_va = float(self.rng.uniform(self.wide_speed_bounds_mps[0], self.wide_speed_bounds_mps[1]))
            r_va = float(self.rng.uniform(self.wide_speed_bounds_mps[0], self.wide_speed_bounds_mps[1]))
            b_chi = float(self.rng.uniform(0.0, 2.0 * math.pi))
            r_chi = float(self.rng.uniform(0.0, 2.0 * math.pi))
            att_rad = self.wide_att_max_deg * DEG2RAD
            b_gamma = float(self.rng.uniform(-att_rad, att_rad))
            b_mu = float(self.rng.uniform(-att_rad, att_rad))
            r_gamma = float(self.rng.uniform(-att_rad, att_rad))
            r_mu = float(self.rng.uniform(-att_rad, att_rad))

            self.blue_x = self.dyn.make_state(0.0, 0.0, b_alt, b_va, b_chi)
            self.blue_x[QW : QZ + 1] = euler_to_quat(b_chi, b_gamma, b_mu)
            self.red_x = self.red_dyn.make_state(
                dist * math.cos(bearing), dist * math.sin(bearing), r_alt, r_va, r_chi
            )
            self.red_x[QW : QZ + 1] = euler_to_quat(r_chi, r_gamma, r_mu)
            return

        if setup == "random":
            setup = str(self.rng.choice(["offensive", "neutral", "defensive", "head_on"]))
        self.setup_name = setup
        jitter_alt = float(self.rng.uniform(-150.0, 150.0))
        jitter_hdg = float(self.rng.uniform(-5.0, 5.0)) * DEG2RAD

        if setup == "offensive":
            # Blue가 Red의 6시 1.4 km 후방 우위 배치
            self.blue_x = self.dyn.make_state(0.0, 0.0, 3200.0 + jitter_alt, 235.0, 0.0 + jitter_hdg)
            self.red_x = self.dyn.make_state(1400.0, 120.0, 3000.0, 210.0, 0.0)
        elif setup == "defensive":
            # Red가 Blue의 6시 1.4 km 후방 우위 배치
            self.blue_x = self.dyn.make_state(1400.0, 120.0, 3000.0, 210.0, 0.0)
            self.red_x = self.dyn.make_state(0.0, 0.0, 3200.0 + jitter_alt, 235.0, 0.0 + jitter_hdg)
        elif setup == "head_on":
            # 3.5 km 정면 대치
            self.blue_x = self.dyn.make_state(0.0, 0.0, 3000.0 + jitter_alt, 230.0, 0.0)
            self.red_x = self.dyn.make_state(3500.0, 150.0, 3000.0, 230.0, math.pi)
        else:  # "neutral" (근접 횡방향 오프셋 교차)
            self.blue_x = self.dyn.make_state(0.0, -600.0, 3000.0 + jitter_alt, 230.0, 0.0 + jitter_hdg)
            self.red_x = self.dyn.make_state(2600.0, 600.0, 3000.0, 230.0, math.pi)

    def noisy_state(self, x: np.ndarray) -> np.ndarray:
        """정책 관측 전용 항법 가우시안 잡음 주입 (진리 동역학 무오염)."""
        if self.ep_obs_pos_sigma_m <= 0.0 and self.ep_obs_vel_sigma_mps <= 0.0:
            return x
        out = x.copy()
        if self.ep_obs_pos_sigma_m > 0.0:
            out[X_N] += float(self.rng.normal(0.0, self.ep_obs_pos_sigma_m))
            out[X_E] += float(self.rng.normal(0.0, self.ep_obs_pos_sigma_m))
            out[ALT] = max(100.0, float(out[ALT]) + float(self.rng.normal(0.0, self.ep_obs_pos_sigma_m)))
        if self.ep_obs_vel_sigma_mps > 0.0:
            out[VA] = max(50.0, float(out[VA]) + float(self.rng.normal(0.0, self.ep_obs_vel_sigma_mps)))
        return out

    def reset(
        self,
        *,
        seed: int | None = None,
        options: dict[str, Any] | None = None,
    ) -> tuple[np.ndarray, dict[str, Any]]:
        if seed is not None:
            self.rng = np.random.default_rng(seed)
        setup = "neutral" if options is None else str(options.get("setup", "neutral"))
        use_dr = self.domain_rand if options is None else bool(options.get("domain_rand", self.domain_rand))
        self._init_states(setup, domain_rand=use_dr)
        if use_dr or setup == "wide_dr":
            if options is not None and "obs_pos_sigma_m" in options:
                self.ep_obs_pos_sigma_m = float(options["obs_pos_sigma_m"])
            else:
                self.ep_obs_pos_sigma_m = float(self.rng.uniform(0.0, self.obs_pos_sigma_max_m))
            if options is not None and "obs_vel_sigma_mps" in options:
                self.ep_obs_vel_sigma_mps = float(options["obs_vel_sigma_mps"])
            else:
                self.ep_obs_vel_sigma_mps = float(self.rng.uniform(0.0, self.obs_vel_sigma_max_mps))
        else:
            self.ep_obs_pos_sigma_m = 0.0 if options is None else float(options.get("obs_pos_sigma_m", 0.0))
            self.ep_obs_vel_sigma_mps = 0.0 if options is None else float(options.get("obs_vel_sigma_mps", 0.0))
        self.blue_gnc.reset()
        self.red_gnc.reset()
        self.blue_gun.reset()
        self.red_gun.reset()
        self.red_pilot.reset()

        self.blue_health = 1.0
        self.red_health = 1.0
        self.sim_time = 0.0
        self.step_count = 0
        self.blue_wez_time = 0.0
        self.red_wez_time = 0.0
        self.blue_min_alt = float(self.blue_x[ALT])
        self.red_min_alt = float(self.red_x[ALT])
        self.blue_min_speed = float(self.blue_x[VA])
        self.red_min_speed = float(self.red_x[VA])
        self.blue_j_lambda_sum = 0.0
        self.red_j_lambda_sum = 0.0
        return self._get_obs(), {
            "setup": self.setup_name,
            "obs_pos_sigma_m": self.ep_obs_pos_sigma_m,
            "obs_vel_sigma_mps": self.ep_obs_vel_sigma_mps,
        }

    def _get_obs(self) -> np.ndarray:
        bx_obs = self.noisy_state(self.blue_x)
        rx_obs = self.noisy_state(self.red_x)
        b_obs = self.dyn.observables(bx_obs)
        r_obs = self.red_dyn.observables(rx_obs)
        geom = compute_wvr_geometry(
            b_obs.pos_ned, b_obs.vel_ned, b_obs.nose_ned,
            r_obs.pos_ned, r_obs.vel_ned, r_obs.nose_ned,
        )
        _, b_gamma, b_mu = wind_euler(bx_obs)
        obs = np.array([
            float(bx_obs[ALT]) / 10000.0,
            float(bx_obs[VA]) / 350.0,
            b_gamma / (0.5 * math.pi),
            math.sin(b_mu),
            math.cos(b_mu),
            b_obs.nz / 9.0,
            b_obs.mach / 2.0,
            geom.range_m / 5000.0,
            geom.closing_speed_mps / 400.0,
            geom.aa_rad / math.pi,
            geom.ata_rad / math.pi,
            geom.ata_tgt_rad / math.pi,
            geom.hca_rad / math.pi,
            (float(rx_obs[ALT]) - float(bx_obs[ALT])) / 3000.0,
            (b_obs.specific_energy_m - r_obs.specific_energy_m) / 5000.0,
            self.blue_health,
            self.red_health,
            self.blue_gun.ammo / max(1.0, float(self.wez_cfg.ammo_capacity)),
        ], dtype=np.float32)
        return obs

    def _action_to_command(self, action: np.ndarray) -> tuple[GncCommand, bool]:
        a = np.clip(np.asarray(action, dtype=float), -1.0, 1.0)
        nz_cmd = 0.5 * (self.params.nz_max + self.params.nz_min) + 0.5 * (self.params.nz_max - self.params.nz_min) * a[0]
        pw_cmd = self.params.roll_rate_max_rps * a[1]
        throttle_cmd = 0.5 * (a[2] + 1.0) * self.params.max_throttle
        fire_gun = bool(a[3] > 0.0)
        return GncCommand(mode="maneuver", nz_cmd=float(nz_cmd), roll_rate_cmd=float(pw_cmd), throttle_cmd=float(throttle_cmd)), fire_gun

    def step_commands(
        self,
        blue_cmd: GncCommand,
        blue_fire: bool,
        red_cmd: GncCommand,
        red_fire: bool,
    ) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        """양측 상위 GNC 명령과 사격 신호로 한 스텝 진행한다."""
        u_blue = self.blue_gnc.compute(self.blue_x, blue_cmd, self.dt)
        u_red = self.red_gnc.compute(self.red_x, red_cmd, self.dt)

        self.blue_x = self.dyn.step_rk4(self.blue_x, u_blue, self.dt)
        self.red_x = self.red_dyn.step_rk4(self.red_x, u_red, self.dt)
        self.sim_time += self.dt
        self.step_count += 1

        self.blue_min_alt = min(self.blue_min_alt, float(self.blue_x[ALT]))
        self.red_min_alt = min(self.red_min_alt, float(self.red_x[ALT]))
        self.blue_min_speed = min(self.blue_min_speed, float(self.blue_x[VA]))
        self.red_min_speed = min(self.red_min_speed, float(self.red_x[VA]))

        b_obs = self.dyn.observables(self.blue_x, u_blue)
        r_obs = self.red_dyn.observables(self.red_x, u_red)

        b_gun = self.blue_gun.evaluate(
            b_obs.pos_ned, b_obs.vel_ned, b_obs.nose_ned,
            r_obs.pos_ned, r_obs.vel_ned, blue_fire, self.dt, r_obs.acc_ned,
        )
        r_gun = self.red_gun.evaluate(
            r_obs.pos_ned, r_obs.vel_ned, r_obs.nose_ned,
            b_obs.pos_ned, b_obs.vel_ned, red_fire, self.dt, b_obs.acc_ned,
        )

        if b_gun.in_wez:
            self.blue_wez_time += self.dt
        if r_gun.in_wez:
            self.red_wez_time += self.dt

        self.red_health = max(0.0, self.red_health - b_gun.damage)
        self.blue_health = max(0.0, self.blue_health - r_gun.damage)

        # DARPA ADT 스타일 보상 + 장세아(2012) 각도 성능 지수 J_lambda 산출
        geom = compute_wvr_geometry(
            b_obs.pos_ned, b_obs.vel_ned, b_obs.nose_ned,
            r_obs.pos_ned, r_obs.vel_ned, r_obs.nose_ned,
        )
        red_geom = compute_wvr_geometry(
            r_obs.pos_ned, r_obs.vel_ned, r_obs.nose_ned,
            b_obs.pos_ned, b_obs.vel_ned, b_obs.nose_ned,
        )
        self.blue_j_lambda_sum += geom.j_lambda
        self.red_j_lambda_sum += red_geom.j_lambda
        orient_shaping = 0.005 * ((1.0 - geom.ata_rad / math.pi) - (1.0 - geom.ata_tgt_rad / math.pi))
        reward = 10.0 * b_gun.damage - 10.0 * r_gun.damage + orient_shaping

        terminated = False
        truncated = False
        winner = "draw"
        reason = "running"

        blue_deck = float(self.blue_x[ALT]) < self.params.hard_deck_m
        red_deck = float(self.red_x[ALT]) < self.params.hard_deck_m
        stall_speed = self.params.min_speed_mps
        blue_stall = float(self.blue_x[VA]) < stall_speed
        red_stall = float(self.red_x[VA]) < stall_speed

        if blue_deck and not red_deck:
            terminated, winner, reason = True, "red", "blue_hard_deck"
            reward -= 200.0
        elif red_deck and not blue_deck:
            terminated, winner, reason = True, "blue", "red_hard_deck"
            reward += 25.0
        elif blue_deck and red_deck:
            terminated, winner, reason = True, "draw", "both_hard_deck"
            reward -= 200.0
        elif blue_stall and not red_stall:
            terminated, winner, reason = True, "red", "blue_stalled"
            reward -= 200.0
        elif red_stall and not blue_stall:
            terminated, winner, reason = True, "blue", "red_stalled"
            reward += 25.0
        elif blue_stall and red_stall:
            terminated, winner, reason = True, "draw", "both_stalled"
            reward -= 200.0
        elif self.red_health <= 0.0 and self.blue_health > 0.0:
            terminated, winner, reason = True, "blue", "red_killed"
            reward += 25.0
        elif self.blue_health <= 0.0 and self.red_health > 0.0:
            terminated, winner, reason = True, "red", "blue_killed"
            reward -= 25.0
        elif self.blue_health <= 0.0 and self.red_health <= 0.0:
            terminated, winner, reason = True, "draw", "mutual_kill"
        elif self.sim_time >= self.max_time_s - 1e-9:
            truncated = True
            reason = "timeout"
            if self.blue_health > self.red_health + 1e-3:
                winner = "blue"
            elif self.red_health > self.blue_health + 1e-3:
                winner = "red"

        nan_detected = bool(np.isnan(self.blue_x).any() or np.isnan(self.red_x).any())
        info: dict[str, Any] = {
            "winner": winner,
            "reason": reason,
            "sim_time_s": self.sim_time,
            "blue_health": self.blue_health,
            "red_health": self.red_health,
            "blue_in_wez": b_gun.in_wez,
            "red_in_wez": r_gun.in_wez,
            "blue_rta": self.blue_gnc.rta_active,
            "red_rta": self.red_gnc.rta_active,
            "blue_j_lambda": geom.j_lambda,
            "red_j_lambda": red_geom.j_lambda,
            "blue_min_speed_mps": self.blue_min_speed,
            "red_min_speed_mps": self.red_min_speed,
            "stalled": bool(blue_stall or red_stall),
            "blue_stalled": blue_stall,
            "red_stalled": red_stall,
            "nan_detected": nan_detected,
        }
        return self._get_obs(), float(reward), terminated, truncated, info

    def step(self, action: np.ndarray) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        """Gymnasium 호환 step(action): Blue는 RL 연속 행동, Red는 red_pilot 제어."""
        blue_cmd, blue_fire = self._action_to_command(action)
        red_cmd, red_fire, _ = self.red_pilot.decide(
            self.red_x, self.blue_x, self.red_health, self.red_gun.ammo, self.dt
        )
        return self.step_commands(blue_cmd, blue_fire, red_cmd, red_fire)

    def run_episode(
        self,
        blue_pilot: PilotProtocol,
        red_pilot: PilotProtocol | None = None,
        *,
        setup: str = "neutral",
        seed: int = 42,
    ) -> EpisodeSummary:
        """두 파일럿 간 1:1 교전 에피소드를 끝까지 실행하고 요약을 반환한다."""
        if red_pilot is not None:
            self.red_pilot = red_pilot
        self.reset(seed=seed, options={"setup": setup})
        blue_pilot.reset()
        self.red_pilot.reset()

        nan_any = False
        winner = "draw"
        reason = "running"
        while True:
            b_cmd, b_fire, _ = blue_pilot.decide(
                self.blue_x, self.red_x, self.blue_health, self.blue_gun.ammo, self.dt
            )
            r_cmd, r_fire, _ = self.red_pilot.decide(
                self.red_x, self.blue_x, self.red_health, self.red_gun.ammo, self.dt
            )
            _, _, terminated, truncated, info = self.step_commands(b_cmd, b_fire, r_cmd, r_fire)
            nan_any = nan_any or bool(info["nan_detected"])
            if terminated or truncated or nan_any:
                winner = str(info["winner"])
                reason = str(info["reason"])
                break

        return EpisodeSummary(
            setup=setup,
            winner=winner,
            reason=reason,
            duration_s=self.sim_time,
            steps=self.step_count,
            blue_health=self.blue_health,
            red_health=self.red_health,
            blue_wez_time_s=self.blue_wez_time,
            red_wez_time_s=self.red_wez_time,
            blue_min_alt_m=self.blue_min_alt,
            red_min_alt_m=self.red_min_alt,
            blue_min_speed_mps=self.blue_min_speed,
            red_min_speed_mps=self.red_min_speed,
            blue_ammo_left=self.blue_gun.ammo,
            red_ammo_left=self.red_gun.ammo,
            blue_avg_j_lambda=self.blue_j_lambda_sum / max(1, self.step_count),
            red_avg_j_lambda=self.red_j_lambda_sum / max(1, self.step_count),
            stalled=("stalled" in reason),
            nan_detected=nan_any,
        )
