// TC-CORE-002~012: SimCore 단위 시험 (InMemoryBus, 목 동역학)
// TC-CORE-013~017: WP2 동역학 통합, 지면 충돌, 스크립트 경로, 고장 주입
// TC-CORE-019~023: 동역학 매개변수 (DEC-035)
// TC-CORE-036~039: DEM 지형 충돌·가시선, JamZone 재발행, ID·재머 적재 검증 (DEC-053, DEC-052, DEC-050, DEC-049)
// TC-CORE-041: DEM 아래 시작 공중 엔티티 적재 경고·시작 프레임 kill (DEC-060)
// TC-CORE-043: onboard/<id>/SystemStatus 변화·1 Hz 발행, 다중 고장, 결정성 (DEC-073)
// TC-CORE-044~045: 항법·제어 일괄 메시지 (DEC-081)
// TC-CORE-046: 모의 시각 기준 epoch_utc_us 채우기 (DEC-098)
// TC-CORE-047: sim/ctrl/scenario 조회 응답 (DEC-109)
// TC-CORE-049: onboard/<id>/WeaponEngagementZone 1 Hz·잔량변화 발행 및 StrikeActivity.time_to_impact_s 통합 검증 (DEC-119, DEC-124)
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <limits>
#include <numbers>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#include "swarm/api/bus.hpp"
#include "swarm/api/keys.hpp"
#include "swarm/core/mock_dynamics.hpp"
#include "swarm/core/scenario.hpp"
#include "swarm/core/sim_core.hpp"
#include "swarm/core/wp2_dynamics.hpp"
#include "swarm/dyn/models.hpp"
#include "swarm/dyn/terrain.hpp"
#include "swarm/v1/mp.pb.h"
#include "swarm/v1/truth.pb.h"

namespace {

using namespace swarm;
using namespace std::chrono_literals;
using Clock = core::SimCore::Clock;

int g_failures = 0;

#define CHECK(cond)                                                    \
  do {                                                                 \
    if (!(cond)) {                                                     \
      std::fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
      ++g_failures;                                                    \
    }                                                                  \
  } while (0)

template <class T>
T decode(const Sample& s) {
  T m;
  (void)m.ParseFromArray(s.payload.data(), static_cast<int>(s.payload.size()));
  return m;
}

template <class T>
void put(Bus& bus, const std::string& key, const T& msg) {
  const std::string b = msg.SerializeAsString();
  bus.put(key, {reinterpret_cast<const std::uint8_t*>(b.data()), b.size()},
          protobuf_encoding(msg.GetDescriptor()->full_name()));
}

// Agent의 일괄 제어 (DEC-081). 항목의 header.source가 기체 ID다
void put_controls(Bus& bus, const std::string& participant,
                  const std::vector<std::pair<std::string, v1::ControlOutput>>& controls) {
  v1::ControlBatch b;
  for (const auto& [id, c] : controls) {
    auto* out = b.add_controls();
    *out = c;
    out->mutable_header()->set_source(id);
  }
  put(bus, keys::control_batch(participant), b);
}

void put_control(Bus& bus, const std::string& id, const v1::ControlOutput& c,
                 const std::string& participant = "agent-host-1") {
  put_controls(bus, participant, {{id, c}});
}

// 버스에서 받은 메시지를 모은다
struct Recorder {
  std::vector<v1::ClockTick> ticks;
  std::vector<v1::TruthFrame> truths;
  std::vector<v1::SimStatus> statuses;
  std::vector<v1::NavigationReport> navs;  // 배치를 풀어 수신 순으로 모은다
  std::vector<v1::NavigationBatch> nav_batches;
  std::vector<v1::TruthEvent> events;
  std::vector<v1::EntityParams> params;
  std::vector<std::string> truth_bytes;
  std::vector<std::unique_ptr<Subscription>> subs;

  explicit Recorder(Bus& bus) {
    subs.push_back(bus.subscribe(keys::kClockTick, [this](const Sample& s) { ticks.push_back(decode<v1::ClockTick>(s)); }));
    subs.push_back(bus.subscribe(keys::kTruthState, [this](const Sample& s) {
      truths.push_back(decode<v1::TruthFrame>(s));
      truth_bytes.emplace_back(s.payload.begin(), s.payload.end());
      CHECK(s.encoding == "application/protobuf;swarm.v1.TruthFrame");
    }));
    subs.push_back(
        bus.subscribe(keys::kSimCtrlStatus, [this](const Sample& s) { statuses.push_back(decode<v1::SimStatus>(s)); }));
    subs.push_back(
        bus.subscribe(std::string(keys::kNavigationBatch), [this](const Sample& s) {
          CHECK(s.encoding == "application/protobuf;swarm.v1.NavigationBatch");
          nav_batches.push_back(decode<v1::NavigationBatch>(s));
          for (const auto& r : nav_batches.back().reports()) navs.push_back(r);
        }));
    subs.push_back(bus.subscribe("truth/event/**", [this](const Sample& s) { events.push_back(decode<v1::TruthEvent>(s)); }));
    subs.push_back(bus.subscribe("sim/param/**", [this](const Sample& s) {
      params.push_back(decode<v1::EntityParams>(s));
      CHECK(s.encoding == "application/protobuf;swarm.v1.EntityParams");
      CHECK(s.key == "sim/param/" + params.back().entity_id() + "/dynamics");
    }));
  }
};

v1::SimCommand start_cmd(v1::RunMode mode, double rate, std::uint32_t hz = 50, std::uint64_t seed = 7) {
  v1::SimCommand c;
  c.set_issuer("ui-test");
  auto* s = c.mutable_start();
  s->set_mode(mode);
  s->set_rate(rate);
  s->set_frame_hz(hz);
  s->set_seed(seed);
  return c;
}

v1::SimCommand simple(std::function<void(v1::SimCommand&)> f) {
  v1::SimCommand c;
  c.set_issuer("ui-test");
  f(c);
  return c;
}

// 북쪽으로 25 m/s 등속 비행하는 기체 1대 + GCS
core::Scenario one_uav() {
  core::Scenario sc;
  sc.name = "one";
  v1::EntitySpec u;
  u.set_id("uav-001");
  u.set_kind(v1::ENTITY_KIND_UAV);
  u.set_side(v1::SIDE_BLUE);
  u.set_dynamics(v1::DYNAMICS_KIND_DOF2);
  u.mutable_initial()->mutable_position()->set_lat_deg(37.0);
  u.mutable_initial()->mutable_position()->set_lon_deg(127.0);
  u.mutable_initial()->mutable_position()->set_alt_m(500.0);
  u.mutable_initial()->mutable_velocity_ned_mps()->set_x(25.0);
  sc.entities.push_back(u);
  v1::EntitySpec g;
  g.set_id("gcs-01");
  g.set_kind(v1::ENTITY_KIND_GCS);
  g.set_dynamics(v1::DYNAMICS_KIND_STATIC);
  g.mutable_initial()->mutable_position()->set_lat_deg(36.9);
  sc.entities.push_back(g);
  return sc;
}

// lockstep 준비 신호: 첫 틱 전의 FrameDone{frame=0} (DEC-037)
void ready(Bus& bus, const char* participant) {
  v1::FrameDone d;
  d.set_participant(participant);
  d.set_frame(0);
  put(bus, keys::clock_done(participant), d);
}

core::CoreConfig quiet(std::vector<std::string> participants = {}) {
  core::CoreConfig cfg;
  cfg.participants = std::move(participants);
  cfg.log = [](const std::string&) {};
  return cfg;
}

// TC-CORE-002: FREERUN 최대 속도는 poll마다 한 프레임 진행하고, 프레임마다 tick·truth를 발행한다
void test_freerun_progress() {
  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::mock::provider(), quiet());
  CHECK(sim.load(core::builtin_scenario(20)));
  CHECK(sim.state() == v1::SIM_RUN_STATE_LOADED);
  CHECK(rec.truths.size() == 1);  // 불러온 직후 초기 상태
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 100));
  const auto t = Clock::now();
  for (int i = 0; i < 10; ++i) CHECK(sim.poll(t));
  CHECK(sim.frame() == 10);
  CHECK(sim.dt_us() == 10000);
  CHECK(sim.sim_time_us() == 100000);
  CHECK(rec.ticks.size() == 11);  // tick 0..10
  CHECK(rec.ticks.back().frame() == 10 && rec.ticks.back().sim_time_us() == 100000);
  CHECK(rec.ticks.back().mode() == v1::RUN_MODE_FREERUN && rec.ticks.back().dt_us() == 10000);
  CHECK(rec.truths.size() == 12);
  CHECK(rec.truths.back().entities_size() == 21);
  CHECK(rec.truths.back().header().frame() == 10);
  CHECK(rec.navs.size() == 11 * 20);  // GCS는 NavigationReport 대상이 아니다
}

// TC-CORE-003: REALTIME은 dt마다 진행하고, 한 프레임 이상 늦으면 overrun을 센다. 배속 명령은 무시한다
void test_realtime_pacing() {
  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::mock::provider(), quiet());
  sim.load(one_uav());
  const auto t0 = Clock::now();
  sim.submit(start_cmd(v1::RUN_MODE_REALTIME, 5.0, 50));
  CHECK(!sim.poll(t0));
  CHECK(sim.rate() == 1.0);  // REALTIME은 배속 1
  CHECK(!sim.poll(t0 + 19ms));
  CHECK(sim.poll(t0 + 20ms));
  CHECK(!sim.poll(t0 + 39ms));
  CHECK(sim.poll(t0 + 40ms));
  CHECK(sim.frame() == 2 && sim.frame_overruns() == 0);
  CHECK(sim.poll(t0 + 200ms));  // 기한 60 ms보다 140 ms 늦음
  CHECK(sim.frame_overruns() == 1);
  CHECK(!sim.poll(t0 + 210ms));
  CHECK(sim.poll(t0 + 220ms));  // 기준점을 다시 잡은 뒤 20 ms 간격
  sim.submit(simple([](auto& c) { c.mutable_set_rate()->set_rate(4.0); }));
  sim.poll(t0 + 221ms);
  CHECK(sim.rate() == 1.0);
}

// TC-CORE-004: LOCKSTEP은 모든 참여자의 FrameDone(N)을 받아야 N+1로 간다
void test_lockstep_barrier() {
  InMemoryBus bus;
  core::SimCore sim(bus, core::mock::provider(), quiet({"agent-host-1", "agent-host-2"}));
  sim.load(one_uav());
  ready(bus, "agent-host-1");
  ready(bus, "agent-host-2");
  sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0));
  const auto t = Clock::now();
  auto done = [&](const char* p, std::uint64_t f) {
    v1::FrameDone d;
    d.set_participant(p);
    d.set_frame(f);
    put(bus, keys::clock_done(p), d);
  };
  CHECK(!sim.poll(t));
  CHECK(sim.frame() == 0);
  done("agent-host-1", 0);
  CHECK(!sim.poll(t));  // 한쪽만 완료
  done("agent-uuu-9", 0);  // 등록되지 않은 참여자는 무시
  CHECK(!sim.poll(t));
  done("agent-host-2", 0);
  CHECK(sim.poll(t));
  CHECK(sim.frame() == 1);
  CHECK(!sim.poll(t));  // frame 1 완료 대기
  done("agent-host-1", 0);  // 지난 프레임 완료는 장벽을 풀지 않는다
  done("agent-host-2", 1);
  CHECK(!sim.poll(t));
  done("agent-host-1", 1);
  CHECK(sim.poll(t));
  CHECK(sim.frame() == 2);
}

// TC-CORE-005: LOCKSTEP 결정론. 같은 시드·같은 입력이면 truth 바이트열이 같다
void test_lockstep_determinism() {
  auto run_once = [] {
    InMemoryBus bus;
    Recorder rec(bus);
    core::CoreConfig cfg = quiet({"agent-host-1"});
    cfg.nav_noise = [](const std::string&, v1::NavigationReport& nav, std::mt19937_64& rng) {
      std::normal_distribution<double> n(0.0, 3.0);
      nav.mutable_kinematics()->mutable_position()->set_alt_m(nav.kinematics().position().alt_m() + n(rng));
      nav.set_position_sigma_m(3.0);
    };
    core::SimCore sim(bus, core::mock::provider(), cfg);
    // 참여자: tick(N)을 받으면 선회 명령을 보내고 완료를 알린다
    auto sub = bus.subscribe(keys::kClockTick, [&](const Sample& s) {
      const auto tick = decode<v1::ClockTick>(s);
      v1::ControlOutput c;
      c.mutable_kinematic()->set_speed_mps(25.0 + 0.1 * static_cast<double>(tick.frame()));
      c.mutable_kinematic()->set_heading_rate_rps(0.05);
      put_control(bus, "uav-001", c);
      v1::FrameDone d;
      d.set_participant("agent-host-1");
      d.set_frame(tick.frame());
      put(bus, keys::clock_done("agent-host-1"), d);
    });
    sim.load(one_uav());
    ready(bus, "agent-host-1");
    sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 50, 42));
    const auto t = Clock::now();
    // 완료 신호는 다음 poll에서 반영되므로 진행하지 않는 poll이 섞인다
    for (int i = 0; i < 300 && sim.frame() < 100; ++i) sim.poll(t);
    CHECK(sim.frame() == 100);
    std::string navs;
    for (const auto& n : rec.navs) navs += n.SerializeAsString();
    return rec.truth_bytes.back() + navs;
  };
  const auto a = run_once(), b = run_once();
  CHECK(!a.empty() && a == b);
}

// TC-CORE-006: 일시정지·스텝·재개·배속
void test_pause_step_rate() {
  InMemoryBus bus;
  core::SimCore sim(bus, core::mock::provider(), quiet());
  sim.load(one_uav());
  const auto t0 = Clock::now();
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 2.0, 50));  // 20 ms 프레임을 10 ms마다
  sim.poll(t0);
  CHECK(sim.poll(t0 + 10ms) && sim.frame() == 1);
  sim.submit(simple([](auto& c) { c.mutable_pause(); }));
  CHECK(!sim.poll(t0 + 100ms));
  CHECK(sim.state() == v1::SIM_RUN_STATE_PAUSED && sim.frame() == 1);
  sim.submit(simple([](auto& c) { c.mutable_step()->set_frames(3); }));
  CHECK(sim.poll(t0 + 100ms));  // 스텝은 배속 기한과 무관하게 바로 진행
  CHECK(sim.poll(t0 + 100ms));
  CHECK(sim.poll(t0 + 100ms));
  CHECK(!sim.poll(t0 + 100ms));
  CHECK(sim.frame() == 4 && sim.state() == v1::SIM_RUN_STATE_PAUSED);
  sim.submit(simple([](auto& c) { c.mutable_resume(); }));
  CHECK(!sim.poll(t0 + 200ms));  // 재개 시점이 새 기준점
  CHECK(sim.poll(t0 + 210ms) && sim.frame() == 5);
  sim.submit(simple([](auto& c) { c.mutable_set_rate()->set_rate(10.0); }));  // 2 ms 간격
  CHECK(!sim.poll(t0 + 211ms));  // 배속 변경 시점(211 ms)이 새 기준점
  CHECK(!sim.poll(t0 + 212ms));
  CHECK(sim.poll(t0 + 213ms) && sim.frame() == 6);
  CHECK(sim.rate() == 10.0);
  sim.submit(simple([](auto& c) { c.mutable_set_rate()->set_rate(0.0); }));  // 최대 속도
  CHECK(sim.poll(t0 + 213ms) && sim.poll(t0 + 213ms));
  CHECK(sim.frame() == 8);
}

// TC-CORE-007: truth/state와 NavigationReport 내용. 등속 비행 해석해와 비교
void test_truth_and_nav() {
  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::mock::provider(), quiet());
  sim.load(one_uav());
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  const auto t = Clock::now();
  for (int i = 0; i < 500; ++i) sim.poll(t);  // 10 s
  const auto& tf = rec.truths.back();
  CHECK(tf.header().sim_time_us() == 10000000 && tf.header().source() == "core-0");
  CHECK(tf.entities_size() == 2);
  const auto& u = tf.entities(0);
  CHECK(u.id() == "uav-001" && u.kind() == v1::ENTITY_KIND_UAV && u.alive());
  const double expect_lat = 37.0 + 25.0 * 10.0 / core::mock::kEarthRadiusM * 180.0 / std::numbers::pi;
  CHECK(std::abs(u.kinematics().position().lat_deg() - expect_lat) < 1e-9);
  CHECK(std::abs(u.kinematics().position().lon_deg() - 127.0) < 1e-12);
  CHECK(std::abs(u.kinematics().velocity_ned_mps().x() - 25.0) < 1e-9);
  CHECK(std::abs(u.kinematics().attitude().w() - 1.0) < 1e-12);  // 북쪽 수평 비행
  const auto& g = tf.entities(1);
  CHECK(g.id() == "gcs-01" && std::abs(g.kinematics().position().lat_deg() - 36.9) < 1e-12);

  const auto& nav = rec.navs.back();
  CHECK(nav.header().source() == "uav-001" && nav.header().frame() == 500 && nav.header().seq() == 500);
  CHECK(nav.kinematics().SerializeAsString() == u.kinematics().SerializeAsString());  // 잡음 훅 없음 = 참값
}

// TC-CORE-008: ControlOutput → 동역학 입력. 형식이 맞지 않으면 버리고 이전 입력을 유지한다
void test_control_input() {
  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::mock::provider(), quiet());
  sim.load(one_uav());
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  const auto t = Clock::now();
  sim.poll(t);
  v1::ControlOutput c;
  c.mutable_kinematic()->set_speed_mps(25.0);
  c.mutable_kinematic()->set_heading_rate_rps(std::numbers::pi / 2 / 10.0);  // 10 s에 90°
  put_control(bus, "uav-001", c);
  v1::ControlOutput bad;
  bad.mutable_actuator()->set_throttle(1.0);
  for (int i = 0; i < 500; ++i) {
    if (i == 250) put_control(bus, "uav-001", bad);
    sim.poll(t);
  }
  CHECK(sim.control_mismatches() == 1);
  const auto& v = rec.truths.back().entities(0).kinematics().velocity_ned_mps();
  CHECK(std::abs(v.x()) < 1e-6 && std::abs(v.y() - 25.0) < 1e-6);  // 동쪽으로 선회 완료
}

// TC-CORE-009: 시나리오 JSON, 명령 검증, 상태 보고, 초기화, 격추 고장
void test_scenario_status_reset() {
  const std::string json = R"({
    "name": "json-demo", "frame_hz": 60, "mode": "lockstep", "rate": 0, "seed": 3,
    "participants": ["agent-host-1"],
    "entities": [
      {"id": "uav-001", "kind": "ENTITY_KIND_UAV", "side": "SIDE_BLUE", "dynamics": "DYNAMICS_KIND_DOF3",
       "initial": {"position": {"latDeg": 37.5, "lonDeg": 127.0, "altM": 800},
                   "velocityNedMps": {"x": 0, "y": 20, "z": 0}}, "futureField": 1},
      {"id": "tgt-001", "kind": "ENTITY_KIND_GROUND_TARGET", "side": "SIDE_RED", "dynamics": "DYNAMICS_KIND_SCRIPTED",
       "initial": {"position": {"lat_deg": 37.6, "lon_deg": 127.1}}}
    ]})";
  const auto sc = core::parse_scenario_json(json);
  CHECK(sc.name == "json-demo" && sc.frame_hz == 60 && sc.mode == v1::RUN_MODE_LOCKSTEP && sc.seed == 3);
  CHECK(sc.participants.size() == 1 && sc.entities.size() == 2);
  CHECK(sc.entities[0].dynamics() == v1::DYNAMICS_KIND_DOF3);
  CHECK(sc.entities[1].initial().position().lat_deg() == 37.6);

  bool threw = false;
  try {
    core::parse_scenario_json(R"({"entities": 3})");
  } catch (const std::invalid_argument&) {
    threw = true;
  }
  CHECK(threw);

  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::mock::provider(), quiet());

  // 형식이 잘못된 ID는 불러오기 실패
  auto bad = one_uav();
  bad.entities[0].set_id("UAV_1");
  CHECK(!sim.load(bad) && sim.state() == v1::SIM_RUN_STATE_IDLE);  // 예외 없이 거부 (DEC-038)

  // sim/ctrl/cmd 버스 경로로 불러오기
  v1::SimCommand load;
  load.mutable_load()->set_scenario_json(json);
  put(bus, std::string(keys::kSimCtrlCmd), load);
  const auto t = Clock::now();
  sim.poll(t);
  CHECK(sim.state() == v1::SIM_RUN_STATE_LOADED && sim.entities().size() == 2);
  CHECK(rec.statuses.back().state() == v1::SIM_RUN_STATE_LOADED && rec.statuses.back().scenario_name() == "json-demo");

  sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 120));  // 50..100 밖이면 거부
  sim.poll(t);
  CHECK(sim.state() == v1::SIM_RUN_STATE_LOADED);

  // Start.frame_hz가 0이면 시나리오 값(60 Hz)을 쓴다. 장벽 참여자는 시나리오에서 온다
  ready(bus, "agent-host-1");
  sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 0));
  sim.poll(t);
  CHECK(sim.state() == v1::SIM_RUN_STATE_RUNNING && sim.frame_hz() == 60 && sim.dt_us() == 16666);
  CHECK(rec.statuses.back().state() == v1::SIM_RUN_STATE_RUNNING && rec.statuses.back().entity_count() == 2);
  for (std::uint64_t f = 0; f < 3; ++f) {
    v1::FrameDone d;
    d.set_participant("agent-host-1");
    d.set_frame(f);
    put(bus, keys::clock_done("agent-host-1"), d);
    CHECK(sim.poll(t));
  }
  CHECK(sim.frame() == 3);

  v1::SimCommand kill;
  kill.mutable_fault()->set_entity_id("uav-001");
  kill.mutable_fault()->set_fault(v1::FAULT_KIND_KILL);
  sim.submit(kill);
  sim.poll(t);
  CHECK(!sim.entities().alive(0));
  CHECK(rec.events.size() == 1 && rec.events[0].kill().entity_id() == "uav-001");

  const auto initial = rec.truths.front().entities(0).SerializeAsString();
  sim.submit(simple([](auto& c) { c.mutable_reset(); }));
  sim.poll(t);
  CHECK(sim.state() == v1::SIM_RUN_STATE_LOADED && sim.frame() == 0 && sim.entities().alive(0));
  CHECK(rec.truths.back().entities(0).SerializeAsString() == initial);

  sim.submit(simple([](auto& c) { c.mutable_shutdown(); }));
  sim.poll(t);
  CHECK(sim.state() == v1::SIM_RUN_STATE_STOPPED);
  CHECK(rec.statuses.back().state() == v1::SIM_RUN_STATE_STOPPED);
}

// TC-CORE-010: run() 실시간 루프. 50 Hz로 25 프레임이면 약 0.5 s
void test_run_loop() {
  InMemoryBus bus;
  core::CoreConfig cfg = quiet();
  cfg.stop_after_frames = 25;
  core::SimCore sim(bus, core::mock::provider(), cfg);
  sim.load(core::builtin_scenario(20));
  sim.submit(start_cmd(v1::RUN_MODE_REALTIME, 1.0, 50));
  const auto t0 = Clock::now();
  sim.run();
  const double wall = std::chrono::duration<double>(Clock::now() - t0).count();
  CHECK(sim.frame() == 25 && sim.state() == v1::SIM_RUN_STATE_STOPPED);
  CHECK(wall > 0.45 && wall < 0.75);
}

// TC-CORE-012: proto 시나리오(LoadScenario.scenario)와 RunSpec.participants (DEC-024, DEC-025)
void test_proto_scenario() {
  v1::Scenario msg;
  msg.set_name("proto-demo");
  msg.mutable_run()->set_mode(v1::RUN_MODE_LOCKSTEP);
  msg.mutable_run()->set_frame_hz(60);
  msg.mutable_run()->set_seed(7);
  msg.mutable_run()->add_participants("agent-host-1");
  for (const auto& e : one_uav().entities) *msg.add_entities() = e;

  const auto sc = core::from_proto(msg);
  CHECK(sc.name == "proto-demo" && sc.frame_hz == 60 && sc.mode == v1::RUN_MODE_LOCKSTEP && sc.seed == 7);
  CHECK(sc.participants == std::vector<std::string>{"agent-host-1"} && sc.entities.size() == 2);
  CHECK(sc.rate == 1.0);  // 0은 기본값 유지

  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::mock::provider(), quiet());
  v1::SimCommand load;
  *load.mutable_load()->mutable_scenario() = msg;
  put(bus, std::string(keys::kSimCtrlCmd), load);
  sim.poll(Clock::now());
  CHECK(sim.state() == v1::SIM_RUN_STATE_LOADED && sim.entities().size() == 2);
  CHECK(rec.statuses.back().scenario_name() == "proto-demo");
}

// ---------------------------------------------------------------- WP2 동역학 통합 (TC-CORE-013~017)

core::Wp2DynamicsOptions flat(double elevation_m, std::string integrator = "rk45") {
  core::Wp2DynamicsOptions o;
  o.integrator = std::move(integrator);
  o.terrain_flat_m = elevation_m;
  return o;
}

// FREERUN 최대 속도로 n 프레임 진행한다
void run_frames(core::SimCore& sim, std::uint64_t n) {
  const auto t = Clock::now();
  const auto target = sim.frame() + n;
  while (sim.frame() < target) CHECK(sim.poll(t));
}

v1::SimCommand fault_cmd(const char* id, v1::FaultKind kind, double duration_s = 0.0, bool clear = false) {
  v1::SimCommand c;
  c.set_issuer("ui-test");
  c.mutable_fault()->set_entity_id(id);
  c.mutable_fault()->set_fault(kind);
  c.mutable_fault()->set_duration_s(duration_s);
  c.mutable_fault()->set_clear(clear);
  return c;
}

double ground_speed(const v1::EntityState& e) {
  return std::hypot(e.kinematics().velocity_ned_mps().x(), e.kinematics().velocity_ned_mps().y());
}

const v1::EntityState& entity(const v1::TruthFrame& tf, const std::string& id) {
  for (const auto& e : tf.entities())
    if (e.id() == id) return e;
  throw std::runtime_error("no entity " + id);
}

// 국소 평면 근사 북·동 거리(m). WGS84 곡률 반경
void north_east_m(double lat0, double lon0, double lat, double lon, double& n, double& e) {
  const double r = std::numbers::pi / 180.0, a = 6378137.0, e2 = 6.69437999014e-3;
  const double s = std::sin(lat0 * r), w = 1.0 - e2 * s * s;
  n = (lat - lat0) * r * a * (1.0 - e2) / (w * std::sqrt(w));
  e = (lon - lon0) * r * a / std::sqrt(w) * std::cos(lat0 * r);
}

// TC-CORE-013: WP2 2/3-DoF 모델(rk45)로 20대 lockstep 결정론. DynamicsKind → WP2 모델
void test_wp2_lockstep_determinism() {
  auto scenario = [] {
    auto sc = core::builtin_scenario(20);
    for (std::size_t i = 1; i < sc.entities.size(); i += 2) {
      sc.entities[i].set_dynamics(v1::DYNAMICS_KIND_DOF3);
      sc.entities[i].set_airframe("skywalker_x8");
    }
    return sc;
  };
  auto run_once = [&](std::string& model_names) {
    InMemoryBus bus;
    Recorder rec(bus);
    core::CoreConfig cfg = quiet({"agent-host-1"});
    cfg.nav_noise = [](const std::string&, v1::NavigationReport& nav, std::mt19937_64& rng) {
      std::normal_distribution<double> n(0.0, 2.0);
      nav.mutable_kinematics()->mutable_position()->set_alt_m(nav.kinematics().position().alt_m() + n(rng));
    };
    core::SimCore sim(bus, core::wp2_provider(), cfg);
    // 참여자: 기체마다 다른 선회 명령(2-DoF는 heading_rate, 3-DoF는 bank)을 보내고 완료를 알린다
    auto sub = bus.subscribe(keys::kClockTick, [&](const Sample& s) {
      const auto tick = decode<v1::ClockTick>(s);
      std::vector<std::pair<std::string, v1::ControlOutput>> controls;
      for (int i = 1; i <= 20; ++i) {
        char id[16];
        std::snprintf(id, sizeof id, "uav-%03d", i);
        v1::ControlOutput c;
        auto* k = c.mutable_kinematic();
        k->set_speed_mps(22.0 + 0.2 * i);
        k->set_heading_rate_rps(0.01 * i * std::sin(0.01 * static_cast<double>(tick.frame())));
        k->set_bank_rad(0.02 * i);
        k->set_climb_rate_mps(i % 3 - 1.0);
        controls.emplace_back(id, c);
      }
      put_controls(bus, "agent-host-1", controls);
      v1::FrameDone d;
      d.set_participant("agent-host-1");
      d.set_frame(tick.frame());
      put(bus, keys::clock_done("agent-host-1"), d);
    });
    CHECK(sim.load(scenario()));
    ready(bus, "agent-host-1");
    model_names.clear();
    for (std::size_t i = 0; i < sim.entities().size(); ++i)
      model_names += sim.entities().model(i) ? std::string(sim.entities().model(i)->name()) + "," : "-,";
    sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 50, 42));
    const auto t = Clock::now();
    for (int i = 0; i < 1000 && sim.frame() < 250; ++i) sim.poll(t);
    CHECK(sim.frame() == 250);
    CHECK(sim.control_mismatches() == 0);
    // 5 s 동안 명령 속도 쪽으로 움직였다
    const auto& last = rec.truths.back();
    CHECK(std::abs(ground_speed(entity(last, "uav-020")) - 26.0) < 1.0);
    std::string out = rec.truth_bytes.back();
    for (const auto& n : rec.navs) out += n.SerializeAsString();
    return out;
  };
  std::string names_a, names_b;
  const auto a = run_once(names_a), b = run_once(names_b);
  CHECK(!a.empty() && a == b);
  CHECK(names_a.rfind("-,dof3,dof2,dof3,", 0) == 0);  // GCS는 모델 없음
}

// TC-CORE-014: 지면 교차 → kill(cause=ground). 교차 시점에서 멈추고, 지면 위에서 시작하지 않은 엔티티는 제외
void test_ground_kill() {
  for (const char* integ : {"rk45", "rk4"}) {
    InMemoryBus bus;
    Recorder rec(bus);
    core::SimCore sim(bus, core::wp2_provider(flat(50.0, integ)), quiet());
    core::Scenario sc;
    sc.name = "ground";
    v1::EntitySpec u;  // 고도 100.5 m에서 10 m/s로 하강 → 5.05 s에 평지 50 m에 닿는다
    u.set_id("uav-001");
    u.set_kind(v1::ENTITY_KIND_UAV);
    u.set_dynamics(v1::DYNAMICS_KIND_DOF2);
    u.mutable_initial()->mutable_position()->set_lat_deg(37.0);
    u.mutable_initial()->mutable_position()->set_lon_deg(127.0);
    u.mutable_initial()->mutable_position()->set_alt_m(100.5);
    u.mutable_initial()->mutable_velocity_ned_mps()->set_x(20.0);
    u.mutable_initial()->mutable_velocity_ned_mps()->set_z(10.0);
    sc.entities.push_back(u);
    v1::EntitySpec g = u;  // 지면 높이(고도 = 지형)에서 수평으로 달리는 지상 표적(DOF2)
    g.set_id("tgt-001");
    g.set_kind(v1::ENTITY_KIND_GROUND_TARGET);
    g.mutable_initial()->mutable_position()->set_alt_m(50.0);
    g.mutable_initial()->mutable_velocity_ned_mps()->set_z(0.0);
    sc.entities.push_back(g);
    CHECK(sim.load(sc));
    sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
    run_frames(sim, 300);  // 6 s

    CHECK(!sim.entities().alive(0) && sim.entities().alive(1));
    CHECK(rec.events.size() == 1);
    if (!rec.events.empty()) {
      const auto& ev = rec.events[0];
      CHECK(ev.kill().entity_id() == "uav-001" && ev.kill().cause() == "ground");
      CHECK(std::abs(static_cast<double>(ev.header().sim_time_us()) - 5.05e6) < 10.0);
      CHECK(ev.header().frame() == 253);  // 교차 구간 [5.04, 5.06] s(프레임 252) → 처음 죽은 채 발행되는 프레임 253
    }
    const auto& dead = entity(rec.truths.back(), "uav-001");
    CHECK(!dead.alive() && std::abs(dead.kinematics().position().alt_m() - 50.0) < 0.01);
    // 죽은 뒤에는 NavigationReport를 내지 않는다
    std::size_t navs_uav = 0;
    for (const auto& n : rec.navs) navs_uav += n.header().source() == "uav-001";
    CHECK(navs_uav == 253);  // 프레임 0..252
  }
}

// TC-CORE-015: DYNAMICS_KIND_SCRIPTED. 초기 위치 → script_path를 초기 속도 크기로 따라가고 끝점에 멈춘다
void test_scripted_path() {
  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::wp2_provider(), quiet());
  constexpr double lat0 = 37.0, lon0 = 127.0;
  double n1, e1, n2, e2;
  core::Scenario sc;
  sc.name = "scripted";
  v1::EntitySpec t;
  t.set_id("tgt-001");
  t.set_kind(v1::ENTITY_KIND_GROUND_TARGET);
  t.set_side(v1::SIDE_RED);
  t.set_dynamics(v1::DYNAMICS_KIND_SCRIPTED);
  t.mutable_initial()->mutable_position()->set_lat_deg(lat0);
  t.mutable_initial()->mutable_position()->set_lon_deg(lon0);
  t.mutable_initial()->mutable_velocity_ned_mps()->set_y(10.0);  // 크기만 쓴다
  auto* p1 = t.add_script_path();  // 북쪽 약 1 km
  p1->set_lat_deg(lat0 + 0.009);
  p1->set_lon_deg(lon0);
  auto* p2 = t.add_script_path();  // 다시 동쪽 약 1 km
  p2->set_lat_deg(lat0 + 0.009);
  p2->set_lon_deg(lon0 + 0.0112);
  north_east_m(lat0, lon0, p1->lat_deg(), p1->lon_deg(), n1, e1);
  north_east_m(p1->lat_deg(), lon0, p2->lat_deg(), p2->lon_deg(), n2, e2);
  sc.entities.push_back(t);
  v1::EntitySpec fixed = t;  // 경로가 없으면 초기 위치 고정
  fixed.set_id("tgt-002");
  fixed.clear_script_path();
  sc.entities.push_back(fixed);
  CHECK(sim.load(sc));
  CHECK(sim.entities().model(0) && sim.entities().model(0)->name() == "scripted" && !sim.entities().model(1));
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));

  auto at = [&](double& n, double& e, double& vn, double& ve) {
    const auto& k = entity(rec.truths.back(), "tgt-001").kinematics();
    north_east_m(lat0, lon0, k.position().lat_deg(), k.position().lon_deg(), n, e);
    vn = k.velocity_ned_mps().x();
    ve = k.velocity_ned_mps().y();
  };
  double n, e, vn, ve;
  run_frames(sim, 2500);  // 50 s: 첫 구간 500 m
  at(n, e, vn, ve);
  CHECK(std::abs(n - 500.0) < 1.0 && std::abs(e) < 0.1);
  CHECK(std::abs(vn - 10.0) < 1e-9 && std::abs(ve) < 1e-9);
  const double t_corner = n1 / 10.0;
  run_frames(sim, static_cast<std::uint64_t>((t_corner + 50.0) * 50) - 2500);  // 모퉁이 + 50 s
  at(n, e, vn, ve);
  CHECK(std::abs(n - n1) < 1.0 && std::abs(e - 500.0) < 1.0);
  CHECK(std::abs(ve - 10.0) < 1e-9 && std::abs(vn) < 1e-9);
  run_frames(sim, 100 * 50);  // 끝점 지나 정지
  at(n, e, vn, ve);
  CHECK(std::abs(n - n1) < 1.0 && std::abs(e - e2) < 1.0 && vn == 0.0 && ve == 0.0);
  const auto& f = entity(rec.truths.back(), "tgt-002").kinematics().position();
  CHECK(f.lat_deg() == lat0 && f.lon_deg() == lon0);
  // 고도 0 m = 평지에서 시작했으므로 지면 이벤트가 걸리지 않는다
  CHECK(sim.entities().alive(0) && rec.events.empty());
}

// TC-CORE-016: InjectFault ENGINE(속도 명령 최소, 기간 후 복귀), NAV(NavigationReport 중단·해제), SENSOR(기록),
//              LINK_CUT·GCS_LINK_CUT은 효과 없이 기록만(SystemStatus용, IMP-CORE-028), Reset 시 해제
void test_faults() {
  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::wp2_provider(), quiet());
  auto sc = one_uav();
  sc.entities[0].set_airframe("skywalker_x8");  // 최소 속도 12 m/s
  CHECK(sim.load(sc));
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  run_frames(sim, 50);
  CHECK(std::abs(ground_speed(entity(rec.truths.back(), "uav-001")) - 25.0) < 1e-6);

  sim.submit(fault_cmd("uav-001", v1::FAULT_KIND_ENGINE, 3.0));
  run_frames(sim, 150);  // 3 s: 25 → 12 + 13·e^-3 ≈ 12.65
  CHECK(std::abs(ground_speed(entity(rec.truths.back(), "uav-001")) - 12.65) < 0.1);
  CHECK(!sim.fault_active("uav-001", v1::FAULT_KIND_ENGINE));  // 기간이 지나 풀렸다
  run_frames(sim, 500);  // 마지막 명령(25 m/s)으로 돌아간다
  CHECK(std::abs(ground_speed(entity(rec.truths.back(), "uav-001")) - 25.0) < 0.01);

  auto navs = [&] {
    std::size_t c = 0;
    for (const auto& n : rec.navs) c += n.header().source() == "uav-001";
    return c;
  };
  sim.submit(fault_cmd("uav-001", v1::FAULT_KIND_NAV));
  sim.poll(Clock::now());
  CHECK(sim.fault_active("uav-001", v1::FAULT_KIND_NAV));
  const auto before = navs();
  run_frames(sim, 20);
  CHECK(navs() == before);
  sim.submit(fault_cmd("uav-001", v1::FAULT_KIND_NAV, 0.0, true));
  run_frames(sim, 20);
  CHECK(navs() == before + 20 && !sim.fault_active("uav-001", v1::FAULT_KIND_NAV));

  sim.submit(fault_cmd("uav-001", v1::FAULT_KIND_SENSOR));
  sim.submit(fault_cmd("uav-001", v1::FAULT_KIND_LINK_CUT));
  sim.submit(fault_cmd("uav-001", v1::FAULT_KIND_GCS_LINK_CUT));
  sim.submit(fault_cmd("gcs-01", v1::FAULT_KIND_ENGINE));  // 모델 없는 엔티티
  run_frames(sim, 1);
  CHECK(sim.fault_active("uav-001", v1::FAULT_KIND_SENSOR));
  // 링크 차단은 효과 없이 SystemStatus용으로만 기록한다 (IMP-CORE-028)
  CHECK(sim.fault_active("uav-001", v1::FAULT_KIND_LINK_CUT) && !sim.fault_active("gcs-01", v1::FAULT_KIND_ENGINE));
  CHECK(sim.entities().alive(0) && rec.events.empty());

  sim.submit(simple([](auto& c) { c.mutable_reset(); }));
  sim.poll(Clock::now());
  CHECK(!sim.fault_active("uav-001", v1::FAULT_KIND_SENSOR));

  // 목 공급자에는 engine_out이 없으므로 ENGINE을 처리하지 않는다
  InMemoryBus bus2;
  core::SimCore mock(bus2, core::mock::provider(), quiet());
  mock.load(one_uav());
  mock.submit(fault_cmd("uav-001", v1::FAULT_KIND_ENGINE));
  mock.poll(Clock::now());
  CHECK(!mock.fault_active("uav-001", v1::FAULT_KIND_ENGINE));
}

// TC-CORE-017: WP2 공급자 설정. 적분기 이름 검사, airframe 파라미터, rk4/rk45 결과 일치, 바람 반영(DEC-023)
void test_wp2_provider() {
  bool threw = false;
  try {
    core::wp2_provider(flat(0.0, "euler"));
  } catch (const std::invalid_argument&) {
    threw = true;
  }
  CHECK(threw);
  CHECK(core::airframe_params(v1::DYNAMICS_KIND_DOF2, "skywalker_x8").at("min_speed_mps") == 12.0);
  CHECK(core::airframe_params(v1::DYNAMICS_KIND_DOF3, "aerosonde").count("max_bank_rad") == 1);
  CHECK(core::airframe_params(v1::DYNAMICS_KIND_DOF2, "aerosonde").count("max_bank_rad") == 0);
  CHECK(core::airframe_params(v1::DYNAMICS_KIND_DOF2, "generic").empty());

  auto final_state = [](const char* integ, double wind_e) {
    InMemoryBus bus;
    Recorder rec(bus);
    auto p = core::wp2_provider(flat(0.0, integ));
    p.env.wind_ned_mps[1] = wind_e;
    core::SimCore sim(bus, std::move(p), quiet());
    sim.load(one_uav());
    sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
    run_frames(sim, 500);  // 10 s
    return entity(rec.truths.back(), "uav-001").kinematics();
  };
  const auto a = final_state("rk45", 0.0), b = final_state("rk4", 0.0), w = final_state("rk45", 5.0);
  double n, e;
  north_east_m(37.0, 127.0, a.position().lat_deg(), a.position().lon_deg(), n, e);
  CHECK(std::abs(n - 250.0) < 0.05 && std::abs(e) < 1e-6);  // 고도 500 m의 곡률 반경 차 0.02 m
  north_east_m(a.position().lat_deg(), a.position().lon_deg(), b.position().lat_deg(), b.position().lon_deg(), n, e);
  CHECK(std::abs(n) < 1e-3 && std::abs(e) < 1e-3);
  north_east_m(37.0, 127.0, w.position().lat_deg(), w.position().lon_deg(), n, e);
  CHECK(std::abs(e - 50.0) < 0.05 && std::abs(w.velocity_ned_mps().y() - 5.0) < 1e-9);
}

// ---------------------------------------------------------------- 동역학 매개변수 (TC-CORE-019~023, DEC-035)

void set_number(google::protobuf::Struct* st, const char* name, double v) {
  (*st->mutable_fields())[name].set_number_value(v);
}

v1::SimCommand set_params_cmd(const char* id, v1::ParamOwner owner, std::function<void(google::protobuf::Struct*)> f) {
  v1::SimCommand c;
  c.set_issuer("ui-test");
  c.mutable_set_params()->set_entity_id(id);
  c.mutable_set_params()->set_owner(owner);
  f(c.mutable_set_params()->mutable_values());
  return c;
}

const v1::EntityParams* latest_params(const Recorder& rec, const std::string& id) {
  for (auto it = rec.params.rbegin(); it != rec.params.rend(); ++it)
    if (it->entity_id() == id) return &*it;
  return nullptr;
}

std::size_t count_params(const Recorder& rec, const std::string& id) {
  std::size_t n = 0;
  for (const auto& p : rec.params) n += p.entity_id() == id;
  return n;
}

double value_of(const v1::EntityParams& ep, const char* name) {
  const auto it = ep.values().fields().find(name);
  return it == ep.values().fields().end() ? -1e300 : it->second.number_value();
}

std::string rejected_str(const v1::EntityParams& ep) {
  std::string s;
  for (const auto& r : ep.rejected()) s += r.name() + ":" + r.reason() + " ";
  return s;
}

// TC-CORE-019: 값 순서 기본값 → airframe 표 → dynamics_params. 적재 직후 EntityParams 내용(선언, 값, 거부 사유)
void test_params_load() {
  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::wp2_provider(), quiet());
  auto sc = one_uav();
  sc.entities[0].set_airframe("skywalker_x8");  // min 12, max 28
  auto* dp = sc.entities[0].mutable_dynamics_params();
  set_number(dp, "max_speed_mps", 30.0);  // airframe 위에 덮어쓴다
  set_number(dp, "tau_speed_s", 1e6);     // 범위 밖
  set_number(dp, "bogus", 1.0);           // 선언하지 않은 이름
  set_number(dp, "tau_bank_s", 0.4);      // 2-DoF에는 없는 이름
  (*dp->mutable_fields())["min_speed_mps"].set_string_value("x");  // 타입 위반
  v1::EntitySpec b = sc.entities[0];      // generic은 표 없이 기본값, dynamics_params는 적용. 모르는 이름은 적재 거부 (TC-CORE-028)
  b.set_id("uav-002");
  b.set_dynamics(v1::DYNAMICS_KIND_DOF3);
  b.set_airframe("generic");
  b.clear_dynamics_params();
  set_number(b.mutable_dynamics_params(), "min_speed_mps", 5.0);
  sc.entities.push_back(b);
  CHECK(sim.load(sc));

  CHECK(count_params(rec, "uav-001") == 1 && count_params(rec, "uav-002") == 1);
  CHECK(count_params(rec, "gcs-01") == 0);  // 매개변수가 없는 엔티티는 발행하지 않는다
  const auto* a = latest_params(rec, "uav-001");
  CHECK(a && a->owner() == v1::PARAM_OWNER_DYNAMICS && a->plugin() == "dof2" && a->specs_size() == 7);
  if (a) {
    CHECK(value_of(*a, "min_speed_mps") == 12.0);   // airframe 표
    CHECK(value_of(*a, "max_speed_mps") == 30.0);   // 시나리오
    CHECK(value_of(*a, "tau_speed_s") == 1.0);      // 범위 위반이라 기본값 유지
    CHECK(a->values().fields_size() == 7 && a->sim_time_us() == 0);
    CHECK(rejected_str(*a) == "bogus:unknown min_speed_mps:type tau_bank_s:unknown tau_speed_s:range ");
    const v1::ParamSpec* spec = nullptr;
    for (const auto& sp : a->specs())
      if (sp.name() == "tau_speed_s") spec = &sp;
    CHECK(spec && spec->layer() == v1::PARAM_LAYER_CONTROL && spec->unit() == "s" && spec->runtime());
    CHECK(spec && spec->has_min() && spec->min() == 0.05 && spec->max() == 30.0);
    CHECK(spec && spec->default_value().number_value() == 1.0 && !spec->description().empty());
    bool airframe_layer = false;
    for (const auto& sp : a->specs()) airframe_layer |= sp.layer() == v1::PARAM_LAYER_AIRFRAME;
    CHECK(airframe_layer);
  }
  const auto* c = latest_params(rec, "uav-002");
  CHECK(c && c->plugin() == "dof3" && c->specs_size() == 8 && c->rejected_size() == 0);
  if (c) {
    CHECK(value_of(*c, "min_speed_mps") == 5.0);
    CHECK(std::abs(value_of(*c, "max_bank_rad") - 1.0471975511965976) < 1e-12);
  }
  // 적용한 값은 모델에 반영돼 있다
  CHECK(sim.entities().model(0)->get_param("max_speed_mps") == 30.0);
}

// TC-CORE-020: 실행 중 SetParams. 적용·거부 사유·발행 내용, 다른 소유자·모르는 엔티티 무시, Reset 복원
void test_params_runtime() {
  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::wp2_provider(), quiet());
  auto sc = one_uav();
  set_number(sc.entities[0].mutable_dynamics_params(), "tau_bank_s", 0.4);  // 거부 → 첫 발행에 실린다
  CHECK(sim.load(sc));
  CHECK(latest_params(rec, "uav-001")->rejected_size() == 1);
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  run_frames(sim, 10);
  CHECK(count_params(rec, "uav-001") == 1);

  sim.submit(set_params_cmd("uav-001", v1::PARAM_OWNER_DYNAMICS, [](auto* st) {
    set_number(st, "max_heading_rate_rps", 0.2);
    set_number(st, "bogus", 1.0);
    set_number(st, "tau_speed_s", 0.0);
    (*st->mutable_fields())["min_speed_mps"].set_bool_value(true);
  }));
  run_frames(sim, 1);
  CHECK(count_params(rec, "uav-001") == 2);
  const auto* p = latest_params(rec, "uav-001");
  CHECK(p && value_of(*p, "max_heading_rate_rps") == 0.2 && value_of(*p, "tau_speed_s") == 1.0);
  CHECK(p && value_of(*p, "min_speed_mps") == 0.0);
  CHECK(p && rejected_str(*p) == "bogus:unknown min_speed_mps:type tau_speed_s:range ");  // 직전 변경의 거부만
  CHECK(p && p->sim_time_us() == 10 * 20000);  // 프레임 10 시작에 적용
  CHECK(sim.entities().model(0)->get_param("max_heading_rate_rps") == 0.2);

  // FA·MA 소유자, 모르는 엔티티, 매개변수 없는 엔티티는 Core가 처리하지 않는다
  sim.submit(set_params_cmd("uav-001", v1::PARAM_OWNER_FA, [](auto* st) { set_number(st, "max_heading_rate_rps", 0.9); }));
  sim.submit(set_params_cmd("uav-099", v1::PARAM_OWNER_DYNAMICS, [](auto* st) { set_number(st, "x", 1.0); }));
  sim.submit(set_params_cmd("gcs-01", v1::PARAM_OWNER_DYNAMICS, [](auto* st) { set_number(st, "x", 1.0); }));
  run_frames(sim, 1);
  CHECK(count_params(rec, "uav-001") == 2 && count_params(rec, "gcs-01") == 0);
  CHECK(sim.entities().model(0)->get_param("max_heading_rate_rps") == 0.2);

  // 거부 목록은 마지막 변경 것으로 바뀐다
  sim.submit(set_params_cmd("uav-001", v1::PARAM_OWNER_DYNAMICS, [](auto* st) { set_number(st, "max_heading_rate_rps", 0.4); }));
  run_frames(sim, 1);
  CHECK(count_params(rec, "uav-001") == 3 && latest_params(rec, "uav-001")->rejected_size() == 0);
  CHECK(value_of(*latest_params(rec, "uav-001"), "max_heading_rate_rps") == 0.4);

  // Reset은 시나리오 값으로 되돌리고 다시 발행한다(첫 발행의 거부 포함)
  sim.submit(simple([](auto& c) { c.mutable_reset(); }));
  sim.poll(Clock::now());
  CHECK(count_params(rec, "uav-001") == 4);
  const auto* r = latest_params(rec, "uav-001");
  CHECK(r && value_of(*r, "max_heading_rate_rps") == 1.0 && rejected_str(*r) == "tau_bank_s:unknown ");
  CHECK(sim.entities().model(0)->get_param("max_heading_rate_rps") == 1.0);
}

// 시험용: 목 모델에 매개변수를 붙인다. mass_kg는 실행 중 변경 불가
class GuardedMock final : public dyn::DynamicsModel {
 public:
  std::string_view name() const override { return "guarded_mock"; }
  int dof() const override { return 2; }
  std::size_t state_size() const override { return inner_.state_size(); }
  std::size_t input_size() const override { return inner_.input_size(); }
  void derivatives(double t, std::span<const double> x, std::span<const double> u, const dyn::Environment& env,
                   std::span<double> dxdt) const override {
    inner_.derivatives(t, x, u, env, dxdt);
  }
  bool map_control(const v1::ControlOutput& c, std::span<double> u) const override { return inner_.map_control(c, u); }
  void to_kinematic(std::span<const double> x, const dyn::Environment& env, dyn::KinematicSample& o) const override {
    inner_.to_kinematic(x, env, o);
  }
  void from_kinematic(const dyn::KinematicSample& in, std::span<double> x) const override { inner_.from_kinematic(in, x); }

  std::span<const dyn::ParamDesc> param_descs() const override { return kDescs; }
  double get_param(std::string_view n) const override { return n == "mass_kg" ? mass_ : n == "gain" ? gain_ : 0.0; }
  bool set_param(std::string_view n, double v) override {
    for (const auto& d : kDescs)
      if (d.name == n) {
        if (!(v >= d.min && v <= d.max)) return false;
        (n == "mass_kg" ? mass_ : gain_) = v;
        return true;
      }
    return false;
  }

 private:
  static constexpr dyn::ParamDesc kDescs[] = {
      {"mass_kg", dyn::ParamLayer::kAirframe, 10.0, "kg", 1.0, 100.0, false, "질량"},
      {"gain", dyn::ParamLayer::kControl, 1.0, "", 0.0, 5.0, true, "이득"},
  };
  core::mock::ConstantVelocity2Dof inner_;
  double mass_ = 10.0, gain_ = 1.0;
};

// TC-CORE-021: runtime=false 항목은 시나리오 적재에서는 적용되고 실행 중 SetParams에서는 not_runtime으로 거부된다
void test_params_not_runtime() {
  InMemoryBus bus;
  Recorder rec(bus);
  auto provider = core::mock::provider();
  provider.make_model = [](const v1::EntitySpec&) { return std::make_unique<GuardedMock>(); };
  core::SimCore sim(bus, std::move(provider), quiet());
  auto sc = one_uav();
  set_number(sc.entities[0].mutable_dynamics_params(), "mass_kg", 20.0);
  CHECK(sim.load(sc));
  CHECK(value_of(*latest_params(rec, "uav-001"), "mass_kg") == 20.0 && latest_params(rec, "uav-001")->rejected_size() == 0);
  CHECK(latest_params(rec, "uav-001")->plugin() == "guarded_mock");

  sim.submit(set_params_cmd("uav-001", v1::PARAM_OWNER_DYNAMICS, [](auto* st) {
    set_number(st, "mass_kg", 30.0);
    set_number(st, "gain", 2.0);
  }));
  sim.poll(Clock::now());
  const auto* p = latest_params(rec, "uav-001");
  CHECK(p && value_of(*p, "mass_kg") == 20.0 && value_of(*p, "gain") == 2.0);
  CHECK(p && rejected_str(*p) == "mass_kg:not_runtime ");
  bool spec_not_runtime = false;
  for (const auto& sp : p->specs()) spec_not_runtime |= sp.name() == "mass_kg" && !sp.runtime();
  CHECK(spec_not_runtime);

  sim.submit(set_params_cmd("uav-001", v1::PARAM_OWNER_DYNAMICS, [](auto* st) { set_number(st, "gain", 9.0); }));
  sim.poll(Clock::now());
  CHECK(rejected_str(*latest_params(rec, "uav-001")) == "gain:range " && value_of(*latest_params(rec, "uav-001"), "gain") == 2.0);
}

// TC-CORE-022: lockstep 재현성. 같은 시드·같은 프레임의 SetParams면 truth가 같고, 프레임이 다르거나 없으면 다르다
void test_params_lockstep() {
  struct Result {
    std::string bytes;
    double heading;
  };
  auto run_once = [](int set_frame) {
    InMemoryBus bus;
    Recorder rec(bus);
    core::SimCore sim(bus, core::wp2_provider(), quiet({"agent-host-1"}));
    auto sub = bus.subscribe(keys::kClockTick, [&](const Sample& s) {
      const auto tick = decode<v1::ClockTick>(s);
      v1::ControlOutput c;
      c.mutable_kinematic()->set_speed_mps(25.0);
      c.mutable_kinematic()->set_heading_rate_rps(0.5);
      put_control(bus, "uav-001", c);
      v1::FrameDone d;
      d.set_participant("agent-host-1");
      d.set_frame(tick.frame());
      put(bus, keys::clock_done("agent-host-1"), d);
    });
    CHECK(sim.load(one_uav()));
    ready(bus, "agent-host-1");
    sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 50, 42));
    const auto t = Clock::now();
    bool sent = false;
    for (int i = 0; i < 2000 && sim.frame() < 200; ++i) {
      if (!sent && set_frame >= 0 && sim.frame() == static_cast<std::uint64_t>(set_frame)) {
        sim.submit(set_params_cmd("uav-001", v1::PARAM_OWNER_DYNAMICS,
                                  [](auto* st) { set_number(st, "max_heading_rate_rps", 0.2); }));
        sent = true;
      }
      sim.poll(t);
    }
    CHECK(sim.frame() == 200);
    if (set_frame >= 0) {
      // 프레임 경계에서 적용된다: 발행된 EntityParams의 시각은 set_frame의 시작이다
      const auto* p = latest_params(rec, "uav-001");
      CHECK(p && p->sim_time_us() == static_cast<std::uint64_t>(set_frame) * 20000);
    }
    const auto& v = entity(rec.truths.back(), "uav-001").kinematics().velocity_ned_mps();
    return Result{rec.truth_bytes.back(), std::atan2(v.y(), v.x())};
  };
  const auto a = run_once(50), b = run_once(50), c = run_once(51), d = run_once(-1);
  CHECK(a.bytes == b.bytes && !a.bytes.empty());
  CHECK(a.bytes != c.bytes);
  CHECK(a.bytes != d.bytes);
  // 제한을 0.2 rad/s로 낮추면 4 s(프레임 50~200 = 3 s) 동안 덜 돈다
  CHECK(a.heading < d.heading - 0.5);
}

// TC-CORE-023: 적재 상태에서 1초(벽시계)마다 EntityParams를 다시 발행한다. 실행 중에는 발행하지 않는다
void test_params_periodic() {
  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::wp2_provider(), quiet());
  CHECK(sim.load(one_uav()));
  CHECK(count_params(rec, "uav-001") == 1);
  const auto t0 = Clock::now();
  sim.poll(t0 + 300ms);
  CHECK(count_params(rec, "uav-001") == 1);
  sim.poll(t0 + 1200ms);
  CHECK(count_params(rec, "uav-001") == 2);
  sim.poll(t0 + 1500ms);
  CHECK(count_params(rec, "uav-001") == 2);
  sim.poll(t0 + 2300ms);
  CHECK(count_params(rec, "uav-001") == 3);
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  run_frames(sim, 5);
  sim.poll(t0 + 10s);
  CHECK(count_params(rec, "uav-001") == 3);
}

// TC-CORE-024: 적재 직후와 LOADED 상태 1초마다 sim/ctrl/scenario에 Scenario 전체를 발행한다 (DEC-037)
void test_scenario_publish() {
  InMemoryBus bus;
  std::vector<v1::Scenario> got;
  bool encoding_ok = true;
  auto sub = bus.subscribe(keys::kSimCtrlScenario, [&](const Sample& s) {
    encoding_ok = encoding_ok && s.encoding == protobuf_encoding("swarm.v1.Scenario");
    got.push_back(decode<v1::Scenario>(s));
  });
  core::SimCore sim(bus, core::wp2_provider(), quiet());

  // proto로 받은 시나리오는 지도·임무 계획까지 원본 그대로 나간다
  v1::Scenario msg;
  msg.set_name("pub-demo");
  msg.set_description("원본 보존");
  msg.mutable_run()->set_mode(v1::RUN_MODE_FREERUN);
  msg.mutable_run()->set_frame_hz(60);
  msg.mutable_run()->set_seed(9);
  *msg.add_entities() = core::builtin_scenario(1).entities.at(1);
  v1::SimCommand load;
  *load.mutable_load()->mutable_scenario() = msg;
  sim.submit(load);
  const auto t0 = Clock::now();
  sim.poll(t0);
  CHECK(sim.state() == v1::SIM_RUN_STATE_LOADED && got.size() == 1 && encoding_ok);
  // run.epoch_utc_us는 Core가 적재 때 채운다(DEC-098, TC-CORE-046). 그 필드만 맞추고 나머지는 원본 그대로다
  CHECK(got[0].run().epoch_utc_us() != 0);
  msg.mutable_run()->set_epoch_utc_us(got[0].run().epoch_utc_us());
  CHECK(got[0].SerializeAsString() == msg.SerializeAsString());

  sim.poll(t0 + 300ms);
  CHECK(got.size() == 1);
  sim.poll(t0 + 1200ms);
  CHECK(got.size() == 2);
  sim.poll(t0 + 2300ms);
  CHECK(got.size() == 3 && got[2].SerializeAsString() == msg.SerializeAsString());

  // Reset 직후에도 낸다. 실행 중에는 내지 않는다
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  run_frames(sim, 3);
  sim.poll(t0 + 10s);
  CHECK(got.size() == 3);
  sim.submit(simple([](auto& c) { c.mutable_reset(); }));
  sim.poll(t0 + 10s);
  CHECK(got.size() == 4);

  // 최소 JSON·내장 시나리오(원본 없음)는 Scenario 필드에서 만든다
  core::Scenario sc = core::builtin_scenario(2);
  sc.name = "builtin-pub";
  sc.mode = v1::RUN_MODE_LOCKSTEP;
  sc.seed = 5;
  sc.participants = {"agent-host-1"};
  CHECK(sim.load(sc));
  const auto& last = got.back();
  CHECK(got.size() == 5 && last.name() == "builtin-pub" && last.run().mode() == v1::RUN_MODE_LOCKSTEP);
  CHECK(last.run().seed() == 5 && last.run().frame_hz() == sc.frame_hz && last.run().participants_size() == 1);
  CHECK(last.entities_size() == 3);
}

// TC-CORE-025: lockstep은 RunSpec.participants 전원의 준비 신호(FrameDone{frame=0}) 뒤에 첫 틱을 낸다 (DEC-037)
void test_lockstep_ready() {
  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::mock::provider(), quiet());
  core::Scenario sc = one_uav();
  sc.mode = v1::RUN_MODE_LOCKSTEP;
  sc.participants = {"agent-host-1", "link-host"};  // 시나리오 쪽 참여자
  CHECK(sim.load(sc));
  sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 50));
  const auto t = Clock::now();

  CHECK(!sim.poll(t));
  CHECK(sim.state() == v1::SIM_RUN_STATE_RUNNING && rec.ticks.empty());  // 준비 전에는 틱이 없다
  ready(bus, "agent-host-1");
  ready(bus, "agent-uuu-9");  // 등록되지 않은 참여자는 준비로 치지 않는다
  CHECK(!sim.poll(t));
  CHECK(rec.ticks.empty());
  ready(bus, "link-host");
  CHECK(!sim.poll(t));  // 첫 틱을 내지만 프레임 0의 완료 응답을 기다린다
  CHECK(rec.ticks.size() == 1 && rec.ticks[0].frame() == 0 && sim.frame() == 0);

  // 준비 신호는 프레임 0의 완료로 세지 않는다
  CHECK(!sim.poll(t));
  CHECK(sim.frame() == 0);
  auto done = [&](const char* p, std::uint64_t f) {
    v1::FrameDone d;
    d.set_participant(p);
    d.set_frame(f);
    put(bus, keys::clock_done(p), d);
  };
  done("agent-host-1", 0);
  CHECK(!sim.poll(t));
  done("link-host", 0);
  CHECK(sim.poll(t) && sim.frame() == 1);

  // 시작 후에는 frame=0 신호가 준비로 쓰이지 않는다
  ready(bus, "agent-host-1");
  CHECK(!sim.poll(t));
  CHECK(sim.frame() == 1);

  // Start 전에 보낸 준비 신호도 인정한다. 비lockstep 모드는 준비 신호를 기다리지 않는다
  InMemoryBus bus2;
  Recorder rec2(bus2);
  core::SimCore sim2(bus2, core::mock::provider(), quiet({"agent-host-1"}));
  sim2.load(one_uav());
  ready(bus2, "agent-host-1");
  sim2.poll(t);
  sim2.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 50));
  sim2.poll(t);
  CHECK(rec2.ticks.size() == 1);

  InMemoryBus bus3;
  Recorder rec3(bus3);
  core::SimCore sim3(bus3, core::mock::provider(), quiet({"agent-host-1"}));
  sim3.load(one_uav());
  sim3.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  CHECK(sim3.poll(t) && sim3.frame() == 1 && !rec3.ticks.empty());
}

// TC-CORE-026: lockstep 준비 대기 중에도 시나리오를 1초마다 재발행하고, 첫 틱 이후에는 멈춘다 (DEC-037)
void test_scenario_late_joiner() {
  InMemoryBus bus;
  core::SimCore sim(bus, core::mock::provider(), quiet({"agent-host-1"}));
  core::Scenario sc = one_uav();
  sc.name = "late";
  sc.mode = v1::RUN_MODE_LOCKSTEP;
  CHECK(sim.load(sc));
  sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 50));
  const auto t0 = Clock::now();
  sim.poll(t0);
  CHECK(sim.state() == v1::SIM_RUN_STATE_RUNNING);

  // 적재 뒤에 구독한 참여자가 대기 중 재발행을 받는다
  std::vector<v1::Scenario> got;
  auto sub = bus.subscribe(keys::kSimCtrlScenario, [&](const Sample& s) { got.push_back(decode<v1::Scenario>(s)); });
  sim.poll(t0 + 300ms);
  CHECK(got.empty());
  sim.poll(t0 + 1200ms);
  CHECK(got.size() == 1 && got[0].name() == "late" && got[0].run().mode() == v1::RUN_MODE_LOCKSTEP);
  sim.poll(t0 + 1500ms);
  CHECK(got.size() == 1);
  sim.poll(t0 + 2300ms);
  CHECK(got.size() == 2);

  ready(bus, "agent-host-1");
  sim.poll(t0 + 2400ms);  // 첫 틱
  CHECK(sim.frame() == 0);
  sim.poll(t0 + 10s);
  sim.poll(t0 + 20s);
  CHECK(got.size() == 2);
}

// TC-CORE-027: CLI의 --mode/--rate/--hz/--seed 재정의가 적재 필드와 발행하는 Scenario.run에 반영된다 (DEC-037)
void test_cli_override() {
  core::Scenario proto_sc = core::from_proto([] {
    v1::Scenario m;
    m.set_name("demo");
    m.mutable_run()->set_mode(v1::RUN_MODE_REALTIME);
    m.mutable_run()->set_frame_hz(50);
    m.mutable_run()->add_participants("agent-host-1");
    return m;
  }());
  proto_sc.entities = one_uav().entities;  // 엔티티가 없으면 적재를 거부한다 (DEC-038)
  core::apply_run_override(proto_sc, {"lockstep", "2.5", "60", "7"});
  CHECK(proto_sc.mode == v1::RUN_MODE_LOCKSTEP && proto_sc.rate == 2.5 && proto_sc.frame_hz == 60 && proto_sc.seed == 7);
  const auto out = core::to_proto(proto_sc);
  CHECK(out.run().mode() == v1::RUN_MODE_LOCKSTEP && out.run().rate() == 2.5 && out.run().frame_hz() == 60);
  CHECK(out.run().seed() == 7 && out.run().participants_size() == 1 && out.name() == "demo");

  // 재정의가 없으면 원본 그대로
  core::Scenario same = core::from_proto(out);
  core::apply_run_override(same, {});
  CHECK(core::to_proto(same).SerializeAsString() == out.SerializeAsString());

  // 원본 없는 시나리오
  core::Scenario b = core::builtin_scenario(1);
  core::apply_run_override(b, {"freerun", "", "", ""});
  CHECK(core::to_proto(b).run().mode() == v1::RUN_MODE_FREERUN && b.rate == 1.0);
  bool threw = false;
  try {
    core::apply_run_override(b, {"turbo", "", "", ""});
  } catch (const std::invalid_argument&) {
    threw = true;
  }
  CHECK(threw);

  // 실제로 Core가 재정의한 모드로 발행한다
  InMemoryBus bus;
  std::vector<v1::Scenario> got;
  auto sub = bus.subscribe(keys::kSimCtrlScenario, [&](const Sample& s) { got.push_back(decode<v1::Scenario>(s)); });
  core::SimCore sim(bus, core::mock::provider(), quiet());
  CHECK(sim.load(proto_sc));
  CHECK(got.size() == 1 && got[0].run().mode() == v1::RUN_MODE_LOCKSTEP && got[0].run().seed() == 7);
}

}  // namespace

// TC-CORE-028: 적재 검증 (QA-001, DEC-038). 거부하면 기존 시나리오·상태를 그대로 둔다
void test_load_validation() {
  InMemoryBus bus;
  core::SimCore sim(bus, core::wp2_provider(), quiet());
  CHECK(sim.load(one_uav()));
  const auto before = sim.status();
  CHECK(before.scenario_name() == "one" && before.entity_count() == 2);

  const double nan = std::numeric_limits<double>::quiet_NaN();
  const double inf = std::numeric_limits<double>::infinity();
  std::vector<std::pair<const char*, core::Scenario>> bad;
  auto add = [&](const char* what, auto&& mutate) {
    core::Scenario sc = one_uav();
    sc.name = "bad";
    mutate(sc);
    bad.emplace_back(what, std::move(sc));
  };
  add("NaN 위치", [&](core::Scenario& s) { s.entities[0].mutable_initial()->mutable_position()->set_lat_deg(nan); });
  add("inf 속도", [&](core::Scenario& s) { s.entities[0].mutable_initial()->mutable_velocity_ned_mps()->set_x(inf); });
  add("위도 범위", [&](core::Scenario& s) { s.entities[0].mutable_initial()->mutable_position()->set_lat_deg(91.0); });
  add("경도 범위", [&](core::Scenario& s) { s.entities[0].mutable_initial()->mutable_position()->set_lon_deg(-181.0); });
  add("경로 위도", [&](core::Scenario& s) { s.entities[0].add_script_path()->set_lat_deg(120.0); });
  add("엔티티 없음", [&](core::Scenario& s) { s.entities.clear(); });
  add("중복 ID", [&](core::Scenario& s) { s.entities[1].set_id("uav-001"); });
  add("없는 airframe", [&](core::Scenario& s) { s.entities[0].set_airframe("nonexistent"); });
  add("없는 링크 프로파일", [&](core::Scenario& s) { s.entities[0].set_link_profile("nonexistent"); });
  add("frame_hz 낮음", [&](core::Scenario& s) { s.frame_hz = 10; });
  add("frame_hz 높음", [&](core::Scenario& s) { s.frame_hz = 500; });
  add("frame_hz 0", [&](core::Scenario& s) { s.frame_hz = 0; });
  add("rate NaN", [&](core::Scenario& s) {
    s.mode = v1::RUN_MODE_FREERUN;
    s.rate = nan;
  });
  add("rate 음수", [&](core::Scenario& s) { s.rate = -1.0; });
  add("rate 과대", [&](core::Scenario& s) { s.rate = 1e9; });
  add("Struct 매개변수 inf", [&](core::Scenario& s) {
    (*s.entities[0].mutable_dynamics_params()->mutable_fields())["max_speed_mps"].set_number_value(inf);
  });
  for (const auto& [what, sc] : bad) {
    if (sim.load(sc)) std::fprintf(stderr, "accepted: %s\n", what);
    CHECK(!sim.load(sc));
    const auto st = sim.status();
    CHECK(st.scenario_name() == "one" && st.entity_count() == 2 && st.state() == v1::SIM_RUN_STATE_LOADED);
  }

  // 올바른 입력은 받는다: 알려진 airframe, 시나리오가 정의한 링크 프로파일
  core::Scenario ok = one_uav();
  ok.name = "ok";
  ok.entities[0].set_airframe("aerosonde");
  ok.entities[0].set_link_profile("uav_default");
  ok.entities[1].set_link_profile("custom");
  v1::Scenario msg = core::to_proto(ok);
  msg.add_link_profiles()->set_name("custom");
  CHECK(sim.load(core::from_proto(msg)));
  CHECK(sim.status().scenario_name() == "ok");

  // 실행 중에는 reset 전까지 거부한다. 거부 뒤에도 상태는 그대로다
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  sim.poll(Clock::now());
  CHECK(sim.state() == v1::SIM_RUN_STATE_RUNNING && !sim.load(one_uav()) && sim.status().scenario_name() == "ok");
}

// TC-CORE-029: 지원하지 않는 DoF는 적재를 거부하고 Core는 계속 산다 (D-3, DEC-038, DEC-126 dof6, IMP-DYN-014 dof5 지원)
void test_unsupported_dof() {
  InMemoryBus bus;
  core::SimCore sim(bus, core::wp2_provider(), quiet());
  const auto unsupported = static_cast<v1::DynamicsKind>(99);
  {
    core::Scenario sc = one_uav();
    sc.name = "dof";
    sc.entities[0].set_dynamics(unsupported);
    CHECK(!sim.load(sc));  // 예외 없이 거부
    CHECK(sim.state() == v1::SIM_RUN_STATE_IDLE);
  }
  CHECK(sim.load(one_uav()));
  core::Scenario sc = one_uav();
  sc.entities[0].set_dynamics(unsupported);
  CHECK(!sim.load(sc) && sim.state() == v1::SIM_RUN_STATE_LOADED && sim.status().scenario_name() == "one");

  // LoadScenario 명령으로 받아도 같다
  v1::SimCommand cmd;
  cmd.set_issuer("ui-test");
  *cmd.mutable_load()->mutable_scenario() = core::to_proto(sc);
  sim.submit(cmd);
  sim.poll(Clock::now());
  CHECK(sim.state() == v1::SIM_RUN_STATE_LOADED && sim.status().scenario_name() == "one");
}

// TC-CORE-030: Start·SetRate의 배속 검증 (QA-003, DEC-038). 0은 제한 없음, hz 0은 시나리오 값
void test_rate_validation() {
  const double nan = std::numeric_limits<double>::quiet_NaN();
  const double inf = std::numeric_limits<double>::infinity();
  InMemoryBus bus;
  core::SimCore sim(bus, core::mock::provider(), quiet());
  CHECK(sim.load(one_uav()));
  const auto t = Clock::now();
  for (double r : {nan, inf, -1.0, 1e9, core::kMaxRate * 2}) {
    sim.submit(start_cmd(v1::RUN_MODE_FREERUN, r, 50));
    sim.poll(t);
    CHECK(sim.state() == v1::SIM_RUN_STATE_LOADED);
  }
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 4.0, 0));  // hz 0 = 시나리오 값(50)
  sim.poll(t);
  CHECK(sim.state() == v1::SIM_RUN_STATE_RUNNING && sim.rate() == 4.0 && sim.frame_hz() == 50);

  for (double r : {nan, inf, -2.0, 1e9}) {
    sim.submit(simple([&](v1::SimCommand& c) { c.mutable_set_rate()->set_rate(r); }));
    sim.poll(t);
    CHECK(sim.rate() == 4.0);
  }
  sim.submit(simple([](v1::SimCommand& c) { c.mutable_set_rate()->set_rate(8.0); }));
  sim.poll(t);
  CHECK(sim.rate() == 8.0);
  sim.submit(simple([](v1::SimCommand& c) { c.mutable_set_rate()->set_rate(0.0); }));
  sim.poll(t);
  CHECK(sim.rate() == 0.0);
}

// TC-CORE-031: 참여자를 오래 기다리면 5초마다 누구를 기다리는지 로그에 남긴다 (QA-004)
void test_waiting_log() {
  std::vector<std::string> lines;
  core::CoreConfig cfg = quiet({"agent-host-1", "agent-host-2"});
  cfg.log = [&](const std::string& m) { lines.push_back(m); };
  InMemoryBus bus;
  core::SimCore sim(bus, core::mock::provider(), cfg);
  CHECK(sim.load(one_uav()));
  sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 50));
  const auto t0 = Clock::now();
  auto waiting = [&](const char* what) {
    std::size_t n = 0;
    for (const auto& l : lines)
      if (l.find(what) != std::string::npos) ++n;
    return n;
  };
  sim.poll(t0);
  CHECK(waiting("waiting for ready") == 0);  // 5초 전에는 남기지 않는다 (D-14)
  sim.poll(t0 + 3s);
  CHECK(waiting("waiting for ready") == 0);
  ready(bus, "agent-host-1");
  sim.poll(t0 + 6s);
  CHECK(waiting("waiting for ready") == 1 && waiting("agent-host-2") >= 1);
  CHECK(lines.back().find("agent-host-1") == std::string::npos && lines.back().find("agent-host-2") != std::string::npos);

  // 준비가 끝나면 프레임 완료를 기다리는 참여자를 말한다
  ready(bus, "agent-host-2");
  sim.poll(t0 + 7s);
  CHECK(sim.frame() == 0);
  v1::FrameDone d;
  d.set_participant("agent-host-1");
  d.set_frame(0);
  put(bus, keys::clock_done("agent-host-1"), d);
  sim.poll(t0 + 13s);
  CHECK(waiting("waiting for frame done") == 1);
  CHECK(lines.back().find("agent-host-2") != std::string::npos && lines.back().find("agent-host-1") == std::string::npos);
}

// TC-CORE-033: 프레임마다 생기는 짧은 장벽 대기는 로그와 waiting_participants에 남기지 않는다 (D-14, IMP-CORE-021)
void test_short_wait_no_log() {
  std::vector<std::string> lines;
  core::CoreConfig cfg = quiet({"agent-host-1"});
  cfg.log = [&](const std::string& m) { lines.push_back(m); };
  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::mock::provider(), cfg);
  CHECK(sim.load(one_uav()));
  sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 50));
  auto t = Clock::now();
  ready(bus, "agent-host-1");
  sim.poll(t);
  // 20 ms마다 한 프레임: 폴링은 응답보다 약간 먼저 와서 매 프레임 잠깐 기다린다. 12 s 동안 반복
  for (std::uint64_t f = 0; f < 600; ++f) {
    t += 10ms;
    sim.poll(t);  // 장벽에서 대기
    v1::FrameDone d;
    d.set_participant("agent-host-1");
    d.set_frame(f);
    put(bus, keys::clock_done("agent-host-1"), d);
    t += 10ms;
    sim.poll(t);
  }
  CHECK(sim.frame() >= 500);
  for (const auto& l : lines) CHECK(l.find("waiting for") == std::string::npos);
  for (const auto& s : rec.statuses) CHECK(s.waiting_participants_size() == 0);
}

// TC-CORE-032: lockstep에서 5 s 넘게 FrameDone이 없는 참여자를 SimStatus.waiting_participants에 싣는다 (DEC-041)
void test_waiting_participants() {
  core::CoreConfig cfg = quiet({"agent-host-1", "agent-host-2"});
  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::mock::provider(), cfg);
  CHECK(sim.load(one_uav()));
  sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 50));
  const auto t0 = Clock::now();
  auto done = [&](const char* who, std::uint64_t frame) {
    v1::FrameDone d;
    d.set_participant(who);
    d.set_frame(frame);
    put(bus, keys::clock_done(who), d);
  };
  auto last_waiting = [&]() {
    std::vector<std::string> v;
    if (!rec.statuses.empty())
      for (const auto& p : rec.statuses.back().waiting_participants()) v.push_back(p);
    return v;
  };
  ready(bus, "agent-host-1");
  ready(bus, "agent-host-2");
  sim.poll(t0 + 1s);
  CHECK(sim.frame() == 0);
  done("agent-host-1", 0);  // host-2는 멈춘다
  sim.poll(t0 + 2s);
  sim.poll(t0 + 5s);
  CHECK(last_waiting().empty());  // 5 s 전에는 비어 있다
  const auto n_before = rec.statuses.size();
  sim.poll(t0 + 7s);
  CHECK(last_waiting() == std::vector<std::string>{"agent-host-2"} && sim.frame() == 0);
  // 기다리는 동안에도 status가 계속 나간다
  sim.poll(t0 + 8100ms);
  sim.poll(t0 + 9200ms);
  CHECK(rec.statuses.size() >= n_before + 3 && last_waiting().size() == 1);

  // 응답하면 목록이 비고 진행한다
  done("agent-host-2", 0);
  sim.poll(t0 + 10s);
  CHECK(sim.frame() == 1 && last_waiting().empty());

  // Reset하면 비운다. 다시 시작해 멈추면 또 나타난다
  sim.submit(simple([](auto& c) { c.mutable_reset(); }));
  sim.poll(t0 + 11s);
  CHECK(sim.state() == v1::SIM_RUN_STATE_LOADED && last_waiting().empty());
  sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 50));
  sim.poll(t0 + 12s);  // 준비 대기. host-1만 준비
  ready(bus, "agent-host-1");
  sim.poll(t0 + 13s);
  sim.poll(t0 + 19s);
  CHECK(last_waiting() == std::vector<std::string>{"agent-host-2"});
  sim.submit(simple([](auto& c) { c.mutable_reset(); }));
  sim.poll(t0 + 20s);
  CHECK(last_waiting().empty());
}

// IMP-CORE-022: WP8 Payload 통합 시나리오. 정적 사수(카메라 + 공대지 1발)와 지상 표적 + 재머 부지
core::Scenario payload_scenario() {
  core::Scenario sc;
  sc.name = "payload";
  sc.seed = 7;
  auto add = [&](const char* id, v1::EntityKind kind, v1::Side side, double lat, double alt) {
    v1::EntitySpec e;
    e.set_id(id);
    e.set_kind(kind);
    e.set_side(side);
    e.set_dynamics(v1::DYNAMICS_KIND_STATIC);
    e.mutable_initial()->mutable_position()->set_lat_deg(lat);
    e.mutable_initial()->mutable_position()->set_lon_deg(127.0);
    e.mutable_initial()->mutable_position()->set_alt_m(alt);
    e.mutable_initial()->mutable_attitude()->set_w(1.0);  // 기수 북쪽
    sc.entities.push_back(e);
    return &sc.entities.back();
  };
  auto* shooter = add("uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 37.0, 500.0);
  auto* cam = shooter->add_payloads();
  cam->set_id("cam0");
  cam->set_type("camera");
  auto* agm = shooter->add_payloads();
  agm->set_id("agm1");
  agm->set_type("agm_short");
  agm->set_count(1);
  add("tgt-01", v1::ENTITY_KIND_GROUND_TARGET, v1::SIDE_RED, 37.018, 0.0);  // 북쪽 약 2 km
  add("jam-01", v1::ENTITY_KIND_JAMMER_SITE, v1::SIDE_RED, 37.05, 0.0);
  return sc;
}

struct PayloadRun {
  std::vector<std::string> truth_bytes;
  std::vector<std::string> kinds;           // 이벤트 종류, 도착 순
  std::vector<v1::Detection> detections;
  std::vector<v1::StrikeActivity> strikes;
  std::vector<v1::TruthFrame> truths;
  std::vector<v1::TruthEvent> events;
};

PayloadRun run_payload(int frames) {
  PayloadRun r;
  InMemoryBus bus;
  std::vector<std::unique_ptr<Subscription>> subs;
  subs.push_back(bus.subscribe("onboard/*/Detection", [&](const Sample& s) { r.detections.push_back(decode<v1::Detection>(s)); }));
  subs.push_back(bus.subscribe("onboard/*/StrikeActivity", [&](const Sample& s) { r.strikes.push_back(decode<v1::StrikeActivity>(s)); }));
  subs.push_back(bus.subscribe(keys::kTruthState, [&](const Sample& s) {
    r.truth_bytes.emplace_back(s.payload.begin(), s.payload.end());
    r.truths.push_back(decode<v1::TruthFrame>(s));
  }));
  subs.push_back(bus.subscribe("truth/event/*", [&](const Sample& s) {
    r.events.push_back(decode<v1::TruthEvent>(s));
    r.kinds.push_back(s.key);
  }));
  core::SimCore sim(bus, core::mock::provider(), quiet());
  CHECK(sim.load(payload_scenario()));
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  auto t = Clock::now();
  sim.poll(t);
  v1::StrikeCommand sc;
  sc.set_payload_id("agm1");
  sc.set_target_id("tgt-01");
  put(bus, "onboard/uav-001/StrikeCommand", sc);
  for (int f = 0; f < frames; ++f) sim.poll(t += 1ms);
  return r;
}

bool has_kind(const PayloadRun& r, const char* kind) {
  for (const auto& k : r.kinds)
    if (k == std::string("truth/event/") + kind) return true;
  return false;
}

// TC-CORE-034: 탐지 발행 → Strike 명령 → Launch → 무장 엔티티 → Impact·Kill → 표적 alive=false (IMP-CORE-022)
void test_payload_strike() {
  const auto r = run_payload(1500);
  CHECK(!r.detections.empty() && r.detections.front().target_id() == "tgt-01");
  CHECK(has_kind(r, "launch") && has_kind(r, "spawn") && has_kind(r, "impact") && has_kind(r, "kill"));
  bool launched = false;
  for (const auto& a : r.strikes) launched = launched || a.state() == v1::STRIKE_STATE_LAUNCHED;
  CHECK(launched);

  bool weapon_seen = false, weapon_ended = false;
  for (const auto& tf : r.truths)
    for (const auto& e : tf.entities())
      if (e.kind() == v1::ENTITY_KIND_MISSILE) {
        weapon_seen = true;
        weapon_ended = weapon_ended || !e.alive();
      }
  CHECK(weapon_seen && weapon_ended);
  const auto& last = r.truths.back();
  bool target_dead = false;
  for (const auto& e : last.entities())
    if (e.id() == "tgt-01") target_dead = !e.alive();
  CHECK(target_dead);
  for (std::size_t i = 1; i < r.events.size(); ++i)  // seq는 Core가 채운다
    CHECK(r.events[i].header().seq() == r.events[i - 1].header().seq() + 1);
}

// TC-CORE-035: 재머 부지 → JamZone 이벤트, 같은 시드 두 번의 truth가 바이트 단위로 같다 (IMP-CORE-022, DEC-044)
void test_payload_jam_determinism() {
  const auto a = run_payload(1500);
  const auto b = run_payload(1500);
  CHECK(has_kind(a, "jam_zone"));
  bool zone = false;
  for (const auto& ev : a.events)
    if (ev.has_jam_zone()) zone = zone || ev.jam_zone().owner() == "jam-01";
  CHECK(zone);
  CHECK(a.truth_bytes.size() > 100 && a.truth_bytes == b.truth_bytes);
  CHECK(a.kinds == b.kinds);
}

// ---------------------------------------------------------------- DEM 지형 (IMP-CORE-023, DEC-053)

// 합성 능선 DEM(dynamics/tests/data/ridge.json): 위도 37.004~37.012에 동서 능선, 정점 37.008에서 1200 m
std::shared_ptr<const dyn::GridTerrain> ridge_dem() { return dyn::RawDemLoader{}.load(SWARM_TEST_DEM); }

core::Wp2DynamicsOptions dem_opt() {
  core::Wp2DynamicsOptions o;
  o.terrain = ridge_dem();
  return o;
}

// TC-CORE-036: DEM 지형으로 지면 충돌. 고도 800 m로 북진하는 기체가 능선 남사면(위도 약 37.00667)에서
// kill(cause=ground). 평지 0 m에서는 살아 있다. 같은 입력 두 번의 truth가 바이트 단위로 같다
void test_dem_ground_kill() {
  const auto dem = ridge_dem();
  auto scenario = [] {
    core::Scenario sc;
    sc.name = "dem-ground";
    v1::EntitySpec u;
    u.set_id("uav-001");
    u.set_kind(v1::ENTITY_KIND_UAV);
    u.set_dynamics(v1::DYNAMICS_KIND_DOF2);
    u.mutable_initial()->mutable_position()->set_lat_deg(37.0);
    u.mutable_initial()->mutable_position()->set_lon_deg(127.0);
    u.mutable_initial()->mutable_position()->set_alt_m(800.0);
    u.mutable_initial()->mutable_velocity_ned_mps()->set_x(25.0);
    sc.entities.push_back(u);
    return sc;
  };
  InMemoryBus bus_a, bus_b, bus_f;
  auto run = [&](core::Wp2DynamicsOptions opt, InMemoryBus& bus, std::unique_ptr<Recorder>& rec) {
    rec = std::make_unique<Recorder>(bus);
    core::SimCore sim(bus, core::wp2_provider(std::move(opt)), quiet());
    CHECK(sim.load(scenario()));
    sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
    run_frames(sim, 2000);  // 40 s
    return sim.entities().alive(0);
  };
  std::unique_ptr<Recorder> ra, rb, rf;
  const bool alive_a = run(dem_opt(), bus_a, ra);
  const bool alive_b = run(dem_opt(), bus_b, rb);
  const bool alive_f = run(flat(0.0), bus_f, rf);
  CHECK(!alive_a && !alive_b && alive_f);
  CHECK(ra->events.size() == 1 && rf->events.empty());
  if (ra->events.size() == 1) {
    CHECK(ra->events[0].kill().entity_id() == "uav-001" && ra->events[0].kill().cause() == "ground");
    const auto& dead = entity(ra->truths.back(), "uav-001");
    const auto& p = dead.kinematics().position();
    // 고도 800 m 등고선: 37.004 + 0.004 × 800/1200 = 37.00667
    CHECK(std::abs(p.lat_deg() - 37.006667) < 5e-5);
    CHECK(std::abs(p.alt_m() - dem->elevation_m(p.lat_deg(), p.lon_deg())) < 0.5);
    // 등속 25 m/s: 약 740 m / 25 m/s ≈ 29.6 s
    const double t = static_cast<double>(ra->events[0].header().sim_time_us()) * 1e-6;
    CHECK(t > 28.5 && t < 30.5);
  }
  CHECK(!ra->truth_bytes.empty() && ra->truth_bytes == rb->truth_bytes);
}

// TC-CORE-037: DEM 지형으로 가시선. 능선 남쪽 고도 500 m 카메라는 능선 북쪽 지상 표적을 탐지하지 못하고,
// 같은 배치를 평지에서 돌리면 탐지한다 (DEC-018, DEC-053)
void test_dem_line_of_sight() {
  auto scenario = [] {
    core::Scenario sc;
    sc.name = "dem-los";
    auto add = [&](const char* id, v1::EntityKind kind, double lat, double alt) {
      v1::EntitySpec e;
      e.set_id(id);
      e.set_kind(kind);
      e.set_side(kind == v1::ENTITY_KIND_UAV ? v1::SIDE_BLUE : v1::SIDE_RED);
      e.set_dynamics(v1::DYNAMICS_KIND_STATIC);
      e.mutable_initial()->mutable_position()->set_lat_deg(lat);
      e.mutable_initial()->mutable_position()->set_lon_deg(127.0);
      e.mutable_initial()->mutable_position()->set_alt_m(alt);
      e.mutable_initial()->mutable_attitude()->set_w(1.0);  // 기수 북쪽
      sc.entities.push_back(e);
      return &sc.entities.back();
    };
    auto* cam = add("uav-001", v1::ENTITY_KIND_UAV, 37.0, 500.0)->add_payloads();
    cam->set_id("cam0");
    cam->set_type("camera");
    add("tgt-01", v1::ENTITY_KIND_GROUND_TARGET, 37.018, 0.0);  // 능선(37.008) 너머 약 2 km
    return sc;
  };
  auto detections = [&](core::Wp2DynamicsOptions opt) {
    InMemoryBus bus;
    std::size_t n = 0;
    auto sub = bus.subscribe("onboard/*/Detection", [&](const Sample& s) {
      n += decode<v1::Detection>(s).target_id() == "tgt-01";
    });
    core::SimCore sim(bus, core::wp2_provider(std::move(opt)), quiet());
    CHECK(sim.load(scenario()));
    sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
    run_frames(sim, 100);
    return n;
  };
  const auto flat_n = detections(flat(0.0));
  const auto dem_n = detections(dem_opt());
  if (flat_n == 0 || dem_n != 0) std::fprintf(stderr, "los: flat %zu, dem %zu\n", flat_n, dem_n);
  CHECK(flat_n > 0);
  CHECK(dem_n == 0);
}

// ---------------------------------------------------------------- JamZone 재발행 (IMP-CORE-024, DEC-052)

struct ZoneRec {
  std::uint64_t frame;
  std::string owner;
  bool active;
};

// jam-01(재머 부지, 처음부터 켬)과 uav-002(재머 탑재, 프레임 30에 켬). 프레임 120에 jam-01을 끈다
std::vector<ZoneRec> run_zones(std::string& bytes) {
  core::Scenario sc;
  sc.name = "zones";
  auto add = [&](const char* id, v1::EntityKind kind, double lat) {
    v1::EntitySpec e;
    e.set_id(id);
    e.set_kind(kind);
    e.set_side(v1::SIDE_RED);
    e.set_dynamics(v1::DYNAMICS_KIND_STATIC);
    e.mutable_initial()->mutable_position()->set_lat_deg(lat);
    e.mutable_initial()->mutable_position()->set_lon_deg(127.0);
    e.mutable_initial()->mutable_position()->set_alt_m(lat > 37.02 ? 0.0 : 500.0);
    sc.entities.push_back(e);
    return &sc.entities.back();
  };
  add("jam-01", v1::ENTITY_KIND_JAMMER_SITE, 37.05);
  auto* ea = add("uav-002", v1::ENTITY_KIND_UAV, 37.0)->add_payloads();
  ea->set_id("ea0");
  ea->set_type("jammer");

  InMemoryBus bus;
  std::vector<ZoneRec> out;
  bytes.clear();
  auto sub = bus.subscribe("truth/event/jam_zone", [&](const Sample& s) {
    const auto ev = decode<v1::TruthEvent>(s);
    out.push_back({ev.header().frame(), ev.jam_zone().owner(), ev.jam_zone().active()});
    bytes.append(s.payload.begin(), s.payload.end());
  });
  core::SimCore sim(bus, core::mock::provider(), quiet());
  CHECK(sim.load(sc));
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  auto t = Clock::now();
  auto jam = [&](const char* entity, const char* payload, bool on) {
    v1::JammerCommand c;
    c.set_payload_id(payload);
    c.set_enable(on);
    put(bus, keys::onboard(entity, "JammerCommand"), c);
  };
  bool on_sent = false, off_sent = false;
  for (int i = 0; i < 2000 && sim.frame() < 260; ++i) {
    if (!on_sent && sim.frame() >= 30) on_sent = (jam("uav-002", "ea0", true), true);
    if (!off_sent && sim.frame() >= 120) off_sent = (jam("jam-01", "jam0", false), true);
    sim.poll(t += 1ms);
  }
  CHECK(sim.frame() == 260);
  return out;
}

// TC-CORE-038: 활성 재밍 구역은 변화 시와 모의 시간 1 s(50 Hz에서 50프레임)마다 다시 발행한다.
// 꺼진 구역은 다시 내지 않는다. 같은 입력 두 번의 이벤트가 바이트 단위로 같다 (IMP-CORE-024, DEC-052)
void test_jam_zone_republish() {
  std::string bytes_a, bytes_b;
  const auto a = run_zones(bytes_a);
  const auto b = run_zones(bytes_b);
  CHECK(!bytes_a.empty() && bytes_a == bytes_b);

  std::vector<std::uint64_t> site_on, site_off, uav_on;
  for (const auto& z : a) {
    if (z.owner == "jam-01") (z.active ? site_on : site_off).push_back(z.frame);
    if (z.owner == "uav-002" && z.active) uav_on.push_back(z.frame);
  }
  // jam-01: 프레임 0(변화), 50·100(주기), 꺼짐 1회. 그 뒤로는 없다
  CHECK((site_on == std::vector<std::uint64_t>{0, 50, 100}));
  CHECK(site_off.size() == 1 && site_off[0] >= 120 && site_off[0] < 125);
  // uav-002: 켜진 프레임(변화) 다음 1 s 경계마다 한 번
  CHECK(uav_on.size() == 6);
  if (uav_on.size() == 6) {
    CHECK(uav_on[0] >= 30 && uav_on[0] < 35);
    CHECK((std::vector<std::uint64_t>(uav_on.begin() + 1, uav_on.end()) ==
           std::vector<std::uint64_t>{50, 100, 150, 200, 250}));
  }
}

// ---------------------------------------------------------------- 적재 검증 (IMP-CORE-025, DEC-049, DEC-050)

// TC-CORE-039: 엔티티 ID 25자 초과, 엔티티당 재머 2개 이상은 적재를 거부하고 Core는 이전 시나리오로 계속 산다
void test_load_validation_ids_jammers() {
  InMemoryBus bus;
  core::SimCore sim(bus, core::mock::provider(), quiet());
  CHECK(sim.load(one_uav()));

  auto with_id = [](const std::string& id) {
    core::Scenario sc = one_uav();
    sc.name = "id";
    sc.entities[0].set_id(id);
    return sc;
  };
  const std::string id25 = "uav-" + std::string(21, 'a');  // 25자
  CHECK(id25.size() == 25 && sim.load(with_id(id25)));
  CHECK(sim.status().scenario_name() == "id");
  CHECK(sim.load(one_uav()));
  CHECK(!sim.load(with_id(id25 + "b")));  // 26자
  CHECK(!sim.load(with_id("UAV-001")));    // 형식 오류
  CHECK(sim.status().scenario_name() == "one" && sim.state() == v1::SIM_RUN_STATE_LOADED);

  auto with_jammers = [](int n, v1::EntityKind kind) {
    core::Scenario sc = one_uav();
    sc.name = "jam";
    sc.entities[0].set_kind(kind);
    sc.entities[0].set_dynamics(v1::DYNAMICS_KIND_STATIC);
    for (int i = 0; i < n; ++i) {
      auto* p = sc.entities[0].add_payloads();
      p->set_id("ea" + std::to_string(i));
      p->set_type("jammer");
    }
    return sc;
  };
  CHECK(!sim.load(with_jammers(2, v1::ENTITY_KIND_UAV)));
  CHECK(!sim.load(with_jammers(2, v1::ENTITY_KIND_JAMMER_SITE)));
  CHECK(sim.status().scenario_name() == "one");
  CHECK(sim.load(with_jammers(1, v1::ENTITY_KIND_UAV)));
  CHECK(sim.load(with_jammers(1, v1::ENTITY_KIND_JAMMER_SITE)));  // 명시한 재머 1개면 기본 재머를 더하지 않는다
  CHECK(sim.status().scenario_name() == "jam");
}

// TC-CORE-041: DEM 아래에서 시작하는 공중 엔티티(능선 정점 1200 m 위치의 고도 500·300 m)는 적재 때 ID·고도·
// 지형 높이를 모두 경고로 남기고, 실행하면 시작 프레임에 kill(cause=ground)한다. 지형 위 공중 엔티티와
// 지형 아래 지상 표적은 대상이 아니다. reset 뒤 다시 시작해도 같다 (DEC-060)
void test_dem_below_start() {
  core::Scenario sc;
  sc.name = "dem-below";
  auto add = [&](const char* id, v1::EntityKind kind, double lat, double alt) {
    v1::EntitySpec e;
    e.set_id(id);
    e.set_kind(kind);
    e.set_dynamics(v1::DYNAMICS_KIND_DOF2);
    e.mutable_initial()->mutable_position()->set_lat_deg(lat);
    e.mutable_initial()->mutable_position()->set_lon_deg(127.0);
    e.mutable_initial()->mutable_position()->set_alt_m(alt);
    e.mutable_initial()->mutable_velocity_ned_mps()->set_x(20.0);
    sc.entities.push_back(e);
  };
  add("uav-001", v1::ENTITY_KIND_UAV, 37.0, 800.0);              // 지형 위: 살아 있다
  add("uav-002", v1::ENTITY_KIND_UAV, 37.008, 500.0);            // 지형 1200 m 아래
  add("air-001", v1::ENTITY_KIND_AIR_TARGET, 37.008, 300.0);     // 지형 아래, 공중 표적
  add("tgt-001", v1::ENTITY_KIND_GROUND_TARGET, 37.008, 0.0);    // 지형 아래 지상 표적: 제외

  InMemoryBus bus;
  Recorder rec(bus);
  std::vector<std::string> logs;
  core::CoreConfig cfg = quiet();
  cfg.log = [&](const std::string& m) { logs.push_back(m); };
  core::SimCore sim(bus, core::wp2_provider(dem_opt()), cfg);
  CHECK(sim.load(sc));
  CHECK(sim.state() == v1::SIM_RUN_STATE_LOADED);

  std::vector<std::string> warnings;
  for (const auto& m : logs)
    if (m.find("starts below DEM terrain") != std::string::npos) warnings.push_back(m);
  CHECK(warnings.size() == 2);
  if (warnings.size() == 2) {
    CHECK(warnings[0].rfind("warning: uav-002 starts below DEM terrain: alt 500.0 m < terrain 1200.0 m", 0) == 0);
    CHECK(warnings[1].rfind("warning: air-001 starts below DEM terrain: alt 300.0 m < terrain 1200.0 m", 0) == 0);
    CHECK(warnings[0].find("cause=ground") != std::string::npos && warnings[0].find("DEC-060") != std::string::npos);
  }
  CHECK(rec.events.empty());  // 적재만으로는 kill하지 않는다
  CHECK(sim.entities().alive(1) && sim.entities().alive(2));

  for (int pass = 0; pass < 2; ++pass) {
    rec.events.clear();
    rec.truths.clear();
    if (pass == 1) {
      sim.submit(simple([](auto& c) { c.mutable_reset(); }));
      sim.poll(Clock::now());
      CHECK(sim.entities().alive(1) && sim.entities().alive(2));
      rec.truths.clear();
    }
    sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
    run_frames(sim, 10);
    CHECK(sim.entities().alive(0) && !sim.entities().alive(1) && !sim.entities().alive(2) && sim.entities().alive(3));
    CHECK(rec.events.size() == 2);
    if (rec.events.size() == 2) {
      CHECK(rec.events[0].kill().entity_id() == "uav-002" && rec.events[1].kill().entity_id() == "air-001");
      for (const auto& ev : rec.events) {
        CHECK(ev.kill().cause() == "ground");
        CHECK(ev.header().sim_time_us() == 0 && ev.header().frame() == 1);  // 시작 프레임
      }
    }
    // 처음 발행되는 프레임 1부터 죽은 채이고, 움직이지 않는다
    bool seen = false;
    for (const auto& t : rec.truths) {
      if (t.header().frame() != 1) continue;
      seen = true;
      const auto& d = entity(t, "uav-002");
      CHECK(!d.alive() && std::abs(d.kinematics().position().lat_deg() - 37.008) < 1e-9);
      CHECK(!entity(t, "air-001").alive() && entity(t, "tgt-001").alive() && entity(t, "uav-001").alive());
    }
    CHECK(seen);
  }
}

// TC-CORE-043: onboard/<id>/SystemStatus (IMP-CORE-028, IMP-CORE-035, DEC-073, DEC-136)
// - 첫 프레임(0)은 초기 상태 변화로 전 onboard 기체를 ID 순 발행하고, 이후 1 Hz 주기는 50프레임에 위상 분산한다(uav-000: 50/100/..., uav-001: 75/125/...). GCS(onboard 없음)는 내지 않는다
// - 고장 주입·해제·기간 만료 때 바뀐 기체만 다음 발행 프레임에 낸다
// - 다중 고장: engine+sensor+GCS 링크 → FAILED(engine·sensor FAILED, link DEGRADED), 전체 링크 추가 → link FAILED,
//   engine 해제 → DEGRADED. 죽으면 FAILED 한 번, 그 뒤 주기 발행 없음
// - 같은 입력 두 번이면 키·바이트가 같다
struct SysRec {
  std::vector<std::pair<std::string, v1::SystemStatus>> msgs;
  std::vector<std::string> bytes;
  std::unique_ptr<Subscription> sub;
  explicit SysRec(Bus& bus) {
    sub = bus.subscribe("onboard/*/SystemStatus", [this](const Sample& s) {
      msgs.emplace_back(s.key, decode<v1::SystemStatus>(s));
      bytes.push_back(s.key + "|" + std::string(s.payload.begin(), s.payload.end()));
      CHECK(s.encoding == "application/protobuf;swarm.v1.SystemStatus");
    });
  }
};

v1::Health sub_health(const v1::SystemStatus& st, const char* name) {
  for (const auto& s : st.subsystems())
    if (s.name() == name) return s.health();
  return v1::HEALTH_UNSPECIFIED;
}

std::vector<std::string> run_system_status(bool check) {
  InMemoryBus bus;
  SysRec rec(bus);
  core::SimCore sim(bus, core::wp2_provider(), quiet());
  auto sc = one_uav();
  sc.entities[0].set_airframe("skywalker_x8");
  v1::EntitySpec u0 = sc.entities[0];
  u0.set_id("uav-000");
  sc.entities.push_back(u0);  // 시나리오 순서: uav-001, gcs-01, uav-000
  CHECK(sim.load(sc));
  CHECK(rec.msgs.empty());  // 적재만으로는 내지 않는다
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  run_frames(sim, 125);  // 프레임 0..125 → 초기(0,0) + 분산 주기 uav-000(50,100), uav-001(75,125)

  auto since = [&](std::size_t from) {
    return std::vector<std::pair<std::string, v1::SystemStatus>>(rec.msgs.begin() + static_cast<std::ptrdiff_t>(from),
                                                                 rec.msgs.end());
  };
  if (check) {
    CHECK(rec.msgs.size() == 6);
    const std::uint64_t expected_frames[] = {0, 0, 50, 75, 100, 125};
    for (std::size_t k = 0; k < rec.msgs.size() && k < 6; ++k) {
      const auto& [key, st] = rec.msgs[k];
      CHECK(key == (k % 2 == 0 ? "onboard/uav-000/SystemStatus" : "onboard/uav-001/SystemStatus"));
      CHECK(st.header().frame() == expected_frames[k] && st.header().sim_time_us() == expected_frames[k] * 20000);
      CHECK(st.header().seq() == k / 2 && st.header().source() == (k % 2 == 0 ? "uav-000" : "uav-001"));
      CHECK(st.health() == v1::HEALTH_NOMINAL && st.energy_frac() == 1.0 && st.subsystems_size() == 4);
      CHECK(st.subsystems(0).name() == "engine" && st.subsystems(1).name() == "nav" &&
            st.subsystems(2).name() == "sensor" && st.subsystems(3).name() == "link");
    }
  }

  // 단일 고장: NAV 0.4 s → 바로 다음 프레임에 uav-001만 DEGRADED, 주입 시각 + 0.4 s(20프레임) 프레임에 만료로 NOMINAL
  std::size_t mark = rec.msgs.size();
  const std::uint64_t f0 = sim.frame();
  sim.submit(fault_cmd("uav-001", v1::FAULT_KIND_NAV, 0.4));
  run_frames(sim, 21);
  if (check) {
    const auto got = since(mark);
    CHECK(got.size() == 2);
    if (got.size() == 2) {
      CHECK(got[0].first == "onboard/uav-001/SystemStatus" && got[0].second.header().frame() == f0 + 1);
      CHECK(got[0].second.health() == v1::HEALTH_DEGRADED && sub_health(got[0].second, "nav") == v1::HEALTH_FAILED);
      CHECK(sub_health(got[0].second, "engine") == v1::HEALTH_NOMINAL);
      CHECK(got[1].first == "onboard/uav-001/SystemStatus" && got[1].second.header().frame() == f0 + 20);
      CHECK(got[1].second.health() == v1::HEALTH_NOMINAL && sub_health(got[1].second, "nav") == v1::HEALTH_NOMINAL);
    }
  }

  // 다중 고장(같은 프레임에 셋) → 변화 한 번
  mark = rec.msgs.size();
  sim.submit(fault_cmd("uav-000", v1::FAULT_KIND_ENGINE));
  sim.submit(fault_cmd("uav-000", v1::FAULT_KIND_SENSOR));
  sim.submit(fault_cmd("uav-000", v1::FAULT_KIND_GCS_LINK_CUT));
  run_frames(sim, 1);
  sim.submit(fault_cmd("uav-000", v1::FAULT_KIND_LINK_CUT));
  run_frames(sim, 1);
  sim.submit(fault_cmd("uav-000", v1::FAULT_KIND_ENGINE, 0.0, true));
  run_frames(sim, 1);
  if (check) {
    const auto got = since(mark);
    CHECK(got.size() == 3);
    if (got.size() == 3) {
      for (const auto& g : got) CHECK(g.first == "onboard/uav-000/SystemStatus");
      const auto& a = got[0].second;
      CHECK(a.health() == v1::HEALTH_FAILED && sub_health(a, "engine") == v1::HEALTH_FAILED &&
            sub_health(a, "sensor") == v1::HEALTH_FAILED && sub_health(a, "link") == v1::HEALTH_DEGRADED &&
            sub_health(a, "nav") == v1::HEALTH_NOMINAL);
      CHECK(got[1].second.health() == v1::HEALTH_FAILED && sub_health(got[1].second, "link") == v1::HEALTH_FAILED);
      const auto& c = got[2].second;
      CHECK(c.health() == v1::HEALTH_DEGRADED && sub_health(c, "engine") == v1::HEALTH_NOMINAL &&
            sub_health(c, "sensor") == v1::HEALTH_FAILED);
    }
  }

  // 다음 1 s 창(프레임 150..199)에서 두 기체 모두 분산 주기 발행(uav-000 @ 150, uav-001 @ 175). 고장 상태는 그대로 실린다
  mark = rec.msgs.size();
  CHECK(sim.frame() < 150);
  run_frames(sim, 199 - sim.frame());
  if (check) {
    const auto got = since(mark);
    CHECK(got.size() == 2);
    if (got.size() == 2) {
      CHECK(got[0].first == "onboard/uav-000/SystemStatus" && got[0].second.header().frame() == 150);
      CHECK(got[0].second.health() == v1::HEALTH_DEGRADED);
      CHECK(got[1].first == "onboard/uav-001/SystemStatus" && got[1].second.header().frame() == 175 &&
            got[1].second.health() == v1::HEALTH_NOMINAL);
    }
  }

  // 죽으면 FAILED 한 번, 그 뒤 주기 발행은 살아 있는 기체만. 같은 프레임(200) 안에서도 ID 순이다
  mark = rec.msgs.size();
  sim.submit(fault_cmd("uav-001", v1::FAULT_KIND_KILL));
  run_frames(sim, 60);  // 199 → 259, 경계 200·250
  if (check) {
    const auto got = since(mark);
    CHECK(got.size() == 3);
    if (got.size() == 3) {
      CHECK(got[0].first == "onboard/uav-000/SystemStatus" && got[0].second.header().frame() == 200);
      CHECK(got[1].first == "onboard/uav-001/SystemStatus" && got[1].second.header().frame() == 200);
      CHECK(got[1].second.health() == v1::HEALTH_FAILED);
      for (const auto& s : got[1].second.subsystems()) CHECK(s.health() == v1::HEALTH_FAILED);
      CHECK(got[2].first == "onboard/uav-000/SystemStatus" && got[2].second.header().frame() == 250);
    }
  }
  return rec.bytes;
}

void test_system_status() {
  const auto a = run_system_status(true);
  const auto b = run_system_status(false);
  CHECK(!a.empty() && a == b);
}

// TC-CORE-044: NavigationBatch (IMP-CORE-029, DEC-081). 프레임당 1건, ID 순, 항목 header.source가 기체 ID,
// 항법 고장·사망 기체 제외, 전원 제외여도 빈 배치, 기체별 키 미발행, reset 뒤 seq 재시작
void test_nav_batch() {
  InMemoryBus bus;
  Recorder rec(bus);
  std::size_t legacy = 0;
  auto legacy_sub = bus.subscribe("onboard/*/NavigationReport", [&](const Sample&) { ++legacy; });
  core::SimCore sim(bus, core::mock::provider(), quiet());
  auto sc = one_uav();
  v1::EntitySpec u0 = sc.entities[0];
  u0.set_id("uav-000");
  sc.entities.push_back(u0);  // 시나리오 순서: uav-001, gcs-01, uav-000
  CHECK(sim.load(sc));
  CHECK(rec.nav_batches.empty());
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  run_frames(sim, 10);

  auto sources = [](const v1::NavigationBatch& b) {
    std::string out;
    for (const auto& r : b.reports()) out += r.header().source() + ",";
    return out;
  };
  CHECK(rec.nav_batches.size() == 11);
  for (std::size_t f = 0; f < rec.nav_batches.size(); ++f) {
    const auto& b = rec.nav_batches[f];
    CHECK(b.header().frame() == f && b.header().sim_time_us() == f * 20000);
    CHECK(b.header().seq() == f && b.header().source() == "core-0");
    CHECK(sources(b) == "uav-000,uav-001,");
    for (const auto& r : b.reports()) {
      CHECK(r.header().frame() == f && r.header().sim_time_us() == f * 20000 && r.header().seq() == f);
      CHECK(r.has_kinematics() && r.kinematics().position().lat_deg() > 36.9);
    }
  }
  CHECK(legacy == 0);

  auto last_sources = [&] { return sources(rec.nav_batches.back()); };
  sim.submit(fault_cmd("uav-000", v1::FAULT_KIND_NAV));
  run_frames(sim, 1);
  CHECK(last_sources() == "uav-001,");
  CHECK(rec.nav_batches.back().reports(0).header().seq() == 11);
  sim.submit(fault_cmd("uav-001", v1::FAULT_KIND_NAV));
  const auto before = rec.nav_batches.size();
  run_frames(sim, 2);
  CHECK(rec.nav_batches.size() == before + 2 && rec.nav_batches.back().reports_size() == 0);  // 빈 배치도 낸다
  CHECK(rec.nav_batches.back().header().frame() == 13);
  sim.submit(fault_cmd("uav-000", v1::FAULT_KIND_NAV, 0.0, true));
  sim.submit(fault_cmd("uav-001", v1::FAULT_KIND_NAV, 0.0, true));
  sim.submit(fault_cmd("uav-001", v1::FAULT_KIND_KILL));
  run_frames(sim, 1);
  CHECK(last_sources() == "uav-000,");
  CHECK(rec.nav_batches.back().reports(0).header().seq() == 11);  // 빠진 동안 seq를 쓰지 않는다

  sim.submit(simple([](auto& c) { c.mutable_reset(); }));
  sim.poll(Clock::now());
  rec.nav_batches.clear();
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  run_frames(sim, 1);
  CHECK(!rec.nav_batches.empty() && rec.nav_batches[0].header().seq() == 0 && sources(rec.nav_batches[0]) == "uav-000,uav-001,");
  CHECK(legacy == 0);

  // 잡음 난수는 ID 순으로 쓴다: 시나리오 나열 순서를 바꿔도 배치가 바이트까지 같다
  auto noisy = [](bool reversed) {
    InMemoryBus b;
    Recorder r(b);
    core::CoreConfig cfg = quiet();
    cfg.nav_noise = [](const std::string&, v1::NavigationReport& nav, std::mt19937_64& rng) {
      std::normal_distribution<double> n(0.0, 3.0);
      nav.mutable_kinematics()->mutable_position()->set_alt_m(nav.kinematics().position().alt_m() + n(rng));
    };
    core::SimCore s(b, core::mock::provider(), cfg);
    core::Scenario sn = one_uav();
    sn.entities.pop_back();
    for (const char* id : {"uav-002", "uav-003"}) {
      v1::EntitySpec e = sn.entities[0];
      e.set_id(id);
      sn.entities.push_back(e);
    }
    if (reversed) std::reverse(sn.entities.begin(), sn.entities.end());
    CHECK(s.load(sn));
    s.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50, 42));
    run_frames(s, 20);
    std::string out;
    for (const auto& m : r.nav_batches) out += m.SerializeAsString();
    return out;
  };
  const auto forward = noisy(false), reversed = noisy(true);
  CHECK(!forward.empty() && forward == reversed);
}

// TC-CORE-045: ControlBatch 구독 (IMP-CORE-030, DEC-081). 참여자별 배치 모두 적용, 모르는 ID·모델 없는 기체·빈 ID 무시,
// 깨진 배치·기체별 옛 키 무시, 다음 적분에서 적용, 같은 프레임 안 최신값, lockstep에서 두 참여자 도착 순서와 무관
v1::ControlOutput speed_cmd(double v) {
  v1::ControlOutput c;
  c.mutable_kinematic()->set_speed_mps(v);
  return c;
}

void test_control_batch() {
  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::mock::provider(), quiet());
  auto sc = one_uav();
  v1::EntitySpec u0 = sc.entities[0];
  u0.set_id("uav-000");
  sc.entities.push_back(u0);
  CHECK(sim.load(sc));
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  run_frames(sim, 1);

  // 참여자 둘이 각자 기체를 맡는다. 잘못된 항목이 섞여도 나머지는 적용된다
  put_controls(bus, "agent-0", {{"uav-999", speed_cmd(5.0)}, {"", speed_cmd(5.0)}, {"gcs-01", speed_cmd(5.0)}, {"uav-000", speed_cmd(15.0)}});
  put_control(bus, "uav-001", speed_cmd(35.0), "agent-1");
  run_frames(sim, 1000);
  CHECK(sim.control_mismatches() == 0);
  CHECK(std::abs(ground_speed(entity(rec.truths.back(), "uav-000")) - 15.0) < 0.5);
  CHECK(std::abs(ground_speed(entity(rec.truths.back(), "uav-001")) - 35.0) < 0.5);

  // 기체별 옛 키와 깨진 배치는 무시한다
  put(bus, keys::onboard("uav-001", "ControlOutput"), speed_cmd(5.0));
  const std::uint8_t garbage[] = {0xff, 0xff, 0xff};
  bus.put(keys::control_batch("agent-0"), garbage, "application/protobuf;swarm.v1.ControlBatch");
  run_frames(sim, 500);
  CHECK(std::abs(ground_speed(entity(rec.truths.back(), "uav-001")) - 35.0) < 0.5);

  // 입력은 poll 때 적분에 쓰인다. 받기만 해서는 아무 일도 없다
  v1::ControlOutput bad;
  bad.mutable_actuator()->set_throttle(1.0);
  put_control(bus, "uav-001", bad, "agent-1");
  CHECK(sim.control_mismatches() == 0);
  run_frames(sim, 1);
  CHECK(sim.control_mismatches() == 1);

  // 같은 프레임의 한 참여자 안에서는 나중 배치가 이긴다(좋은 입력 뒤 나쁜 입력 → 불일치 1건, 이전 입력 유지)
  put_control(bus, "uav-001", speed_cmd(5.0), "agent-1");
  put_control(bus, "uav-001", bad, "agent-1");
  run_frames(sim, 500);
  CHECK(sim.control_mismatches() == 2);
  CHECK(std::abs(ground_speed(entity(rec.truths.back(), "uav-001")) - 35.0) < 0.5);

  // 두 참여자가 같은 기체를 보내면 이름이 뒤인 쪽이 이긴다. lockstep에서 도착 순서가 달라도 truth가 같다
  auto lockstep = [](bool a_first) {
    InMemoryBus b;
    Recorder r(b);
    core::SimCore s(b, core::mock::provider(), quiet({"agent-a", "agent-b"}));
    auto sub = b.subscribe(keys::kClockTick, [&](const Sample& smp) {
      const auto tick = decode<v1::ClockTick>(smp);
      auto send = [&](const char* who, double v) {
        put_control(b, "uav-001", speed_cmd(v), who);
        v1::FrameDone d;
        d.set_participant(who);
        d.set_frame(tick.frame());
        put(b, keys::clock_done(who), d);
      };
      if (a_first) {
        send("agent-a", 15.0);
        send("agent-b", 35.0);
      } else {
        send("agent-b", 35.0);
        send("agent-a", 15.0);
      }
    });
    CHECK(s.load(one_uav()));
    ready(b, "agent-a");
    ready(b, "agent-b");
    s.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 50, 42));
    const auto t = Clock::now();
    for (int i = 0; i < 3000 && s.frame() < 1000; ++i) s.poll(t);
    CHECK(s.frame() == 1000);
    CHECK(std::abs(ground_speed(entity(r.truths.back(), "uav-001")) - 35.0) < 0.5);
    return r.truth_bytes.back();
  };
  const auto a = lockstep(true), b = lockstep(false);
  CHECK(!a.empty() && a == b);
}

// TC-CORE-046: 모의 시각 기준 (IMP-CORE-031, DEC-098)
// - 적히지 않은 시나리오는 적재 때 벽시계 UTC로 채우고, 적재 직후·LOADED 1초 재발행·lockstep 준비 대기 재발행에 같은 값을 싣는다
// - Reset은 적히지 않았을 때만 다시 채운다. LoadScenario로 다시 적재해도 같다. 적힌 값은 그대로 쓰고 벽시계를 읽지 않는다
// - 원본 없는 시나리오(내장·최소 JSON)도 같다. proto JSON 파일(--scenario)의 run.epochUtcUs를 읽는다
// - 시계를 끼우지 않으면 system_clock(지금 ±1분)이다
void test_epoch_utc() {
  constexpr std::int64_t kWall = 1'763'600'000'000'000;  // 가짜 벽시계 시작값
  constexpr std::int64_t kWritten = 1'767'225'600'000'000;  // 2026-01-01T00:00:00Z
  InMemoryBus bus;
  std::vector<v1::Scenario> got;
  auto sub = bus.subscribe(keys::kSimCtrlScenario, [&](const Sample& s) { got.push_back(decode<v1::Scenario>(s)); });
  int reads = 0;
  core::CoreConfig cfg = quiet();
  cfg.utc_now_us = [&] { return kWall + 1'000'000 * reads++; };
  core::SimCore sim(bus, core::mock::provider(), cfg);

  v1::Scenario msg;
  msg.set_name("epoch");
  msg.mutable_run()->set_mode(v1::RUN_MODE_FREERUN);
  for (const auto& e : one_uav().entities) *msg.add_entities() = e;
  auto load_cmd = [](const v1::Scenario& m) {
    v1::SimCommand c;
    *c.mutable_load()->mutable_scenario() = m;
    return c;
  };
  const auto t0 = Clock::now();
  sim.submit(load_cmd(msg));
  sim.poll(t0);
  CHECK(got.size() == 1 && reads == 1);
  CHECK(sim.epoch_utc_us() == kWall && got.back().run().epoch_utc_us() == kWall);
  sim.poll(t0 + 1200ms);  // LOADED 1초 재발행: 같은 값, 벽시계를 다시 읽지 않는다
  CHECK(got.size() == 2 && got.back().run().epoch_utc_us() == kWall && reads == 1);

  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  run_frames(sim, 3);
  CHECK(sim.epoch_utc_us() == kWall);  // 실행 중에는 바뀌지 않는다
  sim.submit(simple([](auto& c) { c.mutable_reset(); }));
  sim.poll(t0 + 3s);
  CHECK(reads == 2 && sim.epoch_utc_us() == kWall + 1'000'000);
  CHECK(got.back().run().epoch_utc_us() == kWall + 1'000'000);
  sim.submit(load_cmd(msg));  // 다시 적재해도 적히지 않았으니 다시 채운다
  sim.poll(t0 + 4s);
  CHECK(reads == 3 && got.back().run().epoch_utc_us() == kWall + 2'000'000);

  // 적힌 값은 적재·Reset·재발행 모두 그대로다
  v1::Scenario written = msg;
  written.mutable_run()->set_epoch_utc_us(kWritten);
  sim.submit(load_cmd(written));
  sim.poll(t0 + 5s);
  CHECK(sim.epoch_utc_us() == kWritten && got.back().run().epoch_utc_us() == kWritten);
  sim.submit(simple([](auto& c) { c.mutable_reset(); }));
  sim.poll(t0 + 6s);
  sim.poll(t0 + 8s);
  CHECK(got.back().run().epoch_utc_us() == kWritten && reads == 3);
  const auto expected = [&] {
    v1::Scenario m = written;
    return m.SerializeAsString();
  }();
  CHECK(got.back().SerializeAsString() == expected);  // 원본 그대로

  // 원본 없는 시나리오
  core::Scenario plain = one_uav();
  CHECK(sim.load(plain));
  CHECK(reads == 4 && got.back().run().epoch_utc_us() == kWall + 3'000'000);
  plain.epoch_utc_us = kWritten;
  CHECK(sim.load(plain));
  CHECK(reads == 4 && got.back().run().epoch_utc_us() == kWritten);
  CHECK(core::to_proto(plain).run().epoch_utc_us() == kWritten);

  // lockstep 준비 대기 중 1초 재발행에도 싣는다
  core::Scenario ls = one_uav();
  ls.mode = v1::RUN_MODE_LOCKSTEP;
  ls.participants = {"agent-host-1"};
  CHECK(sim.load(ls));
  const auto filled = sim.epoch_utc_us();
  sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 50));
  const auto t1 = t0 + 20s;
  sim.poll(t1);
  const auto before = got.size();
  sim.poll(t1 + 1200ms);
  CHECK(sim.state() == v1::SIM_RUN_STATE_RUNNING && sim.frame() == 0);
  CHECK(got.size() == before + 1 && got.back().run().epoch_utc_us() == filled && filled == kWall + 4'000'000);

  // --scenario 파일(proto JSON)의 값
  const auto path = std::filesystem::temp_directory_path() / "swarm_tc_core_046.json";
  {
    std::ofstream f(path);
    f << R"({"name": "epoch-file", "run": {"mode": "RUN_MODE_FREERUN", "frameHz": 50, "epochUtcUs": "1767225600000000"},
             "entities": [{"id": "uav-001", "kind": "ENTITY_KIND_UAV", "dynamics": "DYNAMICS_KIND_DOF2",
                           "initial": {"position": {"latDeg": 37.0, "lonDeg": 127.0, "altM": 500}}}]})";
  }
  const core::Scenario from_file = core::read_scenario_file(path.string());
  std::filesystem::remove(path);
  CHECK(from_file.epoch_utc_us == kWritten);

  // 시계를 끼우지 않으면 system_clock
  InMemoryBus bus2;
  core::SimCore real(bus2, core::mock::provider(), quiet());
  CHECK(real.load(one_uav()));
  const std::int64_t now = std::chrono::duration_cast<std::chrono::microseconds>(
                               std::chrono::system_clock::now().time_since_epoch()).count();
  CHECK(std::llabs(real.epoch_utc_us() - now) < 60'000'000);
}

// TC-CORE-047: sim/ctrl/scenario 조회 응답 (IMP-CORE-032, DEC-109)
// - 적재 전에는 빈 응답, 적재 뒤에는 마지막 발행본과 같은 키·바이트·encoding 한 건(CLI 재정의·epoch 반영)
// - 실행 중(첫 틱 뒤)에도 답하고, 다른 스레드의 조회가 시뮬레이션 루프와 동시에 돌아도 같은 응답이다
// - Reset(epoch 다시 채움)과 재적재 뒤에는 새 발행본으로, 거부된 적재는 기존 응답을 그대로 둔다
void test_scenario_query() {
  InMemoryBus bus;
  std::vector<Sample> pubs;
  auto sub = bus.subscribe(keys::kSimCtrlScenario, [&](const Sample& s) { pubs.push_back(s); });
  auto query = [&bus] { return bus.get(keys::kSimCtrlScenario, std::chrono::milliseconds(100)); };
  auto same = [](const Sample& a, const Sample& b) {
    return a.key == b.key && a.payload == b.payload && a.encoding == b.encoding;
  };
  auto parsed = [](const Sample& s) {
    v1::Scenario m;
    CHECK(m.ParseFromArray(s.payload.data(), static_cast<int>(s.payload.size())));
    return m;
  };
  std::int64_t wall = 1'763'600'000'000'000;
  core::CoreConfig cfg = quiet();
  cfg.utc_now_us = [&wall] { return wall += 1'000'000; };
  core::SimCore sim(bus, core::mock::provider(), cfg);
  CHECK(query().empty());  // 적재 전

  core::Scenario sc = one_uav();
  core::apply_run_override(sc, {"freerun", "0", "", ""});  // CLI --mode·--rate 재정의
  CHECK(sim.load(sc));
  auto r = query();
  CHECK(r.size() == 1 && pubs.size() == 1 && same(r[0], pubs.back()));
  CHECK(r.size() == 1 && r[0].encoding == protobuf_encoding("swarm.v1.Scenario"));
  if (r.size() == 1) {
    const auto m = parsed(r[0]);
    CHECK(m.run().mode() == v1::RUN_MODE_FREERUN && m.run().epoch_utc_us() == sim.epoch_utc_us());
  }

  // 실행 중(첫 틱 뒤)
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  run_frames(sim, 5);
  r = query();
  CHECK(sim.frame() >= 5 && r.size() == 1 && same(r[0], pubs.back()));
  // 다른 스레드의 조회가 루프와 동시에 돈다
  {
    const Sample expect = pubs.back();
    std::atomic<bool> stop{false};
    std::atomic<int> ok{0}, bad{0};
    std::thread q([&] {
      do {
        const auto rr = query();
        if (rr.size() == 1 && same(rr[0], expect)) ++ok;
        else ++bad;
      } while (!stop);
    });
    run_frames(sim, 300);
    stop = true;
    q.join();
    CHECK(ok > 0 && bad == 0);
  }
  // 실행 중 적재는 거부되고 응답은 그대로다
  const Sample running = pubs.back();
  core::Scenario other = one_uav();
  other.name = "second";
  CHECK(!sim.load(other));
  r = query();
  CHECK(r.size() == 1 && same(r[0], running));

  // Reset: epoch를 다시 채운 새 발행본으로 답한다
  const auto epoch0 = sim.epoch_utc_us();
  sim.submit(simple([](auto& c) { c.mutable_reset(); }));
  sim.poll(Clock::now());
  r = query();
  CHECK(sim.state() == v1::SIM_RUN_STATE_LOADED && r.size() == 1 && same(r[0], pubs.back()));
  CHECK(r.size() == 1 && parsed(r[0]).run().epoch_utc_us() == sim.epoch_utc_us() && sim.epoch_utc_us() != epoch0);

  // 재적재: 새 시나리오로 답한다
  CHECK(sim.load(other));
  r = query();
  CHECK(r.size() == 1 && same(r[0], pubs.back()) && parsed(r[0]).name() == "second");
  // 1초 재발행 뒤에도 발행본과 같다
  const auto n = pubs.size();
  sim.poll(Clock::now() + std::chrono::milliseconds(1500));
  r = query();
  CHECK(pubs.size() == n + 1 && r.size() == 1 && same(r[0], pubs.back()));

  // SimCore를 없애면 응답자도 사라진다
  { core::SimCore gone(bus, core::mock::provider(), quiet()); }
  CHECK(query().size() == 1);  // 남은 sim 하나만 답한다
}

// TC-CORE-048: RunSpec.duration_s 도달 시 시뮬레이션 자동 종료
void test_duration_stop() {
  InMemoryBus bus;
  auto sc = core::builtin_scenario(1);
  sc.mode = v1::RUN_MODE_FREERUN;
  sc.rate = 0.0;
  sc.frame_hz = 50;
  sc.duration_s = 0.2;  // 50 Hz × 0.2 s = 10 프레임
  core::SimCore sim(bus, core::mock::provider(), quiet());
  CHECK(sim.load(sc));
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  const auto now = Clock::now();
  for (int i = 0; i < 30 && sim.state() != v1::SIM_RUN_STATE_STOPPED; ++i) sim.poll(now);
  CHECK(sim.state() == v1::SIM_RUN_STATE_STOPPED);
  CHECK(sim.frame() == 10);
}

// TC-CORE-049: onboard/<id>/WeaponEngagementZone 1 Hz·잔량변화 발행 및 StrikeActivity.time_to_impact_s 1 Hz 비행 중 보고
// (IMP-CORE-033, DEC-119, DEC-124)
void test_wez_and_strike_tti() {
  struct Rec {
    std::vector<std::pair<std::string, v1::WeaponEngagementZone>> wez;
    std::vector<v1::StrikeActivity> strikes;
    std::vector<std::string> wez_bytes;
    std::vector<std::string> strike_bytes;
    std::vector<std::string> wez_encodings;
  };

  auto run_lockstep = []() {
    Rec r;
    core::Scenario sc;
    sc.name = "wez-tti";
    sc.seed = 42;
    sc.mode = v1::RUN_MODE_LOCKSTEP;
    sc.rate = 0.0;
    sc.frame_hz = 50;
    sc.participants = {"agent-1"};

    auto add = [&](const char* id, v1::EntityKind kind, v1::Side side, double lat, double alt) {
      v1::EntitySpec e;
      e.set_id(id);
      e.set_kind(kind);
      e.set_side(side);
      e.set_dynamics(v1::DYNAMICS_KIND_STATIC);
      e.mutable_initial()->mutable_position()->set_lat_deg(lat);
      e.mutable_initial()->mutable_position()->set_lon_deg(127.0);
      e.mutable_initial()->mutable_position()->set_alt_m(alt);
      e.mutable_initial()->mutable_attitude()->set_w(1.0);
      sc.entities.push_back(e);
      return &sc.entities.back();
    };
    auto* armed = add("uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 37.0, 600.0);
    auto* agm = armed->add_payloads();
    agm->set_id("agm1");
    agm->set_type("agm_short");
    agm->set_count(2);

    auto* unarmed = add("uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 37.0, 600.0);
    auto* cam = unarmed->add_payloads();
    cam->set_id("cam0");
    cam->set_type("camera");

    add("tgt-01", v1::ENTITY_KIND_GROUND_TARGET, v1::SIDE_RED, 37.025, 0.0);  // 북쪽 약 2.77 km

    InMemoryBus bus;
    std::vector<std::unique_ptr<Subscription>> subs;
    subs.push_back(bus.subscribe("onboard/*/WeaponEngagementZone", [&](const Sample& s) {
      r.wez.emplace_back(s.key, decode<v1::WeaponEngagementZone>(s));
      r.wez_bytes.emplace_back(s.payload.begin(), s.payload.end());
      r.wez_encodings.push_back(s.encoding);
    }));
    subs.push_back(bus.subscribe("onboard/*/StrikeActivity", [&](const Sample& s) {
      r.strikes.push_back(decode<v1::StrikeActivity>(s));
      r.strike_bytes.emplace_back(s.payload.begin(), s.payload.end());
    }));

    core::SimCore sim(bus, core::mock::provider(), quiet());
    CHECK(sim.load(sc));
    ready(bus, "agent-1");
    sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 50));

    auto t = Clock::now();
    sim.poll(t);  // tick 0 발행
    auto step_frame = [&](std::uint64_t f) {
      v1::FrameDone d;
      d.set_participant("agent-1");
      d.set_frame(f);
      put(bus, keys::clock_done("agent-1"), d);
      CHECK(sim.poll(t += 1ms));
    };

    for (std::uint64_t f = 0; f < 900; ++f) {
      // 프레임 65(1.3 s): 첫 발사(잔량 2→1)
      if (f == 65) {
        v1::StrikeCommand cmd;
        cmd.set_payload_id("agm1");
        cmd.set_target_id("tgt-01");
        put(bus, keys::onboard("uav-001", "StrikeCommand"), cmd);
      }
      // 프레임 700(14.0 s): 두 번째 발사(잔량 1→0, 조준점 사격)
      if (f == 700) {
        v1::StrikeCommand cmd;
        cmd.set_payload_id("agm1");
        cmd.mutable_aim_point()->set_lat_deg(37.025);
        cmd.mutable_aim_point()->set_lon_deg(127.0);
        cmd.mutable_aim_point()->set_alt_m(0.0);
        put(bus, keys::onboard("uav-001", "StrikeCommand"), cmd);
      }
      // 프레임 720(14.4 s): 잔량 0 → REJECTED(no_stores)
      if (f == 720) {
        v1::StrikeCommand cmd;
        cmd.set_payload_id("agm1");
        cmd.mutable_aim_point()->set_lat_deg(37.025);
        cmd.mutable_aim_point()->set_lon_deg(127.0);
        cmd.mutable_aim_point()->set_alt_m(0.0);
        put(bus, keys::onboard("uav-001", "StrikeCommand"), cmd);
      }
      step_frame(f);
    }
    return r;
  };

  const auto a = run_lockstep();
  const auto b = run_lockstep();

  // lockstep 결정성: 두 실행의 WEZ·StrikeActivity 바이트열 완전 일치
  CHECK(!a.wez_bytes.empty() && a.wez_bytes == b.wez_bytes);
  CHECK(!a.strike_bytes.empty() && a.strike_bytes == b.strike_bytes);

  // WEZ 검증: uav-001만 발행, uav-002(비무장) 미발행, 인코딩·seq 연속, 1 Hz 및 잔량변화(프레임 65) 발행, 잔량 0(>=700) 중단
  std::vector<std::uint64_t> wez_frames;
  for (std::size_t i = 0; i < a.wez.size(); ++i) {
    const auto& [key, w] = a.wez[i];
    CHECK(key == "onboard/uav-001/WeaponEngagementZone");
    CHECK(a.wez_encodings[i] == protobuf_encoding("swarm.v1.WeaponEngagementZone"));
    CHECK(w.header().source() == "uav-001");
    CHECK(w.header().seq() == i);
    CHECK(w.wez_id() == "wez-uav-001-agm1" && w.payload_id() == "agm1");
    CHECK(w.range_max_aero_size() >= 3);
    CHECK(w.fov_half_angle_rad() > 0.0 && w.time_to_release_s() >= 0.0);
    const int mid = w.range_max_aero_size() / 2;
    CHECK(w.range_minimum(mid).range_m() > 0.0 &&
          w.range_minimum(mid).range_m() <= w.range_turn_and_run(mid).range_m() &&
          w.range_turn_and_run(mid).range_m() <= w.range_optimal(mid).range_m() &&
          w.range_optimal(mid).range_m() <= w.range_max_aero(mid).range_m());
    wez_frames.push_back(w.header().frame());
  }
  CHECK(!wez_frames.empty() && wez_frames.front() == 0);
  CHECK(std::find(wez_frames.begin(), wez_frames.end(), 50) != wez_frames.end());
  CHECK(std::find(wez_frames.begin(), wez_frames.end(), 65) != wez_frames.end());  // 잔량 2→1 즉시 발행
  CHECK(std::find(wez_frames.begin(), wez_frames.end(), 100) != wez_frames.end());
  CHECK(wez_frames.back() < 700);  // 프레임 700에서 잔량 0 → 이후 4 s 동안 미발행

  // StrikeActivity.time_to_impact_s 검증: 첫 발사(wpn-uav-001-01) 발사 직후 + 비행 중 1 Hz 감소, IMPACT·REJECTED 생략
  std::vector<std::pair<std::uint64_t, double>> w1_tti;
  bool w1_impact = false, w1_impact_has_tti = false;
  bool rej_seen = false, rej_has_tti = false;
  for (std::size_t i = 0; i < a.strikes.size(); ++i) {
    const auto& sa = a.strikes[i];
    CHECK(sa.header().seq() == i);
    if (sa.weapon_entity() == "wpn-uav-001-01") {
      if (sa.state() == v1::STRIKE_STATE_LAUNCHED) {
        CHECK(sa.has_time_to_impact_s() && std::isfinite(sa.time_to_impact_s()) && sa.time_to_impact_s() >= 0.0);
        w1_tti.emplace_back(sa.header().sim_time_us(), sa.time_to_impact_s());
      } else if (sa.state() == v1::STRIKE_STATE_IMPACT) {
        w1_impact = true;
        w1_impact_has_tti = sa.has_time_to_impact_s();
      }
    } else if (sa.state() == v1::STRIKE_STATE_REJECTED && sa.reason() == "no_stores") {
      rej_seen = true;
      rej_has_tti = sa.has_time_to_impact_s();
    }
  }
  CHECK(w1_tti.size() >= 4);
  for (std::size_t i = 1; i < w1_tti.size(); ++i) {
    CHECK(w1_tti[i].first - w1_tti[i - 1].first == 1'000'000);
    CHECK(w1_tti[i].second < w1_tti[i - 1].second);
  }
  CHECK(w1_impact && !w1_impact_has_tti);
  CHECK(rej_seen && !rej_has_tti);
}

// TC-CORE-050: Aerosonde 6-DoF 시나리오 적재·ActuatorCmd 제어·ENGINE 고장·lockstep 결정론 (IMP-DYN-011, DEC-126)
void test_dof6_scenario_run() {
  dyn::Dof6Model ref_m;
  const auto tr = ref_m.compute_trim(25.0, 0.0, dyn::Environment{});
  CHECK(tr.ok);

  auto make_sc = [&]() {
    core::Scenario sc;
    sc.name = "aerosonde-dof6";
    sc.frame_hz = 50;
    sc.mode = v1::RUN_MODE_LOCKSTEP;
    sc.rate = 0.0;
    sc.seed = 42;
    sc.participants = {"agent-0"};
    v1::EntitySpec u;
    u.set_id("uav-001");
    u.set_kind(v1::ENTITY_KIND_UAV);
    u.set_side(v1::SIDE_BLUE);
    u.set_dynamics(v1::DYNAMICS_KIND_DOF6);
    u.set_airframe("aerosonde");
    auto* k = u.mutable_initial();
    k->mutable_position()->set_lat_deg(37.5);
    k->mutable_position()->set_lon_deg(127.5);
    k->mutable_position()->set_alt_m(500.0);
    // 트림 자세·속도
    k->mutable_velocity_ned_mps()->set_x(25.0);
    k->mutable_velocity_ned_mps()->set_y(0.0);
    k->mutable_velocity_ned_mps()->set_z(0.0);
    double q[4];
    const double cph = std::cos(0.5 * tr.phi), sph = std::sin(0.5 * tr.phi);
    const double cth = std::cos(0.5 * tr.theta), sth = std::sin(0.5 * tr.theta);
    q[0] = cth * cph;
    q[1] = cth * sph;
    q[2] = sth * cph;
    q[3] = -sth * sph;
    k->mutable_attitude()->set_w(q[0]);
    k->mutable_attitude()->set_x(q[1]);
    k->mutable_attitude()->set_y(q[2]);
    k->mutable_attitude()->set_z(q[3]);
    sc.entities.push_back(std::move(u));
    return sc;
  };

  auto run_once = [&](const std::string& integ, bool with_engine_fault) {
    InMemoryBus bus;
    Recorder rec(bus);
    core::Wp2DynamicsOptions opt;
    opt.integrator = integ;
    core::SimCore sim(bus, core::wp2_provider(opt), quiet());
    CHECK(sim.load(make_sc()));
    CHECK(!rec.params.empty() && rec.params.back().plugin() == "dof6");

    // runtime=false 구조 매개변수(mass_kg) 실행 중 변경 거부 확인
    v1::SimCommand sp;
    sp.set_issuer("test");
    sp.mutable_set_params()->set_entity_id("uav-001");
    sp.mutable_set_params()->set_owner(v1::PARAM_OWNER_DYNAMICS);
    (*sp.mutable_set_params()->mutable_values()->mutable_fields())["mass_kg"].set_number_value(15.0);
    sim.submit(sp);

    // lockstep 준비 신호 + 시작
    v1::FrameDone ready;
    ready.set_participant("agent-0");
    ready.set_frame(0);
    put(bus, keys::clock_done("agent-0"), ready);
    sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 0.0, 50, 42));
    auto now = Clock::now();
    sim.poll(now);  // frame 0 발행

    bool saw_mass_rejected = false;
    for (const auto& ep : rec.params)
      for (const auto& r : ep.rejected())
        if (r.name() == "mass_kg" && r.reason() == "not_runtime") saw_mass_rejected = true;
    CHECK(saw_mass_rejected);

    // 잘못된 형식(KinematicCmd) 송신 → mismatch 증가 확인
    v1::ControlOutput bad_cmd;
    bad_cmd.mutable_kinematic()->set_speed_mps(25.0);
    put_control(bus, "uav-001", bad_cmd, "agent-0");

    for (std::uint64_t f = 0; f < 100; ++f) {
      if (with_engine_fault && f == 20) {
        sim.submit(fault_cmd("uav-001", v1::FAULT_KIND_ENGINE));
      }
      if (f >= 1) {
        v1::ControlOutput act;
        auto* a = act.mutable_actuator();
        a->set_aileron(tr.aileron + (f >= 50 && !with_engine_fault ? 0.03 : 0.0));
        a->set_elevator(tr.elevator);
        a->set_rudder(tr.rudder);
        a->set_throttle(tr.throttle);
        put_control(bus, "uav-001", act, "agent-0");
      }
      v1::FrameDone done;
      done.set_participant("agent-0");
      done.set_frame(f);
      put(bus, keys::clock_done("agent-0"), done);
      now += 20ms;
      sim.poll(now);
    }
    CHECK(sim.control_mismatches() >= 1);
    return std::make_pair(rec.truth_bytes, rec.truths.back());
  };

  auto [bytes1, end1] = run_once("rk45", false);
  auto [bytes2, end2] = run_once("rk45", false);
  auto [bytes_rk4, end_rk4] = run_once("rk4", false);
  CHECK(bytes1 == bytes2);  // lockstep 바이트 결정론
  const auto& k_end = end1.entities(0).kinematics();
  CHECK(end1.entities(0).alive());
  CHECK(std::abs(k_end.position().alt_m() - 500.0) < 5.0);
  CHECK(k_end.angular_rate_frd_rps().x() > 0.01);  // 에일러론 +0.03 rad 입력에 우측 롤 응답
  CHECK(std::abs(end_rk4.entities(0).kinematics().position().alt_m() - k_end.position().alt_m()) < 0.05);

  // ENGINE 고장(스로틀 0 차단) → 속도 감소 확인
  auto [bytes_ef, end_ef] = run_once("rk45", true);
  (void)bytes_ef;
  const auto& v_ef = end_ef.entities(0).kinematics().velocity_ned_mps();
  const double spd_ef = std::sqrt(v_ef.x() * v_ef.x() + v_ef.y() * v_ef.y() + v_ef.z() * v_ef.z());
  CHECK(spd_ef < 24.5);
}

// TC-CORE-051: 6-DoF·3-DoF NavigationBatch·TruthFrame의 acceleration_ned_mps2 채움 및 물리 정합 (IMP-CORE-034, DEC-134)
void test_acceleration_ned() {
  dyn::Dof6Model ref_m;
  const double alt0 = 3000.0;  // ISA 고도 트림 정합(DEC-133)까지 함께 확인
  const auto tr = ref_m.compute_trim(25.0, 0.0, dyn::Environment{}, alt0);
  CHECK(tr.ok);

  core::Scenario sc;
  sc.name = "acc-ned-test";
  sc.frame_hz = 50;
  sc.mode = v1::RUN_MODE_FREERUN;
  sc.rate = 0.0;
  sc.seed = 7;

  {
    v1::EntitySpec u6;
    u6.set_id("uav-6dof");
    u6.set_kind(v1::ENTITY_KIND_UAV);
    u6.set_side(v1::SIDE_BLUE);
    u6.set_dynamics(v1::DYNAMICS_KIND_DOF6);
    u6.set_airframe("aerosonde");
    std::vector<double> x_tr(dyn::Dof6Model::kStateSize), u_tr(dyn::Dof6Model::kInputSize);
    const auto tr_mk = ref_m.make_trim_state(37.5, 127.5, alt0, 25.0, 0.0, 0.0, dyn::Environment{}, x_tr, u_tr);
    CHECK(tr_mk.ok);
    dyn::KinematicSample ks_tr;
    ref_m.to_kinematic(x_tr, dyn::Environment{}, ks_tr);
    auto* k = u6.mutable_initial();
    k->mutable_position()->set_lat_deg(ks_tr.lat_deg);
    k->mutable_position()->set_lon_deg(ks_tr.lon_deg);
    k->mutable_position()->set_alt_m(ks_tr.alt_m);
    k->mutable_velocity_ned_mps()->set_x(ks_tr.vel_ned_mps[0]);
    k->mutable_velocity_ned_mps()->set_y(ks_tr.vel_ned_mps[1]);
    k->mutable_velocity_ned_mps()->set_z(ks_tr.vel_ned_mps[2]);
    k->mutable_attitude()->set_w(ks_tr.quat_ned_frd[0]);
    k->mutable_attitude()->set_x(ks_tr.quat_ned_frd[1]);
    k->mutable_attitude()->set_y(ks_tr.quat_ned_frd[2]);
    k->mutable_attitude()->set_z(ks_tr.quat_ned_frd[3]);
    sc.entities.push_back(std::move(u6));
  }
  {
    v1::EntitySpec u3;
    u3.set_id("uav-3dof");
    u3.set_kind(v1::ENTITY_KIND_UAV);
    u3.set_side(v1::SIDE_BLUE);
    u3.set_dynamics(v1::DYNAMICS_KIND_DOF3);
    u3.set_airframe("skywalker_x8");
    auto* k = u3.mutable_initial();
    k->mutable_position()->set_lat_deg(37.5);
    k->mutable_position()->set_lon_deg(127.6);
    k->mutable_position()->set_alt_m(500.0);
    k->mutable_velocity_ned_mps()->set_x(25.0);
    sc.entities.push_back(std::move(u3));
  }

  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::wp2_provider(), quiet());
  CHECK(sim.load(sc));
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50, 7));

  // 프레임 0 발행: 수평 트림 상태 → has_acceleration_ned_mps2() == true, |acc| ≈ 0
  auto now = Clock::now();
  sim.poll(now);  // frame 0 발행 후 1프레임 적분 → frame 1 발행
  CHECK(rec.nav_batches.size() >= 2 && rec.truths.size() >= 3);

  auto find_nav = [](const v1::NavigationBatch& b, const std::string& id) -> const v1::NavigationReport* {
    for (const auto& r : b.reports())
      if (r.header().source() == id) return &r;
    return nullptr;
  };
  auto vec_norm = [](const v1::Vec3& v) { return std::sqrt(v.x() * v.x() + v.y() * v.y() + v.z() * v.z()); };

  const auto& tf0 = rec.truths[1];  // frame 0 truth (index 0은 load 시점 truth)
  const auto& nb0 = rec.nav_batches[0];
  const auto& t6_0 = entity(tf0, "uav-6dof").kinematics();
  const auto* n6_0 = find_nav(nb0, "uav-6dof");
  CHECK(n6_0 != nullptr);
  if (n6_0) {
    CHECK(t6_0.has_acceleration_ned_mps2() && n6_0->kinematics().has_acceleration_ned_mps2());
    CHECK(vec_norm(t6_0.acceleration_ned_mps2()) < 1e-4);
    CHECK(vec_norm(n6_0->kinematics().acceleration_ned_mps2()) < 1e-4);
  }
  const auto* n3_0 = find_nav(nb0, "uav-3dof");
  CHECK(n3_0 != nullptr && n3_0->kinematics().has_acceleration_ned_mps2());
  if (n3_0) CHECK(vec_norm(n3_0->kinematics().acceleration_ned_mps2()) < 1e-9);

  // 기동 명령 인가: 6-DoF 기수 올림(엘리베이터 -0.08 rad) + 추력 증가, 3-DoF 뱅크 30° + 가속
  for (int f = 0; f < 25; ++f) {
    v1::ControlBatch cb;
    auto* c6 = cb.add_controls();
    c6->mutable_header()->set_source("uav-6dof");
    c6->mutable_actuator()->set_aileron(tr.aileron);
    c6->mutable_actuator()->set_elevator(tr.elevator - 0.08);
    c6->mutable_actuator()->set_rudder(tr.rudder);
    c6->mutable_actuator()->set_throttle(std::min(1.0, tr.throttle + 0.15));

    auto* c3 = cb.add_controls();
    c3->mutable_header()->set_source("uav-3dof");
    c3->mutable_kinematic()->set_speed_mps(30.0);
    c3->mutable_kinematic()->set_bank_rad(30.0 * std::numbers::pi / 180.0);
    c3->mutable_kinematic()->set_climb_rate_mps(0.0);
    put(bus, keys::control_batch("agent-0"), cb);
    now += 20ms;
    sim.poll(now);
  }

  const auto& tf_end = rec.truths.back();
  const auto& tf_prev = rec.truths[rec.truths.size() - 2];
  const auto& nb_end = rec.nav_batches.back();
  const auto& t6_end = entity(tf_end, "uav-6dof").kinematics();
  const auto* n6_end = find_nav(nb_end, "uav-6dof");
  CHECK(n6_end != nullptr && t6_end.has_acceleration_ned_mps2() && n6_end->kinematics().has_acceleration_ned_mps2());
  if (n6_end) {
    const auto& at = t6_end.acceleration_ned_mps2();
    const auto& an = n6_end->kinematics().acceleration_ned_mps2();
    CHECK(std::abs(at.x() - an.x()) < 1e-12 && std::abs(at.y() - an.y()) < 1e-12 && std::abs(at.z() - an.z()) < 1e-12);
    CHECK(at.z() < -0.5);  // 기수 올림 → 상향 관성 가속도 (NED z < 0)
    CHECK(at.x() > 0.2);   // 추력 증가 → 전진 관성 가속도 (NED x > 0)
    // 직전 프레임 속도 차분(dv/dt)과 물리 정합 확인
    const auto& vp = entity(tf_prev, "uav-6dof").kinematics().velocity_ned_mps();
    const auto& vc = t6_end.velocity_ned_mps();
    const double fd_az = (vc.z() - vp.z()) / 0.02;
    CHECK(std::abs(at.z() - fd_az) < 1.5);
  }

  const auto& t3_end = entity(tf_end, "uav-3dof").kinematics();
  const auto* n3_end = find_nav(nb_end, "uav-3dof");
  CHECK(n3_end != nullptr && t3_end.has_acceleration_ned_mps2() && n3_end->kinematics().has_acceleration_ned_mps2());
  if (n3_end) {
    const auto& a3 = n3_end->kinematics().acceleration_ned_mps2();
    CHECK(a3.y() > 2.0);  // 우측 뱅크 선회 → 동향 구심 가속도
    CHECK(a3.x() > 0.2);  // 속도 증가 명령 → 전진 가속도
  }
}

// TC-CORE-052: 1 Hz SystemStatus 50프레임 위상 분산 발행 (IMP-CORE-035, DEC-136, O-44)
// - 다수 기체(100대·75대)에서 50프레임 정상 창 동안 엔티티당 정확히 1회 발행
// - 단일 프레임 피크 발행 수 <= ceil(N / period_frames)
// - 초기 프레임(0) 호환성 유지, GCS 제외, lockstep 결정론(2회 바이트 동일)
void test_system_status_dispersion() {
  auto run_swarm = [](std::size_t n_uavs, std::uint32_t hz, bool check_stats) {
    InMemoryBus bus;
    SysRec rec(bus);
    core::SimCore sim(bus, core::mock::provider(), quiet());

    core::Scenario sc;
    sc.name = "sys-dispersion";
    sc.frame_hz = hz;
    sc.mode = v1::RUN_MODE_FREERUN;
    sc.rate = 0.0;
    sc.seed = 11;
    // 역순으로 넣어 ID 정렬 독립성도 함께 검증한다
    for (std::size_t idx = n_uavs; idx-- > 0;) {
      v1::EntitySpec u;
      char id_buf[16];
      std::snprintf(id_buf, sizeof id_buf, "uav-%03zu", idx);
      u.set_id(id_buf);
      u.set_kind(v1::ENTITY_KIND_UAV);
      u.set_side(v1::SIDE_BLUE);
      u.set_dynamics(v1::DYNAMICS_KIND_DOF2);
      auto* k = u.mutable_initial();
      k->mutable_position()->set_lat_deg(37.0 + 0.001 * static_cast<double>(idx));
      k->mutable_position()->set_lon_deg(127.0);
      k->mutable_position()->set_alt_m(200.0);
      k->mutable_velocity_ned_mps()->set_x(25.0);
      sc.entities.push_back(std::move(u));
    }
    v1::EntitySpec gcs;
    gcs.set_id("gcs-01");
    gcs.set_kind(v1::ENTITY_KIND_GCS);
    gcs.set_side(v1::SIDE_BLUE);
    gcs.set_dynamics(v1::DYNAMICS_KIND_STATIC);
    gcs.mutable_initial()->mutable_position()->set_lat_deg(36.9);
    gcs.mutable_initial()->mutable_position()->set_lon_deg(127.0);
    sc.entities.push_back(std::move(gcs));

    CHECK(sim.load(sc));
    sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, hz, 11));
    run_frames(sim, 3u * hz - 1u);  // 프레임 0 .. 3*hz - 1 (창 0, 1, 2 전체)

    if (check_stats) {
      // GCS 미발행 + 프레임 0 초기 발행(ID 순 전 기체) 확인
      std::vector<std::string> frame0_ids;
      for (const auto& [key, st] : rec.msgs) {
        CHECK(st.header().source() != "gcs-01");
        if (st.header().frame() == 0) frame0_ids.push_back(st.header().source());
      }
      CHECK(frame0_ids.size() == n_uavs);
      CHECK(std::is_sorted(frame0_ids.begin(), frame0_ids.end()));

      // 정상 50프레임 창 [hz, 2*hz-1] 및 [2*hz, 3*hz-1] 각각 검증
      const std::size_t expected_peak = (n_uavs + hz - 1) / hz;  // ceil(N / period)
      for (std::uint64_t win = 1; win <= 2; ++win) {
        const std::uint64_t f_begin = win * hz;
        const std::uint64_t f_end = (win + 1) * hz;
        std::map<std::string, std::size_t> per_entity;
        std::map<std::uint64_t, std::size_t> per_frame;
        for (const auto& [key, st] : rec.msgs) {
          const auto f = st.header().frame();
          if (f >= f_begin && f < f_end) {
            ++per_entity[st.header().source()];
            ++per_frame[f];
          }
        }
        CHECK(per_entity.size() == n_uavs);
        for (const auto& [id, cnt] : per_entity) CHECK(cnt == 1);
        std::size_t peak = 0;
        for (const auto& [f, cnt] : per_frame) peak = std::max(peak, cnt);
        CHECK(peak >= 1 && peak <= expected_peak);
      }
    }
    return rec.bytes;
  };

  // 100대 @ 50 Hz: 창당 100건, 엔티티당 정확히 1회, 프레임 피크 <= ceil(100/50) = 2, 2회 바이트 동일
  const auto run1 = run_swarm(100, 50, true);
  const auto run2 = run_swarm(100, 50, false);
  CHECK(!run1.empty() && run1 == run2);

  // 비배수 75대 @ 50 Hz: 창당 75건, 엔티티당 정확히 1회, 프레임 피크 <= ceil(75/50) = 2
  (void)run_swarm(75, 50, true);
}

// TC-CORE-053: 모기 발사 독립 FPV 예약 슬롯(stowed) 숨김 → StrikeCommand deploy + onboard/MissionPlan → 외부 탄두 폭파 → reset 복원 (IMP-CORE-036, DEC-138)
void test_deployed_fpv_reserved_slot() {
  core::Scenario sc;
  sc.name = "deployed-fpv";
  sc.mode = v1::RUN_MODE_FREERUN;
  sc.frame_hz = 50;
  sc.rate = 0.0;
  sc.seed = 17;

  // 1) 25자 모기 ID + 32자 stowed 예약 슬롯이 validate_scenario를 통과하는지 확인 (DEC-050, DEC-138)
  {
    core::Scenario len_sc = sc;
    const std::string cid = "uav-" + std::string(21, 'a');
    v1::EntitySpec m;
    m.set_id(cid);
    m.set_kind(v1::ENTITY_KIND_UAV);
    m.set_side(v1::SIDE_BLUE);
    m.set_dynamics(v1::DYNAMICS_KIND_STATIC);
    m.mutable_initial()->mutable_position()->set_lat_deg(37.0);
    m.mutable_initial()->mutable_position()->set_lon_deg(127.0);
    m.mutable_initial()->mutable_position()->set_alt_m(500.0);
    v1::EntitySpec s;
    s.set_id("wpn-" + cid + "-01");
    s.set_kind(v1::ENTITY_KIND_FPV);
    s.set_side(v1::SIDE_BLUE);
    s.set_dynamics(v1::DYNAMICS_KIND_DOF3);
    s.set_airframe("skywalker_x8");
    s.set_stowed(true);
    s.set_carrier_entity(cid);
    s.set_carrier_payload_id("bay1");
    s.mutable_initial()->CopyFrom(m.initial());
    len_sc.entities = {m, s};
    CHECK(s.id().size() == 32);
    core::validate_scenario(len_sc);
  }

  v1::EntitySpec gcs;
  gcs.set_id("gcs-01");
  gcs.set_kind(v1::ENTITY_KIND_GCS);
  gcs.set_side(v1::SIDE_BLUE);
  gcs.set_dynamics(v1::DYNAMICS_KIND_STATIC);
  gcs.mutable_initial()->mutable_position()->set_lat_deg(37.0);
  gcs.mutable_initial()->mutable_position()->set_lon_deg(127.0);
  gcs.mutable_initial()->mutable_position()->set_alt_m(0.0);
  sc.entities.push_back(gcs);

  v1::EntitySpec mother;
  mother.set_id("uav-001");
  mother.set_kind(v1::ENTITY_KIND_UAV);
  mother.set_side(v1::SIDE_BLUE);
  mother.set_dynamics(v1::DYNAMICS_KIND_DOF3);
  mother.set_airframe("skywalker_x8");
  mother.set_controlling_gcs("gcs-01");
  mother.mutable_initial()->mutable_position()->set_lat_deg(37.0);
  mother.mutable_initial()->mutable_position()->set_lon_deg(127.0);
  mother.mutable_initial()->mutable_position()->set_alt_m(40.0);
  mother.mutable_initial()->mutable_velocity_ned_mps()->set_x(25.0);
  auto* bay = mother.add_payloads();
  bay->set_id("bay1");
  bay->set_type("fpv");
  bay->set_profile("fpv_generic");
  bay->set_count(1);
  auto* ov = bay->mutable_overrides()->mutable_fields();
  (*ov)["arm_time_s"].set_number_value(0.2);
  (*ov)["proximity_m"].set_number_value(8.0);
  (*ov)["lethal_radius_m"].set_number_value(20.0);
  bay->mutable_deployed_autonomy()->set_ma_plugin("waypoint");
  sc.entities.push_back(mother);

  v1::EntitySpec slot;
  slot.set_id("wpn-uav-001-01");
  slot.set_kind(v1::ENTITY_KIND_FPV);
  slot.set_side(v1::SIDE_BLUE);
  slot.set_dynamics(v1::DYNAMICS_KIND_DOF3);
  slot.set_airframe("skywalker_x8");
  slot.set_controlling_gcs("gcs-01");
  slot.set_stowed(true);
  slot.set_carrier_entity("uav-001");
  slot.set_carrier_payload_id("bay1");
  slot.mutable_initial()->CopyFrom(mother.initial());
  slot.mutable_autonomy()->set_ma_plugin("waypoint");
  sc.entities.push_back(slot);

  // 북쪽 250 m 지점에 지상 표적 (고도 0 m; skywalker_x8 하강률 한계 내 10 s 내외 도달)
  v1::EntitySpec tgt;
  tgt.set_id("tgt-001");
  tgt.set_kind(v1::ENTITY_KIND_GROUND_TARGET);
  tgt.set_side(v1::SIDE_RED);
  tgt.set_dynamics(v1::DYNAMICS_KIND_STATIC);
  tgt.mutable_initial()->mutable_position()->set_lat_deg(37.0 + 250.0 / 110996.0);
  tgt.mutable_initial()->mutable_position()->set_lon_deg(127.0);
  tgt.mutable_initial()->mutable_position()->set_alt_m(0.0);
  sc.entities.push_back(tgt);

  InMemoryBus bus;
  Recorder rec(bus);
  std::vector<v1::SystemStatus> fpv_sys;
  std::vector<v1::MissionPlan> fpv_plans;
  std::vector<v1::StrikeActivity> strikes;
  std::vector<v1::TruthEvent> events;
  auto sub_sys = bus.subscribe(keys::onboard("wpn-uav-001-01", "SystemStatus"),
                               [&](const Sample& s) { fpv_sys.push_back(decode<v1::SystemStatus>(s)); });
  auto sub_mp = bus.subscribe(keys::onboard("wpn-uav-001-01", "MissionPlan"),
                              [&](const Sample& s) { fpv_plans.push_back(decode<v1::MissionPlan>(s)); });
  auto sub_st = bus.subscribe(keys::onboard("uav-001", "StrikeActivity"),
                              [&](const Sample& s) { strikes.push_back(decode<v1::StrikeActivity>(s)); });
  auto sub_ev = bus.subscribe("truth/event/*",
                              [&](const Sample& s) { events.push_back(decode<v1::TruthEvent>(s)); });

  core::Wp2DynamicsOptions opt;
  opt.terrain = std::make_shared<dyn::FlatTerrain>(0.0);
  core::SimCore sim(bus, core::wp2_provider(opt), quiet());
  CHECK(sim.load(sc));
  const auto fpv_idx = sim.entities().find("wpn-uav-001-01");
  CHECK(fpv_idx.has_value() && sim.entities().stowed(*fpv_idx) && !sim.entities().alive(*fpv_idx));

  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  const auto t0 = Clock::now();
  // 발사 전 5프레임: TruthFrame·NavigationBatch·SystemStatus에 stowed FPV가 나타나지 않아야 한다
  for (int f = 0; f < 5; ++f) sim.poll(t0);
  auto has_entity_in_truth = [](const v1::TruthFrame& tf, const std::string& id) {
    for (const auto& e : tf.entities())
      if (e.id() == id) return true;
    return false;
  };
  for (const auto& tf : rec.truths) CHECK(!has_entity_in_truth(tf, "wpn-uav-001-01"));
  for (const auto& n : rec.navs) CHECK(n.header().source() != "wpn-uav-001-01");
  CHECK(fpv_sys.empty() && fpv_plans.empty());

  // StrikeCommand로 독립 FPV 발사
  v1::StrikeCommand scmd;
  scmd.set_payload_id("bay1");
  scmd.set_target_id("tgt-001");
  put(bus, keys::onboard("uav-001", "StrikeCommand"), scmd);
  sim.poll(t0);

  // 발사 직후: stowed 해제·생존·MissionPlan 1회 발행·Truth/Nav/SystemStatus 출현
  CHECK(!sim.entities().stowed(*fpv_idx) && sim.entities().alive(*fpv_idx));
  CHECK(fpv_plans.size() == 1);
  if (fpv_plans.size() == 1) {
    CHECK(fpv_plans[0].tasks_size() == 1 && fpv_plans[0].tasks(0).has_strike());
    CHECK(fpv_plans[0].tasks(0).strike().target_id() == "tgt-001");
    CHECK(fpv_plans[0].tasks(0).strike().weapon_type() == "fpv");
    CHECK(fpv_plans[0].tasks(0).assignees_size() == 1 && fpv_plans[0].tasks(0).assignees(0) == "wpn-uav-001-01");
  }
  CHECK(has_entity_in_truth(rec.truths.back(), "wpn-uav-001-01"));
  bool saw_fpv_nav = false;
  for (const auto& n : rec.navs)
    if (n.header().source() == "wpn-uav-001-01") saw_fpv_nav = true;
  CHECK(saw_fpv_nav);
  CHECK(fpv_sys.size() == 1 && fpv_sys[0].health() == v1::HEALTH_NOMINAL);

  // FPV를 북쪽 25 m/s + 하강으로 조종해 표적(tgt-001)에 돌입·폭파시킨다 (arm_time_s 0.2 s 이후)
  for (int f = 0; f < 600 && sim.entities().alive(*fpv_idx); ++f) {
    v1::ControlOutput co;
    auto* kc = co.mutable_kinematic();
    kc->set_speed_mps(25.0);
    kc->set_bank_rad(0.0);
    v1::KinematicState fk;
    sim.entities().kinematics(*fpv_idx, fk);
    const double dx_m = std::max(1.0, (tgt.initial().position().lat_deg() - fk.position().lat_deg()) * 110996.0);
    const double dh_m = std::max(0.0, fk.position().alt_m());
    const double t_rem = std::max(0.2, dx_m / 25.0);
    kc->set_climb_rate_mps(-std::clamp(dh_m / t_rem, 0.5, 5.0));
    put_control(bus, "wpn-uav-001-01", co);
    sim.poll(t0);
  }
  const auto tgt_idx = sim.entities().find("tgt-001");
  CHECK(tgt_idx.has_value());
  CHECK(!sim.entities().alive(*fpv_idx));
  CHECK(!sim.entities().alive(*tgt_idx));
  bool saw_impact = false, saw_tgt_kill = false, saw_strike_impact = false;
  for (const auto& ev : events) {
    if (ev.has_impact() && ev.impact().weapon_entity() == "wpn-uav-001-01") saw_impact = true;
    if (ev.has_kill() && ev.kill().entity_id() == "tgt-001" && ev.kill().cause() == "impact") saw_tgt_kill = true;
  }
  for (const auto& sa : strikes)
    if (sa.weapon_entity() == "wpn-uav-001-01" && sa.state() == v1::STRIKE_STATE_IMPACT) saw_strike_impact = true;
  CHECK(saw_impact && saw_tgt_kill && saw_strike_impact);

  // Reset 시 stowed=true, alive=false 복원 및 TruthFrame 제외 확인
  sim.submit(simple([](auto& c) { c.mutable_reset(); }));
  sim.poll(t0);
  CHECK(sim.entities().stowed(*fpv_idx) && !sim.entities().alive(*fpv_idx));
  CHECK(!has_entity_in_truth(rec.truths.back(), "wpn-uav-001-01"));
}

// TC-CORE-054 (IMP-CORE-037): 6-DoF 대규모 엔티티(N=64) 병렬 적분이 반복 실행에서 비트 단위 동일 TruthFrame을 내고
// ENGINE 고장·지면 충돌을 엔티티 인덱스 순서대로 결정론적 처리한다 (DEC-005, REQ-PRF-002).
void test_parallel_dof6_determinism() {
  auto make_64 = []() {
    core::Scenario sc;
    sc.name = "parallel-dof6-64";
    sc.mode = v1::RUN_MODE_FREERUN;
    sc.frame_hz = 50;
    sc.seed = 20261217;
    for (int i = 0; i < 64; ++i) {
      v1::EntitySpec e;
      char buf[32];
      std::snprintf(buf, sizeof(buf), "uav-%03d", i + 1);
      e.set_id(buf);
      e.set_kind(v1::ENTITY_KIND_UAV);
      e.set_side(v1::SIDE_BLUE);
      e.set_dynamics(v1::DYNAMICS_KIND_DOF6);
      e.set_airframe("aerosonde");
      auto* p = e.mutable_initial()->mutable_position();
      p->set_lat_deg(37.50 + 0.001 * (i / 8));
      p->set_lon_deg(128.45 + 0.001 * (i % 8));
      p->set_alt_m(1000.0);
      auto* v = e.mutable_initial()->mutable_velocity_ned_mps();
      v->set_x(25.0);
      v->set_y(0.0);
      v->set_z(0.0);
      sc.entities.push_back(std::move(e));
    }
    return sc;
  };
  auto run_once = [&]() {
    InMemoryBus bus;
    Recorder rec(bus);
    core::SimCore sim(bus, core::wp2_provider(), quiet());
    CHECK(sim.load(make_64()));
    sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
    run_frames(sim, 25);
    // 중간에 엔진 고장 주입 후 25프레임 더 진행
    v1::SimCommand fc;
    fc.set_issuer("test");
    auto* f = fc.mutable_fault();
    f->set_entity_id("uav-007");
    f->set_fault(v1::FAULT_KIND_ENGINE);
    f->set_duration_s(5.0);
    sim.submit(fc);
    run_frames(sim, 25);
    CHECK(sim.frame() == 50);
    CHECK(!rec.truth_bytes.empty());
    return rec.truth_bytes.back();
  };
  const std::string run_a = run_once();
  const std::string run_b = run_once();
  CHECK(run_a == run_b && !run_a.empty());
}

// TC-CORE-055 (IMP-CORE-038, O-31): paced lockstep(rate=1.0, 50 Hz)에서 프레임 0 준비 신호가 300 ms 늦게 도착해도
// 준비 장벽 통과 시점 기준으로 anchor를 재설정해 초기 허위 overrun=0을 유지하고,
// 이후 정상 실행 중 실제 지연(60 ms)에서는 overrun=1이 정상 계수됨을 검증한다.
void test_lockstep_ready_anchor_no_spurious_overrun() {
  InMemoryBus bus;
  Recorder rec(bus);
  core::SimCore sim(bus, core::mock::provider(), quiet());
  core::Scenario sc = one_uav();
  sc.mode = v1::RUN_MODE_LOCKSTEP;
  sc.rate = 1.0;
  sc.frame_hz = 50;
  sc.participants = {"agent-0"};
  CHECK(sim.load(sc));

  auto send_done = [&](std::uint64_t f) {
    v1::FrameDone d;
    d.set_participant("agent-0");
    d.set_frame(f);
    put(bus, keys::clock_done("agent-0"), d);
  };

  const auto t0 = Clock::now();
  sim.submit(start_cmd(v1::RUN_MODE_LOCKSTEP, 1.0, 50));
  CHECK(!sim.poll(t0));
  CHECK(sim.state() == v1::SIM_RUN_STATE_RUNNING && sim.frame() == 0);

  // 300 ms 뒤에 참여자 준비 신호 도착 → ready 장벽 통과 시 anchor(t1) 재설정, frame 0 발행
  const auto t1 = t0 + std::chrono::milliseconds(300);
  ready(bus, "agent-0");
  CHECK(!sim.poll(t1));
  CHECK(rec.ticks.size() == 1 && rec.ticks[0].frame() == 0);
  CHECK(sim.frame_overruns() == 0);

  // 프레임 0 완료 신호 후 정상 주기(+20 ms) 진행 → overrun 0 유지
  send_done(0);
  const auto t2 = t1 + std::chrono::milliseconds(20);
  CHECK(sim.poll(t2));
  CHECK(sim.frame() == 1 && sim.frame_overruns() == 0);

  // 프레임 1도 정상 주기(+20 ms) 진행 → overrun 0 유지
  send_done(1);
  const auto t3 = t2 + std::chrono::milliseconds(20);
  CHECK(sim.poll(t3));
  CHECK(sim.frame() == 2 && sim.frame_overruns() == 0);

  // 정상 실행 중 실제 지연(+60 ms, 기한 +20 ms 대비 +40 ms > dt 20 ms) → overrun 1 정상 계수
  send_done(2);
  const auto t4 = t3 + std::chrono::milliseconds(60);
  CHECK(sim.poll(t4));
  CHECK(sim.frame() == 3 && sim.frame_overruns() == 1);
}

// TC-CORE-056: energy_frac 실소모 모델(IMP-CORE-039) — 기본 0.0 무변화(1.0 유지), >0 시 소모·고갈 시 추력 차단
void test_fuel_burn_model() {
  auto make_sc = [] {
    core::Scenario sc;
    sc.name = "fuel-burn";
    sc.mode = v1::RUN_MODE_FREERUN;
    sc.rate = 0.0;
    sc.frame_hz = 50;
    sc.seed = 42;
    v1::EntitySpec e;
    e.set_id("uav-001");
    e.set_kind(v1::ENTITY_KIND_UAV);
    e.set_side(v1::SIDE_BLUE);
    e.set_dynamics(v1::DYNAMICS_KIND_DOF3);
    e.set_airframe("skywalker_x8");
    e.mutable_initial()->mutable_position()->set_lat_deg(37.5);
    e.mutable_initial()->mutable_position()->set_lon_deg(127.0);
    e.mutable_initial()->mutable_position()->set_alt_m(500.0);
    e.mutable_initial()->mutable_velocity_ned_mps()->set_x(25.0);
    e.mutable_initial()->mutable_attitude()->set_w(1.0);
    sc.entities.push_back(e);
    return sc;
  };

  // (1) 기본값 fuel_burn_rate_per_s == 0.0 -> energy_frac == 1.0 고정, 속도 유지
  {
    InMemoryBus bus;
    double last_energy_ss = -1.0;
    double last_energy_tf = -1.0;
    auto s1 = bus.subscribe("onboard/uav-001/SystemStatus", [&](const Sample& s) {
      last_energy_ss = decode<v1::SystemStatus>(s).energy_frac();
    });
    auto s2 = bus.subscribe(std::string(keys::kTruthState), [&](const Sample& s) {
      const auto tf = decode<v1::TruthFrame>(s);
      if (tf.entities_size() > 0) last_energy_tf = tf.entities(0).energy_frac();
    });
    core::SimCore sim(bus, core::wp2_provider(), quiet());
    CHECK(sim.load(make_sc()));
    sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
    const auto now = Clock::now();
    for (int i = 0; i < 60; ++i) sim.poll(now);
    CHECK(std::abs(last_energy_ss - 1.0) < 1e-12);
    CHECK(std::abs(last_energy_tf - 1.0) < 1e-12);
  }

  // (2) fuel_burn_rate_per_s > 0 -> 결정론적 감소, 0.0 도달 시 engine_out(최소 속도 12 m/s 감속) 및 SystemStatus 반영
  {
    InMemoryBus bus;
    double last_energy_ss = 1.0;
    double last_energy_tf = 1.0;
    double last_speed = 25.0;
    auto s1 = bus.subscribe("onboard/uav-001/SystemStatus", [&](const Sample& s) {
      last_energy_ss = decode<v1::SystemStatus>(s).energy_frac();
    });
    auto s2 = bus.subscribe(std::string(keys::kTruthState), [&](const Sample& s) {
      const auto tf = decode<v1::TruthFrame>(s);
      if (tf.entities_size() > 0) {
        last_energy_tf = tf.entities(0).energy_frac();
        const auto& v = tf.entities(0).kinematics().velocity_ned_mps();
        last_speed = std::sqrt(v.x() * v.x() + v.y() * v.y() + v.z() * v.z());
      }
    });
    core::CoreConfig cfg = quiet();
    cfg.fuel_burn_rate_per_s = 1.0;  // 약 1.1 s 안에 고갈
    core::SimCore sim(bus, core::wp2_provider(), cfg);
    CHECK(sim.load(make_sc()));
    sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
    const auto now = Clock::now();
    for (int i = 0; i < 25; ++i) sim.poll(now);  // 0.5 s: 부분 소모
    CHECK(last_energy_tf > 0.0 && last_energy_tf < 1.0);
    for (int i = 0; i < 200; ++i) sim.poll(now);  // 총 4.5 s: 고갈 후 활공/감속
    CHECK(last_energy_tf == 0.0);
    CHECK(last_energy_ss == 0.0);
    CHECK(last_speed < 16.0);  // engine_out 적용으로 초기 25 m/s에서 min_speed(12 m/s) 쪽으로 감속
  }
}

// TC-CORE-057: nav_noise 옵션 가우시안 잡음(IMP-CORE-040) — truth/state 무오염, NavigationReport만 주입, 동일 시드 100% 재현
void test_gaussian_nav_noise() {
  auto run_once = [](double pos_s, double vel_s) {
    InMemoryBus bus;
    std::vector<std::string> truth_bytes, nav_bytes;
    std::vector<v1::TruthFrame> truths;
    std::vector<v1::NavigationBatch> navs;
    auto s1 = bus.subscribe(std::string(keys::kTruthState), [&](const Sample& s) {
      truth_bytes.emplace_back(s.payload.begin(), s.payload.end());
      truths.push_back(decode<v1::TruthFrame>(s));
    });
    auto s2 = bus.subscribe(std::string(keys::kNavigationBatch), [&](const Sample& s) {
      nav_bytes.emplace_back(s.payload.begin(), s.payload.end());
      navs.push_back(decode<v1::NavigationBatch>(s));
    });
    auto sc = core::builtin_scenario(2);
    sc.mode = v1::RUN_MODE_FREERUN;
    sc.rate = 0.0;
    sc.frame_hz = 50;
    sc.seed = 20261230;
    core::CoreConfig cfg = quiet();
    cfg.nav_noise_pos_m = pos_s;
    cfg.nav_noise_vel_mps = vel_s;
    core::SimCore sim(bus, core::wp2_provider(), cfg);
    CHECK(sim.load(sc));
    sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50, sc.seed));
    const auto now = Clock::now();
    for (int i = 0; i < 30; ++i) sim.poll(now);
    return std::tuple{truth_bytes, nav_bytes, truths, navs};
  };

  const auto [t0, n0, tf0, nb0] = run_once(0.0, 0.0);
  const auto [t1, n1, tf1, nb1] = run_once(2.5, 0.4);
  const auto [t2, n2, tf2, nb2] = run_once(2.5, 0.4);

  // truth/state는 잡음 유무와 무관하게 바이트 단위 완전 동일(무오염)
  CHECK(!t0.empty() && t0 == t1 && t1 == t2);
  // NavigationBatch는 잡음 켬 시 참값과 달라지되, 동일 시드 2회 실행은 바이트 단위 100% 일치
  CHECK(n0 != n1);
  CHECK(n1 == n2);
  double max_dalt = 0.0, max_dvx = 0.0;
  for (std::size_t k = 0; k < nb1.size() && k < tf1.size(); ++k) {
    if (nb1[k].reports_size() > 0 && tf1[k].entities_size() > 0) {
      max_dalt = std::max(max_dalt, std::abs(nb1[k].reports(0).kinematics().position().alt_m() -
                                             tf1[k].entities(0).kinematics().position().alt_m()));
      max_dvx = std::max(max_dvx, std::abs(nb1[k].reports(0).kinematics().velocity_ned_mps().x() -
                                           tf1[k].entities(0).kinematics().velocity_ned_mps().x()));
    }
  }
  CHECK(max_dalt > 0.1 && max_dvx > 0.05);
}

// TC-SITL-001: EXTERNAL 외부 물리 수용(IMP-CORE-041, DEC-145) — ExternalState→truth/nav 합류, 200 ms stale DEGRADED, FAULT_KILL 비활성화
void test_external_dynamics_and_stale() {
  InMemoryBus bus;
  v1::EntityState last_truth_ext;
  v1::NavigationReport last_nav_ext;
  bool got_nav = false;
  v1::Health last_health = v1::HEALTH_UNSPECIFIED;
  double last_ss_energy = -1.0;

  auto s1 = bus.subscribe(std::string(keys::kTruthState), [&](const Sample& s) {
    const auto tf = decode<v1::TruthFrame>(s);
    for (const auto& e : tf.entities()) {
      if (e.id() == "sitl-001") last_truth_ext = e;
    }
  });
  auto s2 = bus.subscribe(std::string(keys::kNavigationBatch), [&](const Sample& s) {
    const auto nb = decode<v1::NavigationBatch>(s);
    for (const auto& r : nb.reports()) {
      if (r.header().source() == "sitl-001") {
        last_nav_ext = r;
        got_nav = true;
      }
    }
  });
  auto s3 = bus.subscribe("onboard/sitl-001/SystemStatus", [&](const Sample& s) {
    const auto ss = decode<v1::SystemStatus>(s);
    last_health = ss.health();
    last_ss_energy = ss.energy_frac();
  });

  core::Scenario sc;
  sc.name = "sitl-external";
  sc.mode = v1::RUN_MODE_FREERUN;
  sc.rate = 0.0;
  sc.frame_hz = 50;
  sc.seed = 7;
  {
    v1::EntitySpec e;
    e.set_id("sitl-001");
    e.set_kind(v1::ENTITY_KIND_UAV);
    e.set_side(v1::SIDE_BLUE);
    e.set_dynamics(v1::DYNAMICS_KIND_EXTERNAL);
    e.mutable_initial()->mutable_position()->set_lat_deg(37.5);
    e.mutable_initial()->mutable_position()->set_lon_deg(127.0);
    e.mutable_initial()->mutable_position()->set_alt_m(100.0);
    e.mutable_initial()->mutable_attitude()->set_w(1.0);
    sc.entities.push_back(e);
  }

  core::SimCore sim(bus, core::wp2_provider(), quiet());
  CHECK(sim.load(sc));
  sim.submit(start_cmd(v1::RUN_MODE_FREERUN, 0.0, 50));
  const auto now = Clock::now();
  sim.poll(now);  // frame 0 발행 (sim_time=0 -> NOMINAL)
  CHECK(last_health == v1::HEALTH_NOMINAL);

  // 1) ExternalState 발행 -> truth/state & NavigationBatch 반영, NOMINAL 유지
  v1::ExternalState es;
  es.mutable_header()->set_source("sitl-001");
  es.mutable_kinematics()->mutable_position()->set_lat_deg(37.501);
  es.mutable_kinematics()->mutable_position()->set_lon_deg(127.002);
  es.mutable_kinematics()->mutable_position()->set_alt_m(222.5);
  es.mutable_kinematics()->mutable_velocity_ned_mps()->set_x(18.0);
  es.mutable_kinematics()->mutable_attitude()->set_w(1.0);
  es.set_energy_frac(0.77);
  es.set_armed(true);
  put(bus, keys::external_state("sitl-001"), es);
  sim.poll(now);  // frame 1 (20 ms)
  CHECK(std::abs(last_truth_ext.kinematics().position().alt_m() - 222.5) < 1e-6);
  CHECK(std::abs(last_truth_ext.energy_frac() - 0.77) < 1e-6);
  CHECK(got_nav && std::abs(last_nav_ext.kinematics().position().alt_m() - 222.5) < 1e-6);
  CHECK(last_health == v1::HEALTH_NOMINAL);

  // 2) 200 ms(10프레임) 이상 ExternalState 미수신 -> HEALTH_DEGRADED 전환
  for (int i = 0; i < 12; ++i) sim.poll(now);
  CHECK(last_health == v1::HEALTH_DEGRADED);
  CHECK(std::abs(last_ss_energy - 0.77) < 1e-6);

  // 3) ExternalState 재수신 -> HEALTH_NOMINAL 복구
  es.mutable_kinematics()->mutable_position()->set_alt_m(230.0);
  put(bus, keys::external_state("sitl-001"), es);
  sim.poll(now);
  CHECK(last_health == v1::HEALTH_NOMINAL);
  CHECK(std::abs(last_truth_ext.kinematics().position().alt_m() - 230.0) < 1e-6);

  // 4) FAULT_KIND_KILL 주입 -> alive=false 및 SystemStatus FAILED 즉시 반영
  v1::SimCommand kill_cmd;
  kill_cmd.set_issuer("qa");
  kill_cmd.mutable_fault()->set_entity_id("sitl-001");
  kill_cmd.mutable_fault()->set_fault(v1::FAULT_KIND_KILL);
  sim.submit(kill_cmd);
  sim.poll(now);
  CHECK(!last_truth_ext.alive());
  CHECK(last_health == v1::HEALTH_FAILED);
}

int main(int argc, char** argv) {
  if (argc > 1 && std::strcmp(argv[1], "TC-CORE-049") == 0) {
    test_wez_and_strike_tti();
    if (g_failures == 0) std::puts("TC-CORE-049: ok");
    return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
  }
  if (argc > 1 && std::strcmp(argv[1], "TC-CORE-050") == 0) {
    test_dof6_scenario_run();
    if (g_failures == 0) std::puts("TC-CORE-050: ok");
    return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
  }
  if (argc > 1 && std::strcmp(argv[1], "TC-CORE-051") == 0) {
    test_acceleration_ned();
    if (g_failures == 0) std::puts("TC-CORE-051: ok");
    return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
  }
  if (argc > 1 && std::strcmp(argv[1], "TC-CORE-052") == 0) {
    test_system_status_dispersion();
    if (g_failures == 0) std::puts("TC-CORE-052: ok");
    return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
  }
  if (argc > 1 && std::strcmp(argv[1], "TC-CORE-053") == 0) {
    test_deployed_fpv_reserved_slot();
    if (g_failures == 0) std::puts("TC-CORE-053: ok");
    return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
  }
  if (argc > 1 && std::strcmp(argv[1], "TC-CORE-055") == 0) {
    test_lockstep_ready_anchor_no_spurious_overrun();
    if (g_failures == 0) std::puts("TC-CORE-055: ok");
    return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
  }
  if (argc > 1 && std::strcmp(argv[1], "TC-CORE-056") == 0) {
    test_fuel_burn_model();
    if (g_failures == 0) std::puts("TC-CORE-056: ok");
    return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
  }
  if (argc > 1 && std::strcmp(argv[1], "TC-CORE-057") == 0) {
    test_gaussian_nav_noise();
    if (g_failures == 0) std::puts("TC-CORE-057: ok");
    return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
  }
  if (argc > 1 && std::strcmp(argv[1], "TC-SITL-001") == 0) {
    test_external_dynamics_and_stale();
    if (g_failures == 0) std::puts("TC-SITL-001: ok");
    return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
  }
  test_freerun_progress();
  test_realtime_pacing();
  test_lockstep_barrier();
  test_lockstep_determinism();
  test_pause_step_rate();
  test_truth_and_nav();
  test_control_input();
  test_scenario_status_reset();
  test_run_loop();
  test_proto_scenario();
  test_wp2_lockstep_determinism();
  test_ground_kill();
  test_scripted_path();
  test_faults();
  test_wp2_provider();
  test_params_load();
  test_params_runtime();
  test_params_not_runtime();
  test_params_lockstep();
  test_params_periodic();
  test_scenario_publish();
  test_lockstep_ready();
  test_scenario_late_joiner();
  test_cli_override();
  test_load_validation();
  test_unsupported_dof();
  test_rate_validation();
  test_waiting_log();
  test_short_wait_no_log();
  test_waiting_participants();
  test_payload_strike();
  test_payload_jam_determinism();
  test_dem_ground_kill();
  test_dem_line_of_sight();
  test_jam_zone_republish();
  test_load_validation_ids_jammers();
  test_dem_below_start();
  test_system_status();
  test_nav_batch();
  test_control_batch();
  test_epoch_utc();
  test_scenario_query();
  test_duration_stop();
  test_wez_and_strike_tti();
  test_dof6_scenario_run();
  test_acceleration_ned();
  test_system_status_dispersion();
  test_deployed_fpv_reserved_slot();
  test_parallel_dof6_determinism();
  test_lockstep_ready_anchor_no_spurious_overrun();
  test_fuel_burn_model();
  test_gaussian_nav_noise();
  test_external_dynamics_and_stale();
  if (g_failures == 0) std::puts("swarm_core_tests: ok");
  return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
}
