// IMP-DYN-014 (OPN-098 A안, DEC-134): 장세아(2012) 12상태 Wind-Quaternion 5-DoF F-16 동역학 모델
// - 상태(12): [lat(rad), lon(rad), alt(m), V_a(m/s), qw, qx, qy, qz, alpha(rad), p_w(rad/s), P_a(0..100), alpha_dot(rad/s)]
//   * (qw, qx, qy, qz): Wind→NED 단위 쿼터니언 q_{n/w} (짐벌락·1/cos(gamma) 특이점 완전 제거, 수직 360° 루프 지원)
// - 입력(3): AttitudeCmd(pitch_rad = alpha_cmd, roll_rad = mu_cmd, throttle = delta_th in [0, 1.5])
// - 대류권(<=11 km) + 성층권(11~20 km) ISA 표준 대기, 2차 받음각 동역학(wn=4.0, zeta=1.0), 9g/AOA 리미터, 해석적 관성 가속도 acc_ned_mps2
#pragma once

#include <array>
#include <span>
#include <string_view>

#include "swarm/api/dynamics.hpp"
#include "swarm/dyn/integrators.hpp"

namespace swarm::dyn {

class Dof5F16Model final : public DynamicsModel, public ErrorScaleProvider {
 public:
  enum State : std::size_t {
    kLat,
    kLon,
    kAlt,
    kSpeed,
    kQw,
    kQx,
    kQy,
    kQz,
    kAlpha,
    kRollRate,
    kPower,
    kAlphaDot,
    kStateSize
  };
  enum Input : std::size_t { kAlphaCmd, kBankCmd, kThrottleCmd, kInputSize };

  struct Params {
    // 장세아(2012) 원문 확정 기본값 (experiments/wvr_bfm_lab/f16_params.py::F16Params.jang_2012)
    double mass_kg = 8272.6;
    double wing_area_m2 = 27.87;
    double cl_min_drag = 0.05;

    // 7점 Mach 격자 간략화 공력 테이블
    std::array<double, 7> aero_mach_grid = {0.0, 0.6, 0.85, 1.0, 1.2, 1.6, 2.0};
    std::array<double, 7> cl_0_table = {0.04, 0.04, 0.04, 0.03, 0.025, 0.02, 0.015};
    std::array<double, 7> cl_alpha_table = {4.0, 4.0, 4.0, 4.0, 3.6, 2.9, 2.3};
    std::array<double, 7> cl_max_table = {1.92, 1.92, 1.80, 1.65, 1.45, 1.20, 1.00};
    std::array<double, 7> cd_0_table = {0.025, 0.025, 0.032, 0.070, 0.070, 0.068, 0.065};
    std::array<double, 7> k_induced_table = {0.145, 0.145, 0.155, 0.185, 0.210, 0.245, 0.280};

    // 6x6 고도×Mach 추력 테이블 [N] (Stevens & Lewis P_a in [0, 100] 구조)
    std::array<double, 6> thrust_alt_grid_m = {0.0, 3048.0, 6096.0, 9144.0, 12192.0, 15240.0};
    std::array<double, 6> thrust_mach_grid = {0.0, 0.4, 0.8, 1.2, 1.6, 2.0};
    std::array<std::array<double, 6>, 6> thrust_idle_n = {{
        {4450.0, 3100.0, 2200.0, 1800.0, 1500.0, 1200.0},
        {3300.0, 2400.0, 1800.0, 1450.0, 1200.0, 1000.0},
        {2400.0, 1800.0, 1350.0, 1100.0, 900.0, 750.0},
        {1700.0, 1300.0, 1000.0, 800.0, 650.0, 550.0},
        {1150.0, 900.0, 700.0, 580.0, 480.0, 400.0},
        {750.0, 600.0, 480.0, 400.0, 340.0, 280.0},
    }};
    std::array<std::array<double, 6>, 6> thrust_mil_n = {{
        {57800.0, 56000.0, 61000.0, 64000.0, 55000.0, 45000.0},
        {45000.0, 44500.0, 49500.0, 54000.0, 48000.0, 40000.0},
        {34000.0, 34500.0, 39500.0, 44500.0, 41000.0, 35000.0},
        {24500.0, 25500.0, 30000.0, 35500.0, 34000.0, 29500.0},
        {16500.0, 17500.0, 21500.0, 26500.0, 26500.0, 23500.0},
        {10500.0, 11500.0, 14500.0, 18500.0, 19500.0, 17500.0},
    }};
    std::array<std::array<double, 6>, 6> thrust_max_n = {{
        {106000.0, 109000.0, 122000.0, 135000.0, 128000.0, 112000.0},
        {84000.0, 87000.0, 99000.0, 114000.0, 112000.0, 100000.0},
        {64000.0, 67000.0, 78000.0, 93000.0, 95000.0, 86000.0},
        {47000.0, 50000.0, 59500.0, 74000.0, 78000.0, 72000.0},
        {32000.0, 34500.0, 42500.0, 55000.0, 60000.0, 56000.0},
        {20500.0, 22500.0, 28500.0, 38500.0, 43500.0, 41500.0},
    }};

    // 엔진·비행성(Flying Quality) 동역학
    double mil_throttle_split = 1.0;   // MIL [0, 1.0], A/B (1.0, 1.5]
    double max_throttle = 1.5;
    double tau_power_s = 0.20;
    double omega_n_alpha = 4.0;        // 2차 받음각 고유진동수 [rad/s]
    double zeta_alpha = 1.0;           // 2차 받음각 감쇠비 (임계감쇠)
    double tau_roll_s = 0.10;          // 속도축 롤 1차 지연 [s]

    // 비행영역·구동기 한계
    double alpha_min_rad = -10.0 * 3.14159265358979323846 / 180.0;
    double alpha_max_rad = 20.0 * 3.14159265358979323846 / 180.0;
    double alpha_rate_max_rps = 60.0 * 3.14159265358979323846 / 180.0;
    double nz_min = -3.0;
    double nz_max = 9.0;
    double roll_rate_max_rps = 200.0 * 3.14159265358979323846 / 180.0;
    double min_speed_mps = 50.0;
    double max_speed_mps = 720.0;
    double max_alt_m = 20000.0;

    // IMP-DYN-015: 다기종 5-DoF 공개 제원 프리셋 (docs/70_aircraft_bfm_manuals.md)
    static Params jang_2012();     // "f16": 장세아(2012) 원문 확정 기본값 (Rate Fighter, 9g, AOA 20°)
    static Params fa18_radius();   // "fa18": NASA TM-110216 기반 (Radius/High-AOA, 7.5g, AOA 35°)
    static Params f15_energy();    // "f15": 공개 F-15C 기반 (Energy/Vertical, 9g, 고추력, AOA 22°)
    static Params red_degraded();  // "red_degraded": 장세아(2012) 비교군 (6g, 50°/s)
    static Params from_airframe(std::string_view name);
    static bool is_known_airframe(std::string_view name);
  };

  struct IsaState {
    double rho_kgpm3 = 1.225;
    double a_sound_mps = 340.294;
    double temp_k = 288.15;
  };

  struct TrimResult {
    double alpha_rad = 0.0;
    double throttle = 0.5;
    double pa = 25.0;
    double thrust_n = 0.0;
    double drag_n = 0.0;
    double residual = 0.0;
    bool ok = false;
  };

  Dof5F16Model() : Dof5F16Model(Params{}) {}  // IMP-DYN-010 (DEC-022)
  explicit Dof5F16Model(Params p) : p_(p) {}

  std::string_view name() const override { return "dof5"; }
  int dof() const override { return 5; }
  std::size_t state_size() const override { return kStateSize; }
  std::size_t input_size() const override { return kInputSize; }
  void derivatives(double t, std::span<const double> x, std::span<const double> u, const Environment& env,
                   std::span<double> dxdt) const override;
  bool map_control(const swarm::v1::ControlOutput& cmd, std::span<double> u) const override;
  void to_kinematic(std::span<const double> x, const Environment& env, KinematicSample& out) const override;
  void from_kinematic(const KinematicSample& in, std::span<double> x) const override;
  std::span<const ParamDesc> param_descs() const override;
  double get_param(std::string_view name) const override;
  bool set_param(std::string_view name, double value) override;
  void error_scale(std::span<double> abs_scale, std::span<double> rel_scale) const override;

  // 제어 입력 u를 반영한 해석적 관성 가속도 NED [m/s²] (DEC-134)
  void compute_acc_ned(std::span<const double> x, std::span<const double> u, const Environment& env,
                       double acc_ned[3]) const;

  const Params& params() const { return p_; }

  // Wind-Quaternion 상태로부터 오일러각(chi, gamma, mu) 추출 및 쿼터니언 노름 조회 헬퍼
  static void wind_euler(std::span<const double> x, double& chi_rad, double& gamma_rad, double& mu_rad);
  static double quat_norm(std::span<const double> x);

  // 대류권(<=11 km) + 성층권(11~20 km) ISA 표준 대기
  static IsaState isa_atmosphere(double alt_m);

  // 정상 직선/일정 경로각 트림 계산 및 초기 상태 생성
  TrimResult compute_trim(double va_mps, double alt_m, double gamma_rad = 0.0,
                          double gravity_mps2 = 9.80665) const;
  TrimResult make_trim_state(double lat_deg, double lon_deg, double alt_m, double va_mps, double chi_rad,
                             double gamma_rad, double mu_rad, std::span<double> x, std::span<double> u,
                             double gravity_mps2 = 9.80665) const;

  double throttle_to_pc(double throttle) const;
  double pc_to_throttle(double pc) const;
  double thrust_from_pa(double alt_m, double mach, double pa) const;
  double invert_thrust(double alt_m, double mach, double thrust_cmd_n) const;
  void aero_coeffs(double alpha_rad, double mach, double& cl, double& cd, double& cl0, double& cla,
                   double& cl_max) const;

 private:
  Params p_;
};

using Dof5F16Params = Dof5F16Model::Params;

}  // namespace swarm::dyn
