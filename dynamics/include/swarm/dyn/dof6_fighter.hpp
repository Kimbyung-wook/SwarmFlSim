// IMP-DYN-016, IMP-DYN-017 (DEC-146, 계약 0.32.0): 17상태 쿼터니언 6-DoF 전투기 동역학 + FLCS/CAS + 외루프 GNC
// 공개(Distribution A) 원천: ref/dof6_fighters/DATA_SPEC.md
//   - f16  (Tier A):  NASA TP-1538 (Nguyen et al. 1979), Stevens & Lewis, JSBSim f16.xml
//   - fa18 (Tier A-): NASA TM-110216 / TM-107601 (HARV High-AOA), Chakraborty et al. (2011)
//   - f15  (Tier B):  JSBSim f15.xml + NASA TM-104252
//
// 상태 벡터(17): [lat(rad), lon(rad), alt(m), u, v, w (m/s FRD), qw, qx, qy, qz (Body->NED),
//                 p, q, r (rad/s FRD), P_a (0..100), de, da, dr (rad)]
// 입력 벡터(5):
//   - mode=0 (ActuatorCmd): [da_cmd, de_cmd, dr_cmd, throttle, 0.0]
//   - mode=1 (AttitudeCmd): [roll_rad, pitch_or_alpha_rad, yaw_rate_rps, throttle, 1.0] (FLCS 경유)
//   - mode=2 (KinematicCmd): [speed_mps, bank_rad, climb_rate_mps, heading_rate_rps, 2.0] (GNC+FLCS 경유)
#pragma once

#include <array>
#include <span>
#include <string_view>

#include "swarm/api/dynamics.hpp"
#include "swarm/dyn/integrators.hpp"

namespace swarm::dyn {

class Dof6FighterModel final : public DynamicsModel, public ErrorScaleProvider {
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
    kPower,
    kDe,
    kDa,
    kDr,
    kStateSize
  };

  enum Input : std::size_t {
    kIn0,
    kIn1,
    kIn2,
    kIn3,
    kMode,
    kInputSize
  };

  static constexpr double kModeActuator = 0.0;
  static constexpr double kModeAttitude = 1.0;
  static constexpr double kModeKinematic = 2.0;

  struct Params {
    // 기하 · 질량 · 관성 (SI / NED, DATA_SPEC.md §2, 기본값: F-16C NASA TP-1538)
    double mass_kg = 9298.6;
    double wing_area_m2 = 27.871;
    double wing_span_m = 9.144;
    double chord_m = 3.4503;
    double ixx_kgm2 = 12874.8;
    double iyy_kgm2 = 75673.6;
    double izz_kgm2 = 85552.1;
    double ixz_kgm2 = 1331.4;
    double h_eng_kgm2ps = 216.9;

    // 추진 (해면 기준, ISA 밀도비·Mach 스케일링)
    double thrust_idle_sl_n = 4450.0;
    double thrust_mil_sl_n = 57800.0;
    double thrust_max_sl_n = 129000.0;
    double tau_power_s = 0.45;
    double max_throttle = 1.5;  // [0, 1.0] MIL, (1.0, 1.5] A/B

    // 공력 기본 계수 (비선형 포스트스톨 블렌딩 + 동적 미계수, DATA_SPEC.md §4.2)
    double cl0 = 0.05;
    double cl_alpha = 4.15;
    double cl_max = 1.92;
    double alpha_stall_rad = 26.0 * 3.14159265358979323846 / 180.0;
    double cd0 = 0.024;
    double k_induced = 0.145;
    double cy_beta = -0.98;
    double cy_dr = 0.17;
    double cz_de = -0.52;
    double cx_q = 0.0;
    double cz_q = -3.8;

    // 종축 피치 모멘트 (F-16C는 정적 불안정 RSS: cm_alpha > 0, FLCS가 완전 안정화)
    double cm0 = -0.02;
    double cm_alpha = 0.06;
    double cm_de = -0.78;
    double cm_q = -12.5;

    // 횡·방향축 롤/요 모멘트
    double cl_beta = -0.10;
    double cl_da = 0.18;
    double cl_dr = 0.022;
    double cl_p = -0.44;
    double cl_r = 0.14;
    double cn_beta = 0.24;
    double cn_da = -0.022;
    double cn_dr = -0.12;
    double cn_p = -0.04;
    double cn_r = -0.34;

    // 조종면 포화 및 구동기 속도 제한 (DATA_SPEC.md §3)
    double de_min_rad = -25.0 * 3.14159265358979323846 / 180.0;
    double de_max_rad = 25.0 * 3.14159265358979323846 / 180.0;
    double de_rate_max_rps = 60.0 * 3.14159265358979323846 / 180.0;
    double da_min_rad = -21.5 * 3.14159265358979323846 / 180.0;
    double da_max_rad = 21.5 * 3.14159265358979323846 / 180.0;
    double da_rate_max_rps = 80.0 * 3.14159265358979323846 / 180.0;
    double dr_min_rad = -30.0 * 3.14159265358979323846 / 180.0;
    double dr_max_rad = 30.0 * 3.14159265358979323846 / 180.0;
    double dr_rate_max_rps = 120.0 * 3.14159265358979323846 / 180.0;
    double act_bw_rps = 20.2;  // 1차 구동기 대역폭 [rad/s]

    // 비행영역 및 FLCS/CAS 리미터
    double alpha_lim_rad = 25.0 * 3.14159265358979323846 / 180.0;
    double alpha_min_rad = -10.0 * 3.14159265358979323846 / 180.0;
    double nz_min = -3.0;
    double nz_max = 9.0;
    double roll_rate_max_rps = 200.0 * 3.14159265358979323846 / 180.0;
    double min_speed_mps = 50.0;
    double max_speed_mps = 720.0;
    double max_alt_m = 20000.0;

    // 3기종 프리셋 팩토리 (DATA_SPEC.md §1~§3)
    static Params f16_dof6();
    static Params fa18_dof6();
    static Params f15_dof6();
    static Params from_airframe(std::string_view name);
    static bool is_known_airframe(std::string_view name);
  };

  struct SurfaceCmd {
    double de_cmd_rad = 0.0;
    double da_cmd_rad = 0.0;
    double dr_cmd_rad = 0.0;
    double throttle = 0.5;
  };

  struct TrimResult {
    double alpha_rad = 0.0;
    double de_rad = 0.0;
    double throttle = 0.5;
    double pa = 25.0;
    double residual = 0.0;
    bool ok = false;
  };

  Dof6FighterModel() : Dof6FighterModel(Params::f16_dof6()) {}
  explicit Dof6FighterModel(Params p) : p_(p) {}

  std::string_view name() const override { return "dof6_fighter"; }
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

  // 관성 가속도 NED [m/s²] (DEC-134)
  void compute_acc_ned(std::span<const double> x, std::span<const double> u, const Environment& env,
                       double acc_ned[3]) const;

  // 내루프 FLCS/CAS: (nz_cmd, p_cmd_rps, throttle_cmd) -> 조종면 명령 (RSS 안정화 + AOA/Nz 리미터 + ARI/요댐퍼)
  SurfaceCmd flcs_control(std::span<const double> x, double nz_cmd, double p_cmd_rps, double throttle_cmd,
                          const Environment& env) const;

  // 외루프 GNC: HsaCommand(heading_rad, speed_mps, alt_m) -> FLCS 조종면 명령
  SurfaceCmd gnc_hsa(std::span<const double> x, double heading_rad, double speed_mps, double alt_m,
                     const Environment& env) const;

  // 외루프 GNC: KinematicCmd(speed_mps, bank_rad, climb_rate_mps) -> FLCS 조종면 명령
  SurfaceCmd gnc_kinematic(std::span<const double> x, double speed_mps, double bank_rad, double climb_rate_mps,
                           const Environment& env) const;

  // 수평/일정 경로각 트림 솔버 및 초기 상태 생성
  TrimResult compute_trim(double va_mps, double alt_m, double gamma_rad = 0.0,
                          double gravity_mps2 = 9.80665) const;
  TrimResult make_trim_state(double lat_deg, double lon_deg, double alt_m, double va_mps, double heading_rad,
                             double gamma_rad, std::span<double> x, std::span<double> u,
                             double gravity_mps2 = 9.80665) const;

  const Params& params() const { return p_; }

  // 쿼터니언 정규화 · 노름 · 공력각 헬퍼
  static void normalize_state_quat(std::span<double> x);
  static double quat_norm(std::span<const double> x);
  static void aero_angles(std::span<const double> x, double& va, double& alpha_rad, double& beta_rad);
  double thrust_from_pa(double alt_m, double mach, double pa) const;
  double throttle_to_pc(double throttle) const;
  double pc_to_throttle(double pc) const;

 private:
  Params p_;
};

using Dof6FighterParams = Dof6FighterModel::Params;

}  // namespace swarm::dyn
