// IMP-DYN-016, IMP-DYN-017 (DEC-146): 17상태 쿼터니언 6-DoF 전투기 동역학 + FLCS/CAS + 외루프 GNC
// 공개 원천: ref/dof6_fighters/DATA_SPEC.md (F-16C NASA TP-1538, F/A-18C NASA TM-110216, F-15C JSBSim)
#include "swarm/dyn/dof6_fighter.hpp"

#include <algorithm>
#include <cmath>
#include <numbers>
#include <stdexcept>

#include "swarm/dyn/dof5_f16.hpp"
#include "swarm/dyn/geo.hpp"
#include "swarm/v1/fa.pb.h"

namespace swarm::dyn {
namespace {

using geo::kDegToRad;
using geo::kRadToDeg;
constexpr double kPi = std::numbers::pi;
constexpr double kQuatStabGain = 20.0;

void normalize_q(const double in[4], double out[4]) {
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

void quat_to_rot(const double q[4], double R[9]) {
  const double w = q[0], x = q[1], y = q[2], z = q[3];
  R[0] = 1.0 - 2.0 * (y * y + z * z);
  R[1] = 2.0 * (x * y - w * z);
  R[2] = 2.0 * (x * z + w * y);
  R[3] = 2.0 * (x * y + w * z);
  R[4] = 1.0 - 2.0 * (x * x + z * z);
  R[5] = 2.0 * (y * z - w * x);
  R[6] = 2.0 * (x * z - w * y);
  R[7] = 2.0 * (y * z + w * x);
  R[8] = 1.0 - 2.0 * (x * x + y * y);
}

void quat_to_euler(const double q[4], double& roll, double& pitch, double& yaw) {
  const double w = q[0], x = q[1], y = q[2], z = q[3];
  roll = std::atan2(2.0 * (w * x + y * z), 1.0 - 2.0 * (x * x + y * y));
  const double sp = std::clamp(2.0 * (w * y - z * x), -1.0, 1.0);
  pitch = std::asin(sp);
  yaw = std::atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z));
}

double wrap_pi(double a) {
  while (a > kPi) a -= 2.0 * kPi;
  while (a < -kPi) a += 2.0 * kPi;
  return a;
}

struct FighterFM {
  double q_u[4];
  double R[9];
  double va;
  double alpha;
  double beta;
  double qbar;
  double mach;
  double thrust_n;
  double f_aero[3];
  double f_total[3];  // aero + thrust + gravity (body FRD)
  double m_aero[3];   // L, M, N (body FRD)
  double nz_body;     // -f_aero_z / (m*g) (양의 수직하중배수)
};

// 비선형 포스트스톨 양력·항력 및 6-DoF 힘·모멘트 합성 (DATA_SPEC.md §4.2)
FighterFM compute_fm(const Dof6FighterModel& model, std::span<const double> x, const Environment& env) {
  const auto& p = model.params();
  FighterFM fm{};
  const double qin[4] = {x[Dof6FighterModel::kQw], x[Dof6FighterModel::kQx], x[Dof6FighterModel::kQy],
                         x[Dof6FighterModel::kQz]};
  normalize_q(qin, fm.q_u);
  quat_to_rot(fm.q_u, fm.R);

  const double alt = std::clamp(x[Dof6FighterModel::kAlt], -500.0, p.max_alt_m);
  const auto isa = Dof5F16Model::isa_atmosphere(alt);

  const double u_b = x[Dof6FighterModel::kU];
  const double v_b = x[Dof6FighterModel::kV];
  const double w_b = x[Dof6FighterModel::kW];
  fm.va = std::sqrt(u_b * u_b + v_b * v_b + w_b * w_b);
  const double va_eff = std::max(fm.va, 1.0);
  fm.alpha = std::atan2(w_b, std::abs(u_b) > 1e-3 ? u_b : (u_b >= 0.0 ? 1e-3 : -1e-3));
  fm.beta = std::asin(std::clamp(v_b / va_eff, -1.0, 1.0));
  fm.mach = fm.va / std::max(isa.a_sound_mps, 250.0);
  fm.qbar = 0.5 * isa.rho_kgpm3 * fm.va * fm.va;

  const double pr = x[Dof6FighterModel::kP];
  const double qr = x[Dof6FighterModel::kQ];
  const double rr = x[Dof6FighterModel::kR];
  const double de = x[Dof6FighterModel::kDe];
  const double da = x[Dof6FighterModel::kDa];
  const double dr = x[Dof6FighterModel::kDr];

  // 선형 + 포스트스톨 시그모이드 블렌딩 양력/항력 (선형 순항 영역에서는 정확히 0)
  const double a_abs = std::abs(fm.alpha);
  const double s_stall =
      a_abs < 0.75 * p.alpha_stall_rad ? 0.0 : 1.0 / (1.0 + std::exp(-14.0 * (a_abs - p.alpha_stall_rad)));
  const double cl_lin = std::clamp(p.cl0 + p.cl_alpha * fm.alpha, -p.cl_max, p.cl_max);
  const double cl_post = 1.15 * std::sin(2.0 * fm.alpha);
  const double cl = (1.0 - s_stall) * cl_lin + s_stall * cl_post;

  // 천음속 파동항력 가산 (M > 0.85)
  const double wave_cd = fm.mach > 0.85 ? 0.042 * std::min(1.0, (fm.mach - 0.85) / 0.25) : 0.0;
  const double cd = p.cd0 + wave_cd + p.k_induced * cl * cl + 1.1 * s_stall * std::sin(fm.alpha) * std::sin(fm.alpha);

  const double ca = std::cos(fm.alpha);
  const double sa = std::sin(fm.alpha);
  const double c_half = p.chord_m / (2.0 * va_eff);
  const double b_half = p.wing_span_m / (2.0 * va_eff);

  const double cx = -cd * ca + cl * sa + c_half * p.cx_q * qr;
  const double cy = p.cy_beta * fm.beta + p.cy_dr * dr;
  const double cz = -cd * sa - cl * ca + p.cz_de * de + c_half * p.cz_q * qr;

  const double qS = fm.qbar * p.wing_area_m2;
  fm.f_aero[0] = qS * cx;
  fm.f_aero[1] = qS * cy;
  fm.f_aero[2] = qS * cz;

  // 모멘트 계수 (고받음각 시 cm 피치다운 복원항 추가해 딥스톨 발산 방지)
  const double cm_stall = -0.35 * s_stall * (fm.alpha > 0.0 ? 1.0 : -1.0);
  const double cl_mom = p.cl_beta * fm.beta + p.cl_da * da + p.cl_dr * dr + b_half * (p.cl_p * pr + p.cl_r * rr);
  const double cm_mom = p.cm0 + p.cm_alpha * fm.alpha + cm_stall + p.cm_de * de + c_half * p.cm_q * qr;
  const double cn_mom = p.cn_beta * fm.beta + p.cn_da * da + p.cn_dr * dr + b_half * (p.cn_p * pr + p.cn_r * rr);

  fm.m_aero[0] = qS * p.wing_span_m * cl_mom;
  fm.m_aero[1] = qS * p.chord_m * cm_mom;
  fm.m_aero[2] = qS * p.wing_span_m * cn_mom;

  fm.thrust_n = model.thrust_from_pa(alt, fm.mach, x[Dof6FighterModel::kPower]);

  // 중력 (NED [0, 0, m*g] -> Body R^T * [0, 0, m*g] = [R[6], R[7], R[8]] * m*g)
  const double mg = p.mass_kg * env.gravity_mps2;
  fm.f_total[0] = fm.f_aero[0] + fm.thrust_n + mg * fm.R[6];
  fm.f_total[1] = fm.f_aero[1] + mg * fm.R[7];
  fm.f_total[2] = fm.f_aero[2] + mg * fm.R[8];

  fm.nz_body = -fm.f_aero[2] / std::max(mg, 1.0);
  return fm;
}

}  // namespace

// --- 3기종 프리셋 (ref/dof6_fighters/DATA_SPEC.md §2~§3) ---
Dof6FighterModel::Params Dof6FighterModel::Params::f16_dof6() {
  return Params{};  // 기본값이 F-16C NASA TP-1538
}

Dof6FighterModel::Params Dof6FighterModel::Params::fa18_dof6() {
  Params p;
  p.mass_kg = 15059.3;
  p.wing_area_m2 = 37.161;
  p.wing_span_m = 11.406;
  p.chord_m = 3.5113;
  p.ixx_kgm2 = 31183.8;
  p.iyy_kgm2 = 205125.8;
  p.izz_kgm2 = 230414.5;
  p.ixz_kgm2 = -4028.1;
  p.h_eng_kgm2ps = 220.0;

  p.thrust_idle_sl_n = 6500.0;
  p.thrust_mil_sl_n = 97800.0;
  p.thrust_max_sl_n = 142400.0;
  p.tau_power_s = 0.40;

  // High-AOA Radius Fighter 특성 (NASA TM-110216)
  p.cl0 = 0.06;
  p.cl_alpha = 4.35;
  p.cl_max = 2.15;
  p.alpha_stall_rad = 42.0 * kDegToRad;
  p.cd0 = 0.028;
  p.k_induced = 0.165;
  p.cm0 = -0.015;
  p.cm_alpha = -0.18;  // 약정적 안정
  p.cm_de = -0.85;
  p.cm_q = -14.0;

  p.de_min_rad = -24.0 * kDegToRad;
  p.de_max_rad = 10.5 * kDegToRad;
  p.de_rate_max_rps = 40.0 * kDegToRad;
  p.da_min_rad = -25.0 * kDegToRad;
  p.da_max_rad = 45.0 * kDegToRad;
  p.da_rate_max_rps = 100.0 * kDegToRad;
  p.dr_min_rad = -30.0 * kDegToRad;
  p.dr_max_rad = 30.0 * kDegToRad;
  p.dr_rate_max_rps = 61.0 * kDegToRad;

  p.alpha_lim_rad = 40.0 * kDegToRad;
  p.nz_max = 7.5;
  p.roll_rate_max_rps = 180.0 * kDegToRad;
  p.min_speed_mps = 45.0;
  p.max_speed_mps = 620.0;
  return p;
}

Dof6FighterModel::Params Dof6FighterModel::Params::f15_dof6() {
  Params p;
  p.mass_kg = 16556.0;
  p.wing_area_m2 = 56.485;
  p.wing_span_m = 13.055;
  p.chord_m = 4.8616;
  p.ixx_kgm2 = 38912.0;
  p.iyy_kgm2 = 223845.5;
  p.izz_kgm2 = 254758.2;
  p.ixz_kgm2 = 705.0;
  p.h_eng_kgm2ps = 320.0;

  // 쌍발 F100-PW-220 고추력 Energy/Vertical 특성
  p.thrust_idle_sl_n = 8000.0;
  p.thrust_mil_sl_n = 129800.0;
  p.thrust_max_sl_n = 211400.0;
  p.tau_power_s = 0.45;

  p.cl0 = 0.04;
  p.cl_alpha = 4.05;
  p.cl_max = 1.85;
  p.alpha_stall_rad = 29.0 * kDegToRad;
  p.cd0 = 0.021;
  p.k_induced = 0.135;
  p.cm0 = -0.015;
  p.cm_alpha = -0.22;
  p.cm_de = -0.82;
  p.cm_q = -13.5;

  p.de_min_rad = -29.0 * kDegToRad;
  p.de_max_rad = 15.0 * kDegToRad;
  p.de_rate_max_rps = 50.0 * kDegToRad;
  p.da_min_rad = -20.0 * kDegToRad;
  p.da_max_rad = 20.0 * kDegToRad;
  p.da_rate_max_rps = 80.0 * kDegToRad;
  p.dr_min_rad = -30.0 * kDegToRad;
  p.dr_max_rad = 30.0 * kDegToRad;
  p.dr_rate_max_rps = 90.0 * kDegToRad;

  p.alpha_lim_rad = 28.0 * kDegToRad;
  p.nz_max = 9.0;
  p.roll_rate_max_rps = 190.0 * kDegToRad;
  p.min_speed_mps = 55.0;
  p.max_speed_mps = 850.0;
  return p;
}

Dof6FighterModel::Params Dof6FighterModel::Params::from_airframe(std::string_view name) {
  if (name.empty() || name == "f16" || name == "f16_dof6" || name == "generic") return f16_dof6();
  if (name == "fa18" || name == "fa18_dof6") return fa18_dof6();
  if (name == "f15" || name == "f15_dof6") return f15_dof6();
  throw std::invalid_argument("dof6_fighter: unknown airframe '" + std::string(name) + "'");
}

bool Dof6FighterModel::Params::is_known_airframe(std::string_view name) {
  return name.empty() || name == "f16" || name == "f16_dof6" || name == "generic" || name == "fa18" ||
         name == "fa18_dof6" || name == "f15" || name == "f15_dof6";
}

// --- 추진 및 헬퍼 ---
double Dof6FighterModel::throttle_to_pc(double throttle) const {
  const double th = std::clamp(throttle, 0.0, p_.max_throttle);
  if (th <= 1.0) return 50.0 * th;
  return 50.0 + 50.0 * (th - 1.0) / std::max(p_.max_throttle - 1.0, 1e-6);
}

double Dof6FighterModel::pc_to_throttle(double pc) const {
  const double c = std::clamp(pc, 0.0, 100.0);
  if (c <= 50.0) return c / 50.0;
  return 1.0 + (c - 50.0) / 50.0 * (p_.max_throttle - 1.0);
}

double Dof6FighterModel::thrust_from_pa(double alt_m, double mach, double pa) const {
  const auto isa = Dof5F16Model::isa_atmosphere(std::clamp(alt_m, 0.0, p_.max_alt_m));
  const double sigma = isa.rho_kgpm3 / 1.225;
  const double alt_scale = std::pow(std::clamp(sigma, 0.05, 1.0), 0.72);
  const double mach_scale = 1.0 + 0.18 * std::clamp(mach, 0.0, 1.6);
  const double p_clamped = std::clamp(pa, 0.0, 100.0);
  double t_sl = 0.0;
  if (p_clamped < 50.0) {
    t_sl = p_.thrust_idle_sl_n + (p_.thrust_mil_sl_n - p_.thrust_idle_sl_n) * (p_clamped / 50.0);
  } else {
    t_sl = p_.thrust_mil_sl_n + (p_.thrust_max_sl_n - p_.thrust_mil_sl_n) * ((p_clamped - 50.0) / 50.0);
  }
  return t_sl * alt_scale * mach_scale;
}

void Dof6FighterModel::normalize_state_quat(std::span<double> x) {
  const double in[4] = {x[kQw], x[kQx], x[kQy], x[kQz]};
  double out[4]{};
  normalize_q(in, out);
  x[kQw] = out[0];
  x[kQx] = out[1];
  x[kQy] = out[2];
  x[kQz] = out[3];
}

double Dof6FighterModel::quat_norm(std::span<const double> x) {
  return std::sqrt(x[kQw] * x[kQw] + x[kQx] * x[kQx] + x[kQy] * x[kQy] + x[kQz] * x[kQz]);
}

void Dof6FighterModel::aero_angles(std::span<const double> x, double& va, double& alpha_rad, double& beta_rad) {
  const double u = x[kU], v = x[kV], w = x[kW];
  va = std::sqrt(u * u + v * v + w * w);
  alpha_rad = std::atan2(w, std::abs(u) > 1e-3 ? u : (u >= 0.0 ? 1e-3 : -1e-3));
  beta_rad = std::asin(std::clamp(v / std::max(va, 1.0), -1.0, 1.0));
}

// --- 내루프 FLCS / CAS (IMP-DYN-017) ---
Dof6FighterModel::SurfaceCmd Dof6FighterModel::flcs_control(std::span<const double> x, double nz_cmd,
                                                            double p_cmd_rps, double throttle_cmd,
                                                            const Environment& env) const {
  const FighterFM fm = compute_fm(*this, x, env);
  const double qbar = std::max(fm.qbar, 400.0);
  const double mg = p_.mass_kg * env.gravity_mps2;

  // 1) 종축 Nz/alpha CAS + AOA 리미터 + 피치댐퍼 (F-16 RSS 안정화 포함)
  const double nz_lim = std::clamp(nz_cmd, p_.nz_min, p_.nz_max);
  const double cl_req = (nz_lim * mg) / std::max(qbar * p_.wing_area_m2, 1.0);
  const double alpha_des = std::clamp((cl_req - p_.cl0) / std::max(p_.cl_alpha, 0.5), p_.alpha_min_rad, p_.alpha_lim_rad);

  // 피드포워드 트림 엘리베이터 (cm0 + cm_alpha*alpha + cm_de*de_ff = 0)
  const double de_ff = -(p_.cm0 + p_.cm_alpha * fm.alpha) / p_.cm_de;
  // 동압 스케일링 이득 (고속 과민 방지, 저속 조종성 확보)
  const double q_scale = std::clamp(22000.0 / qbar, 0.35, 2.2);
  const double alpha_err = alpha_des - fm.alpha;
  const double nz_err = nz_lim - fm.nz_body;
  // +de = 기수 내림(alpha 감소), -de = 기수 올림(alpha 증가)
  double de_cmd = de_ff - q_scale * (2.6 * alpha_err + 0.08 * nz_err) + q_scale * 0.75 * x[kQ];
  // AOA 초과 시 강제 기수 하강 보호
  if (fm.alpha > p_.alpha_lim_rad) {
    de_cmd += 3.5 * (fm.alpha - p_.alpha_lim_rad);
  } else if (fm.alpha < p_.alpha_min_rad) {
    de_cmd -= 3.5 * (p_.alpha_min_rad - fm.alpha);
  }
  de_cmd = std::clamp(de_cmd, p_.de_min_rad, p_.de_max_rad);

  // 2) 횡·방향축 롤레이트 CAS + ARI + 요댐퍼 + beta->0 턴 코디네이션
  const double p_lim = std::clamp(p_cmd_rps, -p_.roll_rate_max_rps, p_.roll_rate_max_rps);
  const double da_cmd =
      std::clamp(q_scale * (0.45 * (p_lim - x[kP]) - 0.15 * fm.beta), p_.da_min_rad, p_.da_max_rad);

  // 요댐퍼 + 횡미끄럼각 억제 + ARI (에일러론 역요 보상)
  const double ari = -0.18 * da_cmd;
  const double dr_cmd = std::clamp(ari + q_scale * (1.8 * fm.beta + 0.65 * x[kR]), p_.dr_min_rad, p_.dr_max_rad);

  SurfaceCmd out;
  out.de_cmd_rad = de_cmd;
  out.da_cmd_rad = da_cmd;
  out.dr_cmd_rad = dr_cmd;
  out.throttle = std::clamp(throttle_cmd, 0.0, p_.max_throttle);
  return out;
}

// --- 외루프 GNC: KinematicCmd -> FLCS (IMP-DYN-017) ---
Dof6FighterModel::SurfaceCmd Dof6FighterModel::gnc_kinematic(std::span<const double> x, double speed_mps,
                                                             double bank_rad, double climb_rate_mps,
                                                             const Environment& env) const {
  const double qin[4] = {x[kQw], x[kQx], x[kQy], x[kQz]};
  double qu[4], R[9];
  normalize_q(qin, qu);
  quat_to_rot(qu, R);

  double roll = 0.0, pitch = 0.0, yaw = 0.0;
  quat_to_euler(qu, roll, pitch, yaw);

  const double v_ned_d = R[6] * x[kU] + R[7] * x[kV] + R[8] * x[kW];
  const double climb_cur = -v_ned_d;
  const double va = std::max(std::sqrt(x[kU] * x[kU] + x[kV] * x[kV] + x[kW] * x[kW]), 25.0);

  // 뱅크 추종 롤레이트
  const double bank_des = std::clamp(bank_rad, -82.0 * kDegToRad, 82.0 * kDegToRad);
  const double p_cmd = std::clamp(3.2 * wrap_pi(bank_des - roll), -p_.roll_rate_max_rps, p_.roll_rate_max_rps);

  // 수평 선회 하중배수 + 상승률 추종 Nz (유도항력 에너지 급감 방지)
  const double cos_bank = std::max(std::cos(roll), 0.20);
  const double nz_turn = 1.0 / cos_bank;
  const double climb_err = climb_rate_mps - climb_cur;
  const double nz_climb = std::clamp(0.05 * climb_err, -2.0, 2.2);
  const double nz_cmd = std::clamp(nz_turn + nz_climb, std::max(p_.nz_min, -2.0), std::min(p_.nz_max, 3.8));

  // 오토스로틀 (공력 항력 피드포워드 + 속도 오차 + 상승률 피드포워드)
  const double spd_des = std::clamp(speed_mps, p_.min_speed_mps + 15.0, p_.max_speed_mps);
  const auto isa = Dof5F16Model::isa_atmosphere(std::clamp(x[kAlt], 0.0, p_.max_alt_m));
  const double mach = va / std::max(isa.a_sound_mps, 250.0);
  const double qS = 0.5 * isa.rho_kgpm3 * va * va * p_.wing_area_m2;
  const double cl_est = std::clamp((nz_cmd * p_.mass_kg * env.gravity_mps2) / std::max(qS, 1.0), -p_.cl_max, p_.cl_max);
  const double drag_est = qS * (p_.cd0 + p_.k_induced * cl_est * cl_est);
  const double t_req = drag_est + p_.mass_kg * env.gravity_mps2 * std::clamp(climb_rate_mps / va, -0.8, 0.8) +
                       p_.mass_kg * 3.5 * (spd_des - va);
  const double t_idle = thrust_from_pa(x[kAlt], mach, 0.0);
  const double t_mil = thrust_from_pa(x[kAlt], mach, 50.0);
  const double t_max = thrust_from_pa(x[kAlt], mach, 100.0);
  double pa_ff = 0.0;
  if (t_req <= t_idle) {
    pa_ff = 0.0;
  } else if (t_req <= t_mil) {
    pa_ff = 50.0 * (t_req - t_idle) / std::max(t_mil - t_idle, 1.0);
  } else {
    pa_ff = 50.0 + 50.0 * (t_req - t_mil) / std::max(t_max - t_mil, 1.0);
  }
  const double throttle = std::clamp(pc_to_throttle(pa_ff), 0.0, p_.max_throttle);

  return flcs_control(x, nz_cmd, p_cmd, throttle, env);
}

// --- 외루프 GNC: HsaCommand -> FLCS (IMP-DYN-017) ---
Dof6FighterModel::SurfaceCmd Dof6FighterModel::gnc_hsa(std::span<const double> x, double heading_rad,
                                                       double speed_mps, double alt_m,
                                                       const Environment& env) const {
  const double qin[4] = {x[kQw], x[kQx], x[kQy], x[kQz]};
  double qu[4], R[9];
  normalize_q(qin, qu);
  quat_to_rot(qu, R);

  const double vn = R[0] * x[kU] + R[1] * x[kV] + R[2] * x[kW];
  const double ve = R[3] * x[kU] + R[4] * x[kV] + R[5] * x[kW];
  const double chi = std::atan2(ve, vn);
  const double hdg_err = wrap_pi(heading_rad - chi);
  const double bank_cmd = std::clamp(4.5 * hdg_err, -63.0 * kDegToRad, 63.0 * kDegToRad);

  const double alt_err = alt_m - x[kAlt];
  const double climb_cmd = std::clamp(0.28 * alt_err, -50.0, 55.0);

  return gnc_kinematic(x, speed_mps, bank_cmd, climb_cmd, env);
}

// --- 17상태 6-DoF 미분방정식 (IMP-DYN-016) ---
void Dof6FighterModel::derivatives(double /*t*/, std::span<const double> x, std::span<const double> u,
                                   const Environment& env, std::span<double> dxdt) const {
  std::fill(dxdt.begin(), dxdt.end(), 0.0);
  const FighterFM fm = compute_fm(*this, x, env);

  // 입력 모드 해석 (0=Actuator, 1=Attitude->FLCS, 2=Kinematic->GNC+FLCS)
  SurfaceCmd sc{};
  if (u[kMode] > 1.5) {
    sc = gnc_kinematic(x, u[kIn0], u[kIn1], u[kIn2], env);
  } else if (u[kMode] > 0.5) {
    // AttitudeCmd: roll_rad=bank_cmd, pitch_rad=alpha_or_pitch_cmd, throttle=delta_th
    const double qin[4] = {x[kQw], x[kQx], x[kQy], x[kQz]};
    double qu[4];
    normalize_q(qin, qu);
    double roll = 0.0, pitch = 0.0, yaw = 0.0;
    quat_to_euler(qu, roll, pitch, yaw);
    const double p_cmd = std::clamp(3.2 * wrap_pi(u[kIn0] - roll), -p_.roll_rate_max_rps, p_.roll_rate_max_rps);
    // pitch_rad를 목표 받음각 또는 Nz 환산 (5-DoF AttitudeCmd와 정합)
    const double qS = std::max(fm.qbar * p_.wing_area_m2, 1.0);
    const double cl_cmd = std::clamp(p_.cl0 + p_.cl_alpha * u[kIn1], -p_.cl_max, p_.cl_max);
    const double nz_cmd = std::clamp((qS * cl_cmd) / (p_.mass_kg * env.gravity_mps2), p_.nz_min, p_.nz_max);
    sc = flcs_control(x, nz_cmd, p_cmd, u[kIn3], env);
  } else {
    sc.da_cmd_rad = std::clamp(u[kIn0], p_.da_min_rad, p_.da_max_rad);
    sc.de_cmd_rad = std::clamp(u[kIn1], p_.de_min_rad, p_.de_max_rad);
    sc.dr_cmd_rad = std::clamp(u[kIn2], p_.dr_min_rad, p_.dr_max_rad);
    sc.throttle = std::clamp(u[kIn3], 0.0, p_.max_throttle);
  }

  // 1) 위치 미분 (NED 속도 + 바람 -> 측지 위경도·고도)
  const double vn = fm.R[0] * x[kU] + fm.R[1] * x[kV] + fm.R[2] * x[kW] + env.wind_ned_mps[0];
  const double ve = fm.R[3] * x[kU] + fm.R[4] * x[kV] + fm.R[5] * x[kW] + env.wind_ned_mps[1];
  const double vd = fm.R[6] * x[kU] + fm.R[7] * x[kV] + fm.R[8] * x[kW] + env.wind_ned_mps[2];
  double dlat = 0.0, dlon = 0.0, dalt = 0.0;
  geo::geodetic_rates(x[kLat], x[kAlt], vn, ve, vd, dlat, dlon, dalt);
  dxdt[kLat] = dlat;
  dxdt[kLon] = dlon;
  dxdt[kAlt] = dalt;

  // 2) 병진 가속도 (FRD)
  const double pr = x[kP], qr = x[kQ], rr = x[kR];
  const double u_b = x[kU], v_b = x[kV], w_b = x[kW];
  dxdt[kU] = rr * v_b - qr * w_b + fm.f_total[0] / p_.mass_kg;
  dxdt[kV] = pr * w_b - rr * u_b + fm.f_total[1] / p_.mass_kg;
  dxdt[kW] = qr * u_b - pr * v_b + fm.f_total[2] / p_.mass_kg;

  // 3) 쿼터니언 미분 + Baumgarte 노름 안정화
  const double qw = x[kQw], qx = x[kQx], qy = x[kQy], qz = x[kQz];
  const double q_err = 1.0 - (qw * qw + qx * qx + qy * qy + qz * qz);
  dxdt[kQw] = 0.5 * (-pr * qx - qr * qy - rr * qz) + kQuatStabGain * q_err * qw;
  dxdt[kQx] = 0.5 * (pr * qw + rr * qy - qr * qz) + kQuatStabGain * q_err * qx;
  dxdt[kQy] = 0.5 * (qr * qw - rr * qx + pr * qz) + kQuatStabGain * q_err * qy;
  dxdt[kQz] = 0.5 * (rr * qw + qr * qx - pr * qy) + kQuatStabGain * q_err * qz;

  // 4) 오일러 회전 운동방정식 (I_xz 비대칭 커플링 + 엔진 자이로 H_eng, DATA_SPEC.md §4.2)
  const double ix = p_.ixx_kgm2, iy = p_.iyy_kgm2, iz = p_.izz_kgm2, ixz = p_.ixz_kgm2;
  const double gamma = ix * iz - ixz * ixz;
  const double L = fm.m_aero[0], M = fm.m_aero[1], N = fm.m_aero[2];
  const double h_eng = p_.h_eng_kgm2ps;

  dxdt[kP] = (iz * L + ixz * N - (ixz * (iy - ix - iz) * pr + (iz * (iz - iy) + ixz * ixz) * rr) * qr -
              ixz * qr * h_eng) /
             gamma;
  dxdt[kQ] = (M - (ix - iz) * pr * rr - ixz * (pr * pr - rr * rr) - rr * h_eng) / iy;
  dxdt[kR] = (ixz * L + ix * N + ((ix * (ix - iy) + ixz * ixz) * pr + ixz * (iy - ix - iz) * rr) * qr +
              ix * qr * h_eng) /
             gamma;

  // 5) 엔진 1차 지연 + 조종면 구동기 1차 지연 및 속도/위치 제한
  const double pc = throttle_to_pc(sc.throttle);
  dxdt[kPower] = (pc - x[kPower]) / std::max(p_.tau_power_s, 0.05);

  const auto act_rate = [&](double cur, double cmd, double lo, double hi, double rmax) {
    const double target = std::clamp(cmd, lo, hi);
    double r = p_.act_bw_rps * (target - cur);
    r = std::clamp(r, -rmax, rmax);
    if ((cur >= hi && r > 0.0) || (cur <= lo && r < 0.0)) r = 0.0;
    return r;
  };
  dxdt[kDe] = act_rate(x[kDe], sc.de_cmd_rad, p_.de_min_rad, p_.de_max_rad, p_.de_rate_max_rps);
  dxdt[kDa] = act_rate(x[kDa], sc.da_cmd_rad, p_.da_min_rad, p_.da_max_rad, p_.da_rate_max_rps);
  dxdt[kDr] = act_rate(x[kDr], sc.dr_cmd_rad, p_.dr_min_rad, p_.dr_max_rad, p_.dr_rate_max_rps);
}

bool Dof6FighterModel::map_control(const swarm::v1::ControlOutput& cmd, std::span<double> u) const {
  if (u.size() < kInputSize) return false;
  if (cmd.has_actuator()) {
    const auto& a = cmd.actuator();
    u[kIn0] = a.aileron();
    u[kIn1] = a.elevator();
    u[kIn2] = a.rudder();
    u[kIn3] = a.throttle();
    u[kMode] = kModeActuator;
    return true;
  }
  if (cmd.has_attitude()) {
    const auto& a = cmd.attitude();
    u[kIn0] = a.roll_rad();
    u[kIn1] = a.pitch_rad();
    u[kIn2] = a.yaw_rate_rps();
    u[kIn3] = a.throttle();
    u[kMode] = kModeAttitude;
    return true;
  }
  if (cmd.has_kinematic()) {
    const auto& k = cmd.kinematic();
    u[kIn0] = k.speed_mps();
    u[kIn1] = k.bank_rad();
    u[kIn2] = k.climb_rate_mps();
    u[kIn3] = k.heading_rate_rps();
    u[kMode] = kModeKinematic;
    return true;
  }
  return false;
}

void Dof6FighterModel::compute_acc_ned(std::span<const double> x, std::span<const double> /*u*/,
                                       const Environment& env, double acc_ned[3]) const {
  const FighterFM fm = compute_fm(*this, x, env);
  const double ab[3] = {fm.f_total[0] / p_.mass_kg, fm.f_total[1] / p_.mass_kg, fm.f_total[2] / p_.mass_kg};
  acc_ned[0] = fm.R[0] * ab[0] + fm.R[1] * ab[1] + fm.R[2] * ab[2];
  acc_ned[1] = fm.R[3] * ab[0] + fm.R[4] * ab[1] + fm.R[5] * ab[2];
  acc_ned[2] = fm.R[6] * ab[0] + fm.R[7] * ab[1] + fm.R[8] * ab[2];
}

void Dof6FighterModel::to_kinematic(std::span<const double> x, const Environment& env, KinematicSample& out) const {
  const FighterFM fm = compute_fm(*this, x, env);
  out.lat_deg = x[kLat] * kRadToDeg;
  out.lon_deg = x[kLon] * kRadToDeg;
  out.alt_m = x[kAlt];
  out.vel_ned_mps[0] = fm.R[0] * x[kU] + fm.R[1] * x[kV] + fm.R[2] * x[kW] + env.wind_ned_mps[0];
  out.vel_ned_mps[1] = fm.R[3] * x[kU] + fm.R[4] * x[kV] + fm.R[5] * x[kW] + env.wind_ned_mps[1];
  out.vel_ned_mps[2] = fm.R[6] * x[kU] + fm.R[7] * x[kV] + fm.R[8] * x[kW] + env.wind_ned_mps[2];
  for (int i = 0; i < 4; ++i) out.quat_ned_frd[i] = fm.q_u[i];
  out.rate_frd_rps[0] = x[kP];
  out.rate_frd_rps[1] = x[kQ];
  out.rate_frd_rps[2] = x[kR];
  const double ab[3] = {fm.f_total[0] / p_.mass_kg, fm.f_total[1] / p_.mass_kg, fm.f_total[2] / p_.mass_kg};
  out.acc_ned_mps2[0] = fm.R[0] * ab[0] + fm.R[1] * ab[1] + fm.R[2] * ab[2];
  out.acc_ned_mps2[1] = fm.R[3] * ab[0] + fm.R[4] * ab[1] + fm.R[5] * ab[2];
  out.acc_ned_mps2[2] = fm.R[6] * ab[0] + fm.R[7] * ab[1] + fm.R[8] * ab[2];
}

void Dof6FighterModel::from_kinematic(const KinematicSample& in, std::span<double> x) const {
  std::fill(x.begin(), x.end(), 0.0);
  x[kLat] = in.lat_deg * kDegToRad;
  x[kLon] = in.lon_deg * kDegToRad;
  x[kAlt] = in.alt_m;

  const double vn = in.vel_ned_mps[0], ve = in.vel_ned_mps[1], vd = in.vel_ned_mps[2];
  const double va = std::max(std::sqrt(vn * vn + ve * ve + vd * vd), p_.min_speed_mps + 20.0);
  const double chi = std::atan2(ve, vn);
  const double gamma = std::asin(std::clamp(-vd / va, -0.99, 0.99));

  const auto tr = compute_trim(va, in.alt_m, gamma);
  const double qnorm = std::sqrt(in.quat_ned_frd[0] * in.quat_ned_frd[0] + in.quat_ned_frd[1] * in.quat_ned_frd[1] +
                                 in.quat_ned_frd[2] * in.quat_ned_frd[2] + in.quat_ned_frd[3] * in.quat_ned_frd[3]);
  double q[4]{};
  if (qnorm > 0.5) {
    normalize_q(in.quat_ned_frd, q);
  } else {
    geo::euler_to_quat(chi, gamma + tr.alpha_rad, 0.0, q);
  }
  x[kQw] = q[0];
  x[kQx] = q[1];
  x[kQy] = q[2];
  x[kQz] = q[3];
  x[kU] = va * std::cos(tr.alpha_rad);
  x[kV] = 0.0;
  x[kW] = va * std::sin(tr.alpha_rad);
  x[kP] = in.rate_frd_rps[0];
  x[kQ] = in.rate_frd_rps[1];
  x[kR] = in.rate_frd_rps[2];
  x[kPower] = tr.pa;
  x[kDe] = tr.de_rad;
  x[kDa] = 0.0;
  x[kDr] = 0.0;
}

Dof6FighterModel::TrimResult Dof6FighterModel::compute_trim(double va_mps, double alt_m, double gamma_rad,
                                                            double gravity_mps2) const {
  TrimResult tr{};
  const auto isa = Dof5F16Model::isa_atmosphere(std::clamp(alt_m, 0.0, p_.max_alt_m));
  const double va = std::max(va_mps, p_.min_speed_mps);
  const double mach = va / std::max(isa.a_sound_mps, 250.0);
  const double qS = 0.5 * isa.rho_kgpm3 * va * va * p_.wing_area_m2;
  const double mg = p_.mass_kg * gravity_mps2;
  const double wave_cd = mach > 0.85 ? 0.042 * std::min(1.0, (mach - 0.85) / 0.25) : 0.0;

  // 고정점 반복으로 (alpha, de, T) 정밀 트림 수렴 (잔차 < 1e-8)
  double alpha = 0.05;
  double de = 0.0;
  double T_req = 0.2 * mg;

  for (int it = 0; it < 60; ++it) {
    // 1) 피치 모멘트 평형: cm0 + cm_alpha*alpha + cm_de*de = 0
    de = std::clamp(-(p_.cm0 + p_.cm_alpha * alpha) / p_.cm_de, p_.de_min_rad, p_.de_max_rad);

    // 2) 동체 z축 평형 (f_total_z = qS*(-cd*sa - cl*ca + cz_de*de) + mg*cos(gamma+alpha) = 0)
    const double ca = std::cos(alpha), sa = std::sin(alpha);
    const double cl_cur = p_.cl0 + p_.cl_alpha * alpha;
    const double cd_cur = p_.cd0 + wave_cd + p_.k_induced * cl_cur * cl_cur;
    const double cl_req =
        (mg * std::cos(gamma_rad + alpha) / std::max(qS, 1.0) - cd_cur * sa + p_.cz_de * de) / std::max(ca, 0.2);
    const double alpha_new = std::clamp((cl_req - p_.cl0) / std::max(p_.cl_alpha, 0.5), p_.alpha_min_rad, p_.alpha_lim_rad);

    // 3) 동체 x축 평형 (f_total_x = qS*(-cd*ca + cl*sa) + T - mg*sin(gamma+alpha) = 0)
    const double cl = p_.cl0 + p_.cl_alpha * alpha_new;
    const double cd = p_.cd0 + wave_cd + p_.k_induced * cl * cl;
    const double T_new = mg * std::sin(gamma_rad + alpha_new) - qS * (-cd * std::cos(alpha_new) + cl * std::sin(alpha_new));

    const double err = std::abs(alpha_new - alpha) + std::abs(T_new - T_req) / std::max(mg, 1.0);
    alpha = 0.5 * alpha + 0.5 * alpha_new;
    T_req = std::max(0.0, T_new);
    if (err < 1e-11) break;
  }

  // 추력 역산 -> P_a (0..100)
  const double t_idle = thrust_from_pa(alt_m, mach, 0.0);
  const double t_mil = thrust_from_pa(alt_m, mach, 50.0);
  const double t_max = thrust_from_pa(alt_m, mach, 100.0);
  double pa = 0.0;
  if (T_req <= t_idle) {
    pa = 0.0;
  } else if (T_req <= t_mil) {
    pa = 50.0 * (T_req - t_idle) / std::max(t_mil - t_idle, 1.0);
  } else {
    pa = 50.0 + 50.0 * (T_req - t_mil) / std::max(t_max - t_mil, 1.0);
  }
  pa = std::clamp(pa, 0.0, 100.0);

  tr.alpha_rad = alpha;
  tr.de_rad = de;
  tr.pa = pa;
  tr.throttle = pc_to_throttle(pa);

  // 잔차 확인 (|du, dw, dq|)
  std::array<double, kStateSize> xs{};
  std::array<double, kInputSize> us{};
  std::array<double, kStateSize> ds{};
  double q[4]{};
  geo::euler_to_quat(0.0, gamma_rad + alpha, 0.0, q);
  xs[kAlt] = alt_m;
  xs[kU] = va * std::cos(alpha);
  xs[kW] = va * std::sin(alpha);
  xs[kQw] = q[0];
  xs[kQx] = q[1];
  xs[kQy] = q[2];
  xs[kQz] = q[3];
  xs[kPower] = pa;
  xs[kDe] = de;
  us[kIn1] = de;
  us[kIn3] = tr.throttle;
  us[kMode] = kModeActuator;
  Environment env;
  env.gravity_mps2 = gravity_mps2;
  derivatives(0.0, xs, us, env, ds);
  tr.residual = std::max({std::abs(ds[kU]), std::abs(ds[kW]), std::abs(ds[kQ])});
  tr.ok = tr.residual < 1e-2;
  return tr;
}

Dof6FighterModel::TrimResult Dof6FighterModel::make_trim_state(double lat_deg, double lon_deg, double alt_m,
                                                               double va_mps, double heading_rad, double gamma_rad,
                                                               std::span<double> x, std::span<double> u,
                                                               double gravity_mps2) const {
  std::fill(x.begin(), x.end(), 0.0);
  std::fill(u.begin(), u.end(), 0.0);
  const auto tr = compute_trim(va_mps, alt_m, gamma_rad, gravity_mps2);
  x[kLat] = lat_deg * kDegToRad;
  x[kLon] = lon_deg * kDegToRad;
  x[kAlt] = alt_m;
  x[kU] = va_mps * std::cos(tr.alpha_rad);
  x[kV] = 0.0;
  x[kW] = va_mps * std::sin(tr.alpha_rad);
  double q[4]{};
  geo::euler_to_quat(heading_rad, gamma_rad + tr.alpha_rad, 0.0, q);
  x[kQw] = q[0];
  x[kQx] = q[1];
  x[kQy] = q[2];
  x[kQz] = q[3];
  x[kPower] = tr.pa;
  x[kDe] = tr.de_rad;

  // 기본 입력은 KinematicCmd (FLCS+GNC 유지)로 초기화
  u[kIn0] = va_mps;
  u[kIn1] = 0.0;
  u[kIn2] = va_mps * std::sin(gamma_rad);
  u[kIn3] = 0.0;
  u[kMode] = kModeKinematic;
  return tr;
}

std::span<const ParamDesc> Dof6FighterModel::param_descs() const {
  static constexpr ParamDesc kDescs[] = {
      {"mass_kg", ParamLayer::kAirframe, 9298.6, "kg", 2000.0, 40000.0, false, "전투기 질량"},
      {"wing_area_m2", ParamLayer::kAirframe, 27.871, "m^2", 10.0, 120.0, false, "기준 익면적"},
      {"nz_max", ParamLayer::kAirframe, 9.0, "g", 2.0, 12.0, true, "최대 허용 수직하중배수"},
      {"alpha_lim_rad", ParamLayer::kControl, 25.0 * kDegToRad, "rad", 10.0 * kDegToRad, 60.0 * kDegToRad, true, "FLCS 받음각 리미터"},
      {"roll_rate_max_rps", ParamLayer::kControl, 200.0 * kDegToRad, "rad/s", 30.0 * kDegToRad, 400.0 * kDegToRad, true, "최대 롤레이트"},
      {"min_speed_mps", ParamLayer::kAirframe, 50.0, "m/s", 20.0, 150.0, true, "최소 대기속도"},
      {"max_speed_mps", ParamLayer::kAirframe, 720.0, "m/s", 200.0, 1000.0, true, "최대 대기속도"},
  };
  return kDescs;
}

double Dof6FighterModel::get_param(std::string_view name) const {
  if (name == "mass_kg") return p_.mass_kg;
  if (name == "wing_area_m2") return p_.wing_area_m2;
  if (name == "nz_max") return p_.nz_max;
  if (name == "alpha_lim_rad") return p_.alpha_lim_rad;
  if (name == "roll_rate_max_rps") return p_.roll_rate_max_rps;
  if (name == "min_speed_mps") return p_.min_speed_mps;
  if (name == "max_speed_mps") return p_.max_speed_mps;
  return 0.0;
}

bool Dof6FighterModel::set_param(std::string_view name, double value) {
  if (!std::isfinite(value)) return false;
  if (name == "nz_max" && value >= 2.0 && value <= 12.0) { p_.nz_max = value; return true; }
  if (name == "alpha_lim_rad" && value >= 10.0 * kDegToRad && value <= 60.0 * kDegToRad) { p_.alpha_lim_rad = value; return true; }
  if (name == "roll_rate_max_rps" && value >= 30.0 * kDegToRad && value <= 400.0 * kDegToRad) { p_.roll_rate_max_rps = value; return true; }
  if (name == "min_speed_mps" && value >= 20.0 && value <= p_.max_speed_mps) { p_.min_speed_mps = value; return true; }
  if (name == "max_speed_mps" && value >= p_.min_speed_mps && value <= 1000.0) { p_.max_speed_mps = value; return true; }
  return false;
}

void Dof6FighterModel::error_scale(std::span<double> abs_scale, std::span<double> rel_scale) const {
  std::fill(abs_scale.begin(), abs_scale.end(), 1.0);
  std::fill(rel_scale.begin(), rel_scale.end(), 1.0);
  abs_scale[kLat] = 1e-7;
  abs_scale[kLon] = 1e-7;
  abs_scale[kAlt] = 1.0;
  abs_scale[kU] = 1.0;
  abs_scale[kV] = 1.0;
  abs_scale[kW] = 1.0;
  abs_scale[kQw] = 1e-3;
  abs_scale[kQx] = 1e-3;
  abs_scale[kQy] = 1e-3;
  abs_scale[kQz] = 1e-3;
  abs_scale[kP] = 1e-2;
  abs_scale[kQ] = 1e-2;
  abs_scale[kR] = 1e-2;
  abs_scale[kPower] = 1.0;
  abs_scale[kDe] = 1e-3;
  abs_scale[kDa] = 1e-3;
  abs_scale[kDr] = 1e-3;
}

}  // namespace swarm::dyn
