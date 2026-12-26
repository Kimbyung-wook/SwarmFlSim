// IMP-DYN-011 (DEC-126): Aerosonde 6-DoF 강체 동역학 (Beard & McLain Ch.3-4, Table E.2, ../bumpless 정합)
// IMP-DYN-012 (DEC-133): ISA 대기밀도 ρ(h) = ρ₀·σ(h) 정합 (동역학·트림 공통)
// IMP-DYN-013 (DEC-134): forces_moments_6dof 기반 관성 가속도 acc_ned_mps2 = R_n_b·(f_b/m) 산출
#include "swarm/dyn/models.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <numbers>
#include <vector>

#include "swarm/dyn/geo.hpp"
#include "swarm/v1/fa.pb.h"

namespace swarm::dyn {
namespace {

using geo::kDegToRad;
using geo::kRadToDeg;
constexpr double kPi = std::numbers::pi;
constexpr double kTwoPi = 2.0 * std::numbers::pi;
constexpr double kQuatStabGain = 20.0;  // Baumgarte 쿼터니언 노름 보정 이득 (dt=20ms RK4 비강성 안정)
constexpr double kIsaLapseRatio = 2.25577e-5;  // 표준 ISA 대류권 온도감률비 [1/m] (DEC-133)
constexpr double kIsaDensityExp = 4.25588;     // 표준 ISA 밀도 지수 (g/(R·L) - 1) (DEC-133)
constexpr double kIsaTropopauseM = 11000.0;    // 대류권계면 상한 고도 [m] (DEC-133)

// 단위 쿼터니언 정규화. 노름이 0에 가까우면 항등 쿼터니언으로 대체
void normalize_quat(const double in[4], double out[4]) {
  const double n = std::sqrt(in[0] * in[0] + in[1] * in[1] + in[2] * in[2] + in[3] * in[3]);
  if (n > 1e-12) {
    out[0] = in[0] / n;
    out[1] = in[1] / n;
    out[2] = in[2] / n;
    out[3] = in[3] / n;
  } else {
    out[0] = 1.0;
    out[1] = out[2] = out[3] = 0.0;
  }
}

// FRD(동체) → NED(관성) 회전행렬 (행 우선 3x3)
void quat_to_rot(const double q[4], double R[9]) {
  const double e0 = q[0], e1 = q[1], e2 = q[2], e3 = q[3];
  R[0] = e1 * e1 + e0 * e0 - e2 * e2 - e3 * e3;
  R[1] = 2.0 * (e1 * e2 - e3 * e0);
  R[2] = 2.0 * (e1 * e3 + e2 * e0);
  R[3] = 2.0 * (e1 * e2 + e3 * e0);
  R[4] = e2 * e2 + e0 * e0 - e1 * e1 - e3 * e3;
  R[5] = 2.0 * (e2 * e3 - e1 * e0);
  R[6] = 2.0 * (e1 * e3 - e2 * e0);
  R[7] = 2.0 * (e2 * e3 + e1 * e0);
  R[8] = e3 * e3 + e0 * e0 - e1 * e1 - e2 * e2;
}

// 프로펠러·모터 모델 (Beard & McLain 2판 §4.3)
void motor_thrust_torque(const Dof6Model::Params& p, double rho, double va, double dt_in, double& thrust,
                         double& torque) {
  const double v_in = p.v_max_volt * std::clamp(dt_in, 0.0, 1.0);
  const double d = p.d_prop_m;
  const double kv = (1.0 / p.kv_rpm_per_volt) * 60.0 / kTwoPi;
  const double kq = kv;
  const double d2 = d * d;
  const double d3 = d2 * d;
  const double d4 = d2 * d2;
  const double d5 = d4 * d;

  const double a = rho * d5 / (kTwoPi * kTwoPi) * p.c_q0;
  const double b = rho * d4 / kTwoPi * p.c_q1 * va + kq * kv / p.r_motor_ohm;
  const double c = rho * d3 * p.c_q2 * va * va - (kq / p.r_motor_ohm) * v_in + kq * p.i0_amp;
  const double disc = std::max(b * b - 4.0 * a * c, 0.0);
  const double omega = std::max((-b + std::sqrt(disc)) / (2.0 * a), 0.0);
  if (omega < 1e-6) {
    thrust = 0.0;
    torque = 0.0;
    return;
  }
  const double J = kTwoPi * va / (omega * d);
  const double ct = p.c_t2 * J * J + p.c_t1 * J + p.c_t0;
  const double cq = p.c_q2 * J * J + p.c_q1 * J + p.c_q0;
  const double n = omega / kTwoPi;
  const double n2 = n * n;
  thrust = rho * n2 * d4 * ct;
  torque = rho * n2 * d5 * cq;
}

// 6-DoF 동체 힘·모멘트 (중력 + 공력 + 추진) 및 FRD→NED 회전행렬 계산 (IMP-DYN-012, IMP-DYN-013)
struct ForcesMoments6Dof {
  double q_unit[4];
  double R[9];
  double f_b[3];
  double m_b[3];
};

ForcesMoments6Dof forces_moments_6dof(const Dof6Model::Params& p, std::span<const double> x, double da, double de,
                                      double dr, double dt, const Environment& env) {
  ForcesMoments6Dof out{};
  const double ur = x[Dof6Model::kU], vr = x[Dof6Model::kV], wr = x[Dof6Model::kW];
  const double p_rate = x[Dof6Model::kP], q_rate = x[Dof6Model::kQ], r_rate = x[Dof6Model::kR];

  const double q_raw[4] = {x[Dof6Model::kQw], x[Dof6Model::kQx], x[Dof6Model::kQy], x[Dof6Model::kQz]};
  normalize_quat(q_raw, out.q_unit);
  quat_to_rot(out.q_unit, out.R);

  // 대기속도·받음각·옆미끄럼각
  const double va = std::sqrt(ur * ur + vr * vr + wr * wr);
  const double alpha = (va > 1e-6) ? std::atan2(wr, ur) : 0.0;
  const double beta = (va > 1e-6) ? std::asin(std::clamp(vr / va, -1.0, 1.0)) : 0.0;
  const double va_s = std::max(va, 1e-3);

  // 표준 ISA 대기밀도 ρ(h) = ρ₀·σ(h) (IMP-DYN-012, DEC-133)
  const double rho = Dof6Model::air_density(env, x[Dof6Model::kAlt]);
  const double qbar = 0.5 * rho * va * va;
  const double qS = qbar * p.wing_area_m2;
  const double ar = (p.wing_span_m * p.wing_span_m) / p.wing_area_m2;

  // 실속 블렌딩 (Beard & McLain 식 4.10~4.11)
  const double z1 = std::clamp(-p.stall_m * (alpha - p.alpha0_rad), -100.0, 100.0);
  const double z2 = std::clamp(p.stall_m * (alpha + p.alpha0_rad), -100.0, 100.0);
  const double ex1 = std::exp(z1), ex2 = std::exp(z2);
  const double sigma = (1.0 + ex1 + ex2) / ((1.0 + ex1) * (1.0 + ex2));
  const double cl_lin = p.c_l_0 + p.c_l_alpha * alpha;
  const double sgn_a = (alpha > 0.0) ? 1.0 : ((alpha < 0.0) ? -1.0 : 0.0);
  const double ca = std::cos(alpha), sa = std::sin(alpha);
  const double cl_a = (1.0 - sigma) * cl_lin + sigma * 2.0 * sgn_a * sa * sa * ca;
  const double cd_a = p.c_d_p + (cl_lin * cl_lin) / (kPi * p.oswald_e * ar);

  const double c_over_2va = p.chord_m / (2.0 * va_s);
  const double b_over_2va = p.wing_span_m / (2.0 * va_s);

  const double cl = cl_a + p.c_l_q * c_over_2va * q_rate + p.c_l_de * de;
  const double cd = cd_a + p.c_d_q * c_over_2va * q_rate + p.c_d_de * de;
  const double f_lift = qS * cl;
  const double f_drag = qS * cd;

  const double fx_a = -ca * f_drag + sa * f_lift;
  const double fz_a = -sa * f_drag - ca * f_lift;
  const double fy_a = qS * (p.c_y_0 + p.c_y_beta * beta + p.c_y_p * b_over_2va * p_rate +
                            p.c_y_r * b_over_2va * r_rate + p.c_y_da * da + p.c_y_dr * dr);

  const double l_a = qS * p.wing_span_m *
                     (p.c_ell_0 + p.c_ell_beta * beta + p.c_ell_p * b_over_2va * p_rate +
                      p.c_ell_r * b_over_2va * r_rate + p.c_ell_da * da + p.c_ell_dr * dr);
  const double m_a = qS * p.chord_m *
                     (p.c_m_0 + p.c_m_alpha * alpha + p.c_m_q * c_over_2va * q_rate + p.c_m_de * de);
  const double n_a = qS * p.wing_span_m *
                     (p.c_n_0 + p.c_n_beta * beta + p.c_n_p * b_over_2va * p_rate +
                      p.c_n_r * b_over_2va * r_rate + p.c_n_da * da + p.c_n_dr * dr);

  // 추진 (추력 + 프로펠러 반토크)
  double thrust = 0.0, prop_torque = 0.0;
  motor_thrust_torque(p, rho, va, dt, thrust, prop_torque);

  // 중력 (동체축: R^T · [0, 0, mg])
  const double mg = p.mass_kg * env.gravity_mps2;
  out.f_b[0] = mg * out.R[6] + fx_a + thrust;
  out.f_b[1] = mg * out.R[7] + fy_a;
  out.f_b[2] = mg * out.R[8] + fz_a;

  out.m_b[0] = l_a - prop_torque;
  out.m_b[1] = m_a;
  out.m_b[2] = n_a;
  return out;
}

// 7x7 선형 방정식 A*x = b 풀이 (부분 피벗 가우스 소거)
bool solve_7x7(std::array<std::array<double, 7>, 7> A, std::array<double, 7> b, std::array<double, 7>& x) {
  for (int col = 0; col < 7; ++col) {
    int piv = col;
    double best = std::abs(A[col][col]);
    for (int row = col + 1; row < 7; ++row) {
      if (std::abs(A[row][col]) > best) {
        best = std::abs(A[row][col]);
        piv = row;
      }
    }
    if (best < 1e-18) return false;
    if (piv != col) {
      std::swap(A[col], A[piv]);
      std::swap(b[col], b[piv]);
    }
    const double diag = A[col][col];
    for (int row = col + 1; row < 7; ++row) {
      const double f = A[row][col] / diag;
      for (int k = col; k < 7; ++k) A[row][k] -= f * A[col][k];
      b[row] -= f * b[col];
    }
  }
  for (int row = 6; row >= 0; --row) {
    double sum = b[row];
    for (int k = row + 1; k < 7; ++k) sum -= A[row][k] * x[k];
    x[row] = sum / A[row][row];
  }
  return true;
}

using L = ParamLayer;

const ParamDesc kDof6Descs[] = {
    {"mass_kg", L::kAirframe, 11.0, "kg", 0.5, 500.0, false, "기체 질량 (Aerosonde 11.0 kg)"},
    {"jx_kgm2", L::kAirframe, 0.8244, "kg*m^2", 0.01, 500.0, false, "롤 관성모멘트 Jx"},
    {"jy_kgm2", L::kAirframe, 1.135, "kg*m^2", 0.01, 500.0, false, "피치 관성모멘트 Jy"},
    {"jz_kgm2", L::kAirframe, 1.759, "kg*m^2", 0.01, 500.0, false, "요 관성모멘트 Jz"},
    {"jxz_kgm2", L::kAirframe, 0.1204, "kg*m^2", -50.0, 50.0, false, "관성곱 Jxz"},
    {"wing_area_m2", L::kAirframe, 0.55, "m^2", 0.05, 50.0, false, "주익 면적 S"},
    {"wing_span_m", L::kAirframe, 2.8956, "m", 0.2, 50.0, false, "주익 폭 b"},
    {"chord_m", L::kAirframe, 0.18994, "m", 0.02, 5.0, false, "평균 공력 시위 c"},
    {"min_speed_mps", L::kAirframe, 18.0, "m/s", 5.0, 100.0, true, "운용 최소 대기속도"},
    {"max_speed_mps", L::kAirframe, 32.0, "m/s", 10.0, 200.0, true, "운용 최대 대기속도"},
    {"act_bw_rps", L::kControl, 25.0, "rad/s", 0.0, 200.0, true, "조종면 1차 구동기 대역폭 (0이면 지연 없음)"},
    {"engine_tau_s", L::kControl, 0.3, "s", 0.0, 10.0, true, "엔진 1차 지연 시정수 (0이면 지연 없음)"},
    {"max_deflection_rad", L::kAirframe, 0.5235987755982988, "rad", 0.05, 1.2, true, "조종면 최대 변위각 (±30°)"},
};

const std::vector<double Dof6Model::Params::*> kDof6Fields = {
    &Dof6Model::Params::mass_kg,         &Dof6Model::Params::jx_kgm2,
    &Dof6Model::Params::jy_kgm2,         &Dof6Model::Params::jz_kgm2,
    &Dof6Model::Params::jxz_kgm2,        &Dof6Model::Params::wing_area_m2,
    &Dof6Model::Params::wing_span_m,     &Dof6Model::Params::chord_m,
    &Dof6Model::Params::min_speed_mps,   &Dof6Model::Params::max_speed_mps,
    &Dof6Model::Params::act_bw_rps,      &Dof6Model::Params::engine_tau_s,
    &Dof6Model::Params::max_deflection_rad,
};

}  // namespace

std::span<const ParamDesc> Dof6Model::param_descs() const { return kDof6Descs; }

double Dof6Model::get_param(std::string_view name) const {
  for (std::size_t i = 0; i < std::size(kDof6Descs); ++i)
    if (kDof6Descs[i].name == name) return p_.*kDof6Fields[i];
  return 0.0;
}

bool Dof6Model::set_param(std::string_view name, double value) {
  if (name == "min_speed_mps" && value > p_.max_speed_mps) return false;
  if (name == "max_speed_mps" && value < p_.min_speed_mps) return false;
  for (std::size_t i = 0; i < std::size(kDof6Descs); ++i) {
    if (kDof6Descs[i].name != name) continue;
    if (!(value >= kDof6Descs[i].min && value <= kDof6Descs[i].max)) return false;
    Params next = p_;
    next.*kDof6Fields[i] = value;
    if (next.jx_kgm2 * next.jz_kgm2 - next.jxz_kgm2 * next.jxz_kgm2 <= 1e-9) return false;
    p_ = next;
    return true;
  }
  return false;
}

double Dof6Model::isa_density_ratio(double alt_m) {
  const double h = std::clamp(alt_m, 0.0, kIsaTropopauseM);
  return std::pow(1.0 - kIsaLapseRatio * h, kIsaDensityExp);
}

double Dof6Model::air_density(const Environment& env, double alt_m) {
  const double rho0 = (env.air_density_kgpm3 > 0.0) ? env.air_density_kgpm3 : 1.225;
  return rho0 * isa_density_ratio(alt_m);
}

void Dof6Model::derivatives(double, std::span<const double> x, std::span<const double> u, const Environment& env,
                            std::span<double> dxdt) const {
  const double ur = x[kU], vr = x[kV], wr = x[kW];
  const double p_rate = x[kP], q_rate = x[kQ], r_rate = x[kR];

  // 조종면 구동기·엔진 1차 지연 상태
  const double lim = p_.max_deflection_rad;
  const double da_cmd = std::clamp(u[kAileronCmd], -lim, lim);
  const double de_cmd = std::clamp(u[kElevatorCmd], -lim, lim);
  const double dr_cmd = std::clamp(u[kRudderCmd], -lim, lim);
  const double dt_cmd = std::clamp(u[kThrottleCmd], 0.0, 1.0);

  double da = da_cmd, de = de_cmd, dr = dr_cmd, dt = dt_cmd;
  if (p_.act_bw_rps > 0.0) {
    da = std::clamp(x[kAileron], -lim, lim);
    de = std::clamp(x[kElevator], -lim, lim);
    dr = std::clamp(x[kRudder], -lim, lim);
    dxdt[kAileron] = p_.act_bw_rps * (da_cmd - x[kAileron]);
    dxdt[kElevator] = p_.act_bw_rps * (de_cmd - x[kElevator]);
    dxdt[kRudder] = p_.act_bw_rps * (dr_cmd - x[kRudder]);
  } else {
    dxdt[kAileron] = dxdt[kElevator] = dxdt[kRudder] = 0.0;
  }
  if (p_.engine_tau_s > 0.0) {
    dt = std::clamp(x[kThrottle], 0.0, 1.0);
    dxdt[kThrottle] = (dt_cmd - x[kThrottle]) / p_.engine_tau_s;
  } else {
    dxdt[kThrottle] = 0.0;
  }

  const ForcesMoments6Dof fm = forces_moments_6dof(p_, x, da, de, dr, dt, env);
  const double* R = fm.R;

  // 위치 변화율: 대지속도 = R·v_r + wind_ned (DEC-023)
  const double vn = R[0] * ur + R[1] * vr + R[2] * wr + env.wind_ned_mps[0];
  const double ve = R[3] * ur + R[4] * vr + R[5] * wr + env.wind_ned_mps[1];
  const double vd = R[6] * ur + R[7] * vr + R[8] * wr + env.wind_ned_mps[2];
  geo::geodetic_rates(x[kLat], x[kAlt], vn, ve, vd, dxdt[kLat], dxdt[kLon], dxdt[kAlt]);

  // 병진 동역학 (식 3.15; 정상풍에서 v̇_r = f/m − ω×v_r)
  dxdt[kU] = r_rate * vr - q_rate * wr + fm.f_b[0] / p_.mass_kg;
  dxdt[kV] = p_rate * wr - r_rate * ur + fm.f_b[1] / p_.mass_kg;
  dxdt[kW] = q_rate * ur - p_rate * vr + fm.f_b[2] / p_.mass_kg;

  // 자세 쿼터니언 운동학 + Baumgarte 노름 안정화
  const double e0 = x[kQw], e1 = x[kQx], e2 = x[kQy], e3 = x[kQz];
  const double norm_err = 1.0 - (e0 * e0 + e1 * e1 + e2 * e2 + e3 * e3);
  dxdt[kQw] = 0.5 * (kQuatStabGain * norm_err * e0 - p_rate * e1 - q_rate * e2 - r_rate * e3);
  dxdt[kQx] = 0.5 * (p_rate * e0 + kQuatStabGain * norm_err * e1 + r_rate * e2 - q_rate * e3);
  dxdt[kQy] = 0.5 * (q_rate * e0 - r_rate * e1 + kQuatStabGain * norm_err * e2 + p_rate * e3);
  dxdt[kQz] = 0.5 * (r_rate * e0 + q_rate * e1 - p_rate * e2 + kQuatStabGain * norm_err * e3);

  // 회전 동역학 (식 3.17)
  const double jx = p_.jx_kgm2, jy = p_.jy_kgm2, jz = p_.jz_kgm2, jxz = p_.jxz_kgm2;
  const double gamma = jx * jz - jxz * jxz;
  const double g1 = (jxz * (jx - jy + jz)) / gamma;
  const double g2 = (jz * (jz - jy) + jxz * jxz) / gamma;
  const double g3 = jz / gamma;
  const double g4 = jxz / gamma;
  const double g5 = (jz - jx) / jy;
  const double g6 = jxz / jy;
  const double g7 = ((jx - jy) * jx + jxz * jxz) / gamma;
  const double g8 = jx / gamma;

  const double ell = fm.m_b[0], mm = fm.m_b[1], nn = fm.m_b[2];
  dxdt[kP] = g1 * p_rate * q_rate - g2 * q_rate * r_rate + g3 * ell + g4 * nn;
  dxdt[kQ] = g5 * p_rate * r_rate - g6 * (p_rate * p_rate - r_rate * r_rate) + mm / jy;
  dxdt[kR] = g7 * p_rate * q_rate - g1 * q_rate * r_rate + g4 * ell + g8 * nn;
}

bool Dof6Model::map_control(const swarm::v1::ControlOutput& cmd, std::span<double> u) const {
  if (cmd.cmd_case() != swarm::v1::ControlOutput::kActuator) return false;
  const auto& a = cmd.actuator();
  u[kAileronCmd] = a.aileron();
  u[kElevatorCmd] = a.elevator();
  u[kRudderCmd] = a.rudder();
  u[kThrottleCmd] = a.throttle();
  return true;
}

void Dof6Model::to_kinematic(std::span<const double> x, const Environment& env, KinematicSample& out) const {
  out.lat_deg = x[kLat] * kRadToDeg;
  out.lon_deg = x[kLon] * kRadToDeg;
  out.alt_m = x[kAlt];

  const double lim = p_.max_deflection_rad;
  const double da = std::clamp(x[kAileron], -lim, lim);
  const double de = std::clamp(x[kElevator], -lim, lim);
  const double dr = std::clamp(x[kRudder], -lim, lim);
  const double dt = std::clamp(x[kThrottle], 0.0, 1.0);
  const ForcesMoments6Dof fm = forces_moments_6dof(p_, x, da, de, dr, dt, env);
  const double* R = fm.R;

  const double ur = x[kU], vr = x[kV], wr = x[kW];
  out.vel_ned_mps[0] = R[0] * ur + R[1] * vr + R[2] * wr + env.wind_ned_mps[0];
  out.vel_ned_mps[1] = R[3] * ur + R[4] * vr + R[5] * wr + env.wind_ned_mps[1];
  out.vel_ned_mps[2] = R[6] * ur + R[7] * vr + R[8] * wr + env.wind_ned_mps[2];
  for (int i = 0; i < 4; ++i) out.quat_ned_frd[i] = fm.q_unit[i];
  out.rate_frd_rps[0] = x[kP];
  out.rate_frd_rps[1] = x[kQ];
  out.rate_frd_rps[2] = x[kR];

  // 관성 가속도 NED: a_n = R_n_b · (f_b / m) (IMP-DYN-013, DEC-134)
  const double ax_b = fm.f_b[0] / p_.mass_kg;
  const double ay_b = fm.f_b[1] / p_.mass_kg;
  const double az_b = fm.f_b[2] / p_.mass_kg;
  out.acc_ned_mps2[0] = R[0] * ax_b + R[1] * ay_b + R[2] * az_b;
  out.acc_ned_mps2[1] = R[3] * ax_b + R[4] * ay_b + R[5] * az_b;
  out.acc_ned_mps2[2] = R[6] * ax_b + R[7] * ay_b + R[8] * az_b;
}

void Dof6Model::compute_acc_ned(std::span<const double> x, std::span<const double> u, const Environment& env,
                                double acc_ned[3]) const {
  const double lim = p_.max_deflection_rad;
  const double da = (p_.act_bw_rps > 0.0 || u.size() < kInputSize) ? std::clamp(x[kAileron], -lim, lim)
                                                                   : std::clamp(u[kAileronCmd], -lim, lim);
  const double de = (p_.act_bw_rps > 0.0 || u.size() < kInputSize) ? std::clamp(x[kElevator], -lim, lim)
                                                                   : std::clamp(u[kElevatorCmd], -lim, lim);
  const double dr = (p_.act_bw_rps > 0.0 || u.size() < kInputSize) ? std::clamp(x[kRudder], -lim, lim)
                                                                   : std::clamp(u[kRudderCmd], -lim, lim);
  const double dt = (p_.engine_tau_s > 0.0 || u.size() < kInputSize) ? std::clamp(x[kThrottle], 0.0, 1.0)
                                                                     : std::clamp(u[kThrottleCmd], 0.0, 1.0);
  const ForcesMoments6Dof fm = forces_moments_6dof(p_, x, da, de, dr, dt, env);
  const double* R = fm.R;
  const double ax_b = fm.f_b[0] / p_.mass_kg;
  const double ay_b = fm.f_b[1] / p_.mass_kg;
  const double az_b = fm.f_b[2] / p_.mass_kg;
  acc_ned[0] = R[0] * ax_b + R[1] * ay_b + R[2] * az_b;
  acc_ned[1] = R[3] * ax_b + R[4] * ay_b + R[5] * az_b;
  acc_ned[2] = R[6] * ax_b + R[7] * ay_b + R[8] * az_b;
}

void Dof6Model::from_kinematic(const KinematicSample& in, std::span<double> x) const {
  x[kLat] = in.lat_deg * kDegToRad;
  x[kLon] = in.lon_deg * kDegToRad;
  x[kAlt] = in.alt_m;

  double q[4];
  normalize_quat(in.quat_ned_frd, q);
  const double vn = in.vel_ned_mps[0], ve = in.vel_ned_mps[1], vd = in.vel_ned_mps[2];
  const double vh = std::hypot(vn, ve);
  const double va = std::sqrt(vh * vh + vd * vd);

  // 시나리오가 자세(attitude)를 생략해 기본 항등 쿼터니언으로 들어온 경우, 수평 속도 방위각으로 기수를 정렬한다
  const bool default_quat = (std::abs(q[0] - 1.0) < 1e-12 && std::abs(q[1]) < 1e-12 && std::abs(q[2]) < 1e-12 &&
                             std::abs(q[3]) < 1e-12);
  const bool zero_rates = (std::abs(in.rate_frd_rps[0]) < 1e-12 && std::abs(in.rate_frd_rps[1]) < 1e-12 &&
                           std::abs(in.rate_frd_rps[2]) < 1e-12);
  if (default_quat && zero_rates && vh > 1.0 && std::abs(std::atan2(ve, vn)) > 0.05) {
    const double yaw = std::atan2(ve, vn);
    const double pitch = std::atan2(-vd, vh);
    geo::euler_to_quat(yaw, pitch, 0.0, q);
  }

  double R[9];
  quat_to_rot(q, R);
  // v_r = R^T · vel_ned (대기속도로 해석, api/dynamics.hpp 계약)
  x[kU] = R[0] * vn + R[3] * ve + R[6] * vd;
  x[kV] = R[1] * vn + R[4] * ve + R[7] * vd;
  x[kW] = R[2] * vn + R[5] * ve + R[8] * vd;
  for (int i = 0; i < 4; ++i) x[kQw + i] = q[i];
  x[kP] = in.rate_frd_rps[0];
  x[kQ] = in.rate_frd_rps[1];
  x[kR] = in.rate_frd_rps[2];

  // 구동기·엔진 초기 상태를 현재 속도·고도(ISA ρ(alt0))의 트림으로 맞춘다 (DEC-133)
  const double va_trim = std::clamp(va > 1.0 ? va : 25.0, p_.min_speed_mps, p_.max_speed_mps);
  const TrimResult tr = compute_trim(va_trim, 0.0, Environment{}, in.alt_m);
  x[kAileron] = tr.aileron;
  x[kElevator] = tr.elevator;
  x[kRudder] = tr.rudder;
  x[kThrottle] = tr.throttle;
}

void Dof6Model::error_scale(std::span<double> abs_scale, std::span<double> rel_scale) const {
  std::fill(abs_scale.begin(), abs_scale.end(), 1.0);
  std::fill(rel_scale.begin(), rel_scale.end(), 1.0);
  abs_scale[kLat] = abs_scale[kLon] = 1.0 / geo::kWgs84A;
  rel_scale[kLat] = rel_scale[kLon] = 0.0;
}

Dof6Model::TrimResult Dof6Model::compute_trim(double va_mps, double gamma_rad, const Environment& env,
                                              double alt_m) const {
  Environment env_still = env;
  env_still.wind_ned_mps[0] = env_still.wind_ned_mps[1] = env_still.wind_ned_mps[2] = 0.0;

  const double lim = p_.max_deflection_rad;
  const std::array<double, 7> lo = {-0.4, -1.2, -0.5, -lim, -lim, -lim, 0.0};
  const std::array<double, 7> hi = {0.4, 1.2, 0.5, lim, lim, lim, 1.0};
  std::array<double, 7> z = {0.05, 0.05 + gamma_rad, 0.0, 0.0, -0.1, 0.0, 0.5};

  auto eval_resid = [&](const std::array<double, 7>& zv) {
    std::array<double, kStateSize> x{};
    std::array<double, kInputSize> u{};
    std::array<double, kStateSize> d{};
    const double alpha = zv[0], theta = zv[1], phi = zv[2];
    const double da = zv[3], de = zv[4], dr = zv[5], dt = zv[6];
    x[kAlt] = alt_m;
    x[kU] = va_mps * std::cos(alpha);
    x[kV] = 0.0;
    x[kW] = va_mps * std::sin(alpha);
    double q[4];
    geo::euler_to_quat(0.0, theta, phi, q);
    for (int i = 0; i < 4; ++i) x[kQw + i] = q[i];
    x[kAileron] = da;
    x[kElevator] = de;
    x[kRudder] = dr;
    x[kThrottle] = dt;
    u = {da, de, dr, dt};
    derivatives(0.0, x, u, env_still, d);

    double R[9];
    quat_to_rot(q, R);
    const double vn = R[0] * x[kU] + R[2] * x[kW];
    const double ve = R[3] * x[kU] + R[5] * x[kW];
    const double vd = R[6] * x[kU] + R[8] * x[kW];
    const double vnorm = std::sqrt(vn * vn + ve * ve + vd * vd);
    const double gam = (vnorm > 1e-9) ? std::asin(std::clamp(-vd / vnorm, -1.0, 1.0)) : 0.0;

    return std::array<double, 7>{d[kU], d[kV], d[kW], d[kP], d[kQ], d[kR], 10.0 * (gam - gamma_rad)};
  };

  auto norm2 = [](const std::array<double, 7>& r) {
    double s = 0.0;
    for (double v : r) s += v * v;
    return s;
  };

  auto r = eval_resid(z);
  double cost = norm2(r);
  double mu = 1e-8;
  for (int iter = 0; iter < 50 && std::sqrt(cost) > 1e-12; ++iter) {
    std::array<std::array<double, 7>, 7> J{};
    constexpr double eps = 1e-6;
    for (int j = 0; j < 7; ++j) {
      auto zp = z, zm = z;
      zp[j] = std::min(hi[j], z[j] + eps);
      zm[j] = std::max(lo[j], z[j] - eps);
      const double denom = zp[j] - zm[j];
      const auto rp = eval_resid(zp);
      const auto rm = eval_resid(zm);
      for (int i = 0; i < 7; ++i) J[i][j] = (rp[i] - rm[i]) / denom;
    }

    // 정규 방정식 (J^T J + mu I) dz = -J^T r
    std::array<std::array<double, 7>, 7> H{};
    std::array<double, 7> g{};
    for (int i = 0; i < 7; ++i) {
      for (int j = 0; j < 7; ++j) {
        double s = 0.0;
        for (int k = 0; k < 7; ++k) s += J[k][i] * J[k][j];
        H[i][j] = s;
      }
      H[i][i] += mu;
      double gs = 0.0;
      for (int k = 0; k < 7; ++k) gs -= J[k][i] * r[k];
      g[i] = gs;
    }

    std::array<double, 7> dz{};
    if (!solve_7x7(H, g, dz)) {
      mu *= 10.0;
      continue;
    }
    std::array<double, 7> zn{};
    for (int j = 0; j < 7; ++j) zn[j] = std::clamp(z[j] + dz[j], lo[j], hi[j]);
    const auto rn = eval_resid(zn);
    const double cn = norm2(rn);
    if (cn < cost) {
      z = zn;
      r = rn;
      cost = cn;
      mu = std::max(mu * 0.2, 1e-12);
    } else {
      mu = std::min(mu * 10.0, 1e6);
    }
  }

  TrimResult out;
  out.alpha = z[0];
  out.theta = z[1];
  out.phi = z[2];
  out.aileron = z[3];
  out.elevator = z[4];
  out.rudder = z[5];
  out.throttle = z[6];
  out.residual = std::sqrt(cost);
  out.ok = std::isfinite(out.residual) && out.residual < 1e-5;
  return out;
}

Dof6Model::TrimResult Dof6Model::make_trim_state(double lat_deg, double lon_deg, double alt_m, double va_mps,
                                                 double yaw_rad, double gamma_rad, const Environment& env,
                                                 std::span<double> x, std::span<double> u) const {
  const TrimResult tr = compute_trim(va_mps, gamma_rad, env, alt_m);
  std::fill(x.begin(), x.end(), 0.0);
  x[kLat] = lat_deg * kDegToRad;
  x[kLon] = lon_deg * kDegToRad;
  x[kAlt] = alt_m;
  x[kU] = va_mps * std::cos(tr.alpha);
  x[kV] = 0.0;
  x[kW] = va_mps * std::sin(tr.alpha);
  double q[4];
  geo::euler_to_quat(yaw_rad, tr.theta, tr.phi, q);
  for (int i = 0; i < 4; ++i) x[kQw + i] = q[i];
  x[kP] = x[kQ] = x[kR] = 0.0;
  x[kAileron] = tr.aileron;
  x[kElevator] = tr.elevator;
  x[kRudder] = tr.rudder;
  x[kThrottle] = tr.throttle;
  if (u.size() >= kInputSize) {
    u[kAileronCmd] = tr.aileron;
    u[kElevatorCmd] = tr.elevator;
    u[kRudderCmd] = tr.rudder;
    u[kThrottleCmd] = tr.throttle;
  }
  return tr;
}

}  // namespace swarm::dyn
