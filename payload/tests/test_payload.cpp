// TC-PAY-001~018: 임무장비·무장 계산기 시험. 인자로 TC ID를 받아 해당 시험만 실행한다
#include <algorithm>
#include <chrono>
#include <optional>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <functional>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

#include <google/protobuf/io/coded_stream.h>
#include <google/protobuf/io/zero_copy_stream_impl_lite.h>

#include "swarm/dyn/geo.hpp"
#include "swarm/dyn/terrain.hpp"
#include "swarm/payload/payload.hpp"

using namespace swarm::payload;
namespace v1 = swarm::v1;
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

const Geo kOrigin{37.5, 127.0, 1000.0};
constexpr double kDt = 0.02;
constexpr std::uint64_t kDtUs = 20000;

// ---- 시나리오 구성 도우미 ----

v1::PayloadSpec pay(const std::string& id, const std::string& type, std::uint32_t count = 0,
                    std::vector<std::pair<std::string, double>> ov = {}) {
  v1::PayloadSpec p;
  p.set_id(id);
  p.set_type(type);
  p.set_count(count);
  for (auto& [k, v] : ov) (*p.mutable_overrides()->mutable_fields())[k].set_number_value(v);
  return p;
}

v1::EntitySpec spec(const std::string& id, v1::EntityKind kind, std::vector<v1::PayloadSpec> pays = {}) {
  v1::EntitySpec e;
  e.set_id(id);
  e.set_kind(kind);
  for (auto& p : pays) *e.add_payloads() = p;
  return e;
}

struct Ent {
  std::string id;
  v1::EntityKind kind = v1::ENTITY_KIND_UAV;
  v1::Side side = v1::SIDE_BLUE;
  Geo pos;
  Vec3 vel;
  double yaw_deg = 0.0;
  bool alive = true;
  bool fault = false;
};

EntityInput to_input(const Ent& e) {
  EntityInput in;
  auto& s = in.state;
  s.set_id(e.id);
  s.set_kind(e.kind);
  s.set_side(e.side);
  s.set_alive(e.alive);
  auto* k = s.mutable_kinematics();
  k->mutable_position()->set_lat_deg(e.pos.lat_deg);
  k->mutable_position()->set_lon_deg(e.pos.lon_deg);
  k->mutable_position()->set_alt_m(e.pos.alt_m);
  k->mutable_velocity_ned_mps()->set_x(e.vel.x);
  k->mutable_velocity_ned_mps()->set_y(e.vel.y);
  k->mutable_velocity_ned_mps()->set_z(e.vel.z);
  double q[4];
  geo::euler_to_quat(e.yaw_deg * geo::kDegToRad, 0.0, 0.0, q);
  k->mutable_attitude()->set_w(q[0]);
  k->mutable_attitude()->set_x(q[1]);
  k->mutable_attitude()->set_y(q[2]);
  k->mutable_attitude()->set_z(q[3]);
  in.sensor_fault = e.fault;
  return in;
}

// az: 북에서 시계방향(도), 수평 거리 d, 고도 차 dz(위 +)
Geo at(const Geo& from, double az_deg, double d, double dz = 0.0) {
  const double a = az_deg * geo::kDegToRad;
  return offset(from, {d * std::cos(a), d * std::sin(a), -dz});
}

FrameInput frame_in(std::uint64_t frame, const std::vector<Ent>& ents) {
  FrameInput in;
  in.frame = frame;
  in.t_us = frame * kDtUs;
  in.dt_s = kDt;
  for (const auto& e : ents) in.entities.push_back(to_input(e));
  return in;
}

const OnboardOutput* find_ob(const FrameOutput& o, const std::string& id) {
  for (const auto& x : o.onboard)
    if (x.entity == id) return &x;
  return nullptr;
}

bool detected(const FrameOutput& o, const std::string& by, const std::string& target) {
  const auto* ob = find_ob(o, by);
  if (!ob) return false;
  return std::any_of(ob->detections.begin(), ob->detections.end(),
                     [&](const v1::Detection& d) { return d.target_id() == target; });
}

std::vector<const v1::StrikeActivity*> strikes(const FrameOutput& o, const std::string& id) {
  std::vector<const v1::StrikeActivity*> r;
  if (const auto* ob = find_ob(o, id))
    for (const auto& a : ob->strike_activity) r.push_back(&a);
  return r;
}

std::vector<const v1::TruthEvent*> events_of(const FrameOutput& o, std::string_view kind) {
  std::vector<const v1::TruthEvent*> r;
  for (const auto& e : o.events)
    if (event_kind(e) == kind) r.push_back(&e);
  return r;
}

Addressed<v1::StrikeCommand> strike_target(const std::string& shooter, const std::string& pid, const std::string& tgt) {
  Addressed<v1::StrikeCommand> c;
  c.entity = shooter;
  c.msg.set_payload_id(pid);
  c.msg.set_target_id(tgt);
  c.msg.mutable_header()->set_correlation_id("c-" + tgt);
  return c;
}

Addressed<v1::StrikeCommand> strike_point(const std::string& shooter, const std::string& pid, const Geo& g) {
  Addressed<v1::StrikeCommand> c;
  c.entity = shooter;
  c.msg.set_payload_id(pid);
  c.msg.mutable_aim_point()->set_lat_deg(g.lat_deg);
  c.msg.mutable_aim_point()->set_lon_deg(g.lon_deg);
  c.msg.mutable_aim_point()->set_alt_m(g.alt_m);
  return c;
}

// 표적을 등속으로 옮기며 무장이 끝날 때까지 돌린다. 끝난 프레임의 출력을 모은다
struct RunResult {
  bool launched = false;
  bool ended = false;
  v1::StrikeState end_state = v1::STRIKE_STATE_UNSPECIFIED;
  std::string end_reason;
  std::uint64_t end_frame = 0;
  std::vector<std::string> killed;
  std::vector<v1::TruthEvent> events;
  v1::EntityState last_weapon;
};

RunResult fly(PayloadSystem& ps, std::vector<Ent> ents, const Addressed<v1::StrikeCommand>& cmd,
              std::uint64_t max_frames) {
  RunResult rr;
  for (std::uint64_t f = 0; f < max_frames; ++f) {
    FrameInput in = frame_in(f, ents);
    if (f == 0) in.strike_cmds.push_back(cmd);
    const FrameOutput o = ps.step(in);
    for (const auto& e : o.events) rr.events.push_back(e);
    for (const auto& k : o.killed) rr.killed.push_back(k);
    if (!o.weapons.empty()) rr.last_weapon = o.weapons.back();
    for (const auto* a : strikes(o, cmd.entity)) {
      if (a->state() == v1::STRIKE_STATE_LAUNCHED) rr.launched = true;
      if (a->state() == v1::STRIKE_STATE_IMPACT || a->state() == v1::STRIKE_STATE_MISSED ||
          a->state() == v1::STRIKE_STATE_REJECTED) {
        rr.ended = true;
        rr.end_state = a->state();
        rr.end_reason = a->reason();
        rr.end_frame = f;
      }
    }
    if (rr.ended) return rr;
    for (auto& e : ents) {
      if (std::find(o.killed.begin(), o.killed.end(), e.id) != o.killed.end()) e.alive = false;
      e.pos = offset(e.pos, kDt * e.vel);
    }
  }
  return rr;
}

bool contains(const std::vector<std::string>& v, const std::string& s) {
  return std::find(v.begin(), v.end(), s) != v.end();
}

// 시야 시험용 카메라: 고각 0, hfov 60, vfov 40, 거리 3000
std::vector<v1::EntitySpec> cam_specs() {
  return {spec("uav-001", v1::ENTITY_KIND_UAV,
               {pay("cam0", "camera", 0, {{"default_el_deg", 0.0}, {"hfov_deg", 60.0}, {"vfov_deg", 40.0}})}),
          spec("tgt-a", v1::ENTITY_KIND_AIR_TARGET), spec("tgt-b", v1::ENTITY_KIND_AIR_TARGET)};
}

// ---- 시험 ----

// FOV 경계: 수평 반각 30°, 수직 반각 20°
void tc_001() {
  PayloadSystem ps(ProfileLibrary::builtin(), cam_specs(), nullptr, nullptr);
  const Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin, {}, 0.0};
  auto run = [&](Geo a, Geo b) {
    return ps.step(frame_in(0, {u, {"tgt-a", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, a},
                                {"tgt-b", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, b}}));
  };
  auto o = run(at(kOrigin, 29.8, 1000.0), at(kOrigin, 30.2, 1000.0));
  check(detected(o, "uav-001", "tgt-a"), "az 29.8 inside hfov");
  check(!detected(o, "uav-001", "tgt-b"), "az 30.2 outside hfov");
  o = run(at(kOrigin, -29.8, 1000.0), at(kOrigin, -30.2, 1000.0));
  check(detected(o, "uav-001", "tgt-a"), "az -29.8 inside hfov");
  check(!detected(o, "uav-001", "tgt-b"), "az -30.2 outside hfov");
  const double d = 1000.0;
  o = run(at(kOrigin, 0.0, d, d * std::tan(19.8 * geo::kDegToRad)),
          at(kOrigin, 0.0, d, -d * std::tan(20.2 * geo::kDegToRad)));
  check(detected(o, "uav-001", "tgt-a"), "el +19.8 inside vfov");
  check(!detected(o, "uav-001", "tgt-b"), "el -20.2 outside vfov");
  o = run(at(kOrigin, 180.0, 500.0), at(kOrigin, 90.0, 500.0));
  check(!detected(o, "uav-001", "tgt-a"), "behind not detected");
  // 기체 방위를 돌리면 시야도 돈다
  Ent u2 = u;
  u2.yaw_deg = 90.0;
  o = ps.step(frame_in(1, {u2, {"tgt-a", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, at(kOrigin, 90.0, 800.0)}}));
  check(detected(o, "uav-001", "tgt-a"), "yaw 90 sees east");
  const auto* ob = find_ob(o, "uav-001");
  check(ob && ob->sensor_activity.size() == 1 && ob->sensor_activity[0].active(), "sensor activity active");
  if (ob && !ob->detections.empty()) {
    const auto& det = ob->detections[0];
    check(det.payload_id() == "cam0" && det.kind() == v1::ENTITY_KIND_AIR_TARGET && det.side() == v1::SIDE_RED,
          "detection fields");
    check_near(det.range_m(), 800.0, 0.5, "detection range");
    check(det.header().source() == "uav-001" && det.header().frame() == 1, "detection header");
  }
}

// 탐지 거리: max_range 3000 m
void tc_002() {
  PayloadSystem ps(ProfileLibrary::builtin(), cam_specs(), nullptr, nullptr);
  const Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin};
  const auto o = ps.step(frame_in(0, {u, {"tgt-a", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, at(kOrigin, 0.0, 2990.0)},
                                      {"tgt-b", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, at(kOrigin, 0.0, 3010.0)}}));
  check(detected(o, "uav-001", "tgt-a"), "2990 m detected");
  check(!detected(o, "uav-001", "tgt-b"), "3010 m not detected");
  // 재정의로 거리를 늘리면 보인다
  auto sp = cam_specs();
  (*sp[0].mutable_payloads(0)->mutable_overrides()->mutable_fields())["max_range_m"].set_number_value(4000.0);
  PayloadSystem ps2(ProfileLibrary::builtin(), sp, nullptr, nullptr);
  const auto o2 = ps2.step(frame_in(0, {u, {"tgt-b", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, at(kOrigin, 0.0, 3010.0)}}));
  check(detected(o2, "uav-001", "tgt-b"), "override max_range 4000");
}

// 가시선: 능선 차폐 (DEM)
void tc_003() {
  swarm::dyn::GridSpec g;
  g.lat0_deg = 37.45;
  g.lon0_deg = 126.95;
  g.dlat_deg = 0.0005;
  g.dlon_deg = 0.0005;
  g.rows = 201;
  g.cols = 201;
  std::vector<float> h(g.rows * g.cols, 0.0f);
  // 북쪽 약 500 m(위도 +0.0045°)에 높이 2000 m 능선
  for (std::size_t r = 0; r < g.rows; ++r) {
    const double lat = g.lat0_deg + r * g.dlat_deg;
    if (lat > 37.5040 && lat < 37.5050)
      for (std::size_t c = 0; c < g.cols; ++c) h[r * g.cols + c] = 2000.0f;
  }
  const swarm::dyn::GridTerrain ridge(g, h);
  const swarm::dyn::FlatTerrain flat(0.0);
  const Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin};
  const Ent north{"tgt-a", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, at(kOrigin, 0.0, 1000.0)};
  const Ent east{"tgt-b", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, at(kOrigin, 25.0, 300.0)};
  {
    PayloadSystem ps(ProfileLibrary::builtin(), cam_specs(), make_terrain_los(flat), nullptr);
    const auto o = ps.step(frame_in(0, {u, north, east}));
    check(detected(o, "uav-001", "tgt-a"), "flat terrain: visible");
  }
  {
    PayloadSystem ps(ProfileLibrary::builtin(), cam_specs(), make_terrain_los(ridge), nullptr);
    const auto o = ps.step(frame_in(0, {u, north, east}));
    check(!detected(o, "uav-001", "tgt-a"), "ridge occludes");
    check(detected(o, "uav-001", "tgt-b"), "short of ridge: visible");
  }
  // 지면 위 표적(고도 = 지형): 끝점 허용오차로 보인다
  {
    auto sp = cam_specs();
    (*sp[0].mutable_payloads(0)->mutable_overrides()->mutable_fields())["default_el_deg"].set_number_value(-45.0);
    PayloadSystem ps(ProfileLibrary::builtin(), sp, make_terrain_los(flat), nullptr);
    Geo gnd = at(kOrigin, 0.0, 1000.0);
    gnd.alt_m = 0.0;
    const auto o = ps.step(frame_in(0, {u, {"tgt-a", v1::ENTITY_KIND_GROUND_TARGET, v1::SIDE_RED, gnd}}));
    check(detected(o, "uav-001", "tgt-a"), "ground target on flat terrain visible");
  }
}

// SENSOR 고장: 탐지 없음, active=false (DEC-047)
void tc_004() {
  PayloadSystem ps(ProfileLibrary::builtin(), cam_specs(), nullptr, nullptr);
  Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin};
  const Ent t{"tgt-a", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, at(kOrigin, 0.0, 1000.0)};
  auto o = ps.step(frame_in(0, {u, t}));
  check(detected(o, "uav-001", "tgt-a"), "no fault: detected");
  u.fault = true;
  o = ps.step(frame_in(1, {u, t}));
  check(!detected(o, "uav-001", "tgt-a"), "fault: no detection");
  const auto* ob = find_ob(o, "uav-001");
  check(ob && ob->sensor_activity.size() == 1 && !ob->sensor_activity[0].active(), "fault: active=false");
  u.fault = false;
  o = ps.step(frame_in(2, {u, t}));
  check(detected(o, "uav-001", "tgt-a"), "fault cleared: detected");
  // 명령으로 끈 센서도 탐지하지 않는다
  Addressed<v1::SensorCommand> off;
  off.entity = "uav-001";
  off.msg.set_payload_id("cam0");
  off.msg.set_enable(false);
  off.msg.mutable_header()->set_correlation_id("c-off");
  FrameInput in = frame_in(3, {u, t});
  in.sensor_cmds.push_back(off);
  o = ps.step(in);
  ob = find_ob(o, "uav-001");
  check(!detected(o, "uav-001", "tgt-a"), "disabled: no detection");
  check(ob && ob->sensor_activity.size() == 1 && !ob->sensor_activity[0].active() &&
            ob->sensor_activity[0].header().correlation_id() == "c-off",
        "disabled: activity carries correlation_id");
}

// 재밍 구역 on/off 이벤트: 바뀔 때만 낸다 (DEC-009)
void tc_005() {
  const std::vector<v1::EntitySpec> sp = {spec("uav-001", v1::ENTITY_KIND_UAV, {pay("jam0", "jammer")}),
                                          spec("site-001", v1::ENTITY_KIND_JAMMER_SITE)};
  PayloadSystem ps(ProfileLibrary::builtin(), sp, nullptr, nullptr);
  Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_RED, kOrigin};
  Geo spos = at(kOrigin, 90.0, 10000.0);
  spos.alt_m = 100.0;
  const Ent site{"site-001", v1::ENTITY_KIND_JAMMER_SITE, v1::SIDE_RED, spos};

  auto o = ps.step(frame_in(0, {u, site}));
  auto jz = events_of(o, "jam_zone");
  check(jz.size() == 1, "frame 0: only site zone");
  if (jz.size() == 1) {
    const auto& z = jz[0]->jam_zone();
    check(z.owner() == "site-001" && z.active(), "site zone active");
    check_near(z.area().circle().radius_m(), 3000.0, 1e-9, "site_generic radius");
    check_near(z.zone().radius_m(), 3000.0, 1e-9, "deprecated zone filled");
  }
  o = ps.step(frame_in(1, {u, site}));
  check(events_of(o, "jam_zone").empty(), "frame 1: no change, no event");

  Addressed<v1::JammerCommand> on;
  on.entity = "uav-001";
  on.msg.set_payload_id("jam0");
  on.msg.set_enable(true);
  FrameInput in = frame_in(2, {u, site});
  in.jammer_cmds.push_back(on);
  o = ps.step(in);
  jz = events_of(o, "jam_zone");
  check(jz.size() == 1 && jz[0]->jam_zone().owner() == "uav-001" && jz[0]->jam_zone().active(), "enable: active event");
  if (jz.size() == 1) check_near(jz[0]->jam_zone().area().circle().radius_m(), 2000.0, 1e-9, "default radius");
  const auto* ob = find_ob(o, "uav-001");
  check(ob && ob->jammer_activity.size() == 1 && ob->jammer_activity[0].active(), "jammer activity");

  o = ps.step(frame_in(3, {u, site}));
  check(events_of(o, "jam_zone").empty(), "same zone: no event");
  u.pos = at(kOrigin, 0.0, 30.0);
  o = ps.step(frame_in(4, {u, site}));
  check(events_of(o, "jam_zone").empty(), "moved 30 m (< update_distance): no event");
  u.pos = at(kOrigin, 0.0, 80.0);
  o = ps.step(frame_in(5, {u, site}));
  check(events_of(o, "jam_zone").size() == 1, "moved 80 m: zone update event");

  Addressed<v1::JammerCommand> off = on;
  off.msg.set_enable(false);
  in = frame_in(6, {u, site});
  in.jammer_cmds.push_back(off);
  o = ps.step(in);
  jz = events_of(o, "jam_zone");
  check(jz.size() == 1 && jz[0]->jam_zone().owner() == "uav-001" && !jz[0]->jam_zone().active(), "disable: inactive event");
  o = ps.step(frame_in(7, {u, site}));
  check(events_of(o, "jam_zone").empty(), "stays off: no event");

  // 반경 명령은 max_radius_m로 자른다
  on.msg.set_radius_m(9000.0);
  in = frame_in(8, {u, site});
  in.jammer_cmds.push_back(on);
  o = ps.step(in);
  jz = events_of(o, "jam_zone");
  check(jz.size() == 1, "re-enable event");
  if (jz.size() == 1) check_near(jz[0]->jam_zone().area().circle().radius_m(), 5000.0, 1e-9, "radius clipped");

  // 사이트가 죽으면 끈다
  Ent dead = site;
  dead.alive = false;
  o = ps.step(frame_in(9, {u, dead}));
  jz = events_of(o, "jam_zone");
  check(jz.size() == 1 && jz[0]->jam_zone().owner() == "site-001" && !jz[0]->jam_zone().active(), "dead site: off");
}

// 잔량 0 거부, StoreLoadout 갱신
void tc_006() {
  const std::vector<v1::EntitySpec> sp = {spec("uav-001", v1::ENTITY_KIND_UAV, {pay("sta1", "agm_short", 1)})};
  PayloadSystem ps(ProfileLibrary::builtin(), sp, nullptr, nullptr);
  const Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin, {20.0, 0.0, 0.0}};
  const Geo aim{37.51, 127.0, 0.0};
  FrameInput in = frame_in(0, {u});
  in.strike_cmds.push_back(strike_point("uav-001", "sta1", aim));
  auto o = ps.step(in);
  auto s = strikes(o, "uav-001");
  check(s.size() == 1 && s[0]->state() == v1::STRIKE_STATE_LAUNCHED, "first shot launched");
  if (s.size() == 1) check(s[0]->weapon_entity() == "wpn-uav-001-01", "weapon id wpn-<shooter>-<seq>");
  check(events_of(o, "launch").size() == 1 && events_of(o, "spawn").size() == 1, "launch + spawn events");
  check(o.spawned.size() == 1 && o.weapons.size() == 1, "spawned + weapon state");
  check(ps.owns("wpn-uav-001-01") && !ps.owns("uav-001"), "owns weapon");
  const auto* ob = find_ob(o, "uav-001");
  check(ob && ob->loadout && ob->loadout->stores_size() == 1 && ob->loadout->stores(0).count() == 0, "loadout count 0");

  in = frame_in(1, {u});
  in.strike_cmds.push_back(strike_point("uav-001", "sta1", aim));
  o = ps.step(in);
  s = strikes(o, "uav-001");
  check(s.size() == 1 && s[0]->state() == v1::STRIKE_STATE_REJECTED && s[0]->reason() == "no_stores", "no_stores reject");
  ob = find_ob(o, "uav-001");
  check(ob && !ob->loadout, "loadout not repeated when unchanged");
  check(events_of(o, "launch").empty(), "no launch event on reject");

  // 장비 없음, 무장 아님
  in = frame_in(2, {u});
  in.strike_cmds.push_back(strike_point("uav-001", "sta9", aim));
  o = ps.step(in);
  s = strikes(o, "uav-001");
  check(s.size() == 1 && s[0]->reason() == "unknown_station", "unknown_station reject");

  ps.reset();
  check(ps.loadout("uav-001").size() == 1 && ps.loadout("uav-001")[0].count() == 1, "reset restores stores");
  check(!ps.owns("wpn-uav-001-01"), "reset clears weapons");
}

// 락온 실패 거부
void tc_007() {
  const std::vector<v1::EntitySpec> sp = {spec("uav-001", v1::ENTITY_KIND_UAV, {pay("sta1", "aam_short", 4)}),
                                          spec("tgt-a", v1::ENTITY_KIND_AIR_TARGET)};
  PayloadSystem ps(ProfileLibrary::builtin(), sp, nullptr, nullptr);
  const Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin};
  auto shoot = [&](std::uint64_t f, const Geo& tpos) {
    FrameInput in = frame_in(f, {u, {"tgt-a", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, tpos}});
    in.strike_cmds.push_back(strike_target("uav-001", "sta1", "tgt-a"));
    const auto o = ps.step(in);
    const auto s = strikes(o, "uav-001");
    return s.size() == 1 ? *s[0] : v1::StrikeActivity{};
  };
  auto a = shoot(0, at(kOrigin, 180.0, 2000.0));
  check(a.state() == v1::STRIKE_STATE_REJECTED && a.reason() == "lock_failed", "target behind: lock_failed");
  check(a.header().correlation_id() == "c-tgt-a", "reject carries correlation_id");
  a = shoot(1, at(kOrigin, 50.0, 2000.0));
  check(a.state() == v1::STRIKE_STATE_REJECTED && a.reason() == "lock_failed", "outside seeker fov 45: lock_failed");
  a = shoot(2, at(kOrigin, 0.0, 9000.0));
  check(a.state() == v1::STRIKE_STATE_REJECTED && a.reason() == "out_of_range", "9000 m: out_of_range");
  // aam은 좌표 사격을 받지 않는다
  FrameInput in = frame_in(3, {u});
  in.strike_cmds.push_back(strike_point("uav-001", "sta1", at(kOrigin, 0.0, 1000.0)));
  auto o = ps.step(in);
  auto s = strikes(o, "uav-001");
  check(s.size() == 1 && s[0]->reason() == "no_target", "aam aim point: no_target");
  check(ps.loadout("uav-001")[0].count() == 4, "rejects keep stores");
  // DEM 차폐도 락온 실패
  const swarm::dyn::FlatTerrain high(5000.0);
  PayloadSystem ps2(ProfileLibrary::builtin(), sp, make_terrain_los(high), nullptr);
  in = frame_in(0, {u, {"tgt-a", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, at(kOrigin, 0.0, 2000.0)}});
  in.strike_cmds.push_back(strike_target("uav-001", "sta1", "tgt-a"));
  o = ps2.step(in);
  s = strikes(o, "uav-001");
  check(s.size() == 1 && s[0]->reason() == "lock_failed", "LOS blocked: lock_failed");
}

// PN 도달: 횡단 공중 표적
void tc_008() {
  const std::vector<v1::EntitySpec> sp = {spec("uav-001", v1::ENTITY_KIND_UAV, {pay("sta1", "aam_short", 2)}),
                                          spec("tgt-a", v1::ENTITY_KIND_AIR_TARGET)};
  PayloadSystem ps(ProfileLibrary::builtin(), sp, nullptr, nullptr);
  const Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin, {30.0, 0.0, 0.0}};
  const Ent t{"tgt-a", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, at(kOrigin, 10.0, 3000.0, 200.0), {0.0, 40.0, 0.0}};
  const auto r = fly(ps, {u, t}, strike_target("uav-001", "sta1", "tgt-a"), 2000);
  check(r.launched, "launched");
  check(r.ended && r.end_state == v1::STRIKE_STATE_IMPACT && r.end_reason == "proximity", "proximity impact");
  check(contains(r.killed, "tgt-a") && !contains(r.killed, "uav-001"), "target killed, shooter safe");
  int kills = 0, impacts = 0;
  for (const auto& e : r.events) {
    if (e.has_kill() && e.kill().entity_id() == "tgt-a" && e.kill().cause() == "impact") ++kills;
    if (e.has_impact()) {
      ++impacts;
      check(e.impact().weapon_entity() == "wpn-uav-001-01" && e.impact().killed_size() == 1, "impact event");
      check_near(e.impact().lethal_radius_m(), 10.0, 1e-9, "impact lethal radius");
    }
  }
  check(kills == 1 && impacts == 1, "one impact, one kill");
  check(!r.last_weapon.alive() && r.last_weapon.id() == "wpn-uav-001-01", "final weapon state alive=false");
  std::fprintf(stderr, "  PN hit at frame %llu\n", static_cast<unsigned long long>(r.end_frame));
}

// PN 빗나감: 기동 한계가 작고 비행 시간이 짧다 → MISSED, 표적 생존
void tc_009() {
  const std::vector<v1::EntitySpec> sp = {
      spec("uav-001", v1::ENTITY_KIND_UAV,
           {pay("sta1", "aam_short", 1, {{"max_g", 0.5}, {"max_flight_time_s", 6.0}})}),
      spec("tgt-a", v1::ENTITY_KIND_AIR_TARGET)};
  PayloadSystem ps(ProfileLibrary::builtin(), sp, nullptr, nullptr);
  const Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin, {30.0, 0.0, 0.0}};
  const Ent t{"tgt-a", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, at(kOrigin, 20.0, 2500.0), {0.0, 200.0, 0.0}};
  const auto r = fly(ps, {u, t}, strike_target("uav-001", "sta1", "tgt-a"), 2000);
  check(r.launched, "launched");
  check(r.ended && r.end_state == v1::STRIKE_STATE_MISSED && r.end_reason == "expired", "missed (expired)");
  check(r.killed.empty(), "nothing killed");
  check_near(static_cast<double>(r.end_frame), 6.0 / kDt - 1.0, 1.0, "expires at max_flight_time");
  bool any_impact = false;
  for (const auto& e : r.events) any_impact |= e.has_impact() || e.has_kill();
  check(!any_impact, "no impact/kill events");
}

// 지면 탄착: 좌표 사격, 교차 시점 보정
void tc_010() {
  const std::vector<v1::EntitySpec> sp = {
      spec("uav-001", v1::ENTITY_KIND_UAV, {pay("sta1", "agm_short", 1, {{"proximity_m", 0.0}})})};
  const swarm::dyn::FlatTerrain flat(50.0);
  PayloadSystem ps(ProfileLibrary::builtin(), sp, nullptr, &flat);
  Geo start = kOrigin;
  start.alt_m = 600.0;
  const Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, start, {25.0, 0.0, 0.0}};
  Geo aim = at(start, 0.0, 1500.0);
  aim.alt_m = 50.0;
  const auto r = fly(ps, {u}, strike_point("uav-001", "sta1", aim), 3000);
  check(r.ended && r.end_state == v1::STRIKE_STATE_IMPACT && r.end_reason == "ground", "ground impact");
  const v1::TruthEvent* im = nullptr;
  for (const auto& e : r.events)
    if (e.has_impact()) im = &e;
  check(im != nullptr, "impact event");
  if (im) {
    const auto& p = im->impact().position();
    check_near(p.alt_m(), 50.0, 1e-3, "impact altitude = terrain");
    const Geo ip{p.lat_deg(), p.lon_deg(), p.alt_m()};
    check(distance_m(ip, aim) < 5.0, "impact near aim point");
    const std::uint64_t t0 = r.end_frame * kDtUs;
    const std::uint64_t ti = im->header().sim_time_us();
    check(ti > t0 && ti <= t0 + kDtUs, "impact time inside frame");
    std::fprintf(stderr, "  ground impact t=%llu us, miss %.3f m\n", static_cast<unsigned long long>(ti),
                 distance_m(ip, aim));
  }
  check(r.last_weapon.kinematics().position().alt_m() >= 50.0 - 1e-3, "final state not below ground");
}

// 살상반경 다중 파괴: 반경 15 m 안 3개 파괴, 밖 1개 생존
void tc_011() {
  const std::vector<v1::EntitySpec> sp = {
      spec("uav-001", v1::ENTITY_KIND_UAV, {pay("sta1", "agm_short", 1, {{"proximity_m", 0.0}})}),
      spec("gnd-001", v1::ENTITY_KIND_GROUND_TARGET), spec("gnd-002", v1::ENTITY_KIND_GROUND_TARGET),
      spec("gnd-003", v1::ENTITY_KIND_GROUND_TARGET), spec("gnd-004", v1::ENTITY_KIND_GROUND_TARGET)};
  PayloadSystem ps(ProfileLibrary::builtin(), sp, nullptr, nullptr);
  Geo start = kOrigin;
  start.alt_m = 500.0;
  Geo aim = at(start, 0.0, 1200.0);
  aim.alt_m = 0.0;
  auto g = [&](const char* id, double az, double d) {
    Geo p = d > 0.0 ? at(aim, az, d) : aim;
    p.alt_m = 0.0;
    return Ent{id, v1::ENTITY_KIND_GROUND_TARGET, v1::SIDE_RED, p};
  };
  const std::vector<Ent> ents = {{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, start, {25.0, 0.0, 0.0}},
                                 g("gnd-001", 0.0, 0.0), g("gnd-002", 90.0, 6.0), g("gnd-003", 270.0, 6.0),
                                 g("gnd-004", 90.0, 60.0)};
  const auto r = fly(ps, ents, strike_point("uav-001", "sta1", aim), 3000);
  check(r.ended && r.end_state == v1::STRIKE_STATE_IMPACT, "impact");
  check(r.killed == std::vector<std::string>({"gnd-001", "gnd-002", "gnd-003"}), "three killed, sorted");
  int kills = 0;
  for (const auto& e : r.events) {
    if (e.has_kill()) ++kills;
    if (e.has_impact()) check(e.impact().killed_size() == 3, "impact lists 3 killed");
  }
  check(kills == 3, "three kill events");
  // 파괴된 표적은 다음 프레임부터 탐지·피격 대상이 아니다 (Core가 alive=false로 넣지 않아도)
  FrameInput in = frame_in(r.end_frame + 1, ents);
  const auto o = ps.step(in);
  check(o.killed.empty(), "no re-kill");
}

// 같은 입력 2회 → 같은 출력 (REQ-SIM-001)
std::string serialize(const google::protobuf::Message& m) {
  std::string s;
  {
    google::protobuf::io::StringOutputStream zs(&s);
    google::protobuf::io::CodedOutputStream cs(&zs);
    cs.SetSerializationDeterministic(true);
    (void)m.SerializeToCodedStream(&cs);
  }
  return s;
}

std::string run_mixed(PayloadSystem& ps) {
  std::string acc;
  std::vector<Ent> ents = {
      {"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin, {30.0, 0.0, 0.0}},
      {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, at(kOrigin, 270.0, 200.0), {30.0, 0.0, 0.0}},
      {"tgt-a", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, at(kOrigin, 10.0, 2500.0, 100.0), {0.0, 30.0, 0.0}},
      {"gnd-001", v1::ENTITY_KIND_GROUND_TARGET, v1::SIDE_RED, at(Geo{37.5, 127.0, 0.0}, 0.0, 1500.0)},
      {"site-001", v1::ENTITY_KIND_JAMMER_SITE, v1::SIDE_RED, at(kOrigin, 90.0, 5000.0, -900.0)}};
  for (std::uint64_t f = 0; f < 1500; ++f) {
    FrameInput in = frame_in(f, ents);
    if (f == 0) {
      in.strike_cmds.push_back(strike_target("uav-001", "sta1", "tgt-a"));
      Addressed<v1::JammerCommand> j;
      j.entity = "uav-002";
      j.msg.set_payload_id("jam0");
      j.msg.set_enable(true);
      in.jammer_cmds.push_back(j);
    }
    if (f == 10) {
      Geo aim = ents[3].pos;
      in.strike_cmds.push_back(strike_point("uav-002", "sta1", aim));
      in.strike_cmds.push_back(strike_point("uav-002", "sta1", aim));
    }
    const auto o = ps.step(in);
    for (const auto& ob : o.onboard) {
      acc += ob.entity;
      for (const auto& m : ob.detections) acc += serialize(m);
      for (const auto& m : ob.sensor_activity) acc += serialize(m);
      for (const auto& m : ob.jammer_activity) acc += serialize(m);
      for (const auto& m : ob.strike_activity) acc += serialize(m);
      for (const auto& m : ob.wez) acc += serialize(m);
      if (ob.loadout) acc += serialize(*ob.loadout);
    }
    for (const auto& m : o.spawned) acc += serialize(m);
    for (const auto& m : o.weapons) acc += serialize(m);
    for (const auto& m : o.events) acc += serialize(m);
    for (const auto& k : o.killed) acc += k;
    for (auto& e : ents) {
      if (std::find(o.killed.begin(), o.killed.end(), e.id) != o.killed.end()) e.alive = false;
      e.pos = offset(e.pos, kDt * e.vel);
    }
  }
  return acc;
}

std::vector<v1::EntitySpec> mixed_specs() {
  return {spec("uav-001", v1::ENTITY_KIND_UAV, {pay("cam0", "camera"), pay("sta1", "aam_short", 2)}),
          spec("uav-002", v1::ENTITY_KIND_UAV,
               {pay("sta1", "agm_short", 2), pay("jam0", "jammer"), pay("cam0", "camera", 0, {{"hfov_deg", 90.0}})}),
          spec("tgt-a", v1::ENTITY_KIND_AIR_TARGET), spec("gnd-001", v1::ENTITY_KIND_GROUND_TARGET),
          spec("site-001", v1::ENTITY_KIND_JAMMER_SITE)};
}

void tc_012() {
  PayloadSystem a(ProfileLibrary::builtin(), mixed_specs(), nullptr, nullptr);
  PayloadSystem b(ProfileLibrary::builtin(), mixed_specs(), nullptr, nullptr);
  const std::string ra = run_mixed(a);
  const std::string rb = run_mixed(b);
  check(!ra.empty() && ra == rb, "two instances: identical output");
  a.reset();
  const std::string rc = run_mixed(a);
  check(ra == rc, "after reset: identical output");
  check(ra.find("wpn-uav-002-02") != std::string::npos, "mixed run produced weapons");
  std::fprintf(stderr, "  output bytes %zu\n", ra.size());
}

// 프로파일과 재정의 (DEC-019)
void tc_013() {
  const auto& lib = ProfileLibrary::builtin();
  const auto types = lib.types();
  check(types == std::vector<std::string>({"aam_bvr", "aam_short", "agm_short", "agm_standoff", "camera", "fpv", "gun_20mm", "jammer"}), "builtin types");
  for (const char* p : {"eo_wide", "ea_generic", "agm_generic", "fpv_generic", "aam_generic", "site_generic"}) {
    const bool found = lib.has("camera", p) || lib.has("jammer", p) || lib.has("agm_short", p) ||
                       lib.has("fpv", p) || lib.has("aam_short", p);
    check(found, p);
  }
  auto m = lib.resolve(pay("cam0", "camera"));
  check_near(need(m, "hfov_deg"), 60.0, 0.0, "default profile eo_wide");
  auto s = pay("cam0", "camera", 0, {{"max_range_m", 1234.0}});
  s.set_profile("eo_narrow");
  m = lib.resolve(s);
  check_near(need(m, "max_range_m"), 1234.0, 0.0, "override applied");
  check_near(need(m, "hfov_deg"), 15.0, 0.0, "named profile");
  auto expect_throw = [](const char* what, auto fn) {
    bool thrown = false;
    try {
      fn();
    } catch (const std::invalid_argument&) {
      thrown = true;
    }
    check(thrown, what);
  };
  expect_throw("unknown override key", [&] { lib.resolve(pay("cam0", "camera", 0, {{"zoom", 2.0}})); });
  expect_throw("unknown type", [&] { lib.resolve(pay("x", "laser")); });
  expect_throw("unknown profile", [&] {
    auto p = pay("cam0", "camera");
    p.set_profile("nope");
    lib.resolve(p);
  });
  expect_throw("string override", [&] {
    auto p = pay("cam0", "camera");
    (*p.mutable_overrides()->mutable_fields())["hfov_deg"].set_string_value("wide");
    lib.resolve(p);
  });
  expect_throw("two jammers on one entity", [&] {
    PayloadSystem ps(lib, {spec("uav-001", v1::ENTITY_KIND_UAV, {pay("jam0", "jammer"), pay("jam1", "jammer")})},
                     nullptr, nullptr);
  });
  expect_throw("duplicate payload id", [&] {
    PayloadSystem ps(lib, {spec("uav-001", v1::ENTITY_KIND_UAV, {pay("cam0", "camera"), pay("cam0", "camera")})},
                     nullptr, nullptr);
  });
  // 시나리오에 같은 이름 엔티티가 있으면 번호를 건너뛴다
  PayloadSystem ps(lib,
                   {spec("uav-001", v1::ENTITY_KIND_UAV, {pay("sta1", "agm_short", 1)}),
                    spec("wpn-uav-001-01", v1::ENTITY_KIND_MISSILE)},
                   nullptr, nullptr);
  FrameInput in = frame_in(0, {{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin}});
  in.strike_cmds.push_back(strike_point("uav-001", "sta1", Geo{37.51, 127.0, 0.0}));
  const auto o = ps.step(in);
  const auto st = strikes(o, "uav-001");
  check(st.size() == 1 && st[0]->weapon_entity() == "wpn-uav-001-02", "weapon id skips scenario id");
  const ParamMap* pm = ps.params("uav-001", "sta1");
  check(pm && need(*pm, "lethal_radius_m") == 15.0, "params() exposes resolved values");
}

// FPV 종말 유도: 이동 지상 표적
void tc_014() {
  const std::vector<v1::EntitySpec> sp = {spec("uav-001", v1::ENTITY_KIND_UAV, {pay("fpv1", "fpv", 1)}),
                                          spec("gnd-001", v1::ENTITY_KIND_GROUND_TARGET)};
  PayloadSystem ps(ProfileLibrary::builtin(), sp, nullptr, nullptr);
  Geo start = kOrigin;
  start.alt_m = 150.0;
  Geo tpos = at(start, 30.0, 800.0);
  tpos.alt_m = 0.0;
  const Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, start};
  const Ent t{"gnd-001", v1::ENTITY_KIND_GROUND_TARGET, v1::SIDE_RED, tpos, {0.0, 8.0, 0.0}};
  const auto r = fly(ps, {u, t}, strike_target("uav-001", "fpv1", "gnd-001"), 6000);
  check(r.launched, "fpv launched");
  check(r.ended && r.end_state == v1::STRIKE_STATE_IMPACT, "fpv impact");
  check(contains(r.killed, "gnd-001"), "fpv kills moving ground target");
  check(r.last_weapon.kind() == v1::ENTITY_KIND_FPV, "weapon kind FPV");
  std::fprintf(stderr, "  fpv end frame %llu reason %s\n", static_cast<unsigned long long>(r.end_frame),
               r.end_reason.c_str());
}

// ---- DEC-064: 비행 중 탐색기 가시선 ----

// 원점 기준 NED 상자(북 n0~n1, 동 e0~e1, 높이 h) 하나가 솟은 평지 DEM
swarm::dyn::GridTerrain tower_terrain(double n0, double n1, double e0, double e1, double h) {
  swarm::dyn::GridSpec g;
  g.lat0_deg = 37.49;
  g.lon0_deg = 126.99;
  g.dlat_deg = 0.0001;
  g.dlon_deg = 0.0001;
  g.rows = 601;
  g.cols = 301;
  std::vector<float> hv(g.rows * g.cols, 0.0f);
  const Geo base{kOrigin.lat_deg, kOrigin.lon_deg, 0.0};
  for (std::size_t r = 0; r < g.rows; ++r)
    for (std::size_t c = 0; c < g.cols; ++c) {
      const Vec3 d = ned_between(base, Geo{g.lat0_deg + r * g.dlat_deg, g.lon0_deg + c * g.dlon_deg, 0.0});
      if (d.x >= n0 && d.x <= n1 && d.y >= e0 && d.y <= e1) hv[r * g.cols + c] = static_cast<float>(h);
    }
  return swarm::dyn::GridTerrain(g, std::move(hv));
}

struct TrackLog {
  RunResult r;
  std::vector<std::optional<WeaponTrack>> track;  // 프레임별 step 뒤 유도 상태
  std::vector<Geo> target_pos;                    // 프레임별 표적 위치(step 입력)
  int lost_frames = 0, lose_events = 0, reacquire_events = 0;
  long long first_lost = -1, first_reacquire = -1;
};

TrackLog fly_track(PayloadSystem& ps, std::vector<Ent> ents, const Addressed<v1::StrikeCommand>& cmd,
                   std::uint64_t max_frames, const std::string& weapon, std::size_t target_index) {
  TrackLog L;
  bool prev_lost = false;
  for (std::uint64_t f = 0; f < max_frames; ++f) {
    FrameInput in = frame_in(f, ents);
    if (f == 0) in.strike_cmds.push_back(cmd);
    L.target_pos.push_back(ents[target_index].pos);
    const FrameOutput o = ps.step(in);
    for (const auto& e : o.events) L.r.events.push_back(e);
    for (const auto& k : o.killed) L.r.killed.push_back(k);
    const auto t = ps.weapon_track(weapon);
    L.track.push_back(t);
    if (t) {
      if (t->los_lost) ++L.lost_frames;
      if (t->los_lost && !prev_lost) {
        ++L.lose_events;
        if (L.first_lost < 0) L.first_lost = static_cast<long long>(f);
      }
      if (!t->los_lost && prev_lost) {
        ++L.reacquire_events;
        if (L.first_reacquire < 0) L.first_reacquire = static_cast<long long>(f);
      }
      prev_lost = t->los_lost;
    }
    for (const auto* a : strikes(o, cmd.entity)) {
      if (a->state() == v1::STRIKE_STATE_LAUNCHED) L.r.launched = true;
      if (a->state() == v1::STRIKE_STATE_IMPACT || a->state() == v1::STRIKE_STATE_MISSED ||
          a->state() == v1::STRIKE_STATE_REJECTED) {
        L.r.ended = true;
        L.r.end_state = a->state();
        L.r.end_reason = a->reason();
        L.r.end_frame = f;
      }
    }
    if (L.r.ended) break;
    for (auto& e : ents) {
      if (std::find(o.killed.begin(), o.killed.end(), e.id) != o.killed.end()) e.alive = false;
      e.pos = offset(e.pos, kDt * e.vel);
    }
  }
  return L;
}

std::vector<v1::EntitySpec> aam_specs() {
  return {spec("uav-001", v1::ENTITY_KIND_UAV, {pay("sta1", "aam_short", 2)}),
          spec("tgt-a", v1::ENTITY_KIND_AIR_TARGET)};
}

// 능선(탑) 뒤로 들어간 표적: 락 해제, 마지막으로 본 위치로 좌표 유도
void tc_015() {
  const auto tower = tower_terrain(2300.0, 2600.0, 150.0, 900.0, 1500.0);
  PayloadSystem ps(ProfileLibrary::builtin(), aam_specs(), make_terrain_los(tower), &tower);
  const Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin, {30.0, 0.0, 0.0}};
  const Ent t{"tgt-a", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, at(kOrigin, 0.0, 3000.0, -900.0), {0.0, 60.0, 0.0}};
  const auto L = fly_track(ps, {u, t}, strike_target("uav-001", "sta1", "tgt-a"), 2000, "wpn-uav-001-01", 1);
  std::fprintf(stderr, "  launched %d lost@%lld lost_frames %d reacq %d end %d/%s @%llu\n", L.r.launched, L.first_lost,
               L.lost_frames, L.reacquire_events, L.r.end_state, L.r.end_reason.c_str(),
               static_cast<unsigned long long>(L.r.end_frame));
  check(L.r.launched, "launched (visible at launch)");
  check(L.first_lost > 0, "lock lost behind ridge");
  if (L.first_lost > 0) {
    const auto f = static_cast<std::size_t>(L.first_lost);
    const auto& before = L.track[f - 1];
    check(before && before->locked && !before->coordinate_mode, "locked before loss");
    const auto& lost = L.track[f];
    check(lost && lost->los_lost && lost->coordinate_mode && !lost->locked, "lost: coordinate guidance");
    // 좌표 유도 지점 = 마지막으로 본 표적 위치(상실 직전 프레임 입력)
    if (lost) check(distance_m(lost->guide_point, L.target_pos[f - 1]) < 1e-6, "guide point = last seen position");
    // 상실 동안 지점은 고정
    bool frozen = true;
    for (std::size_t k = f; k < L.track.size() && L.track[k] && L.track[k]->los_lost; ++k)
      frozen &= distance_m(L.track[k]->guide_point, L.track[f]->guide_point) < 1e-9;
    check(frozen, "guide point frozen while lost");
  }
  check(!contains(L.r.killed, "tgt-a"), "hidden target not hit");
}

// 다시 보이고 FOV·거리 안이면 재획득 → 도달
void tc_016() {
  // 표적 경로 바로 앞의 좁은 탑: 표적이 동쪽으로 지나가는 잠깐 동안만 가린다
  const auto tower = tower_terrain(2650.0, 2700.0, 60.0, 140.0, 1500.0);
  PayloadSystem ps(ProfileLibrary::builtin(), aam_specs(), make_terrain_los(tower), nullptr);
  const Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin, {30.0, 0.0, 0.0}};
  const Ent t{"tgt-a", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, at(kOrigin, 0.0, 3000.0, -900.0), {0.0, 40.0, 0.0}};
  const auto L = fly_track(ps, {u, t}, strike_target("uav-001", "sta1", "tgt-a"), 2000, "wpn-uav-001-01", 1);
  std::fprintf(stderr, "  launched %d lost@%lld lost_frames %d reacq@%lld end %d/%s @%llu\n", L.r.launched, L.first_lost,
               L.lost_frames, L.first_reacquire, L.r.end_state, L.r.end_reason.c_str(),
               static_cast<unsigned long long>(L.r.end_frame));
  check(L.r.launched, "launched");
  check(L.lose_events >= 1, "lock lost while target behind tower");
  check(L.reacquire_events >= 1, "reacquired");
  if (L.first_reacquire > 0) {
    const auto& re = L.track[static_cast<std::size_t>(L.first_reacquire)];
    check(re && re->locked && !re->coordinate_mode && !re->los_lost, "reacquired: tracking again");
  }
  check(L.r.ended && L.r.end_state == v1::STRIKE_STATE_IMPACT && L.r.end_reason == "proximity", "hit after reacquire");
  check(contains(L.r.killed, "tgt-a"), "target killed after reacquire");
}

// 평지 회귀 없음: LosFn 없음 = 평지 LosFn. 조준점 발사는 비행 중 가시선을 보지 않는다. 비용 측정
void tc_017() {
  const swarm::dyn::FlatTerrain flat(0.0);
  const LosFn base = make_terrain_los(flat);
  long long calls = 0;
  const LosFn counted = [&](const Geo& a, const Geo& b) {
    ++calls;
    return base(a, b);
  };
  const Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin, {30.0, 0.0, 0.0}};
  const Ent t{"tgt-a", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, at(kOrigin, 10.0, 3000.0, 200.0), {0.0, 40.0, 0.0}};
  auto run = [&](LosFn los, TrackLog& L) {
    PayloadSystem ps(ProfileLibrary::builtin(), aam_specs(), std::move(los), nullptr);
    L = fly_track(ps, {u, t}, strike_target("uav-001", "sta1", "tgt-a"), 2000, "wpn-uav-001-01", 1);
  };
  TrackLog a, b;
  run(nullptr, a);
  calls = 0;
  run(counted, b);
  std::string sa, sb;
  for (const auto& e : a.r.events) sa += serialize(e);
  for (const auto& e : b.r.events) sb += serialize(e);
  check(!sa.empty() && sa == sb, "flat LosFn = no LosFn (events identical)");
  check(a.r.end_frame == b.r.end_frame && b.r.end_state == v1::STRIKE_STATE_IMPACT, "same hit frame");
  check(b.lose_events == 0 && b.lost_frames == 0, "flat: never lost");
  // 비행 중 프레임마다 1회 (발사 판정 1회 + 끝 프레임 포함 비행 프레임 수)
  const long long flight_frames = static_cast<long long>(b.r.end_frame) + 1;
  check(calls == 1 + flight_frames, "one LOS query per in-flight weapon per frame");
  std::fprintf(stderr, "  flight frames %lld, LOS calls %lld\n", flight_frames, calls);

  // 조준점 발사: 비행 중 가시선 판정 없음 (DEC-064)
  calls = 0;
  {
    PayloadSystem ps(ProfileLibrary::builtin(),
                     {spec("uav-001", v1::ENTITY_KIND_UAV, {pay("sta1", "agm_short", 1, {{"proximity_m", 0.0}})})},
                     counted, nullptr);
    Geo aim = at(kOrigin, 0.0, 1500.0);
    aim.alt_m = 0.0;
    const auto r = fly(ps, {u}, strike_point("uav-001", "sta1", aim), 3000);
    check(r.ended && r.end_state == v1::STRIKE_STATE_IMPACT, "aim point impact");
    check(calls == 0, "aim point launch: no LOS queries");
  }

  // 비용: 10 km 경로 1회 판정 시간 (표본 200개)
  const swarm::dyn::GridTerrain grid = tower_terrain(0.0, 0.0, 0.0, 0.0, 0.0);
  const LosFn gl = make_terrain_los(grid);
  const Geo p0 = kOrigin, p1 = at(kOrigin, 45.0, 10000.0, -500.0);
  const auto t0 = std::chrono::steady_clock::now();
  int vis = 0;
  for (int i = 0; i < 2000; ++i) vis += gl(p0, p1) ? 1 : 0;
  const double us = std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now() - t0).count() / 2000.0;
  check(vis == 2000, "cost probe visible");
  std::fprintf(stderr, "  LOS 10 km grid query: %.2f us (Debug)\n", us);
}

// DEC-066: 조준점 발사도 발사 기체 기준 탐색 FOV 안이어야 한다
// agm_generic: seeker_fov 90°(반각 45°), 축은 기수에서 아래로 30°
std::string run_aim_fov(bool verbose) {
  PayloadSystem ps(ProfileLibrary::builtin(),
                   {spec("uav-001", v1::ENTITY_KIND_UAV, {pay("sta1", "agm_short", 10), pay("fpv1", "fpv", 1)})},
                   nullptr, nullptr);
  Geo hi = kOrigin;
  hi.alt_m = 5000.0;
  const Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin};
  const Ent uh{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, hi};
  const double d = 1000.0;
  auto dz = [&](double elev_deg) { return d * std::tan(elev_deg * geo::kDegToRad); };  // 위 +
  std::string acc;
  std::uint64_t f = 0;
  std::uint32_t stores = 10;
  auto shoot = [&](const Ent& shooter, const std::string& pid, const Geo& aim, bool expect_launch, const char* what) {
    FrameInput in = frame_in(f, {shooter});
    in.strike_cmds.push_back(strike_point("uav-001", pid, aim));
    const auto o = ps.step(in);
    ++f;
    for (const auto& m : o.events) acc += serialize(m);
    for (const auto& m : o.spawned) acc += serialize(m);
    for (const auto& ob : o.onboard)
      for (const auto& m : ob.strike_activity) acc += serialize(m);
    const auto s = strikes(o, "uav-001");
    const v1::StrikeActivity* a = nullptr;
    for (const auto* x : s)
      if (x->state() == v1::STRIKE_STATE_LAUNCHED || x->state() == v1::STRIKE_STATE_REJECTED) a = x;
    if (!verbose) return;
    if (expect_launch) {
      check(a && a->state() == v1::STRIKE_STATE_LAUNCHED, what);
      if (pid == "sta1") --stores;
    } else {
      check(a && a->state() == v1::STRIKE_STATE_REJECTED && a->reason() == "out_of_fov", what);
      check(a && a->weapon_entity().empty(), "reject: no weapon id");
      check(o.spawned.empty() && events_of(o, "spawn").empty() && events_of(o, "launch").empty(),
            "reject: no entity spawned");
    }
    check(ps.loadout("uav-001")[1].count() == stores, "stores only drop on launch");
  };
  // 축 위(아래 30°) → 발사
  shoot(u, "sta1", at(kOrigin, 0.0, d, dz(-30.0)), true, "on axis: LAUNCHED");
  // 후방·측방 → 거부
  Geo behind = at(kOrigin, 180.0, 1500.0);
  behind.alt_m = 0.0;
  shoot(u, "sta1", behind, false, "behind: out_of_fov");
  Geo side = at(kOrigin, 90.0, 1500.0);
  side.alt_m = 0.0;  // 아래 33.7°, 방위 90° → 축과 약 66°
  shoot(u, "sta1", side, false, "abeam: out_of_fov");
  // 경계: 축 기준 위로 45° = 고각 +15°, 아래로 45° = 고각 −75°
  shoot(u, "sta1", at(kOrigin, 0.0, d, dz(14.8)), true, "elev +14.8: inside");
  shoot(u, "sta1", at(kOrigin, 0.0, d, dz(15.2)), false, "elev +15.2: out_of_fov");
  shoot(uh, "sta1", at(hi, 0.0, d, dz(-74.8)), true, "elev -74.8: inside");
  shoot(uh, "sta1", at(hi, 0.0, d, dz(-75.2)), false, "elev -75.2: out_of_fov");
  // 거리 초과가 FOV보다 먼저다
  Geo far_behind = at(kOrigin, 180.0, 7000.0);
  far_behind.alt_m = 0.0;
  {
    FrameInput in = frame_in(f++, {u});
    in.strike_cmds.push_back(strike_point("uav-001", "sta1", far_behind));
    const auto o = ps.step(in);
    const auto s = strikes(o, "uav-001");
    if (verbose)
      check(!s.empty() && s.back()->state() == v1::STRIKE_STATE_REJECTED && s.back()->reason() == "out_of_range",
            "out_of_range precedes out_of_fov");
  }
  // fpv(seeker_fov 360)는 후방 조준점도 발사
  {
    FrameInput in = frame_in(f++, {u});
    in.strike_cmds.push_back(strike_point("uav-001", "fpv1", behind));
    const auto o = ps.step(in);
    const auto s = strikes(o, "uav-001");
    bool launched = false;
    for (const auto* x : s) launched |= x->payload_id() == "fpv1" && x->state() == v1::STRIKE_STATE_LAUNCHED;
    if (verbose) check(launched, "fpv 360: behind aim point launched");
    for (const auto& m : o.events) acc += serialize(m);
  }
  return acc;
}

void tc_018() {
  const std::string a = run_aim_fov(true);
  const std::string b = run_aim_fov(false);
  check(!a.empty() && a == b, "same input twice: identical output");
}

// TC-PAY-019: 비유한 조준점(NaN) 거부 및 센서 짐벌 지향 3모드(az/el·geo·track) 확인 (DEC-038, DEC-066, REQ-PAY-002)
void tc_019() {
  const auto lib = ProfileLibrary::builtin();
  const auto uav = spec("uav-001", v1::ENTITY_KIND_UAV, {pay("cam1", "camera"), pay("fpv1", "fpv", 2)});
  const auto tgt = spec("tgt-001", v1::ENTITY_KIND_GROUND_TARGET);

  const std::vector<v1::EntitySpec> specs = {uav, tgt};
  PayloadSystem ps(lib, specs, nullptr, nullptr);
  const double nan = std::numeric_limits<double>::quiet_NaN();
  const Ent u{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, {kOrigin.lat_deg, kOrigin.lon_deg, 500.0}, {20.0, 0.0, 0.0}, 0.0};
  // 동쪽 800 m 지점 표적 (기수 북쪽 기준 방위 +90°, 기본 전방 카메라 FOV 밖)
  Geo east_geo = at(kOrigin, 90.0, 800.0);
  east_geo.alt_m = 0.0;
  const Ent t{"tgt-001", v1::ENTITY_KIND_GROUND_TARGET, v1::SIDE_RED, east_geo, {0.0, 0.0, 0.0}, 0.0};

  // 1) NaN 조준점 FPV 발사 → invalid_aim_point 거부, 잔량 유지
  {
    FrameInput in = frame_in(0, {u, t});
    in.strike_cmds.push_back(strike_point("uav-001", "fpv1", {nan, kOrigin.lon_deg, 0.0}));
    const auto o = ps.step(in);
    const auto s = strikes(o, "uav-001");
    check(!s.empty() && s.back()->state() == v1::STRIKE_STATE_REJECTED && s.back()->reason() == "invalid_aim_point",
          "NaN aim_point rejected");
    check(o.spawned.empty() && ps.loadout("uav-001")[1].count() == 2, "NaN aim_point: no launch");
  }
  // 2) 짐벌 az/el 지향: 동쪽(+90°, 아래 32°)으로 돌리면 동쪽 표적 탐지
  {
    FrameInput in = frame_in(1, {u, t});
    v1::SensorCommand sc;
    sc.set_payload_id("cam1");
    sc.set_enable(true);
    sc.mutable_pointing()->mutable_az_el_deg()->set_x(90.0);
    sc.mutable_pointing()->mutable_az_el_deg()->set_y(-32.0);
    in.sensor_cmds.push_back({"uav-001", sc});
    const auto o = ps.step(in);
    check(detected(o, "uav-001", "tgt-001"), "gimbal az/el detects east target");
  }
  // 3) 짐벌 geo_point 지향: 동쪽 표적 좌표 지정 → 탐지
  {
    FrameInput in = frame_in(2, {u, t});
    v1::SensorCommand sc;
    sc.set_payload_id("cam1");
    sc.set_enable(true);
    auto* gp = sc.mutable_pointing()->mutable_geo_point();
    gp->set_lat_deg(east_geo.lat_deg);
    gp->set_lon_deg(east_geo.lon_deg);
    gp->set_alt_m(0.0);
    in.sensor_cmds.push_back({"uav-001", sc});
    const auto o = ps.step(in);
    check(detected(o, "uav-001", "tgt-001"), "gimbal geo_point detects east target");
  }
  // 4) 짐벌 track_entity 지향: 표적 ID 추적 → 탐지
  {
    FrameInput in = frame_in(3, {u, t});
    v1::SensorCommand sc;
    sc.set_payload_id("cam1");
    sc.set_enable(true);
    sc.mutable_pointing()->set_track_entity("tgt-001");
    in.sensor_cmds.push_back({"uav-001", sc});
    const auto o = ps.step(in);
    check(detected(o, "uav-001", "tgt-001"), "gimbal track_entity detects east target");
  }
}

// TC-PAY-020: 동적 WEZ(MA_WEZ, DEC-119) — 6종 사거리 단조성·방위각 cos 감쇄·고도/속력 민감도·무장별 프로파일
void tc_020() {
  const auto& lib = ProfileLibrary::builtin();
  const std::vector<v1::EntitySpec> specs = {
      spec("uav-001", v1::ENTITY_KIND_UAV,
           {pay("cam0", "camera"), pay("aam1", "aam_short", 2), pay("agm1", "agm_short", 2), pay("fpv1", "fpv", 1)})};
  PayloadSystem ps(lib, specs, nullptr, nullptr);

  auto make_state = [](const std::string& id, double alt_m, double speed_mps, double yaw_deg = 0.0) {
    const double rad = yaw_deg * geo::kDegToRad;
    Ent e{id, v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, {kOrigin.lat_deg, kOrigin.lon_deg, alt_m},
          {speed_mps * std::cos(rad), speed_mps * std::sin(rad), 0.0}, yaw_deg};
    return to_input(e).state;
  };

  auto check_wez_invariants = [](const v1::WeaponEngagementZone& w, const std::string& expect_id,
                                 const std::string& expect_pid, double expect_fov_rad, const char* tag) {
    check(w.wez_id() == expect_id, tag);
    check(w.payload_id() == expect_pid, tag);
    check(w.request_id().empty(), "request_id empty (Gateway assigns deterministic UUID)");
    check(std::isfinite(w.time_to_release_s()) && w.time_to_release_s() >= 0.0, "time_to_release_s >= 0");
    check_near(w.fov_half_angle_rad(), expect_fov_rad, 1e-9, "fov_half_angle_rad");

    const int n = w.range_max_aero_size();
    check(n >= 3, "at least 3 azimuth samples");
    check(w.range_minimum_size() == n && w.range_turn_and_run_size() == n && w.range_prob_intercept_size() == n &&
              w.range_max_guidance_size() == n && w.range_optimal_size() == n,
          "all 6 range curves have same sample count");
    if (n < 3) return;
    check_near(w.range_max_aero(0).azimuth_rad(), -expect_fov_rad, 1e-9, "first sample = -fov");
    check_near(w.range_max_aero(n / 2).azimuth_rad(), 0.0, 1e-9, "center sample = 0");
    check_near(w.range_max_aero(n - 1).azimuth_rad(), expect_fov_rad, 1e-9, "last sample = +fov");

    for (int i = 0; i < n; ++i) {
      const double az = w.range_max_aero(i).azimuth_rad();
      if (i > 0) check(az > w.range_max_aero(i - 1).azimuth_rad(), "azimuth strictly ascending");
      check_near(w.range_minimum(i).azimuth_rad(), az, 1e-12, "min az matches");
      check_near(w.range_turn_and_run(i).azimuth_rad(), az, 1e-12, "nez az matches");
      check_near(w.range_prob_intercept(i).azimuth_rad(), az, 1e-12, "pi az matches");
      check_near(w.range_max_guidance(i).azimuth_rad(), az, 1e-12, "guid az matches");
      check_near(w.range_optimal(i).azimuth_rad(), az, 1e-12, "opt az matches");

      const double rmin = w.range_minimum(i).range_m();
      const double rnez = w.range_turn_and_run(i).range_m();
      const double rpi = w.range_prob_intercept(i).range_m();
      const double ropt = w.range_optimal(i).range_m();
      const double rguid = w.range_max_guidance(i).range_m();
      const double raero = w.range_max_aero(i).range_m();
      check(rmin > 0.0 && rmin <= rnez && rnez <= rpi && rpi <= ropt && ropt <= rguid && rguid <= raero,
            "6-range monotonic: 0 < Rmin <= Rnez <= Rpi <= Ropt <= Rmax_guid <= Rmax_aero");
    }
    // 오프보어사이트 cos 감쇄: 0 rad 최대, ±fov 대칭 감소
    const double center = w.range_max_aero(n / 2).range_m();
    const double left = w.range_max_aero(0).range_m();
    const double right = w.range_max_aero(n - 1).range_m();
    check(center > left && center > right, "off-boresight attenuation reduces range");
    check_near(left, right, 1e-9, "symmetric off-boresight attenuation");
  };

  // 1) 무장별 프로파일 및 6종 사거리 불변식 확인
  const auto st_low = make_state("uav-001", 500.0, 25.0);
  const auto w_aam = ps.compute_wez("uav-001", "aam1", st_low, std::nullopt, 1000, 1);
  const auto w_agm = ps.compute_wez("uav-001", "agm1", st_low, std::nullopt, 1000, 1);
  const auto w_fpv = ps.compute_wez("uav-001", "fpv1", st_low, std::nullopt, 1000, 1);
  check(w_aam.has_value() && w_agm.has_value() && w_fpv.has_value(), "compute_wez returns value for weapon stations");
  check(!ps.compute_wez("uav-001", "cam0", st_low).has_value(), "camera station returns nullopt");
  check(!ps.compute_wez("uav-999", "aam1", st_low).has_value(), "unknown entity returns nullopt");
  check(!ps.compute_wez("uav-001", "nope", st_low).has_value(), "unknown payload returns nullopt");

  if (w_aam && w_agm && w_fpv) {
    check_wez_invariants(*w_aam, "wez-uav-001-aam1", "aam1", 45.0 * geo::kDegToRad, "aam_short invariants");
    check_wez_invariants(*w_agm, "wez-uav-001-agm1", "agm1", 45.0 * geo::kDegToRad, "agm_short invariants");
    check_wez_invariants(*w_fpv, "wez-uav-001-fpv1", "fpv1", 180.0 * geo::kDegToRad, "fpv invariants");
    const int mid = w_aam->range_max_aero_size() / 2;
    check(w_aam->range_max_aero(mid).range_m() > w_agm->range_max_aero(mid).range_m(), "aam Rmax > agm Rmax");
    check(w_agm->range_max_aero(mid).range_m() > w_fpv->range_max_aero(mid).range_m(), "agm Rmax > fpv Rmax");
    check(w_fpv->range_max_guidance(mid).range_m() < w_fpv->range_max_aero(mid).range_m(),
          "fpv guidance range bounded below aero max");
  }

  // 2) 고도 상승 시 사거리 확장 (aam/agm/fpv 모두)
  const auto st_hi_alt = make_state("uav-001", 5000.0, 25.0);
  for (const char* pid : {"aam1", "agm1", "fpv1"}) {
    const auto lo = ps.compute_wez("uav-001", pid, st_low);
    const auto hi = ps.compute_wez("uav-001", pid, st_hi_alt);
    check(lo && hi, "alt sensitivity valid");
    if (lo && hi) {
      const int mid = lo->range_max_aero_size() / 2;
      check(hi->range_max_aero(mid).range_m() > lo->range_max_aero(mid).range_m(), "higher alt expands Rmax_aero");
      check(hi->range_optimal(mid).range_m() > lo->range_optimal(mid).range_m(), "higher alt expands Ropt");
      check(hi->range_turn_and_run(mid).range_m() > lo->range_turn_and_run(mid).range_m(), "higher alt expands Rnez");
    }
  }

  // 3) 기체 속력 증가 시 사거리 확장 (aam/agm/fpv 모두)
  const auto st_fast = make_state("uav-001", 500.0, 120.0);
  for (const char* pid : {"aam1", "agm1", "fpv1"}) {
    const auto slow = ps.compute_wez("uav-001", pid, st_low);
    const auto fast = ps.compute_wez("uav-001", pid, st_fast);
    check(slow && fast, "speed sensitivity valid");
    if (slow && fast) {
      const int mid = slow->range_max_aero_size() / 2;
      check(fast->range_max_aero(mid).range_m() > slow->range_max_aero(mid).range_m(), "higher speed expands Rmax_aero");
      check(fast->range_optimal(mid).range_m() > slow->range_optimal(mid).range_m(), "higher speed expands Ropt");
      check(fast->range_turn_and_run(mid).range_m() > slow->range_turn_and_run(mid).range_m(),
            "higher speed expands Rnez");
    }
  }

  // 4) 선택적 표적 정보: 정면 접근 > 이탈 사거리, 원거리 표적 time_to_release_s > 0, 사거리 내 표적 = 0
  const auto st_mid = make_state("uav-001", 2000.0, 80.0, 0.0);
  const WezTargetInput head_on{"tgt-a", at(Geo{kOrigin.lat_deg, kOrigin.lon_deg, 2000.0}, 0.0, 12000.0), {-60.0, 0.0, 0.0}};
  const WezTargetInput fleeing{"tgt-a", at(Geo{kOrigin.lat_deg, kOrigin.lon_deg, 2000.0}, 0.0, 12000.0), {+60.0, 0.0, 0.0}};
  const WezTargetInput in_range{"tgt-a", at(Geo{kOrigin.lat_deg, kOrigin.lon_deg, 2000.0}, 0.0, 3000.0), {0.0, 0.0, 0.0}};
  const auto w_head = ps.compute_wez("uav-001", "aam1", st_mid, head_on);
  const auto w_flee = ps.compute_wez("uav-001", "aam1", st_mid, fleeing);
  const auto w_close = ps.compute_wez("uav-001", "aam1", st_mid, in_range);
  check(w_head && w_flee && w_close, "target WEZ computed");
  if (w_head && w_flee && w_close) {
    const int mid = w_head->range_max_aero_size() / 2;
    check(w_head->target_id() == "tgt-a", "target_id populated");
    check(w_head->range_max_aero(mid).range_m() > w_flee->range_max_aero(mid).range_m(),
          "head-on target increases Rmax_aero vs fleeing");
    check(w_head->time_to_release_s() > 0.0 && std::isfinite(w_head->time_to_release_s()),
          "distant target has positive finite time_to_release_s");
    check_near(w_close->time_to_release_s(), 0.0, 1e-12, "in-range target has time_to_release_s == 0");
  }
}

// TC-PAY-021: StrikeActivity.time_to_impact_s 발사 직후·비행 중 1 Hz 감소 보고 및 WEZ 주기/잔량변화 발행 (DEC-119, DEC-124)
void tc_021() {
  auto run_once = [](bool verify) {
    const std::vector<v1::EntitySpec> sp = {
        spec("uav-001", v1::ENTITY_KIND_UAV,
             {pay("agm1", "agm_short", 2), pay("fpv1", "fpv", 1),
              pay("aam1", "aam_short", 1, {{"max_g", 0.5}, {"max_flight_time_s", 3.0}})}),
        spec("gnd-001", v1::ENTITY_KIND_GROUND_TARGET),
        spec("air-001", v1::ENTITY_KIND_AIR_TARGET)};
    PayloadSystem ps(ProfileLibrary::builtin(), sp, nullptr, nullptr);
    Geo start = kOrigin;
    start.alt_m = 600.0;
    Geo gpos = at(start, 0.0, 2800.0);
    gpos.alt_m = 0.0;
    Geo apos = at(start, 20.0, 2500.0, 100.0);

    std::vector<Ent> ents = {
        {"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, start, {25.0, 0.0, 0.0}},
        {"gnd-001", v1::ENTITY_KIND_GROUND_TARGET, v1::SIDE_RED, gpos, {0.0, 0.0, 0.0}},
        {"air-001", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, apos, {0.0, 200.0, 0.0}},
    };

    std::vector<std::uint64_t> wez_frames_agm;
    std::vector<std::uint64_t> wez_frames_fpv;
    std::vector<std::pair<std::uint64_t, double>> agm_tti;
    bool agm_impact_seen = false, agm_impact_has_tti = false;
    bool aam_missed_seen = false, aam_missed_has_tti = false;
    bool reject_seen = false, reject_has_tti = false;
    std::string acc;

    for (std::uint64_t f = 0; f < 800; ++f) {
      FrameInput in = frame_in(f, ents);
      // 프레임 10(0.2 s): agm1 1발 발사 (잔량 2→1)
      if (f == 10) in.strike_cmds.push_back(strike_target("uav-001", "agm1", "gnd-001"));
      // 프레임 20(0.4 s): aam1 1발 발사 (잔량 1→0, 3 s 뒤 MISSED 만료 예정)
      if (f == 20) in.strike_cmds.push_back(strike_target("uav-001", "aam1", "air-001"));
      // 프레임 30(0.6 s): 잔량 0인 aam1 재발사 → REJECTED(no_stores)
      if (f == 30) in.strike_cmds.push_back(strike_target("uav-001", "aam1", "air-001"));
      // 프레임 120(2.4 s): fpv1 1발 발사 (잔량 1→0)
      if (f == 120) in.strike_cmds.push_back(strike_point("uav-001", "fpv1", gpos));

      const auto o = ps.step(in);
      if (const auto* ob = find_ob(o, "uav-001")) {
        for (const auto& w : ob->wez) {
          acc += serialize(w);
          if (w.payload_id() == "agm1") wez_frames_agm.push_back(f);
          if (w.payload_id() == "fpv1") wez_frames_fpv.push_back(f);
          if (verify) {
            // aam1은 프레임 20 발사 후 잔량 0 → 프레임 20 이후 WEZ 미발행
            if (f >= 20) check(w.payload_id() != "aam1", "aam1 count 0: no WEZ");
            // fpv1은 프레임 120 발사 후 잔량 0 → 프레임 120 이후 WEZ 미발행
            if (f >= 120) check(w.payload_id() != "fpv1", "fpv1 count 0: no WEZ");
          }
        }
        for (const auto& sa : ob->strike_activity) {
          acc += serialize(sa);
          if (sa.payload_id() == "agm1") {
            if (sa.state() == v1::STRIKE_STATE_LAUNCHED) {
              if (verify) {
                check(sa.has_time_to_impact_s(), "agm LAUNCHED has time_to_impact_s");
                check(std::isfinite(sa.time_to_impact_s()) && sa.time_to_impact_s() >= 0.0,
                      "agm time_to_impact_s finite >= 0");
              }
              agm_tti.emplace_back(sa.header().sim_time_us(), sa.time_to_impact_s());
            } else if (sa.state() == v1::STRIKE_STATE_IMPACT) {
              agm_impact_seen = true;
              agm_impact_has_tti = sa.has_time_to_impact_s();
            }
          } else if (sa.payload_id() == "aam1") {
            if (sa.state() == v1::STRIKE_STATE_MISSED) {
              aam_missed_seen = true;
              aam_missed_has_tti = sa.has_time_to_impact_s();
            } else if (sa.state() == v1::STRIKE_STATE_REJECTED) {
              reject_seen = true;
              reject_has_tti = sa.has_time_to_impact_s();
            }
          }
        }
      }
      for (auto& e : ents) {
        if (std::find(o.killed.begin(), o.killed.end(), e.id) != o.killed.end()) e.alive = false;
        e.pos = offset(e.pos, kDt * e.vel);
      }
    }

    if (verify) {
      // agm1 WEZ: 프레임 0(초기/1Hz), 10(잔량 변화 2→1), 20(aam 발사 로드아웃 변화), 50(1Hz), 100(2Hz), 120(fpv 발사)...
      check(!wez_frames_agm.empty() && wez_frames_agm.front() == 0, "WEZ emitted on frame 0");
      check(std::find(wez_frames_agm.begin(), wez_frames_agm.end(), 10) != wez_frames_agm.end(),
            "WEZ emitted on store count change (2->1)");
      check(std::find(wez_frames_agm.begin(), wez_frames_agm.end(), 50) != wez_frames_agm.end(),
            "WEZ emitted at 1 Hz (frame 50)");
      check(std::find(wez_frames_agm.begin(), wez_frames_agm.end(), 100) != wez_frames_agm.end(),
            "WEZ emitted at 2 Hz (frame 100)");
      check(!wez_frames_fpv.empty() && wez_frames_fpv.back() < 120, "fpv WEZ stops when count becomes 0");

      // agm1 StrikeActivity.time_to_impact_s: 발사 직후 + 비행 중 1 Hz 보고(최소 4회 이상), 단조 감소
      check(agm_tti.size() >= 4, "agm LAUNCHED + 1 Hz in-flight TTI reports");
      for (std::size_t i = 1; i < agm_tti.size(); ++i) {
        check(agm_tti[i].first - agm_tti[i - 1].first == 1'000'000, "1 Hz sim-time spacing for in-flight TTI");
        check(agm_tti[i].second < agm_tti[i - 1].second, "time_to_impact_s decreases monotonically during approach");
      }
      check(agm_impact_seen && !agm_impact_has_tti, "IMPACT omits time_to_impact_s");
      check(aam_missed_seen && !aam_missed_has_tti, "MISSED omits time_to_impact_s");
      check(reject_seen && !reject_has_tti, "REJECTED omits time_to_impact_s");
    }
    return acc;
  };

  const std::string a = run_once(true);
  const std::string b = run_once(false);
  check(!a.empty() && a == b, "WEZ and StrikeActivity TTI deterministic across runs");
}

// TC-PAY-022: WEZ range_max_guidance 상한 계약 정합 및 무장 항력 ISA 밀도비 반영 (IMP-PAY-012, DEC-119, DEC-133)
void tc_022() {
  const auto& lib = ProfileLibrary::builtin();
  const std::vector<v1::EntitySpec> sp = {
      spec("uav-001", v1::ENTITY_KIND_UAV,
           {pay("aam1", "aam_short", 2), pay("agm1", "agm_short", 2), pay("fpv1", "fpv", 2)}),
      spec("air-001", v1::ENTITY_KIND_AIR_TARGET),
      spec("gnd-001", v1::ENTITY_KIND_GROUND_TARGET)};
  PayloadSystem ps(lib, sp, nullptr, nullptr);

  auto make_state = [](const std::string& id, double alt_m, double speed_mps) {
    Ent e{id, v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, {kOrigin.lat_deg, kOrigin.lon_deg, alt_m}, {speed_mps, 0.0, 0.0}, 0.0};
    return to_input(e).state;
  };

  // 1) 고고도(5000 m)·고속(120 m/s)에서도 모든 방위 샘플의 range_max_guidance <= min(max_range_m, lock_range_m)
  const auto st_hi = make_state("uav-001", 5000.0, 120.0);
  struct ExpectCap {
    const char* pid;
    double cap_m;
  };
  for (const ExpectCap ec : {ExpectCap{"aam1", 8000.0}, ExpectCap{"agm1", 6000.0}, ExpectCap{"fpv1", 3000.0}}) {
    const auto w = ps.compute_wez("uav-001", ec.pid, st_hi, std::nullopt, 1000, 1);
    check(w.has_value(), "high-alt WEZ present");
    if (!w) continue;
    const int n = w->range_max_guidance_size();
    check(n == 5, "5 azimuth samples");
    for (int i = 0; i < n; ++i) {
      const double rmin = w->range_minimum(i).range_m();
      const double rnez = w->range_turn_and_run(i).range_m();
      const double rpi = w->range_prob_intercept(i).range_m();
      const double ropt = w->range_optimal(i).range_m();
      const double rguid = w->range_max_guidance(i).range_m();
      const double raero = w->range_max_aero(i).range_m();
      check(rguid <= ec.cap_m + 1e-9, "range_max_guidance <= min(max_range_m, lock_range_m)");
      check(rmin > 0.0 && rmin <= rnez && rnez <= rpi && rpi <= ropt && ropt <= rguid && rguid <= raero,
            "6-range monotonic at high alt");
    }
    const int mid = n / 2;
    check(w->range_max_aero(mid).range_m() > ec.cap_m, "Rmax_aero exceeds cap at high alt");
    check_near(w->range_max_guidance(mid).range_m(), ec.cap_m, 1e-6, "center Rmax_guidance hits lock_cap");
  }

  // 2) on_strike_cmd와 WEZ range_max_guidance 정합: r_guid 내부는 LAUNCHED, lock_cap 밖은 REJECTED
  {
    const Geo u_pos{kOrigin.lat_deg, kOrigin.lon_deg, 5000.0};
    const auto w_aam = ps.compute_wez("uav-001", "aam1", st_hi);
    const double r_guid = w_aam->range_max_guidance(w_aam->range_max_guidance_size() / 2).range_m();
    // 2a) r_guid - 20 m: LAUNCHED
    const Geo t_in = at(u_pos, 0.0, r_guid - 20.0);
    std::vector<Ent> ents_in = {
        {"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, u_pos, {120.0, 0.0, 0.0}, 0.0},
        {"air-001", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, t_in, {0.0, 0.0, 0.0}, 0.0},
    };
    FrameInput f_in = frame_in(0, ents_in);
    f_in.strike_cmds.push_back(strike_target("uav-001", "aam1", "air-001"));
    const auto o_in = ps.step(f_in);
    const auto* ob_in = find_ob(o_in, "uav-001");
    check(ob_in && !ob_in->strike_activity.empty() &&
              ob_in->strike_activity[0].state() == v1::STRIKE_STATE_LAUNCHED,
          "target inside range_max_guidance launches");

    // 2b) lock_cap + 100 m (Rmax_aero 내부이지만 lock_cap 초과): REJECTED
    ps.reset();
    const Geo t_out = at(u_pos, 0.0, r_guid + 100.0);
    std::vector<Ent> ents_out = {
        {"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, u_pos, {120.0, 0.0, 0.0}, 0.0},
        {"air-001", v1::ENTITY_KIND_AIR_TARGET, v1::SIDE_RED, t_out, {0.0, 0.0, 0.0}, 0.0},
    };
    FrameInput f_out = frame_in(0, ents_out);
    f_out.strike_cmds.push_back(strike_target("uav-001", "aam1", "air-001"));
    const auto o_out = ps.step(f_out);
    const auto* ob_out = find_ob(o_out, "uav-001");
    check(ob_out && !ob_out->strike_activity.empty() &&
              ob_out->strike_activity[0].state() == v1::STRIKE_STATE_REJECTED,
          "target beyond lock_cap rejected");
  }

  // 3) 무장 항력 ISA 밀도비(DEC-133): 고고도(5000 m)에서 연소 후 항력 감속이 저고도(200 m)보다 작고 도달 거리가 길다
  {
    const ParamMap m = lib.resolve(pay("aam1", "aam_short", 1));
    const WeaponParams wp = WeaponParams::from(WeaponType::kAam, m);
    const double v0 = 400.0;
    const auto run_coast = [&](double alt_m) {
      WeaponState s;
      s.pos = {kOrigin.lat_deg, kOrigin.lon_deg, alt_m};
      s.vel_ned = {v0, 0.0, 0.0};
      s.t_flight_s = wp.burn_time_s + 0.1;  // 연소 종료 후 순수 항력·중력 구간
      s.coordinate_mode = true;
      const GuidanceTarget no_tgt{};
      for (int i = 0; i < 250; ++i) {  // 5.0 s (자유 낙하 122.6 m < 200 m)
        advance_weapon(WeaponType::kAam, wp, s, no_tgt, kDt, nullptr, 0.005);
      }
      const Vec3 d = ned_between({kOrigin.lat_deg, kOrigin.lon_deg, alt_m}, s.pos);
      return std::pair<double, double>{s.vel_ned.x, d.x};
    };
    const auto [vx_low, dx_low] = run_coast(200.0);
    const auto [vx_hi, dx_hi] = run_coast(5000.0);
    check(vx_hi > vx_low + 8.0, "higher altitude retains significantly higher speed under ISA drag");
    check(dx_hi > dx_low + 20.0, "higher altitude flies farther under ISA drag");
    // 1스텝(0.005 s) 초기 감속비 정밀 검증: Δvx(5000 m) / Δvx(10 m) ≈ σ(5000) / σ(10)
    WeaponState s0, s5;
    s0.pos = {kOrigin.lat_deg, kOrigin.lon_deg, 10.0};
    s5.pos = {kOrigin.lat_deg, kOrigin.lon_deg, 5000.0};
    s0.vel_ned = s5.vel_ned = {v0, 0.0, 0.0};
    s0.t_flight_s = s5.t_flight_s = wp.burn_time_s + 1.0;
    const GuidanceTarget no_tgt{};
    advance_weapon(WeaponType::kAam, wp, s0, no_tgt, 0.005, nullptr, 0.005);
    advance_weapon(WeaponType::kAam, wp, s5, no_tgt, 0.005, nullptr, 0.005);
    const double dv0 = v0 - s0.vel_ned.x;
    const double dv5 = v0 - s5.vel_ned.x;
    const double sigma_10 = std::pow(1.0 - 2.25577e-5 * 10.0, 4.25588);
    const double sigma_5000 = std::pow(1.0 - 2.25577e-5 * 5000.0, 4.25588);
    check_near(dv5 / dv0, sigma_5000 / sigma_10, 1e-3, "drag deceleration ratio matches DEC-133 ISA sigma(5000 m)");
  }
}

// TC-PAY-023: 모기 발사 독립 FPV 예약 슬롯 deploy, 외부 탄두 근접신관·지면충돌·만료·reset 검증 (IMP-PAY-013, DEC-138)
void tc_023() {
  v1::PayloadSpec bay = pay("bay1", "fpv", 2, {
                                                  {"arm_time_s", 0.1},
                                                  {"proximity_m", 3.0},
                                                  {"lethal_radius_m", 10.0},
                                                  {"max_flight_time_s", 0.5},
                                              });
  bay.mutable_deployed_autonomy()->set_ma_plugin("waypoint");

  auto make_slot = [](const char* id) {
    v1::EntitySpec s;
    s.set_id(id);
    s.set_kind(v1::ENTITY_KIND_FPV);
    s.set_side(v1::SIDE_BLUE);
    s.set_stowed(true);
    s.set_carrier_entity("uav-001");
    s.set_carrier_payload_id("bay1");
    return s;
  };
  const std::vector<v1::EntitySpec> specs = {
      spec("uav-001", v1::ENTITY_KIND_UAV, {bay}),
      // 역순으로 넣어 ID 순 정렬 결정론을 함께 확인한다
      make_slot("wpn-uav-001-02"),
      make_slot("wpn-uav-001-01"),
      spec("tgt-001", v1::ENTITY_KIND_GROUND_TARGET),
      spec("tgt-002", v1::ENTITY_KIND_GROUND_TARGET),
  };

  PayloadSystem ps(ProfileLibrary::builtin(), specs, nullptr, nullptr);
  const Geo tgt1_pos = at(kOrigin, 0.0, 300.0, -1000.0);  // alt 0 m
  const Geo tgt2_pos = at(tgt1_pos, 90.0, 5.0);           // 5 m 옆 (lethal_radius 10 m 안)
  Ent uav{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin, {25.0, 0.0, 0.0}, 0.0};
  Ent tgt1{"tgt-001", v1::ENTITY_KIND_GROUND_TARGET, v1::SIDE_RED, tgt1_pos};
  Ent tgt2{"tgt-002", v1::ENTITY_KIND_GROUND_TARGET, v1::SIDE_RED, tgt2_pos};

  // 1) 1번 예약 슬롯 발사: deployed 반환, owns=false, is_armed_external=true, Launch+Spawn+StrikeActivity(LAUNCHED)
  FrameInput in0 = frame_in(0, {uav, tgt1, tgt2});
  in0.strike_cmds.push_back(strike_target("uav-001", "bay1", "tgt-001"));
  const auto o0 = ps.step(in0);
  check(o0.deployed.size() == 1 && o0.deployed[0].entity_id == "wpn-uav-001-01", "first reserved slot deployed");
  check(o0.deployed[0].target_id == "tgt-001" && !o0.deployed[0].aim_point.has_value(), "deploy carries target_id");
  check(o0.weapons.empty() && o0.spawned.empty(), "external FPV not in internal weapons/spawned");
  check(!ps.owns("wpn-uav-001-01") && ps.is_armed_external("wpn-uav-001-01"), "owns=false, armed_external=true");
  check(events_of(o0, "launch").size() == 1 && events_of(o0, "spawn").size() == 1, "launch and spawn events emitted");
  const auto s0 = strikes(o0, "uav-001");
  check(!s0.empty() && s0.back()->state() == v1::STRIKE_STATE_LAUNCHED && s0.back()->has_time_to_impact_s(),
        "LAUNCHED with initial TTI");
  check(ps.loadout("uav-001")[0].count() == 1, "store count decremented to 1");

  // 2) arm_time_s(0.1 s) 전에는 표적 1 m 이내 통과해도 폭파하지 않는다
  Ent fpv1{"wpn-uav-001-01", v1::ENTITY_KIND_FPV, v1::SIDE_BLUE, at(tgt1_pos, 0.0, 1.0), {25.0, 0.0, 0.0}};
  auto ext_early = ps.step_external_warheads({to_input(uav), to_input(fpv1), to_input(tgt1), to_input(tgt2)}, {},
                                             20000, 0, 0.02);
  check(ext_early.events.empty() && ext_early.killed.empty() && ps.is_armed_external("wpn-uav-001-01"),
        "no proximity detonation before arm_time_s");

  // 3) arm_time_s 경과 후 근접신관(<= 3 m) 폭파 → ImpactEvent + KillEvent 2건 + StrikeActivity(IMPACT, proximity)
  for (int k = 1; k <= 4; ++k) {
    Ent away = fpv1;
    away.pos = at(tgt1_pos, 180.0, 50.0);
    auto ek = ps.step_external_warheads({to_input(uav), to_input(away), to_input(tgt1), to_input(tgt2)}, {},
                                        static_cast<std::uint64_t>((k + 1) * 20000), static_cast<std::uint64_t>(k), 0.02);
    check(ek.killed.empty(), "still flying away from target");
  }
  fpv1.pos = at(tgt1_pos, 0.0, 1.5);
  auto ext_hit = ps.step_external_warheads({to_input(uav), to_input(fpv1), to_input(tgt1), to_input(tgt2)}, {},
                                           120000, 5, 0.02);
  check(!ps.is_armed_external("wpn-uav-001-01"), "disarmed after proximity impact");
  check(events_of(ext_hit, "impact").size() == 1 && events_of(ext_hit, "kill").size() == 2,
        "impact + 2 kill events for lethal radius targets");
  const auto sh = strikes(ext_hit, "uav-001");
  check(!sh.empty() && sh.back()->state() == v1::STRIKE_STATE_IMPACT && sh.back()->reason() == "proximity",
        "StrikeActivity IMPACT proximity");
  check(std::find(ext_hit.killed.begin(), ext_hit.killed.end(), "wpn-uav-001-01") != ext_hit.killed.end() &&
            std::find(ext_hit.killed.begin(), ext_hit.killed.end(), "tgt-001") != ext_hit.killed.end() &&
            std::find(ext_hit.killed.begin(), ext_hit.killed.end(), "tgt-002") != ext_hit.killed.end(),
        "killed includes FPV self + targets in lethal radius");

  // 4) 2번 예약 슬롯 aim_point 발사 후 비행시간(0.5 s) 초과 만료 → StrikeActivity(MISSED, expired) + FPV self killed
  FrameInput in1 = frame_in(6, {uav});
  in1.strike_cmds.push_back(strike_point("uav-001", "bay1", tgt1_pos));
  const auto o1 = ps.step(in1);
  check(o1.deployed.size() == 1 && o1.deployed[0].entity_id == "wpn-uav-001-02" && o1.deployed[0].aim_point.has_value(),
        "second reserved slot deployed with aim_point");
  Ent fpv2{"wpn-uav-001-02", v1::ENTITY_KIND_FPV, v1::SIDE_BLUE, at(kOrigin, 90.0, 100.0), {20.0, 0.0, 0.0}};
  bool expired = false;
  for (int k = 0; k < 30; ++k) {
    auto eo = ps.step_external_warheads({to_input(uav), to_input(fpv2)}, {},
                                        static_cast<std::uint64_t>((7 + k) * 20000), static_cast<std::uint64_t>(6 + k), 0.02);
    if (!eo.killed.empty()) {
      const auto se = strikes(eo, "uav-001");
      expired = !se.empty() && se.back()->state() == v1::STRIKE_STATE_MISSED && se.back()->reason() == "expired" &&
                eo.killed == std::vector<std::string>{"wpn-uav-001-02"};
      break;
    }
  }
  check(expired && !ps.is_armed_external("wpn-uav-001-02"), "external FPV expires with MISSED(expired)");

  // 5) reset() 복원 + arm_time_s 후 지면 충돌 폭파(ground_impacts)
  ps.reset();
  check(ps.loadout("uav-001")[0].count() == 2, "reset restores store count");
  FrameInput in2 = frame_in(0, {uav, tgt1, tgt2});
  in2.strike_cmds.push_back(strike_point("uav-001", "bay1", tgt1_pos));
  const auto o2 = ps.step(in2);
  check(o2.deployed.size() == 1 && o2.deployed[0].entity_id == "wpn-uav-001-01", "reset restores reserved slot queue");
  Ent fpv_g{"wpn-uav-001-01", v1::ENTITY_KIND_FPV, v1::SIDE_BLUE, at(tgt1_pos, 180.0, 50.0, 50.0), {20.0, 0.0, 5.0}};
  for (int k = 0; k < 5; ++k) {
    (void)ps.step_external_warheads({to_input(uav), to_input(fpv_g), to_input(tgt1)}, {},
                                    static_cast<std::uint64_t>((k + 1) * 20000), static_cast<std::uint64_t>(k), 0.02);
  }
  fpv_g.pos = tgt1_pos;
  auto ext_g = ps.step_external_warheads({to_input(uav), to_input(fpv_g), to_input(tgt1)},
                                         {GroundImpact{"wpn-uav-001-01", tgt1_pos, 115000}}, 120000, 5, 0.02);
  const auto sg = strikes(ext_g, "uav-001");
  check(!sg.empty() && sg.back()->state() == v1::STRIKE_STATE_IMPACT && sg.back()->reason() == "ground",
        "ground impact after arm_time_s emits IMPACT(ground)");
  check(events_of(ext_g, "impact").size() == 1 && events_of(ext_g, "kill").size() == 1,
        "ground impact emits ImpactEvent + KillEvent");
}

// TC-PAY-024: M61A1 20mm 기관포(gun_20mm) 프로파일·WEZ·범위/FOV 판정·즉시/누적 피해·탄약 511발·리셋 (IMP-PAY-014)
void tc_024() {
  const auto& lib = ProfileLibrary::builtin();
  check(lib.has("gun_20mm", "m61a1"), "builtin gun_20mm/m61a1 exists");

  // 1) 기본 즉시 격추(damage_per_burst=1.0), FOV 반각 2도(seeker_fov_deg=4.0), 탄약 511발
  auto gun_p = pay("gun0", "gun_20mm", 511);
  gun_p.set_profile("m61a1");
  auto f16_spec = spec("f16-b", v1::ENTITY_KIND_UAV, {gun_p});
  auto tgt_spec = spec("f16-r", v1::ENTITY_KIND_UAV);
  PayloadSystem ps(lib, {f16_spec, tgt_spec}, nullptr, nullptr);

  Ent f16{"f16-b", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, kOrigin, {220.0, 0.0, 0.0}, 0.0};
  const auto st_f16 = to_input(f16).state;
  const auto wez = ps.compute_wez("f16-b", "gun0", st_f16, std::nullopt, 1000, 1);
  check(wez.has_value(), "gun_20mm compute_wez returns value");
  if (wez) {
    check_near(wez->fov_half_angle_rad(), 2.0 * geo::kDegToRad, 1e-9, "gun_20mm default fov_half = 2 deg");
    const int mid = wez->range_max_aero_size() / 2;
    check_near(wez->range_max_aero(mid).range_m(), 914.4, 1e-6, "gun_20mm Rmax = 914.4 m");
    check(wez->range_minimum(mid).range_m() > 0.0 &&
              wez->range_minimum(mid).range_m() <= wez->range_max_guidance(mid).range_m(),
          "gun_20mm WEZ monotonic");
  }

  // 최소 사거리 미만(100 m) / 최대 사거리 초과(1000 m) / FOV 밖(3 deg > 2 deg) 거부
  for (const auto& [az_deg, dist_m, expect_reason] : std::vector<std::tuple<double, double, const char*>>{
           {0.0, 100.0, "out_of_range"},
           {0.0, 1000.0, "out_of_range"},
           {3.0, 500.0, "lock_failed"}}) {
    Ent tgt{"f16-r", v1::ENTITY_KIND_UAV, v1::SIDE_RED, at(kOrigin, az_deg, dist_m), {200.0, 0.0, 0.0}, 0.0};
    FrameInput in = frame_in(0, {f16, tgt});
    in.strike_cmds.push_back(strike_target("f16-b", "gun0", "f16-r"));
    const auto out = ps.step(in);
    const auto sa = strikes(out, "f16-b");
    check(sa.size() == 1 && sa[0]->state() == v1::STRIKE_STATE_REJECTED && sa[0]->reason() == expect_reason,
          "gun_20mm out of WEZ rejected");
    check(ps.loadout("f16-b")[0].count() == 511, "rejected gun burst preserves 511 rounds");
  }

  // WEZ 내(500 m, 정면 0 deg) 발사 → 즉시 격추, 탄약 511 -> 501
  Ent tgt_ok{"f16-r", v1::ENTITY_KIND_UAV, v1::SIDE_RED, at(kOrigin, 0.0, 500.0), {200.0, 0.0, 0.0}, 0.0};
  {
    FrameInput in = frame_in(1, {f16, tgt_ok});
    in.strike_cmds.push_back(strike_target("f16-b", "gun0", "f16-r"));
    const auto out = ps.step(in);
    check(out.killed.size() == 1 && out.killed[0] == "f16-r", "gun_20mm instant kill inside WEZ");
    check(events_of(out, "launch").size() == 1 && events_of(out, "impact").size() == 1 &&
              events_of(out, "kill").size() == 1,
          "gun_20mm emits launch, impact, kill");
    check(ps.loadout("f16-b")[0].count() == 501, "gun_20mm deducts 10 rounds per burst");
  }

  // 2) FOV 반각 5도(seeker_fov_deg=10.0) + 누적 피해(damage_per_burst=0.4 -> 3회 명중 시 격추)
  auto gun_cum = pay("gun0", "gun_20mm", 511, {{"seeker_fov_deg", 10.0}, {"damage_per_burst", 0.4}});
  gun_cum.set_profile("m61a1");
  auto f16_cum = spec("f16-b", v1::ENTITY_KIND_UAV, {gun_cum});
  PayloadSystem ps_cum(lib, {f16_cum, tgt_spec}, nullptr, nullptr);
  Ent tgt_4deg{"f16-r", v1::ENTITY_KIND_UAV, v1::SIDE_RED, at(kOrigin, 4.0, 500.0), {200.0, 0.0, 0.0}, 0.0};
  for (int shot = 1; shot <= 3; ++shot) {
    FrameInput in = frame_in(static_cast<std::uint64_t>(shot), {f16, tgt_4deg});
    in.strike_cmds.push_back(strike_target("f16-b", "gun0", "f16-r"));
    const auto out = ps_cum.step(in);
    if (shot < 3) {
      check(out.killed.empty(), "gun_20mm cumulative damage below 1.0 does not kill yet");
    } else {
      check(out.killed.size() == 1 && out.killed[0] == "f16-r", "gun_20mm 3rd burst kills target");
    }
  }
  ps_cum.reset();
  check(ps_cum.loadout("f16-b")[0].count() == 511, "gun_20mm reset restores 511 rounds");
}

// TC-PAY-025: BVR 중거리 공대공 미사일(aam_bvr) 프로파일 로드·MA_WEZ 6대 사거리 단조성·비행/탄착 (IMP-PAY-015)
// 공개 학술 일반값 근거: Shaw (1985); Dantas et al. (2021, arXiv:2111.04474), DEC-019/DEC-114.
void tc_025() {
  const auto& lib = ProfileLibrary::builtin();
  check(lib.has("aam_bvr", "aam_bvr_generic"), "builtin aam_bvr/aam_bvr_generic exists");

  auto bvr_p = pay("bvr0", "aam_bvr", 4);
  bvr_p.set_profile("aam_bvr_generic");
  auto shooter_spec = spec("f16-b", v1::ENTITY_KIND_UAV, {bvr_p});
  auto tgt_spec = spec("f16-r", v1::ENTITY_KIND_UAV);
  PayloadSystem ps(lib, {shooter_spec, tgt_spec}, nullptr, nullptr);

  // 1) 고고도(6000 m)·순항(250 m/s)에서 MA_WEZ 6대 사거리 단조성 검증
  Geo hi_origin = kOrigin;
  hi_origin.alt_m = 6000.0;
  Ent shooter{"f16-b", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, hi_origin, {250.0, 0.0, 0.0}, 0.0};
  const auto st_shooter = to_input(shooter).state;
  const auto wez = ps.compute_wez("f16-b", "bvr0", st_shooter, std::nullopt, 1000, 1);
  check(wez.has_value(), "aam_bvr compute_wez returns value");
  if (wez) {
    check_near(wez->fov_half_angle_rad(), 60.0 * geo::kDegToRad, 1e-9, "aam_bvr fov_half = 60 deg");
    check(wez->range_max_aero_size() == 5, "aam_bvr WEZ has 5 azimuth samples");
    const int mid = wez->range_max_aero_size() / 2;
    const double r_min = wez->range_minimum(mid).range_m();
    const double r_tr = wez->range_turn_and_run(mid).range_m();
    const double r_pi = wez->range_prob_intercept(mid).range_m();
    const double r_opt = wez->range_optimal(mid).range_m();
    const double r_guid = wez->range_max_guidance(mid).range_m();
    const double r_aero = wez->range_max_aero(mid).range_m();
    check(r_min > 1500.0 && r_min < r_tr, "aam_bvr R_min < R_tr");
    check(r_tr < r_pi && r_pi <= r_opt, "aam_bvr R_tr < R_pi <= R_opt");
    check(r_opt <= r_guid && r_guid <= r_aero, "aam_bvr R_opt <= R_guid <= R_aero");
    check(r_guid <= 50000.0 + 1e-6 && r_aero >= 50000.0, "aam_bvr R_guid capped at 50 km and R_aero >= 50 km");
  }

  // 2) 최대 사거리 초과(55 km) 거부
  Ent tgt_far{"f16-r", v1::ENTITY_KIND_UAV, v1::SIDE_RED, at(hi_origin, 0.0, 55000.0), {-200.0, 0.0, 0.0}, 180.0};
  {
    FrameInput in = frame_in(0, {shooter, tgt_far});
    in.strike_cmds.push_back(strike_target("f16-b", "bvr0", "f16-r"));
    const auto out = ps.step(in);
    const auto sa = strikes(out, "f16-b");
    check(sa.size() == 1 && sa[0]->state() == v1::STRIKE_STATE_REJECTED && sa[0]->reason() == "out_of_range",
          "aam_bvr rejects 55 km target as out_of_range");
    check(ps.loadout("f16-b")[0].count() == 4, "rejected BVR launch preserves 4 missiles");
  }

  // 3) 12 km 정면 접근 표적 발사 -> PN 비행 -> 근접 신관 탄착·격추
  ps.reset();
  Geo tgt_pos = at(hi_origin, 0.0, 12000.0);
  const Vec3 tgt_vel{-200.0, 0.0, 0.0};
  bool launched = false;
  bool killed = false;
  bool impacted = false;
  const double dt = 0.02;
  for (int f = 0; f < 1000; ++f) {
    Ent cur_tgt{"f16-r", v1::ENTITY_KIND_UAV, v1::SIDE_RED, tgt_pos, tgt_vel, 180.0};
    FrameInput in = frame_in(static_cast<std::uint64_t>(f), {shooter, cur_tgt});
    if (f == 0) in.strike_cmds.push_back(strike_target("f16-b", "bvr0", "f16-r"));
    const auto out = ps.step(in);
    if (!events_of(out, "launch").empty()) launched = true;
    if (!events_of(out, "impact").empty()) impacted = true;
    if (!out.killed.empty() && out.killed[0] == "f16-r") {
      killed = true;
      break;
    }
    tgt_pos = offset(tgt_pos, dt * tgt_vel);
  }
  check(launched, "aam_bvr launches within 12 km");
  check(impacted && killed, "aam_bvr flies PN intercept and kills 12 km head-on target");
  check(ps.loadout("f16-b")[0].count() == 3, "aam_bvr deducts 1 missile on launch");
}

// TC-PAY-026: 장거리 스탠드오프 공대지 미사일(agm_standoff) 프로파일·WEZ·비행·탄착 검증 (IMP-PAY-016)
void tc_026() {
  const auto& lib = ProfileLibrary::builtin();
  check(lib.has("agm_standoff", "agm_standoff_generic"), "agm_standoff_generic profile exists");

  const std::vector<v1::EntitySpec> sp = {
      spec("sead-1", v1::ENTITY_KIND_UAV, {pay("agm0", "agm_standoff", 2)}),
      spec("sam-1", v1::ENTITY_KIND_GROUND_TARGET),
  };
  PayloadSystem ps(lib, sp, nullptr, nullptr);

  // 1) 고고도(5000 m), 220 m/s에서 동적 WEZ 6대 사거리 단조성 검증
  Geo hi_origin = kOrigin;
  hi_origin.alt_m = 5000.0;
  Ent shooter{"sead-1", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, hi_origin, {220.0, 0.0, 0.0}, 0.0};
  const auto st_shooter = to_input(shooter).state;
  const auto wez = ps.compute_wez("sead-1", "agm0", st_shooter, std::nullopt, 1000, 1);
  check(wez.has_value(), "agm_standoff compute_wez returns value");
  if (wez) {
    check_near(wez->fov_half_angle_rad(), 60.0 * geo::kDegToRad, 1e-9, "agm_standoff fov_half = 60 deg");
    check(wez->range_max_aero_size() == 5, "agm_standoff WEZ has 5 azimuth samples");
    const int mid = wez->range_max_aero_size() / 2;
    const double r_min = wez->range_minimum(mid).range_m();
    const double r_tr = wez->range_turn_and_run(mid).range_m();
    const double r_pi = wez->range_prob_intercept(mid).range_m();
    const double r_opt = wez->range_optimal(mid).range_m();
    const double r_guid = wez->range_max_guidance(mid).range_m();
    const double r_aero = wez->range_max_aero(mid).range_m();
    check(r_min > 0.0 && r_min < r_tr, "agm_standoff R_min < R_tr");
    check(r_tr <= r_pi && r_pi <= r_opt, "agm_standoff R_tr <= R_pi <= R_opt");
    check(r_opt <= r_guid && r_guid <= r_aero, "agm_standoff R_opt <= R_guid <= R_aero");
    check(r_guid <= 25000.0 + 1e-6 && r_aero >= 25000.0, "agm_standoff R_guid capped at 25 km and R_aero >= 25 km");
  }

  // 2) 최대 사거리 초과(30 km) 거부
  Geo far_pos = at(hi_origin, 0.0, 30000.0);
  far_pos.alt_m = 0.0;
  Ent tgt_far{"sam-1", v1::ENTITY_KIND_GROUND_TARGET, v1::SIDE_RED, far_pos, {0.0, 0.0, 0.0}, 0.0};
  {
    FrameInput in = frame_in(0, {shooter, tgt_far});
    in.strike_cmds.push_back(strike_target("sead-1", "agm0", "sam-1"));
    const auto out = ps.step(in);
    const auto sa = strikes(out, "sead-1");
    check(sa.size() == 1 && sa[0]->state() == v1::STRIKE_STATE_REJECTED && sa[0]->reason() == "out_of_range",
          "agm_standoff rejects 30 km target as out_of_range");
    check(ps.loadout("sead-1")[0].count() == 2, "rejected standoff AGM preserves 2 missiles");
  }

  // 3) 14 km 스탠드오프 지상 표적 발사 -> PN 비행 -> 탄착·격파
  ps.reset();
  Geo tgt_pos = at(hi_origin, 0.0, 14000.0);
  tgt_pos.alt_m = 0.0;
  Ent tgt{"sam-1", v1::ENTITY_KIND_GROUND_TARGET, v1::SIDE_RED, tgt_pos, {0.0, 0.0, 0.0}, 0.0};
  bool launched = false;
  bool impacted = false;
  bool killed = false;
  for (int f = 0; f < 5000; ++f) {
    FrameInput in = frame_in(static_cast<std::uint64_t>(f), {shooter, tgt});
    if (f == 0) in.strike_cmds.push_back(strike_target("sead-1", "agm0", "sam-1"));
    const auto out = ps.step(in);
    if (!events_of(out, "launch").empty()) launched = true;
    if (!events_of(out, "impact").empty()) impacted = true;
    if (!out.killed.empty() && out.killed[0] == "sam-1") {
      killed = true;
      break;
    }
  }
  check(launched, "agm_standoff launches within 14 km standoff");
  check(impacted && killed, "agm_standoff flies PN and destroys 14 km ground SAM target");
  check(ps.loadout("sead-1")[0].count() == 1, "agm_standoff deducts 1 missile on launch");
}

struct Case {
  const char* id;
  void (*fn)();
};

}  // namespace

int main(int argc, char** argv) {
  const Case cases[] = {{"TC-PAY-001", tc_001}, {"TC-PAY-002", tc_002}, {"TC-PAY-003", tc_003},
                        {"TC-PAY-004", tc_004}, {"TC-PAY-005", tc_005}, {"TC-PAY-006", tc_006},
                        {"TC-PAY-007", tc_007}, {"TC-PAY-008", tc_008}, {"TC-PAY-009", tc_009},
                        {"TC-PAY-010", tc_010}, {"TC-PAY-011", tc_011}, {"TC-PAY-012", tc_012},
                        {"TC-PAY-013", tc_013}, {"TC-PAY-014", tc_014}, {"TC-PAY-015", tc_015},
                        {"TC-PAY-016", tc_016}, {"TC-PAY-017", tc_017}, {"TC-PAY-018", tc_018},
                        {"TC-PAY-019", tc_019}, {"TC-PAY-020", tc_020}, {"TC-PAY-021", tc_021},
                        {"TC-PAY-022", tc_022}, {"TC-PAY-023", tc_023}, {"TC-PAY-024", tc_024},
                        {"TC-PAY-025", tc_025}, {"TC-PAY-026", tc_026}};
  int ran = 0;
  for (const auto& c : cases) {
    if (argc > 1 && std::strcmp(argv[1], c.id) != 0) continue;
    const int before = g_failures;
    try {
      c.fn();
    } catch (const std::exception& e) {
      std::fprintf(stderr, "FAIL: %s threw: %s\n", c.id, e.what());
      ++g_failures;
    }
    std::fprintf(stderr, "%s %s\n", c.id, g_failures == before ? "PASS" : "FAIL");
    ++ran;
  }
  if (ran == 0) {
    std::fprintf(stderr, "unknown test %s\n", argc > 1 ? argv[1] : "");
    return 2;
  }
  return g_failures == 0 ? 0 : 1;
}
