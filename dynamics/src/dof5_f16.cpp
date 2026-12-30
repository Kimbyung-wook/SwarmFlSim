// IMP-DYN-014 (OPN-098 A안, DEC-134): 장세아(2012) 12상태 Wind-Quaternion 5-DoF F-16 동역학 구현
#include "swarm/dyn/dof5_f16.hpp"

#include <algorithm>
#include <cmath>
#include <numbers>
#include <stdexcept>
#include <string>
#include <vector>

#include "swarm/dyn/geo.hpp"
#include "swarm/v1/fa.pb.h"

namespace swarm::dyn {
namespace {

using geo::kDegToRad;
using geo::kRadToDeg;
constexpr double kPi = std::numbers::pi;
constexpr double kTwoPi = 2.0 * std::numbers::pi;

constexpr double kRho0 = 1.225;
constexpr double kT0 = 288.15;
constexpr double kLapse = 0.0065;
constexpr double kTropopauseM = 11000.0;
constexpr double kTStrat = 216.65;
constexpr double kRAir = 287.05;
constexpr double kGammaAir = 1.4;
constexpr double kG0 = 9.80665;

double wrap_pi(double a) {
  a = std::fmod(a + kPi, kTwoPi);
  if (a < 0.0) a += kTwoPi;
  return a - kPi;
}

template <std::size_t N>
double interp1d(double x, const std::array<double, N>& xs, const std::array<double, N>& ys) {
  if (x <= xs.front()) return ys.front();
  if (x >= xs.back()) return ys.back();
  auto it = std::upper_bound(xs.begin(), xs.end(), x);
  const std::size_t hi = static_cast<std::size_t>(it - xs.begin());
  const std::size_t lo = hi - 1;
  const double t = (x - xs[lo]) / std::max(xs[hi] - xs[lo], 1e-12);
  return ys[lo] + t * (ys[hi] - ys[lo]);
}

template <std::size_t NY, std::size_t NX>
double interp2d(double y, double x, const std::array<double, NY>& ys, const std::array<double, NX>& xs,
                const std::array<std::array<double, NX>, NY>& grid) {
  const double yc = std::clamp(y, ys.front(), ys.back());
  const double xc = std::clamp(x, xs.front(), xs.back());
  auto ity = std::upper_bound(ys.begin(), ys.end(), yc);
  auto itx = std::upper_bound(xs.begin(), xs.end(), xc);
  std::size_t iy = (ity == ys.begin()) ? 0 : static_cast<std::size_t>(ity - ys.begin()) - 1;
  std::size_t ix = (itx == xs.begin()) ? 0 : static_cast<std::size_t>(itx - xs.begin()) - 1;
  iy = std::min(iy, NY - 2);
  ix = std::min(ix, NX - 2);
  const double ty = (yc - ys[iy]) / std::max(ys[iy + 1] - ys[iy], 1e-12);
  const double tx = (xc - xs[ix]) / std::max(xs[ix + 1] - xs[ix], 1e-12);
  const double v00 = grid[iy][ix];
  const double v01 = grid[iy][ix + 1];
  const double v10 = grid[iy + 1][ix];
  const double v11 = grid[iy + 1][ix + 1];
  return (1.0 - ty) * ((1.0 - tx) * v00 + tx * v01) + ty * ((1.0 - tx) * v10 + tx * v11);
}

// 단위 쿼터니언 정규화 및 회전행렬 R_{n/w} (열벡터 xw, yw, zw) 계산
void norm_quat(const double q_in[4], double q[4]) {
  const double n = std::sqrt(q_in[0] * q_in[0] + q_in[1] * q_in[1] + q_in[2] * q_in[2] + q_in[3] * q_in[3]);
  if (n > 1e-12) {
    const double inv = 1.0 / n;
    q[0] = q_in[0] * inv;
    q[1] = q_in[1] * inv;
    q[2] = q_in[2] * inv;
    q[3] = q_in[3] * inv;
  } else {
    q[0] = 1.0;
    q[1] = q[2] = q[3] = 0.0;
  }
}

void quat_to_wind_axes(const double q[4], double xw[3], double yw[3], double zw[3]) {
  const double w = q[0], x = q[1], y = q[2], z = q[3];
  xw[0] = 1.0 - 2.0 * (y * y + z * z);
  xw[1] = 2.0 * (x * y + w * z);
  xw[2] = 2.0 * (x * z - w * y);

  yw[0] = 2.0 * (x * y - w * z);
  yw[1] = 1.0 - 2.0 * (x * x + z * z);
  yw[2] = 2.0 * (y * z + w * x);

  zw[0] = 2.0 * (x * z + w * y);
  zw[1] = 2.0 * (y * z - w * x);
  zw[2] = 1.0 - 2.0 * (x * x + y * y);
}

void quat_mul(const double a[4], const double b[4], double out[4]) {
  out[0] = a[0] * b[0] - a[1] * b[1] - a[2] * b[2] - a[3] * b[3];
  out[1] = a[0] * b[1] + a[1] * b[0] + a[2] * b[3] - a[3] * b[2];
  out[2] = a[0] * b[2] - a[1] * b[3] + a[2] * b[0] + a[3] * b[1];
  out[3] = a[0] * b[3] + a[1] * b[2] - a[2] * b[1] + a[3] * b[0];
}

using L = ParamLayer;
const ParamDesc kDof5Descs[] = {
    {"mass_kg", L::kAirframe, 8272.6, "kg", 1000.0, 30000.0, false, "F-16 질량 (장세아 2012)"},
    {"wing_area_m2", L::kAirframe, 27.87, "m^2", 5.0, 100.0, false, "주익 면적"},
    {"omega_n_alpha", L::kControl, 4.0, "rad/s", 0.5, 20.0, true, "2차 받음각 동역학 고유진동수"},
    {"zeta_alpha", L::kControl, 1.0, "-", 0.2, 3.0, true, "2차 받음각 동역학 감쇠비"},
    {"tau_roll_s", L::kControl, 0.10, "s", 0.02, 2.0, true, "속도축 롤 1차 지연 시정수"},
    {"tau_power_s", L::kControl, 0.20, "s", 0.05, 5.0, true, "엔진 출력 1차 지연 시정수"},
    {"max_throttle", L::kAirframe, 1.5, "-", 1.0, 2.0, true, "최대 스로틀 (MIL 1.0, A/B 1.5)"},
    {"alpha_min_rad", L::kAirframe, -10.0 * kDegToRad, "rad", -0.5, 0.0, true, "최소 받음각 한계"},
    {"alpha_max_rad", L::kAirframe, 20.0 * kDegToRad, "rad", 0.05, 0.8, true, "최대 받음각 한계"},
    {"nz_min", L::kAirframe, -3.0, "g", -6.0, 0.0, true, "최소 수직 하중배수"},
    {"nz_max", L::kAirframe, 9.0, "g", 1.5, 12.0, true, "최대 수직 하중배수"},
    {"roll_rate_max_rps", L::kAirframe, 200.0 * kDegToRad, "rad/s", 0.5, 10.0, true, "최대 롤 각속도"},
    {"min_speed_mps", L::kAirframe, 50.0, "m/s", 25.0, 200.0, true, "최소 대기속도"},
    {"max_speed_mps", L::kAirframe, 720.0, "m/s", 100.0, 1000.0, true, "최대 대기속도"},
};

const std::vector<double Dof5F16Model::Params::*> kDof5Fields = {
    &Dof5F16Model::Params::mass_kg,           &Dof5F16Model::Params::wing_area_m2,
    &Dof5F16Model::Params::omega_n_alpha,     &Dof5F16Model::Params::zeta_alpha,
    &Dof5F16Model::Params::tau_roll_s,        &Dof5F16Model::Params::tau_power_s,
    &Dof5F16Model::Params::max_throttle,      &Dof5F16Model::Params::alpha_min_rad,
    &Dof5F16Model::Params::alpha_max_rad,     &Dof5F16Model::Params::nz_min,
    &Dof5F16Model::Params::nz_max,            &Dof5F16Model::Params::roll_rate_max_rps,
    &Dof5F16Model::Params::min_speed_mps,     &Dof5F16Model::Params::max_speed_mps,
};

}  // namespace

// IMP-DYN-015: 다기종 5-DoF 공개 제원 프리셋 (docs/70_aircraft_bfm_manuals.md)
Dof5F16Model::Params Dof5F16Model::Params::jang_2012() { return Params{}; }

Dof5F16Model::Params Dof5F16Model::Params::fa18_radius() {
  Params p{};
  // NASA TM-110216 공개 제원 기반 Radius / High-AOA Fighter (F/A-18C/HARV)
  p.mass_kg = 15118.0;
  p.wing_area_m2 = 37.16;
  p.cl_0_table = {0.05, 0.05, 0.045, 0.035, 0.03, 0.025, 0.02};
  p.cl_alpha_table = {4.2, 4.2, 4.1, 4.0, 3.6, 2.9, 2.3};
  p.cl_max_table = {2.15, 2.15, 2.00, 1.80, 1.55, 1.30, 1.08};
  p.cd_0_table = {0.028, 0.028, 0.036, 0.078, 0.076, 0.074, 0.070};
  p.k_induced_table = {0.195, 0.195, 0.210, 0.245, 0.275, 0.310, 0.345};
  // 쌍발 F404 추력 스케일링 (SL MIL ~92.5 kN, MAX A/B ~143.1 kN, T/W ~0.96)
  for (std::size_t i = 0; i < 6; ++i) {
    for (std::size_t j = 0; j < 6; ++j) {
      p.thrust_idle_n[i][j] *= 1.35;
      p.thrust_mil_n[i][j] *= 1.60;
      p.thrust_max_n[i][j] *= 1.35;
    }
  }
  p.alpha_min_rad = -12.0 * kDegToRad;
  p.alpha_max_rad = 35.0 * kDegToRad;
  p.alpha_rate_max_rps = 70.0 * kDegToRad;
  p.nz_min = -3.0;
  p.nz_max = 7.5;
  p.roll_rate_max_rps = 180.0 * kDegToRad;
  p.min_speed_mps = 45.0;
  p.max_speed_mps = 620.0;
  return p;
}

Dof5F16Model::Params Dof5F16Model::Params::f15_energy() {
  Params p{};
  // 공개 F-15C 제원 기반 Energy / Vertical Fighter
  p.mass_kg = 18000.0;
  p.wing_area_m2 = 56.5;
  p.cl_0_table = {0.035, 0.035, 0.035, 0.025, 0.02, 0.015, 0.01};
  p.cl_alpha_table = {3.9, 3.9, 3.9, 3.8, 3.5, 2.8, 2.2};
  p.cl_max_table = {1.85, 1.85, 1.75, 1.60, 1.42, 1.20, 1.02};
  p.cd_0_table = {0.021, 0.021, 0.027, 0.060, 0.058, 0.056, 0.054};
  p.k_induced_table = {0.135, 0.135, 0.145, 0.175, 0.200, 0.230, 0.265};
  // 쌍발 F100 고추력 스케일링 (SL MIL ~124.3 kN, MAX A/B ~222.6 kN, T/W ~1.26)
  for (std::size_t i = 0; i < 6; ++i) {
    for (std::size_t j = 0; j < 6; ++j) {
      p.thrust_idle_n[i][j] *= 2.00;
      p.thrust_mil_n[i][j] *= 2.15;
      p.thrust_max_n[i][j] *= 2.10;
    }
  }
  p.alpha_min_rad = -10.0 * kDegToRad;
  p.alpha_max_rad = 22.0 * kDegToRad;
  p.nz_min = -3.0;
  p.nz_max = 9.0;
  p.roll_rate_max_rps = 190.0 * kDegToRad;
  p.min_speed_mps = 55.0;
  p.max_speed_mps = 850.0;
  return p;
}

Dof5F16Model::Params Dof5F16Model::Params::red_degraded() {
  Params p = jang_2012();
  p.nz_max = 6.0;
  p.roll_rate_max_rps = 50.0 * kDegToRad;
  return p;
}

bool Dof5F16Model::Params::is_known_airframe(std::string_view name) {
  return name.empty() || name == "generic" || name == "f16" || name == "f16_jang2012" ||
         name == "fa18" || name == "fa18_radius" || name == "f15" || name == "f15_energy" ||
         name == "red_degraded";
}

Dof5F16Model::Params Dof5F16Model::Params::from_airframe(std::string_view name) {
  if (name.empty() || name == "generic" || name == "f16" || name == "f16_jang2012") return jang_2012();
  if (name == "fa18" || name == "fa18_radius") return fa18_radius();
  if (name == "f15" || name == "f15_energy") return f15_energy();
  if (name == "red_degraded") return red_degraded();
  throw std::invalid_argument("dof5: unknown airframe '" + std::string(name) + "'");
}

Dof5F16Model::IsaState Dof5F16Model::isa_atmosphere(double alt_m) {
  const double h = std::isfinite(alt_m) ? std::clamp(alt_m, 0.0, 20000.0) : 0.0;
  IsaState st{};
  const double exp_trop = kG0 / (kLapse * kRAir) - 1.0;
  if (h <= kTropopauseM) {
    st.temp_k = kT0 - kLapse * h;
    st.rho_kgpm3 = kRho0 * std::pow(st.temp_k / kT0, exp_trop);
  } else {
    st.temp_k = kTStrat;
    const double rho11 = kRho0 * std::pow(kTStrat / kT0, exp_trop);
    st.rho_kgpm3 = rho11 * std::exp(-kG0 * (h - kTropopauseM) / (kRAir * kTStrat));
  }
  st.a_sound_mps = std::sqrt(kGammaAir * kRAir * st.temp_k);
  return st;
}

void Dof5F16Model::aero_coeffs(double alpha_rad, double mach, double& cl, double& cd, double& cl0, double& cla,
                               double& cl_max) const {
  cl0 = interp1d(mach, p_.aero_mach_grid, p_.cl_0_table);
  cla = interp1d(mach, p_.aero_mach_grid, p_.cl_alpha_table);
  cl_max = interp1d(mach, p_.aero_mach_grid, p_.cl_max_table);
  const double cd0 = interp1d(mach, p_.aero_mach_grid, p_.cd_0_table);
  const double k_ind = interp1d(mach, p_.aero_mach_grid, p_.k_induced_table);

  const double cl_lin = cl0 + cla * alpha_rad;
  cl = cl_max * std::tanh(cl_lin / std::max(cl_max, 1e-6));
  const double dcl = cl - p_.cl_min_drag;
  cd = cd0 + k_ind * dcl * dcl;
}

double Dof5F16Model::throttle_to_pc(double throttle) const {
  const double th = std::clamp(throttle, 0.0, p_.max_throttle);
  const double split = p_.mil_throttle_split;
  if (th <= split) return 50.0 * (th / std::max(split, 1e-6));
  return 50.0 + 50.0 * ((th - split) / std::max(p_.max_throttle - split, 1e-6));
}

double Dof5F16Model::pc_to_throttle(double pc) const {
  const double pc_c = std::clamp(pc, 0.0, 100.0);
  const double split = p_.mil_throttle_split;
  if (pc_c <= 50.0) return split * (pc_c / 50.0);
  return split + (p_.max_throttle - split) * ((pc_c - 50.0) / 50.0);
}

double Dof5F16Model::thrust_from_pa(double alt_m, double mach, double pa) const {
  const double pa_c = std::clamp(pa, 0.0, 100.0);
  const double t_idle = interp2d(alt_m, mach, p_.thrust_alt_grid_m, p_.thrust_mach_grid, p_.thrust_idle_n);
  const double t_mil = interp2d(alt_m, mach, p_.thrust_alt_grid_m, p_.thrust_mach_grid, p_.thrust_mil_n);
  const double t_max = interp2d(alt_m, mach, p_.thrust_alt_grid_m, p_.thrust_mach_grid, p_.thrust_max_n);
  if (pa_c < 50.0) return t_idle + (t_mil - t_idle) * (pa_c / 50.0);
  return t_mil + (t_max - t_mil) * ((pa_c - 50.0) / 50.0);
}

double Dof5F16Model::invert_thrust(double alt_m, double mach, double thrust_cmd_n) const {
  const double t_idle = interp2d(alt_m, mach, p_.thrust_alt_grid_m, p_.thrust_mach_grid, p_.thrust_idle_n);
  const double t_mil = interp2d(alt_m, mach, p_.thrust_alt_grid_m, p_.thrust_mach_grid, p_.thrust_mil_n);
  const double t_max = interp2d(alt_m, mach, p_.thrust_alt_grid_m, p_.thrust_mach_grid, p_.thrust_max_n);
  if (thrust_cmd_n <= t_idle) return 0.0;
  if (thrust_cmd_n >= t_max) return p_.max_throttle;
  double pc = 0.0;
  if (thrust_cmd_n <= t_mil) {
    pc = 50.0 * (thrust_cmd_n - t_idle) / std::max(t_mil - t_idle, 1e-6);
  } else {
    pc = 50.0 + 50.0 * (thrust_cmd_n - t_mil) / std::max(t_max - t_mil, 1e-6);
  }
  return pc_to_throttle(pc);
}

std::span<const ParamDesc> Dof5F16Model::param_descs() const { return kDof5Descs; }

double Dof5F16Model::get_param(std::string_view name) const {
  for (std::size_t i = 0; i < std::size(kDof5Descs); ++i)
    if (kDof5Descs[i].name == name) return p_.*kDof5Fields[i];
  return 0.0;
}

bool Dof5F16Model::set_param(std::string_view name, double value) {
  if (name == "min_speed_mps" && value > p_.max_speed_mps) return false;
  if (name == "max_speed_mps" && value < p_.min_speed_mps) return false;
  if (name == "alpha_min_rad" && value >= p_.alpha_max_rad) return false;
  if (name == "alpha_max_rad" && value <= p_.alpha_min_rad) return false;
  if (name == "nz_min" && value >= p_.nz_max) return false;
  if (name == "nz_max" && value <= p_.nz_min) return false;
  for (std::size_t i = 0; i < std::size(kDof5Descs); ++i) {
    if (kDof5Descs[i].name != name) continue;
    if (!(value >= kDof5Descs[i].min && value <= kDof5Descs[i].max)) return false;
    p_.*kDof5Fields[i] = value;
    return true;
  }
  return false;
}

void Dof5F16Model::wind_euler(std::span<const double> x, double& chi_rad, double& gamma_rad, double& mu_rad) {
  const double q_raw[4] = {x[kQw], x[kQx], x[kQy], x[kQz]};
  double q[4];
  norm_quat(q_raw, q);
  double xw[3], yw[3], zw[3];
  quat_to_wind_axes(q, xw, yw, zw);
  gamma_rad = std::asin(std::clamp(-xw[2], -1.0, 1.0));
  chi_rad = std::atan2(xw[1], xw[0]);
  mu_rad = std::atan2(yw[2], zw[2]);
}

double Dof5F16Model::quat_norm(std::span<const double> x) {
  return std::sqrt(x[kQw] * x[kQw] + x[kQx] * x[kQx] + x[kQy] * x[kQy] + x[kQz] * x[kQz]);
}

void Dof5F16Model::error_scale(std::span<double> abs_scale, std::span<double> rel_scale) const {
  std::fill(abs_scale.begin(), abs_scale.end(), 1.0);
  std::fill(rel_scale.begin(), rel_scale.end(), 1.0);
  abs_scale[kLat] = abs_scale[kLon] = 1.0 / geo::kWgs84A;
  rel_scale[kLat] = rel_scale[kLon] = 0.0;
}

bool Dof5F16Model::map_control(const swarm::v1::ControlOutput& cmd, std::span<double> u) const {
  // OPN-098 A안: AttitudeCmd 재사용 (pitch_rad = alpha_cmd, roll_rad = mu_cmd, throttle = delta_th in [0, 1.5])
  if (cmd.cmd_case() != swarm::v1::ControlOutput::kAttitude) return false;
  const auto& att = cmd.attitude();
  u[kAlphaCmd] = std::clamp(static_cast<double>(att.pitch_rad()), p_.alpha_min_rad, p_.alpha_max_rad);
  u[kBankCmd] = static_cast<double>(att.roll_rad());
  u[kThrottleCmd] = std::clamp(static_cast<double>(att.throttle()), 0.0, p_.max_throttle);
  return true;
}

void Dof5F16Model::derivatives(double /*t*/, std::span<const double> x, std::span<const double> u,
                               const Environment& env, std::span<double> dxdt) const {
  const double lat = x[kLat];
  const double alt = std::max(0.0, x[kAlt]);
  const double va = std::max(5.0, x[kSpeed]);
  const double q_raw[4] = {x[kQw], x[kQx], x[kQy], x[kQz]};
  const double q_sq = q_raw[0] * q_raw[0] + q_raw[1] * q_raw[1] + q_raw[2] * q_raw[2] + q_raw[3] * q_raw[3];
  double q[4];
  norm_quat(q_raw, q);
  double xw[3], yw[3], zw[3];
  quat_to_wind_axes(q, xw, yw, zw);

  const double alpha = std::clamp(x[kAlpha], p_.alpha_min_rad, p_.alpha_max_rad);
  const double pw = x[kRollRate];
  const double pa = std::clamp(x[kPower], 0.0, 100.0);
  const double alpha_dot = x[kAlphaDot];

  const double alpha_cmd = std::clamp(u[kAlphaCmd], p_.alpha_min_rad, p_.alpha_max_rad);
  const double mu_cmd = u[kBankCmd];
  const double throttle_cmd = std::clamp(u[kThrottleCmd], 0.0, p_.max_throttle);

  const IsaState isa = isa_atmosphere(alt);
  const double mach = va / isa.a_sound_mps;
  const double qbar = 0.5 * isa.rho_kgpm3 * va * va;

  double cl = 0.0, cd = 0.0, cl0 = 0.0, cla = 0.0, cl_max = 0.0;
  aero_coeffs(alpha, mach, cl, cd, cl0, cla, cl_max);

  // 저속 실속 구간(V < 75 m/s): 양력 급감 및 실속 항력 증가
  const double stall_scale = std::clamp((va - 35.0) / 40.0, 0.0, 1.0);
  const double lift = qbar * p_.wing_area_m2 * cl * (stall_scale * stall_scale);
  const double drag = qbar * p_.wing_area_m2 * (cd + 0.4 * (1.0 - stall_scale));
  const double thrust = thrust_from_pa(alt, mach, pa);

  const double g = env.gravity_mps2;
  const double m = p_.mass_kg;
  const double c_alp = std::cos(alpha), s_alp = std::sin(alpha);

  // 수직 하중배수 구조 포화 (nz_min..nz_max)
  const double nf_raw = lift + thrust * s_alp * stall_scale;
  const double normal_force = std::clamp(nf_raw, p_.nz_min * m * g, p_.nz_max * m * g);

  // 대지 속도 = V_a * x_w + 바람 (DEC-023)
  const double vn = va * xw[0] + env.wind_ned_mps[0];
  const double ve = va * xw[1] + env.wind_ned_mps[1];
  const double vd = va * xw[2] + env.wind_ned_mps[2];
  geo::geodetic_rates(lat, alt, vn, ve, vd, dxdt[kLat], dxdt[kLon], dxdt[kAlt]);

  // Wind 좌표계 중력 성분 g_w = R_{n/w}^T * [0, 0, g]^T
  const double g_wx = g * xw[2];
  const double g_wy = g * yw[2];
  const double g_wz = g * zw[2];

  double dva = (thrust * c_alp - drag) / m + g_wx;
  if (x[kSpeed] <= 5.0 && dva < 0.0) dva = 0.0;
  dxdt[kSpeed] = dva;

  // 특이점 없는 Wind 각속도 (p_w, q_w, r_w) — 1/cos(gamma) 완전 제거
  double qw_rate = (normal_force / m - g_wz) / va;
  // 저속 실속 구간: 수직 상승(-xw[2] > 0) 중 중력 자연 기수 하강 보강
  if (stall_scale < 1.0 && xw[2] < 0.0) {
    qw_rate -= (1.0 - stall_scale) * (g / std::max(va, 15.0)) * (0.35 + 0.65 * (-xw[2]));
  }
  const double rw_rate = g_wy / va;

  // 뱅크각 명령(mu_cmd) -> 속도축 롤 각속도(p_w) 1차 추종 (수직 근방 특이점 감쇠 포함)
  const double tau_r = std::max(p_.tau_roll_s, 1e-3);
  const double horiz_yz = std::hypot(yw[2], zw[2]);
  const double bank_weight = std::min(1.0, horiz_yz / 0.15);
  const double mu_now = std::atan2(yw[2], zw[2]);
  const double e_mu = bank_weight * wrap_pi(mu_cmd - mu_now);
  const double pw_cmd = std::clamp(e_mu / (2.0 * tau_r), -p_.roll_rate_max_rps, p_.roll_rate_max_rps);
  dxdt[kRollRate] = (pw_cmd - pw) / tau_r;

  // Wind-Quaternion 미분: q_dot = 0.5 * q ⊗ [0, p_w, q_w, r_w] + k_q * (1 - ||q||^2) * q
  const double omega_q[4] = {0.0, pw, qw_rate, rw_rate};
  double q_dot[4];
  quat_mul(q_raw, omega_q, q_dot);
  constexpr double kBaumgarte = 10.0;
  const double norm_corr = kBaumgarte * (1.0 - q_sq);
  dxdt[kQw] = 0.5 * q_dot[0] + norm_corr * q_raw[0];
  dxdt[kQx] = 0.5 * q_dot[1] + norm_corr * q_raw[1];
  dxdt[kQy] = 0.5 * q_dot[2] + norm_corr * q_raw[2];
  dxdt[kQz] = 0.5 * q_dot[3] + norm_corr * q_raw[3];

  // 장세아(2012) 2차 받음각 동역학: a_ddot + 2*zeta*wn*a_dot + wn^2*a = wn^2*a_cmd
  const double wn = p_.omega_n_alpha;
  const double zeta = p_.zeta_alpha;
  double dalpha = std::clamp(alpha_dot, -p_.alpha_rate_max_rps, p_.alpha_rate_max_rps);
  double dalpha_dot = wn * wn * (alpha_cmd - alpha) - 2.0 * zeta * wn * alpha_dot;
  if ((x[kAlpha] >= p_.alpha_max_rad && dalpha > 0.0) || (x[kAlpha] <= p_.alpha_min_rad && dalpha < 0.0)) {
    dalpha = 0.0;
    if ((x[kAlpha] >= p_.alpha_max_rad && dalpha_dot > 0.0) || (x[kAlpha] <= p_.alpha_min_rad && dalpha_dot < 0.0)) {
      dalpha_dot = 0.0;
    }
  }
  dxdt[kAlpha] = dalpha;
  dxdt[kAlphaDot] = dalpha_dot;

  // 엔진 출력 P_a 1차 지연 (tau_power_s)
  const double pc = throttle_to_pc(throttle_cmd);
  dxdt[kPower] = (pc - pa) / std::max(p_.tau_power_s, 1e-3);
}

void Dof5F16Model::compute_acc_ned(std::span<const double> x, std::span<const double> u, const Environment& env,
                                   double acc_ned[3]) const {
  const double alt = std::max(0.0, x[kAlt]);
  const double va = std::max(5.0, x[kSpeed]);
  const double q_raw[4] = {x[kQw], x[kQx], x[kQy], x[kQz]};
  double q[4];
  norm_quat(q_raw, q);
  double xw[3], yw[3], zw[3];
  quat_to_wind_axes(q, xw, yw, zw);

  const double alpha = std::clamp(x[kAlpha], p_.alpha_min_rad, p_.alpha_max_rad);
  const double pa = std::clamp(x[kPower], 0.0, 100.0);
  const IsaState isa = isa_atmosphere(alt);
  const double mach = va / isa.a_sound_mps;
  const double qbar = 0.5 * isa.rho_kgpm3 * va * va;

  double cl = 0.0, cd = 0.0, cl0 = 0.0, cla = 0.0, cl_max = 0.0;
  aero_coeffs(alpha, mach, cl, cd, cl0, cla, cl_max);
  const double stall_scale = std::clamp((va - 35.0) / 40.0, 0.0, 1.0);
  const double lift = qbar * p_.wing_area_m2 * cl * (stall_scale * stall_scale);
  const double drag = qbar * p_.wing_area_m2 * (cd + 0.4 * (1.0 - stall_scale));
  const double thrust = thrust_from_pa(alt, mach, pa);

  const double g = env.gravity_mps2;
  const double m = p_.mass_kg;
  const double c_alp = std::cos(alpha), s_alp = std::sin(alpha);
  const double normal_force = std::clamp(lift + thrust * s_alp * stall_scale, p_.nz_min * m * g, p_.nz_max * m * g);

  const double ax_w = (thrust * c_alp - drag) / m + g * xw[2];
  const double ay_w = g * yw[2];
  const double az_w = -normal_force / m + g * zw[2];

  // a^n = R_{n/w} * a^w (특이점 없는 해석적 관성 가속도, DEC-134)
  for (int i = 0; i < 3; ++i) {
    acc_ned[i] = xw[i] * ax_w + yw[i] * ay_w + zw[i] * az_w;
  }
}

void Dof5F16Model::to_kinematic(std::span<const double> x, const Environment& env, KinematicSample& out) const {
  out.lat_deg = x[kLat] * kRadToDeg;
  out.lon_deg = x[kLon] * kRadToDeg;
  out.alt_m = x[kAlt];

  const double va = std::max(0.0, x[kSpeed]);
  const double q_raw[4] = {x[kQw], x[kQx], x[kQy], x[kQz]};
  double q_nw[4];
  norm_quat(q_raw, q_nw);
  double xw[3], yw[3], zw[3];
  quat_to_wind_axes(q_nw, xw, yw, zw);

  const double alpha = std::clamp(x[kAlpha], p_.alpha_min_rad, p_.alpha_max_rad);
  const double c_alp = std::cos(alpha), s_alp = std::sin(alpha);

  out.vel_ned_mps[0] = va * xw[0] + env.wind_ned_mps[0];
  out.vel_ned_mps[1] = va * xw[1] + env.wind_ned_mps[1];
  out.vel_ned_mps[2] = va * xw[2] + env.wind_ned_mps[2];

  // 오일러 경유 없이 직접 쿼터니언 곱: q_{n/b} = q_{n/w} ⊗ [cos(alpha/2), 0, sin(alpha/2), 0]
  const double q_alpha[4] = {std::cos(0.5 * alpha), 0.0, std::sin(0.5 * alpha), 0.0};
  double q_nb[4];
  quat_mul(q_nw, q_alpha, q_nb);
  norm_quat(q_nb, out.quat_ned_frd);

  // 속도축 롤각속도 + 협조선회 근사 각속도 (FRD)
  out.rate_frd_rps[0] = x[kRollRate] * c_alp;
  out.rate_frd_rps[1] = x[kAlphaDot];
  out.rate_frd_rps[2] = x[kRollRate] * s_alp;

  const double mu_now = std::atan2(yw[2], zw[2]);
  const std::array<double, kInputSize> u_eval = {alpha, mu_now, pc_to_throttle(x[kPower])};
  compute_acc_ned(x, u_eval, env, out.acc_ned_mps2);
}

void Dof5F16Model::from_kinematic(const KinematicSample& in, std::span<double> x) const {
  x[kLat] = in.lat_deg * kDegToRad;
  x[kLon] = in.lon_deg * kDegToRad;
  x[kAlt] = std::max(0.0, in.alt_m);

  const double vn = in.vel_ned_mps[0], ve = in.vel_ned_mps[1], vd = in.vel_ned_mps[2];
  const double speed = std::sqrt(vn * vn + ve * ve + vd * vd);
  const double va = std::max(speed, p_.min_speed_mps);
  double chi = 0.0, gamma = 0.0, mu = 0.0;
  double yaw = 0.0, pitch = 0.0, roll = 0.0;
  geo::quat_to_euler(in.quat_ned_frd, yaw, pitch, roll);
  if (std::hypot(vn, ve) > 1e-6) {
    chi = std::atan2(ve, vn);
    gamma = std::asin(std::clamp(-vd / std::max(speed, 1e-6), -1.0, 1.0));
  } else {
    chi = yaw;
    gamma = pitch;
  }
  mu = wrap_pi(roll);

  double q_nw[4];
  geo::euler_to_quat(chi, gamma, mu, q_nw);
  const TrimResult trim = compute_trim(va, x[kAlt], gamma);
  x[kSpeed] = va;
  x[kQw] = q_nw[0];
  x[kQx] = q_nw[1];
  x[kQy] = q_nw[2];
  x[kQz] = q_nw[3];
  x[kAlpha] = trim.alpha_rad;
  x[kRollRate] = 0.0;
  x[kPower] = trim.pa;
  x[kAlphaDot] = 0.0;
}

Dof5F16Model::TrimResult Dof5F16Model::compute_trim(double va_mps, double alt_m, double gamma_rad,
                                                    double gravity_mps2) const {
  const IsaState isa = isa_atmosphere(alt_m);
  const double va = std::max(va_mps, 25.0);
  const double mach = va / isa.a_sound_mps;
  const double qbar = 0.5 * isa.rho_kgpm3 * va * va;
  const double w = p_.mass_kg * gravity_mps2;
  const double q_s = std::max(qbar * p_.wing_area_m2, 1e-6);

  double alpha = 0.05;
  double thrust = 0.2 * w;
  for (int iter = 0; iter < 30; ++iter) {
    const double cl_req = (w * std::cos(gamma_rad) - thrust * std::sin(alpha)) / q_s;
    double cl = 0.0, cd = 0.0, cl0 = 0.0, cla = 0.0, cl_m = 0.0;
    aero_coeffs(alpha, mach, cl, cd, cl0, cla, cl_m);
    const double ratio = std::clamp(cl_req / std::max(cl_m, 1e-6), -0.98, 0.98);
    const double cl_lin_req = cl_m * std::atanh(ratio);
    const double alpha_new = std::clamp((cl_lin_req - cl0) / std::max(cla, 1e-6), p_.alpha_min_rad, p_.alpha_max_rad);
    double cl_n = 0.0, cd_n = 0.0, cl0_n = 0.0, cla_n = 0.0, clm_n = 0.0;
    aero_coeffs(alpha_new, mach, cl_n, cd_n, cl0_n, cla_n, clm_n);
    const double drag_new = q_s * cd_n;
    const double thrust_new = (drag_new + w * std::sin(gamma_rad)) / std::max(std::cos(alpha_new), 0.2);
    if (std::abs(alpha_new - alpha) < 1e-10 && std::abs(thrust_new - thrust) < 1e-6) {
      alpha = alpha_new;
      thrust = thrust_new;
      break;
    }
    alpha = alpha_new;
    thrust = thrust_new;
  }

  const double throttle = invert_thrust(alt_m, mach, thrust);
  const double pa = throttle_to_pc(throttle);
  const double t_actual = thrust_from_pa(alt_m, mach, pa);
  double cl = 0.0, cd = 0.0, cl0 = 0.0, cla = 0.0, cl_m = 0.0;
  aero_coeffs(alpha, mach, cl, cd, cl0, cla, cl_m);
  const double lift = q_s * cl;
  const double drag = q_s * cd;
  const double res_v = std::abs((t_actual * std::cos(alpha) - drag) / p_.mass_kg - gravity_mps2 * std::sin(gamma_rad));
  const double res_g = std::abs((lift + t_actual * std::sin(alpha) - w * std::cos(gamma_rad)) / (p_.mass_kg * va));
  const double residual = std::hypot(res_v, res_g * va);
  return TrimResult{alpha, throttle, pa, t_actual, drag, residual, residual < 1e-3};
}

Dof5F16Model::TrimResult Dof5F16Model::make_trim_state(double lat_deg, double lon_deg, double alt_m, double va_mps,
                                                       double chi_rad, double gamma_rad, double mu_rad,
                                                       std::span<double> x, std::span<double> u,
                                                       double gravity_mps2) const {
  const TrimResult tr = compute_trim(va_mps, alt_m, gamma_rad, gravity_mps2);
  double q_nw[4];
  geo::euler_to_quat(wrap_pi(chi_rad), gamma_rad, wrap_pi(mu_rad), q_nw);
  x[kLat] = lat_deg * kDegToRad;
  x[kLon] = lon_deg * kDegToRad;
  x[kAlt] = std::max(0.0, alt_m);
  x[kSpeed] = va_mps;
  x[kQw] = q_nw[0];
  x[kQx] = q_nw[1];
  x[kQy] = q_nw[2];
  x[kQz] = q_nw[3];
  x[kAlpha] = tr.alpha_rad;
  x[kRollRate] = 0.0;
  x[kPower] = tr.pa;
  x[kAlphaDot] = 0.0;
  if (u.size() >= kInputSize) {
    u[kAlphaCmd] = tr.alpha_rad;
    u[kBankCmd] = wrap_pi(mu_rad);
    u[kThrottleCmd] = tr.throttle;
  }
  return tr;
}

}  // namespace swarm::dyn
