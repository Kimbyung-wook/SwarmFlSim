"""순수 NumPy MLP Actor-Critic 추론기, `.npz` 체크포인트 및 `RlBfmPilot` (2단계 RL / 3단계 MA 직결).

PyTorch/Gymnasium 없이 순수 NumPy만으로 50 Hz 결정론적 추론과 Adam 기반 PPO 학습을 수행한다.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .dof5_f16 import ALPHA, ALT, CHI, F16Dof5Dynamics, GAMMA, MU, VA, X_E, X_N
from .gnc_5dof import F16GncController, GncCommand
from .gun_wez import GunWezConfig, compute_wvr_geometry

DEG2RAD = math.pi / 180.0
RAD2DEG = 180.0 / math.pi
OBS_DIM = 18
ACT_DIM = 4


class RunningMeanStd:
    """Welford 온라인 관측 정규화기 (`.npz` 직렬화 지원)."""

    def __init__(self, shape: tuple[int, ...] = (OBS_DIM,), eps: float = 1e-4) -> None:
        self.mean = np.zeros(shape, dtype=np.float64)
        self.var = np.ones(shape, dtype=np.float64)
        self.count = float(eps)

    def update(self, x: np.ndarray) -> None:
        arr = np.asarray(x, dtype=np.float64)
        if arr.ndim == 1:
            arr = arr[None, :]
        batch_mean = np.mean(arr, axis=0)
        batch_var = np.var(arr, axis=0)
        batch_count = float(arr.shape[0])
        delta = batch_mean - self.mean
        tot_count = self.count + batch_count
        new_mean = self.mean + delta * (batch_count / tot_count)
        m_a = self.var * self.count
        m_b = batch_var * batch_count
        m2 = m_a + m_b + (delta ** 2) * (self.count * batch_count / tot_count)
        self.mean = new_mean
        self.var = np.maximum(m2 / tot_count, 1e-6)
        self.count = tot_count

    def normalize(self, x: np.ndarray) -> np.ndarray:
        out = (np.asarray(x, dtype=np.float64) - self.mean) / np.sqrt(self.var + 1e-8)
        return np.clip(out, -5.0, 5.0).astype(np.float32)


def extract_bfm_obs(
    dyn: F16Dof5Dynamics,
    own_x: np.ndarray,
    tgt_x: np.ndarray,
    own_health: float = 1.0,
    tgt_health: float = 1.0,
    own_ammo: float = 511.0,
    ammo_capacity: float = 511.0,
) -> np.ndarray:
    """18D 정규화 BFM 관측 벡터 (부호 있는 상대 방위각 `rel_az`, 고각 `rel_el` 포함)."""
    own_obs = dyn.observables(own_x)
    tgt_obs = dyn.observables(tgt_x)
    geom = compute_wvr_geometry(
        own_obs.pos_ned, own_obs.vel_ned, own_obs.nose_ned,
        tgt_obs.pos_ned, tgt_obs.vel_ned, tgt_obs.nose_ned,
    )

    # 자기 속도(Wind, mu=0) 기준 부호 있는 상대 방위각(우+)·고각(상+)
    chi = float(own_x[CHI])
    gamma = float(own_x[GAMMA])
    c_chi, s_chi = math.cos(chi), math.sin(chi)
    c_gam, s_gam = math.cos(gamma), math.sin(gamma)
    x0 = np.array([c_gam * c_chi, c_gam * s_chi, -s_gam], dtype=float)
    y0 = np.array([-s_chi, c_chi, 0.0], dtype=float)
    z0 = np.array([s_gam * c_chi, s_gam * s_chi, c_gam], dtype=float)

    lx = float(np.dot(geom.los_unit, x0))
    ly = float(np.dot(geom.los_unit, y0))
    lz = float(-np.dot(geom.los_unit, z0))  # 위쪽 양(+)
    rel_az = math.atan2(ly, lx)
    rel_el = math.atan2(lz, math.hypot(lx, ly))

    return np.array([
        float(own_x[ALT]) / 10000.0,
        float(own_x[VA]) / 350.0,
        gamma / (0.5 * math.pi),
        float(own_x[MU]) / math.pi,
        own_obs.nz / 9.0,
        own_obs.mach / 2.0,
        rel_az / math.pi,
        rel_el / (0.5 * math.pi),
        geom.range_m / 5000.0,
        geom.closing_speed_mps / 400.0,
        geom.aa_rad / math.pi,
        geom.ata_rad / math.pi,
        geom.ata_tgt_rad / math.pi,
        geom.hca_rad / math.pi,
        (float(tgt_x[ALT]) - float(own_x[ALT])) / 3000.0,
        (own_obs.specific_energy_m - tgt_obs.specific_energy_m) / 5000.0,
        float(own_health - tgt_health),
        float(own_ammo) / max(1.0, float(ammo_capacity)),
    ], dtype=np.float32)


def decode_tactical_action(
    dyn: F16Dof5Dynamics,
    own_x: np.ndarray,
    tgt_x: np.ndarray,
    action: np.ndarray,
    wez_cfg: GunWezConfig,
    own_ammo: float = 511.0,
) -> tuple[GncCommand, bool]:
    """계층적 전술 RL 행동 4D `[-1, 1]^4` -> 5-DoF GNC 명령 + 기총 사격 신호.

    Lockheed Martin DARPA ACE 계층 설계:
    - a[0]: LOS 기준 수평 전술 오프셋 각도 (-110° ~ +110°: Lead/Lag/Break Turn)
    - a[1]: LOS 기준 수직 전술 오프셋 각도 (-55° ~ +55°: High/Low Yo-Yo, Split-S)
    - a[2]: 기동 하중/응답 강도 (0.35 ~ 1.0)
    - a[3]: 목표 대기속도 (145 ~ 310 m/s)
    """
    a = np.clip(np.asarray(action, dtype=float), -1.0, 1.0)
    own_obs = dyn.observables(own_x)
    tgt_obs = dyn.observables(tgt_x)
    geom = compute_wvr_geometry(
        own_obs.pos_ned, own_obs.vel_ned, own_obs.nose_ned,
        tgt_obs.pos_ned, tgt_obs.vel_ned, tgt_obs.nose_ned,
    )

    # 목표 방향(LOS)을 중심으로 수평·수직 전술 오프셋을 적용한 가상 조준점 생성
    los = geom.los_unit
    los_az = math.atan2(float(los[1]), float(los[0]))
    los_el = math.atan2(float(-los[2]), math.hypot(float(los[0]), float(los[1])))

    # 비선형 정밀 매핑: |a|가 작을 때는 ±1~5° 정밀 기총 조준, |a|→1일 때는 ±75°/40° 급기동(Yo-Yo/Break)
    d_az = (0.12 * a[0] + 0.88 * (a[0] ** 3)) * (75.0 * DEG2RAD)
    d_el = (0.12 * a[1] + 0.88 * (a[1] ** 3)) * (40.0 * DEG2RAD)
    des_az = los_az + d_az
    des_el = max(-1.25, min(1.25, los_el + d_el))
    des_dir = np.array([
        math.cos(des_el) * math.cos(des_az),
        math.cos(des_el) * math.sin(des_az),
        -math.sin(des_el),
    ], dtype=float)

    # 근거리 기수 정렬 + PN 보강 3D 직교 가속도 명령 생성
    va = max(35.0, float(own_x[VA]))
    v_u = own_obs.vel_ned / max(float(np.linalg.norm(own_obs.vel_ned)), 1e-6)
    ref_u = own_obs.nose_ned if geom.range_m < 1300.0 and abs(a[0]) < 0.45 and abs(a[1]) < 0.45 else v_u

    perp = des_dir - float(np.dot(des_dir, ref_u)) * ref_u
    p_norm = float(np.linalg.norm(perp))
    ang_err = math.acos(float(np.clip(np.dot(ref_u, des_dir), -1.0, 1.0)))
    if p_norm > 1e-6:
        dir_u = perp / p_norm
    else:
        chi = float(own_x[CHI])
        dir_u = np.array([-math.sin(chi), math.cos(chi), 0.0], dtype=float)

    g_scale = 0.35 + 0.65 * 0.5 * (a[2] + 1.0)
    a_max = g_scale * dyn.p.nz_max * 9.80665
    a_mag = min(a_max, 4.2 * va * min(ang_err, 1.2) / max(0.30, min(geom.range_m / va, 2.2)))

    # 근거리 선회 표적 추종 안정화를 위한 약한 3D PN 보조항
    rel_vec = tgt_obs.pos_ned - own_obs.pos_ned
    v_rel = tgt_obs.vel_ned - own_obs.vel_ned
    omega_los = np.cross(rel_vec, v_rel) / max(geom.range_m * geom.range_m, 100.0)
    a_pn = 2.0 * np.cross(omega_los, own_obs.vel_ned)

    acc_cmd = dir_u * a_mag + 0.30 * a_pn
    acc_cmd = acc_cmd - float(np.dot(acc_cmd, v_u)) * v_u

    v_cmd = 150.0 + 160.0 * 0.5 * (a[3] + 1.0)
    cmd = GncCommand(mode="accel", acc_cmd_ned=acc_cmd, speed_mps=float(v_cmd))

    ata_deg = geom.ata_rad * RAD2DEG
    fire_gun = (
        own_ammo > 0.0
        and wez_cfg.r_min_m <= geom.range_m <= wez_cfg.r_max_m
        and ata_deg <= wez_cfg.cone_half_angle_deg + 0.4
    )
    return cmd, fire_gun


@dataclass
class _AdamState:
    m: np.ndarray
    v: np.ndarray


class _AdamOptimizer:
    """경량 순수 NumPy Adam 옵티마이저."""

    def __init__(self, params: dict[str, np.ndarray], lr: float = 3e-4, eps: float = 1e-8) -> None:
        self.lr = lr
        self.eps = eps
        self.t = 0
        self.state = {
            k: _AdamState(m=np.zeros_like(v, dtype=np.float64), v=np.zeros_like(v, dtype=np.float64))
            for k, v in params.items()
        }

    def step(self, params: dict[str, np.ndarray], grads: dict[str, np.ndarray], max_grad_norm: float = 0.5) -> None:
        self.t += 1
        total_sq = sum(float(np.sum(g * g)) for g in grads.values())
        norm = math.sqrt(max(total_sq, 1e-12))
        clip_coef = min(1.0, max_grad_norm / norm)

        b1, b2 = 0.9, 0.999
        bc1 = 1.0 - b1 ** self.t
        bc2 = 1.0 - b2 ** self.t
        for k, g in grads.items():
            g_c = g * clip_coef
            st = self.state[k]
            st.m = b1 * st.m + (1.0 - b1) * g_c
            st.v = b2 * st.v + (1.0 - b2) * (g_c * g_c)
            m_hat = st.m / bc1
            v_hat = st.v / bc2
            params[k] -= self.lr * m_hat / (np.sqrt(v_hat) + self.eps)


class MlpActorCritic:
    """순수 NumPy 18 -> 64 -> 64 -> 4 (Actor) & 18 -> 64 -> 64 -> 1 (Critic) tanh MLP."""

    def __init__(
        self,
        obs_dim: int = OBS_DIM,
        act_dim: int = ACT_DIM,
        hidden: int = 64,
        seed: int = 0,
        init_log_std: float = -0.65,
    ) -> None:
        self.obs_dim = obs_dim
        self.act_dim = act_dim
        self.hidden = hidden
        rng = np.random.default_rng(seed)

        def _w(din: int, dout: int, scale: float) -> np.ndarray:
            return (rng.standard_normal((din, dout)) * (scale / math.sqrt(din))).astype(np.float64)

        self.actor_params: dict[str, np.ndarray] = {
            "w1": _w(obs_dim, hidden, math.sqrt(2.0)),
            "b1": np.zeros(hidden, dtype=np.float64),
            "w2": _w(hidden, hidden, math.sqrt(2.0)),
            "b2": np.zeros(hidden, dtype=np.float64),
            "w3": _w(hidden, act_dim, 0.15),
            "b3": np.zeros(act_dim, dtype=np.float64),
            "log_std": np.full(act_dim, init_log_std, dtype=np.float64),
        }
        self.critic_params: dict[str, np.ndarray] = {
            "w1": _w(obs_dim, hidden, math.sqrt(2.0)),
            "b1": np.zeros(hidden, dtype=np.float64),
            "w2": _w(hidden, hidden, math.sqrt(2.0)),
            "b2": np.zeros(hidden, dtype=np.float64),
            "w3": _w(hidden, 1, 0.5),
            "b3": np.zeros(1, dtype=np.float64),
        }

    def actor_forward(self, obs: np.ndarray) -> tuple[np.ndarray, tuple[np.ndarray, np.ndarray, np.ndarray]]:
        x = np.asarray(obs, dtype=np.float64)
        p = self.actor_params
        h1 = np.tanh(x @ p["w1"] + p["b1"])
        h2 = np.tanh(h1 @ p["w2"] + p["b2"])
        mean = np.tanh(h2 @ p["w3"] + p["b3"])
        return mean, (x, h1, h2)

    def critic_forward(self, obs: np.ndarray) -> tuple[np.ndarray, tuple[np.ndarray, np.ndarray, np.ndarray]]:
        x = np.asarray(obs, dtype=np.float64)
        p = self.critic_params
        h1 = np.tanh(x @ p["w1"] + p["b1"])
        h2 = np.tanh(h1 @ p["w2"] + p["b2"])
        val = (h2 @ p["w3"] + p["b3"]).squeeze(-1)
        return val, (x, h1, h2)

    def act(
        self,
        obs: np.ndarray,
        rng: np.random.Generator | None = None,
        deterministic: bool = True,
    ) -> tuple[np.ndarray, float, float]:
        x = np.asarray(obs, dtype=np.float64)[None, :]
        mean, _ = self.actor_forward(x)
        val, _ = self.critic_forward(x)
        mean_1d = mean[0]
        log_std = np.clip(self.actor_params["log_std"], -2.2, 0.5)
        std = np.exp(log_std)

        if deterministic or rng is None:
            action = mean_1d
        else:
            action = np.clip(mean_1d + std * rng.standard_normal(self.act_dim), -1.0, 1.0)

        diff = (action - mean_1d) / std
        log_prob = float(-0.5 * np.sum(diff * diff + 2.0 * log_std + math.log(2.0 * math.pi)))
        return action.astype(np.float32), log_prob, float(val[0])

    def clone_weights(self) -> dict[str, np.ndarray]:
        out: dict[str, np.ndarray] = {}
        for k, v in self.actor_params.items():
            out[f"actor_{k}"] = v.copy()
        for k, v in self.critic_params.items():
            out[f"critic_{k}"] = v.copy()
        return out

    def load_weights(self, weights: dict[str, np.ndarray]) -> None:
        for k in self.actor_params:
            self.actor_params[k] = np.asarray(weights[f"actor_{k}"], dtype=np.float64).copy()
        for k in self.critic_params:
            self.critic_params[k] = np.asarray(weights[f"critic_{k}"], dtype=np.float64).copy()

    def save_npz(
        self,
        path: str | Path,
        obs_rms: RunningMeanStd | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """float32 경량 `.npz` 체크포인트 저장 (< 100 KB)."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        arrays: dict[str, np.ndarray] = {
            k: v.astype(np.float32) for k, v in self.clone_weights().items()
        }
        rms = obs_rms or RunningMeanStd((self.obs_dim,))
        arrays["obs_mean"] = rms.mean.astype(np.float32)
        arrays["obs_var"] = rms.var.astype(np.float32)
        arrays["obs_count"] = np.array([rms.count], dtype=np.float64)
        meta = {
            "obs_dim": self.obs_dim,
            "act_dim": self.act_dim,
            "hidden": self.hidden,
            **(metadata or {}),
        }
        arrays["metadata_json"] = np.array(json.dumps(meta, ensure_ascii=False))
        np.savez_compressed(p, **arrays)

    @classmethod
    def load_npz(cls, path: str | Path) -> tuple[MlpActorCritic, RunningMeanStd, dict[str, Any]]:
        """`.npz` 체크포인트 복원."""
        data = np.load(Path(path), allow_pickle=False)
        meta = json.loads(str(data["metadata_json"].item()))
        policy = cls(
            obs_dim=int(meta.get("obs_dim", OBS_DIM)),
            act_dim=int(meta.get("act_dim", ACT_DIM)),
            hidden=int(meta.get("hidden", 64)),
        )
        weights = {k: data[k] for k in data.files if k.startswith(("actor_", "critic_"))}
        policy.load_weights(weights)
        rms = RunningMeanStd((policy.obs_dim,))
        rms.mean = np.asarray(data["obs_mean"], dtype=np.float64)
        rms.var = np.asarray(data["obs_var"], dtype=np.float64)
        rms.count = float(data["obs_count"].item())
        return policy, rms, meta


class RlBfmPilot:
    """학습된 `.npz` 정책 + Hard Deck RTA 내장 WVR BFM 파일럿.

    - `RuleBasedBfmPilot` 과 동일한 `decide(own_x, tgt_x, own_health, own_ammo, dt)` 인터페이스.
    - 3단계 SwarmFlSim MA 편입용 `compute_action(own, opp, dt)` 편의 메서드 동시 제공.
    """

    def __init__(
        self,
        dyn: F16Dof5Dynamics,
        policy: MlpActorCritic,
        obs_rms: RunningMeanStd | None = None,
        wez_cfg: GunWezConfig | None = None,
        deterministic: bool = True,
        seed: int = 0,
    ) -> None:
        self.dyn = dyn
        self.policy = policy
        self.obs_rms = obs_rms
        self.wez_cfg = wez_cfg or GunWezConfig.jang_2012()
        self.deterministic = deterministic
        self._seed = seed
        self._rng = np.random.default_rng(seed)
        self._rta_gnc = F16GncController(dyn, rta_enabled=True)

    @classmethod
    def from_npz(
        cls,
        dyn: F16Dof5Dynamics,
        path: str | Path,
        wez_cfg: GunWezConfig | None = None,
        deterministic: bool = True,
    ) -> RlBfmPilot:
        policy, rms, _ = MlpActorCritic.load_npz(path)
        return cls(dyn=dyn, policy=policy, obs_rms=rms, wez_cfg=wez_cfg, deterministic=deterministic)

    @classmethod
    def from_checkpoint(
        cls,
        dyn: F16Dof5Dynamics,
        path: str | Path,
        wez_cfg: GunWezConfig | None = None,
        deterministic: bool = True,
    ) -> RlBfmPilot:
        """PPO/TRPO/SAC 공용 `.npz` 체크포인트 로더 (`from_npz` 별칭)."""
        return cls.from_npz(dyn=dyn, path=path, wez_cfg=wez_cfg, deterministic=deterministic)

    def reset(self) -> None:
        self._rng = np.random.default_rng(self._seed)
        self._rta_gnc.reset()

    def decide(
        self,
        own_x: np.ndarray,
        tgt_x: np.ndarray,
        own_health: float,
        own_ammo: float,
        dt: float = 0.02,
    ) -> tuple[GncCommand, bool, dict[str, object]]:
        raw_obs = extract_bfm_obs(
            self.dyn, own_x, tgt_x, own_health, 1.0, own_ammo, float(self.wez_cfg.ammo_capacity)
        )
        norm_obs = self.obs_rms.normalize(raw_obs) if self.obs_rms is not None else raw_obs
        action, _, value = self.policy.act(norm_obs, rng=self._rng, deterministic=self.deterministic)
        cmd, fire_gun = decode_tactical_action(self.dyn, own_x, tgt_x, action, self.wez_cfg, own_ammo)
        return cmd, fire_gun, {"action": action, "value": value}

    def compute_action(
        self,
        own: np.ndarray,
        opp: np.ndarray,
        dt: float = 0.02,
        own_health: float = 1.0,
        own_ammo: float = 511.0,
    ) -> tuple[np.ndarray, bool]:
        """5-DoF 직접 제어입력 `[alpha_cmd, pw_cmd, throttle_cmd]`(Hard Deck RTA 적용) + 사격 신호 반환."""
        cmd, fire_gun, _ = self.decide(own, opp, own_health, own_ammo, dt)
        u = self._rta_gnc.compute(own, cmd, dt)
        return u, fire_gun
