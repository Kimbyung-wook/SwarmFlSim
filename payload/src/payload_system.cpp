// IMP-PAY-003: 센서(PO) FOV·거리·가시선 탐지, SENSOR 고장 (DEC-018, DEC-047, REQ-PAY-002)
// IMP-PAY-004: 재머(EA)·jammer_site 재밍 구역과 JamZone 이벤트 (DEC-009, DEC-028, DEC-030, REQ-PAY-003)
// IMP-PAY-006: Strike·Store 발사 판정, 잔량, 탄착·살상반경 파괴 (DEC-012, DEC-019, REQ-PAY-004, REQ-PAY-005)
// IMP-PAY-007: 프레임 계산기. 결정적 순서와 출력 조립 (DEC-046, REQ-SIM-001)
#include "swarm/payload/payload.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <limits>
#include <stdexcept>

#include "swarm/dyn/geo.hpp"

namespace swarm::payload {

namespace geo = swarm::dyn::geo;

std::string_view event_kind(const v1::TruthEvent& ev) {
  switch (ev.event_case()) {
    case v1::TruthEvent::kLaunch: return "launch";
    case v1::TruthEvent::kImpact: return "impact";
    case v1::TruthEvent::kKill: return "kill";
    case v1::TruthEvent::kJamZone: return "jam_zone";
    case v1::TruthEvent::kSpawn: return "spawn";
    default: return "";
  }
}

namespace {

enum class Cat { kCamera, kJammer, kWeapon };
enum class PointMode { kBody, kGeo, kTrack };

struct Station {
  v1::PayloadSpec spec;
  ParamMap params;
  Cat cat = Cat::kCamera;
  WeaponType wtype = WeaponType::kAam;
  WeaponParams wp;
  // 실행 상태
  std::uint32_t count = 0;
  bool enabled = false;
  std::string corr;
  bool cmd_this_frame = false;
  // 카메라 지향
  PointMode pmode = PointMode::kBody;
  double az_deg = 0.0, el_deg = 0.0;
  Geo geo_point;
  std::string track;
  bool has_last = false;
  Vec3 last_ned;
  // 재머
  double radius_m = 0.0;
  bool zone_active = false;  // 마지막으로 낸 JamZone 상태
  Geo zone_center;
  double zone_radius = 0.0;
  // IMP-PAY-013 (DEC-138): 모기 발사 독립 FPV 예약 슬롯 목록(ID 순) 및 다음 발사 인덱스
  std::vector<std::string> reserved_slots;
  std::size_t next_reserved = 0;
};

struct Carrier {
  std::string id;
  v1::EntityKind kind = v1::ENTITY_KIND_UNSPECIFIED;
  std::vector<Station> st;  // payload_id 순
  std::uint32_t next_seq = 1;
  bool loadout_dirty = true;
};

struct Weapon {
  std::string id, shooter, station, target;
  WeaponType type = WeaponType::kAam;
  WeaponParams p;
  v1::Side side = v1::SIDE_UNSPECIFIED;
  WeaponState s;
  bool alive = true;
  bool los_lost = false;  // DEC-064: 탐색기-표적 가시선 상실로 락을 푼 상태
  GuidanceTarget last;    // 마지막으로 본 표적. 표적 소실·가시선 상실이면 이 위치로 좌표 유도
  std::uint64_t next_tti_us = 0;  // DEC-124: 다음 1 Hz 도달 예상 시각 보고 시점(모의 µs)
};

// IMP-PAY-013 (DEC-138): Core가 동역학을 적분하는 독립 FPV 외부 탄두 추적 상태
struct ArmedExternal {
  std::string id, shooter, station, target;
  std::optional<Geo> aim_point;
  WeaponParams p;
  v1::Side side = v1::SIDE_UNSPECIFIED;
  double t_flight_s = 0.0;
  Geo prev_pos;
  GuidanceTarget last;
  std::uint64_t next_tti_us = 0;
};

struct Body {
  std::string id;
  v1::EntityKind kind = v1::ENTITY_KIND_UNSPECIFIED;
  v1::Side side = v1::SIDE_UNSPECIFIED;
  Geo pos;
  Vec3 vel;
  double quat[4] = {1.0, 0.0, 0.0, 0.0};
  bool alive = true;
  bool weapon = false;
  bool sensor_fault = false;
};

Geo to_geo(const v1::Geodetic& g) { return {g.lat_deg(), g.lon_deg(), g.alt_m()}; }
void put_geo(const Geo& g, v1::Geodetic* out) {
  out->set_lat_deg(g.lat_deg);
  out->set_lon_deg(g.lon_deg);
  out->set_alt_m(g.alt_m);
}
void put_vec(Vec3 v, v1::Vec3* out) {
  out->set_x(v.x);
  out->set_y(v.y);
  out->set_z(v.z);
}
void put_header(v1::Header* h, std::uint64_t t_us, std::uint64_t frame, const std::string& src,
                const std::string& corr = {}) {
  h->set_sim_time_us(t_us);
  h->set_frame(frame);
  h->set_source(src);
  if (!corr.empty()) h->set_correlation_id(corr);
}

Cat category(const std::string& type, WeaponType& wt) {
  if (type == "camera") return Cat::kCamera;
  if (type == "jammer") return Cat::kJammer;
  if (type == "aam_short") { wt = WeaponType::kAam; return Cat::kWeapon; }
  if (type == "aam_bvr") { wt = WeaponType::kAam; return Cat::kWeapon; }
  if (type == "agm_short") { wt = WeaponType::kAgm; return Cat::kWeapon; }
  if (type == "agm_standoff") { wt = WeaponType::kAgm; return Cat::kWeapon; }
  if (type == "fpv") { wt = WeaponType::kFpv; return Cat::kWeapon; }
  if (type == "gun_20mm") { wt = WeaponType::kGun20mm; return Cat::kWeapon; }
  throw std::invalid_argument("payload: unknown type '" + type + "'");
}

double angle_deg(Vec3 a, Vec3 b) {
  return std::acos(std::clamp(dot(unit(a), unit(b)), -1.0, 1.0)) * geo::kRadToDeg;
}

// IMP-PAY-011 (DEC-124): 비행 중 유도 객체의 도달 예상 시각(time_to_impact_s) 추정
// 잔여 거리 / 접근 속력(유효하지 않으면 유도 객체 속력, 하한 1 m/s)으로 산출하고 남은 비행 시간으로 상한
double estimate_tti_s(const Geo& w_pos, const Vec3& w_vel, double t_flight_s, double max_flight_time_s,
                      const GuidanceTarget& tgt, double dt_extrap) {
  const double rem_flight = std::max(0.0, max_flight_time_s - t_flight_s);
  if (!tgt.valid) return std::isfinite(rem_flight) ? rem_flight : 0.0;
  const Geo tpos = dt_extrap > 0.0 ? offset(tgt.pos, dt_extrap * tgt.vel_ned) : tgt.pos;
  const Vec3 r = ned_between(w_pos, tpos);
  const double dist = norm(r);
  if (!std::isfinite(dist) || dist <= 0.0) return 0.0;
  const Vec3 u = unit(r);
  const double v_closing = dot(w_vel - tgt.vel_ned, u);
  const double v_weapon = norm(w_vel);
  double v_eff = (std::isfinite(v_closing) && v_closing > 1.0)
                     ? v_closing
                     : (std::isfinite(v_weapon) ? std::max(v_weapon, 1.0) : 1.0);
  if (!std::isfinite(v_eff) || v_eff < 1.0) v_eff = 1.0;
  double tti = dist / v_eff;
  if (rem_flight > 0.0) tti = std::min(tti, rem_flight);
  return std::isfinite(tti) ? std::max(0.0, tti) : 0.0;
}

double estimate_tti_s(const Weapon& w, const GuidanceTarget& tgt, double dt_extrap) {
  return estimate_tti_s(w.s.pos, w.s.vel_ned, w.s.t_flight_s, w.p.max_flight_time_s, tgt, dt_extrap);
}

// 선분 [a, b] 위에서 점 p와 가장 가까운 지점과 거리를 구한다 (외부 탄두 근접신관 터널링 방지)
std::pair<double, Geo> segment_closest_to(const Geo& a, const Geo& b, const Geo& p) {
  const Vec3 ab = ned_between(a, b);
  const Vec3 ap = ned_between(a, p);
  const double len2 = dot(ab, ab);
  if (len2 < 1e-12) return {norm(ap), a};
  const double u = std::clamp(dot(ap, ab) / len2, 0.0, 1.0);
  const Vec3 closest_ned = u * ab;
  return {norm(ap - closest_ned), offset(a, closest_ned)};
}

}  // namespace

struct PayloadSystem::Impl {
  LosFn los;
  const dyn::Terrain* terrain = nullptr;
  Options opt;
  std::map<std::string, Carrier> carriers0, carriers;
  std::set<std::string> scenario_ids;
  std::set<std::string> spawned_ids;  // owns() 판정. reset까지 유지
  std::map<std::string, Weapon> weapons;
  std::map<std::string, ArmedExternal> armed_external;  // IMP-PAY-013 (DEC-138)
  std::set<std::string> killed;
  std::map<std::string, double> gun_damage;  // IMP-PAY-014: gun_20mm 누적 피해 (>=1.0이면 격추)
  std::uint64_t step_count = 0;
  std::uint64_t next_wez_us = 0;  // DEC-119: 다음 1 Hz WEZ 발행 시각(모의 µs)

  bool visible(const Geo& a, const Geo& b) const { return !los || los(a, b); }

  // 프레임 단위 작업 상태
  std::uint64_t t_us = 0, frame = 0;
  std::map<std::string, Body> bodies;
  std::map<std::string, OnboardOutput> ob;
  FrameOutput* out = nullptr;
  std::uint64_t ev_seq = 0;
  std::vector<std::pair<std::uint64_t, std::uint64_t>> ev_order;  // (시각, 생성 순)

  OnboardOutput& onboard(const std::string& id) {
    auto& o = ob[id];
    o.entity = id;
    return o;
  }
  bool body_alive(const std::string& id) const {
    auto it = bodies.find(id);
    return it != bodies.end() && it->second.alive;
  }
  v1::TruthEvent& event(std::uint64_t at_us, const std::string& src) {
    out->events.emplace_back();
    ev_order.emplace_back(at_us, ev_seq++);
    put_header(out->events.back().mutable_header(), at_us, frame, src);
    return out->events.back();
  }

  void fill_weapon_state(const Weapon& w, v1::EntityState& e) const {
    e.set_id(w.id);
    e.set_kind(w.type == WeaponType::kFpv ? v1::ENTITY_KIND_FPV : v1::ENTITY_KIND_MISSILE);
    e.set_side(w.side);
    e.set_alive(w.alive);
    e.set_energy_frac(w.p.max_flight_time_s > 0.0
                          ? std::clamp(1.0 - w.s.t_flight_s / w.p.max_flight_time_s, 0.0, 1.0)
                          : 0.0);
    auto* k = e.mutable_kinematics();
    put_geo(w.s.pos, k->mutable_position());
    put_vec(w.s.vel_ned, k->mutable_velocity_ned_mps());
    const Vec3 v = w.s.vel_ned;
    const double yaw = std::atan2(v.y, v.x);
    const double pitch = std::atan2(-v.z, std::hypot(v.x, v.y));
    double q[4];
    geo::euler_to_quat(yaw, pitch, 0.0, q);
    auto* qa = k->mutable_attitude();
    qa->set_w(q[0]);
    qa->set_x(q[1]);
    qa->set_y(q[2]);
    qa->set_z(q[3]);
    k->mutable_angular_rate_frd_rps();
  }

  void strike_activity(const std::string& shooter, const std::string& station, const std::string& weapon,
                       v1::StrikeState st, const std::string& reason, std::uint64_t at_us,
                       const std::string& corr = {}, std::optional<double> tti_s = std::nullopt) {
    if (!body_alive(shooter)) return;
    auto& a = onboard(shooter).strike_activity.emplace_back();
    put_header(a.mutable_header(), at_us, frame, shooter, corr);
    a.set_payload_id(station);
    a.set_weapon_entity(weapon);
    a.set_state(st);
    a.set_reason(reason);
    if (tti_s && std::isfinite(*tti_s)) a.set_time_to_impact_s(std::max(0.0, *tti_s));
  }

  Station* find_station(const std::string& entity, const std::string& pid) {
    auto it = carriers.find(entity);
    if (it == carriers.end()) return nullptr;
    for (auto& s : it->second.st)
      if (s.spec.id() == pid) return &s;
    return nullptr;
  }

  void on_sensor_cmd(const Addressed<v1::SensorCommand>& c) {
    if (!body_alive(c.entity)) return;
    Station* s = find_station(c.entity, c.msg.payload_id());
    if (!s || s->cat != Cat::kCamera) return;
    s->enabled = c.msg.enable();
    s->corr = c.msg.header().correlation_id();
    s->cmd_this_frame = true;
    if (!c.msg.has_pointing()) return;
    const auto& p = c.msg.pointing();
    switch (p.target_case()) {
      case v1::GimbalPointing::kAzElDeg:
        if (!std::isfinite(p.az_el_deg().x()) || !std::isfinite(p.az_el_deg().y())) return;
        s->pmode = PointMode::kBody;
        s->az_deg = p.az_el_deg().x();
        s->el_deg = p.az_el_deg().y();
        break;
      case v1::GimbalPointing::kGeoPoint: {
        const Geo g = to_geo(p.geo_point());
        if (!std::isfinite(g.lat_deg) || !std::isfinite(g.lon_deg) || !std::isfinite(g.alt_m) ||
            g.lat_deg < -90.0 || g.lat_deg > 90.0 || g.lon_deg < -180.0 || g.lon_deg > 180.0)
          return;
        s->pmode = PointMode::kGeo;
        s->geo_point = g;
        break;
      }
      case v1::GimbalPointing::kTrackEntity:
        s->pmode = PointMode::kTrack;
        s->track = p.track_entity();
        break;
      default: break;
    }
  }

  void on_jammer_cmd(const Addressed<v1::JammerCommand>& c) {
    if (!body_alive(c.entity)) return;
    Station* s = find_station(c.entity, c.msg.payload_id());
    if (!s || s->cat != Cat::kJammer) return;
    if (!std::isfinite(c.msg.radius_m())) return;
    s->enabled = c.msg.enable();
    const double max_r = need(s->params, "max_radius_m");
    s->radius_m = c.msg.radius_m() > 0.0 ? std::min(c.msg.radius_m(), max_r) : need(s->params, "radius_m");
    s->corr = c.msg.header().correlation_id();
    s->cmd_this_frame = true;
  }

  std::string next_weapon_id(Carrier& c) {
    constexpr std::size_t kMaxId = 32;  // keys::kMaxEntityId (DEC-050)
    for (;;) {
      char buf[16];
      std::snprintf(buf, sizeof(buf), "%02u", c.next_seq++);
      const std::string suffix = std::string("-") + buf;
      const std::size_t max_base = kMaxId > (4 + suffix.size()) ? (kMaxId - 4 - suffix.size()) : 1;
      const std::string base = c.id.size() > max_base ? c.id.substr(0, max_base) : c.id;
      std::string id = "wpn-" + base + suffix;
      if (!scenario_ids.count(id) && !spawned_ids.count(id)) return id;
    }
  }

  void on_strike_cmd(const Addressed<v1::StrikeCommand>& c) {
    if (!body_alive(c.entity)) return;
    const std::string& pid = c.msg.payload_id();
    const std::string& corr = c.msg.header().correlation_id();
    auto reject = [&](const char* reason) {
      strike_activity(c.entity, pid, "", v1::STRIKE_STATE_REJECTED, reason, t_us, corr);
    };
    Station* s = find_station(c.entity, pid);
    if (!s) return reject("unknown_station");
    if (s->cat != Cat::kWeapon) return reject("not_a_weapon");
    if (s->count == 0) return reject("no_stores");
    const Body& sh = bodies.at(c.entity);
    const WeaponParams& p = s->wp;
    GuidanceTarget tgt;
    bool coordinate = false;
    // 발사 기체 기준 탐색 FOV: 기체 기수에서 seeker_el_deg만큼 기운 축 (표적 지정·조준점 공통)
    const Vec3 axis = frd_to_ned(sh.quat, az_el_to_frd(0.0, p.seeker_el_deg));
    auto in_launch_fov = [&](Vec3 r) { return p.seeker_fov_deg >= 360.0 || angle_deg(axis, r) <= 0.5 * p.seeker_fov_deg; };
    if (!c.msg.target_id().empty()) {
      auto it = bodies.find(c.msg.target_id());
      if (it == bodies.end() || !it->second.alive || it->first == c.entity) return reject("unknown_target");
      const Vec3 r = ned_between(sh.pos, it->second.pos);
      const double range = norm(r);
      if (!std::isfinite(range) || range > p.max_range_m || (p.min_range_m > 0.0 && range < p.min_range_m))
        return reject("out_of_range");
      if (range > p.lock_range_m || !in_launch_fov(r) || !visible(sh.pos, it->second.pos)) return reject("lock_failed");
      tgt = {true, it->second.pos, it->second.vel};
    } else if (c.msg.has_aim_point()) {
      if (s->wtype == WeaponType::kAam || s->wtype == WeaponType::kGun20mm) return reject("no_target");
      const Geo aim = to_geo(c.msg.aim_point());
      if (!std::isfinite(aim.lat_deg) || !std::isfinite(aim.lon_deg) || !std::isfinite(aim.alt_m) ||
          aim.lat_deg < -90.0 || aim.lat_deg > 90.0 || aim.lon_deg < -180.0 || aim.lon_deg > 180.0)
        return reject("invalid_aim_point");
      const Vec3 r = ned_between(sh.pos, aim);
      const double range = norm(r);
      if (!std::isfinite(range) || range > p.max_range_m) return reject("out_of_range");
      if (!in_launch_fov(r)) return reject("out_of_fov");  // IMP-PAY-009 (DEC-066)
      tgt = {true, aim, {}};
      coordinate = true;
    } else {
      return reject("no_target");
    }
    Carrier& car = carriers.at(c.entity);
    // IMP-PAY-014: M61A1 20mm 기관포 — 기총 WEZ 내 표적 즉시/누적 피해 판정 (비행 객체 미생성)
    if (s->wtype == WeaponType::kGun20mm) {
      const std::uint32_t burst =
          std::min<std::uint32_t>(s->count, std::max<std::uint32_t>(1, static_cast<std::uint32_t>(std::lround(p.rounds_per_burst))));
      s->count -= burst;
      car.loadout_dirty = true;
      const std::string wid = next_weapon_id(car);
      const std::string& tid = c.msg.target_id();
      strike_activity(c.entity, pid, wid, v1::STRIKE_STATE_LAUNCHED, "", t_us, corr, 0.0);
      auto& le = *event(t_us, c.entity).mutable_launch();
      le.set_shooter(c.entity);
      le.set_weapon_entity(wid);
      le.set_target_id(tid);

      Body& tb = bodies.at(tid);
      auto& im = *event(t_us, wid).mutable_impact();
      im.set_weapon_entity(wid);
      put_geo(tb.pos, im.mutable_position());
      im.set_lethal_radius_m(p.lethal_radius_m);

      double& dmg = gun_damage[tid];
      dmg += p.damage_per_burst;
      if (dmg >= 1.0 - 1e-9 && tb.alive) {
        im.add_killed(tid);
        auto& ke = *event(t_us, wid).mutable_kill();
        ke.set_entity_id(tid);
        ke.set_cause("impact");
        tb.alive = false;
        killed.insert(tid);
        out->killed.push_back(tid);
      }
      strike_activity(c.entity, pid, wid, v1::STRIKE_STATE_IMPACT, "gun_hit", t_us, corr);
      return;
    }
    --s->count;
    car.loadout_dirty = true;
    const Vec3 launch_vel = sh.vel + p.launch_speed_mps * frd_to_ned(sh.quat, {1.0, 0.0, 0.0});

    // IMP-PAY-013 (DEC-138): 스테이션에 미사용 예약 슬롯이 있으면 독립 FPV 에이전트(외부 탄두)로 활성화
    if (s->next_reserved < s->reserved_slots.size()) {
      const std::string wid = s->reserved_slots[s->next_reserved++];
      v1::EntityState init_st;
      init_st.set_id(wid);
      init_st.set_kind(v1::ENTITY_KIND_FPV);
      init_st.set_side(sh.side);
      init_st.set_alive(true);
      init_st.set_energy_frac(1.0);
      auto* k = init_st.mutable_kinematics();
      put_geo(sh.pos, k->mutable_position());
      put_vec(launch_vel, k->mutable_velocity_ned_mps());
      double q[4] = {sh.quat[0], sh.quat[1], sh.quat[2], sh.quat[3]};
      if (norm(launch_vel) > 1e-3) {
        const double yaw = std::atan2(launch_vel.y, launch_vel.x);
        const double pitch = std::atan2(-launch_vel.z, std::hypot(launch_vel.x, launch_vel.y));
        geo::euler_to_quat(yaw, pitch, 0.0, q);
      }
      auto* qa = k->mutable_attitude();
      qa->set_w(q[0]);
      qa->set_x(q[1]);
      qa->set_y(q[2]);
      qa->set_z(q[3]);
      k->mutable_angular_rate_frd_rps();

      ArmedExternal ew;
      ew.id = wid;
      ew.shooter = c.entity;
      ew.station = pid;
      ew.target = c.msg.target_id();
      if (c.msg.has_aim_point()) ew.aim_point = to_geo(c.msg.aim_point());
      ew.p = p;
      ew.side = sh.side;
      ew.t_flight_s = 0.0;
      ew.prev_pos = sh.pos;
      ew.last = tgt;
      ew.next_tti_us = opt.tti_period_us > 0 ? t_us + opt.tti_period_us : std::numeric_limits<std::uint64_t>::max();

      const double init_tti = estimate_tti_s(sh.pos, launch_vel, 0.0, p.max_flight_time_s, tgt, 0.0);
      strike_activity(c.entity, pid, wid, v1::STRIKE_STATE_LAUNCHED, "", t_us, corr, init_tti);
      auto& le = *event(t_us, c.entity).mutable_launch();
      le.set_shooter(c.entity);
      le.set_weapon_entity(wid);
      le.set_target_id(ew.target);
      auto& sp = *event(t_us, c.entity).mutable_spawn();
      *sp.mutable_entity() = init_st;

      DeployedEntity dep;
      dep.entity_id = wid;
      dep.shooter = c.entity;
      dep.payload_id = pid;
      dep.target_id = ew.target;
      if (c.msg.has_aim_point()) dep.aim_point = c.msg.aim_point();
      dep.initial_state = std::move(init_st);
      out->deployed.push_back(std::move(dep));
      armed_external.emplace(wid, std::move(ew));
      return;
    }

    Weapon w;
    w.id = next_weapon_id(car);
    w.shooter = c.entity;
    w.station = pid;
    w.target = c.msg.target_id();
    w.type = s->wtype;
    w.p = p;
    w.side = sh.side;
    w.s.pos = sh.pos;
    w.s.vel_ned = launch_vel;
    w.s.coordinate_mode = coordinate;
    w.last = tgt;
    w.next_tti_us = opt.tti_period_us > 0 ? t_us + opt.tti_period_us : std::numeric_limits<std::uint64_t>::max();
    spawned_ids.insert(w.id);

    const double init_tti = estimate_tti_s(w, tgt, 0.0);
    strike_activity(c.entity, pid, w.id, v1::STRIKE_STATE_LAUNCHED, "", t_us, corr, init_tti);
    auto& le = *event(t_us, c.entity).mutable_launch();
    le.set_shooter(c.entity);
    le.set_weapon_entity(w.id);
    le.set_target_id(w.target);
    auto& sp = *event(t_us, c.entity).mutable_spawn();
    fill_weapon_state(w, *sp.mutable_entity());
    out->spawned.push_back(sp.entity());
    weapons.emplace(w.id, std::move(w));
  }

  // 카메라 시선 (NED 단위 벡터)
  Vec3 boresight(Station& s, const Body& b) {
    Vec3 f;
    if (s.pmode == PointMode::kGeo) {
      f = unit(ned_between(b.pos, s.geo_point));
    } else if (s.pmode == PointMode::kTrack && body_alive(s.track) && s.track != b.id) {
      f = unit(ned_between(b.pos, bodies.at(s.track).pos));
    } else if (s.pmode == PointMode::kTrack && s.has_last) {
      f = s.last_ned;
    } else {
      f = unit(frd_to_ned(b.quat, az_el_to_frd(s.az_deg, s.el_deg)));
    }
    s.last_ned = f;
    s.has_last = true;
    return f;
  }

  void run_sensors(bool periodic) {
    for (auto& [id, car] : carriers) {
      if (!body_alive(id)) continue;
      const Body& b = bodies.at(id);
      for (auto& s : car.st) {
        if (s.cat != Cat::kCamera) continue;
        const double hfov = need(s.params, "hfov_deg"), vfov = need(s.params, "vfov_deg");
        const double max_r = need(s.params, "max_range_m");
        const Vec3 f = boresight(s, b);
        const bool active = s.enabled && !b.sensor_fault;  // DEC-047
        if (periodic || s.cmd_this_frame) {
          auto& a = onboard(id).sensor_activity.emplace_back();
          put_header(a.mutable_header(), t_us, frame, id, s.corr);
          a.set_payload_id(s.spec.id());
          a.set_active(active);
          put_vec(f, a.mutable_boresight_ned());
          a.set_hfov_deg(hfov);
          a.set_vfov_deg(vfov);
          a.set_max_range_m(max_r);
        }
        if (!active) continue;
        // 카메라 좌표: 전방 f, 오른쪽 r(수평 유지), 아래 d
        Vec3 right = cross({0.0, 0.0, 1.0}, f);
        if (norm(right) < 1e-6) right = frd_to_ned(b.quat, {0.0, 1.0, 0.0});
        right = unit(right - dot(right, f) * f, {0.0, 1.0, 0.0});
        const Vec3 down = cross(f, right);
        for (const auto& [tid, t] : bodies) {
          if (tid == id || !t.alive) continue;
          const Vec3 v = ned_between(b.pos, t.pos);
          const double range = norm(v);
          if (range > max_r || range < 1e-6) continue;
          const double fx = dot(v, f);
          if (fx <= 0.0) continue;
          const double h = std::atan2(dot(v, right), fx) * geo::kRadToDeg;
          const double e = std::atan2(dot(v, down), fx) * geo::kRadToDeg;
          if (std::abs(h) > 0.5 * hfov || std::abs(e) > 0.5 * vfov) continue;
          if (!visible(b.pos, t.pos)) continue;
          auto& d = onboard(id).detections.emplace_back();
          put_header(d.mutable_header(), t_us, frame, id, s.corr);
          d.set_payload_id(s.spec.id());
          d.set_target_id(tid);
          d.set_kind(t.kind);
          d.set_side(t.side);
          put_geo(t.pos, d.mutable_position());
          put_vec(t.vel, d.mutable_velocity_ned_mps());
          d.set_range_m(range);
        }
      }
    }
  }

  void kill_at(const Geo& det, double radius, double tau, const std::string& self,
               std::vector<std::string>& killed_now) {
    for (auto& [id, b] : bodies) {
      if (!b.alive || id == self) continue;
      Geo p = b.pos;
      if (b.weapon) {
        p = weapons.at(id).s.pos;
      } else {
        p = offset(b.pos, tau * b.vel);
      }
      if (distance_m(det, p) <= radius) killed_now.push_back(id);
    }
  }

  void run_weapons(double dt, std::map<std::string, std::uint64_t>& kill_time) {
    const std::uint64_t t_end_us = t_us + static_cast<std::uint64_t>(std::llround(dt * 1e6));
    std::map<std::string, GuidanceTarget> active_targets;
    for (auto& [wid, w] : weapons) {
      if (!w.alive) continue;
      GuidanceTarget tgt = w.last;
      if (!w.target.empty()) {
        if (body_alive(w.target)) {
          const Body& t = bodies.at(w.target);
          // IMP-PAY-008 (DEC-064): 프레임 시작 위치로 탐색기-표적 가시선을 본다. 탐색기 FOV로 유도를 멈춘 무장은 보지 않는다
          if (w.los_lost) {
            const Vec3 r = ned_between(w.s.pos, t.pos);
            if (norm(r) <= w.p.lock_range_m && in_seeker_fov(w.p, w.s.vel_ned, r) && visible(w.s.pos, t.pos)) {
              w.los_lost = false;  // 재획득
              w.s.coordinate_mode = false;
            }
          } else if (w.s.seeker_locked && !w.s.coordinate_mode && !visible(w.s.pos, t.pos)) {
            w.los_lost = true;  // 락 해제, 마지막으로 본 위치로 좌표 유도
            w.s.coordinate_mode = true;
          }
          if (w.los_lost) {
            tgt = {w.last.valid, w.last.pos, {}};
          } else {
            tgt = {true, t.pos, t.vel};
            w.last = tgt;
          }
        } else {
          w.s.coordinate_mode = true;  // 표적 소실: 마지막 위치로 좌표 유도
          tgt = {w.last.valid, w.last.pos, {}};
        }
      }
      const WeaponStepResult r = advance_weapon(w.type, w.p, w.s, tgt, dt, terrain, opt.max_substep_s);
      if (r.end == StepEnd::kFlying) {
        active_targets[wid] = tgt;
        continue;
      }
      const std::uint64_t at = t_us + static_cast<std::uint64_t>(std::llround(r.tau_s * 1e6));
      w.alive = false;
      bodies[wid].alive = false;
      if (r.end == StepEnd::kExpired) {
        strike_activity(w.shooter, w.station, wid, v1::STRIKE_STATE_MISSED, "expired", at);
        continue;
      }
      std::vector<std::string> killed_now;
      kill_at(w.s.pos, w.p.lethal_radius_m, r.tau_s, wid, killed_now);
      auto& im = *event(at, wid).mutable_impact();
      im.set_weapon_entity(wid);
      put_geo(w.s.pos, im.mutable_position());
      im.set_lethal_radius_m(w.p.lethal_radius_m);
      for (const auto& k : killed_now) im.add_killed(k);
      strike_activity(w.shooter, w.station, wid, v1::STRIKE_STATE_IMPACT,
                      r.end == StepEnd::kGround ? "ground" : "proximity", at);
      for (const auto& k : killed_now) {
        auto& ke = *event(at, wid).mutable_kill();
        ke.set_entity_id(k);
        ke.set_cause("impact");
        Body& kb = bodies.at(k);
        kb.alive = false;
        if (kb.weapon) {
          Weapon& o = weapons.at(k);
          if (o.alive) strike_activity(o.shooter, o.station, k, v1::STRIKE_STATE_MISSED, "destroyed", at);
          o.alive = false;
        } else {
          killed.insert(k);
          out->killed.push_back(k);
          kill_time[k] = at;
        }
      }
    }
    // IMP-PAY-011 (DEC-124): 비행 중 유도 객체의 도달 예상 시각(time_to_impact_s) 1 Hz 보고
    if (opt.tti_period_us > 0) {
      for (const auto& [wid, tgt] : active_targets) {
        Weapon& w = weapons.at(wid);
        if (!w.alive) continue;
        if (t_end_us < w.next_tti_us) continue;
        while (w.next_tti_us <= t_end_us) w.next_tti_us += opt.tti_period_us;
        const double tti_s = estimate_tti_s(w, tgt, dt);
        strike_activity(w.shooter, w.station, wid, v1::STRIKE_STATE_LAUNCHED, "", t_end_us, {}, tti_s);
      }
    }
  }

  void run_jammers(bool periodic, const std::map<std::string, std::uint64_t>& kill_time) {
    for (auto& [id, car] : carriers) {
      auto bit = bodies.find(id);
      const bool alive = bit != bodies.end() && bit->second.alive;
      for (auto& s : car.st) {
        if (s.cat != Cat::kJammer) continue;
        const bool active = alive && s.enabled;
        Geo center = alive ? bit->second.pos : s.zone_center;
        bool emit = active != s.zone_active;
        if (active && s.zone_active)
          emit = s.radius_m != s.zone_radius ||
                 distance_m(center, s.zone_center) > need(s.params, "update_distance_m");
        if (emit) {
          auto kt = kill_time.find(id);
          const std::uint64_t at = kt != kill_time.end() ? kt->second : t_us;
          auto& jz = *event(at, id).mutable_jam_zone();
          jz.set_owner(id);
          jz.set_active(active);
          auto* area = jz.mutable_area();
          put_geo(center, area->mutable_circle()->mutable_center());
          area->mutable_circle()->set_radius_m(s.radius_m);
          area->set_min_alt_m(need(s.params, "min_alt_m"));
          area->set_max_alt_m(need(s.params, "max_alt_m"));
          *jz.mutable_zone() = area->circle();  // 폐기 예정 필드도 채운다 (DEC-030)
          s.zone_active = active;
          s.zone_center = center;
          s.zone_radius = s.radius_m;
        }
        if (alive && (periodic || s.cmd_this_frame)) {
          auto& a = onboard(id).jammer_activity.emplace_back();
          put_header(a.mutable_header(), t_us, frame, id, s.corr);
          a.set_payload_id(s.spec.id());
          a.set_active(active);
          put_geo(center, a.mutable_zone()->mutable_center());
          a.mutable_zone()->set_radius_m(s.radius_m);
        }
      }
    }
  }
};

PayloadSystem::PayloadSystem(const ProfileLibrary& lib, const std::vector<v1::EntitySpec>& specs, LosFn los,
                             const dyn::Terrain* terrain, Options opt)
    : impl_(std::make_unique<Impl>()) {
  impl_->los = std::move(los);
  impl_->terrain = terrain;
  impl_->opt = opt;
  if (impl_->opt.activity_period_frames == 0) impl_->opt.activity_period_frames = 1;
  // IMP-PAY-013 (DEC-138): stowed=true 예약 슬롯을 (carrier_entity, carrier_payload_id)별로 ID 순 매핑
  std::map<std::pair<std::string, std::string>, std::vector<std::string>> reserved_map;
  for (const auto& e : specs) {
    if (e.stowed() && !e.carrier_entity().empty() && !e.carrier_payload_id().empty())
      reserved_map[{e.carrier_entity(), e.carrier_payload_id()}].push_back(e.id());
  }
  for (auto& [k, ids] : reserved_map) std::sort(ids.begin(), ids.end());

  for (const auto& e : specs) {
    impl_->scenario_ids.insert(e.id());
    std::vector<v1::PayloadSpec> pays(e.payloads().begin(), e.payloads().end());
    if (e.kind() == v1::ENTITY_KIND_JAMMER_SITE &&
        std::none_of(pays.begin(), pays.end(), [](const auto& p) { return p.type() == "jammer"; })) {
      v1::PayloadSpec j;
      j.set_id("jam0");
      j.set_type("jammer");
      j.set_profile("site_generic");
      pays.push_back(j);
    }
    if (pays.empty()) continue;
    Carrier c;
    c.id = e.id();
    c.kind = e.kind();
    int jammers = 0;
    for (const auto& p : pays) {
      Station s;
      s.spec = p;
      s.cat = category(p.type(), s.wtype);
      s.params = lib.resolve(p);
      s.count = p.count();
      if (s.cat == Cat::kCamera) {
        s.enabled = need(s.params, "default_enabled") != 0.0;
        s.az_deg = need(s.params, "default_az_deg");
        s.el_deg = need(s.params, "default_el_deg");
        need(s.params, "hfov_deg");
        need(s.params, "vfov_deg");
        need(s.params, "max_range_m");
      } else if (s.cat == Cat::kJammer) {
        ++jammers;
        // jammer_site는 런타임이 없어 처음부터 켠다
        s.enabled = e.kind() == v1::ENTITY_KIND_JAMMER_SITE || need(s.params, "default_enabled") != 0.0;
        s.radius_m = std::min(need(s.params, "radius_m"), need(s.params, "max_radius_m"));
        for (const char* k : {"min_alt_m", "max_alt_m", "update_distance_m"}) need(s.params, k);
      } else {
        s.wp = WeaponParams::from(s.wtype, s.params);
        if (auto rit = reserved_map.find({e.id(), p.id()}); rit != reserved_map.end())
          s.reserved_slots = rit->second;
      }
      c.st.push_back(std::move(s));
    }
    // JamZoneEvent.owner는 엔티티 ID다. 엔티티당 재머 하나만 받는다
    if (jammers > 1) throw std::invalid_argument("payload " + e.id() + ": more than one jammer");
    std::sort(c.st.begin(), c.st.end(), [](const Station& a, const Station& b) { return a.spec.id() < b.spec.id(); });
    for (std::size_t i = 1; i < c.st.size(); ++i)
      if (c.st[i].spec.id() == c.st[i - 1].spec.id())
        throw std::invalid_argument("payload " + e.id() + ": duplicate payload id '" + c.st[i].spec.id() + "'");
    impl_->carriers0[c.id] = std::move(c);
  }
  reset();
}

PayloadSystem::~PayloadSystem() = default;

void PayloadSystem::reset() {
  impl_->carriers = impl_->carriers0;
  impl_->weapons.clear();
  impl_->armed_external.clear();
  impl_->spawned_ids.clear();
  impl_->killed.clear();
  impl_->gun_damage.clear();
  impl_->step_count = 0;
  impl_->next_wez_us = 0;
}

bool PayloadSystem::owns(const std::string& id) const { return impl_->spawned_ids.count(id) != 0; }

bool PayloadSystem::is_armed_external(const std::string& id) const {
  return impl_->armed_external.count(id) != 0;
}

FrameOutput PayloadSystem::step_external_warheads(const std::vector<EntityInput>& entities,
                                                  const std::vector<GroundImpact>& ground_impacts,
                                                  std::uint64_t sim_time_us, std::uint64_t frame, double dt_s) {
  Impl& m = *impl_;
  FrameOutput out;
  if (m.armed_external.empty()) return out;

  m.out = &out;
  m.t_us = sim_time_us;
  m.frame = frame;
  m.ob.clear();
  m.bodies.clear();
  m.ev_seq = 0;
  m.ev_order.clear();

  for (const auto& e : entities) {
    const auto& st = e.state;
    if (m.spawned_ids.count(st.id())) continue;
    Body b;
    b.id = st.id();
    b.kind = st.kind();
    b.side = st.side();
    b.pos = to_geo(st.kinematics().position());
    const auto& v = st.kinematics().velocity_ned_mps();
    b.vel = {v.x(), v.y(), v.z()};
    b.alive = st.alive() && !m.killed.count(b.id);
    b.sensor_fault = e.sensor_fault;
    m.bodies[b.id] = std::move(b);
  }
  for (const auto& [id, w] : m.weapons) {
    if (!w.alive) continue;
    Body b;
    b.id = id;
    b.kind = w.type == WeaponType::kFpv ? v1::ENTITY_KIND_FPV : v1::ENTITY_KIND_MISSILE;
    b.side = w.side;
    b.pos = w.s.pos;
    b.vel = w.s.vel_ned;
    b.alive = true;
    b.weapon = true;
    m.bodies[id] = std::move(b);
  }

  std::map<std::string, GroundImpact> gi_map;
  for (const auto& gi : ground_impacts) gi_map[gi.entity_id] = gi;

  for (auto it = m.armed_external.begin(); it != m.armed_external.end();) {
    const std::string wid = it->first;
    ArmedExternal& ew = it->second;
    const auto gi_it = gi_map.find(wid);
    const auto bit = m.bodies.find(wid);

    if (gi_it == gi_map.end() && (bit == m.bodies.end() || !bit->second.alive)) {
      m.strike_activity(ew.shooter, ew.station, wid, v1::STRIKE_STATE_MISSED, "destroyed", sim_time_us);
      it = m.armed_external.erase(it);
      continue;
    }

    ew.t_flight_s += dt_s;
    const Geo cur_pos = (gi_it != gi_map.end()) ? gi_it->second.pos : bit->second.pos;
    const Vec3 cur_vel = (bit != m.bodies.end()) ? bit->second.vel : Vec3{};

    auto detonate = [&](const Geo& det_pos, std::uint64_t at_us, const char* reason) {
      std::vector<std::string> killed_now;
      m.kill_at(det_pos, ew.p.lethal_radius_m, 0.0, wid, killed_now);
      auto& im = *m.event(at_us, wid).mutable_impact();
      im.set_weapon_entity(wid);
      put_geo(det_pos, im.mutable_position());
      im.set_lethal_radius_m(ew.p.lethal_radius_m);
      for (const auto& k : killed_now) im.add_killed(k);
      m.strike_activity(ew.shooter, ew.station, wid, v1::STRIKE_STATE_IMPACT, reason, at_us);
      for (const auto& k : killed_now) {
        auto& ke = *m.event(at_us, wid).mutable_kill();
        ke.set_entity_id(k);
        ke.set_cause("impact");
        Body& kb = m.bodies.at(k);
        kb.alive = false;
        if (kb.weapon) {
          Weapon& o = m.weapons.at(k);
          if (o.alive) m.strike_activity(o.shooter, o.station, k, v1::STRIKE_STATE_MISSED, "destroyed", at_us);
          o.alive = false;
        } else {
          m.killed.insert(k);
          out.killed.push_back(k);
        }
      }
      if (bit != m.bodies.end()) bit->second.alive = false;
      m.killed.insert(wid);
      out.killed.push_back(wid);
    };

    if (gi_it != gi_map.end()) {
      if (ew.t_flight_s >= ew.p.arm_time_s) {
        detonate(gi_it->second.pos, gi_it->second.at_us, "ground");
      } else {
        auto& ke = *m.event(gi_it->second.at_us, wid).mutable_kill();
        ke.set_entity_id(wid);
        ke.set_cause("ground");
        m.strike_activity(ew.shooter, ew.station, wid, v1::STRIKE_STATE_MISSED, "unarmed", gi_it->second.at_us);
        if (bit != m.bodies.end()) bit->second.alive = false;
        m.killed.insert(wid);
        out.killed.push_back(wid);
      }
      it = m.armed_external.erase(it);
      continue;
    }

    if (ew.t_flight_s >= ew.p.arm_time_s) {
      double best_d = std::numeric_limits<double>::infinity();
      Geo best_det = cur_pos;
      for (const auto& [tid, b] : m.bodies) {
        if (!b.alive || tid == wid || tid == ew.shooter) continue;
        const bool is_designated = !ew.target.empty() && tid == ew.target;
        const bool is_hostile =
            ew.side != v1::SIDE_UNSPECIFIED && b.side != v1::SIDE_UNSPECIFIED && b.side != ew.side;
        if (!is_designated && !is_hostile) continue;
        const auto [d, det] = segment_closest_to(ew.prev_pos, cur_pos, b.pos);
        if (d < best_d) {
          best_d = d;
          best_det = det;
        }
      }
      if (best_d <= ew.p.proximity_m) {
        detonate(best_det, sim_time_us, "proximity");
        it = m.armed_external.erase(it);
        continue;
      }
    }

    if (ew.t_flight_s >= ew.p.max_flight_time_s) {
      m.strike_activity(ew.shooter, ew.station, wid, v1::STRIKE_STATE_MISSED, "expired", sim_time_us);
      if (bit != m.bodies.end()) bit->second.alive = false;
      m.killed.insert(wid);
      out.killed.push_back(wid);
      it = m.armed_external.erase(it);
      continue;
    }

    ew.prev_pos = cur_pos;
    if (!ew.target.empty() && m.body_alive(ew.target)) {
      const Body& tb = m.bodies.at(ew.target);
      ew.last = {true, tb.pos, tb.vel};
    } else if (ew.aim_point) {
      ew.last = {true, *ew.aim_point, {}};
    }
    if (m.opt.tti_period_us > 0 && sim_time_us >= ew.next_tti_us) {
      while (ew.next_tti_us <= sim_time_us) ew.next_tti_us += m.opt.tti_period_us;
      const double tti_s = estimate_tti_s(cur_pos, cur_vel, ew.t_flight_s, ew.p.max_flight_time_s, ew.last, 0.0);
      m.strike_activity(ew.shooter, ew.station, wid, v1::STRIKE_STATE_LAUNCHED, "", sim_time_us, {}, tti_s);
    }
    ++it;
  }

  for (auto& [id, o] : m.ob) out.onboard.push_back(std::move(o));
  std::sort(out.killed.begin(), out.killed.end());
  out.killed.erase(std::unique(out.killed.begin(), out.killed.end()), out.killed.end());
  {
    std::vector<std::size_t> idx(out.events.size());
    for (std::size_t i = 0; i < idx.size(); ++i) idx[i] = i;
    std::stable_sort(idx.begin(), idx.end(), [&](std::size_t a, std::size_t b) { return m.ev_order[a] < m.ev_order[b]; });
    std::vector<v1::TruthEvent> sorted;
    sorted.reserve(idx.size());
    for (auto i : idx) sorted.push_back(std::move(out.events[i]));
    out.events = std::move(sorted);
  }
  m.out = nullptr;
  return out;
}

std::vector<v1::PayloadSpec> PayloadSystem::loadout(const std::string& id) const {
  std::vector<v1::PayloadSpec> out;
  auto it = impl_->carriers.find(id);
  if (it == impl_->carriers.end()) return out;
  for (const auto& s : it->second.st) {
    out.push_back(s.spec);
    out.back().set_count(s.count);
  }
  return out;
}

const ParamMap* PayloadSystem::params(const std::string& entity, const std::string& pid) const {
  auto it = impl_->carriers.find(entity);
  if (it == impl_->carriers.end()) return nullptr;
  for (const auto& s : it->second.st)
    if (s.spec.id() == pid) return &s.params;
  return nullptr;
}

std::optional<WeaponTrack> PayloadSystem::weapon_track(const std::string& id) const {
  auto it = impl_->weapons.find(id);
  if (it == impl_->weapons.end() || !it->second.alive) return std::nullopt;
  const Weapon& w = it->second;
  WeaponTrack t;
  t.target = w.target;
  t.los_lost = w.los_lost;
  t.coordinate_mode = w.s.coordinate_mode;
  t.locked = !w.target.empty() && !w.s.coordinate_mode && w.s.seeker_locked;
  t.guide_point = w.last.pos;
  return t;
}

std::optional<v1::WeaponEngagementZone> PayloadSystem::compute_wez(
    const std::string& entity_id, const std::string& payload_id, const v1::EntityState& shooter_state,
    const std::optional<WezTargetInput>& target, std::uint64_t sim_time_us, std::uint64_t frame) const {
  auto it = impl_->carriers.find(entity_id);
  if (it == impl_->carriers.end()) return std::nullopt;
  const Station* st = nullptr;
  for (const auto& s : it->second.st) {
    if (s.spec.id() == payload_id) {
      st = &s;
      break;
    }
  }
  if (!st || st->cat != Cat::kWeapon) return std::nullopt;
  WezInput wi;
  wi.entity_id = entity_id;
  wi.payload_id = payload_id;
  wi.weapon_type = st->wtype;
  wi.params = st->wp;
  wi.shooter_pos = to_geo(shooter_state.kinematics().position());
  const auto& v = shooter_state.kinematics().velocity_ned_mps();
  wi.shooter_vel_ned = {v.x(), v.y(), v.z()};
  if (shooter_state.kinematics().has_attitude()) {
    const auto& q = shooter_state.kinematics().attitude();
    wi.shooter_quat_wxyz[0] = q.w();
    wi.shooter_quat_wxyz[1] = q.x();
    wi.shooter_quat_wxyz[2] = q.y();
    wi.shooter_quat_wxyz[3] = q.z();
  }
  wi.target = target;
  wi.sim_time_us = sim_time_us;
  wi.frame = frame;
  return swarm::payload::compute_wez(wi);
}

FrameOutput PayloadSystem::step(const FrameInput& in) {
  Impl& m = *impl_;
  FrameOutput out;
  m.out = &out;
  m.t_us = in.t_us;
  m.frame = in.frame;
  m.ob.clear();
  m.bodies.clear();
  m.ev_seq = 0;
  m.ev_order.clear();
  const bool periodic = m.step_count % m.opt.activity_period_frames == 0;

  // 1. 엔티티 (무장은 내부 상태를 쓴다)
  for (const auto& e : in.entities) {
    const auto& st = e.state;
    if (m.spawned_ids.count(st.id())) continue;
    Body b;
    b.id = st.id();
    b.kind = st.kind();
    b.side = st.side();
    b.pos = to_geo(st.kinematics().position());
    const auto& v = st.kinematics().velocity_ned_mps();
    b.vel = {v.x(), v.y(), v.z()};
    if (st.kinematics().has_attitude()) {
      const auto& q = st.kinematics().attitude();
      b.quat[0] = q.w();
      b.quat[1] = q.x();
      b.quat[2] = q.y();
      b.quat[3] = q.z();
    }
    b.alive = st.alive() && !m.killed.count(b.id);
    b.sensor_fault = e.sensor_fault;
    m.bodies[b.id] = std::move(b);
  }
  for (auto& [id, car] : m.carriers)
    for (auto& s : car.st) s.cmd_this_frame = false;

  // 2. 명령: 엔티티 ID 순, 같은 엔티티 안에서는 받은 순서
  auto by_entity = [](const auto& a, const auto& b) { return a.entity < b.entity; };
  auto sensor_cmds = in.sensor_cmds;
  auto jammer_cmds = in.jammer_cmds;
  auto strike_cmds = in.strike_cmds;
  std::stable_sort(sensor_cmds.begin(), sensor_cmds.end(), by_entity);
  std::stable_sort(jammer_cmds.begin(), jammer_cmds.end(), by_entity);
  std::stable_sort(strike_cmds.begin(), strike_cmds.end(), by_entity);
  for (const auto& c : sensor_cmds) m.on_sensor_cmd(c);
  for (const auto& c : jammer_cmds) m.on_jammer_cmd(c);
  for (const auto& c : strike_cmds) m.on_strike_cmd(c);

  // 3. 무장도 탐지·피격 대상이다
  for (const auto& [id, w] : m.weapons) {
    Body b;
    b.id = id;
    b.kind = w.type == WeaponType::kFpv ? v1::ENTITY_KIND_FPV : v1::ENTITY_KIND_MISSILE;
    b.side = w.side;
    b.pos = w.s.pos;
    b.vel = w.s.vel_ned;
    b.alive = w.alive;
    b.weapon = true;
    m.bodies[id] = std::move(b);
  }

  // 4. 센서 (t_us 상태)
  m.run_sensors(periodic);

  // 5. 무장 t_us → t_us + dt, 탄착·살상반경
  std::map<std::string, std::uint64_t> kill_time;
  m.run_weapons(in.dt_s, kill_time);

  // 6. 재머 (이번 프레임 파괴를 반영)
  m.run_jammers(periodic, kill_time);

  // 7. 탑재 구성 및 동적 WEZ (DEC-119)
  const bool periodic_wez = m.opt.wez_period_us > 0 && m.t_us >= m.next_wez_us;
  if (periodic_wez) {
    while (m.next_wez_us <= m.t_us) m.next_wez_us += m.opt.wez_period_us;
  }
  for (auto& [id, car] : m.carriers) {
    if (!m.body_alive(id)) continue;
    const bool stores_changed = car.loadout_dirty;
    if (stores_changed) {
      car.loadout_dirty = false;
      auto& lo = m.onboard(id).loadout.emplace();
      put_header(lo.mutable_header(), m.t_us, m.frame, id);
      for (const auto& p : loadout(id)) *lo.add_stores() = p;
    }
    if (periodic_wez || stores_changed) {
      const Body& b = m.bodies.at(id);
      for (const auto& s : car.st) {
        if (s.cat != Cat::kWeapon || s.count == 0) continue;
        WezInput wi;
        wi.entity_id = id;
        wi.payload_id = s.spec.id();
        wi.weapon_type = s.wtype;
        wi.params = s.wp;
        wi.shooter_pos = b.pos;
        wi.shooter_vel_ned = b.vel;
        for (int k = 0; k < 4; ++k) wi.shooter_quat_wxyz[k] = b.quat[k];
        wi.sim_time_us = m.t_us;
        wi.frame = m.frame;
        m.onboard(id).wez.push_back(swarm::payload::compute_wez(wi));
      }
    }
  }

  // 8. 출력 조립
  for (auto& [id, o] : m.ob) out.onboard.push_back(std::move(o));
  std::sort(out.deployed.begin(), out.deployed.end(),
            [](const DeployedEntity& a, const DeployedEntity& b) { return a.entity_id < b.entity_id; });
  for (auto it = m.weapons.begin(); it != m.weapons.end();) {
    m.fill_weapon_state(it->second, out.weapons.emplace_back());
    it = it->second.alive ? std::next(it) : m.weapons.erase(it);
  }
  std::sort(out.killed.begin(), out.killed.end());
  {
    std::vector<std::size_t> idx(out.events.size());
    for (std::size_t i = 0; i < idx.size(); ++i) idx[i] = i;
    std::stable_sort(idx.begin(), idx.end(), [&](std::size_t a, std::size_t b) { return m.ev_order[a] < m.ev_order[b]; });
    std::vector<v1::TruthEvent> sorted;
    sorted.reserve(idx.size());
    for (auto i : idx) sorted.push_back(std::move(out.events[i]));
    out.events = std::move(sorted);
  }
  ++m.step_count;
  m.out = nullptr;
  return out;
}

}  // namespace swarm::payload
