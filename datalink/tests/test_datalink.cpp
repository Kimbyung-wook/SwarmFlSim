// TC-LNK-001~040: 데이터링크 시험. InMemoryBus에 Datalink를 붙이고 tick·truth·tx를 직접 발행한다.
// 인자로 TC ID를 받아 해당 시험만 실행한다
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <limits>
#include <map>
#include <memory>
#include <span>
#include <string>
#include <string_view>
#include <tuple>
#include <mutex>
#include <optional>
#include <thread>
#include <vector>

#include "swarm/api/bus.hpp"
#include "swarm/api/keys.hpp"
#include "swarm/dyn/terrain.hpp"
#include "swarm/lnk/channel.hpp"
#include "swarm/lnk/emulator.hpp"
#include "swarm/lnk/profile.hpp"
#include "swarm/v1/c2.pb.h"

using namespace swarm;
using namespace swarm::lnk;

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

template <class M>
void put(Bus& bus, const std::string& key, const M& m) {
  const std::string b = m.SerializeAsString();
  bus.put(key, std::span(reinterpret_cast<const std::uint8_t*>(b.data()), b.size()),
          protobuf_encoding(M::descriptor()->full_name()));
}

template <class M>
M parse(const Sample& s) {
  M m;
  check(m.ParseFromArray(s.payload.data(), static_cast<int>(s.payload.size())), "payload parses");
  return m;
}

constexpr double kLat0 = 37.0, kLon0 = 127.5;
constexpr double kMPerDegLat = 110996.0;  // 위도 37° 부근

// 손실·지터 없는 시험 프로파일. 거리 판정은 uav_default와 같다
LinkProfile clean_profile() {
  LinkProfile p = *find_builtin_profile("uav_default");
  p.ge = {0.0, 1.0, 0.0, 0.0};
  p.jitter_ms = 0.0;
  p.latency_ms = 0.0;
  p.bandwidth_bps = 0.0;
  return p;
}

struct Ent {
  std::string id;
  v1::EntityKind kind = v1::ENTITY_KIND_UAV;
  v1::Side side = v1::SIDE_BLUE;
  double north_m = 0.0;
  double alt_m = 1000.0;
  std::string profile = "clean";
  bool alive = true;
  std::string controlling_gcs;
};

struct Rig {
  InMemoryBus bus;
  std::vector<v1::LinkOutcome> outcomes;
  std::vector<std::pair<std::string, v1::LinkEnvelope>> rx;
  std::vector<v1::LinkState> states;
  std::vector<v1::FrameDone> dones;
  std::vector<std::unique_ptr<Subscription>> subs;
  std::vector<Ent> ents;
  std::unique_ptr<Datalink> dl;
  std::uint64_t frame = 0;
  std::uint32_t dt_us = 20000;
  std::map<std::string, std::uint32_t> seq;

  explicit Rig(std::vector<Ent> e, DatalinkConfig cfg = {}, const dyn::Terrain* terrain = nullptr, std::uint64_t seed = 7,
               bool via_cmd = false, const std::vector<v1::LinkProfile>& link_profiles = {})
      : ents(std::move(e)) {
    subs.push_back(bus.subscribe("link/outcome/**", [this](const Sample& s) {
      outcomes.push_back(parse<v1::LinkOutcome>(s));
    }));
    subs.push_back(bus.subscribe("swarm/*/rx/**", [this](const Sample& s) {
      rx.emplace_back(s.key, parse<v1::LinkEnvelope>(s));
    }));
    subs.push_back(bus.subscribe("link/state/**", [this](const Sample& s) {
      auto st = parse<v1::LinkState>(s);
      check(s.key == keys::link_state(st.a(), st.b()), "link/state key sorted a<b");
      states.push_back(std::move(st));
    }));
    subs.push_back(bus.subscribe("sim/clock/done/*", [this](const Sample& s) {
      dones.push_back(parse<v1::FrameDone>(s));
    }));
    if (!cfg.profiles.count("clean")) cfg.profiles["clean"] = clean_profile();
    if (cfg.state_period_s == 1.0) cfg.state_period_s = 0.0;
    if (cfg.heartbeat_hz == 1.0) cfg.heartbeat_hz = 0.0;  // Heartbeat 시험만 주기를 지정한다
    dl = std::make_unique<Datalink>(bus, terrain, cfg);

    v1::Scenario sc;
    sc.set_name("test");
    sc.mutable_run()->set_seed(seed);
    for (const auto& lp : link_profiles) *sc.add_link_profiles() = lp;
    for (const auto& x : ents) {
      auto* s = sc.add_entities();
      s->set_id(x.id);
      s->set_kind(x.kind);
      s->set_side(x.side);
      s->set_link_profile(x.profile);
      s->set_controlling_gcs(x.controlling_gcs);
      auto* p = s->mutable_initial()->mutable_position();
      p->set_lat_deg(kLat0 + x.north_m / kMPerDegLat);
      p->set_lon_deg(kLon0);
      p->set_alt_m(x.alt_m);
    }
    if (via_cmd) {
      v1::SimCommand cmd;
      *cmd.mutable_load()->mutable_scenario() = sc;
      put(bus, std::string(keys::kSimCtrlCmd), cmd);
    } else {
      dl->load(sc);
    }
  }

  Ent& ent(const std::string& id) {
    for (auto& e : ents)
      if (e.id == id) return e;
    throw std::runtime_error("no entity " + id);
  }

  void truth() {
    v1::TruthFrame tf;
    tf.mutable_header()->set_frame(frame);
    tf.mutable_header()->set_sim_time_us(frame * dt_us);
    for (const auto& x : ents) {
      auto* e = tf.add_entities();
      e->set_id(x.id);
      e->set_kind(x.kind);
      e->set_side(x.side);
      e->set_alive(x.alive);
      auto* p = e->mutable_kinematics()->mutable_position();
      p->set_lat_deg(kLat0 + x.north_m / kMPerDegLat);
      p->set_lon_deg(kLon0);
      p->set_alt_m(x.alt_m);
    }
    put(bus, std::string(keys::kTruthState), tf);
  }

  void tx(const std::string& src, std::vector<std::string> dst, std::size_t payload = 32,
          keys::Iface iface = keys::Iface::P2P, const std::string& msg = "PeerStatus",
          std::optional<std::uint64_t> sim_time_us = std::nullopt, std::uint32_t priority = 0) {
    v1::LinkEnvelope env;
    auto* h = env.mutable_header();
    h->set_source(src);
    h->set_frame(frame);
    // 시각을 주면 기체 런타임처럼 찍는다. 안 주면 시각을 비운 지상 발행자다 (DEC-077)
    if (sim_time_us)
      h->set_sim_time_us(*sim_time_us);
    else
      env.set_publisher("rig-ground");
    const std::string key = keys::tx(src, iface, msg);
    h->set_seq(seq[key]++);
    for (auto& d : dst) env.add_dst(d);
    env.set_iface(static_cast<v1::L1Interface>(static_cast<int>(iface) + 1));
    env.set_msg_type("swarm.v1." + msg);
    env.set_payload(std::string(payload, 'x'));
    env.set_priority(priority);
    put(bus, key, env);
  }

  // Core 순서와 같게 truth를 먼저, tick을 나중에 보낸다
  void tick(v1::RunMode mode = v1::RUN_MODE_LOCKSTEP) {
    truth();
    v1::ClockTick t;
    t.set_frame(frame);
    t.set_sim_time_us(frame * dt_us);
    t.set_dt_us(dt_us);
    t.set_mode(mode);
    put(bus, std::string(keys::kClockTick), t);
    ++frame;
  }

  void cmd(const v1::SimCommand& c) { put(bus, std::string(keys::kSimCtrlCmd), c); }

  void fault(const std::string& id, v1::FaultKind k, double duration_s = 0.0, bool clear = false) {
    v1::SimCommand c;
    auto* f = c.mutable_fault();
    f->set_entity_id(id);
    f->set_fault(k);
    f->set_duration_s(duration_s);
    f->set_clear(clear);
    cmd(c);
  }

  void jam(const std::string& owner, double north_m, double radius_m, bool active) {
    v1::TruthEvent ev;
    auto* j = ev.mutable_jam_zone();
    j->set_owner(owner);
    j->set_active(active);
    j->mutable_zone()->mutable_center()->set_lat_deg(kLat0 + north_m / kMPerDegLat);
    j->mutable_zone()->mutable_center()->set_lon_deg(kLon0);
    j->mutable_zone()->set_radius_m(radius_m);
    put(bus, keys::truth_event("jam_zone"), ev);
  }

  // DEC-030: area 재밍 영역(다각형). 꼭짓점은 (북쪽 m, 동쪽 m)
  void jam_area(const std::string& owner, const std::vector<std::pair<double, double>>& ne, double min_alt_m,
                double max_alt_m) {
    v1::TruthEvent ev;
    auto* j = ev.mutable_jam_zone();
    j->set_owner(owner);
    j->set_active(true);
    auto* a = j->mutable_area();
    for (const auto& [n, e] : ne) {
      auto* v = a->mutable_polygon()->add_vertices();
      v->set_lat_deg(kLat0 + n / kMPerDegLat);
      v->set_lon_deg(kLon0 + e / (kMPerDegLat * std::cos(kLat0 * 3.14159265358979 / 180.0)));
    }
    a->set_min_alt_m(min_alt_m);
    a->set_max_alt_m(max_alt_m);
    put(bus, keys::truth_event("jam_zone"), ev);
  }

  // 한 쌍(src→dst) 메시지를 보내고 다음 tick 뒤의 결과
  v1::DropReason send_one(const std::string& src, const std::string& dst) {
    outcomes.clear();
    tx(src, {dst});
    tick();
    for (const auto& o : outcomes)
      if (o.src() == src && o.dst() == dst) return o.reason();
    return static_cast<v1::DropReason>(-1);
  }

  std::size_t count(v1::DropReason r) const {
    return static_cast<std::size_t>(
        std::count_if(outcomes.begin(), outcomes.end(), [r](const v1::LinkOutcome& o) { return o.reason() == r; }));
  }
};

// ---- TC-LNK-001: 자유공간 경로손실·SNR·최대 거리 ----
void tc001() {
  check_near(fspl_db(1000.0, 2400.0), 100.05, 0.02, "FSPL 1 km 2.4 GHz");
  check_near(fspl_db(2000.0, 2400.0) - fspl_db(1000.0, 2400.0), 6.0206, 1e-3, "FSPL +6 dB per doubling");
  const LinkProfile& u = *find_builtin_profile("uav_default");
  // SNR = 30 + 3 + 3 − FSPL + 100
  check_near(snr_db(u, u, 1000.0), 136.0 - 100.05, 0.02, "SNR at 1 km");
  // SNR 10 dB 경계: FSPL 126 dB → d = 10^((126 − 20log10(4πf/c))/20)
  const double d_max = std::pow(10.0, (126.0 - 20.0 * std::log10(4.0 * 3.14159265358979 * 2.4e9 / 299792458.0)) / 20.0);
  check(in_range(u, u, d_max * 0.99), "in range just inside");
  check(!in_range(u, u, d_max * 1.01), "out of range just outside");
  LinkProfile capped = u;
  capped.max_range_m = 5000.0;
  check(!in_range(capped, u, 6000.0), "max_range_m cap");
  check(in_range(*find_builtin_profile("ideal"), u, 1e7), "ideal unlimited");
  check_near(slant_range_m({37.0, 127.0, 0.0}, {37.0, 127.0, 1000.0}), 1000.0, 1e-6, "slant vertical");

  // 버스: 10 km 전달, 30 km OUT_OF_RANGE
  Rig r({{"uav-001"}, {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 10000.0}, {"uav-003", v1::ENTITY_KIND_UAV,
                                                                                    v1::SIDE_BLUE, 30000.0}});
  r.tick();
  check(r.send_one("uav-001", "uav-002") == v1::DROP_REASON_NONE, "10 km delivered");
  check(r.send_one("uav-001", "uav-003") == v1::DROP_REASON_OUT_OF_RANGE, "30 km out of range");
  check(r.send_one("uav-003", "uav-001") == v1::DROP_REASON_OUT_OF_RANGE, "30 km reverse out of range");
}

// ---- TC-LNK-002: 가시선(지형 능선, 지구 곡률) ----
void tc002() {
  // 위도 37.0~37.2, 0.05° 격자. 37.1° 행만 2000 m 능선
  dyn::GridSpec g{kLat0, kLon0 - 0.05, 0.05, 0.05, 5, 3};
  std::vector<float> h(15, 0.0f);
  for (int c = 0; c < 3; ++c) h[2 * 3 + c] = 2000.0f;
  dyn::GridTerrain ridge(g, h);
  const double north_ridge = 0.1 * kMPerDegLat;

  check(line_of_sight(nullptr, {37, 127, 0}, {38, 127, 0}), "no terrain: LOS");
  check(!line_of_sight(&ridge, {37.02, kLon0, 500}, {37.18, kLon0, 500}), "ridge blocks at 500 m");
  check(line_of_sight(&ridge, {37.02, kLon0, 3000}, {37.18, kLon0, 3000}), "clear above ridge");

  Rig r({{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, north_ridge - 8000.0, 500.0},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, north_ridge + 8000.0, 500.0}},
        {}, &ridge);
  r.tick();
  check(r.send_one("uav-001", "uav-002") == v1::DROP_REASON_NO_LOS, "bus: ridge NO_LOS");
  check(!r.dl->pair_state("uav-001", "uav-002").los, "pair_state los false");
  r.ent("uav-001").alt_m = 3000.0;
  r.ent("uav-002").alt_m = 3000.0;
  r.tick();
  check(r.send_one("uav-001", "uav-002") == v1::DROP_REASON_NONE, "bus: above ridge delivered");

  // 평지 + 곡률: 30 km, 고도 10 m면 처짐 0.25·d²/(2kR) ≈ 13 m로 차단, 1000 m면 통과
  dyn::FlatTerrain flat(0.0);
  check(!line_of_sight(&flat, {37.0, kLon0, 10}, {37.0 + 30000.0 / kMPerDegLat, kLon0, 10}), "curvature blocks 10 m");
  check(line_of_sight(&flat, {37.0, kLon0, 1000}, {37.0 + 30000.0 / kMPerDegLat, kLon0, 1000}), "curvature ok 1000 m");
}

// ---- TC-LNK-003: 재밍 영역 100% 손실 (DEC-009, DEC-028 수신단) ----
void tc003() {
  Rig r({{"uav-001"}, {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 5000.0}, {"uav-003", v1::ENTITY_KIND_UAV,
                                                                                   v1::SIDE_BLUE, -5000.0}});
  r.tick();
  r.jam("jam-01", 5000.0, 2000.0, true);
  int jammed = 0;
  for (int i = 0; i < 100; ++i) jammed += r.send_one("uav-001", "uav-002") == v1::DROP_REASON_JAMMED;
  check(jammed == 100, "all messages to jammed receiver dropped JAMMED");
  check(r.send_one("uav-001", "uav-003") == v1::DROP_REASON_NONE, "link outside zone unaffected");
  check(r.dl->pair_state("uav-001", "uav-002").jammed, "pair_state jammed");
  r.jam("jam-01", 5000.0, 2000.0, false);
  check(r.send_one("uav-001", "uav-002") == v1::DROP_REASON_NONE, "zone deactivated: delivered");
}

// ---- TC-LNK-004: Gilbert-Elliott 버스트 통계 ----
void tc004() {
  const GilbertElliott p{0.05, 0.25, 0.0, 1.0};
  const double expect_loss = p.p_gb / (p.p_gb + p.p_bg);  // 1/6
  Rng rng(42);
  GilbertElliottChannel ch;
  const int n = 400000;
  int lost = 0, bursts = 0, run = 0;
  for (int i = 0; i < n; ++i) {
    if (ch.lost(p, rng)) {
      ++lost;
      ++run;
    } else if (run > 0) {
      ++bursts;
      run = 0;
    }
  }
  check_near(static_cast<double>(lost) / n, expect_loss, 0.005, "GE steady-state loss");
  check_near(static_cast<double>(lost) / bursts, 1.0 / p.p_bg, 0.1, "GE mean burst length 1/p_bg");

  // 버스: 같은 GE 프로파일로 5000개
  DatalinkConfig cfg;
  LinkProfile ge = clean_profile();
  ge.ge = p;
  cfg.profiles["ge"] = ge;
  Rig r({{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 0.0, 1000.0, "ge"},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0, 1000.0, "ge"}},
        cfg);
  r.tick();
  r.outcomes.clear();
  for (int k = 0; k < 500; ++k) {
    for (int i = 0; i < 10; ++i) r.tx("uav-001", {"uav-002"});
    r.tick();
  }
  const double loss = static_cast<double>(r.count(v1::DROP_REASON_BURST_LOSS)) / 5000.0;
  check(r.outcomes.size() == 5000, "bus: 5000 outcomes");
  check_near(loss, expect_loss, 0.04, "bus: GE loss rate");
}

// ---- TC-LNK-005: 지연·지터 분포와 tick 기준 전달 시점 ----
void tc005() {
  LinkProfile p;
  p.latency_ms = 30.0;
  p.jitter_ms = 5.0;
  Rng rng(1);
  const int n = 100000;
  double sum = 0.0, sq = 0.0;
  for (int i = 0; i < n; ++i) {
    const double d = static_cast<double>(sample_delay_us(p, rng));
    sum += d;
    sq += d * d;
  }
  const double mean = sum / n, sd = std::sqrt(sq / n - mean * mean);
  check_near(mean, 30000.0, 100.0, "delay mean");
  check_near(sd, 5000.0, 100.0, "delay stddev");
  p.latency_ms = 1.0;
  p.jitter_ms = 10.0;
  bool nonneg = true;
  for (int i = 0; i < 10000; ++i) nonneg = nonneg && sample_delay_us(p, rng) < (1ULL << 62);
  check(nonneg, "delay truncated at 0");

  // 버스: 지연 50 ms, 프레임 20 ms. t=20 ms 송신 → 도착 70 ms → t=80 ms tick에서 전달.
  // lockstep이므로 rx_time은 전달 틱 시각 아래로 내려가지 않는다 (DEC-054). realtime 값은 TC-LNK-023에서 본다
  DatalinkConfig cfg;
  LinkProfile fixed = clean_profile();
  fixed.latency_ms = 50.0;
  cfg.profiles["fixed"] = fixed;
  Rig r({{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 0.0, 1000.0, "fixed"},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0, 1000.0, "fixed"}},
        cfg);
  r.tick();  // t=0
  r.tick();  // t=20 ms
  r.tx("uav-001", {"uav-002"});
  r.tick();  // t=40: 처리, 아직 전송 중
  r.tick();  // t=60
  check(r.rx.empty(), "not delivered before arrival time");
  check(r.dl->in_flight() == 1, "one message in flight");
  r.tick();  // t=80: 전달
  check(r.rx.size() == 1, "delivered at first tick after arrival");
  if (!r.rx.empty()) check(r.rx[0].second.rx_time_us() == 80000, "rx_time = max(tx + latency, T_k)");
  check(r.outcomes.size() == 1 && r.outcomes[0].tx_time_us() == 20000 && r.outcomes[0].rx_time_us() == 80000,
        "outcome tx/rx time");
}

// ---- TC-LNK-006: 토큰 버킷 대역폭 큐 ----
void tc006() {
  TokenBucket tb(8000.0, 100.0, 3);  // 1000 B/s, 깊이 100 B, 대기 3
  std::uint64_t dep = 0;
  check(tb.admit(0, 100, dep) && dep == 0, "first uses burst tokens");
  check(tb.admit(0, 100, dep) && dep == 100000, "second waits 100 ms");
  check(tb.admit(0, 100, dep) && dep == 200000, "third waits 200 ms");
  check(tb.admit(0, 100, dep) && dep == 300000, "fourth waits 300 ms");
  check(!tb.admit(0, 100, dep), "fifth overflows (queue 3)");
  check(tb.queued(150000) == 2, "two left in queue at 150 ms");
  check(tb.admit(150000, 100, dep) && dep == 400000, "FIFO after queue");
  TokenBucket unlimited(0.0, 0.0, 1);
  check(unlimited.admit(5, 1 << 20, dep) && dep == 5, "rate 0 is unlimited");

  // 버스: 깊이 1 B, 대기 2 → 한 tick에 10개 보내면 2개 대기, 8개 QUEUE_OVERFLOW
  DatalinkConfig cfg;
  LinkProfile slow = clean_profile();
  slow.bandwidth_bps = 64000.0;
  slow.bucket_bytes = 1.0;
  slow.queue_len = 2;
  cfg.profiles["slow"] = slow;
  Rig r({{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 0.0, 1000.0, "slow"},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0, 1000.0, "slow"}},
        cfg);
  r.tick();
  for (int i = 0; i < 10; ++i) r.tx("uav-001", {"uav-002"});
  for (int k = 0; k < 20; ++k) r.tick();
  check(r.count(v1::DROP_REASON_QUEUE_OVERFLOW) == 8, "bus: 8 queue overflow");
  check(r.rx.size() == 2, "bus: 2 delivered after draining");
}

// ---- TC-LNK-007: 고장 주입 LINK_CUT, GCS_LINK_CUT (REQ-LNK-002, REQ-LNK-003) ----
void tc007() {
  Rig r({{"gcs-01", v1::ENTITY_KIND_GCS}, {"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 2000.0}});
  r.tick();
  r.fault("uav-001", v1::FAULT_KIND_LINK_CUT);
  check(r.send_one("gcs-01", "uav-001") == v1::DROP_REASON_FAULT_INJECTED, "LINK_CUT gcs->uav1");
  check(r.send_one("uav-001", "uav-002") == v1::DROP_REASON_FAULT_INJECTED, "LINK_CUT uav1->uav2");
  check(r.send_one("gcs-01", "uav-002") == v1::DROP_REASON_NONE, "LINK_CUT leaves others");
  r.fault("uav-001", v1::FAULT_KIND_LINK_CUT, 0.0, true);
  check(r.send_one("gcs-01", "uav-001") == v1::DROP_REASON_NONE, "LINK_CUT cleared");

  // GCS_LINK_CUT 0.1 s: uav-002↔gcs만 차단, 시간이 지나면 복구
  r.fault("uav-002", v1::FAULT_KIND_GCS_LINK_CUT, 0.1);
  check(r.send_one("uav-002", "gcs-01") == v1::DROP_REASON_FAULT_INJECTED, "GCS_LINK_CUT uav2->gcs");
  check(r.send_one("gcs-01", "uav-002") == v1::DROP_REASON_FAULT_INJECTED, "GCS_LINK_CUT gcs->uav2");
  check(r.send_one("uav-002", "uav-001") == v1::DROP_REASON_NONE, "GCS_LINK_CUT keeps uav-uav");
  for (int i = 0; i < 6; ++i) r.tick();
  check(r.send_one("gcs-01", "uav-002") == v1::DROP_REASON_NONE, "GCS_LINK_CUT expired");

  // 대상이 GCS면 그 GCS의 모든 링크
  r.fault("gcs-01", v1::FAULT_KIND_GCS_LINK_CUT);
  check(r.send_one("gcs-01", "uav-001") == v1::DROP_REASON_FAULT_INJECTED, "GCS target: gcs->uav1");
  check(r.send_one("uav-002", "gcs-01") == v1::DROP_REASON_FAULT_INJECTED, "GCS target: uav2->gcs");
  check(r.send_one("uav-001", "uav-002") == v1::DROP_REASON_NONE, "GCS target: uav-uav ok");
  // 링크 외 고장은 무시
  r.fault("uav-001", v1::FAULT_KIND_ENGINE);
  check(r.send_one("uav-001", "uav-002") == v1::DROP_REASON_NONE, "ENGINE fault ignored");
}

// ---- TC-LNK-008: lockstep 결정론 ----
std::vector<std::tuple<std::string, std::string, std::uint32_t, int, std::uint64_t>> run_det(std::uint64_t seed,
                                                                                               bool reverse) {
  DatalinkConfig cfg;
  LinkProfile noisy = *find_builtin_profile("uav_default");
  noisy.ge = {0.1, 0.3, 0.02, 0.8};
  noisy.jitter_ms = 8.0;
  noisy.bandwidth_bps = 16000.0;  // 링크당 약 3000 B/s 송신 > 2000 B/s
  noisy.bucket_bytes = 200.0;
  noisy.queue_len = 4;
  cfg.profiles["noisy"] = noisy;
  std::vector<Ent> e;
  for (int i = 0; i < 6; ++i) {
    char id[16];
    std::snprintf(id, sizeof(id), "uav-%03d", i + 1);
    e.push_back({id, v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, i * 5000.0, 1000.0, "noisy"});
  }
  Rig r(e, cfg, nullptr, seed);
  std::vector<int> order = {0, 1, 2, 3, 4, 5};
  if (reverse) std::reverse(order.begin(), order.end());
  for (int k = 0; k < 150; ++k) {
    for (int i : order) r.tx(e[i].id, {});
    r.tick();
  }
  std::vector<std::tuple<std::string, std::string, std::uint32_t, int, std::uint64_t>> out;
  for (const auto& o : r.outcomes) out.emplace_back(o.src(), o.dst(), o.seq(), o.reason(), o.rx_time_us());
  return out;
}

void tc008() {
  const auto a = run_det(1234, false);
  const auto b = run_det(1234, true);
  const auto c = run_det(99, false);
  check(a.size() > 1000, "enough outcomes");
  check(a == b, "same seed, different arrival order: identical outcome sequence");
  check(a != c, "different seed: different outcomes");
  std::map<int, int> by;
  for (const auto& x : a) ++by[std::get<3>(x)];
  check(by[v1::DROP_REASON_NONE] > 0 && by[v1::DROP_REASON_BURST_LOSS] > 0 && by[v1::DROP_REASON_QUEUE_OVERFLOW] > 0 &&
            by[v1::DROP_REASON_OUT_OF_RANGE] > 0,
        "mix of delivered, burst, queue and range outcomes");
}

// ---- TC-LNK-009: 중계 기본 동작 (키, 브로드캐스트, 생존, FrameDone, LoadScenario) ----
void tc009() {
  DatalinkConfig cfg;
  cfg.participant_id = "datalink-0";
  Rig r({{"gcs-01", v1::ENTITY_KIND_GCS},
         {"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 2000.0},
         {"uav-003", v1::ENTITY_KIND_UAV, v1::SIDE_RED, 2000.0},
         {"tgt-001", v1::ENTITY_KIND_GROUND_TARGET, v1::SIDE_BLUE, 1000.0, 0.0, ""}},
        cfg, nullptr, 31, /*via_cmd=*/true);
  check(r.dl->seed() == 31, "seed from LoadScenario.run");
  r.tick();
  check(r.dones.size() == 1 && r.dones[0].participant() == "datalink-0" && r.dones[0].frame() == 0,
        "FrameDone per tick");

  r.tx("gcs-01", {"uav-001"}, 40, keys::Iface::C2, "TaskCommand");
  r.tick();
  check(r.rx.size() == 1, "unicast delivered once");
  if (!r.rx.empty()) {
    check(r.rx[0].first == "swarm/uav-001/rx/c2/TaskCommand", "rx key");
    check(r.rx[0].second.header().source() == "gcs-01", "source preserved");
    check(r.rx[0].second.payload() == std::string(40, 'x'), "payload preserved");
    check(r.rx[0].second.rx_time_us() == 20000, "lockstep zero latency: rx_time = T_k (DEC-054)");
  }
  check(r.outcomes.size() == 1 && r.outcomes[0].outcome() == v1::LINK_OUTCOME_KIND_DELIVERED &&
            r.outcomes[0].iface() == v1::L1_INTERFACE_C2 && r.outcomes[0].msg_type() == "swarm.v1.TaskCommand",
        "outcome fields");

  // 브로드캐스트: 같은 편 무전기 엔티티(gcs-01, uav-002)만. 적(uav-003)·무전기 없는 표적·자신 제외
  r.rx.clear();
  r.outcomes.clear();
  r.tx("uav-001", {});
  r.tick();
  std::vector<std::string> got;
  for (const auto& [k, e] : r.rx) got.push_back(k);
  std::sort(got.begin(), got.end());
  check(got == std::vector<std::string>{"swarm/gcs-01/rx/p2p/PeerStatus", "swarm/uav-002/rx/p2p/PeerStatus"},
        "broadcast recipients");

  // 존재하지 않는 수신자, 죽은 수신자, 자기 자신
  check(r.send_one("uav-001", "uav-999") == v1::DROP_REASON_NODE_DEAD, "unknown dst NODE_DEAD");
  r.ent("uav-002").alive = false;
  r.tick();
  check(r.send_one("uav-001", "uav-002") == v1::DROP_REASON_NODE_DEAD, "dead dst NODE_DEAD");
  r.outcomes.clear();
  r.tx("uav-001", {"uav-001"});
  r.tick();
  check(r.outcomes.empty(), "self destination skipped");
  check(r.dones.size() == r.frame, "FrameDone every tick");
}

// ---- TC-LNK-010: LinkState 주기 발행 ----
void tc010() {
  DatalinkConfig cfg;
  cfg.state_period_s = 0.1;
  cfg.profiles["clean"] = clean_profile();
  Rig r({{"uav-001"},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 3000.0},
         {"uav-003", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 15000.0},
         {"uav-004", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 40000.0}},
        cfg);
  for (int i = 0; i < 5; ++i) r.tick();  // 0~80 ms: 첫 주기 창에 6쌍을 나눠 낸다 (DEC-084)
  check(r.states.size() == 6, "6 pairs once in first period");
  auto find = [&](const std::string& a, const std::string& b) -> const v1::LinkState* {
    for (auto it = r.states.rbegin(); it != r.states.rend(); ++it)
      if (it->a() == a && it->b() == b) return &*it;
    return nullptr;
  };
  auto s12 = find("uav-001", "uav-002");
  auto s13 = find("uav-001", "uav-003");
  auto s14 = find("uav-001", "uav-004");
  check(s12 && s12->state() == v1::LINK_STATE_KIND_UP && s12->los(), "3 km UP");
  check(s13 && s13->state() == v1::LINK_STATE_KIND_DEGRADED, "15 km DEGRADED (SNR margin)");
  check(s14 && s14->state() == v1::LINK_STATE_KIND_DOWN, "40 km DOWN");
  if (s12) check_near(s12->snr_db(), 136.0 - fspl_db(3000.0, 2400.0), 0.1, "SNR reported");

  r.states.clear();
  r.jam("jam-01", 3000.0, 500.0, true);
  r.fault("uav-001", v1::FAULT_KIND_LINK_CUT, 0.05);
  r.tx("uav-001", {"uav-002"});
  r.tick();  // 100 ms
  s12 = find("uav-001", "uav-002");
  check(s12 && s12->state() == v1::LINK_STATE_KIND_DOWN && s12->jammed() && s12->loss_rate() == 1.0,
        "jammed pair DOWN with loss 1");
  check(s12 && s12->header().sim_time_us() == 100000, "state header time");
}

// ---- TC-LNK-011: 프로파일 표, 시드·초기화 명령 ----
void tc011() {
  for (const char* n : {"default", "uav_default", "gcs_default", "fpv_default", "ideal"})
    check(find_builtin_profile(n) != nullptr, n);
  check(find_builtin_profile("nope") == nullptr, "unknown builtin null");
  check(default_profile_name(v1::ENTITY_KIND_GCS) == "gcs_default", "gcs default name");
  check(default_profile_name(v1::ENTITY_KIND_UAV) == "uav_default", "uav default name");
  check(default_profile_name(v1::ENTITY_KIND_GROUND_TARGET) == "default", "fallback default name");
  const auto& g = *find_builtin_profile("gcs_default");
  const auto& u = *find_builtin_profile("uav_default");
  check(in_range(g, u, 100000.0) && in_range(u, g, 100000.0), "GCS link 100 km both ways");
  check(!in_range(u, u, 100000.0), "UAV-UAV not 100 km");
  check(link_seed(1, "a-1", "b-1") != link_seed(1, "b-1", "a-1"), "directional link seed");

  std::vector<std::string> logs;
  DatalinkConfig cfg;
  cfg.log = [&](const std::string& m) { logs.push_back(m); };
  LinkProfile slow = clean_profile();
  slow.latency_ms = 500.0;
  cfg.profiles["slow"] = slow;
  Rig r({{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 0.0, 1000.0, "slow"},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0, 1000.0, "mystery"}},
        cfg);
  r.tick();
  check(r.send_one("uav-002", "uav-001") != static_cast<v1::DropReason>(-1), "unknown profile still routes");
  check(std::any_of(logs.begin(), logs.end(), [](const std::string& m) { return m.find("mystery") != std::string::npos; }),
        "unknown profile logged");

  v1::SimCommand start;
  start.mutable_start()->set_seed(555);
  r.cmd(start);
  check(r.dl->seed() == 555, "Start.seed overrides");
  r.tx("uav-001", {"uav-002"});
  r.tick();
  check(r.dl->in_flight() == 1, "in flight before reset");
  v1::SimCommand reset;
  reset.mutable_reset();
  r.cmd(reset);
  check(r.dl->in_flight() == 0, "Reset clears in-flight");
}

// ---- TC-LNK-012: 송신단만 재밍 영역 안이면 전달 (DEC-028) ----
void tc012() {
  Rig r({{"uav-001"}, {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 5000.0}});
  r.tick();
  r.jam("jam-01", 5000.0, 2000.0, true);  // uav-002만 영역 안
  int delivered = 0, jammed = 0;
  for (int i = 0; i < 20; ++i) {
    delivered += r.send_one("uav-002", "uav-001") == v1::DROP_REASON_NONE;
    jammed += r.send_one("uav-001", "uav-002") == v1::DROP_REASON_JAMMED;
  }
  check(delivered == 20, "sender inside zone: delivered");
  check(jammed == 20, "receiver inside zone: JAMMED");
  check(r.dl->pair_state("uav-001", "uav-002").jammed, "link/state jammed if either end inside");
  check(r.dl->pair_state("uav-002", "uav-001").jammed, "link/state jammed symmetric");
}

// ---- TC-LNK-013: Area 재밍 판정 — 다각형, 고도대, zone 대체 (DEC-030) ----
void tc013() {
  // 오목 다각형(북쪽이 열린 U자, 홈은 lat 1~4 × lon 1~3). 좌표는 (lat, lon)
  const std::vector<GeoPoint> u = {{0, 0, 0}, {0, 4, 0}, {4, 4, 0}, {4, 3, 0},
                                   {1, 3, 0}, {1, 1, 0}, {4, 1, 0}, {4, 0, 0}};
  check(in_polygon({0.5, 0.5, 0}, u), "polygon: corner inside");
  check(in_polygon({3.5, 0.5, 0}, u), "polygon: arm inside");
  check(!in_polygon({2.0, 2.0, 0}, u), "polygon: notch outside");
  check(!in_polygon({2.0, 5.0, 0}, u), "polygon: far outside");
  check(!in_polygon({2.0, -0.1, 0}, u), "polygon: just west outside");

  JamArea a;
  a.polygon = {{0, 0, 0}, {0, 1, 0}, {1, 1, 0}, {1, 0, 0}};
  a.min_alt_m = 500.0;
  a.max_alt_m = 2000.0;
  check(in_jam_area({0.5, 0.5, 500.0}, a), "alt band: min inclusive");
  check(in_jam_area({0.5, 0.5, 2000.0}, a), "alt band: max inclusive");
  check(!in_jam_area({0.5, 0.5, 499.9}, a), "alt band: below min");
  check(!in_jam_area({0.5, 0.5, 2000.1}, a), "alt band: above max");
  check(!in_jam_area({1.5, 0.5, 1000.0}, a), "alt band ok but outside polygon");
  a.max_alt_m = 0.0;
  check(in_jam_area({0.5, 0.5, 1.0e5}, a), "max_alt 0: no upper bound");
  JamArea c;
  c.center = {37.0, 127.0, 0.0};
  c.radius_m = 1000.0;
  check(in_jam_area({37.0 + 900.0 / kMPerDegLat, 127.0, -50.0}, c), "legacy circle: altitude ignored");
  check(!in_jam_area({37.0 + 1100.0 / kMPerDegLat, 127.0, 0.0}, c), "legacy circle: outside radius");

  // 버스: 북쪽 4~6 km, 동서 ±1 km 사각형, 고도 500~1500 m
  Rig r({{"uav-001"}, {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 5000.0, 1000.0},
         {"uav-003", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 5000.0, 3000.0}});
  r.tick();
  r.jam_area("jam-01", {{4000, -1000}, {6000, -1000}, {6000, 1000}, {4000, 1000}}, 500.0, 1500.0);
  check(r.send_one("uav-001", "uav-002") == v1::DROP_REASON_JAMMED, "bus: inside polygon and band JAMMED");
  check(r.send_one("uav-001", "uav-003") == v1::DROP_REASON_NONE, "bus: above band delivered");
  r.ent("uav-002").alt_m = 400.0;
  r.tick();
  check(r.send_one("uav-001", "uav-002") == v1::DROP_REASON_NONE, "bus: below band delivered");

  // area가 있으면 폐기 예정 zone은 읽지 않는다
  v1::TruthEvent ev;
  auto* j = ev.mutable_jam_zone();
  j->set_owner("jam-01");
  j->set_active(true);
  j->mutable_zone()->mutable_center()->set_lat_deg(kLat0 + 5000.0 / kMPerDegLat);
  j->mutable_zone()->mutable_center()->set_lon_deg(kLon0);
  j->mutable_zone()->set_radius_m(5000.0);
  auto* circ = j->mutable_area()->mutable_circle();
  circ->mutable_center()->set_lat_deg(kLat0 + 20000.0 / kMPerDegLat);
  circ->mutable_center()->set_lon_deg(kLon0);
  circ->set_radius_m(100.0);
  put(r.bus, keys::truth_event("jam_zone"), ev);
  check(r.send_one("uav-001", "uav-003") == v1::DROP_REASON_NONE, "area takes precedence over zone");
  j->clear_area();
  put(r.bus, keys::truth_event("jam_zone"), ev);
  check(r.send_one("uav-001", "uav-003") == v1::DROP_REASON_JAMMED, "zone used when area absent");
}

// ---- TC-LNK-014: 시나리오 link_profiles 적용 (DEC-029) ----
void tc014() {
  // 단위: 값이 있는 필드만 덮어쓰고 ge는 네 값 모두 대체
  v1::LinkProfile spec;
  spec.set_name("x");
  spec.set_latency_ms(77.0);
  spec.set_queue_len(0);
  spec.mutable_ge()->set_p_gb(0.2);
  const LinkProfile& u = *find_builtin_profile("uav_default");
  const LinkProfile o = apply_override(u, spec);
  check(o.name == "x", "override name");
  check(o.latency_ms == 77.0 && o.queue_len == 0, "set fields overridden (explicit 0 too)");
  check(o.tx_power_dbm == u.tx_power_dbm && o.jitter_ms == u.jitter_ms && o.bandwidth_bps == u.bandwidth_bps,
        "unset fields kept");
  check(o.ge.p_gb == 0.2 && o.ge.p_bg == 0.0 && o.ge.loss_good == 0.0 && o.ge.loss_bad == 0.0,
        "ge replaces all four values");

  std::vector<std::string> logs;
  DatalinkConfig cfg;
  cfg.log = [&](const std::string& m) { logs.push_back(m); };
  std::vector<v1::LinkProfile> lps(4);
  // short: clean(설정 프로파일) 기반, 최대 5 km
  lps[0].set_name("short");
  lps[0].set_base("clean");
  lps[0].set_max_range_m(5000.0);
  // short_slow: 앞 항목 short 기반, 지연 100 ms
  lps[1].set_name("short_slow");
  lps[1].set_base("short");
  lps[1].set_latency_ms(100.0);
  // clean: base 비움 → 같은 이름 프로파일 위에 지연 40 ms
  lps[2].set_name("clean");
  lps[2].set_latency_ms(40.0);
  // orphan: 없는 base → default + 로그
  lps[3].set_name("orphan");
  lps[3].set_base("nope");
  Rig r({{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 0.0, 1000.0, "short"},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 10000.0, 1000.0, "clean"},
         {"uav-003", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0, 1000.0, "short_slow"},
         {"uav-004", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 2000.0, 1000.0, "orphan"}},
        cfg, nullptr, 7, /*via_cmd=*/true, lps);
  r.tick();
  check(r.send_one("uav-001", "uav-002") == v1::DROP_REASON_OUT_OF_RANGE, "short: 10 km beyond max_range 5 km");
  check(r.send_one("uav-002", "uav-001") == v1::DROP_REASON_OUT_OF_RANGE, "short as receiver: max_range applies");

  // clean 재정의: 손실·지터 없음은 유지, 지연만 40 ms. 수신은 orphan(default, 거리 상한 없음)
  r.rx.clear();
  const std::uint64_t t_clean = (r.frame - 1) * r.dt_us;
  r.tx("uav-002", {"uav-004"});
  for (int i = 0; i < 4; ++i) r.tick();
  check(r.rx.size() == 1 && r.rx[0].second.rx_time_us() == t_clean + 40000, "same-name base kept, latency 40 ms");

  // short_slow: short의 max_range 상속 + 지연 100 ms
  r.rx.clear();
  const std::uint64_t t_slow = (r.frame - 1) * r.dt_us;
  r.tx("uav-003", {"uav-001"});
  for (int i = 0; i < 7; ++i) r.tick();
  check(r.rx.size() == 1 && r.rx[0].second.rx_time_us() == t_slow + 100000, "chained base, latency 100 ms");
  r.ent("uav-003").north_m = 6000.0;  // uav-001과 6 km
  r.tick();
  check(r.send_one("uav-003", "uav-001") == v1::DROP_REASON_OUT_OF_RANGE, "chained base inherits max_range");

  check(std::any_of(logs.begin(), logs.end(), [](const std::string& m) { return m.find("'nope'") != std::string::npos; }),
        "unknown base logged");
  check(std::none_of(logs.begin(), logs.end(),
                     [](const std::string& m) { return m.find("unknown link profile") != std::string::npos; }),
        "scenario profiles resolved by name");

  // 다시 불러오면 이전 시나리오의 재정의는 사라진다
  v1::Scenario sc;
  for (const char* id : {"uav-001", "uav-002"}) {
    auto* e = sc.add_entities();
    e->set_id(id);
    e->set_kind(v1::ENTITY_KIND_UAV);
    e->set_link_profile("short");
  }
  r.dl->load(sc);
  r.tick();
  r.send_one("uav-001", "uav-002");
  check(std::any_of(logs.begin(), logs.end(),
                    [](const std::string& m) { return m.find("unknown link profile 'short'") != std::string::npos; }),
        "reload drops previous scenario profiles");
}

// ---- TC-LNK-015: 브로드캐스트에서 닿지 않는 수신자마다 outcome (DEC-032) ----
void tc015() {
  Rig r({{"uav-001"},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0},
         {"uav-003", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 40000.0},
         {"uav-004", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 2000.0},
         {"uav-005", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, -5000.0},
         {"uav-006", v1::ENTITY_KIND_UAV, v1::SIDE_RED, 1000.0}});
  r.ent("uav-004").alive = false;
  r.tick();
  r.jam("jam-01", -5000.0, 1000.0, true);
  r.outcomes.clear();
  r.rx.clear();
  r.tx("uav-001", {});
  r.tick();
  std::map<std::string, std::vector<v1::DropReason>> by;
  for (const auto& o : r.outcomes) by[o.dst()].push_back(o.reason());
  using V = std::vector<v1::DropReason>;
  check(by.size() == 4, "one outcome per same-side recipient");
  check(by["uav-002"] == V{v1::DROP_REASON_NONE}, "uav-002 delivered");
  check(by["uav-003"] == V{v1::DROP_REASON_OUT_OF_RANGE}, "uav-003 OUT_OF_RANGE outcome");
  check(by["uav-004"] == V{v1::DROP_REASON_NODE_DEAD}, "uav-004 NODE_DEAD outcome");
  check(by["uav-005"] == V{v1::DROP_REASON_JAMMED}, "uav-005 JAMMED outcome");
  check(!by.count("uav-006"), "other side: no outcome");
  for (const auto& o : r.outcomes)
    if (o.reason() != v1::DROP_REASON_NONE) check(o.outcome() == v1::LINK_OUTCOME_KIND_DROPPED, "dropped kind");
  check(r.rx.size() == 1 && r.rx[0].first == "swarm/uav-002/rx/p2p/PeerStatus", "only reachable recipient gets rx");
}

// ---- TC-LNK-016: sim/ctrl/scenario 적재와 lockstep 준비 신호 (DEC-037) ----
v1::Scenario scenario_msg(const std::string& name, v1::RunMode mode, double latency_ms, double north_b_m) {
  v1::Scenario sc;
  sc.set_name(name);
  sc.mutable_run()->set_mode(mode);
  sc.mutable_run()->set_seed(5);
  auto* lp = sc.add_link_profiles();
  lp->set_name("slow");
  lp->set_base("uav_default");
  lp->set_latency_ms(latency_ms);
  for (const auto& [id, north] : {std::pair<std::string, double>{"uav-001", 0.0}, {"uav-002", north_b_m}}) {
    auto* e = sc.add_entities();
    e->set_id(id);
    e->set_kind(v1::ENTITY_KIND_UAV);
    e->set_side(v1::SIDE_BLUE);
    e->set_link_profile("slow");
    auto* p = e->mutable_initial()->mutable_position();
    p->set_lat_deg(kLat0 + north / kMPerDegLat);
    p->set_lon_deg(kLon0);
    p->set_alt_m(1000.0);
  }
  return sc;
}

void tc016() {
  InMemoryBus bus;
  std::vector<v1::FrameDone> dones;
  auto sub = bus.subscribe("sim/clock/done/*", [&](const Sample& s) { dones.push_back(parse<v1::FrameDone>(s)); });
  DatalinkConfig cfg;
  cfg.state_period_s = 0.0;
  Datalink dl(bus, nullptr, cfg);

  // LoadScenario 없이 sim/ctrl/scenario만으로 적재, lockstep이면 준비 신호 1건
  put(bus, std::string(keys::kSimCtrlScenario), scenario_msg("s1", v1::RUN_MODE_LOCKSTEP, 40.0, 1000.0));
  check(dl.seed() == 5, "seed from published scenario");
  check(dl.pair_state("uav-001", "uav-002").range_m > 900.0, "entities loaded from published scenario");
  check(dones.size() == 1, "one ready signal after load");
  if (!dones.empty()) {
    check(dones[0].participant() == "datalink-0", "ready participant");
    check(dones[0].frame() == 0, "ready frame 0");
  }

  // 같은 name 재발행(1 s 주기)은 무시: 상태·준비 신호 변화 없음. 내용이 달라도 name이 같으면 무시한다
  put(bus, std::string(keys::kSimCtrlScenario), scenario_msg("s1", v1::RUN_MODE_LOCKSTEP, 40.0, 1000.0));
  put(bus, std::string(keys::kSimCtrlScenario), scenario_msg("s1", v1::RUN_MODE_LOCKSTEP, 40.0, 9000.0));
  check(dones.size() == 1, "same name: no new ready signal");
  check(dl.pair_state("uav-001", "uav-002").range_m < 1500.0, "same name: not reloaded");

  // 다른 name이면 다시 적재하고 준비 신호를 다시 보낸다
  put(bus, std::string(keys::kSimCtrlScenario), scenario_msg("s2", v1::RUN_MODE_LOCKSTEP, 40.0, 3000.0));
  check(dl.pair_state("uav-001", "uav-002").range_m > 2900.0, "different name: reloaded");
  check(dones.size() == 2, "different name: ready signal again");

  // LoadScenario(명령)로 적재한 뒤 같은 name 재발행은 무시한다
  v1::SimCommand cmd;
  *cmd.mutable_load()->mutable_scenario() = scenario_msg("s3", v1::RUN_MODE_LOCKSTEP, 40.0, 2000.0);
  put(bus, std::string(keys::kSimCtrlCmd), cmd);
  check(dones.size() == 3, "LoadScenario: ready signal");
  put(bus, std::string(keys::kSimCtrlScenario), scenario_msg("s3", v1::RUN_MODE_LOCKSTEP, 40.0, 2000.0));
  check(dones.size() == 3, "LoadScenario then republish: ignored");

  // 실시간 시나리오는 준비 신호를 보내지 않지만 적재는 한다
  put(bus, std::string(keys::kSimCtrlScenario), scenario_msg("s4", v1::RUN_MODE_REALTIME, 40.0, 4000.0));
  check(dones.size() == 3, "realtime: no ready signal");
  check(dl.pair_state("uav-001", "uav-002").range_m > 3900.0, "realtime: loaded");

  // participant_id를 비우면 lockstep이어도 보내지 않는다
  InMemoryBus bus2;
  int n2 = 0;
  auto sub2 = bus2.subscribe("sim/clock/done/*", [&](const Sample&) { ++n2; });
  DatalinkConfig cfg2;
  cfg2.participant_id = "";
  Datalink dl2(bus2, nullptr, cfg2);
  put(bus2, std::string(keys::kSimCtrlScenario), scenario_msg("s1", v1::RUN_MODE_LOCKSTEP, 40.0, 1000.0));
  check(n2 == 0, "empty participant: no ready signal");
  check(dl2.seed() == 5, "empty participant: still loaded");
}

// 적재한 시나리오의 링크 프로파일이 실제 지연에 반영된다 (sim/ctrl/scenario 경유)
void tc016_delay() {
  InMemoryBus bus;
  int rx = 0;
  auto sub = bus.subscribe("swarm/*/rx/**", [&](const Sample&) { ++rx; });
  DatalinkConfig cfg;
  cfg.state_period_s = 0.0;
  Datalink dl(bus, nullptr, cfg);
  put(bus, std::string(keys::kSimCtrlScenario), scenario_msg("d1", v1::RUN_MODE_REALTIME, 100.0, 1000.0));
  v1::LinkEnvelope env;
  env.mutable_header()->set_source("uav-001");
  env.add_dst("uav-002");
  env.set_iface(v1::L1_INTERFACE_P2P);
  env.set_msg_type("swarm.v1.PeerStatus");
  env.set_payload("x");
  put(bus, keys::tx("uav-001", keys::Iface::P2P, "PeerStatus"), env);
  auto tick = [&](std::uint64_t us) {
    v1::ClockTick t;
    t.set_sim_time_us(us);
    t.set_dt_us(20000);
    put(bus, std::string(keys::kClockTick), t);
  };
  tick(0);
  tick(50000);
  check(rx == 0, "scenario profile latency 100 ms: not yet delivered at 50 ms");
  tick(150000);
  check(rx == 1, "scenario profile latency 100 ms: delivered by 150 ms");
}

// ---- TC-LNK-017: 입력 폭주 보호 (DEC-039, QA-012) ----
void tc017() {
  DatalinkConfig cfg;
  cfg.max_pending = 1000;
  cfg.max_routes_per_tick = 400;
  cfg.max_in_flight = 3000;
  cfg.max_overflow_outcomes = 200;
  LinkProfile slow = clean_profile();
  slow.latency_ms = 5000.0;  // 전송 중 목록이 쌓이게 한다
  cfg.profiles["slow"] = slow;
  Rig r({{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 0.0, 1000.0, "slow"},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0, 1000.0, "slow"}},
        cfg);
  r.tick();
  r.dones.clear();
  r.outcomes.clear();

  // 한 프레임에 5만 건. 입력 큐는 상한에서 멈춘다
  for (int i = 0; i < 50000; ++i) r.tx("uav-001", {"uav-002"});
  check(r.dl->pending() <= cfg.max_pending, "pending bounded during flood");

  std::size_t max_pending_seen = 0, max_flight_seen = 0, ticks = 0;
  for (int k = 0; k < 40; ++k) {
    r.tick();
    ++ticks;
    max_pending_seen = std::max(max_pending_seen, r.dl->pending());
    max_flight_seen = std::max(max_flight_seen, r.dl->in_flight());
  }
  check(max_pending_seen <= cfg.max_pending, "pending bounded after ticks");
  check(max_flight_seen <= cfg.max_in_flight, "in-flight bounded");
  check(r.dones.size() == ticks, "frame done every tick during and after flood");
  check(r.count(v1::DROP_REASON_QUEUE_OVERFLOW) > 0, "overflow recorded as QUEUE_OVERFLOW");
  check(r.outcomes.size() < 5000, "outcomes bounded (no per-message storm)");
  check(r.dl->pending() == 0, "queue drained after flood");

  // 홍수가 끝나면 정상 메시지가 다시 전달된다
  r.rx.clear();
  r.tx("uav-001", {"uav-002"});
  for (int k = 0; k < 300; ++k) r.tick();
  check(!r.rx.empty(), "message delivered after flood");

  // 틱당 처리량 상한: 400쌍/틱이므로 1000건은 3틱 이상에 걸쳐 처리된다
  Rig q({{"uav-001"}, {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0}}, [] {
    DatalinkConfig c;
    c.max_routes_per_tick = 100;
    return c;
  }());
  q.tick();
  q.outcomes.clear();
  for (int i = 0; i < 350; ++i) q.tx("uav-001", {"uav-002"});
  q.tick();
  check(q.outcomes.size() <= 120, "per-tick route budget respected");
  for (int k = 0; k < 6; ++k) q.tick();
  check(q.outcomes.size() == 350, "deferred messages processed in later ticks");
  check(q.count(v1::DROP_REASON_NONE) == 350, "deferred messages delivered");
}

// ---- TC-LNK-018: 불완전 링크 결정론 (DEC-039, QA-013) ----
struct Trace {
  std::vector<std::string> lines;
};

Trace run_lossy(bool send_before_tick, std::uint64_t seed) {
  DatalinkConfig cfg;
  LinkProfile lossy = clean_profile();
  lossy.ge = {0.05, 0.25, 0.01, 0.6};
  lossy.latency_ms = 40.0;
  lossy.jitter_ms = 15.0;
  lossy.bandwidth_bps = 20000.0;
  lossy.bucket_bytes = 2000;
  lossy.queue_len = 8;
  cfg.profiles["lossy"] = lossy;
  Rig r({{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 0.0, 1000.0, "lossy"},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1500.0, 1000.0, "lossy"},
         {"uav-003", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 3000.0, 1000.0, "lossy"}},
        cfg, nullptr, seed);
  auto send = [&](std::uint64_t frame) {
    for (const char* src : {"uav-001", "uav-002", "uav-003"}) {
      for (int i = 0; i < 3; ++i) {
        v1::LinkEnvelope env;
        auto* h = env.mutable_header();
        h->set_source(src);
        h->set_frame(frame);
        h->set_sim_time_us(frame * r.dt_us);
        const std::string key = keys::tx(src, keys::Iface::P2P, "PeerStatus");
        h->set_seq(r.seq[key]++);
        env.set_iface(v1::L1_INTERFACE_P2P);
        env.set_msg_type("swarm.v1.PeerStatus");
        env.set_payload(std::string(200, 'x'));
        put(r.bus, key, env);
      }
    }
  };
  for (std::uint64_t k = 0; k < 200; ++k) {
    // 프레임 k(시각 k*dt)의 송신이 tick k 앞에 도착하느냐 뒤에 도착하느냐만 다르다
    if (send_before_tick) send(k);
    r.tick();
    if (!send_before_tick) send(k);
  }
  Trace t;
  for (const auto& o : r.outcomes)
    t.lines.push_back(o.src() + ">" + o.dst() + "#" + std::to_string(o.seq()) + ":" + std::to_string(o.reason()) +
                      "@" + std::to_string(o.rx_time_us()));
  std::sort(t.lines.begin(), t.lines.end());
  return t;
}

void tc018() {
  const Trace a = run_lossy(true, 20261104), b = run_lossy(false, 20261104), c = run_lossy(true, 20261104),
              d = run_lossy(true, 7);
  check(a.lines.size() > 1000, "lossy run produced outcomes");
  check(a.lines == c.lines, "same seed, same arrival order: identical outcomes");
  check(a.lines == b.lines, "same seed, different arrival order vs tick: identical outcomes");
  check(a.lines != d.lines, "different seed: different outcomes");
  std::size_t lost = 0;
  for (const auto& l : a.lines)
    if (l.find(":0@") == std::string::npos) ++lost;
  check(lost > 0 && lost < a.lines.size(), "run has both losses and deliveries");
}

// ---- TC-LNK-019: lockstep에서 다른 참여자의 FrameDone을 받은 뒤에 틱을 처리한다 (DEC-039) ----
void tc019() {
  InMemoryBus bus;
  std::vector<v1::FrameDone> dones;
  auto sub = bus.subscribe("sim/clock/done/*", [&](const Sample& s) {
    auto d = parse<v1::FrameDone>(s);
    if (d.participant() == "datalink-0") dones.push_back(d);
  });
  DatalinkConfig cfg;
  cfg.state_period_s = 0.0;
  Datalink dl(bus, nullptr, cfg);
  v1::Scenario sc = scenario_msg("s19", v1::RUN_MODE_LOCKSTEP, 40.0, 1000.0);
  sc.mutable_run()->add_participants("datalink-0");
  sc.mutable_run()->add_participants("agent-0");
  dl.load(sc);
  dones.clear();  // 준비 신호는 제외

  auto tick = [&](std::uint64_t frame) {
    v1::ClockTick t;
    t.set_frame(frame);
    t.set_sim_time_us(frame * 20000);
    t.set_dt_us(20000);
    t.set_mode(v1::RUN_MODE_LOCKSTEP);
    put(bus, std::string(keys::kClockTick), t);
  };
  auto agent_done = [&](std::uint64_t frame) {
    v1::FrameDone d;
    d.set_participant("agent-0");
    d.set_frame(frame);
    put(bus, keys::clock_done("agent-0"), d);
  };
  auto tx = [&](std::uint32_t seq, std::uint64_t t_us) {
    v1::LinkEnvelope env;
    auto* h = env.mutable_header();
    h->set_source("uav-001");
    h->set_sim_time_us(t_us);
    h->set_seq(seq);
    env.add_dst("uav-002");
    env.set_iface(v1::L1_INTERFACE_P2P);
    env.set_msg_type("swarm.v1.PeerStatus");
    env.set_payload("x");
    put(bus, keys::tx("uav-001", keys::Iface::P2P, "PeerStatus"), env);
  };

  tick(0);  // 첫 틱은 기다리지 않는다
  check(dones.size() == 1 && dones[0].frame() == 0, "first tick processed without waiting");
  tick(1);  // agent-0의 frame 0 FrameDone이 없다
  check(dones.size() == 1, "tick 1 deferred until participant done");
  tx(0, 20000 - 1000);  // 틱 1을 받은 뒤에 도착한 이전 프레임 송신
  check(dl.pending() == 1, "late tx held while waiting");
  agent_done(0);
  check(dones.size() == 2 && dones[1].frame() == 1, "tick 1 processed after participant done");
  check(dl.pending() == 0, "tx from before the tick processed in that tick");
  check(dl.sim_time_us() == 20000, "clock advanced");
  tick(2);
  check(dones.size() == 2, "tick 2 deferred again");
  agent_done(1);
  check(dones.size() == 3 && dones[2].frame() == 2, "tick 2 processed after next done");
  // 순서가 뒤바뀌어도(FrameDone이 틱보다 먼저) 같은 결과
  agent_done(2);
  tick(3);
  check(dones.size() == 4 && dones[3].frame() == 3, "done before tick: processed immediately");
}

// ---- TC-LNK-020: 틱 f의 rx·outcome·link/state를 모두 발행한 뒤에 FrameDone{f}를 보낸다 (DEC-040) ----
void tc020() {
  DatalinkConfig cfg;
  cfg.state_period_s = 0.02;
  Rig r({{"uav-001"}, {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0}}, cfg);
  std::vector<std::string> log;
  auto sub = r.bus.subscribe("**", [&](const Sample& s) {
    if (s.key.rfind("swarm/", 0) == 0 && s.key.find("/rx/") != std::string::npos) log.push_back("rx");
    else if (s.key.rfind("link/", 0) == 0) log.push_back("link");
    else if (s.key.rfind("sim/clock/done/", 0) == 0) log.push_back("done");
  });
  std::size_t delivered = 0;
  for (int f = 0; f < 20; ++f) {
    log.clear();
    r.tx("uav-001", {"uav-002"});
    r.tick();
    check(!log.empty() && log.back() == "done", "FrameDone is the last publication of the tick");
    check(std::count(log.begin(), log.end(), "done") == 1, "exactly one FrameDone per tick");
    delivered += static_cast<std::size_t>(std::count(log.begin(), log.end(), "rx"));
  }
  check(delivered > 0, "rx published before FrameDone");
}

// ---- TC-LNK-021: on_tick과 on_done이 다른 스레드에서 동시에 불려도 rx가 FrameDone보다 먼저 나간다 (DEC-040) ----
void tc021() {
  InMemoryBus bus;
  std::mutex mu;
  std::vector<std::string> log;
  auto sub = bus.subscribe("**", [&](const Sample& s) {
    std::lock_guard lock(mu);
    if (s.key.find("/rx/") != std::string::npos) log.push_back("rx");
    else if (s.key == keys::clock_done("datalink-0")) log.push_back("done");
  });
  DatalinkConfig cfg;
  cfg.state_period_s = 0.0;
  Datalink dl(bus, nullptr, cfg);
  v1::Scenario sc = scenario_msg("s21", v1::RUN_MODE_LOCKSTEP, 0.0, 1000.0);
  sc.mutable_run()->add_participants("datalink-0");
  sc.mutable_run()->add_participants("agent-0");
  dl.load(sc);
  for (int f = 0; f < 300; ++f) {
    {
      std::lock_guard lock(mu);
      log.clear();
    }
    v1::LinkEnvelope env;
    auto* h = env.mutable_header();
    h->set_source("uav-001");
    h->set_sim_time_us(f == 0 ? 0 : static_cast<std::uint64_t>(f) * 20000 - 1000);
    h->set_seq(static_cast<std::uint32_t>(f));
    env.add_dst("uav-002");
    env.set_iface(v1::L1_INTERFACE_P2P);
    env.set_msg_type("swarm.v1.PeerStatus");
    env.set_payload("x");
    put(bus, keys::tx("uav-001", keys::Iface::P2P, "PeerStatus"), env);
    v1::ClockTick t;
    t.set_frame(static_cast<std::uint64_t>(f));
    t.set_sim_time_us(static_cast<std::uint64_t>(f) * 20000);
    t.set_dt_us(20000);
    t.set_mode(v1::RUN_MODE_LOCKSTEP);
    v1::FrameDone d;
    d.set_participant("agent-0");
    d.set_frame(f > 0 ? static_cast<std::uint64_t>(f - 1) : 0);
    std::thread a([&] { put(bus, std::string(keys::kClockTick), t); });
    std::thread b([&] { put(bus, keys::clock_done("agent-0"), d); });
    a.join();
    b.join();
    std::lock_guard lock(mu);
    check(!log.empty() && log.back() == "done" && std::count(log.begin(), log.end(), "done") == 1,
          "FrameDone last, once, under concurrent callbacks");
  }
}

// ---- TC-LNK-022: 송신 개수 장벽 (DEC-044) ----
struct BarrierRig {
  InMemoryBus bus;
  std::vector<v1::FrameDone> dones;  // datalink-0만
  std::uint64_t rx_count = 0;
  std::vector<std::uint64_t> rx_at_done;
  std::unique_ptr<Subscription> s1, s2;
  std::unique_ptr<Datalink> dl;
  std::uint32_t seq = 0;

  BarrierRig(double north_b_m, v1::RunMode mode) {
    s1 = bus.subscribe("sim/clock/done/*", [&](const Sample& s) {
      auto d = parse<v1::FrameDone>(s);
      if (d.participant() != "datalink-0") return;
      dones.push_back(d);
      rx_at_done.push_back(rx_count);
    });
    s2 = bus.subscribe("swarm/*/rx/**", [&](const Sample&) { ++rx_count; });
    DatalinkConfig cfg;
    cfg.state_period_s = 0.0;
    dl = std::make_unique<Datalink>(bus, nullptr, cfg);
    v1::Scenario sc = scenario_msg("s22", mode, 0.0, north_b_m);
    sc.mutable_run()->add_participants("datalink-0");
    sc.mutable_run()->add_participants("agent-0");
    dl->load(sc);
    dones.clear();
    rx_at_done.clear();
  }
  void tick(std::uint64_t frame, v1::RunMode mode = v1::RUN_MODE_LOCKSTEP) {
    v1::ClockTick t;
    t.set_frame(frame);
    t.set_sim_time_us(frame * 20000);
    t.set_dt_us(20000);
    t.set_mode(mode);
    put(bus, std::string(keys::kClockTick), t);
  }
  void agent_done(std::uint64_t frame, std::uint64_t sent) {
    v1::FrameDone d;
    d.set_participant("agent-0");
    d.set_frame(frame);
    if (sent) (*d.mutable_sent_count())["uav-001"] = sent;
    put(bus, keys::clock_done("agent-0"), d);
  }
  void tx(std::uint64_t t_us) {
    v1::LinkEnvelope env;
    auto* h = env.mutable_header();
    h->set_source("uav-001");
    h->set_sim_time_us(t_us);
    h->set_seq(seq++);
    env.add_dst("uav-002");
    env.set_iface(v1::L1_INTERFACE_P2P);
    env.set_msg_type("swarm.v1.PeerStatus");
    env.set_payload("x");
    put(bus, keys::tx("uav-001", keys::Iface::P2P, "PeerStatus"), env);
  }
};

void tc022() {
  {  // 개수 부족이면 대기, 채워지면 진행
    BarrierRig r(1000.0, v1::RUN_MODE_LOCKSTEP);
    r.tick(0);
    r.tx(0);
    r.agent_done(0, 3);  // 3건 보냈다고 알리지만 1건만 받았다
    r.tick(1);
    check(r.dones.size() == 1, "tick 1 waits: sent_count 3 > received 1");
    check(r.dl->pending() == 1, "received message held");
    r.tx(0);
    check(r.dones.size() == 1, "still waiting at 2 of 3");
    r.tx(0);
    check(r.dones.size() == 2 && r.dones[1].frame() == 1, "tick 1 processed when count reached");
    check(r.dl->pending() == 0, "all three processed in the tick");
  }
  {  // sent_count가 없으면(구버전) 개수 조건 없이 FrameDone만으로 진행
    BarrierRig r(1000.0, v1::RUN_MODE_LOCKSTEP);
    r.tick(0);
    r.agent_done(0, 0);
    r.tick(1);
    check(r.dones.size() == 2, "no sent_count: no count condition");
  }
  {  // Datalink의 sent_count = 발행한 rx 누적 수
    BarrierRig r(1000.0, v1::RUN_MODE_LOCKSTEP);
    r.tick(0);
    std::uint64_t last = 0;
    for (std::uint64_t f = 1; f <= 10; ++f) {
      r.tx(f * 20000 - 1000);
      r.agent_done(f - 1, 0);
      r.tick(f);
      const auto& d = r.dones.back();
      const auto it = d.sent_count().find("uav-002");
      const std::uint64_t n = it == d.sent_count().end() ? 0 : it->second;
      check(n == r.rx_at_done.back(), "sent_count equals rx published before FrameDone");
      check(n >= last, "cumulative");
      last = n;
    }
    check(last > 0, "some rx delivered");
  }
  {  // 모의 손실로 버린 메시지(통신 범위 밖)는 세지 않는다
    BarrierRig r(40000.0, v1::RUN_MODE_LOCKSTEP);
    r.tick(0);
    for (std::uint64_t f = 1; f <= 5; ++f) {
      r.tx(f * 20000 - 1000);
      r.agent_done(f - 1, 0);
      r.tick(f);
    }
    check(r.rx_count == 0, "out-of-range messages are not delivered");
    check(r.dones.back().sent_count().empty(), "dropped messages are not counted");
  }
  {  // realtime: 참여자 FrameDone·개수와 무관하게 틱 즉시 처리, sent_count 없음
    BarrierRig r(1000.0, v1::RUN_MODE_REALTIME);
    r.tick(0, v1::RUN_MODE_REALTIME);
    r.agent_done(0, 99);
    for (std::uint64_t f = 1; f <= 3; ++f) {
      r.tx(f * 20000 - 1000);
      r.tick(f, v1::RUN_MODE_REALTIME);
    }
    check(r.dones.size() == 4, "realtime ticks processed without waiting");
    check(r.dones.back().sent_count().empty(), "realtime: no sent_count");
  }
}

// ---- TC-LNK-023: lockstep rx 불변식 rx_time >= T_k (DEC-054, QA-019) ----
// 틱 k에서 나온 rx를 모두 모아 rx_time_us >= T_k인지 본다. 지연 0, 틱 사이 도착(5 ms), 처리량 상한 이월을 함께 시험한다
struct RxBound {
  std::size_t rx = 0, violations = 0, outcome_violations = 0;
  std::uint64_t min_rx = UINT64_MAX;
};

RxBound run_rx_bound(double latency_ms, std::size_t max_routes, int burst, v1::RunMode mode) {
  DatalinkConfig cfg;
  LinkProfile p = clean_profile();
  p.latency_ms = latency_ms;
  cfg.profiles["clean"] = p;
  cfg.max_routes_per_tick = max_routes;
  Rig r({{"uav-001"}, {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0}}, cfg);
  RxBound b;
  for (int k = 0; k < 12; ++k) {
    const std::uint64_t t_k = r.frame * r.dt_us;
    const std::size_t rx0 = r.rx.size(), o0 = r.outcomes.size();
    r.tick(mode);
    for (std::size_t i = rx0; i < r.rx.size(); ++i) {
      ++b.rx;
      b.min_rx = std::min<std::uint64_t>(b.min_rx, r.rx[i].second.rx_time_us());
      if (r.rx[i].second.rx_time_us() < t_k) ++b.violations;
    }
    for (std::size_t i = o0; i < r.outcomes.size(); ++i)
      if (r.outcomes[i].reason() == v1::DROP_REASON_NONE && r.outcomes[i].rx_time_us() < t_k) ++b.outcome_violations;
    // 에이전트처럼 방금 처리한 틱 시각으로 보낸다
    if (k < 3)
      for (int i = 0; i < burst; ++i) r.tx("uav-001", {"uav-002"}, 32, keys::Iface::P2P, "PeerStatus", t_k);
  }
  return b;
}

void tc023() {
  // 지연 0: 틱 k에 송신 시각 T(k-1)로 처리되지만 rx_time은 T_k 이상이다
  const RxBound z = run_rx_bound(0.0, 4096, 3, v1::RUN_MODE_LOCKSTEP);
  check(z.rx == 9, "zero delay: all delivered");
  check(z.violations == 0, "zero delay: rx_time >= T_k");
  check(z.outcome_violations == 0, "zero delay: outcome rx_time >= T_k");
  // 틱 사이 도착(5 ms < dt)
  const RxBound s = run_rx_bound(5.0, 4096, 3, v1::RUN_MODE_LOCKSTEP);
  check(s.rx == 9 && s.violations == 0 && s.outcome_violations == 0, "sub-tick delay: rx_time >= T_k");
  // 처리량 상한 이월: 틱당 2쌍, 틱마다 5건이면 대부분 다음 틱 이후로 넘어간다
  const RxBound c = run_rx_bound(0.0, 2, 5, v1::RUN_MODE_LOCKSTEP);
  check(c.rx == 15, "carry-over: all delivered eventually");
  check(c.violations == 0 && c.outcome_violations == 0, "carry-over: rx_time >= T_k");
  // realtime은 바뀌지 않는다: 표본 도착 시각(송신 시각 + 지연)을 그대로 쓴다
  const RxBound rt = run_rx_bound(0.0, 4096, 3, v1::RUN_MODE_REALTIME);
  check(rt.rx == 9, "realtime: all delivered");
  check(rt.violations > 0, "realtime: rx_time not clamped to tick time");
  check(rt.min_rx == 0, "realtime: zero delay keeps tx time");
}

// ---- TC-LNK-024~026: 프레임 0 송신 시각 (QA O-23, DEC-039, DEC-054, DEC-077) ----
DatalinkConfig latency_cfg(double latency_ms) {
  DatalinkConfig cfg;
  LinkProfile p = clean_profile();
  p.latency_ms = latency_ms;
  cfg.profiles["clean"] = p;
  return cfg;
}

std::vector<Ent> pair_ents() { return {{"uav-001"}, {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0}}; }
constexpr keys::Iface kC2 = keys::Iface::C2;

void tc024() {
  // 정상 순서: 프레임 0(ACCEPTED) 다음 프레임 1(EXECUTING)
  {
    Rig r(pair_ents(), latency_cfg(30.0));
    r.tick();  // T=0
    r.tx("uav-001", {"uav-002"}, 32, kC2, "Accepted", 0);
    r.tick();  // T=20: 프레임 0 송신 처리
    r.tx("uav-001", {"uav-002"}, 32, kC2, "Executing", 20000);
    for (int k = 0; k < 4; ++k) r.tick();
    check(r.rx.size() == 2, "both delivered");
    if (r.rx.size() == 2) {
      check(r.rx[0].first.ends_with("/Accepted") && r.rx[1].first.ends_with("/Executing"), "frame 0 arrives first");
      check(r.rx[0].second.rx_time_us() == 40000 && r.rx[1].second.rx_time_us() == 60000, "lockstep rx times");
    }
    check(r.outcomes.size() == 2 && r.outcomes[0].tx_time_us() == 0, "frame 0 keeps tx time 0");
  }
  // QA 재현: 프레임 0 송신이 프레임 1 송신보다 늦게, 틱이 진행된 뒤에 도착해도 시각 0을 유지한다
  {
    Rig r(pair_ents(), latency_cfg(30.0));
    for (int k = 0; k < 4; ++k) r.tick(v1::RUN_MODE_REALTIME);  // 마지막 틱 60 ms
    r.tx("uav-001", {"uav-002"}, 32, kC2, "Executing", 20000);
    r.tx("uav-001", {"uav-002"}, 32, kC2, "Accepted", 0);
    r.tick(v1::RUN_MODE_REALTIME);  // T=80: 둘 다 도착 시각이 지났다
    check(r.rx.size() == 2, "late frame 0: both delivered");
    if (r.rx.size() == 2) {
      check(r.rx[0].first.ends_with("/Accepted") && r.rx[0].second.rx_time_us() == 30000, "late frame 0: first, rx 30 ms");
      check(r.rx[1].first.ends_with("/Executing") && r.rx[1].second.rx_time_us() == 50000, "frame 1: rx 50 ms");
    }
  }
  // lockstep에서도 늦은 프레임 0이 프레임 1보다 뒤로 가지 않고 DEC-054 하한을 지킨다
  {
    Rig r(pair_ents(), latency_cfg(30.0));
    for (int k = 0; k < 4; ++k) r.tick();
    r.tx("uav-001", {"uav-002"}, 32, kC2, "Executing", 20000);
    r.tx("uav-001", {"uav-002"}, 32, kC2, "Accepted", 0);
    r.tick();  // T=80
    check(r.rx.size() == 2 && r.rx[0].first.ends_with("/Accepted"), "lockstep late frame 0: delivered first");
    for (const auto& [key, env] : r.rx) check(env.rx_time_us() >= 80000, "lockstep late frame 0: rx_time >= T_k");
  }
  // 지연 0: 시각 0 송신의 rx도 DEC-054를 지킨다
  {
    Rig r(pair_ents(), latency_cfg(0.0));
    r.tx("uav-001", {"uav-002"}, 32, kC2, "Accepted", 0);
    r.tick();  // T=0: 틱 0에는 처리하지 않는다
    check(r.rx.empty(), "frame 0 tx not processed at tick 0");
    r.tick();  // T=20
    check(r.rx.size() == 1 && r.rx[0].second.rx_time_us() == 20000, "zero delay: rx_time = T_1");
  }
}

void tc025() {
  // publisher가 있고 시각이 0이면 마지막 틱 시각을 쓴다
  Rig r(pair_ents(), latency_cfg(0.0));
  for (int k = 0; k < 3; ++k) r.tick();  // 마지막 틱 40 ms
  r.tx("uav-001", {"uav-002"}, 32, kC2, "TaskCommand");
  r.tick();
  check(r.outcomes.size() == 1 && r.outcomes[0].tx_time_us() == 40000, "publisher + time 0: last tick time");
  check(r.rx.size() == 1 && r.rx[0].second.publisher() == "rig-ground", "publisher forwarded");
  // publisher가 있어도 시각을 찍었으면 그 시각을 쓴다
  r.outcomes.clear();
  v1::LinkEnvelope env;
  env.mutable_header()->set_source("uav-001");
  env.mutable_header()->set_sim_time_us(50000);
  env.mutable_header()->set_seq(99);
  env.set_publisher("ui-01");
  env.add_dst("uav-002");
  env.set_iface(v1::L1_INTERFACE_C2);
  env.set_msg_type("swarm.v1.TaskCommand");
  env.set_payload("x");
  put(r.bus, keys::tx("uav-001", kC2, "TaskCommand"), env);
  r.tick();
  check(r.outcomes.size() == 1 && r.outcomes[0].tx_time_us() == 50000, "publisher + time: header time");
  // publisher가 없고 시각이 0이면 0이 유효한 시각이다
  r.outcomes.clear();
  r.tx("uav-001", {"uav-002"}, 32, kC2, "Accepted", 0);
  r.tick();
  check(r.outcomes.size() == 1 && r.outcomes[0].tx_time_us() == 0, "no publisher + time 0: valid time 0");
}

std::vector<std::string> run_frame0(bool before_tick0, double latency_ms, double jitter_ms) {
  DatalinkConfig cfg;
  LinkProfile p = clean_profile();
  p.latency_ms = latency_ms;
  p.jitter_ms = jitter_ms;
  p.ge = {0.05, 0.3, 0.0, 0.5};
  cfg.profiles["clean"] = p;
  Rig r(pair_ents(), cfg, nullptr, 11);
  auto send0 = [&] {
    for (int i = 0; i < 20; ++i) {
      r.tx("uav-001", {"uav-002"}, 32, kC2, "Accepted", 0);
      r.tx("uav-002", {"uav-001"}, 32, kC2, "Accepted", 0);
    }
  };
  if (before_tick0) send0();
  r.tick();
  if (!before_tick0) send0();
  for (int k = 1; k < 12; ++k) {
    const std::uint64_t t = (r.frame - 1) * r.dt_us;
    if (k < 5) r.tx("uav-001", {"uav-002"}, 32, kC2, "Executing", t);
    r.tick();
  }
  std::vector<std::string> out;
  for (const auto& [key, env] : r.rx)
    out.push_back(key + " " + std::to_string(env.header().seq()) + " " + std::to_string(env.rx_time_us()));
  for (const auto& o : r.outcomes)
    out.push_back(o.src() + ">" + o.dst() + " " + std::to_string(o.seq()) + " " + std::to_string(o.reason()) + " " +
                  std::to_string(o.tx_time_us()) + " " + std::to_string(o.rx_time_us()));
  return out;
}

void tc026() {
  // 지연 0이면 틱 0에서 처리될 때 rx_time이 달라지므로 도착 경쟁이 그대로 드러난다
  for (const auto& [latency, jitter] : {std::pair{30.0, 8.0}, std::pair{0.0, 0.0}}) {
    const auto a = run_frame0(true, latency, jitter), b = run_frame0(true, latency, jitter);
    const auto c = run_frame0(false, latency, jitter);
    check(!a.empty(), "trace not empty");
    check(a == b, "same input, same output");
    // 틱 0은 기다리지 않으므로 프레임 0 송신은 틱 0보다 먼저도 뒤에도 올 수 있다. 결과는 같아야 한다 (DEC-039)
    check(a == c, "frame 0 tx before or after tick 0: same output");
  }
}

// ---- TC-LNK-027~029: GCS Heartbeat (DEC-078, REQ-LNK-003) ----
const char* const kHbSuffix = "/rx/c2/GcsHeartbeat";

DatalinkConfig hb_cfg(double hz) {
  DatalinkConfig cfg;
  cfg.heartbeat_hz = hz;
  return cfg;
}

std::vector<const v1::LinkEnvelope*> beats_of(const Rig& r, const std::string& uav) {
  std::vector<const v1::LinkEnvelope*> v;
  const std::string key = "swarm/" + uav + kHbSuffix;
  for (const auto& [k, env] : r.rx)
    if (k == key) v.push_back(&env);
  return v;
}

void tc027() {
  check(DatalinkConfig{}.heartbeat_hz == 1.0, "default 1 Hz");
  // gcs-02를 먼저 선언해도 첫 GCS는 ID 정렬로 gcs-01이다
  std::vector<Ent> ents = {{"gcs-02", v1::ENTITY_KIND_GCS},
                           {"gcs-01", v1::ENTITY_KIND_GCS},
                           {"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0},
                           {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 2000.0, 1000.0, "clean", true, "gcs-02"},
                           {"uav-003", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 3000.0, 1000.0, "clean", true, "gcs-99"},
                           {"tgt-001", v1::ENTITY_KIND_GROUND_TARGET, v1::SIDE_BLUE, 1000.0, 0.0, ""}};
  Rig r(ents, hb_cfg(2.0));
  std::size_t tx_seen = 0;
  r.subs.push_back(r.bus.subscribe("swarm/*/tx/**", [&](const Sample&) { ++tx_seen; }));
  for (int k = 0; k < 75; ++k) r.tick();  // DEC-136: 2 Hz(500 ms) 3개 창(0~1480 ms) 동안 분산 대상까지 3회 확인

  const auto a = beats_of(r, "uav-001"), b = beats_of(r, "uav-002");
  check(a.size() == 3 && b.size() == 3, "2 Hz: 3 beats per vehicle in 3 windows");
  check(beats_of(r, "uav-003").empty(), "unknown controlling_gcs: no beat");
  check(beats_of(r, "tgt-001").empty() && beats_of(r, "gcs-01").empty(), "only vehicles receive");
  check(r.rx.size() == 6 && r.outcomes.size() == 6, "one rx and one outcome per beat");
  check(r.count(v1::DROP_REASON_NONE) == 6, "all delivered");
  check(tx_seen == 0, "not published on tx");
  for (std::size_t i = 0; i < a.size() && a.size() == 3; ++i) {
    const std::uint64_t t = i * 500000;
    check(a[i]->header().source() == "gcs-01", "first GCS by sorted id");
    check(a[i]->iface() == v1::L1_INTERFACE_C2 && a[i]->msg_type() == "swarm.v1.GcsHeartbeat", "iface and msg_type");
    check(a[i]->rx_time_us() == t && a[i]->header().sim_time_us() == t, "bound to tick time");
    v1::GcsHeartbeat beat;
    check(beat.ParseFromString(a[i]->payload()), "payload parses");
    check(beat.sequence() == i + 1 && beat.header().source() == "gcs-01", "sequence from 1");
  }
  if (b.size() == 3) {
    check(b[0]->header().source() == "gcs-02", "controlling_gcs");
    for (std::size_t i = 0; i < b.size(); ++i) {
      const std::uint64_t t = i * 500000 + 240000;  // 슬롯 floor(1 * 25 / 2) = 12 (240 ms)
      check(b[i]->rx_time_us() == t && b[i]->header().sim_time_us() == t, "second vehicle phase offset");
    }
  }
  // 송신 개수 장벽은 rx 쪽만 센다 (DEC-044)
  check(!r.dones.empty() && r.dones.back().sent_count().at("uav-001") == 3, "beats counted in rx sent_count");

  // 틱 시각이 되돌아가면(Reset) 번호를 1부터 다시 시작한다
  r.rx.clear();
  r.frame = 0;
  r.tick();
  const auto again = beats_of(r, "uav-001");
  v1::GcsHeartbeat beat;
  check(again.size() == 1 && beat.ParseFromString(again[0]->payload()) && beat.sequence() == 1, "sequence restarts on reset");

  Rig off(ents, hb_cfg(0.0));
  for (int k = 0; k <= 50; ++k) off.tick();
  check(off.rx.empty() && off.outcomes.empty(), "0 Hz: off");
}

void tc028() {
  Rig r({{"gcs-01", v1::ENTITY_KIND_GCS},
         {"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 2000.0}},
        hb_cfg(50.0));  // dt 20 ms: 틱마다 발생
  // 한 틱을 돌리고 uav-001 쪽 사유를 돌려준다. uav-002는 항상 전달되어야 한다
  auto step = [&](const char* label) {
    r.rx.clear();
    r.outcomes.clear();
    r.tick();
    v1::DropReason reason = static_cast<v1::DropReason>(-1);
    for (const auto& o : r.outcomes) {
      if (o.dst() == "uav-001") reason = o.reason();
      if (o.dst() == "uav-002") check(o.reason() == v1::DROP_REASON_NONE, label);
    }
    check(beats_of(r, "uav-002").size() == 1, label);
    check(beats_of(r, "uav-001").size() == (reason == v1::DROP_REASON_NONE ? 1u : 0u), label);
    return reason;
  };
  auto expect_outage = [&](v1::DropReason want, const char* label) {
    check(step(label) == want, label);
    check(step(label) == want, label);
  };
  auto last_seq = [&] {
    v1::GcsHeartbeat beat;
    const auto v = beats_of(r, "uav-001");
    return v.empty() || !beat.ParseFromString(v[0]->payload()) ? 0u : beat.sequence();
  };

  check(step("baseline") == v1::DROP_REASON_NONE, "baseline delivered");
  const std::uint32_t before = last_seq();

  r.fault("uav-001", v1::FAULT_KIND_GCS_LINK_CUT);
  expect_outage(v1::DROP_REASON_FAULT_INJECTED, "GCS_LINK_CUT stops beats");
  r.fault("uav-001", v1::FAULT_KIND_GCS_LINK_CUT, 0.0, true);
  check(step("GCS_LINK_CUT cleared") == v1::DROP_REASON_NONE, "GCS_LINK_CUT clear resumes");
  check(last_seq() == before + 3, "sequence advances through outage");

  r.fault("uav-001", v1::FAULT_KIND_LINK_CUT);
  expect_outage(v1::DROP_REASON_FAULT_INJECTED, "LINK_CUT stops beats");
  r.fault("uav-001", v1::FAULT_KIND_LINK_CUT, 0.0, true);
  check(step("LINK_CUT cleared") == v1::DROP_REASON_NONE, "LINK_CUT clear resumes");

  r.jam("jam-01", 1000.0, 200.0, true);
  expect_outage(v1::DROP_REASON_JAMMED, "jam zone stops beats");
  r.jam("jam-01", 1000.0, 200.0, false);
  check(step("jam cleared") == v1::DROP_REASON_NONE, "jam clear resumes");

  r.ent("uav-001").north_m = 30000.0;
  r.truth();
  expect_outage(v1::DROP_REASON_OUT_OF_RANGE, "out of range stops beats");
  r.ent("uav-001").north_m = 1000.0;
  r.truth();
  check(step("back in range") == v1::DROP_REASON_NONE, "back in range resumes");

  r.ent("uav-001").alive = false;
  r.truth();
  expect_outage(v1::DROP_REASON_NODE_DEAD, "dead vehicle gets no beats");
}

std::vector<std::string> run_heartbeat(std::uint64_t seed, std::size_t& violations) {
  DatalinkConfig cfg = hb_cfg(10.0);
  LinkProfile p = clean_profile();
  p.latency_ms = 5.0;
  p.jitter_ms = 3.0;
  p.ge = {0.1, 0.3, 0.0, 0.5};
  p.bandwidth_bps = 200000.0;
  p.bucket_bytes = 2000;
  cfg.profiles["clean"] = p;
  Rig r({{"gcs-01", v1::ENTITY_KIND_GCS},
         {"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 2000.0}},
        cfg, nullptr, seed);
  for (int k = 0; k < 200; ++k) {
    const std::uint64_t t_k = r.frame * r.dt_us;
    const std::size_t rx0 = r.rx.size();
    r.tick();
    for (std::size_t i = rx0; i < r.rx.size(); ++i)
      if (r.rx[i].second.rx_time_us() < t_k) ++violations;
    r.tx("gcs-01", {"uav-001"}, 32, keys::Iface::C2, "TaskCommand", t_k);
  }
  check(r.dones.size() == 200, "FrameDone every tick");
  check(!beats_of(r, "uav-001").empty(), "beats delivered");
  check(r.count(v1::DROP_REASON_BURST_LOSS) > 0, "channel loss applies to beats");
  std::vector<std::string> out;
  for (const auto& [key, env] : r.rx)
    out.push_back(key + " " + std::to_string(env.header().seq()) + " " + std::to_string(env.rx_time_us()));
  for (const auto& o : r.outcomes)
    out.push_back(o.src() + ">" + o.dst() + " " + o.msg_type() + " " + std::to_string(o.seq()) + " " +
                  std::to_string(o.reason()) + " " + std::to_string(o.tx_time_us()) + " " + std::to_string(o.rx_time_us()));
  return out;
}

void tc029() {
  std::size_t violations = 0;
  const auto a = run_heartbeat(21, violations), b = run_heartbeat(21, violations), c = run_heartbeat(22, violations);
  check(!a.empty(), "trace not empty");
  check(a == b, "same seed, same rx and outcome");
  check(a != c, "different seed differs");
  check(violations == 0, "lockstep rx_time >= T_k");
}

// ---- TC-LNK-030~031: link/state 프레임 분산 (DEC-084) ----
std::vector<Ent> grid_ents(int n) {
  std::vector<Ent> v;
  char id[16];
  for (int i = 0; i < n; ++i) {
    std::snprintf(id, sizeof id, "uav-%03d", i + 1);
    v.push_back({id, v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 200.0 * i});
  }
  return v;
}

struct StateRun {
  std::map<std::pair<std::string, std::string>, std::map<std::uint64_t, int>> per_window;  // 쌍 → 창 → 건수
  std::map<std::uint64_t, std::size_t> per_tick;                                         // 틱 시각 → 건수
  bool stamped = true;  // 헤더 시각 = 낸 틱 시각
};

// n대, 주기 period_s, dt dt_us로 ticks틱 돌린다. hook(k, r)로 중간에 상태를 바꾼다
template <class Hook>
StateRun run_states(int n, double period_s, std::uint32_t dt_us, int ticks, Hook hook) {
  DatalinkConfig cfg;
  cfg.state_period_s = period_s;
  Rig r(grid_ents(n), cfg);
  r.dt_us = dt_us;
  StateRun out;
  const auto period_us = static_cast<std::uint64_t>(std::llround(period_s * 1e6));
  for (int k = 0; k < ticks; ++k) {
    hook(k, r);
    const std::uint64_t t = r.frame * r.dt_us;
    r.states.clear();
    r.tick();
    out.per_tick[t] = r.states.size();
    for (const auto& s : r.states) {
      out.stamped = out.stamped && s.header().sim_time_us() == t;
      ++out.per_window[{s.a(), s.b()}][t / period_us];
    }
  }
  return out;
}

void tc030() {
  const auto no_hook = [](int, Rig&) {};
  // 30대 = 435쌍, 0.5 s / 20 ms = 25슬롯: 창마다 쌍별 1건, 틱당 최대 ceil(435/25) = 18.
  // Rig는 주기 1.0 s를 끔으로 바꾸므로(다른 시험 편의) 0.5 s로 본다
  for (const auto& [dt, limit] : {std::pair{20000u, 18u}, std::pair{30000u, 28u}}) {  // 30 ms: 16슬롯
    const StateRun s = run_states(30, 0.5, dt, static_cast<int>(1500000 / dt), no_hook);
    check(s.per_window.size() == 435, "all pairs published");
    bool once = true;
    for (const auto& [pair, w] : s.per_window) {
      once = once && w.size() == 3;
      for (const auto& [win, c] : w) once = once && c == 1;
    }
    check(once, "exactly one state per pair per period");
    std::size_t mx = 0;
    for (const auto& [t, c] : s.per_tick) mx = std::max(mx, c);
    check(mx <= limit, "max per tick ~ total / ticks per period");
    check(s.stamped, "header time = publishing tick");
  }
  // 주기가 틱보다 짧으면 틱마다 전 쌍
  {
    const StateRun s = run_states(4, 0.01, 20000, 5, no_hook);
    bool all = true;
    for (const auto& [t, c] : s.per_tick) all = all && c == 6;
    check(all, "period < dt: all pairs every tick");
  }
  // 0.25 s / 20 ms(12.5): 나누어떨어지지 않아도 창마다 1건
  {
    const StateRun s = run_states(10, 0.25, 20000, 100, no_hook);
    bool once = true;
    for (const auto& [pair, w] : s.per_window)
      for (const auto& [win, c] : w) once = once && c == 1;
    check(once && s.per_window.size() == 45, "non-divisible period: one per window");
  }
  // 스폰: 창 중간에 생긴 쌍은 다음 창부터, 사망: DOWN으로 계속
  {
    const StateRun s = run_states(5, 0.5, 20000, 150, [](int k, Rig& r) {
      if (k == 70) r.ents.push_back({"uav-099", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 500.0});  // 1.4 s, 창 2
      if (k == 20) r.ent("uav-002").alive = false;
    });
    const auto sp = s.per_window.find({"uav-001", "uav-099"});
    check(sp != s.per_window.end() && sp->second.size() == 3 && sp->second.begin()->first == 3,
          "spawned pair from next window");
    const auto dead = s.per_window.find({"uav-001", "uav-002"});
    check(dead != s.per_window.end() && dead->second.size() == 6, "dead pair still published each window");
  }
  // 틱 건너뜀: 남은 쌍은 다음 틱에 한 번 내고 새 창을 시작한다
  {
    DatalinkConfig cfg;
    cfg.state_period_s = 0.5;
    Rig r(grid_ents(10), cfg);
    for (int k = 0; k < 10; ++k) r.tick();  // 0~180 ms
    const std::size_t first = r.states.size();
    r.frame = 115;  // 2.3 s로 건너뜀
    r.tick();
    std::map<std::pair<std::string, std::string>, int> c;
    for (const auto& s : r.states) ++c[{s.a(), s.b()}];
    bool ok = c.size() == 45;
    for (const auto& [p, n] : c) ok = ok && (n == 1 || n == 2);
    check(first < 45 && ok, "skipped ticks: leftovers flushed once, new window started");
  }
}

std::vector<std::string> state_bytes(std::uint64_t seed) {
  DatalinkConfig cfg;
  cfg.state_period_s = 0.5;
  std::vector<std::string> out;
  Rig r(grid_ents(12), cfg, nullptr, seed);
  auto sub = r.bus.subscribe("link/state/**", [&](const Sample& s) {
    out.push_back(s.key + std::string(reinterpret_cast<const char*>(s.payload.data()), s.payload.size()));
  });
  for (int k = 0; k < 120; ++k) {
    r.ent("uav-003").north_m = 400.0 + 300.0 * k;  // 멀어지며 상태가 바뀐다
    if (k == 30) r.jam("jam-01", 2000.0, 300.0, true);
    if (k % 3 == 0) r.tx("uav-001", {"uav-002", "uav-003"}, 32, keys::Iface::P2P, "PeerStatus", r.frame * r.dt_us);
    r.tick();
  }
  return out;
}

void tc031() {
  const auto a = state_bytes(3), b = state_bytes(3);
  check(a.size() > 66 * 4, "states published");
  check(a == b, "same input: identical link/state bytes");
}

// ---- TC-LNK-032: link/state 비용 절감(IMP-LNK-026) 후에도 값이 같다 ----
// 쌍 계획의 Node 포인터, string_view 프로파일·채널 조회, 재사용 LinkState가 값을 바꾸지 않는지 본다
void tc032() {
  // (1) 미등록 프로파일은 default와 같은 값이고 경고는 한 번
  {
    std::vector<std::string> logs;
    DatalinkConfig cfg;
    cfg.state_period_s = 0.5;
    cfg.log = [&](const std::string& m) { logs.push_back(m); };
    Rig r({{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 3000.0, 1000.0, "nope"},
           {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 3000.0, 1000.0, "default"},
           {"uav-003", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 0.0, 1000.0, "default"}},
          cfg);
    for (int k = 0; k < 60; ++k) r.tick();
    const v1::LinkState* a = nullptr;
    const v1::LinkState* b = nullptr;
    for (const auto& st : r.states) {
      if (st.a() == "uav-001" && st.b() == "uav-003") a = &st;
      if (st.a() == "uav-002" && st.b() == "uav-003") b = &st;
    }
    check(a && b && a->snr_db() == b->snr_db() && a->state() == b->state() && a->los() == b->los(),
          "unknown profile = default values");
    check(std::count_if(logs.begin(), logs.end(),
                        [](const std::string& m) { return m.find("unknown link profile 'nope'") != std::string::npos; }) == 1,
          "unknown profile warned once");
  }
  // (2) 재사용 LinkState: 앞 쌍의 값이 다음 쌍에 남지 않는다. 재밍 쌍 다음 정상 쌍, 손실 집계 쌍 다음 무송신 쌍
  {
    DatalinkConfig cfg;
    cfg.state_period_s = 0.5;
    Rig r(grid_ents(4), cfg);  // 0, 200, 400, 600 m
    r.jam("jam-01", 0.0, 50.0, true);  // uav-001만 재밍
    for (int k = 0; k < 25; ++k) {
      r.tx("uav-002", {"uav-003"}, 32, keys::Iface::P2P, "PeerStatus", r.frame * r.dt_us);
      r.tick();
    }
    std::map<std::pair<std::string, std::string>, v1::LinkState> last;
    for (const auto& st : r.states) last[{st.a(), st.b()}] = st;
    check(last.size() == 6, "all 6 pairs published");
    check(last[{"uav-001", "uav-002"}].jammed() && last[{"uav-001", "uav-002"}].state() == v1::LINK_STATE_KIND_DOWN,
          "jammed pair DOWN");
    check(!last[{"uav-002", "uav-003"}].jammed() && last[{"uav-002", "uav-003"}].state() == v1::LINK_STATE_KIND_UP,
          "next pair not jammed");
    check(!last[{"uav-002", "uav-004"}].jammed() && last[{"uav-002", "uav-004"}].loss_rate() == 0.0,
          "no stale loss/jam");
    for (const auto& st : r.states) {
      v1::LinkState fresh;
      check(fresh.ParseFromString(st.SerializeAsString()), "parse");
      check(fresh.SerializeAsString() == st.SerializeAsString(), "round trip");
    }
    // 채널 통계는 방향별 채널을 합치고 낸 뒤 비운다(string_view 쌍 조회)
    std::uint64_t seen = 0;
    for (const auto& o : r.outcomes)
      if (o.src() == "uav-002" && o.dst() == "uav-003") ++seen;
    check(seen >= 20, "outcomes uav-002 -> uav-003");
  }
  // (3) 창 중간 재적재: 이전 계획(이전 Node 포인터)을 쓰지 않고 새 엔티티 쌍만 낸다
  {
    DatalinkConfig cfg;
    cfg.state_period_s = 0.5;
    Rig r(grid_ents(6), cfg);
    for (int k = 0; k < 30; ++k) r.tick();  // 창 1의 슬롯 5
    v1::Scenario sc;
    sc.set_name("reload");
    r.ents.clear();
    for (const char* id : {"uav-101", "uav-102", "uav-103"}) {
      r.ents.push_back({id, v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 100.0 * r.ents.size()});
      auto* e = sc.add_entities();
      e->set_id(id);
      e->set_kind(v1::ENTITY_KIND_UAV);
      e->set_link_profile("clean");
    }
    r.dl->load(sc);
    r.states.clear();
    for (int k = 0; k < 50; ++k) r.tick();
    std::map<std::pair<std::string, std::string>, int> n;
    for (const auto& st : r.states) ++n[{st.a(), st.b()}];
    check(n.size() == 3, "only new pairs after reload");
    bool ok = true;
    for (const auto& [p, c] : n) ok = ok && p.first.rfind("uav-10", 0) == 0 && c >= 1 && c <= 3;
    check(ok, "new pairs once per window");
  }
}

// ---- TC-LNK-033~035: 링크별 송신 순서 (DEC-102) ----
struct RxRec {
  std::string key;
  std::uint32_t seq;
  std::uint64_t rx_us;
  std::uint64_t tick_us;  // 이 rx를 낸 틱의 시각
};

struct OrderRun {
  std::vector<RxRec> rx;
  int clamped = 0;  // 직전 rx와 같은 시각으로 묶인 건(짧은 표본이 뒤에 온 경우)
};

// uav-001이 틱마다 dst별로 n건씩 보낸다. jitter가 커서 뒤 메시지의 지연 표본이 더 짧은 경우가 자주 생긴다
OrderRun run_order(v1::RunMode mode, const std::vector<std::string>& dsts, int per_tick, std::size_t max_routes = 0,
                   double bandwidth_bps = 0.0, bool c2_too = false, std::uint64_t seed = 5) {
  DatalinkConfig cfg;
  LinkProfile jit = clean_profile();
  jit.latency_ms = 30.0;
  jit.jitter_ms = 25.0;
  jit.bandwidth_bps = bandwidth_bps;
  jit.bucket_bytes = 400;
  jit.queue_len = 1000;
  cfg.profiles["jit"] = jit;
  if (max_routes) cfg.max_routes_per_tick = max_routes;
  Rig r({{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 0.0, 1000.0, "jit"},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 500.0, 1000.0, "jit"},
         {"uav-003", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 900.0, 1000.0, "jit"}},
        cfg, nullptr, seed);
  OrderRun o;
  for (int k = 0; k < 200; ++k) {  // 100틱 송신 뒤 이월·전송 중인 것을 모두 낸다
    if (k < 100)
      for (int i = 0; i < per_tick; ++i) {
        r.tx("uav-001", dsts, 32, keys::Iface::P2P, "PeerStatus", r.frame * r.dt_us);
        if (c2_too) r.tx("uav-001", dsts, 32, keys::Iface::C2, "PeerStatus", r.frame * r.dt_us);
      }
    const std::uint64_t t = r.frame * r.dt_us;
    const std::size_t before = r.rx.size();
    r.tick(mode);
    for (std::size_t i = before; i < r.rx.size(); ++i)
      o.rx.push_back({r.rx[i].first, r.rx[i].second.header().seq(), r.rx[i].second.rx_time_us(), t});
  }
  return o;
}

// 키(= 수신, 인터페이스, 메시지)별로 발행 순서의 seq가 늘고(대역폭 폭주로 버린 건은 빠질 수 있다) rx_time이 줄지 않는지
bool in_order(OrderRun& o, std::size_t& n) {
  std::map<std::string, std::pair<std::uint32_t, std::uint64_t>> last;
  n = 0;
  for (const auto& x : o.rx) {
    auto it = last.find(x.key);
    if (it != last.end()) {
      if (x.seq <= it->second.first || x.rx_us < it->second.second) return false;
      o.clamped += x.rx_us == it->second.second;
    }
    last[x.key] = {x.seq, x.rx_us};
    ++n;
  }
  return true;
}

bool rx_not_before_tick(const OrderRun& o) {
  return std::all_of(o.rx.begin(), o.rx.end(), [](const RxRec& x) { return x.rx_us >= x.tick_us; });
}

void tc033() {
  // realtime: rx_time = 도착 시각. 짧은 표본이 뒤에 와도 직전 rx보다 앞서지 않는다
  {
    OrderRun o = run_order(v1::RUN_MODE_REALTIME, {"uav-002"}, 3);
    std::size_t n = 0;
    check(in_order(o, n) && n == 300, "realtime: same link delivered in send order");
    check(o.clamped > 10, "realtime: shorter later samples exercised (clamped to previous rx)");
  }
  // lockstep: 발행 순서와 rx_time이 송신 순서, DEC-054(rx_time >= T_k)
  {
    OrderRun o = run_order(v1::RUN_MODE_LOCKSTEP, {"uav-002"}, 3);
    std::size_t n = 0;
    check(in_order(o, n) && n == 300, "lockstep: same link delivered in send order");
    check(rx_not_before_tick(o), "lockstep: rx_time >= T_k (DEC-054)");
  }
  // 같은 입력 2회는 같다 (DEC-005)
  {
    const OrderRun a = run_order(v1::RUN_MODE_LOCKSTEP, {"uav-002"}, 3), b = run_order(v1::RUN_MODE_LOCKSTEP, {"uav-002"}, 3);
    bool same = a.rx.size() == b.rx.size();
    for (std::size_t i = 0; same && i < a.rx.size(); ++i)
      same = a.rx[i].key == b.rx[i].key && a.rx[i].seq == b.rx[i].seq && a.rx[i].rx_us == b.rx[i].rx_us;
    check(same, "deterministic");
  }
}

void tc034() {
  // 서로 다른 링크는 서로 막지 않는다
  // (1) 수신자가 다르면: uav-003 링크의 rx는 uav-002 링크 송신이 있어도 없어도 같다
  {
    const OrderRun only = run_order(v1::RUN_MODE_REALTIME, {"uav-003"}, 3);
    const OrderRun both = run_order(v1::RUN_MODE_REALTIME, {"uav-002", "uav-003"}, 3);
    std::vector<std::uint64_t> a, b;
    for (const auto& x : only.rx) a.push_back(x.rx_us);
    for (const auto& x : both.rx)
      if (x.key.find("/uav-003/") != std::string::npos) b.push_back(x.rx_us);
    check(a.size() == 300 && a == b, "other receiver's link does not shift rx times");
  }
  // (2) 같은 쌍이라도 인터페이스가 다르면 다른 링크: 각자 순서는 지키고, 서로 앞지를 수는 있다
  {
    OrderRun o = run_order(v1::RUN_MODE_REALTIME, {"uav-002"}, 2, 0, 0.0, true);
    std::size_t n = 0;
    check(in_order(o, n) && n == 400, "p2p and c2 each in order");
    std::map<std::pair<bool, std::uint32_t>, std::uint64_t> rx;
    for (const auto& x : o.rx) rx[{x.key.find("/c2/") != std::string::npos, x.seq}] = x.rx_us;
    int c2_first = 0;
    for (std::uint32_t q = 0; q < 200; ++q) c2_first += rx[{true, q}] < rx[{false, q}];
    check(c2_first > 0, "c2 may overtake p2p (independent links)");
  }
  // (3) 브로드캐스트는 수신자별 링크다
  {
    OrderRun o = run_order(v1::RUN_MODE_REALTIME, {}, 3);
    std::size_t n = 0;
    check(in_order(o, n) && n == 600, "broadcast: each receiver in send order");
  }
}

void tc035() {
  // 이월된 송신에도 같은 규칙: 틱당 처리량 상한(다음 틱으로 넘김)과 대역폭 대기(depart 지연)
  for (const v1::RunMode mode : {v1::RUN_MODE_LOCKSTEP, v1::RUN_MODE_REALTIME}) {
    OrderRun capped = run_order(mode, {"uav-002", "uav-003"}, 3, 4);  // 틱당 6경로 중 4만
    std::size_t n = 0;
    check(in_order(capped, n) && n == 600, "route cap carry-over: in order");
    OrderRun slow = run_order(mode, {"uav-002"}, 3, 0, 40000.0);
    check(in_order(slow, n) && n > 100, "bandwidth wait: in order");
    if (mode == v1::RUN_MODE_LOCKSTEP)
      check(rx_not_before_tick(capped) && rx_not_before_tick(slow), "carry-over: rx_time >= T_k (DEC-054)");
  }
}

// ---- TC-LNK-036: 재머 소유 기체 수신 면제 (DEC-107) ----
struct SelfJamRun {
  std::vector<int> reasons;
  std::vector<std::string> states;  // 키 + 바이트
};

SelfJamRun run_self_jam(bool checks) {
  DatalinkConfig cfg;
  cfg.state_period_s = 0.5;
  Rig r({{"gcs-01", v1::ENTITY_KIND_GCS, v1::SIDE_BLUE, 0.0, 50.0},
         {"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 5000.0},
         {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 5500.0},
         {"uav-003", v1::ENTITY_KIND_UAV, v1::SIDE_RED, 5200.0}},
        cfg);
  SelfJamRun out;
  auto sub = r.bus.subscribe("link/state/**", [&](const Sample& smp) {
    out.states.push_back(smp.key + std::string(reinterpret_cast<const char*>(smp.payload.data()), smp.payload.size()));
  });
  auto count = [&](const std::string& src, const std::string& dst, v1::DropReason want) {
    int n = 0;
    for (int i = 0; i < 10; ++i) {
      const v1::DropReason got = r.send_one(src, dst);
      out.reasons.push_back(got);
      n += got == want;
    }
    return n == 10;
  };
  auto last_state = [&](const std::string& a, const std::string& b) {
    v1::LinkState found;
    for (const auto& st : r.states)
      if (st.a() == a && st.b() == b) found = st;
    return found;
  };
  r.tick();
  // (1) uav-001이 자기 영역(5000 m, 반경 2000 m) 안. uav-002·uav-003(적)도 같은 영역 안
  r.jam("uav-001", 5000.0, 2000.0, true);
  const bool own_c2 = count("gcs-01", "uav-001", v1::DROP_REASON_NONE);
  const bool own_peer = count("uav-002", "uav-001", v1::DROP_REASON_NONE);
  const bool other_c2 = count("gcs-01", "uav-002", v1::DROP_REASON_JAMMED);
  const bool other_peer = count("uav-001", "uav-002", v1::DROP_REASON_JAMMED);
  const bool enemy = count("uav-001", "uav-003", v1::DROP_REASON_JAMMED);
  for (int k = 0; k < 30; ++k) r.tick();
  const v1::LinkState own_link = last_state("gcs-01", "uav-001");
  const v1::LinkState peer_link = last_state("uav-001", "uav-002");
  const bool ps_own = !r.dl->pair_state("gcs-01", "uav-001").jammed && !r.dl->pair_state("uav-001", "gcs-01").jammed;
  const bool ps_peer = r.dl->pair_state("uav-001", "uav-002").jammed;
  // (2) uav-002 소유 영역이 uav-001을 덮는다: 남의 영역이므로 JAMMED
  r.jam("uav-002", 5500.0, 2000.0, true);
  const bool owner_in_other = count("gcs-01", "uav-001", v1::DROP_REASON_JAMMED);
  const bool ps_owner_in_other = r.dl->pair_state("gcs-01", "uav-001").jammed;
  // (3) uav-001 영역을 끄면 uav-002는 자기 영역 안에만 있으므로 수신된다
  r.jam("uav-001", 5000.0, 2000.0, false);
  const bool own_only = count("gcs-01", "uav-002", v1::DROP_REASON_NONE);
  for (int k = 0; k < 30; ++k) r.tick();
  const v1::LinkState after = last_state("gcs-01", "uav-001");
  if (checks) {
    check(own_c2, "owner inside own zone: GCS -> owner delivered");
    check(own_peer, "owner inside own zone: peer -> owner delivered");
    check(other_c2, "other vehicle in same zone: GCS -> it JAMMED");
    check(other_peer, "other vehicle in same zone: owner -> it JAMMED (same side)");
    check(enemy, "enemy vehicle in zone: JAMMED");
    check(!own_link.jammed() && own_link.state() != v1::LINK_STATE_KIND_DOWN, "link/state gcs-owner not jammed");
    check(peer_link.jammed() && peer_link.state() == v1::LINK_STATE_KIND_DOWN, "link/state owner-other jammed");
    check(ps_own && ps_peer, "pair_state jammed per end, owner exempt");
    check(owner_in_other && ps_owner_in_other, "owner inside another's zone: JAMMED");
    check(own_only, "vehicle only inside its own zone: delivered");
    check(after.jammed(), "link/state jammed by other's zone");
  }
  return out;
}

void tc036() {
  const SelfJamRun a = run_self_jam(true);
  const SelfJamRun b = run_self_jam(false);
  check(a.reasons == b.reasons && a.states == b.states && !a.states.empty(), "deterministic");
}

// ---- TC-LNK-037: RawDemLoader + GridTerrain DEM LOS (DEC-053) ----
void tc037() {
  namespace fs = std::filesystem;
  const fs::path dir = fs::temp_directory_path() / "swarm_lnk_tc037_dem";
  std::error_code ec;
  fs::create_directories(dir, ec);
  const fs::path raw_path = dir / "ridge.raw";
  const fs::path hdr_path = dir / "ridge.json";
  struct Cleanup {
    fs::path p;
    ~Cleanup() {
      std::error_code e;
      fs::remove_all(p, e);
    }
  } cleanup{dir};

  // 11x5 격자: lat [36.99..37.09] (dlat=0.01), lon [127.48..127.52] (dlon=0.01)
  // 중앙 행(r=5, lat=37.04, 북쪽 약 4.44 km)에 2000 m 산능선을 둔다
  constexpr std::size_t rows = 11, cols = 5;
  {
    std::ofstream rf(raw_path, std::ios::binary);
    check(static_cast<bool>(rf), "open temp DEM raw file");
    for (std::size_t r = 0; r < rows; ++r) {
      const std::int16_t h = (r == 5) ? 2000 : 0;
      const unsigned char lo = static_cast<unsigned char>(static_cast<std::uint16_t>(h) & 0xffu);
      const unsigned char hi = static_cast<unsigned char>((static_cast<std::uint16_t>(h) >> 8) & 0xffu);
      for (std::size_t c = 0; c < cols; ++c) {
        rf.put(static_cast<char>(lo));
        rf.put(static_cast<char>(hi));
      }
    }
  }
  {
    std::ofstream hf(hdr_path, std::ios::binary);
    check(static_cast<bool>(hf), "open temp DEM json header");
    hf << R"({
  "format": "swarm-dem-grid",
  "version": 1,
  "data_file": "ridge.raw",
  "sample_type": "int16",
  "byte_order": "little",
  "row_order": "south_to_north",
  "rows": 11,
  "cols": 5,
  "lat0_deg": 36.99,
  "lon0_deg": 127.48,
  "dlat_deg": 0.01,
  "dlon_deg": 0.01,
  "units": "m"
})";
  }

  std::unique_ptr<dyn::GridTerrain> dem = dyn::RawDemLoader{}.load(hdr_path);
  check(dem != nullptr, "RawDemLoader loads GridTerrain");
  check_near(dem->elevation_m(37.04, 127.50), 2000.0, 1e-6, "DEM ridge height 2000 m");
  check_near(dem->elevation_m(37.00, 127.50), 0.0, 1e-6, "DEM valley height 0 m");

  // 평지에서는 같은 9 km·500 m 고도에서 가시선이 열린다
  {
    dyn::FlatTerrain flat(0.0);
    Rig rf({{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 0.0, 500.0},
            {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 9000.0, 500.0}},
           {}, &flat);
    rf.tick();
    check(rf.send_one("uav-001", "uav-002") == v1::DROP_REASON_NONE, "flat terrain 500 m: LOS open");
    check(rf.dl->pair_state("uav-001", "uav-002").los, "flat pair_state LOS true");
  }
  // DEM 능선(2000 m)에서는 500 m 고도가 NO_LOS로 차단되고 2500 m로 오르면 통과한다
  {
    Rig rd({{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 0.0, 500.0},
            {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 9000.0, 500.0}},
           {}, dem.get());
    rd.tick();
    check(rd.send_one("uav-001", "uav-002") == v1::DROP_REASON_NO_LOS, "DEM ridge blocks 500 m LOS");
    check(!rd.dl->pair_state("uav-001", "uav-002").los, "DEM pair_state LOS false at 500 m");

    rd.ent("uav-001").alt_m = 2500.0;
    rd.ent("uav-002").alt_m = 2500.0;
    rd.truth();
    check(rd.send_one("uav-001", "uav-002") == v1::DROP_REASON_NONE, "DEM ridge cleared at 2500 m");
    check(rd.dl->pair_state("uav-001", "uav-002").los, "DEM pair_state LOS true at 2500 m");
  }
}

// ---- TC-LNK-038: InjectFault.duration_s 비유한·음수 차단 (DEC-038) ----
void tc038() {
  std::vector<std::string> logs;
  DatalinkConfig cfg;
  cfg.log = [&](const std::string& m) { logs.push_back(m); };
  Rig r({{"gcs-01", v1::ENTITY_KIND_GCS, v1::SIDE_BLUE, 0.0, 50.0},
         {"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0}},
        cfg);
  r.tick();
  check(r.send_one("gcs-01", "uav-001") == v1::DROP_REASON_NONE, "baseline delivered");

  const double bad_vals[] = {std::numeric_limits<double>::quiet_NaN(), std::numeric_limits<double>::infinity(),
                             -std::numeric_limits<double>::infinity(), -0.001, -10.0};
  for (const v1::FaultKind kind : {v1::FAULT_KIND_LINK_CUT, v1::FAULT_KIND_GCS_LINK_CUT}) {
    for (const double d : bad_vals) {
      const std::size_t before_logs = logs.size();
      r.fault("uav-001", kind, d, false);
      check(logs.size() > before_logs, "invalid duration_s logged");
      check(r.send_one("gcs-01", "uav-001") == v1::DROP_REASON_NONE, "invalid duration_s does not cut link");
    }
  }

  // 기존 유효 고장이 있을 때 비유한·음수 InjectFault가 들어와도 기존 고장을 지우지 않는다
  r.fault("uav-001", v1::FAULT_KIND_LINK_CUT, 0.0, false);
  check(r.send_one("gcs-01", "uav-001") == v1::DROP_REASON_FAULT_INJECTED, "valid permanent LINK_CUT active");
  r.fault("uav-001", v1::FAULT_KIND_LINK_CUT, std::numeric_limits<double>::quiet_NaN(), false);
  r.fault("uav-001", v1::FAULT_KIND_LINK_CUT, -1.0, false);
  check(r.send_one("gcs-01", "uav-001") == v1::DROP_REASON_FAULT_INJECTED, "invalid fault preserves existing fault");

  // 정상 해제 및 유한 양수 duration_s 만료는 그대로 동작한다
  r.fault("uav-001", v1::FAULT_KIND_LINK_CUT, 0.0, true);
  check(r.send_one("gcs-01", "uav-001") == v1::DROP_REASON_NONE, "valid clear recovers link");
  r.fault("uav-001", v1::FAULT_KIND_GCS_LINK_CUT, 0.04, false);
  check(r.send_one("gcs-01", "uav-001") == v1::DROP_REASON_FAULT_INJECTED, "valid positive duration cuts link");
  r.tick();
  r.tick();
  check(r.send_one("gcs-01", "uav-001") == v1::DROP_REASON_NONE, "valid positive duration expires");
}

// ---- TC-LNK-039: LinkEnvelope.priority 정렬 및 lockstep 결정성 (IMP-LNK-031) ----
void tc039() {
  // (1) 틱 처리량 상한(max_routes_per_tick=1)에서 같은 tx_time의 고우선순위(0) C2가
  //     먼저 도착하고 사전순도 앞선 저우선순위(10) P2P보다 먼저 라우팅된다
  {
    DatalinkConfig cfg;
    cfg.max_routes_per_tick = 1;
    Rig r({{"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 0.0},
           {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 500.0},
           {"uav-003", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0}},
          cfg);
    r.tick();  // T=0
    const std::uint64_t t0 = 0;
    // uav-001 < uav-002이지만 priority 10 > 0이므로 uav-002의 C2가 먼저 라우팅되어야 한다
    r.tx("uav-001", {"uav-003"}, 32, keys::Iface::P2P, "PeerStatus", t0, 10);
    r.tx("uav-002", {"uav-003"}, 32, keys::Iface::C2, "TaskCommand", t0, 0);
    r.tick();  // T=20 ms: 1건만 라우팅
    check(r.rx.size() == 1, "max_routes_per_tick=1 routes exactly 1 message");
    if (r.rx.size() == 1) {
      check(r.rx[0].second.priority() == 0 && r.rx[0].first.ends_with("/c2/TaskCommand"),
            "priority 0 C2 routed before priority 10 P2P");
    }
    r.tick();  // T=40 ms: 이월된 저우선순위 메시지 라우팅
    check(r.rx.size() == 2, "deferred priority 10 routed on next tick");
    if (r.rx.size() == 2) {
      check(r.rx[1].second.priority() == 10 && r.rx[1].first.ends_with("/p2p/PeerStatus"),
            "second tick delivers priority 10 P2P");
    }
  }

  // (2) 토큰 버킷 혼잡 시 같은 tx_time의 고우선순위(0) 메시지가 먼저 수용되고 저우선순위(5)가 밀린다
  {
    DatalinkConfig cfg;
    LinkProfile tight = clean_profile();
    tight.bandwidth_bps = 8000.0;  // 1000 B/s
    tight.bucket_bytes = 64.0;
    tight.queue_len = 1;  // 대기 1건만 허용
    cfg.profiles["tight"] = tight;
    Rig r({{"gcs-01", v1::ENTITY_KIND_GCS, v1::SIDE_BLUE, 0.0, 50.0, "tight"},
           {"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0, 1000.0, "tight"}},
          cfg);
    r.tick();  // T=0
    // 저우선순위 3건을 먼저 보내고 고우선순위 C2 1건을 마지막에 보낸다(모두 tx_time=0)
    for (int i = 0; i < 3; ++i) r.tx("gcs-01", {"uav-001"}, 200, keys::Iface::P2P, "PeerStatus", 0, 5);
    r.tx("gcs-01", {"uav-001"}, 200, keys::Iface::C2, "TaskCommand", 0, 0);
    for (int k = 0; k < 20; ++k) r.tick();
    bool c2_delivered = false;
    int low_dropped = 0;
    for (const auto& o : r.outcomes) {
      if (o.msg_type() == "swarm.v1.TaskCommand" && o.reason() == v1::DROP_REASON_NONE) c2_delivered = true;
      if (o.msg_type() == "swarm.v1.PeerStatus" && o.reason() == v1::DROP_REASON_QUEUE_OVERFLOW) ++low_dropped;
    }
    check(c2_delivered, "congested bucket admits priority 0 C2 first");
    check(low_dropped >= 2, "excess low-priority messages suffer QUEUE_OVERFLOW");
  }

  // (3) 같은 (src, dst) 전달 순서 및 도착 순서 반전에도 lockstep 결정성 유지
  auto run_prio = [](bool reverse_arrival) {
    DatalinkConfig cfg;
    LinkProfile p = clean_profile();
    p.ge = {0.05, 0.3, 0.0, 0.5};
    cfg.profiles["clean"] = p;
    Rig r({{"gcs-01", v1::ENTITY_KIND_GCS, v1::SIDE_BLUE, 0.0, 50.0},
           {"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0}},
          cfg, nullptr, 42);
    r.tick();  // T=0
    struct Msg {
      keys::Iface iface;
      const char* name;
      std::uint32_t prio;
    };
    std::vector<Msg> msgs = {{keys::Iface::P2P, "LowMsg", 5},
                             {keys::Iface::C2, "HighMsg", 0},
                             {keys::Iface::P2P, "MidMsg", 2}};
    if (reverse_arrival) std::reverse(msgs.begin(), msgs.end());
    for (const auto& m : msgs) r.tx("gcs-01", {"uav-001"}, 32, m.iface, m.name, 0, m.prio);
    r.tick();  // T=20 ms
    std::vector<std::string> trace;
    for (const auto& [k, env] : r.rx)
      trace.push_back(k + ":" + std::to_string(env.priority()) + ":" + std::to_string(env.rx_time_us()));
    for (const auto& o : r.outcomes)
      trace.push_back("O:" + o.msg_type() + ":" + std::to_string(o.reason()) + ":" + std::to_string(o.rx_time_us()));
    return trace;
  };
  const auto a = run_prio(false), b = run_prio(true);
  check(a == b && !a.empty(), "priority ordering is deterministic regardless of arrival order");
  // 지연 0 손실 없음 확인용으로 직접 순서 검증
  {
    Rig r({{"gcs-01", v1::ENTITY_KIND_GCS, v1::SIDE_BLUE, 0.0, 50.0},
           {"uav-001", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 1000.0}});
    r.tick();
    r.tx("gcs-01", {"uav-001"}, 32, keys::Iface::P2P, "LowMsg", 0, 5);
    r.tx("gcs-01", {"uav-001"}, 32, keys::Iface::C2, "HighMsg", 0, 0);
    r.tx("gcs-01", {"uav-001"}, 32, keys::Iface::P2P, "MidMsg", 0, 2);
    r.tick();
    check(r.rx.size() == 3, "all 3 priority messages delivered");
    if (r.rx.size() == 3) {
      check(r.rx[0].second.priority() == 0 && r.rx[1].second.priority() == 2 && r.rx[2].second.priority() == 5,
            "delivered in priority order 0 -> 2 -> 5");
    }
  }
}

// ---- TC-LNK-040: 1 Hz GcsHeartbeat 50프레임 분산 발행 (DEC-136, O-43) ----
struct HbSpreadRun {
  std::map<std::string, std::map<std::uint64_t, int>> per_uav_window;  // uav → 창 → 건수
  std::map<std::string, std::vector<std::uint64_t>> times;             // uav → rx_time_us 목록
  std::map<std::string, std::vector<std::uint32_t>> seqs;              // uav → sequence 목록
  std::map<std::uint64_t, std::size_t> per_tick;                       // 틱 시각 → 해당 틱 발행 수
  std::vector<std::string> trace;                                      // (tick_us, key, seq, rx_us)
  bool stamped = true;                                                 // rx_time_us == sim_time_us == 틱 시각
};

HbSpreadRun run_hb_spread(int n_uav, double hz, std::uint32_t dt_us, int ticks, bool reverse_order = false) {
  InMemoryBus bus;
  HbSpreadRun out;
  std::vector<std::pair<std::string, v1::LinkEnvelope>> tick_rx;
  auto sub = bus.subscribe("swarm/*/rx/**", [&](const Sample& s) {
    tick_rx.emplace_back(s.key, parse<v1::LinkEnvelope>(s));
  });

  DatalinkConfig cfg;
  cfg.state_period_s = 0.0;
  cfg.heartbeat_hz = hz;
  cfg.profiles["clean"] = clean_profile();
  Datalink dl(bus, nullptr, cfg);

  v1::Scenario sc;
  sc.set_name("hb-spread");
  sc.mutable_run()->set_seed(7);
  {
    auto* g = sc.add_entities();
    g->set_id("gcs-01");
    g->set_kind(v1::ENTITY_KIND_GCS);
    g->set_side(v1::SIDE_BLUE);
    g->set_link_profile("clean");
    auto* p = g->mutable_initial()->mutable_position();
    p->set_lat_deg(kLat0);
    p->set_lon_deg(kLon0);
    p->set_alt_m(50.0);
  }
  std::vector<int> idxs;
  idxs.reserve(static_cast<std::size_t>(n_uav));
  for (int i = 0; i < n_uav; ++i) idxs.push_back(i);
  if (reverse_order) std::reverse(idxs.begin(), idxs.end());
  for (const int i : idxs) {
    char id[16];
    std::snprintf(id, sizeof id, "uav-%03d", i + 1);
    auto* e = sc.add_entities();
    e->set_id(id);
    e->set_kind(v1::ENTITY_KIND_UAV);
    e->set_side(v1::SIDE_BLUE);
    e->set_link_profile("clean");
    auto* p = e->mutable_initial()->mutable_position();
    p->set_lat_deg(kLat0 + (50.0 * i) / kMPerDegLat);
    p->set_lon_deg(kLon0);
    p->set_alt_m(1000.0);
  }
  dl.load(sc);

  const auto period_us = std::max<std::uint64_t>(1, static_cast<std::uint64_t>(std::llround(1e6 / hz)));
  for (int k = 0; k < ticks; ++k) {
    const std::uint64_t t = static_cast<std::uint64_t>(k) * dt_us;
    tick_rx.clear();
    v1::ClockTick ct;
    ct.set_frame(static_cast<std::uint64_t>(k));
    ct.set_sim_time_us(t);
    ct.set_dt_us(dt_us);
    ct.set_mode(v1::RUN_MODE_LOCKSTEP);
    put(bus, std::string(keys::kClockTick), ct);

    std::size_t hb_in_tick = 0;
    for (const auto& [key, env] : tick_rx) {
      if (env.msg_type() != "swarm.v1.GcsHeartbeat") continue;
      ++hb_in_tick;
      const std::string_view kv(key);
      constexpr std::string_view kPref = "swarm/";
      const auto sl = kv.find('/', kPref.size());
      const std::string uav(kv.substr(kPref.size(), sl - kPref.size()));
      v1::GcsHeartbeat beat;
      check(beat.ParseFromString(env.payload()), "GcsHeartbeat payload parses");
      out.stamped = out.stamped && env.rx_time_us() == t && env.header().sim_time_us() == t;
      ++out.per_uav_window[uav][t / period_us];
      out.times[uav].push_back(env.rx_time_us());
      out.seqs[uav].push_back(beat.sequence());
      out.trace.push_back(std::to_string(t) + "|" + key + "|" + std::to_string(beat.sequence()) + "|" +
                          std::to_string(env.rx_time_us()));
    }
    out.per_tick[t] = hb_in_tick;
  }
  return out;
}

void tc040() {
  // (1) 100대, 1 Hz 기본 주기, dt=20 ms (50프레임): 3초(150틱) 동안 창마다 UAV당 정확히 1회, 피크 <= ceil(100/50)=2
  {
    const HbSpreadRun r = run_hb_spread(100, 1.0, 20000, 150);
    check(r.per_uav_window.size() == 100, "100 UAVs all received GcsHeartbeat");
    bool once_per_window = true;
    bool periodic_1s = true;
    bool seq_ok = true;
    for (const auto& [uav, wins] : r.per_uav_window) {
      once_per_window = once_per_window && wins.size() == 3;
      for (const auto& [w, cnt] : wins) once_per_window = once_per_window && cnt == 1;
      const auto& ts = r.times.at(uav);
      if (ts.size() == 3) {
        periodic_1s = periodic_1s && (ts[1] - ts[0] == 1000000) && (ts[2] - ts[1] == 1000000);
      } else {
        periodic_1s = false;
      }
      const auto& sq = r.seqs.at(uav);
      seq_ok = seq_ok && sq.size() == 3 && sq[0] == 1 && sq[1] == 2 && sq[2] == 3;
    }
    check(once_per_window, "100 UAVs: exactly 1 heartbeat per UAV per 1s window");
    check(periodic_1s, "100 UAVs: exact 1s interval per UAV");
    check(seq_ok, "100 UAVs: sequence 1, 2, 3 per UAV");
    check(r.stamped, "100 UAVs: rx_time_us and header sim_time_us match publishing tick");
    std::size_t peak = 0;
    for (const auto& [t, c] : r.per_tick) peak = std::max(peak, c);
    check(peak <= 2 && peak > 0, "100 UAVs / 50 frames: peak per tick <= ceil(100/50) = 2");
  }

  // (2) 비배수 기체 수(53대 -> ceil(53/50)=2, 12대 -> ceil(12/50)=1) 및 비정수 틱 간격(dt=30 ms, 33슬롯, 50대 -> ceil(50/33)=2)
  for (const auto& [n_uav, dt_us, ticks, windows, peak_lim] :
       {std::tuple{53, 20000u, 100, std::size_t{2}, std::size_t{2}},
        std::tuple{12, 20000u, 100, std::size_t{2}, std::size_t{1}},
        std::tuple{50, 30000u, 100, std::size_t{3}, std::size_t{2}}}) {
    const HbSpreadRun r = run_hb_spread(n_uav, 1.0, dt_us, ticks);
    check(r.per_uav_window.size() == static_cast<std::size_t>(n_uav), "all UAVs received heartbeats");
    bool once = true;
    for (const auto& [uav, wins] : r.per_uav_window) {
      once = once && wins.size() == windows;
      for (const auto& [w, cnt] : wins) once = once && cnt == 1;
    }
    check(once, "exactly 1 heartbeat per UAV per window");
    std::size_t peak = 0;
    for (const auto& [t, c] : r.per_tick) peak = std::max(peak, c);
    check(peak <= peak_lim && peak > 0, "peak per tick <= ceil(N/slots)");
    check(r.stamped, "stamped with publishing tick");
  }

  // (3) 시나리오 엔티티 선언 순서가 반대여도 정렬된 인덱스 기준으로 결정론적 동일 발행
  {
    const HbSpreadRun asc = run_hb_spread(20, 1.0, 20000, 100, false);
    const HbSpreadRun desc = run_hb_spread(20, 1.0, 20000, 100, true);
    check(!asc.trace.empty() && asc.trace == desc.trace,
          "deterministic heartbeat schedule independent of scenario entity order");
  }

  // (4) 틱 건너뜀: 이전 창의 미발행 Heartbeat를 1회 마감하고 새 창을 시작한다
  {
    InMemoryBus bus;
    std::map<std::string, int> counts;
    auto sub = bus.subscribe("swarm/*/rx/**", [&](const Sample& s) {
      const auto env = parse<v1::LinkEnvelope>(s);
      if (env.msg_type() != "swarm.v1.GcsHeartbeat") return;
      const std::string_view kv(s.key);
      const auto sl = kv.find('/', 6);
      ++counts[std::string(kv.substr(6, sl - 6))];
    });
    DatalinkConfig cfg;
    cfg.state_period_s = 0.0;
    cfg.heartbeat_hz = 1.0;
    cfg.profiles["clean"] = clean_profile();
    Datalink dl(bus, nullptr, cfg);
    v1::Scenario sc;
    sc.set_name("hb-skip");
    {
      auto* g = sc.add_entities();
      g->set_id("gcs-01");
      g->set_kind(v1::ENTITY_KIND_GCS);
      g->set_side(v1::SIDE_BLUE);
      g->set_link_profile("clean");
      g->mutable_initial()->mutable_position()->set_lat_deg(kLat0);
      g->mutable_initial()->mutable_position()->set_lon_deg(kLon0);
    }
    for (int i = 0; i < 10; ++i) {
      char id[16];
      std::snprintf(id, sizeof id, "uav-%03d", i + 1);
      auto* e = sc.add_entities();
      e->set_id(id);
      e->set_kind(v1::ENTITY_KIND_UAV);
      e->set_side(v1::SIDE_BLUE);
      e->set_link_profile("clean");
      auto* p = e->mutable_initial()->mutable_position();
      p->set_lat_deg(kLat0 + (100.0 * i) / kMPerDegLat);
      p->set_lon_deg(kLon0);
      p->set_alt_m(1000.0);
    }
    dl.load(sc);
    auto tick_at = [&](std::uint64_t frame) {
      v1::ClockTick ct;
      ct.set_frame(frame);
      ct.set_sim_time_us(frame * 20000);
      ct.set_dt_us(20000);
      ct.set_mode(v1::RUN_MODE_LOCKSTEP);
      put(bus, std::string(keys::kClockTick), ct);
    };
    for (std::uint64_t f = 0; f < 10; ++f) tick_at(f);  // 0..180 ms (창 0 일부)
    std::size_t before = 0;
    for (const auto& [u, c] : counts) before += static_cast<std::size_t>(c);
    tick_at(115);  // 2300 ms (창 2로 건너뜀)
    bool ok = counts.size() == 10;
    for (const auto& [u, c] : counts) ok = ok && (c == 1 || c == 2);
    check(before < 10 && ok, "skipped ticks: remaining window heartbeats flushed once, new window started");
  }
}

// ---- TC-LNK-041: 모기 발사 독립 FPV 예약 슬롯(stowed) 숨김·deploy 활성화·fpv_default 재밍·Reset 복원 (IMP-LNK-033, DEC-138) ----
void tc041() {
  InMemoryBus bus;
  std::vector<v1::LinkOutcome> outcomes;
  std::vector<std::pair<std::string, v1::LinkEnvelope>> rx;
  std::vector<v1::LinkState> states;
  auto sub_o = bus.subscribe("link/outcome/**", [&](const Sample& s) { outcomes.push_back(parse<v1::LinkOutcome>(s)); });
  auto sub_r = bus.subscribe("swarm/*/rx/**", [&](const Sample& s) { rx.emplace_back(s.key, parse<v1::LinkEnvelope>(s)); });
  auto sub_s = bus.subscribe("link/state/**", [&](const Sample& s) { states.push_back(parse<v1::LinkState>(s)); });

  DatalinkConfig cfg;
  cfg.state_period_s = 0.5;
  cfg.heartbeat_hz = 1.0;
  LinkProfile fpv_clean = *find_builtin_profile("fpv_default");
  fpv_clean.ge = {0.0, 1.0, 0.0, 0.0};
  fpv_clean.jitter_ms = 0.0;
  fpv_clean.latency_ms = 0.0;
  cfg.profiles["fpv_default"] = fpv_clean;
  cfg.profiles["clean"] = clean_profile();
  Datalink dl(bus, nullptr, cfg);

  v1::Scenario sc;
  sc.set_name("stowed-fpv");
  sc.mutable_run()->set_mode(v1::RUN_MODE_LOCKSTEP);
  sc.mutable_run()->set_seed(9);
  {
    auto* g = sc.add_entities();
    g->set_id("gcs-01");
    g->set_kind(v1::ENTITY_KIND_GCS);
    g->set_side(v1::SIDE_BLUE);
    g->set_link_profile("clean");
    g->mutable_initial()->mutable_position()->set_lat_deg(kLat0);
    g->mutable_initial()->mutable_position()->set_lon_deg(kLon0);
    g->mutable_initial()->mutable_position()->set_alt_m(0.0);
  }
  {
    auto* u = sc.add_entities();
    u->set_id("uav-001");
    u->set_kind(v1::ENTITY_KIND_UAV);
    u->set_side(v1::SIDE_BLUE);
    u->set_link_profile("clean");
    u->set_controlling_gcs("gcs-01");
    u->mutable_initial()->mutable_position()->set_lat_deg(kLat0 + 500.0 / kMPerDegLat);
    u->mutable_initial()->mutable_position()->set_lon_deg(kLon0);
    u->mutable_initial()->mutable_position()->set_alt_m(500.0);
  }
  {
    auto* f = sc.add_entities();
    f->set_id("wpn-uav-001-01");
    f->set_kind(v1::ENTITY_KIND_FPV);
    f->set_side(v1::SIDE_BLUE);
    f->set_link_profile("fpv_default");
    f->set_controlling_gcs("gcs-01");
    f->set_stowed(true);
    f->set_carrier_entity("uav-001");
    f->set_carrier_payload_id("bay1");
    f->mutable_initial()->mutable_position()->set_lat_deg(kLat0 + 500.0 / kMPerDegLat);
    f->mutable_initial()->mutable_position()->set_lon_deg(kLon0);
    f->mutable_initial()->mutable_position()->set_alt_m(500.0);
  }
  dl.load(sc);

  std::uint64_t frame = 0;
  auto tick = [&] {
    v1::ClockTick ct;
    ct.set_frame(frame);
    ct.set_sim_time_us(frame * 20000);
    ct.set_dt_us(20000);
    ct.set_mode(v1::RUN_MODE_LOCKSTEP);
    put(bus, std::string(keys::kClockTick), ct);
    ++frame;
  };
  auto send_bcast = [&](std::uint32_t seq) {
    v1::LinkEnvelope env;
    env.mutable_header()->set_source("uav-001");
    env.mutable_header()->set_sim_time_us(frame > 0 ? (frame - 1) * 20000 : 0);
    env.mutable_header()->set_seq(seq);
    env.set_iface(v1::L1_INTERFACE_P2P);
    env.set_msg_type("swarm.v1.PeerStatus");
    env.set_payload("ping");
    put(bus, keys::tx("uav-001", keys::Iface::P2P, "PeerStatus"), env);
  };

  // 1) stowed 중 1.2 s(60틱) + 브로드캐스트: FPV 앞 Heartbeat·LinkOutcome·link/state 모두 0건
  for (int i = 0; i < 60; ++i) {
    if (i == 5) send_bcast(1);
    tick();
  }
  bool any_fpv_rx = false, any_fpv_out = false, any_fpv_state = false;
  for (const auto& [k, env] : rx)
    if (k.find("wpn-uav-001-01") != std::string::npos) any_fpv_rx = true;
  for (const auto& o : outcomes)
    if (o.src() == "wpn-uav-001-01" || o.dst() == "wpn-uav-001-01") any_fpv_out = true;
  for (const auto& s : states)
    if (s.a() == "wpn-uav-001-01" || s.b() == "wpn-uav-001-01") any_fpv_state = true;
  check(!any_fpv_rx && !any_fpv_out && !any_fpv_state, "stowed FPV produces zero rx/outcome/link_state");

  // 2) SpawnEvent로 deploy 활성화 → Heartbeat(sequence 1부터)·link/state(UP)·브로드캐스트 수신
  rx.clear();
  outcomes.clear();
  states.clear();
  {
    v1::TruthEvent ev;
    auto* e = ev.mutable_spawn()->mutable_entity();
    e->set_id("wpn-uav-001-01");
    e->set_kind(v1::ENTITY_KIND_FPV);
    e->set_side(v1::SIDE_BLUE);
    e->set_alive(true);
    e->mutable_kinematics()->mutable_position()->set_lat_deg(kLat0 + 600.0 / kMPerDegLat);
    e->mutable_kinematics()->mutable_position()->set_lon_deg(kLon0);
    e->mutable_kinematics()->mutable_position()->set_alt_m(500.0);
    put(bus, keys::truth_event("spawn"), ev);
  }
  for (int i = 0; i < 60; ++i) {
    if (i == 5) send_bcast(2);
    tick();
  }
  std::uint32_t first_hb_seq = 0;
  bool got_bcast = false, got_state_up = false;
  for (const auto& [k, env] : rx) {
    if (k == keys::rx("wpn-uav-001-01", keys::Iface::C2, "GcsHeartbeat")) {
      v1::GcsHeartbeat hb;
      check(hb.ParseFromString(env.payload()), "heartbeat parses");
      if (first_hb_seq == 0) first_hb_seq = hb.sequence();
    }
    if (k == keys::rx("wpn-uav-001-01", keys::Iface::P2P, "PeerStatus")) got_bcast = true;
  }
  for (const auto& s : states)
    if ((s.a() == "gcs-01" && s.b() == "wpn-uav-001-01") && s.state() == v1::LINK_STATE_KIND_UP) got_state_up = true;
  check(first_hb_seq == 1, "deployed FPV receives GcsHeartbeat starting from sequence 1");
  check(got_bcast && got_state_up, "deployed FPV joins broadcast and link/state UP");

  // 3) FPV 위치에 재밍 구역 활성화 → fpv_default 링크도 JAMMED 적용
  outcomes.clear();
  {
    v1::TruthEvent jv;
    auto* jz = jv.mutable_jam_zone();
    jz->set_owner("jam-01");
    jz->set_active(true);
    auto* ar = jz->mutable_area();
    ar->mutable_circle()->mutable_center()->set_lat_deg(kLat0 + 600.0 / kMPerDegLat);
    ar->mutable_circle()->mutable_center()->set_lon_deg(kLon0);
    ar->mutable_circle()->set_radius_m(500.0);
    put(bus, keys::truth_event("jam_zone"), jv);
  }
  for (int i = 0; i < 60; ++i) tick();
  bool got_jammed = false;
  for (const auto& o : outcomes)
    if (o.dst() == "wpn-uav-001-01" && o.reason() == v1::DROP_REASON_JAMMED) got_jammed = true;
  check(got_jammed, "deployed FPV experiences JAMMED inside jam zone");

  // 4) Reset 명령 후 stowed=true 복원 → 다시 Heartbeat·link/state 0건
  {
    v1::SimCommand cmd;
    cmd.mutable_reset();
    put(bus, std::string(keys::kSimCtrlCmd), cmd);
  }
  rx.clear();
  outcomes.clear();
  states.clear();
  frame = 0;
  for (int i = 0; i < 60; ++i) tick();
  bool post_reset_fpv = false;
  for (const auto& [k, env] : rx)
    if (k.find("wpn-uav-001-01") != std::string::npos) post_reset_fpv = true;
  for (const auto& s : states)
    if (s.a() == "wpn-uav-001-01" || s.b() == "wpn-uav-001-01") post_reset_fpv = true;
  check(!post_reset_fpv, "reset restores stowed state (zero rx/link_state for stowed FPV)");
}

// TC-LNK-043: 1 Hz 링크 집계 LinkStatsAggregate, --outcome-mode both/aggregate/auto, 온디맨드 watch (IMP-LNK-035, OPN-034)
void tc043() {
  auto ents = []() {
    return std::vector<Ent>{{"uav-001"}, {"uav-002", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 10000.0},
                            {"uav-003", v1::ENTITY_KIND_UAV, v1::SIDE_BLUE, 30000.0}};
  };
  auto run = [&](OutcomeMode mode, std::size_t threshold, std::vector<v1::LinkStatsAggregate>& aggs,
                 bool watch) -> std::size_t {
    DatalinkConfig cfg;
    cfg.outcome_mode = mode;
    cfg.auto_threshold = threshold;
    Rig r(ents(), cfg);
    auto sub = r.bus.subscribe(std::string(keys::kLinkStatsAggregate),
                               [&](const Sample& s) { aggs.push_back(parse<v1::LinkStatsAggregate>(s)); });
    r.tick();
    for (int i = 0; i < 60; ++i) {
      r.tx("uav-001", {"uav-002"});
      r.tx("uav-001", {"uav-003"});
      r.tick();
    }
    const std::size_t before = r.outcomes.size();
    if (watch) {
      const std::string ids = "uav-003";
      r.bus.put(std::string("sim/ctrl/link_outcome_watch"),
                std::span(reinterpret_cast<const std::uint8_t*>(ids.data()), ids.size()), "text/plain");
      r.tx("uav-001", {"uav-003"});
      r.tick();
      r.tick();
      return r.outcomes.size() - before;
    }
    return before;
  };

  std::vector<v1::LinkStatsAggregate> a_both, a_agg, a_auto_small, a_auto_big, a_watch;
  const std::size_t raw_both = run(OutcomeMode::kBoth, 50, a_both, false);
  const std::size_t raw_agg = run(OutcomeMode::kAggregate, 50, a_agg, false);
  const std::size_t raw_auto_small = run(OutcomeMode::kAuto, 50, a_auto_small, false);
  const std::size_t raw_auto_big = run(OutcomeMode::kAuto, 2, a_auto_big, false);
  const std::size_t raw_watch = run(OutcomeMode::kAggregate, 50, a_watch, true);

  check(raw_both > 0, "both: Raw outcome 발행");
  check(raw_agg == 0, "aggregate: Raw outcome 없음");
  check(raw_auto_small > 0, "auto <= 임계: both");
  check(raw_auto_big == 0, "auto > 임계: aggregate");
  check(raw_watch > 0, "aggregate + watch: 지정 엔티티 Raw만 온디맨드 발행");

  for (const auto* aggs : {&a_both, &a_agg, &a_auto_big}) {
    check(!aggs->empty(), "집계 발행됨");
    if (aggs->empty()) continue;
    const auto& g = aggs->front();
    check(g.window_us() >= 1000000, "창 길이 >= 1 s");
    check(g.total_delivered() > 0, "전달 건수 > 0");
    check(g.total_dropped() > 0, "손실 건수 > 0");
    check(g.total_tx_packets() > 0, "송신 건수 > 0");
    check(g.total_drop_by_reason().count(static_cast<std::uint32_t>(v1::DROP_REASON_OUT_OF_RANGE)) == 1,
          "drop_by_reason OUT_OF_RANGE");
    check(g.entities_size() >= 1 && g.entities(0).entity_id() == "uav-001", "엔티티별 집계");
    bool hot = false;
    for (const auto& pr : g.hot_pairs())
      if (pr.src() == "uav-001" && pr.dst() == "uav-003" && pr.top_drop_reason() == v1::DROP_REASON_OUT_OF_RANGE)
        hot = true;
    check(hot, "문제 쌍 uav-001→uav-003");
    check(g.hot_pairs_size() <= 64, "Top-64 상한");
    check(g.global_latency_p95_ms() >= g.global_latency_p50_ms(), "p95 >= p50");
  }
  // 결정성: 같은 입력이면 집계 바이트가 같다
  std::vector<v1::LinkStatsAggregate> again;
  run(OutcomeMode::kAggregate, 50, again, false);
  check(again.size() == a_agg.size() && !again.empty() && again[0].SerializeAsString() == a_agg[0].SerializeAsString(),
        "집계 결정성");
}
// TC-LNK-042: 분리된 sim_bus / l1_bus 격리 검증 (IMP-LNK-034, DEC-142)
void tc042() {
  InMemoryBus sim_bus;
  InMemoryBus l1_bus;

  DatalinkConfig cfg;
  cfg.participant_id = "datalink-0";
  cfg.heartbeat_hz = 50.0;
  cfg.state_period_s = 0.02;
  LinkProfile clean = clean_profile();
  clean.latency_ms = 0.0;
  cfg.profiles["clean"] = clean;

  Datalink link(sim_bus, nullptr, cfg, &l1_bus);

  std::vector<std::string> sim_rx, l1_rx;
  std::vector<std::string> sim_internal, l1_internal;
  auto s1 = sim_bus.subscribe("swarm/*/rx/**", [&](const Sample& s) { sim_rx.push_back(s.key); });
  auto s2 = l1_bus.subscribe("swarm/*/rx/**", [&](const Sample& s) { l1_rx.push_back(s.key); });
  auto s3 = sim_bus.subscribe("link/**", [&](const Sample& s) { sim_internal.push_back(s.key); });
  auto s4 = l1_bus.subscribe("link/**", [&](const Sample& s) { l1_internal.push_back(s.key); });
  auto s5 = sim_bus.subscribe("sim/clock/done/*", [&](const Sample& s) { sim_internal.push_back(s.key); });
  auto s6 = l1_bus.subscribe("sim/clock/done/*", [&](const Sample& s) { l1_internal.push_back(s.key); });

  v1::Scenario sc;
  sc.set_name("dual-bus");
  sc.mutable_run()->set_mode(v1::RUN_MODE_LOCKSTEP);
  sc.mutable_run()->set_seed(1);
  auto add_ent = [&](const char* id, v1::EntityKind kind, double north_m, double alt_m) {
    auto* e = sc.add_entities();
    e->set_id(id);
    e->set_kind(kind);
    e->set_side(v1::SIDE_BLUE);
    e->set_link_profile("clean");
    e->mutable_initial()->mutable_position()->set_lat_deg(kLat0 + north_m / kMPerDegLat);
    e->mutable_initial()->mutable_position()->set_lon_deg(kLon0);
    e->mutable_initial()->mutable_position()->set_alt_m(alt_m);
  };
  add_ent("gcs-01", v1::ENTITY_KIND_GCS, 0.0, 0.0);
  add_ent("uav-001", v1::ENTITY_KIND_UAV, 500.0, 100.0);
  add_ent("uav-002", v1::ENTITY_KIND_UAV, 1000.0, 100.0);
  link.load(sc);

  auto tick = [&](std::uint64_t f) {
    v1::ClockTick tk;
    tk.set_frame(f);
    tk.set_sim_time_us(f * 20000);
    tk.set_dt_us(20000);
    tk.set_mode(v1::RUN_MODE_LOCKSTEP);
    put(sim_bus, std::string(keys::kClockTick), tk);
  };

  // sim_bus로 들어온 잘못된 tx는 무시되고, l1_bus로 들어온 tx만 처리된다
  v1::LinkEnvelope env_bad;
  env_bad.mutable_header()->set_source("uav-001");
  env_bad.mutable_header()->set_sim_time_us(0);
  env_bad.mutable_header()->set_seq(1);
  env_bad.add_dst("uav-002");
  env_bad.set_iface(v1::L1_INTERFACE_C2);
  env_bad.set_msg_type("swarm.v1.TaskStatus");
  env_bad.set_payload("from-sim-bus");
  put(sim_bus, keys::tx("uav-001", kC2, "TaskStatus"), env_bad);

  v1::LinkEnvelope env_ok = env_bad;
  env_ok.set_payload("from-l1-bus");
  put(l1_bus, keys::tx("uav-001", kC2, "TaskStatus"), env_ok);

  tick(0);
  tick(1);

  check(sim_rx.empty(), "dual-bus: no swarm/*/rx/** published on sim_bus");
  check(!l1_rx.empty(), "dual-bus: swarm/*/rx/** published on l1_bus");
  bool saw_task_status = false, saw_hb = false;
  for (const auto& k : l1_rx) {
    if (k == keys::rx("uav-002", kC2, "TaskStatus")) saw_task_status = true;
    if (k == keys::rx("uav-001", kC2, "GcsHeartbeat")) saw_hb = true;
  }
  check(saw_task_status, "dual-bus: l1_bus tx routed to l1_bus rx");
  check(saw_hb, "dual-bus: GcsHeartbeat emitted on l1_bus");
  check(!sim_internal.empty(), "dual-bus: link/** and sim/clock/done/* published on sim_bus");
  check(l1_internal.empty(), "dual-bus: no link/** or sim/clock/done/* leaked on l1_bus");
}

// ---- TC-LNK-044: P2P 멀티홉 중계 옵션(IMP-LNK-036) — max_hops=1 손실 vs max_hops=2 전달 + 홉 지연 합산 + 최대홉/루프 차단 ----
void tc044() {
  auto run_chain = [](std::size_t max_hops, int n_nodes, double spacing_m) {
    InMemoryBus bus;
    std::vector<v1::LinkEnvelope> rx_dst;
    std::vector<v1::LinkOutcome> outcomes;
    const std::string dst_id = "uav-00" + std::to_string(n_nodes);
    auto sr = bus.subscribe("swarm/" + dst_id + "/rx/**", [&](const Sample& s) {
      rx_dst.push_back(parse<v1::LinkEnvelope>(s));
    });
    auto so = bus.subscribe("link/outcome/**", [&](const Sample& s) {
      outcomes.push_back(parse<v1::LinkOutcome>(s));
    });

    DatalinkConfig cfg;
    cfg.state_period_s = 0.0;
    cfg.heartbeat_hz = 0.0;
    cfg.multihop_max_hops = max_hops;
    LinkProfile p = clean_profile();
    p.max_range_m = 1500.0;
    p.latency_ms = 20.0;  // 홉당 20 ms
    p.jitter_ms = 0.0;
    cfg.profiles["short"] = p;

    Datalink dl(bus, nullptr, cfg);
    v1::Scenario sc;
    sc.set_name("multihop-p2p");
    sc.mutable_run()->set_mode(v1::RUN_MODE_LOCKSTEP);
    sc.mutable_run()->set_seed(11);
    for (int i = 1; i <= n_nodes; ++i) {
      auto* e = sc.add_entities();
      e->set_id("uav-00" + std::to_string(i));
      e->set_kind(v1::ENTITY_KIND_UAV);
      e->set_side(v1::SIDE_BLUE);
      e->set_link_profile("short");
      auto* pos = e->mutable_initial()->mutable_position();
      pos->set_lat_deg(kLat0 + ((i - 1) * spacing_m) / kMPerDegLat);
      pos->set_lon_deg(kLon0);
      pos->set_alt_m(500.0);
    }
    dl.load(sc);

    v1::LinkEnvelope env;
    env.mutable_header()->set_source("uav-001");
    env.mutable_header()->set_sim_time_us(0);
    env.mutable_header()->set_seq(1);
    env.add_dst(dst_id);
    env.set_iface(v1::L1_INTERFACE_P2P);
    env.set_msg_type("swarm.v1.PeerStatus");
    env.set_payload("relay-hello");
    put(bus, keys::tx("uav-001", keys::Iface::P2P, "PeerStatus"), env);

    for (std::uint64_t f = 0; f < 10; ++f) {
      v1::ClockTick tk;
      tk.set_frame(f);
      tk.set_sim_time_us(f * 20000);
      tk.set_dt_us(20000);
      tk.set_mode(v1::RUN_MODE_LOCKSTEP);
      put(bus, std::string(keys::kClockTick), tk);
    }
    return std::pair{rx_dst, outcomes};
  };

  // 3노드 체인 (uav-001 --1km-- uav-002 --1km-- uav-003, 직접 2km > 1.5km)
  const auto [rx1, out1] = run_chain(1, 3, 1000.0);
  check(rx1.empty(), "tc044 max_hops=1 direct out-of-range drops");
  check(!out1.empty() && out1.back().reason() == v1::DROP_REASON_OUT_OF_RANGE, "tc044 max_hops=1 drop OUT_OF_RANGE");

  const auto [rx2, out2] = run_chain(2, 3, 1000.0);
  check(rx2.size() == 1 && rx2[0].payload() == "relay-hello", "tc044 max_hops=2 relayed via uav-002");
  check(rx2[0].rx_time_us() >= 40000, "tc044 2-hop accumulated latency >= 40 ms");

  // 4노드 체인 (3홉 필요) -> max_hops=2는 차단, max_hops=3은 전달(지연 >= 60 ms)
  const auto [rx3_blocked, _o3b] = run_chain(2, 4, 1000.0);
  check(rx3_blocked.empty(), "tc044 3-hop chain blocked when max_hops=2");
  const auto [rx3_ok, _o3k] = run_chain(3, 4, 1000.0);
  check(rx3_ok.size() == 1 && rx3_ok[0].rx_time_us() >= 60000, "tc044 3-hop chain delivered with >= 60 ms latency");
}

struct Case {
  const char* id;
  void (*fn)();
};

const Case kCases[] = {
    {"TC-LNK-001", tc001}, {"TC-LNK-002", tc002}, {"TC-LNK-003", tc003}, {"TC-LNK-004", tc004},
    {"TC-LNK-005", tc005}, {"TC-LNK-006", tc006}, {"TC-LNK-007", tc007}, {"TC-LNK-008", tc008},
    {"TC-LNK-009", tc009}, {"TC-LNK-010", tc010}, {"TC-LNK-011", tc011}, {"TC-LNK-012", tc012},
    {"TC-LNK-013", tc013}, {"TC-LNK-014", tc014}, {"TC-LNK-015", tc015},
    {"TC-LNK-016", [] { tc016(); tc016_delay(); }},
    {"TC-LNK-017", tc017}, {"TC-LNK-018", tc018}, {"TC-LNK-019", tc019}, {"TC-LNK-020", tc020}, {"TC-LNK-021", tc021}, {"TC-LNK-022", tc022},
    {"TC-LNK-023", tc023}, {"TC-LNK-024", tc024}, {"TC-LNK-025", tc025}, {"TC-LNK-026", tc026},
    {"TC-LNK-027", tc027}, {"TC-LNK-028", tc028}, {"TC-LNK-029", tc029},
    {"TC-LNK-030", tc030}, {"TC-LNK-031", tc031}, {"TC-LNK-032", tc032}, {"TC-LNK-033", tc033}, {"TC-LNK-034", tc034},
    {"TC-LNK-035", tc035}, {"TC-LNK-036", tc036}, {"TC-LNK-037", tc037}, {"TC-LNK-038", tc038}, {"TC-LNK-039", tc039},
    {"TC-LNK-040", tc040}, {"TC-LNK-041", tc041}, {"TC-LNK-042", tc042}, {"TC-LNK-043", tc043},
    {"TC-LNK-044", tc044},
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
  if (g_failures == 0) std::puts("swarm_datalink_tests: ok");
  return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
}
