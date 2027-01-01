// TC-DYN-001~015: 동역학 모델·적분기·지형 시험. 인자로 TC ID를 받아 해당 시험만 실행한다
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <sstream>
#include <numbers>
#include <stdexcept>
#include <string>
#include <type_traits>
#include <vector>

#include "swarm/dyn/dof5_f16.hpp"
#include "swarm/dyn/dof6_fighter.hpp"
#include "swarm/dyn/factory.hpp"
#include "swarm/dyn/geo.hpp"
#include "swarm/dyn/integrators.hpp"
#include "swarm/dyn/models.hpp"
#include "swarm/dyn/terrain.hpp"
#include "swarm/v1/fa.pb.h"

using namespace swarm::dyn;
namespace geo = swarm::dyn::geo;

namespace {

int g_failures = 0;

void check(bool cond, const char* what) {
  if (!cond) {
    std::fprintf(stderr, "FAIL: %s\n", what);
    ++g_failures;
  }
}

void check_near(double got, double want, double tol, const char* what) {
  if (!(std::abs(got - want) <= tol)) {
    std::fprintf(stderr, "FAIL: %s: got %.12g want %.12g (tol %.3g)\n", what, got, want, tol);
    ++g_failures;
  }
}

constexpr double kPi = std::numbers::pi;
constexpr double kLat0 = 37.5 * geo::kDegToRad;
constexpr double kLon0 = 127.0 * geo::kDegToRad;

// 시험용 조화 진동자 x'' = −x. 해 x = cos t (x0 = [1, 0])
class Oscillator final : public DynamicsModel {
 public:
  std::string_view name() const override { return "oscillator"; }
  int dof() const override { return 1; }
  std::size_t state_size() const override { return 2; }
  std::size_t input_size() const override { return 0; }
  void derivatives(double, std::span<const double> x, std::span<const double>, const Environment&,
                   std::span<double> dxdt) const override {
    dxdt[0] = x[1];
    dxdt[1] = -x[0];
  }
  bool map_control(const swarm::v1::ControlOutput&, std::span<double>) const override { return false; }
  void to_kinematic(std::span<const double>, const Environment&, KinematicSample&) const override {}
  void from_kinematic(const KinematicSample&, std::span<double>) const override {}
};

// 프레임 dt로 [0, T]를 적분한다. 각 프레임 끝에서 on_frame(t, x) 호출. 이벤트가 나면 그 결과를 돌려준다
struct RunResult {
  double t = 0.0;
  bool event = false;
  int substeps = 0;
  double max_error = 0.0;
};

RunResult run(Integrator& integ, const DynamicsModel& m, std::vector<double>& x, const std::vector<double>& u,
              const Environment& env, double T, double dt, const EventFn* event = nullptr,
              const std::function<void(double, const std::vector<double>&)>& on_frame = {}) {
  RunResult rr;
  double t = 0.0;
  while (T - t > 1e-12) {
    const double h = std::min(dt, T - t);
    const StepResult s = integ.step(m, t, h, x, u, env, event);
    rr.substeps += s.substeps;
    rr.max_error = std::max(rr.max_error, s.max_error);
    t = s.event ? s.t_end : t + h;
    if (on_frame) on_frame(t, x);
    if (s.event) {
      rr.event = true;
      break;
    }
  }
  rr.t = t;
  return rr;
}

// 시작점 기준 국지 북·동 거리(m)
void local_ne(double lat, double lon, double alt, double& n, double& e) {
  n = (lat - kLat0) * (geo::meridian_radius(0.5 * (lat + kLat0)) + alt);
  e = (lon - kLon0) * (geo::prime_vertical_radius(lat) + alt) * std::cos(lat);
}

std::vector<std::unique_ptr<Integrator>> both_integrators() {
  std::vector<std::unique_ptr<Integrator>> v;
  v.push_back(std::make_unique<Rk4Integrator>());
  v.push_back(std::make_unique<Rk45Integrator>(Rk45Integrator::Config{.rtol = 1e-9, .atol = 1e-9}));
  return v;
}

// ---------------------------------------------------------------- TC-DYN-001 등속(+일정 상승) 해석해
void tc001() {
  const double a = geo::kWgs84A, v = 50.0, c = 5.0, h0 = 100.0, T = 60.0;
  const double lon_exact = (v / c) * std::log((a + h0 + c * T) / (a + h0));
  Dof2Model m;
  for (auto& integ : both_integrators()) {
    std::vector<double> x = {0.0, 0.0, h0, v, kPi / 2, 0.0, c};
    run(*integ, m, x, {v, 0.0, c}, Environment{}, T, 0.02);
    check_near(x[Dof2Model::kLon] * (a + h0 + c * T), lon_exact * (a + h0 + c * T), 1e-4, "tc001 east distance (m)");
    check_near(x[Dof2Model::kAlt], h0 + c * T, 1e-6, "tc001 altitude");
    check_near(x[Dof2Model::kLat] * a, 0.0, 1e-6, "tc001 stays on equator");
  }
}

// 정상 선회: 시작점에서 북쪽으로 출발, 우선회. 중심은 동쪽 R. 한 바퀴 동안 중심까지 거리와 폐합 오차를 본다
void check_circle(Integrator& integ, const DynamicsModel& m, std::vector<double> x, const std::vector<double>& u,
                  double R, double T, std::size_t ilat, std::size_t ilon, std::size_t ialt, const char* tag) {
  double worst = 0.0;
  run(integ, m, x, u, Environment{}, T, 0.02, nullptr, [&](double, const std::vector<double>& s) {
    double n, e;
    local_ne(s[ilat], s[ilon], s[ialt], n, e);
    worst = std::max(worst, std::abs(std::hypot(n, e - R) - R));
  });
  double n, e;
  local_ne(x[ilat], x[ilon], x[ialt], n, e);
  std::string w = std::string(tag) + " radius deviation (m)", c = std::string(tag) + " closure (m)";
  check_near(worst, 0.0, 0.05, w.c_str());
  check_near(std::hypot(n, e), 0.0, 0.05, c.c_str());
}

// ---------------------------------------------------------------- TC-DYN-002 2-DoF 정상 선회 반경 V/ψ̇
void tc002() {
  const double v = 40.0, r = 0.2, R = v / r, T = 2 * kPi / r;
  Dof2Model m;
  for (auto& integ : both_integrators())
    check_circle(*integ, m, {kLat0, kLon0, 500.0, v, 0.0, r, 0.0}, {v, r, 0.0}, R, T, Dof2Model::kLat,
                 Dof2Model::kLon, Dof2Model::kAlt, "tc002");
}

// ---------------------------------------------------------------- TC-DYN-003 3-DoF 협조선회 반경 v²/(g·tanφ)
void tc003() {
  const double v = 30.0, phi = 30.0 * geo::kDegToRad, g = geo::kStdGravity;
  const double R = v * v / (g * std::tan(phi)), T = 2 * kPi * R / v;
  Dof3Model m;
  std::vector<double> x0 = {kLat0, kLon0, 500.0, v, 0.0, 0.0, phi}, d(7);
  m.derivatives(0.0, x0, std::vector<double>{v, phi, 0.0}, Environment{}, d);
  check_near(d[Dof3Model::kHeading], g * std::tan(phi) / v, 1e-12, "tc003 turn rate g·tanφ/V");
  for (auto& integ : both_integrators())
    check_circle(*integ, m, x0, {v, phi, 0.0}, R, T, Dof3Model::kLat, Dof3Model::kLon, Dof3Model::kAlt, "tc003");
}

double oscillator_error(Integrator& integ, double h, double T) {
  Oscillator m;
  std::vector<double> x = {1.0, 0.0};
  run(integ, m, x, {}, Environment{}, T, h);
  return std::hypot(x[0] - std::cos(T), x[1] + std::sin(T));
}

// ---------------------------------------------------------------- TC-DYN-004 RK4 오차 차수 ≈ 4
void tc004() {
  Rk4Integrator integ;
  const double e1 = oscillator_error(integ, 0.1, 10.0), e2 = oscillator_error(integ, 0.05, 10.0);
  const double order = std::log2(e1 / e2);
  std::printf("rk4: e(0.1)=%.3e e(0.05)=%.3e order=%.3f\n", e1, e2, order);
  check(order > 3.8 && order < 4.2, "tc004 rk4 order");
}

// ---------------------------------------------------------------- TC-DYN-005 RK45 고정 스텝 오차 차수 ≈ 5
void tc005() {
  // 허용치를 아주 크게 두면 거부가 없고, 프레임 = 스텝이 된다
  Rk45Integrator integ(Rk45Integrator::Config{.rtol = 1e30, .atol = 1e30});
  const double e1 = oscillator_error(integ, 0.2, 10.0), e2 = oscillator_error(integ, 0.1, 10.0);
  const double order = std::log2(e1 / e2);
  std::printf("rk45: e(0.2)=%.3e e(0.1)=%.3e order=%.3f\n", e1, e2, order);
  check(order > 4.7 && order < 5.3, "tc005 rk45 order");
}

// ---------------------------------------------------------------- TC-DYN-006 RK45 가변 스텝 허용치
void tc006() {
  const double T = 10.0, dt = 0.5;
  double err[2];
  int sub[2];
  const double tols[2] = {1e-6, 1e-9};
  for (int i = 0; i < 2; ++i) {
    Rk45Integrator integ(Rk45Integrator::Config{.rtol = tols[i], .atol = tols[i]});
    Oscillator m;
    std::vector<double> x = {1.0, 0.0};
    const RunResult rr = run(integ, m, x, {}, Environment{}, T, dt);
    err[i] = std::hypot(x[0] - std::cos(T), x[1] + std::sin(T));
    sub[i] = rr.substeps;
    check(rr.max_error <= 1.0, "tc006 accepted error within tolerance");
    std::printf("rk45 tol=%.0e: err=%.3e substeps=%d\n", tols[i], err[i], rr.substeps);
  }
  check(err[0] < 1e-4 && err[1] < 1e-7, "tc006 global error bounded");
  check(err[1] * 100 < err[0], "tc006 tighter tolerance reduces error");
  check(sub[1] > sub[0] && sub[1] > static_cast<int>(T / dt), "tc006 substeps grow inside frames");
}

// ---------------------------------------------------------------- TC-DYN-007 이벤트 시점 (cos t = 0 → π/2)
void tc007() {
  Oscillator m;
  const EventFn ev = [](double, std::span<const double> x) { return x[0]; };
  Rk4Integrator rk4(Rk4Integrator::Config{.max_step_s = 0.01, .event_time_tol_s = 1e-10});
  Rk45Integrator rk45(Rk45Integrator::Config{.rtol = 1e-11, .atol = 1e-11, .event_time_tol_s = 1e-10});
  Integrator* list[] = {&rk4, &rk45};
  for (Integrator* integ : list) {
    std::vector<double> x = {1.0, 0.0};
    const RunResult rr = run(*integ, m, x, {}, Environment{}, 3.0, 0.1, &ev);
    check(rr.event, "tc007 event fired");
    check_near(rr.t, kPi / 2, 1e-8, "tc007 event time");
    check(x[0] <= 0.0 && x[0] > -1e-8, "tc007 state at crossing");
  }
  // 0에서 시작하면 교차로 보지 않는다
  std::vector<double> x = {0.0, -1.0};
  const StepResult s = rk45.step(m, 0.0, 0.1, x, {}, Environment{}, &ev);
  check(!s.event, "tc007 no event when starting on the surface");
}

// ---------------------------------------------------------------- TC-DYN-008 지면 교차
void tc008() {
  // (a) 평지 50 m, 2-DoF 100 m에서 −10 m/s 하강 → t = 5 s
  {
    Dof2Model m;
    FlatTerrain flat(50.0);
    const EventFn ev = make_ground_event(m, flat);
    Rk4Integrator rk4(Rk4Integrator::Config{.event_time_tol_s = 1e-7});
    Rk45Integrator rk45(Rk45Integrator::Config{.event_time_tol_s = 1e-7});
    Integrator* list[] = {&rk4, &rk45};
    for (Integrator* integ : list) {
      std::vector<double> x = {kLat0, kLon0, 100.0, 30.0, 0.0, 0.0, -10.0};
      const RunResult rr = run(*integ, m, x, {30.0, 0.0, -10.0}, Environment{}, 20.0, 0.02, &ev);
      check(rr.event, "tc008a event fired");
      check_near(rr.t, 5.0, 1e-5, "tc008a impact time");
      check(x[Dof2Model::kAlt] - 50.0 <= 0.0 && x[Dof2Model::kAlt] - 50.0 > -1e-5, "tc008a impact altitude");
    }
  }
  // (b) 북쪽으로 오르는 격자 지형(0.1°당 200 m), 3-DoF 150 m 수평 비행 → 위도 +0.075°에서 충돌
  {
    const double lat0 = 37.5, lon0 = 127.0, v = 100.0, alt = 150.0;
    GridTerrain grid({lat0, lon0 - 0.05, 0.05, 0.05, 3, 3}, {0, 0, 0, 100, 100, 100, 200, 200, 200});
    Dof3Model m;
    const EventFn ev = make_ground_event(m, grid);
    Rk45Integrator integ(Rk45Integrator::Config{.event_time_tol_s = 1e-7});
    std::vector<double> x = {lat0 * geo::kDegToRad, lon0 * geo::kDegToRad, alt, v, 0.0, 0.0, 0.0};
    const RunResult rr = run(integ, m, x, {v, 0.0, 0.0}, Environment{}, 200.0, 0.02, &ev);
    const double dlat = 0.075 * geo::kDegToRad;
    const double t_exact = (geo::meridian_radius(lat0 * geo::kDegToRad + 0.5 * dlat) + alt) * dlat / v;
    check(rr.event, "tc008b event fired");
    check_near(rr.t, t_exact, 1e-3, "tc008b impact time");
    const double g = ev(rr.t, x);
    check(g <= 0.0 && g > -1e-4, "tc008b on terrain surface");
  }
}

// ---------------------------------------------------------------- TC-DYN-009 map_control 형식 검사
void tc009() {
  Dof2Model m2;
  Dof3Model m3;
  std::vector<double> u(3, -1.0);
  swarm::v1::ControlOutput empty, att, act, kin;
  att.mutable_attitude()->set_roll_rad(0.1);
  act.mutable_actuator()->set_throttle(0.5);
  auto* k = kin.mutable_kinematic();
  k->set_speed_mps(25.0);
  k->set_bank_rad(0.4);
  k->set_heading_rate_rps(0.1);
  k->set_climb_rate_mps(2.0);

  for (const DynamicsModel* m : {static_cast<const DynamicsModel*>(&m2), static_cast<const DynamicsModel*>(&m3)}) {
    check(!m->map_control(empty, u), "tc009 empty cmd rejected");
    check(!m->map_control(att, u), "tc009 attitude cmd rejected");
    check(!m->map_control(act, u), "tc009 actuator cmd rejected");
  }
  check(m2.map_control(kin, u) && u[0] == 25.0 && u[1] == 0.1 && u[2] == 2.0, "tc009 dof2 uses heading_rate");
  check(m3.map_control(kin, u) && u[0] == 25.0 && u[1] == 0.4 && u[2] == 2.0, "tc009 dof3 uses bank");
}

// ---------------------------------------------------------------- TC-DYN-010 격자 지형 보간
void tc010() {
  // 평면 h = 10 + 300·Δlat + 200·Δlon (deg)은 쌍선형 보간으로 정확히 재현된다
  const GridSpec spec{37.0, 126.0, 0.5, 0.25, 4, 5};
  std::vector<float> h(spec.rows * spec.cols);
  for (std::size_t r = 0; r < spec.rows; ++r)
    for (std::size_t c = 0; c < spec.cols; ++c)
      h[r * spec.cols + c] = static_cast<float>(10.0 + 300.0 * (r * spec.dlat_deg) + 200.0 * (c * spec.dlon_deg));
  GridTerrain grid(spec, h, -1.0);
  const auto plane = [](double lat, double lon) { return 10.0 + 300.0 * (lat - 37.0) + 200.0 * (lon - 126.0); };
  for (double lat : {37.0, 37.13, 37.5, 38.2, 38.5})
    for (double lon : {126.0, 126.07, 126.6, 127.0})
      check_near(grid.elevation_m(lat, lon), plane(lat, lon), 1e-3, "tc010 bilinear on plane");
  check_near(grid.elevation_m(36.9, 126.5), -1.0, 0.0, "tc010 outside south");
  check_near(grid.elevation_m(37.5, 127.1), -1.0, 0.0, "tc010 outside east");
  // 셀 안 비선형 보간
  GridTerrain cell({0.0, 0.0, 1.0, 1.0, 2, 2}, {0, 0, 0, 4});
  check_near(cell.elevation_m(0.5, 0.5), 1.0, 1e-12, "tc010 bilinear saddle");
  FlatTerrain flat(12.5);
  check_near(flat.elevation_m(37.0, 127.0), 12.5, 0.0, "tc010 flat");

  bool threw = false;
  try {
    GridTerrain bad(spec, std::vector<float>(3), 0.0);
  } catch (const std::invalid_argument&) {
    threw = true;
  }
  check(threw, "tc010 size mismatch throws");
}

bool quat_unit(const double q[4]) {
  return std::abs(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3] - 1.0) < 1e-12;
}

// ---------------------------------------------------------------- TC-DYN-011 상태 ⇄ KinematicSample, 자세
void tc011() {
  {
    Dof3Model m;
    const std::vector<double> x = {kLat0, kLon0, 800.0, 50.0, 1.0, 0.1, 0.3};
    KinematicSample k;
    m.to_kinematic(x, Environment{}, k);
    check_near(k.lat_deg, 37.5, 1e-12, "tc011 dof3 lat deg");
    check_near(k.vel_ned_mps[0], 50.0 * std::cos(0.1) * std::cos(1.0), 1e-12, "tc011 dof3 vn");
    check_near(k.vel_ned_mps[1], 50.0 * std::cos(0.1) * std::sin(1.0), 1e-12, "tc011 dof3 ve");
    check_near(k.vel_ned_mps[2], -50.0 * std::sin(0.1), 1e-12, "tc011 dof3 vd");
    double yaw, pitch, roll;
    geo::quat_to_euler(k.quat_ned_frd, yaw, pitch, roll);
    check(quat_unit(k.quat_ned_frd), "tc011 dof3 unit quaternion");
    check_near(yaw, 1.0, 1e-12, "tc011 dof3 yaw = heading");
    check_near(pitch, 0.1, 1e-12, "tc011 dof3 pitch = flight path angle");
    check_near(roll, 0.3, 1e-12, "tc011 dof3 roll = bank");
    std::vector<double> back(7);
    m.from_kinematic(k, back);
    for (std::size_t i = 0; i < 7; ++i) check_near(back[i], x[i], 1e-9, "tc011 dof3 round trip");
  }
  {
    Dof2Model m;
    const std::vector<double> x = {kLat0, kLon0, 300.0, 40.0, -2.0, 0.1, 3.0};
    KinematicSample k;
    m.to_kinematic(x, Environment{}, k);
    double yaw, pitch, roll;
    geo::quat_to_euler(k.quat_ned_frd, yaw, pitch, roll);
    check(quat_unit(k.quat_ned_frd), "tc011 dof2 unit quaternion");
    check_near(yaw, -2.0, 1e-12, "tc011 dof2 yaw = heading");
    check_near(roll, std::atan(40.0 * 0.1 / geo::kStdGravity), 1e-12, "tc011 dof2 coordinated bank");
    check_near(k.vel_ned_mps[2], -3.0, 1e-12, "tc011 dof2 vd");
    std::vector<double> back(7);
    m.from_kinematic(k, back);
    for (std::size_t i = 0; i < 7; ++i) check_near(back[i], x[i], 1e-9, "tc011 dof2 round trip");
  }
}

// ---------------------------------------------------------------- TC-DYN-012 팩토리
void tc012() {
  for (const auto& n : model_names()) check(make_model(n) != nullptr, "tc012 model created");
  for (const auto& n : reserved_model_names()) check(make_model(n) == nullptr, "tc012 reserved model is null");
  for (const auto& n : integrator_names()) check(make_integrator(n) != nullptr, "tc012 integrator created");
  check(make_model("nope") == nullptr && make_integrator("nope") == nullptr, "tc012 unknown name");
  check(make_model(swarm::v1::DYNAMICS_KIND_DOF3)->dof() == 3, "tc012 kind dof3");
  check(make_model(swarm::v1::DYNAMICS_KIND_DOF2)->dof() == 2, "tc012 kind dof2");
  check(make_model(swarm::v1::DYNAMICS_KIND_DOF6)->dof() == 6, "tc012 kind dof6");
  check(make_model(swarm::v1::DYNAMICS_KIND_DOF5)->dof() == 5, "tc012 kind dof5");
  check(make_model(swarm::v1::DYNAMICS_KIND_STATIC) == nullptr, "tc012 kind static");

  auto m = make_model("dof3", {{"max_bank_rad", 0.5}});
  check(static_cast<Dof3Model&>(*m).params().max_bank_rad == 0.5, "tc012 model param override");
  auto m6 = make_model("dof6", {{"act_bw_rps", 20.0}});
  check(static_cast<Dof6Model&>(*m6).params().act_bw_rps == 20.0, "tc012 dof6 param override");
  auto i = make_integrator("rk45", {{"rtol", 1e-8}, {"max_substeps", 50}});
  check(static_cast<Rk45Integrator&>(*i).config().rtol == 1e-8, "tc012 integrator param override");
  check(static_cast<Rk45Integrator&>(*i).config().max_substeps == 50, "tc012 max_substeps override");
  bool threw = false;
  try {
    make_model("dof2", {{"bank", 1.0}});
  } catch (const std::invalid_argument&) {
    threw = true;
  }
  check(threw, "tc012 unknown parameter throws");
}

// ---------------------------------------------------------------- TC-DYN-013 바람: 대지 속도·위치 표류 (DEC-023)
void tc013() {
  Environment env;
  env.wind_ned_mps[1] = 10.0;  // 동풍 성분 10 m/s
  const double v = 50.0, T = 60.0;
  for (auto& integ : both_integrators()) {
    Dof2Model m;
    std::vector<double> x = {kLat0, kLon0, 500.0, v, 0.0, 0.0, 0.0};  // 북쪽 수평 비행
    run(*integ, m, x, {v, 0.0, 0.0}, env, T, 0.02);
    double n, e;
    local_ne(x[Dof2Model::kLat], x[Dof2Model::kLon], x[Dof2Model::kAlt], n, e);
    check_near(n, v * T, 0.5, "tc013 dof2 north distance");
    check_near(e, 10.0 * T, 0.5, "tc013 dof2 east drift by wind");
    KinematicSample k;
    m.to_kinematic(x, env, k);
    check_near(k.vel_ned_mps[0], v, 1e-9, "tc013 dof2 ground vn");
    check_near(k.vel_ned_mps[1], 10.0, 1e-9, "tc013 dof2 ground ve = wind");
  }
  {
    Dof3Model m;
    Environment g;
    g.gravity_mps2 = 9.0;
    const std::vector<double> x = {kLat0, kLon0, 800.0, 50.0, 0.0, 0.0, 0.3};
    KinematicSample k;
    m.to_kinematic(x, g, k);
    double yaw, pitch, roll;
    geo::quat_to_euler(k.quat_ned_frd, yaw, pitch, roll);
    check_near(k.rate_frd_rps[2] / std::cos(roll), 9.0 * std::tan(0.3) / 50.0, 1e-9, "tc013 dof3 turn rate uses env gravity");
  }
}

// TC-DYN-014: 매개변수 노출 (DEC-035). 선언 표 ↔ 기본값, get/set, 범위·이름 거부, 모델 동작 반영, 팩토리 이름과 일치
void tc014() {
  for (const char* name : {"dof2", "dof3"}) {
    auto m = make_model(name);
    const auto descs = m->param_descs();
    check(descs.size() >= 7, "tc014 descs not empty");
    bool control = false, airframe = false;
    for (const auto& d : descs) {
      check_near(m->get_param(d.name), d.default_value, 0.0, "tc014 default equals desc");
      check(d.min <= d.default_value && d.default_value <= d.max && d.runtime, "tc014 desc range/runtime");
      control |= d.layer == ParamLayer::kControl;
      airframe |= d.layer == ParamLayer::kAirframe;
    }
    check(control && airframe, "tc014 control and airframe layers");

    check(m->set_param("tau_speed_s", 2.5) && m->get_param("tau_speed_s") == 2.5, "tc014 set ok");
    check(!m->set_param("tau_speed_s", 0.0) && m->get_param("tau_speed_s") == 2.5, "tc014 below min rejected, unchanged");
    check(!m->set_param("tau_speed_s", 1e9) && m->get_param("tau_speed_s") == 2.5, "tc014 above max rejected");
    check(!m->set_param("tau_speed_s", std::nan("")) && m->get_param("tau_speed_s") == 2.5, "tc014 nan rejected");
    check(!m->set_param("no_such_param", 1.0) && m->get_param("no_such_param") == 0.0, "tc014 unknown name");
  }

  // 선언 이름은 팩토리 파라미터 이름과 같다
  for (const auto& d : make_model("dof3")->param_descs()) {
    Params p{{std::string(d.name), d.max}};
    auto m = make_model("dof3", p);
    check_near(m->get_param(d.name), d.max, 0.0, "tc014 factory name matches desc");
  }

  // 동작 반영: 최대 선회율을 줄이면 선회율 명령이 잘리고, 속도 시정수를 키우면 가속이 느려진다
  auto turn_accel = [](double limit) {
    Dof2Model m;
    check(m.set_param("max_heading_rate_rps", limit), "tc014 set limit");
    Environment env;
    std::vector<double> x(Dof2Model::kStateSize, 0.0), u = {30.0, 0.5, 0.0}, k(x.size());
    x[Dof2Model::kSpeed] = 30.0;
    m.derivatives(0.0, x, u, env, k);
    return k[Dof2Model::kHeadingRate] * m.params().tau_heading_rate_s;  // = 잘린 명령
  };
  check_near(turn_accel(1.0), 0.5, 1e-12, "tc014 rate within limit");
  check_near(turn_accel(0.2), 0.2, 1e-12, "tc014 rate clamped by changed limit");

  Dof3Model slow, fast;
  check(slow.set_param("tau_speed_s", 10.0), "tc014 set tau");
  std::vector<double> x(Dof3Model::kStateSize, 0.0), u = {30.0, 0.0, 0.0}, a(x.size()), b(x.size());
  x[Dof3Model::kSpeed] = 20.0;
  Environment env;
  slow.derivatives(0.0, x, u, env, a);
  fast.derivatives(0.0, x, u, env, b);
  check_near(a[Dof3Model::kSpeed], 1.0, 1e-12, "tc014 slow tau accel");
  check_near(b[Dof3Model::kSpeed], 10.0, 1e-12, "tc014 default tau accel");
}

struct Case {
  const char* id;
  void (*fn)();
};

// TC-DYN-015: 원시 격자 + JSON 머리글 DEM 로더 (IMP-DYN-009, DEC-053). 합성 능선, nodata, 경계, 형식 오류
void tc015() {
  namespace fs = std::filesystem;
  const fs::path data = SWARM_DYN_TEST_DATA;
  const RawDemLoader ld(-1.0, 5.0);
  auto g = ld.load(data / "ridge.json");
  check(g->spec().rows == 101 && g->spec().cols == 101, "tc015 dims");
  check_near(g->elevation_m(37.008, 127.0), 1200.0, 1e-6, "tc015 ridge crest");
  check_near(g->elevation_m(37.006, 127.05), 600.0, 1e-6, "tc015 ridge flank node");
  check_near(g->elevation_m(37.007, 127.0), 900.0, 1e-6, "tc015 bilinear between rows");
  check_near(g->elevation_m(36.95, 127.0), 0.0, 0.0, "tc015 flat south");
  check_near(g->elevation_m(36.9, 126.9), 5.0, 1e-9, "tc015 nodata -> fill (south-west node, row 0 = south)");
  check_near(g->elevation_m(36.9, 126.902), 0.0, 1e-9, "tc015 neighbour of nodata");
  check_near(g->elevation_m(36.899, 127.0), -1.0, 0.0, "tc015 outside south -> outside_m");
  check_near(g->elevation_m(37.0, 127.1001), -1.0, 0.0, "tc015 outside east -> outside_m");
  check(g->contains(37.0999, 127.0999) && !g->contains(37.1001, 127.0), "tc015 contains boundary");

  // 형식 오류: 머리글을 바꿔 임시 디렉터리에 쓴다
  const fs::path tmp = fs::temp_directory_path() / "swarm_tc_dyn_015";
  fs::create_directories(tmp);
  fs::copy_file(data / "ridge.bin", tmp / "ridge.bin", fs::copy_options::overwrite_existing);
  std::string base;
  {
    std::ifstream f(data / "ridge.json", std::ios::binary);
    std::ostringstream s;
    s << f.rdbuf();
    base = s.str();
  }
  auto variant = [&](const std::string& from, const std::string& to) {
    std::string t = base;
    const auto p = t.find(from);
    if (p == std::string::npos) {
      std::fprintf(stderr, "FAIL: tc015 fixture lacks '%s'\n", from.c_str());
      ++g_failures;
      return t;
    }
    return t.replace(p, from.size(), to);
  };
  auto expect_throw = [&](const std::string& json, bool runtime, const char* what) {
    {
      std::ofstream f(tmp / "h.json", std::ios::binary | std::ios::trunc);
      f << json;
    }
    bool ok = false;
    try {
      ld.load(tmp / "h.json");
    } catch (const std::invalid_argument&) {
      ok = !runtime;
    } catch (const std::runtime_error&) {
      ok = runtime;
    }
    if (!ok) {
      std::fprintf(stderr, "FAIL: tc015 expected %s: %s\n", runtime ? "runtime_error" : "invalid_argument", what);
      ++g_failures;
    }
  };
  {
    std::ofstream f(tmp / "h.json", std::ios::binary | std::ios::trunc);
    f << base;
  }
  check(ld.load(tmp / "h.json")->spec().rows == 101, "tc015 copied header loads");
  expect_throw("{ not json", false, "bad json");
  expect_throw(variant("\"swarm-dem-grid\"", "\"other\""), false, "format");
  expect_throw(variant("\"version\": 1", "\"version\": 2"), false, "version");
  expect_throw(variant("\"int16\"", "\"float32\""), false, "sample_type");
  expect_throw(variant("\"little\"", "\"big\""), false, "byte_order");
  expect_throw(variant("\"south_to_north\"", "\"north_to_south\""), false, "row_order");
  expect_throw(variant("\"rows\": 101", "\"rows\": 100"), false, "size mismatch");
  expect_throw(variant("\"rows\": 101", "\"rows\": 1"), false, "rows < 2");
  expect_throw(variant("\"rows\": 101", "\"rows\": 100.5"), false, "fractional rows");
  expect_throw(variant("\"rows\": 101,", ""), false, "missing rows");
  expect_throw(variant("\"dlat_deg\": 0.002", "\"dlat_deg\": 0"), false, "zero spacing");
  expect_throw(variant("\"lat0_deg\": 36.9", "\"lat0_deg\": 89.9"), false, "beyond lat 90");
  expect_throw(variant("\"units\": \"m\"", "\"units\": \"ft\""), false, "units");
  expect_throw(variant("\"nodata\": -32768", "\"nodata\": 40000"), false, "nodata range");
  expect_throw(variant("\"ridge.bin\"", "\"missing.bin\""), true, "missing data file");
  bool rt = false;
  try {
    ld.load(tmp / "no_such.json");
  } catch (const std::runtime_error&) {
    rt = true;
  }
  check(rt, "tc015 missing header -> runtime_error");
  fs::remove_all(tmp);

  // int16 격자 생성자 크기 검사
  bool thrown = false;
  try {
    GridTerrain(kInt16Heights, GridSpec{0, 0, 1, 1, 2, 2}, std::vector<std::int16_t>(3));
  } catch (const std::invalid_argument&) {
    thrown = true;
  }
  check(thrown, "tc015 int16 size mismatch");
  check_near(GridTerrain(kInt16Heights, GridSpec{0, 0, 1, 1, 2, 2}, std::vector<std::int16_t>{0, 10, 20, 30})
                 .elevation_m(0.5, 0.5),
             15.0, 1e-12, "tc015 int16 bilinear");
}

// TC-DYN-016: 기본 생성자 = 기본값 Config/Params 생성자, 설정 생성자는 explicit 유지 (IMP-DYN-010, DEC-022)
static_assert(std::is_default_constructible_v<Rk4Integrator> && !std::is_convertible_v<Rk4Integrator::Config, Rk4Integrator>);
static_assert(std::is_default_constructible_v<Rk45Integrator> && !std::is_convertible_v<Rk45Integrator::Config, Rk45Integrator>);
static_assert(std::is_default_constructible_v<Dof2Model> && !std::is_convertible_v<Dof2Model::Params, Dof2Model>);
static_assert(std::is_default_constructible_v<Dof3Model> && !std::is_convertible_v<Dof3Model::Params, Dof3Model>);

void tc016() {
  const Rk4Integrator r4;
  const Rk4Integrator::Config c4{};
  check(r4.config().max_step_s == c4.max_step_s && r4.config().event_time_tol_s == c4.event_time_tol_s, "tc016 rk4");
  const Rk45Integrator r45;
  const Rk45Integrator::Config c45{};
  check(r45.config().rtol == c45.rtol && r45.config().atol == c45.atol && r45.config().min_step_s == c45.min_step_s &&
            r45.config().max_step_s == c45.max_step_s && r45.config().event_time_tol_s == c45.event_time_tol_s &&
            r45.config().max_substeps == c45.max_substeps,
        "tc016 rk45");
  const Dof2Model m2;
  const Dof2Model::Params p2{};
  check(m2.params().tau_speed_s == p2.tau_speed_s && m2.params().tau_heading_rate_s == p2.tau_heading_rate_s &&
            m2.params().tau_climb_s == p2.tau_climb_s && m2.params().min_speed_mps == p2.min_speed_mps &&
            m2.params().max_speed_mps == p2.max_speed_mps &&
            m2.params().max_heading_rate_rps == p2.max_heading_rate_rps &&
            m2.params().max_climb_rate_mps == p2.max_climb_rate_mps,
        "tc016 dof2");
  const Dof3Model m3;
  const Dof3Model::Params p3{};
  check(m3.params().tau_speed_s == p3.tau_speed_s && m3.params().tau_bank_s == p3.tau_bank_s &&
            m3.params().tau_gamma_s == p3.tau_gamma_s && m3.params().min_speed_mps == p3.min_speed_mps &&
            m3.params().max_speed_mps == p3.max_speed_mps && m3.params().max_bank_rad == p3.max_bank_rad &&
            m3.params().max_climb_rate_mps == p3.max_climb_rate_mps && m3.params().max_gamma_rad == p3.max_gamma_rad,
        "tc016 dof3");
  // 설정 생성자 경로는 그대로 값을 받는다
  Rk4Integrator::Config c4b;
  c4b.max_step_s = 0.01;
  check(Rk4Integrator(c4b).config().max_step_s == 0.01, "tc016 rk4 cfg");
  Dof3Model::Params p3b;
  p3b.tau_bank_s = 0.7;
  check(Dof3Model(p3b).params().tau_bank_s == 0.7, "tc016 dof3 params");
}

// TC-DYN-017: 속도 상·하한 교차 설정 거부 (min_speed_mps <= max_speed_mps 유지)
void tc017() {
  Dof2Model m2;
  check(m2.set_param("max_speed_mps", 30.0), "tc017 dof2 set max 30");
  check(!m2.set_param("min_speed_mps", 40.0), "tc017 dof2 reject min > max");
  check(m2.set_param("min_speed_mps", 20.0), "tc017 dof2 set min 20");
  check(!m2.set_param("max_speed_mps", 10.0), "tc017 dof2 reject max < min");

  Dof3Model m3;
  check(m3.set_param("max_speed_mps", 30.0), "tc017 dof3 set max 30");
  check(!m3.set_param("min_speed_mps", 40.0), "tc017 dof3 reject min > max");
  check(m3.set_param("min_speed_mps", 20.0), "tc017 dof3 set min 20");
  check(!m3.set_param("max_speed_mps", 10.0), "tc017 dof3 reject max < min");
}

// TC-DYN-018: Aerosonde 6-DoF 트림 평형 유지, 조종면 응답 부호, map_control, 매개변수 노출 (IMP-DYN-011, DEC-126)
static_assert(std::is_default_constructible_v<Dof6Model> && !std::is_convertible_v<Dof6Model::Params, Dof6Model>);

void tc018() {
  Dof6Model m;
  const Environment env;

  // 1) 비행영역(18, 25, 32 m/s) 트림 수렴 및 물리 타당성 확인
  for (double va : {18.0, 25.0, 32.0}) {
    const auto tr = m.compute_trim(va, 0.0, env);
    check(tr.ok && tr.residual < 1e-9, "tc018 trim converged");
    check(tr.alpha > 0.0 && tr.alpha < 0.25, "tc018 trim alpha reasonable");
    check(tr.elevator < 0.0 && tr.elevator > -0.4, "tc018 trim elevator negative");
    check(tr.throttle > 0.2 && tr.throttle < 0.98, "tc018 trim throttle in range");
  }

  // 2) Va=25 m/s 수평 트림 10 s 유지 (RK45)
  std::vector<double> x(Dof6Model::kStateSize), u(Dof6Model::kInputSize);
  const auto tr = m.make_trim_state(37.5, 127.0, 500.0, 25.0, 0.0, 0.0, env, x, u);
  check(tr.ok, "tc018 make_trim_state ok");

  // to_kinematic / from_kinematic 왕복 (위치·속도·자세·각속도)
  KinematicSample ks;
  m.to_kinematic(x, env, ks);
  std::vector<double> x_rt(Dof6Model::kStateSize);
  m.from_kinematic(ks, x_rt);
  for (std::size_t i = 0; i <= Dof6Model::kR; ++i)
    check_near(x_rt[i], x[i], 1e-9, "tc018 round trip state");

  Rk45Integrator rk45(Rk45Integrator::Config{.rtol = 1e-8, .atol = 1e-8});
  run(rk45, m, x, u, env, 10.0, 0.02);
  const double va_end = std::sqrt(x[Dof6Model::kU] * x[Dof6Model::kU] + x[Dof6Model::kV] * x[Dof6Model::kV] +
                                  x[Dof6Model::kW] * x[Dof6Model::kW]);
  check_near(x[Dof6Model::kAlt], 500.0, 0.05, "tc018 trim altitude held");
  check_near(va_end, 25.0, 0.05, "tc018 trim airspeed held");
  const double qnorm = std::sqrt(x[Dof6Model::kQw] * x[Dof6Model::kQw] + x[Dof6Model::kQx] * x[Dof6Model::kQx] +
                                 x[Dof6Model::kQy] * x[Dof6Model::kQy] + x[Dof6Model::kQz] * x[Dof6Model::kQz]);
  check_near(qnorm, 1.0, 1e-7, "tc018 quaternion unit norm");

  // 3) 조종면·추력 응답 부호 확인 (즉시 구동기 모델로 1차 미분 부호 검증)
  Dof6Model::Params instant_p;
  instant_p.act_bw_rps = 0.0;
  instant_p.engine_tau_s = 0.0;
  Dof6Model mi(instant_p);
  std::vector<double> xt(Dof6Model::kStateSize), ut(Dof6Model::kInputSize), d(Dof6Model::kStateSize);
  mi.make_trim_state(37.5, 127.0, 500.0, 25.0, 0.0, 0.0, env, xt, ut);
  const double step = 5.0 * geo::kDegToRad;

  // +엘리베이터 → 기수 내림 (q_dot < 0, C_m_de < 0)
  auto u_e = ut;
  u_e[Dof6Model::kElevatorCmd] += step;
  mi.derivatives(0.0, xt, u_e, env, d);
  check(d[Dof6Model::kQ] < -1.0, "tc018 positive elevator pitches nose down");

  // +에일러론 → 우측 롤 (p_dot > 0, C_ell_da > 0)
  auto u_a = ut;
  u_a[Dof6Model::kAileronCmd] += step;
  mi.derivatives(0.0, xt, u_a, env, d);
  check(d[Dof6Model::kP] > 1.0, "tc018 positive aileron rolls right");

  // +러더 → 좌측 요 (r_dot < 0, C_n_dr < 0)
  auto u_r = ut;
  u_r[Dof6Model::kRudderCmd] += step;
  mi.derivatives(0.0, xt, u_r, env, d);
  check(d[Dof6Model::kR] < -0.5, "tc018 positive rudder yaws left");

  // +스로틀 → 전진 가속 (u_dot > 0)
  auto u_t = ut;
  u_t[Dof6Model::kThrottleCmd] = std::min(1.0, ut[Dof6Model::kThrottleCmd] + 0.15);
  mi.derivatives(0.0, xt, u_t, env, d);
  check(d[Dof6Model::kU] > 0.5, "tc018 higher throttle accelerates forward");

  // 4) map_control 형식 검사 (ActuatorCmd만 수락)
  swarm::v1::ControlOutput empty, kin, att, act;
  kin.mutable_kinematic()->set_speed_mps(25.0);
  att.mutable_attitude()->set_roll_rad(0.1);
  auto* ac = act.mutable_actuator();
  ac->set_aileron(0.05);
  ac->set_elevator(-0.1);
  ac->set_rudder(0.02);
  ac->set_throttle(0.7);
  std::vector<double> mapped(4, -9.0);
  check(!m.map_control(empty, mapped), "tc018 reject empty");
  check(!m.map_control(kin, mapped), "tc018 reject kinematic");
  check(!m.map_control(att, mapped), "tc018 reject attitude");
  check(m.map_control(act, mapped), "tc018 accept actuator");
  check_near(mapped[Dof6Model::kAileronCmd], 0.05, 1e-12, "tc018 mapped aileron");
  check_near(mapped[Dof6Model::kElevatorCmd], -0.1, 1e-12, "tc018 mapped elevator");
  check_near(mapped[Dof6Model::kRudderCmd], 0.02, 1e-12, "tc018 mapped rudder");
  check_near(mapped[Dof6Model::kThrottleCmd], 0.7, 1e-12, "tc018 mapped throttle");

  // 5) 매개변수 노출 및 runtime 플래그 (질량·관성은 false, 구동기·속도는 true)
  const auto descs = m.param_descs();
  check(descs.size() >= 13, "tc018 param descs");
  bool saw_static_airframe = false, saw_runtime_ctrl = false;
  for (const auto& pd : descs) {
    check_near(m.get_param(pd.name), pd.default_value, 0.0, "tc018 param default");
    if (pd.name == "mass_kg") saw_static_airframe = (!pd.runtime && pd.layer == ParamLayer::kAirframe);
    if (pd.name == "act_bw_rps") saw_runtime_ctrl = (pd.runtime && pd.layer == ParamLayer::kControl);
  }
  check(saw_static_airframe && saw_runtime_ctrl, "tc018 runtime/layer flags");
  check(m.set_param("act_bw_rps", 30.0) && m.get_param("act_bw_rps") == 30.0, "tc018 set param ok");
  check(!m.set_param("act_bw_rps", -1.0) && m.get_param("act_bw_rps") == 30.0, "tc018 reject out of range");
  check(!m.set_param("min_speed_mps", 40.0), "tc018 reject min > max");
  check(!m.set_param("jxz_kgm2", 5.0), "tc018 reject invalid inertia matrix");
}

// TC-DYN-019: Aerosonde 6-DoF 바람 표류(DEC-023) 및 지면 충돌 이벤트 (IMP-DYN-011)
void tc019() {
  Dof6Model m;
  // (a) 동풍 10 m/s에서 북향 Va=25 m/s 트림 10 s 비행 → 북 250 m, 동 100 m 표류
  {
    Environment env;
    env.wind_ned_mps[1] = 10.0;
    std::vector<double> x(Dof6Model::kStateSize), u(Dof6Model::kInputSize);
    m.make_trim_state(37.5, 127.0, 500.0, 25.0, 0.0, 0.0, env, x, u);
    Rk45Integrator rk45(Rk45Integrator::Config{.rtol = 1e-8, .atol = 1e-8});
    run(rk45, m, x, u, env, 10.0, 0.02);
    double n, e;
    local_ne(x[Dof6Model::kLat], x[Dof6Model::kLon], x[Dof6Model::kAlt], n, e);
    check_near(n, 250.0, 1.0, "tc019 dof6 wind north distance");
    check_near(e, 100.0, 1.0, "tc019 dof6 wind east drift");
    KinematicSample ks;
    m.to_kinematic(x, env, ks);
    check_near(ks.vel_ned_mps[0], 25.0, 0.1, "tc019 dof6 ground vn");
    check_near(ks.vel_ned_mps[1], 10.0, 0.1, "tc019 dof6 ground ve = wind");
  }
  // (b) 하강 트림(γ = −10°) 고도 100 m → 평지 50 m 지면 충돌 이벤트 (RK4, RK45 공통)
  {
    Environment env;
    FlatTerrain flat(50.0);
    const EventFn ev = make_ground_event(m, flat);
    const double gamma = -10.0 * geo::kDegToRad;
    const double t_expected = 50.0 / (25.0 * std::sin(-gamma));
    for (auto& integ : both_integrators()) {
      std::vector<double> x(Dof6Model::kStateSize), u(Dof6Model::kInputSize);
      const auto tr = m.make_trim_state(37.5, 127.0, 100.0, 25.0, 0.0, gamma, env, x, u);
      check(tr.ok, "tc019 descent trim ok");
      const RunResult rr = run(*integ, m, x, u, env, 30.0, 0.02, &ev);
      check(rr.event, "tc019 dof6 ground event fired");
      // DEC-133 ISA ρ(h): 100 m → 50 m 개루프 하강 중 대기밀도 증가(+0.48%)로 양력이 소폭 늘어 충돌 시각이 ~0.054 s 지연된다
      check_near(rr.t, t_expected, 0.1, "tc019 dof6 impact time");
      check(x[Dof6Model::kAlt] - 50.0 <= 0.0 && x[Dof6Model::kAlt] - 50.0 > -1e-3, "tc019 dof6 stopped at ground");
    }
  }
}

// TC-DYN-020: Aerosonde 6-DoF RK45 대 RK4 적분 오차 비교 (로드맵 P3 완료 기준, DEC-005, DEC-126)
void tc020() {
  Dof6Model m;
  const Environment env;
  std::vector<double> x0(Dof6Model::kStateSize), u0(Dof6Model::kInputSize);
  m.make_trim_state(37.5, 127.0, 500.0, 25.0, 0.0, 0.0, env, x0, u0);

  // 기동 입력: 에일러론 +4°·엘리베이터 −2° 복합 기동 4초
  auto u_man = u0;
  u_man[Dof6Model::kAileronCmd] += 4.0 * geo::kDegToRad;
  u_man[Dof6Model::kElevatorCmd] -= 2.0 * geo::kDegToRad;

  const double T = 4.0, dt = 0.02;  // 50 Hz 프레임

  // 기준 해: 초정밀 RK45 (rtol=atol=1e-11)
  auto x_ref = x0;
  Rk45Integrator ref_integ(Rk45Integrator::Config{.rtol = 1e-11, .atol = 1e-11});
  run(ref_integ, m, x_ref, u_man, env, T, dt);

  // 1) RK45 (rtol=atol=1e-6, 기본 프레임 가변 스텝)
  auto x_rk45 = x0;
  Rk45Integrator rk45(Rk45Integrator::Config{.rtol = 1e-6, .atol = 1e-6});
  const RunResult r45 = run(rk45, m, x_rk45, u_man, env, T, dt);

  // 2) RK4 고정 스텝 (dt = 0.02 s, 프레임당 1스텝)
  auto x_rk4 = x0;
  Rk4Integrator rk4;
  const RunResult r4 = run(rk4, m, x_rk4, u_man, env, T, dt);

  // 3) RK4 세분 스텝 (max_step_s = 0.005 s, 4배 세분 → 오차 ~16배 감소 기대)
  auto x_rk4_fine = x0;
  Rk4Integrator rk4_fine(Rk4Integrator::Config{.max_step_s = 0.005});
  run(rk4_fine, m, x_rk4_fine, u_man, env, T, dt);

  auto pos_err_m = [&](const std::vector<double>& x) {
    double n1, e1, n2, e2;
    local_ne(x[Dof6Model::kLat], x[Dof6Model::kLon], x[Dof6Model::kAlt], n1, e1);
    local_ne(x_ref[Dof6Model::kLat], x_ref[Dof6Model::kLon], x_ref[Dof6Model::kAlt], n2, e2);
    return std::sqrt((n1 - n2) * (n1 - n2) + (e1 - e2) * (e1 - e2) +
                     (x[Dof6Model::kAlt] - x_ref[Dof6Model::kAlt]) * (x[Dof6Model::kAlt] - x_ref[Dof6Model::kAlt]));
  };
  auto rate_err = [&](const std::vector<double>& x) {
    return std::sqrt((x[Dof6Model::kP] - x_ref[Dof6Model::kP]) * (x[Dof6Model::kP] - x_ref[Dof6Model::kP]) +
                     (x[Dof6Model::kQ] - x_ref[Dof6Model::kQ]) * (x[Dof6Model::kQ] - x_ref[Dof6Model::kQ]) +
                     (x[Dof6Model::kR] - x_ref[Dof6Model::kR]) * (x[Dof6Model::kR] - x_ref[Dof6Model::kR]));
  };

  const double e45_pos = pos_err_m(x_rk45), e45_rate = rate_err(x_rk45);
  const double e4_pos = pos_err_m(x_rk4), e4_rate = rate_err(x_rk4);
  const double e4f_pos = pos_err_m(x_rk4_fine), e4f_rate = rate_err(x_rk4_fine);
  std::printf("dof6 4s maneuver: rk45(1e-6) pos=%.3e m rate=%.3e sub=%d | rk4(20ms) pos=%.3e m rate=%.3e sub=%d | "
              "rk4(5ms) pos=%.3e m rate=%.3e\n",
              e45_pos, e45_rate, r45.substeps, e4_pos, e4_rate, r4.substeps, e4f_pos, e4f_rate);

  check(r45.max_error <= 1.0, "tc020 rk45 error within tolerance");
  check(e45_pos < 1e-3 && e45_rate < 1e-4, "tc020 rk45 accurate vs ref");
  check(e4_pos < 0.05 && e4_rate < 1e-2, "tc020 rk4 50Hz accurate vs ref");
  check(e4f_pos * 10.0 < e4_pos || e4f_pos < 1e-8, "tc020 rk4 refinement reduces error (~4th order)");
}

// TC-DYN-021: ISA 대기밀도 ρ(h) 정합(h=0, h=3000 m 트림·안정성) 및 관성 가속도 acc_ned_mps2 검증 (IMP-DYN-012, IMP-DYN-013, DEC-133, DEC-134)
void tc021() {
  Dof6Model m;
  const Environment env;

  // 1) ISA 밀도비 σ(h) 및 고도별 대기밀도 ρ(h) 검증
  check_near(Dof6Model::isa_density_ratio(0.0), 1.0, 1e-15, "tc021 sigma(0) == 1");
  check_near(Dof6Model::isa_density_ratio(-50.0), 1.0, 1e-15, "tc021 sigma(<0) clamped to 1");
  check_near(Dof6Model::air_density(env, 0.0), env.air_density_kgpm3, 1e-15, "tc021 rho(0) == env.rho0");
  const double expected_sigma_3000 = std::pow(1.0 - 2.25577e-5 * 3000.0, 4.25588);
  check_near(Dof6Model::isa_density_ratio(3000.0), expected_sigma_3000, 1e-12, "tc021 sigma(3000)");
  check_near(Dof6Model::air_density(env, 3000.0), env.air_density_kgpm3 * expected_sigma_3000, 1e-12,
             "tc021 rho(3000)");
  check_near(Dof6Model::isa_density_ratio(15000.0), Dof6Model::isa_density_ratio(11000.0), 1e-15,
             "tc021 sigma clamped at 11000m");

  // 2) 해면(0 m) 대 고도 3000 m 트림 비교: 저밀도 고도에서는 더 큰 받음각·스로틀 필요
  const auto tr0 = m.compute_trim(25.0, 0.0, env, 0.0);
  const auto tr3k = m.compute_trim(25.0, 0.0, env, 3000.0);
  check(tr0.ok && tr0.residual < 1e-9, "tc021 trim 0m converged");
  check(tr3k.ok && tr3k.residual < 1e-9, "tc021 trim 3000m converged");
  check(tr3k.alpha > tr0.alpha + 0.01, "tc021 higher alpha at 3000m");
  check(tr3k.elevator < tr0.elevator - 0.05, "tc021 more negative elevator at 3000m");
  check(tr3k.throttle > tr0.throttle + 0.005, "tc021 higher throttle at 3000m");

  // 3) 고도 3000 m 수평 트림 상태 초기화 및 10 s 비행 안정성 + acc_ned ≈ 0 검증
  std::vector<double> x(Dof6Model::kStateSize), u(Dof6Model::kInputSize);
  const auto tr_mk = m.make_trim_state(37.5, 127.0, 3000.0, 25.0, 0.0, 0.0, env, x, u);
  check(tr_mk.ok && tr_mk.residual < 1e-9, "tc021 make_trim_state 3000m ok");

  KinematicSample ks0;
  m.to_kinematic(x, env, ks0);
  const double a0_norm =
      std::sqrt(ks0.acc_ned_mps2[0] * ks0.acc_ned_mps2[0] + ks0.acc_ned_mps2[1] * ks0.acc_ned_mps2[1] +
                ks0.acc_ned_mps2[2] * ks0.acc_ned_mps2[2]);
  check(a0_norm < 1e-6, "tc021 level trim acc_ned ~ 0");

  Rk45Integrator rk45(Rk45Integrator::Config{.rtol = 1e-8, .atol = 1e-8});
  run(rk45, m, x, u, env, 10.0, 0.02);
  const double va_end = std::sqrt(x[Dof6Model::kU] * x[Dof6Model::kU] + x[Dof6Model::kV] * x[Dof6Model::kV] +
                                  x[Dof6Model::kW] * x[Dof6Model::kW]);
  check_near(x[Dof6Model::kAlt], 3000.0, 0.05, "tc021 3000m trim altitude held 10s");
  check_near(va_end, 25.0, 0.05, "tc021 3000m trim airspeed held 10s");
  KinematicSample ks_trim_end;
  m.to_kinematic(x, env, ks_trim_end);
  const double a_trim_end =
      std::sqrt(ks_trim_end.acc_ned_mps2[0] * ks_trim_end.acc_ned_mps2[0] +
                ks_trim_end.acc_ned_mps2[1] * ks_trim_end.acc_ned_mps2[1] +
                ks_trim_end.acc_ned_mps2[2] * ks_trim_end.acc_ned_mps2[2]);
  check(a_trim_end < 1e-2, "tc021 3000m trim acc_ned stays ~ 0");

  // 4) 기동 중 acc_ned_mps2가 실제 dv_ned/dt와 일치하고 물리 부호가 정합함을 검증
  auto u_man = u;
  u_man[Dof6Model::kElevatorCmd] -= 5.0 * geo::kDegToRad;  // 기수 올림 → 상향 가속 (acc_d < 0)
  u_man[Dof6Model::kThrottleCmd] = std::min(1.0, u[Dof6Model::kThrottleCmd] + 0.15);
  run(rk45, m, x, u_man, env, 0.3, 0.02);

  KinematicSample ks_a, ks_b;
  m.to_kinematic(x, env, ks_a);
  constexpr double eps_dt = 1e-4;
  auto x_next = x;
  rk45.step(m, 0.0, eps_dt, x_next, u_man, env);
  m.to_kinematic(x_next, env, ks_b);
  for (int axis = 0; axis < 3; ++axis) {
    const double fd_acc = (ks_b.vel_ned_mps[axis] - ks_a.vel_ned_mps[axis]) / eps_dt;
    check_near(ks_a.acc_ned_mps2[axis], fd_acc, 5e-3, "tc021 dof6 acc_ned matches dv/dt");
  }
  check(ks_a.acc_ned_mps2[2] < -0.5, "tc021 pull-up produces upward NED acceleration (a_d < 0)");
  check(ks_a.acc_ned_mps2[0] > 0.2, "tc021 throttle step produces forward NED acceleration (a_n > 0)");

  // 5) 2-DoF / 3-DoF acc_ned_mps2 정합 검증 (직진 0, 선회·가속 시 dv/dt 일치)
  {
    Dof2Model m2;
    std::vector<double> x2 = {37.5 * geo::kDegToRad, 127.0 * geo::kDegToRad, 200.0, 25.0, 0.0, 0.0, 0.0};
    KinematicSample s2;
    m2.to_kinematic(x2, env, s2);
    check_near(s2.acc_ned_mps2[0], 0.0, 1e-12, "tc021 dof2 straight an == 0");
    check_near(s2.acc_ned_mps2[1], 0.0, 1e-12, "tc021 dof2 straight ae == 0");
    check_near(s2.acc_ned_mps2[2], 0.0, 1e-12, "tc021 dof2 straight ad == 0");
    x2[Dof2Model::kHeadingRate] = 0.2;  // 북진 우선회 → 동향 구심가속도 +5 m/s^2
    m2.to_kinematic(x2, env, s2);
    check_near(s2.acc_ned_mps2[1], 5.0, 1e-12, "tc021 dof2 turn centripetal ae == V*rate");
    std::vector<double> u2 = {30.0, 0.2, 2.0};
    double a2[3]{};
    m2.compute_acc_ned(x2, u2, env, a2);
    check_near(a2[0], (30.0 - 25.0) / m2.params().tau_speed_s, 1e-12, "tc021 dof2 accel an");
    check_near(a2[1], 5.0, 1e-12, "tc021 dof2 accel ae");
    check_near(a2[2], -(2.0 - 0.0) / m2.params().tau_climb_s, 1e-12, "tc021 dof2 accel ad");
  }
  {
    Dof3Model m3;
    std::vector<double> x3 = {37.5 * geo::kDegToRad, 127.0 * geo::kDegToRad, 200.0, 25.0, 0.0, 0.0, 0.0};
    KinematicSample s3;
    m3.to_kinematic(x3, env, s3);
    check_near(s3.acc_ned_mps2[0], 0.0, 1e-12, "tc021 dof3 level an == 0");
    check_near(s3.acc_ned_mps2[1], 0.0, 1e-12, "tc021 dof3 level ae == 0");
    check_near(s3.acc_ned_mps2[2], 0.0, 1e-12, "tc021 dof3 level ad == 0");
    const double bank = 30.0 * geo::kDegToRad;
    x3[Dof3Model::kBank] = bank;
    m3.to_kinematic(x3, env, s3);
    check_near(s3.acc_ned_mps2[1], env.gravity_mps2 * std::tan(bank), 1e-9,
               "tc021 dof3 banked turn ae == g*tan(phi)");
  }
}

// ---------------------------------------------------------------- TC-DYN-022 5-DoF F-16 (IMP-DYN-014, OPN-098)
void tc022() {
  Dof5F16Model m;
  Environment env;

  // 1) 대류권 + 성층권 ISA 확인
  const auto isa0 = Dof5F16Model::isa_atmosphere(0.0);
  const auto isa15 = Dof5F16Model::isa_atmosphere(15000.0);
  check_near(isa0.rho_kgpm3, 1.225, 1e-4, "tc022 isa sea level rho");
  check_near(isa15.temp_k, 216.65, 1e-6, "tc022 isa stratosphere temp");
  check(isa15.rho_kgpm3 > 0.15 && isa15.rho_kgpm3 < 0.25, "tc022 isa 15km rho range");

  // 2) 트림 수렴 및 5 s 평형 유지
  std::vector<double> x(m.state_size(), 0.0), u(m.input_size(), 0.0);
  const auto tr = m.make_trim_state(37.5, 127.0, 5000.0, 220.0, 0.0, 0.0, 0.0, x, u);
  check(tr.ok && tr.residual < 1e-3, "tc022 trim converged");
  check(tr.throttle > 0.0 && tr.throttle <= 1.5, "tc022 trim throttle valid");

  Rk4Integrator rk4(Rk4Integrator::Config{0.005});
  for (int i = 0; i < 250; ++i) rk4.step(m, i * 0.02, 0.02, x, u, env);
  check_near(x[Dof5F16Model::kAlt], 5000.0, 1.0, "tc022 trim 5s alt");
  check_near(x[Dof5F16Model::kSpeed], 220.0, 0.2, "tc022 trim 5s speed");
  double chi_tr = 0.0, gam_tr = 0.0, mu_tr = 0.0;
  Dof5F16Model::wind_euler(x, chi_tr, gam_tr, mu_tr);
  check_near(gam_tr, 0.0, 1e-3, "tc022 trim 5s gamma");
  check_near(Dof5F16Model::quat_norm(x), 1.0, 1e-6, "tc022 trim 5s quat unit norm");

  // 3) 2차 받음각 임계감쇠(wn=4.0, zeta=1.0) 스텝 응답: 무오버슈트·수렴
  std::vector<double> x_aoa(m.state_size(), 0.0), u_aoa(m.input_size(), 0.0);
  m.make_trim_state(37.5, 127.0, 5000.0, 200.0, 0.0, 0.0, 0.0, x_aoa, u_aoa);
  const double target_alpha = 10.0 * geo::kDegToRad;
  u_aoa[Dof5F16Model::kAlphaCmd] = target_alpha;
  double max_alpha = x_aoa[Dof5F16Model::kAlpha];
  for (int i = 0; i < 150; ++i) {
    rk4.step(m, i * 0.02, 0.02, x_aoa, u_aoa, env);
    max_alpha = std::max(max_alpha, x_aoa[Dof5F16Model::kAlpha]);
  }
  check(max_alpha <= target_alpha + 2e-3, "tc022 critically damped alpha no overshoot");
  check_near(x_aoa[Dof5F16Model::kAlpha], target_alpha, 2e-3, "tc022 alpha converges to cmd");

  // 4) AttitudeCmd 매핑(OPN-098 A안) 및 AOA/스로틀 클램프 + 9g 리미터
  swarm::v1::ControlOutput cmd;
  cmd.mutable_attitude()->set_pitch_rad(1.0);   // > +20 deg -> 클램프
  cmd.mutable_attitude()->set_roll_rad(1.0);    // mu_cmd
  cmd.mutable_attitude()->set_throttle(2.5);    // > 1.5 -> 클램프
  std::vector<double> u_mapped(m.input_size(), 0.0);
  check(m.map_control(cmd, u_mapped), "tc022 map_control AttitudeCmd accepted");
  check_near(u_mapped[Dof5F16Model::kAlphaCmd], m.params().alpha_max_rad, 1e-12, "tc022 alpha_cmd clamped +20deg");
  check_near(u_mapped[Dof5F16Model::kBankCmd], 1.0, 1e-12, "tc022 bank_cmd mapped");
  check_near(u_mapped[Dof5F16Model::kThrottleCmd], 1.5, 1e-12, "tc022 throttle clamped 1.5");
  swarm::v1::ControlOutput bad_cmd;
  bad_cmd.mutable_kinematic()->set_speed_mps(200.0);
  check(!m.map_control(bad_cmd, u_mapped), "tc022 KinematicCmd rejected");

  // 고속 풀업 시 수직 하중배수 9g 포화 확인 (|a_z| <= (9g - g))
  std::vector<double> x_9g(m.state_size(), 0.0), u_9g(m.input_size(), 0.0);
  m.make_trim_state(37.5, 127.0, 1000.0, 450.0, 0.0, 0.0, 0.0, x_9g, u_9g);
  x_9g[Dof5F16Model::kAlpha] = m.params().alpha_max_rad;
  double acc_9g[3]{};
  m.compute_acc_ned(x_9g, u_9g, env, acc_9g);
  const double max_a_up = (m.params().nz_max - 1.0) * env.gravity_mps2;
  check(-acc_9g[2] <= max_a_up + 1e-6, "tc022 9g normal force limiter active");

  // 5) RK45 vs RK4 정합 및 acc_ned_mps2 비영·유한차분 일치 (DEC-134)
  std::vector<double> x_rk4(m.state_size(), 0.0), u_man(m.input_size(), 0.0);
  m.make_trim_state(37.5, 127.0, 4000.0, 230.0, 0.2, 0.0, 0.0, x_rk4, u_man);
  u_man[Dof5F16Model::kAlphaCmd] = 8.0 * geo::kDegToRad;
  u_man[Dof5F16Model::kBankCmd] = 45.0 * geo::kDegToRad;
  u_man[Dof5F16Model::kThrottleCmd] = 1.2;
  std::vector<double> x_rk45 = x_rk4;

  Rk45Integrator rk45(Rk45Integrator::Config{1e-7, 1e-8});
  for (int i = 0; i < 50; ++i) {
    rk4.step(m, i * 0.02, 0.02, x_rk4, u_man, env);
    rk45.step(m, i * 0.02, 0.02, x_rk45, u_man, env);
  }
  check_near(x_rk4[Dof5F16Model::kAlt], x_rk45[Dof5F16Model::kAlt], 0.05, "tc022 rk4 vs rk45 alt");
  check_near(x_rk4[Dof5F16Model::kSpeed], x_rk45[Dof5F16Model::kSpeed], 0.02, "tc022 rk4 vs rk45 speed");
  double chi4 = 0.0, gam4 = 0.0, mu4 = 0.0;
  double chi45 = 0.0, gam45 = 0.0, mu45 = 0.0;
  Dof5F16Model::wind_euler(x_rk4, chi4, gam4, mu4);
  Dof5F16Model::wind_euler(x_rk45, chi45, gam45, mu45);
  check_near(chi4, chi45, 1e-4, "tc022 rk4 vs rk45 chi");
  check_near(Dof5F16Model::quat_norm(x_rk45), 1.0, 1e-6, "tc022 rk45 quat unit norm");

  double acc[3]{};
  m.compute_acc_ned(x_rk4, u_man, env, acc);
  const double acc_norm = std::sqrt(acc[0] * acc[0] + acc[1] * acc[1] + acc[2] * acc[2]);
  check(acc_norm > 5.0, "tc022 maneuvering acc_ned non-zero");

  KinematicSample ks0, ks1;
  m.to_kinematic(x_rk4, env, ks0);
  std::vector<double> x_eps = x_rk4;
  const double eps = 1e-4;
  rk4.step(m, 0.0, eps, x_eps, u_man, env);
  m.to_kinematic(x_eps, env, ks1);
  for (int a = 0; a < 3; ++a) {
    const double fd = (ks1.vel_ned_mps[a] - ks0.vel_ned_mps[a]) / eps;
    check_near(acc[a], fd, 0.05, "tc022 acc_ned matches dv/dt");
  }

  // 6) 수직 상승(T < W) 저속 실속: 25 m/s 고착 없이 감속 및 자연 기수 하강(Nose-over) 확인
  std::vector<double> x_stall(m.state_size(), 0.0), u_stall(m.input_size(), 0.0);
  m.make_trim_state(37.5, 127.0, 4000.0, 110.0, 0.0, 82.0 * geo::kDegToRad, 0.0, x_stall, u_stall);
  x_stall[Dof5F16Model::kPower] = 0.0;
  u_stall[Dof5F16Model::kAlphaCmd] = 15.0 * geo::kDegToRad;
  u_stall[Dof5F16Model::kBankCmd] = 0.0;
  u_stall[Dof5F16Model::kThrottleCmd] = 0.0;  // Idle (T < W)
  double min_va_stall = x_stall[Dof5F16Model::kSpeed];
  for (int i = 0; i < 600; ++i) {  // 12 s
    rk4.step(m, i * 0.02, 0.02, x_stall, u_stall, env);
    min_va_stall = std::min(min_va_stall, x_stall[Dof5F16Model::kSpeed]);
  }
  check(min_va_stall < 70.0, "tc022 vertical climb decelerates into low-speed stall regime");
  double chi_st = 0.0, gam_st = 0.0, mu_st = 0.0;
  Dof5F16Model::wind_euler(x_stall, chi_st, gam_st, mu_st);
  check(gam_st < 0.0, "tc022 vertical climb naturally noses over (gamma < 0, no +87deg lock)");
  check(x_stall[Dof5F16Model::kSpeed] > 26.0, "tc022 nose-over recovery accelerates out of stall (not stuck at 25 m/s)");

  // 7) 수직 360° 루프(Vertical Loop, gamma > +90° 배면 비행 통과): 짐벌락·NaN 0, ||q|| = 1 ± 1e-6 검증
  std::vector<double> x_loop(m.state_size(), 0.0), u_loop(m.input_size(), 0.0);
  m.make_trim_state(37.5, 127.0, 4000.0, 320.0, 0.0, 0.0, 0.0, x_loop, u_loop);
  u_loop[Dof5F16Model::kAlphaCmd] = 12.0 * geo::kDegToRad;
  u_loop[Dof5F16Model::kThrottleCmd] = 1.5;
  double max_q_err = 0.0;
  double max_climb_sin = 0.0;
  double min_vn_loop = 1e9;
  bool any_nan = false;
  for (int i = 0; i < 450; ++i) {  // 9 s
    double chi_l = 0.0, gam_l = 0.0, mu_l = 0.0;
    Dof5F16Model::wind_euler(x_loop, chi_l, gam_l, mu_l);
    u_loop[Dof5F16Model::kBankCmd] = mu_l;  // 순수 수직 루프(무롤)
    rk4.step(m, i * 0.02, 0.02, x_loop, u_loop, env);
    for (double v : x_loop) {
      if (!std::isfinite(v)) any_nan = true;
    }
    max_q_err = std::max(max_q_err, std::abs(Dof5F16Model::quat_norm(x_loop) - 1.0));
    KinematicSample ks_l;
    m.to_kinematic(x_loop, env, ks_l);
    const double spd_l = std::max(1.0, x_loop[Dof5F16Model::kSpeed]);
    max_climb_sin = std::max(max_climb_sin, -ks_l.vel_ned_mps[2] / spd_l);
    min_vn_loop = std::min(min_vn_loop, ks_l.vel_ned_mps[0]);
  }
  check(!any_nan, "tc022 vertical 360 loop zero NaN");
  check(max_q_err < 1e-6, "tc022 vertical 360 loop unit quaternion norm preserved");
  check(max_climb_sin > 0.99, "tc022 vertical 360 loop passes through +90deg vertical");
  check(min_vn_loop < -100.0, "tc022 vertical 360 loop passes inverted over top (v_N < -100 m/s)");
}

// TC-DYN-023: 다기종 5-DoF 프리셋(f16/fa18/f15/red_degraded) 트림·수직 360° 루프·기종별 특성 차이 검증 (IMP-DYN-015)
void tc023() {
  const Environment env;
  Rk4Integrator rk4(Rk4Integrator::Config{0.005});

  // 1) 팩토리·알 수 없는 기체 거부 확인
  bool threw_unknown = false;
  try {
    (void)Dof5F16Params::from_airframe("unknown_jet");
  } catch (const std::invalid_argument&) {
    threw_unknown = true;
  }
  check(threw_unknown, "tc023 unknown airframe throws");
  check(Dof5F16Params::is_known_airframe("f16") && Dof5F16Params::is_known_airframe("fa18") &&
            Dof5F16Params::is_known_airframe("f15") && Dof5F16Params::is_known_airframe("red_degraded") &&
            !Dof5F16Params::is_known_airframe("unknown_jet"),
        "tc023 is_known_airframe");

  // 2) 4종 프리셋 트림 수렴 + 3 s 평형 유지 + 수직 360° 루프(NaN=0, ||q||=1)
  const char* kPresets[] = {"f16", "fa18", "f15", "red_degraded"};
  for (const char* af : kPresets) {
    auto dm = make_dof5_model(af);
    check(dm != nullptr, "tc023 make_dof5_model non-null");
    const auto& m = dynamic_cast<const Dof5F16Model&>(*dm);

    std::vector<double> x(m.state_size(), 0.0), u(m.input_size(), 0.0);
    const auto tr = m.make_trim_state(37.5, 127.0, 5000.0, 230.0, 0.0, 0.0, 0.0, x, u);
    check(tr.ok && tr.residual < 1e-3, "tc023 preset trim converged");
    for (int i = 0; i < 150; ++i) rk4.step(m, i * 0.02, 0.02, x, u, env);
    check_near(x[Dof5F16Model::kAlt], 5000.0, 1.5, "tc023 preset 3s trim alt");
    check_near(x[Dof5F16Model::kSpeed], 230.0, 0.5, "tc023 preset 3s trim speed");
    check_near(Dof5F16Model::quat_norm(x), 1.0, 1e-6, "tc023 preset 3s trim quat norm");

    // 수직 360° 루프
    std::vector<double> xl(m.state_size(), 0.0), ul(m.input_size(), 0.0);
    m.make_trim_state(37.5, 127.0, 3000.0, 360.0, 0.0, 0.0, 0.0, xl, ul);
    ul[Dof5F16Model::kAlphaCmd] = 14.0 * geo::kDegToRad;
    ul[Dof5F16Model::kThrottleCmd] = 1.5;
    double max_q_err = 0.0, max_climb_sin = 0.0, min_vn = 1e9;
    bool any_nan = false;
    for (int i = 0; i < 600; ++i) {  // 12 s
      double chi_l = 0.0, gam_l = 0.0, mu_l = 0.0;
      Dof5F16Model::wind_euler(xl, chi_l, gam_l, mu_l);
      ul[Dof5F16Model::kBankCmd] = mu_l;
      rk4.step(m, i * 0.02, 0.02, xl, ul, env);
      for (double v : xl) {
        if (!std::isfinite(v)) any_nan = true;
      }
      max_q_err = std::max(max_q_err, std::abs(Dof5F16Model::quat_norm(xl) - 1.0));
      KinematicSample ks_l;
      m.to_kinematic(xl, env, ks_l);
      const double spd_l = std::max(1.0, xl[Dof5F16Model::kSpeed]);
      max_climb_sin = std::max(max_climb_sin, -ks_l.vel_ned_mps[2] / spd_l);
      min_vn = std::min(min_vn, ks_l.vel_ned_mps[0]);
    }
    check(!any_nan, "tc023 preset vertical loop zero NaN");
    check(max_q_err < 1e-6, "tc023 preset vertical loop quat norm");
    check(max_climb_sin > 0.99, "tc023 preset vertical loop +90deg");
    check(min_vn < -80.0, "tc023 preset vertical loop inverted top");
  }

  // 3) 기종별 특성 차이 검증
  const Dof5F16Model m_f16(Dof5F16Params::jang_2012());
  const Dof5F16Model m_f18(Dof5F16Params::fa18_radius());
  const Dof5F16Model m_f15(Dof5F16Params::f15_energy());
  const Dof5F16Model m_red(Dof5F16Params::red_degraded());

  // 3a) F/A-18: 고AOA(> 25°, 최대 35°) 도달 및 7.5g 수직하중 제한
  check(m_f18.params().alpha_max_rad > 30.0 * geo::kDegToRad, "tc023 fa18 alpha_max > 30deg");
  {
    std::vector<double> x18(m_f18.state_size(), 0.0), u18(m_f18.input_size(), 0.0);
    m_f18.make_trim_state(37.5, 127.0, 3000.0, 180.0, 0.0, 0.0, 0.0, x18, u18);
    u18[Dof5F16Model::kAlphaCmd] = 32.0 * geo::kDegToRad;
    u18[Dof5F16Model::kThrottleCmd] = 1.5;
    for (int i = 0; i < 100; ++i) rk4.step(m_f18, i * 0.02, 0.02, x18, u18, env);
    check(x18[Dof5F16Model::kAlpha] > 25.0 * geo::kDegToRad, "tc023 fa18 reaches high AOA > 25deg");

    // 고속 풀업 시 7.5g 포화 확인
    std::vector<double> x18g(m_f18.state_size(), 0.0), u18g(m_f18.input_size(), 0.0);
    m_f18.make_trim_state(37.5, 127.0, 1000.0, 450.0, 0.0, 0.0, 0.0, x18g, u18g);
    x18g[Dof5F16Model::kAlpha] = m_f18.params().alpha_max_rad;
    double acc18[3]{};
    m_f18.compute_acc_ned(x18g, u18g, env, acc18);
    check(-acc18[2] <= (7.5 - 1.0) * env.gravity_mps2 + 1e-6, "tc023 fa18 7.5g limiter");
  }

  // 3b) F-15: 쌍발 고추력·저항력 기반 높은 비잉여출력 P_s (수직 상승 가속력 > F/A-18)
  {
    auto eval_ps = [&](const Dof5F16Model& m) {
      std::vector<double> xp(m.state_size(), 0.0), up(m.input_size(), 0.0), dp(m.state_size(), 0.0);
      m.make_trim_state(37.5, 127.0, 3000.0, 260.0, 0.0, 30.0 * geo::kDegToRad, 0.0, xp, up);
      xp[Dof5F16Model::kPower] = 100.0;  // 최대 A/B
      up[Dof5F16Model::kThrottleCmd] = 1.5;
      m.derivatives(0.0, xp, up, env, dp);
      return dp[Dof5F16Model::kSpeed];  // 동일 상승각 30°에서의 가속도
    };
    const double dva_f15 = eval_ps(m_f15);
    const double dva_f18 = eval_ps(m_f18);
    check(dva_f15 > 0.0 && dva_f15 > dva_f18 + 1.0, "tc023 f15 higher climb Ps than fa18");
  }

  // 3c) F-16(9g, 200°/s) vs red_degraded(6g, 50°/s): 선회율·하중 제한·롤율 제한 비교
  {
    std::vector<double> x16(m_f16.state_size(), 0.0), u16(m_f16.input_size(), 0.0);
    std::vector<double> xrd(m_red.state_size(), 0.0), urd(m_red.input_size(), 0.0);
    m_f16.make_trim_state(37.5, 127.0, 1500.0, 360.0, 0.0, 0.0, 0.0, x16, u16);
    m_red.make_trim_state(37.5, 127.0, 1500.0, 360.0, 0.0, 0.0, 0.0, xrd, urd);
    u16[Dof5F16Model::kAlphaCmd] = 18.0 * geo::kDegToRad;
    u16[Dof5F16Model::kBankCmd] = 80.0 * geo::kDegToRad;
    u16[Dof5F16Model::kThrottleCmd] = 1.5;
    urd = u16;
    double max_pw_f16 = 0.0, max_pw_red = 0.0;
    for (int i = 0; i < 150; ++i) {  // 3 s
      rk4.step(m_f16, i * 0.02, 0.02, x16, u16, env);
      rk4.step(m_red, i * 0.02, 0.02, xrd, urd, env);
      max_pw_f16 = std::max(max_pw_f16, std::abs(x16[Dof5F16Model::kRollRate]));
      max_pw_red = std::max(max_pw_red, std::abs(xrd[Dof5F16Model::kRollRate]));
    }
    double chi16 = 0.0, g16 = 0.0, mu16 = 0.0;
    double chird = 0.0, grd = 0.0, murd = 0.0;
    Dof5F16Model::wind_euler(x16, chi16, g16, mu16);
    Dof5F16Model::wind_euler(xrd, chird, grd, murd);
    check(chi16 > chird + 0.15, "tc023 f16 9g turns faster than red_degraded 6g");
    check(max_pw_red <= 50.0 * geo::kDegToRad + 1e-3, "tc023 red_degraded roll rate <= 50 deg/s");
    check(max_pw_f16 > max_pw_red + 0.5, "tc023 f16 rolls much faster than red_degraded");

    // red_degraded 6g 포화 확인
    std::vector<double> xrdg(m_red.state_size(), 0.0), urdg(m_red.input_size(), 0.0);
    m_red.make_trim_state(37.5, 127.0, 1000.0, 450.0, 0.0, 0.0, 0.0, xrdg, urdg);
    xrdg[Dof5F16Model::kAlpha] = m_red.params().alpha_max_rad;
    double acc_rd[3]{};
    m_red.compute_acc_ned(xrdg, urdg, env, acc_rd);
    check(-acc_rd[2] <= (6.0 - 1.0) * env.gravity_mps2 + 1e-6, "tc023 red_degraded 6g limiter");
  }
}

// TC-DYN-024 (IMP-DYN-016, DEC-146): 6-DoF 전투기 3기종(f16, fa18, f15) 수평 순항 트림 10초 유지, ||q||=1, NaN=0
void tc024() {
  const Environment env;
  Rk4Integrator rk4(Rk4Integrator::Config{0.005});
  const char* kJets[] = {"f16", "fa18", "f15"};

  for (const char* af : kJets) {
    auto dm = make_dof6_fighter_model(af);
    check(dm != nullptr, "tc024 make_dof6_fighter_model non-null");
    const auto& m = dynamic_cast<const Dof6FighterModel&>(*dm);

    std::vector<double> x(m.state_size(), 0.0), u(m.input_size(), 0.0);
    const auto tr = m.make_trim_state(37.5, 127.0, 3000.0, 220.0, 0.0, 0.0, x, u);
    check(tr.ok && tr.residual < 1e-2, "tc024 trim converged");

    bool any_nan = false;
    double max_q_err = 0.0;
    for (int i = 0; i < 500; ++i) {  // 10.0 s (FLCS+GNC 유지, F-16 RSS 안정화 포함)
      rk4.step(m, i * 0.02, 0.02, x, u, env);
      Dof6FighterModel::normalize_state_quat(x);
      for (double v : x) {
        if (!std::isfinite(v)) any_nan = true;
      }
      max_q_err = std::max(max_q_err, std::abs(Dof6FighterModel::quat_norm(x) - 1.0));
    }
    double va = 0.0, alpha = 0.0, beta = 0.0;
    Dof6FighterModel::aero_angles(x, va, alpha, beta);
    std::fprintf(stderr, "  [TC-DYN-024 %s] trim_res=%.2e alt=%.2fm va=%.2fm/s alpha=%.2fdeg beta=%.3fdeg q_err=%.2e\n",
                 af, tr.residual, x[Dof6FighterModel::kAlt], va, alpha * geo::kRadToDeg, beta * geo::kRadToDeg,
                 max_q_err);
    check(!any_nan, "tc024 10s trim zero NaN");
    check(max_q_err < 1e-12, "tc024 10s trim unit quaternion");
    check_near(x[Dof6FighterModel::kAlt], 3000.0, 15.0, "tc024 10s trim altitude stable");
    check_near(va, 220.0, 5.0, "tc024 10s trim speed stable");
    check(std::abs(beta) < 2.0 * geo::kDegToRad, "tc024 10s trim zero sideslip");
  }
}

// TC-DYN-025 (IMP-DYN-017, DEC-146): HsaCommand 계단 응답, 9G급 선회·F/A-18 고AOA·F-15 고상승·AOA 리미터 검증
void tc025() {
  const Environment env;
  Rk4Integrator rk4(Rk4Integrator::Config{0.005});

  // 1) F-16 HsaCommand 고도(+500m)/속도(+40m/s)/방위(+60deg) 계단 응답
  {
    const Dof6FighterModel m(Dof6FighterParams::f16_dof6());
    std::vector<double> x(m.state_size(), 0.0), u(m.input_size(), 0.0);
    m.make_trim_state(37.5, 127.0, 3000.0, 220.0, 0.0, 0.0, x, u);
    const double tgt_hdg = 60.0 * geo::kDegToRad;
    for (int i = 0; i < 600; ++i) {  // 12 s
      const auto sc = m.gnc_hsa(x, tgt_hdg, 260.0, 3500.0, env);
      u[Dof6FighterModel::kIn0] = sc.da_cmd_rad;
      u[Dof6FighterModel::kIn1] = sc.de_cmd_rad;
      u[Dof6FighterModel::kIn2] = sc.dr_cmd_rad;
      u[Dof6FighterModel::kIn3] = sc.throttle;
      u[Dof6FighterModel::kMode] = Dof6FighterModel::kModeActuator;
      rk4.step(m, i * 0.02, 0.02, x, u, env);
      Dof6FighterModel::normalize_state_quat(x);
    }
    KinematicSample ks;
    m.to_kinematic(x, env, ks);
    const double chi = std::atan2(ks.vel_ned_mps[1], ks.vel_ned_mps[0]);
    const double va = std::sqrt(ks.vel_ned_mps[0] * ks.vel_ned_mps[0] + ks.vel_ned_mps[1] * ks.vel_ned_mps[1] +
                                ks.vel_ned_mps[2] * ks.vel_ned_mps[2]);
    std::fprintf(stderr, "  [TC-DYN-025 f16 HSA] alt=%.1fm va=%.1fm/s hdg=%.1fdeg\n", ks.alt_m, va,
                 chi * geo::kRadToDeg);
    check(ks.alt_m > 3350.0 && ks.alt_m < 3650.0, "tc025 f16 HSA altitude step");
    check(va > 240.0 && va < 280.0, "tc025 f16 HSA speed step");
    check(std::abs(chi - tgt_hdg) < 12.0 * geo::kDegToRad, "tc025 f16 HSA heading step");
  }

  // 2) F-16 고속 고-G 선회 + AOA 리미터(<= 28deg)
  {
    const Dof6FighterModel m(Dof6FighterParams::f16_dof6());
    std::vector<double> x(m.state_size(), 0.0), u(m.input_size(), 0.0);
    m.make_trim_state(37.5, 127.0, 2000.0, 320.0, 0.0, 0.0, x, u);
    double max_nz = 0.0, max_alpha_deg = 0.0;
    for (int i = 0; i < 150; ++i) {  // 3 s
      const auto sc = m.flcs_control(x, 8.5, 0.0, 1.5, env);
      u[0] = sc.da_cmd_rad;
      u[1] = sc.de_cmd_rad;
      u[2] = sc.dr_cmd_rad;
      u[3] = sc.throttle;
      u[4] = Dof6FighterModel::kModeActuator;
      rk4.step(m, i * 0.02, 0.02, x, u, env);
      Dof6FighterModel::normalize_state_quat(x);
      double acc[3]{};
      m.compute_acc_ned(x, u, env, acc);
      const double nz_est = std::sqrt(acc[0] * acc[0] + acc[1] * acc[1] + (acc[2] - env.gravity_mps2) * (acc[2] - env.gravity_mps2)) /
                            env.gravity_mps2;
      max_nz = std::max(max_nz, nz_est);
      double va = 0.0, a = 0.0, b = 0.0;
      Dof6FighterModel::aero_angles(x, va, a, b);
      max_alpha_deg = std::max(max_alpha_deg, a * geo::kRadToDeg);
    }
    std::fprintf(stderr, "  [TC-DYN-025 f16 pull] max_nz=%.2fg max_alpha=%.1fdeg\n", max_nz, max_alpha_deg);
    check(max_nz >= 6.0, "tc025 f16 achieves high-G maneuver (>= 6g)");
    check(max_alpha_deg <= 29.0, "tc025 f16 AOA limiter protects stall (< 29deg)");
  }

  // 3) F/A-18 고받음각(> 25deg, <= 43deg) 기동 & F-15 고상승(> F/A-18)
  {
    const Dof6FighterModel m18(Dof6FighterParams::fa18_dof6());
    std::vector<double> x18(m18.state_size(), 0.0), u18(m18.input_size(), 0.0);
    m18.make_trim_state(37.5, 127.0, 3000.0, 155.0, 0.0, 0.0, x18, u18);
    double max_a18 = 0.0;
    for (int i = 0; i < 150; ++i) {
      const auto sc = m18.flcs_control(x18, 7.0, 0.0, 1.5, env);
      u18 = {sc.da_cmd_rad, sc.de_cmd_rad, sc.dr_cmd_rad, sc.throttle, Dof6FighterModel::kModeActuator};
      rk4.step(m18, i * 0.02, 0.02, x18, u18, env);
      Dof6FighterModel::normalize_state_quat(x18);
      double va = 0.0, a = 0.0, b = 0.0;
      Dof6FighterModel::aero_angles(x18, va, a, b);
      max_a18 = std::max(max_a18, a * geo::kRadToDeg);
    }
    std::fprintf(stderr, "  [TC-DYN-025 fa18 high-AOA] max_alpha=%.1fdeg\n", max_a18);
    check(max_a18 > 25.0 && max_a18 < 45.0, "tc025 fa18 reaches high-AOA (25..45deg) safely");

    // F-15 vs F/A-18 최대 A/B 30° 상승 가속(비잉여출력 P_s) 비교
    const Dof6FighterModel m15(Dof6FighterParams::f15_dof6());
    auto climb_end_speed = [&](const Dof6FighterModel& mj) {
      std::vector<double> xj(mj.state_size(), 0.0), uj(mj.input_size(), 0.0);
      mj.make_trim_state(37.5, 127.0, 3000.0, 260.0, 0.0, 30.0 * geo::kDegToRad, xj, uj);
      xj[Dof6FighterModel::kPower] = 100.0;
      for (int i = 0; i < 250; ++i) {  // 5 s
        const auto sc = mj.flcs_control(xj, std::cos(30.0 * geo::kDegToRad), 0.0, 1.5, env);
        uj = {sc.da_cmd_rad, sc.de_cmd_rad, sc.dr_cmd_rad, 1.5, Dof6FighterModel::kModeActuator};
        rk4.step(mj, i * 0.02, 0.02, xj, uj, env);
        Dof6FighterModel::normalize_state_quat(xj);
      }
      double va = 0.0, a = 0.0, b = 0.0;
      Dof6FighterModel::aero_angles(xj, va, a, b);
      return va;
    };
    const double v15 = climb_end_speed(m15);
    const double v18 = climb_end_speed(m18);
    std::fprintf(stderr, "  [TC-DYN-025 30deg climb 5s Va] f15=%.1fm/s fa18=%.1fm/s\n", v15, v18);
    check(v15 > 260.0 && v15 > v18 + 5.0, "tc025 f15 outperforms fa18 in vertical energy climb");
  }
}

// TC-DYN-026 (IMP-DYN-016, IMP-DYN-017, DEC-146): 360° 수직 루프(짐벌락 없음, ||q|| 오차 < 1e-12) 및 팩토리/매핑 검증
void tc026() {
  const Environment env;
  Rk4Integrator rk4(Rk4Integrator::Config{0.005});

  // 1) DYNAMICS_KIND_DOF6_FIGHTER 팩토리 및 map_control 3모드 검증
  check(model_name(swarm::v1::DYNAMICS_KIND_DOF6_FIGHTER) == "dof6_fighter", "tc026 model_name");
  auto dm = make_model(swarm::v1::DYNAMICS_KIND_DOF6_FIGHTER);
  check(dm != nullptr && dm->state_size() == 17 && dm->dof() == 6, "tc026 factory creates 17-state 6-DoF fighter");

  std::vector<double> u_map(dm->input_size(), 0.0);
  swarm::v1::ControlOutput co_kin, co_att, co_act;
  co_kin.mutable_kinematic()->set_speed_mps(240.0);
  co_att.mutable_attitude()->set_throttle(1.0);
  co_act.mutable_actuator()->set_throttle(0.8);
  check(dm->map_control(co_kin, u_map) && u_map[Dof6FighterModel::kMode] == Dof6FighterModel::kModeKinematic,
        "tc026 map_control KinematicCmd");
  check(dm->map_control(co_att, u_map) && u_map[Dof6FighterModel::kMode] == Dof6FighterModel::kModeAttitude,
        "tc026 map_control AttitudeCmd");
  check(dm->map_control(co_act, u_map) && u_map[Dof6FighterModel::kMode] == Dof6FighterModel::kModeActuator,
        "tc026 map_control ActuatorCmd");

  // 2) F-16 360° 수직 루프 (짐벌락·NaN 0, ||q|| 오차 < 1e-12, +90° 수직 통과 + 배면 역방향 통과)
  const Dof6FighterModel m(Dof6FighterParams::f16_dof6());
  std::vector<double> x(m.state_size(), 0.0), u(m.input_size(), 0.0);
  m.make_trim_state(37.5, 127.0, 4000.0, 380.0, 0.0, 0.0, x, u);
  x[Dof6FighterModel::kPower] = 100.0;

  double max_q_err = 0.0;
  double max_climb_sin = 0.0;
  double min_vn = 1e9;
  bool any_nan = false;
  for (int i = 0; i < 600; ++i) {  // 12 s
    const auto sc = m.flcs_control(x, 6.8, 0.0, 1.5, env);
    u = {sc.da_cmd_rad, sc.de_cmd_rad, sc.dr_cmd_rad, sc.throttle, Dof6FighterModel::kModeActuator};
    rk4.step(m, i * 0.02, 0.02, x, u, env);
    Dof6FighterModel::normalize_state_quat(x);
    for (double v : x) {
      if (!std::isfinite(v)) any_nan = true;
    }
    max_q_err = std::max(max_q_err, std::abs(Dof6FighterModel::quat_norm(x) - 1.0));
    KinematicSample ks;
    m.to_kinematic(x, env, ks);
    const double spd = std::max(1.0, std::sqrt(ks.vel_ned_mps[0] * ks.vel_ned_mps[0] +
                                               ks.vel_ned_mps[1] * ks.vel_ned_mps[1] +
                                               ks.vel_ned_mps[2] * ks.vel_ned_mps[2]));
    max_climb_sin = std::max(max_climb_sin, -ks.vel_ned_mps[2] / spd);
    min_vn = std::min(min_vn, ks.vel_ned_mps[0]);
  }
  std::fprintf(stderr, "  [TC-DYN-026 360 loop] max_climb_sin=%.4f min_vn=%.1fm/s max_q_err=%.2e nan=%d\n",
               max_climb_sin, min_vn, max_q_err, any_nan ? 1 : 0);
  check(!any_nan, "tc026 360 vertical loop zero NaN");
  check(max_q_err < 1e-12, "tc026 360 vertical loop ||q|| error < 1e-12");
  check(max_climb_sin > 0.98, "tc026 360 vertical loop passes through +90deg vertical");
  check(min_vn < -50.0, "tc026 360 vertical loop passes inverted over top (v_N < -50 m/s)");
}

const Case kCases[] = {
    {"TC-DYN-001", tc001}, {"TC-DYN-002", tc002}, {"TC-DYN-003", tc003}, {"TC-DYN-004", tc004},
    {"TC-DYN-005", tc005}, {"TC-DYN-006", tc006}, {"TC-DYN-007", tc007}, {"TC-DYN-008", tc008},
    {"TC-DYN-009", tc009}, {"TC-DYN-010", tc010}, {"TC-DYN-011", tc011}, {"TC-DYN-012", tc012}, {"TC-DYN-013", tc013},
    {"TC-DYN-014", tc014}, {"TC-DYN-015", tc015}, {"TC-DYN-016", tc016}, {"TC-DYN-017", tc017},
    {"TC-DYN-018", tc018}, {"TC-DYN-019", tc019}, {"TC-DYN-020", tc020}, {"TC-DYN-021", tc021}, {"TC-DYN-022", tc022},
    {"TC-DYN-023", tc023}, {"TC-DYN-024", tc024}, {"TC-DYN-025", tc025}, {"TC-DYN-026", tc026},
};

}  // namespace

int main(int argc, char** argv) {
  int ran = 0;
  for (const auto& c : kCases) {
    if (argc > 1 && std::strcmp(argv[1], c.id) != 0) continue;
    c.fn();
    ++ran;
  }
  if (ran == 0) {
    std::fprintf(stderr, "unknown test id\n");
    return EXIT_FAILURE;
  }
  if (g_failures == 0) std::puts("swarm_dynamics_tests: ok");
  return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
}
