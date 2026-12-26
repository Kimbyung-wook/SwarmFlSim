// IMP-DYN-001, IMP-DYN-002: 2-DoF 유니사이클, 3-DoF 질점 협조선회 (REQ-DYN-001, REQ-DYN-002, PRP-DYN-001)
// IMP-DYN-008: Params 필드를 ParamDesc로 노출한다(param_descs, get_param, set_param). 계층: 기체(한계값), 제어(시정수) (DEC-035)
//
// 공통
// - 위치 상태는 위도·경도(rad), 고도(m, MSL). to_kinematic이 deg로 바꾼다.
// - 속도 상태는 대기 속도다. 위치 변화와 to_kinematic 출력은 대기 속도 + 바람(대지 속도)이다 (DEC-023).
// - 자세 쿼터니언은 속도 방향(ψ, 비행경로각 γ)과 뱅크각 φ로 만든다. 받음각·옆미끄럼각은 0으로 본다.
// - 명령 추종은 1차 지연이다. 시정수는 RK4 프레임 스텝보다 충분히 커야 한다(τ > dt/2 권장).
#pragma once

#include <span>
#include <string_view>

#include "swarm/api/dynamics.hpp"
#include "swarm/dyn/integrators.hpp"

namespace swarm::dyn {

// 2-DoF: 수평 유니사이클 + 고도 1차 지연. 입력 KinematicCmd(speed, heading_rate, climb_rate)
class Dof2Model final : public DynamicsModel, public ErrorScaleProvider {
 public:
  enum State : std::size_t { kLat, kLon, kAlt, kSpeed, kHeading, kHeadingRate, kClimbRate, kStateSize };
  enum Input : std::size_t { kSpeedCmd, kHeadingRateCmd, kClimbRateCmd, kInputSize };

  struct Params {
    double tau_speed_s = 1.0;
    double tau_heading_rate_s = 0.2;
    double tau_climb_s = 0.5;
    double min_speed_mps = 0.0;
    double max_speed_mps = 400.0;
    double max_heading_rate_rps = 1.0;
    double max_climb_rate_mps = 50.0;
  };

  // IMP-DYN-010 (DEC-022): 기본 인자 `= {}` 대신 위임 생성자. GCC는 바깥 클래스 완성 전 중첩 구조체의
  // 기본 멤버 초기화를 기본 인자에서 쓰지 못한다
  Dof2Model() : Dof2Model(Params{}) {}
  explicit Dof2Model(Params p) : p_(p) {}
  std::string_view name() const override { return "dof2"; }
  int dof() const override { return 2; }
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
  // 제어 입력 u를 반영한 관성 가속도 NED [m/s²] 계산 (DEC-134)
  void compute_acc_ned(std::span<const double> x, std::span<const double> u, const Environment& env,
                       double acc_ned[3]) const;
  const Params& params() const { return p_; }

 private:
  Params p_;
};

// 3-DoF 질점 협조선회. 입력 KinematicCmd(speed, bank, climb_rate)
//   V̇ = (V_c − V)/τ_V,  φ̇ = (φ_c − φ)/τ_φ,  γ̇ = (asin(ḣ_c/V) − γ)/τ_γ
//   ψ̇ = g·tanφ / (V·cosγ)  → 정상 선회 반경 R = (V·cosγ)² / (g·tanφ)
class Dof3Model final : public DynamicsModel, public ErrorScaleProvider {
 public:
  enum State : std::size_t { kLat, kLon, kAlt, kSpeed, kHeading, kGamma, kBank, kStateSize };
  enum Input : std::size_t { kSpeedCmd, kBankCmd, kClimbRateCmd, kInputSize };

  struct Params {
    double tau_speed_s = 1.0;
    double tau_bank_s = 0.3;
    double tau_gamma_s = 0.5;
    double min_speed_mps = 1.0;  // 선회율·비행경로각 계산의 분모 하한
    double max_speed_mps = 400.0;
    double max_bank_rad = 1.0471975511965976;  // 60°
    double max_climb_rate_mps = 50.0;
    double max_gamma_rad = 0.5235987755982988;  // 30°
  };

  Dof3Model() : Dof3Model(Params{}) {}  // IMP-DYN-010
  explicit Dof3Model(Params p) : p_(p) {}
  std::string_view name() const override { return "dof3"; }
  int dof() const override { return 3; }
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
  // 제어 입력 u를 반영한 관성 가속도 NED [m/s²] 계산 (DEC-134)
  void compute_acc_ned(std::span<const double> x, std::span<const double> u, const Environment& env,
                       double acc_ned[3]) const;
  const Params& params() const { return p_; }

 private:
  Params p_;
};

// IMP-DYN-011 (DEC-126): Aerosonde 6-DoF 고정익 강체 동역학 (Beard & McLain Table E.2, ../bumpless 정합)
// - 상태(17): [lat, lon, alt, u_r, v_r, w_r, qw, qx, qy, qz, p, q, r, da, de, dr, dt]
//   - u_r, v_r, w_r: 동체(FRD) 기준 대기 상대속도 [m/s]. 정상풍에서 v_ned = R·v_r + wind, v̇_r = f/m − ω×v_r (DEC-023)
//   - qw..qz: NED→FRD 자세 쿼터니언(스칼라 우선), Baumgarte 노름 안정화 포함
//   - da, de, dr, dt: 1차 조종면 구동기(act_bw_rps) 및 엔진 지연(engine_tau_s) 상태
// - 입력(4): ActuatorCmd [aileron, elevator, rudder, throttle] (rad, rad, rad, 0..1)
class Dof6Model final : public DynamicsModel, public ErrorScaleProvider {
 public:
  enum State : std::size_t {
    kLat,
    kLon,
    kAlt,
    kU,
    kV,
    kW,
    kQw,
    kQx,
    kQy,
    kQz,
    kP,
    kQ,
    kR,
    kAileron,
    kElevator,
    kRudder,
    kThrottle,
    kStateSize
  };
  enum Input : std::size_t { kAileronCmd, kElevatorCmd, kRudderCmd, kThrottleCmd, kInputSize };

  struct Params {
    // 질량·관성·기하 (Beard & McLain Appendix E, Table E.2)
    double mass_kg = 11.0;
    double jx_kgm2 = 0.8244;
    double jy_kgm2 = 1.135;
    double jz_kgm2 = 1.759;
    double jxz_kgm2 = 0.1204;
    double wing_area_m2 = 0.55;
    double wing_span_m = 2.8956;
    double chord_m = 0.18994;
    double oswald_e = 0.9;

    // 운용 비행영역·구동기·엔진 지연 (../bumpless/aerosonde/sim.py 기준)
    double min_speed_mps = 18.0;
    double max_speed_mps = 32.0;
    double act_bw_rps = 25.0;          // 1차 조종면 구동기 대역폭 [rad/s] (0이면 지연 없음)
    double engine_tau_s = 0.3;         // 1차 엔진 지연 시정수 [s] (0이면 지연 없음)
    double max_deflection_rad = 0.5235987755982988;  // ±30°

    // 종방향 공력 계수
    double c_l_0 = 0.23;
    double c_d_0 = 0.043;
    double c_m_0 = 0.0135;
    double c_l_alpha = 5.61;
    double c_d_alpha = 0.03;
    double c_m_alpha = -2.74;
    double c_l_q = 7.95;
    double c_d_q = 0.0;
    double c_m_q = -38.21;
    double c_l_de = 0.13;
    double c_d_de = 0.0135;
    double c_m_de = -0.99;
    double stall_m = 50.0;
    double alpha0_rad = 0.47;
    double c_d_p = 0.0;

    // 횡·방향 공력 계수
    double c_y_0 = 0.0;
    double c_ell_0 = 0.0;
    double c_n_0 = 0.0;
    double c_y_beta = -0.98;
    double c_ell_beta = -0.13;
    double c_n_beta = 0.073;
    double c_y_p = 0.0;
    double c_ell_p = -0.51;
    double c_n_p = -0.069;
    double c_y_r = 0.0;
    double c_ell_r = 0.25;
    double c_n_r = -0.095;
    double c_y_da = 0.075;
    double c_ell_da = 0.17;
    double c_n_da = -0.011;
    double c_y_dr = 0.19;
    double c_ell_dr = 0.0024;
    double c_n_dr = -0.069;

    // 프로펠러·모터 모델 (Beard & McLain 2nd ed. §4.3)
    double d_prop_m = 20.0 * 0.0254;
    double kv_rpm_per_volt = 145.0;
    double r_motor_ohm = 0.042;
    double i0_amp = 1.5;
    double v_max_volt = 3.7 * 12.0;
    double c_q2 = -0.01664;
    double c_q1 = 0.004970;
    double c_q0 = 0.005230;
    double c_t2 = -0.1079;
    double c_t1 = -0.06044;
    double c_t0 = 0.09357;
  };

  struct TrimResult {
    double alpha = 0.0;
    double theta = 0.0;
    double phi = 0.0;
    double aileron = 0.0;
    double elevator = 0.0;
    double rudder = 0.0;
    double throttle = 0.5;
    double residual = 0.0;
    bool ok = false;
  };

  Dof6Model() : Dof6Model(Params{}) {}  // IMP-DYN-010 (DEC-022)
  explicit Dof6Model(Params p) : p_(p) {}
  std::string_view name() const override { return "dof6"; }
  int dof() const override { return 6; }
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
  // 제어 입력 u를 반영한 관성 가속도 NED [m/s²] 계산 (DEC-134)
  void compute_acc_ned(std::span<const double> x, std::span<const double> u, const Environment& env,
                       double acc_ned[3]) const;
  const Params& params() const { return p_; }

  // 정상 직선(또는 일정 비행경로각) 비행 트림 계산 (alt_m의 ISA 대기밀도 반영, DEC-133)
  TrimResult compute_trim(double va_mps, double gamma_rad = 0.0, const Environment& env = {},
                          double alt_m = 0.0) const;

  // 주어진 대기속도·방위각·경로각에서 트림 상태와 트림 입력을 구성한다
  TrimResult make_trim_state(double lat_deg, double lon_deg, double alt_m, double va_mps, double yaw_rad,
                             double gamma_rad, const Environment& env, std::span<double> x,
                             std::span<double> u) const;

  // 표준 ISA 대기밀도비 σ(h) 및 고도별 대기밀도 ρ(h) = ρ₀·σ(h) (DEC-133)
  static double isa_density_ratio(double alt_m);
  static double air_density(const Environment& env, double alt_m);

 private:
  Params p_;
};

}  // namespace swarm::dyn
