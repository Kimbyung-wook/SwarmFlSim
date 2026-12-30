// IMP-LNK-008~010, IMP-LNK-012~014: Datalink Emulator
// (PRP-LNK-001, PRP-LNK-002, REQ-LNK-001~004, DEC-009, DEC-005, DEC-028~030)
#include "swarm/lnk/emulator.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <deque>
#include <limits>
#include <span>
#include <string_view>
#include <tuple>

#include <google/protobuf/util/json_util.h>

#include "swarm/api/keys.hpp"
#include "swarm/v1/c2.pb.h"

namespace {
constexpr std::string_view kOutcomeWatchKey = "sim/ctrl/link_outcome_watch";  // IMP-LNK-035
}  // namespace

namespace swarm::lnk {
namespace {

template <class M>
bool parse(const Sample& s, M& m) {
  return m.ParseFromArray(s.payload.data(), static_cast<int>(s.payload.size()));
}

// IMP-LNK-026: 메시지 종류마다 한 번만 만든다(발행마다 문자열을 새로 만들지 않는다)
template <class M>
const std::string& encoding_of() {
  static const std::string e = protobuf_encoding(M::descriptor()->full_name());
  return e;
}

GeoPoint to_geo(const v1::Geodetic& g) { return {g.lat_deg(), g.lon_deg(), g.alt_m()}; }

// DEC-030: area가 있으면 area, 없으면 폐기 예정 zone(고도 무관 원)
JamArea to_jam_area(const v1::JamZoneEvent& jz) {
  JamArea a;
  if (!jz.has_area()) {
    a.center = to_geo(jz.zone().center());
    a.radius_m = jz.zone().radius_m();
    return a;
  }
  const auto& ar = jz.area();
  if (ar.has_polygon()) {
    for (const auto& v : ar.polygon().vertices()) a.polygon.push_back(to_geo(v));
  } else {
    a.center = to_geo(ar.circle().center());
    a.radius_m = ar.circle().radius_m();
  }
  a.min_alt_m = ar.min_alt_m();
  a.max_alt_m = ar.max_alt_m();
  return a;
}

}  // namespace

Datalink::Datalink(Bus& bus, const dyn::Terrain* terrain, DatalinkConfig cfg, Bus* l1_bus)
    : bus_(bus), l1_bus_(l1_bus ? *l1_bus : bus), terrain_(terrain), cfg_(std::move(cfg)) {
  if (!cfg_.participant_id.empty()) keys::check_entity_id(cfg_.participant_id);
  for (const auto& name : builtin_profile_names()) base_profiles_[name] = *find_builtin_profile(name);
  for (const auto& [name, p] : cfg_.profiles) {
    base_profiles_[name] = p;
    base_profiles_[name].name = name;
  }
  profiles_ = base_profiles_;
  seed_ = cfg_.seed;
  emit_raw_ = cfg_.outcome_mode != OutcomeMode::kAggregate;
  emit_agg_ = cfg_.aggregate_period_s > 0.0;

  subs_.push_back(l1_bus_.subscribe(keys::kTxAll, [this](const Sample& s) { on_tx(s); }));
  subs_.push_back(bus_.subscribe(keys::kTruthState, [this](const Sample& s) { on_truth(s); }));
  subs_.push_back(bus_.subscribe("truth/event/*", [this](const Sample& s) { on_event(s); }));
  subs_.push_back(bus_.subscribe(keys::kSimCtrlCmd, [this](const Sample& s) { on_cmd(s); }));
  subs_.push_back(bus_.subscribe(std::string(keys::kSimCtrlScenario), [this](const Sample& s) { on_scenario(s); }));
  subs_.push_back(bus_.subscribe(keys::kClockTick, [this](const Sample& s) { on_tick(s); }));
  subs_.push_back(bus_.subscribe("sim/clock/done/*", [this](const Sample& s) { on_done(s); }));
  // IMP-LNK-035: 집계 모드 온디맨드 Raw. payload는 쉼표·공백 구분 엔티티 ID 목록(빈 목록이면 해제)
  subs_.push_back(bus_.subscribe(kOutcomeWatchKey, [this](const Sample& s) {
    std::vector<std::string> ids;
    std::string cur;
    for (const auto b : s.payload) {
      const char c = static_cast<char>(b);
      if (c == ',' || c == ' ' || c == '\n' || c == '\r' || c == ';') {
        if (!cur.empty()) ids.push_back(cur);
        cur.clear();
      } else {
        cur += c;
      }
    }
    if (!cur.empty()) ids.push_back(cur);
    watch_outcomes(ids);
  }));
}

Datalink::~Datalink() { subs_.clear(); }

void Datalink::log(const std::string& msg) const {
  if (cfg_.log) cfg_.log(msg);
}

void Datalink::load(const v1::Scenario& sc) {
  {
    std::lock_guard lock(mu_);
    load_locked(sc);
  }
  send_ready(sc.run().mode() == v1::RUN_MODE_LOCKSTEP);
}

bool Datalink::wait_shutdown(int timeout_ms) {
  std::unique_lock lock(shutdown_mu_);
  if (timeout_ms < 0) {
    shutdown_cv_.wait(lock, [this] { return shutdown_; });
    return true;
  }
  return shutdown_cv_.wait_for(lock, std::chrono::milliseconds(timeout_ms), [this] { return shutdown_; });
}

void Datalink::request_shutdown() {
  {
    std::lock_guard lock(shutdown_mu_);
    shutdown_ = true;
  }
  shutdown_cv_.notify_all();
}

std::uint64_t Datalink::sim_time_us() const {
  std::lock_guard lock(mu_);
  return now_us_;
}

std::uint64_t Datalink::seed() const {
  std::lock_guard lock(mu_);
  return seed_;
}

std::size_t Datalink::in_flight() const {
  std::lock_guard lock(mu_);
  return in_flight_.size();
}

std::size_t Datalink::pending() const {
  std::lock_guard lock(mu_);
  return pending_.size();
}

PairState Datalink::pair_state(const std::string& a, const std::string& b) const {
  std::lock_guard lock(mu_);
  const auto ia = nodes_.find(a), ib = nodes_.find(b);
  if (ia == nodes_.end() || ib == nodes_.end()) return {};
  return pair_state_locked(ia->second, ib->second);
}

// ---- 구독 콜백 ----

void Datalink::on_tx(const Sample& s) {
  // swarm/<src>/tx/<iface>/<msg>
  constexpr std::string_view kPrefix = "swarm/";
  const std::string_view key = s.key;
  if (key.substr(0, kPrefix.size()) != kPrefix) return;
  const auto slash = key.find('/', kPrefix.size());
  if (slash == std::string_view::npos || key.substr(slash, 4) != "/tx/") return;
  const std::string src(key.substr(kPrefix.size(), slash - kPrefix.size()));
  const std::string suffix(key.substr(slash + 4));
  if (!keys::is_valid_entity_id(src) || suffix.empty()) return;

  v1::LinkEnvelope env;
  if (!parse(s, env)) {
    log("drop unparsable LinkEnvelope on " + s.key);
    {
      std::lock_guard lock(mu_);
      ++tx_recv_[src];
    }
    run_tick();
    return;
  }
  {
    std::lock_guard lock(mu_);
    enqueue_locked(src, suffix, s, std::move(env));
    ++tx_recv_[src];  // 큐에 넣은 뒤에 센다. 장벽이 풀렸을 때 이 메시지가 이미 큐에 있어야 한다
  }
  run_tick();
}

void Datalink::enqueue_locked(const std::string& src, const std::string& suffix, const Sample& s, v1::LinkEnvelope&& env) {
  // 송신 시각은 헤더의 sim_time_us를 쓴다(DEC-039: 받은 시점·도착 순서에 의존하지 않는다).
  // 0은 기체 런타임이면 프레임 0의 유효한 시각이다. publisher가 있는 지상 발행자(UI·Gateway, DEC-077)의 0만 "시각 없음"으로 보고
  // 마지막 tick 시각을 쓴다 (QA O-23)
  const bool no_time = env.header().sim_time_us() == 0 && !env.publisher().empty();
  const std::uint64_t tx_us = no_time ? now_us_ : env.header().sim_time_us();
  const std::uint32_t prio = env.priority();
  Pending p{tx_us, prio, src, s.key, env.header().seq(), arrival_++, suffix, s.payload.size(), std::move(env)};
  if (pending_.size() >= cfg_.max_pending) {
    overflow_locked(std::move(p));
    return;
  }
  pending_.push_back(std::move(p));
}

void Datalink::on_truth(const Sample& s) {
  v1::TruthFrame tf;
  if (!parse(s, tf)) return;
  std::lock_guard lock(mu_);
  for (const auto& e : tf.entities()) {
    if (!keys::is_valid_entity_id(e.id())) continue;
    Node& n = node_locked(e.id());
    if (e.kind() != v1::ENTITY_KIND_UNSPECIFIED) n.kind = e.kind();
    if (e.side() != v1::SIDE_UNSPECIFIED) n.side = e.side();
    if (e.alive()) n.stowed = false;  // IMP-LNK-033 (DEC-138): deploy된 예약 슬롯 활성화
    if (e.has_kinematics() && e.kinematics().has_position()) {
      n.pos = to_geo(e.kinematics().position());
      n.has_pos = true;
    }
    n.alive = e.alive();
  }
}

void Datalink::on_event(const Sample& s) {
  v1::TruthEvent ev;
  if (!parse(s, ev)) return;
  std::lock_guard lock(mu_);
  if (ev.has_jam_zone()) {
    const auto& jz = ev.jam_zone();
    if (jz.active())
      jam_zones_[jz.owner()] = to_jam_area(jz);
    else
      jam_zones_.erase(jz.owner());
  } else if (ev.has_kill()) {
    if (auto it = nodes_.find(ev.kill().entity_id()); it != nodes_.end()) it->second.alive = false;
  } else if (ev.has_spawn()) {
    // IMP-LNK-033 (DEC-138): SpawnEvent 수신 시 예약 슬롯 즉시 활성화
    const auto& e = ev.spawn().entity();
    if (keys::is_valid_entity_id(e.id())) {
      Node& n = node_locked(e.id());
      if (e.kind() != v1::ENTITY_KIND_UNSPECIFIED) n.kind = e.kind();
      if (e.side() != v1::SIDE_UNSPECIFIED) n.side = e.side();
      n.stowed = false;
      n.alive = e.alive();
      if (e.has_kinematics() && e.kinematics().has_position()) {
        n.pos = to_geo(e.kinematics().position());
        n.has_pos = true;
      }
    }
  }
}

void Datalink::on_cmd(const Sample& s) {
  v1::SimCommand cmd;
  if (!parse(s, cmd)) return;
  switch (cmd.cmd_case()) {
    case v1::SimCommand::kLoad: {
      v1::Scenario sc;
      if (cmd.load().has_scenario()) {
        sc = cmd.load().scenario();
      } else if (auto st = google::protobuf::util::JsonStringToMessage(cmd.load().scenario_json(), &sc); !st.ok()) {
        // scenario_json은 폐기 예정(DEC-024). proto JSON 형식만 받는다
        log("LoadScenario.scenario_json: " + std::string(st.message()));
        return;
      }
      {
        std::lock_guard lock(mu_);
        load_locked(sc);
        log("scenario loaded: " + sc.name() + ", " + std::to_string(nodes_.size()) + " entities, seed " +
            std::to_string(seed_));
      }
      send_ready(sc.run().mode() == v1::RUN_MODE_LOCKSTEP);
      break;
    }
    case v1::SimCommand::kStart: {
      std::lock_guard lock(mu_);
      if (cmd.start().seed() != 0) seed_ = cmd.start().seed();
      reset_locked();
      break;
    }
    case v1::SimCommand::kReset: {
      std::lock_guard lock(mu_);
      reset_locked();
      faults_.clear();
      jam_zones_.clear();
      for (auto& [id, n] : nodes_) {
        n.stowed = n.initial_stowed;
        n.alive = !n.stowed;
        if (n.stowed) n.has_pos = false;
      }
      break;
    }
    case v1::SimCommand::kShutdown:
      request_shutdown();
      break;
    case v1::SimCommand::kFault: {
      // LINK_CUT·GCS_LINK_CUT만 처리한다. 나머지 고장은 Core 담당
      const auto& f = cmd.fault();
      if (f.fault() != v1::FAULT_KIND_LINK_CUT && f.fault() != v1::FAULT_KIND_GCS_LINK_CUT) break;
      // IMP-LNK-030: 비유한·음수 duration_s 차단 (DEC-038). 기존 고장도 유지한다
      if (!std::isfinite(f.duration_s()) || f.duration_s() < 0.0) {
        log("reject InjectFault with invalid duration_s for " + f.entity_id());
        break;
      }
      std::lock_guard lock(mu_);
      std::erase_if(faults_, [&](const Fault& x) { return x.entity == f.entity_id() && x.kind == f.fault(); });
      if (!f.clear()) {
        std::uint64_t until = 0;
        if (f.duration_s() > 0.0) {
          const double dur_us = f.duration_s() * 1e6;
          const std::uint64_t max_add = std::numeric_limits<std::uint64_t>::max() - now_us_;
          until = dur_us >= static_cast<double>(max_add) ? std::numeric_limits<std::uint64_t>::max()
                                                         : now_us_ + static_cast<std::uint64_t>(dur_us);
        }
        faults_.push_back(Fault{f.entity_id(), f.fault(), until});
      }
      break;
    }
    default:
      break;
  }
}

// DEC-037: LoadScenario를 못 받았어도 sim/ctrl/scenario(재발행)에서 시나리오를 얻는다.
// 이름이 이전과 같으면 무시하고(상태·준비 신호 유지), 다르면 다시 적재한다
void Datalink::on_scenario(const Sample& s) {
  v1::Scenario sc;
  if (!parse(s, sc)) {
    log("sim/ctrl/scenario: unparsable Scenario (" + std::to_string(s.payload.size()) + " bytes)");
    return;
  }
  {
    std::lock_guard lock(mu_);
    if (loaded_ && sc.name() == loaded_name_) return;
    load_locked(sc);
    log("scenario received: " + sc.name() + ", " + std::to_string(nodes_.size()) + " entities, seed " +
        std::to_string(seed_));
  }
  send_ready(sc.run().mode() == v1::RUN_MODE_LOCKSTEP);
}

void Datalink::send_ready(bool lockstep) {
  if (!lockstep || cfg_.participant_id.empty()) return;
  v1::FrameDone d;
  d.set_participant(cfg_.participant_id);
  d.set_frame(0);
  const std::string bytes = d.SerializeAsString();
  bus_.put(keys::clock_done(cfg_.participant_id),
           std::span(reinterpret_cast<const std::uint8_t*>(bytes.data()), bytes.size()),
           encoding_of<v1::FrameDone>());
}

void Datalink::on_tick(const Sample& s) {
  v1::ClockTick tick;
  if (!parse(s, tick)) return;
  {
    std::lock_guard lock(mu_);
    if (tick.sim_time_us() < now_us_ || tick.frame() < frame_) {  // 시각이 되돌아가면(Reset) 큐를 비운다
      reset_locked();
      done_frame_.clear();
      ticks_seen_ = 0;
    }
    waiting_ = tick;
    has_waiting_ = true;
  }
  run_tick();
}

// 다른 참여자의 FrameDone (DEC-039). 참여자는 tx를 보낸 뒤에 FrameDone을 보내므로, 같은 연결의 순서 보장으로
// 이전 프레임의 FrameDone을 받았다면 그 프레임의 tx도 받은 것이다
void Datalink::on_done(const Sample& s) {
  v1::FrameDone d;
  if (!parse(s, d) || d.participant() == cfg_.participant_id) return;
  {
    std::lock_guard lock(mu_);
    // 첫 틱 전의 빈 frame 0은 준비 신호다. frame > 0 이거나 sent_count가 있으면 실제 틱 완료이므로 보존한다.
    if (ticks_seen_ == 0 && d.frame() == 0 && d.sent_count().empty()) return;
    auto& f = done_frame_[d.participant()];
    auto& by_frame = peer_sent_[d.participant()];
    by_frame[d.frame()] = {d.sent_count().begin(), d.sent_count().end()};
    if (d.frame() >= 2) {
      const std::uint64_t keep_from = d.frame() - 1;
      for (auto it = by_frame.begin(); it != by_frame.end();) {
        if (it->first < keep_from) it = by_frame.erase(it);
        else ++it;
      }
    }
    f = std::max(f, d.frame() + 1);
  }
  run_tick();
}

// lockstep에서는 프레임 f-1의 FrameDone을 모든 참여자에게서 받은 뒤에 틱 f를 처리한다. 그래야 메시지가
// 틱보다 먼저 도착하느냐에 따라 처리 프레임이 달라지지 않는다. 대기 중에도 콜백을 막지 않는다
void Datalink::run_tick() {
  // 틱 계산부터 rx 발행, FrameDone 발행까지 한 스레드가 끝내도록 직렬화한다. on_tick과 on_done이 서로 다른 버스 스레드에서
  // 불려도 rx와 FrameDone이 섞이지 않는다 (DEC-040). 재진입(동기 버스)을 허용한다
  std::lock_guard run_lock(run_mu_);
  std::vector<Out> out;
  v1::ClockTick tick;
  {
    std::lock_guard lock(mu_);
    if (!has_waiting_) return;
    if (waiting_.mode() == v1::RUN_MODE_LOCKSTEP && waiting_.frame() > 0 && ticks_seen_ > 0) {
      for (const auto& p : required_)
        if (const auto it = done_frame_.find(p); it == done_frame_.end() || it->second < waiting_.frame()) return;
      // 송신 개수 장벽 (DEC-044, DEC-142): 참여자들이 실은 e별 송신 수만큼(현재 틱 이전 시각 tx_time_us < waiting_.sim_time_us())
      // 받은 뒤에 처리한다. 다중 토픽 DDS에서 다음 프레임 메시지가 다른 토픽의 이전 프레임 메시지보다 먼저 도착해도
      // 장벽이 조기 해제되지 않도록 pending_ 안의 미래 시각(>= waiting_.sim_time_us()) 건수는 제외한다.
      std::map<std::string, std::uint64_t> need;
      const std::uint64_t prev_frame = waiting_.frame() - 1;
      for (const auto& p : required_) {
        if (const auto itp = peer_sent_.find(p); itp != peer_sent_.end()) {
          if (const auto itf = itp->second.find(prev_frame); itf != itp->second.end()) {
            for (const auto& [e, n] : itf->second) need[e] += n;
          }
        }
      }
      if (!need.empty()) {
        std::map<std::string, std::uint64_t> future_tx;
        for (const auto& p : pending_) {
          if (p.tx_time_us >= waiting_.sim_time_us()) ++future_tx[p.src];
        }
        for (const auto& [e, n] : need) {
          const auto it_r = tx_recv_.find(e);
          const std::uint64_t total_r = (it_r == tx_recv_.end()) ? 0 : it_r->second;
          const auto it_f = future_tx.find(e);
          const std::uint64_t fut_r = (it_f == future_tx.end()) ? 0 : it_f->second;
          const std::uint64_t ready_r = total_r >= fut_r ? (total_r - fut_r) : 0;
          if (ready_r < n) return;
        }
      }
    }
    tick = waiting_;
    has_waiting_ = false;
    ++ticks_seen_;
    now_us_ = tick.sim_time_us();
    lockstep_ = tick.mode() == v1::RUN_MODE_LOCKSTEP;
    frame_ = tick.frame();
    dt_us_ = tick.dt_us();
    std::erase_if(faults_, [&](const Fault& f) { return f.until_us != 0 && now_us_ >= f.until_us; });

    // 이전 틱 시각에 송신된 메시지만 처리한다. 도착이 tick보다 앞서든 뒤서든 같은 틱에서 처리해 결정론을 지킨다.
    // 프레임 0의 송신(시각 0)도 예외 없이 틱 1에서 처리한다. 틱 0은 기다리지 않으므로 틱 0에 넣으면 도착 경쟁이 된다.
    // IMP-LNK-031: 같은 tx_time에서는 LinkEnvelope.priority(0이 가장 높음)가 낮은 메시지를 먼저 라우팅한다
    auto by_order = [](const Pending& a, const Pending& b) {
      return std::tie(a.tx_time_us, a.priority, a.src, a.key, a.seq, a.arrival) <
             std::tie(b.tx_time_us, b.priority, b.src, b.key, b.seq, b.arrival);
    };
    const std::uint64_t cutoff = now_us_;
    auto held = std::stable_partition(pending_.begin(), pending_.end(),
                                      [&](const Pending& p) { return p.tx_time_us < cutoff; });
    std::vector<Pending> batch(std::make_move_iterator(pending_.begin()), std::make_move_iterator(held));
    pending_.erase(pending_.begin(), held);
    std::sort(batch.begin(), batch.end(), by_order);
    // 틱당 처리량 상한: 남은 것은 다음 틱으로 넘겨 frame_done을 막지 않는다 (DEC-039)
    std::size_t routes = 0, done = 0;
    for (; done < batch.size(); ++done) {
      const std::size_t n = route_count_locked(batch[done]);
      if (done > 0 && routes + n > cfg_.max_routes_per_tick) break;
      routes += n;
      count_tx_locked(batch[done]);
      process_locked(batch[done], out);
    }
    if (done < batch.size()) {
      pending_.insert(pending_.end(), std::make_move_iterator(batch.begin() + static_cast<std::ptrdiff_t>(done)),
                      std::make_move_iterator(batch.end()));
      std::sort(pending_.begin(), pending_.end(), by_order);
    }
    // 입력 큐 상한: 가장 늦은 것부터 버린다
    if (pending_.size() > cfg_.max_pending) {
      std::sort(pending_.begin(), pending_.end(), by_order);
      for (std::size_t i = cfg_.max_pending; i < pending_.size(); ++i) overflow_locked(std::move(pending_[i]));
      pending_.resize(cfg_.max_pending);
    }
    heartbeats_locked(out);
    deliver_locked(out);
    flush_overflow_locked(out);
    publish_aggregate_locked(out);
    publish_states_locked(out);
  }
  publish(out);

  if (!cfg_.participant_id.empty()) {
    v1::FrameDone d;
    d.set_participant(cfg_.participant_id);
    d.set_frame(tick.frame());
    if (tick.mode() == v1::RUN_MODE_LOCKSTEP) {
      std::lock_guard lock(mu_);
      for (const auto& [e, n] : rx_sent_) (*d.mutable_sent_count())[e] = n;
    }
    const std::string bytes = d.SerializeAsString();
    bus_.put(keys::clock_done(cfg_.participant_id),
             std::span(reinterpret_cast<const std::uint8_t*>(bytes.data()), bytes.size()),
             encoding_of<v1::FrameDone>());
  }
}

// ---- 상태 ----

void Datalink::load_locked(const v1::Scenario& sc) {
  loaded_ = true;
  loaded_name_ = sc.name();
  // DEC-029: base(비우면 같은 이름의 내장·설정 프로파일, 없으면 default)를 복사하고 값이 있는 필드만 덮어쓴다.
  // base는 앞서 정의한 시나리오 항목도 참조할 수 있다
  profiles_ = base_profiles_;
  for (const auto& lp : sc.link_profiles()) {
    if (lp.name().empty()) {
      log("skip link profile without name");
      continue;
    }
    const LinkProfile* base = &profiles_.at("default");
    if (!lp.base().empty()) {
      if (auto it = profiles_.find(lp.base()); it != profiles_.end())
        base = &it->second;
      else
        log("link profile '" + lp.name() + "': unknown base '" + lp.base() + "', using 'default'");
    } else if (auto it = base_profiles_.find(lp.name()); it != base_profiles_.end()) {
      base = &it->second;
    }
    profiles_[lp.name()] = apply_override(*base, lp);
  }
  warned_.clear();

  nodes_.clear();
  for (const auto& e : sc.entities()) {
    if (!keys::is_valid_entity_id(e.id())) {
      log("skip invalid entity id: " + e.id());
      continue;
    }
    Node& n = node_locked(e.id());
    n.kind = e.kind();
    n.side = e.side();
    n.profile_name = e.link_profile();
    n.stowed = n.initial_stowed = e.stowed();
    if (n.stowed) {
      n.alive = false;
      n.has_pos = false;
    } else if (e.has_initial() && e.initial().has_position()) {
      n.pos = to_geo(e.initial().position());
      n.has_pos = true;
    }
  }
  // DEC-078: controlling_gcs, 비면 시나리오의 첫 GCS(ID 정렬). Agent의 통제 GCS 규칙과 같다
  std::vector<std::string> gcs_ids;
  for (const auto& e : sc.entities())
    if (e.kind() == v1::ENTITY_KIND_GCS && keys::is_valid_entity_id(e.id())) gcs_ids.push_back(e.id());
  std::sort(gcs_ids.begin(), gcs_ids.end());
  heartbeats_.clear();
  for (const auto& e : sc.entities()) {
    const bool vehicle = e.kind() == v1::ENTITY_KIND_UAV || e.kind() == v1::ENTITY_KIND_FPV ||
                         !e.autonomy().ma_plugin().empty() || !e.autonomy().fa_plugin().empty();
    if (!vehicle || e.kind() == v1::ENTITY_KIND_GCS || !keys::is_valid_entity_id(e.id())) continue;
    const std::string gcs = !e.controlling_gcs().empty() ? e.controlling_gcs() : gcs_ids.empty() ? std::string() : gcs_ids[0];
    if (gcs.empty()) continue;
    if (!std::binary_search(gcs_ids.begin(), gcs_ids.end(), gcs)) {
      log(e.id() + ": controlling_gcs '" + gcs + "' is not a GCS, no heartbeat");
      continue;
    }
    heartbeats_.push_back(HeartbeatLink{gcs, e.id(), 0});
  }
  std::sort(heartbeats_.begin(), heartbeats_.end(), [](const HeartbeatLink& a, const HeartbeatLink& b) {
    return std::tie(a.gcs, a.uav) < std::tie(b.gcs, b.uav);
  });
  if (sc.has_run() && sc.run().seed() != 0) seed_ = sc.run().seed();
  required_.clear();
  if (sc.has_run())
    for (const auto& p : sc.run().participants())
      if (p != cfg_.participant_id) required_.push_back(p);
  done_frame_.clear();
  has_waiting_ = false;
  ticks_seen_ = 0;
  faults_.clear();
  jam_zones_.clear();
  reset_locked();
}

void Datalink::reset_locked() {
  channels_.clear();
  pending_.clear();
  overflow_.clear();
  overflow_dropped_ = 0;
  in_flight_.clear();
  tx_recv_.clear();
  rx_sent_.clear();
  peer_sent_.clear();
  state_plan_ = {};
  heartbeat_plan_ = {};
  for (auto& hb : heartbeats_) hb.sequence = 0;
  // IMP-LNK-035: 유효 outcome 모드 결정. 집계 누적 초기화
  {
    std::size_t comm = 0;
    for (const auto& [id, n] : nodes_)
      if (comm_node(n)) ++comm;
    OutcomeMode m = cfg_.outcome_mode;
    if (m == OutcomeMode::kAuto) m = comm <= cfg_.auto_threshold ? OutcomeMode::kBoth : OutcomeMode::kAggregate;
    emit_raw_ = m == OutcomeMode::kBoth;
    emit_agg_ = cfg_.aggregate_period_s > 0.0;
  }
  reset_aggregate_locked();
}

Datalink::Node& Datalink::node_locked(const std::string& id) {
  auto [it, inserted] = nodes_.try_emplace(id);
  if (inserted) it->second.id = id;
  return it->second;
}

const LinkProfile& Datalink::profile_locked(const Node& n) const {
  // IMP-LNK-026: string_view로 찾아 조회마다 이름 문자열을 만들지 않는다
  const std::string_view name = n.profile_name.empty() ? std::string_view(default_profile_name(n.kind))
                                                       : std::string_view(n.profile_name);
  if (auto it = profiles_.find(name); it != profiles_.end()) return it->second;
  if (auto w = warned_.find(name); w == warned_.end() || !w->second) {
    warned_[std::string(name)] = true;
    log("unknown link profile '" + std::string(name) + "', using 'default'");
  }
  return profiles_.at("default");
}

Datalink::Channel& Datalink::channel_locked(const std::string& src, const std::string& dst) {
  auto it = channels_.find(std::pair<std::string_view, std::string_view>(src, dst));
  if (it == channels_.end()) {
    const LinkProfile& p = profile_locked(nodes_.at(src));
    Channel ch{Rng(link_seed(seed_, src, dst)), {}, TokenBucket(p.bandwidth_bps, p.bucket_bytes, p.queue_len)};
    it = channels_.emplace(std::make_pair(src, dst), std::move(ch)).first;
  }
  return it->second;
}

bool Datalink::comm_node(const Node& n) const {
  if (n.stowed) return false;  // IMP-LNK-033 (DEC-138): 미발사 예약 슬롯은 브로드캐스트·link/state에서 제외
  // 무전기가 있는 엔티티: UAV·GCS·FPV, 또는 시나리오에 링크 프로파일을 지정한 엔티티
  return n.kind == v1::ENTITY_KIND_UAV || n.kind == v1::ENTITY_KIND_GCS || n.kind == v1::ENTITY_KIND_FPV ||
         !n.profile_name.empty();
}

bool Datalink::peers(const Node& a, const Node& b) const {
  return a.side == v1::SIDE_UNSPECIFIED || b.side == v1::SIDE_UNSPECIFIED || a.side == b.side;
}

// DEC-028: 엔티티가 재밍 영역 안이면 jammed. DEC-107(IMP-LNK-028): 그 영역의 owner가 엔티티 자신이면 그 영역은 건너뛴다.
// 다른 엔티티 소유 영역은 진영과 관계없이 그대로 본다. 수신 판정(static_check_locked)과 link/state(pair_state_locked)가
// 모두 이 함수를 쓴다
bool Datalink::jammed_locked(const Node& n) const {
  if (!n.has_pos) return false;
  for (const auto& [owner, z] : jam_zones_)
    if (owner != n.id && in_jam_area(n.pos, z)) return true;
  return false;
}

bool Datalink::cut_locked(const std::string& a, const std::string& b) const {
  auto is_gcs = [this](const std::string& id) {
    const auto it = nodes_.find(id);
    return it != nodes_.end() && it->second.kind == v1::ENTITY_KIND_GCS;
  };
  for (const auto& f : faults_) {
    if (f.entity != a && f.entity != b) continue;
    if (f.kind == v1::FAULT_KIND_LINK_CUT) return true;
    // GCS_LINK_CUT: 대상과 GCS 사이 링크. 대상이 GCS면 그 GCS의 모든 링크
    const std::string& other = f.entity == a ? b : a;
    if (is_gcs(other) || is_gcs(f.entity)) return true;
  }
  return false;
}

PairState Datalink::pair_state_locked(const Node& a, const Node& b) const {
  PairState ps;
  ps.dead = !a.alive || !b.alive;
  ps.cut = cut_locked(a.id, b.id);
  ps.jammed = jammed_locked(a) || jammed_locked(b);
  ps.known = a.has_pos && b.has_pos;
  if (!ps.known) return ps;
  const LinkProfile& pa = profile_locked(a);
  const LinkProfile& pb = profile_locked(b);
  ps.range_m = slant_range_m(a.pos, b.pos);
  ps.snr_db = std::min(snr_db(pa, pb, ps.range_m), snr_db(pb, pa, ps.range_m));
  ps.in_range = in_range(pa, pb, ps.range_m) && in_range(pb, pa, ps.range_m);
  ps.los = line_of_sight(terrain_, a.pos, b.pos, cfg_.los_step_m);
  return ps;
}

v1::DropReason Datalink::static_check_locked(const Node* src, const Node* dst) const {
  if (!src || !dst || !src->alive || !dst->alive) return v1::DROP_REASON_NODE_DEAD;
  if (cut_locked(src->id, dst->id)) return v1::DROP_REASON_FAULT_INJECTED;
  // DEC-009, DEC-028: 수신단이 재밍 영역 안이면 100% 손실. 송신단 위치는 보지 않는다
  if (jammed_locked(*dst)) return v1::DROP_REASON_JAMMED;
  if (!src->has_pos || !dst->has_pos) return v1::DROP_REASON_OUT_OF_RANGE;
  if (!in_range(profile_locked(*src), profile_locked(*dst), slant_range_m(src->pos, dst->pos)))
    return v1::DROP_REASON_OUT_OF_RANGE;
  if (!line_of_sight(terrain_, src->pos, dst->pos, cfg_.los_step_m)) return v1::DROP_REASON_NO_LOS;
  return v1::DROP_REASON_NONE;
}

// ---- 처리 ----

void Datalink::process_locked(Pending& p, std::vector<Out>& out) {
  if (p.env.dst_size() > 0) {
    std::vector<std::string> seen;
    for (const auto& d : p.env.dst()) {
      if (d == p.src || std::find(seen.begin(), seen.end(), d) != seen.end()) continue;
      if (!keys::is_valid_entity_id(d)) {
        log("skip invalid dst '" + d + "' from " + p.src);
        continue;
      }
      seen.push_back(d);
      route_locked(p, d, out);
    }
    return;
  }
  // 브로드캐스트: 같은 편(또는 편 미지정)의 무전기 엔티티 전체
  const auto src = nodes_.find(p.src);
  if (src == nodes_.end()) {
    if (!warned_["src:" + p.src]) {
      warned_["src:" + p.src] = true;
      log("broadcast from unknown entity " + p.src + " ignored");
    }
    return;
  }
  for (const auto& [id, n] : nodes_)
    if (id != p.src && comm_node(n) && peers(src->second, n)) route_locked(p, id, out);
}

std::size_t Datalink::route_count_locked(const Pending& p) const {
  if (p.env.dst_size() > 0) return static_cast<std::size_t>(p.env.dst_size());
  return std::max<std::size_t>(nodes_.size(), 1);
}

// 폭주로 버리는 입력. payload를 지워 메모리를 줄이고 기록 수에도 상한을 둔다
void Datalink::overflow_locked(Pending&& p) {
  if (overflow_.size() >= cfg_.max_overflow_outcomes) {
    ++overflow_dropped_;
    return;
  }
  p.env.clear_payload();
  overflow_.push_back(std::move(p));
}

void Datalink::flush_overflow_locked(std::vector<Out>& out) {
  for (const auto& p : overflow_) {
    if (p.env.dst_size() > 0) {
      for (const auto& d : p.env.dst())
        if (d != p.src && keys::is_valid_entity_id(d))
          outcome_locked(p.src, d, p.env, p.size, v1::DROP_REASON_QUEUE_OVERFLOW, p.tx_time_us, 0, out);
    } else {
      // 브로드캐스트는 수신자별로 펼치지 않고 송신자 한 건으로 기록한다
      outcome_locked(p.src, p.src, p.env, p.size, v1::DROP_REASON_QUEUE_OVERFLOW, p.tx_time_us, 0, out);
    }
  }
  if (!overflow_.empty() || overflow_dropped_ != 0) {
    log("input overflow: " + std::to_string(overflow_.size() + overflow_dropped_) + " messages dropped (" +
        std::to_string(overflow_dropped_) + " without outcome)");
  }
  overflow_.clear();
  overflow_dropped_ = 0;
}

void Datalink::route_locked(const Pending& p, const std::string& dst, std::vector<Out>& out) {
  const auto is = nodes_.find(p.src), id = nodes_.find(dst);
  const Node* s = is == nodes_.end() ? nullptr : &is->second;
  const Node* d = id == nodes_.end() ? nullptr : &id->second;
  v1::DropReason reason = static_check_locked(s, d);
  if (!s || !d) {
    outcome_locked(p.src, dst, p.env, p.size, reason, p.tx_time_us, 0, out);
    return;
  }

  // IMP-LNK-036: 멀티홉 P2P 중계 (기본 multihop_max_hops == 1이면 단홉 100% 동일)
  if (cfg_.multihop_max_hops >= 2 && p.env.iface() == v1::L1_INTERFACE_P2P &&
      (reason == v1::DROP_REASON_OUT_OF_RANGE || reason == v1::DROP_REASON_NO_LOS)) {
    std::map<std::string, std::string> parent;
    std::map<std::string, std::size_t> depth;
    std::deque<std::string> q;
    q.push_back(p.src);
    depth[p.src] = 0;
    bool found = false;
    while (!q.empty() && !found) {
      const std::string cur_id = q.front();
      q.pop_front();
      const std::size_t cur_d = depth[cur_id];
      if (cur_d >= cfg_.multihop_max_hops) continue;
      const Node& cur_node = nodes_.at(cur_id);
      for (const auto& [nid, n] : nodes_) {
        if (depth.count(nid)) continue;
        if (nid != dst) {
          if (!n.alive || n.stowed || !comm_node(n) || !peers(*s, n)) continue;
        }
        if (static_check_locked(&cur_node, &n) != v1::DROP_REASON_NONE) continue;
        parent[nid] = cur_id;
        depth[nid] = cur_d + 1;
        if (nid == dst) {
          found = true;
          break;
        }
        q.push_back(nid);
      }
    }
    if (found) {
      std::vector<std::string> path;
      for (std::string at = dst; at != p.src; at = parent[at]) path.push_back(at);
      path.push_back(p.src);
      std::reverse(path.begin(), path.end());

      Channel& e2e_ch = channel_locked(p.src, dst);
      ++e2e_ch.sent;
      std::uint64_t t_hop = p.tx_time_us;
      v1::DropReason hop_reason = v1::DROP_REASON_NONE;
      for (std::size_t h = 0; h + 1 < path.size(); ++h) {
        const Node& ha = nodes_.at(path[h]);
        Channel& hch = channel_locked(path[h], path[h + 1]);
        const LinkProfile& hprof = profile_locked(ha);
        std::uint64_t hop_depart = t_hop;
        if (!hch.bucket.admit(t_hop, p.size, hop_depart)) {
          hop_reason = v1::DROP_REASON_QUEUE_OVERFLOW;
          break;
        }
        if (hch.ge.lost(hprof.ge, hch.rng)) {
          hop_reason = v1::DROP_REASON_BURST_LOSS;
          break;
        }
        t_hop = hop_depart + sample_delay_us(hprof, hch.rng);
      }
      if (hop_reason == v1::DROP_REASON_NONE && in_flight_.size() >= cfg_.max_in_flight) {
        hop_reason = v1::DROP_REASON_QUEUE_OVERFLOW;
      }
      if (hop_reason == v1::DROP_REASON_NONE) {
        std::uint64_t& last = e2e_ch.last_arrive_us[static_cast<int>(p.env.iface())];
        const std::uint64_t arrive = std::max(t_hop, last);
        last = arrive;
        in_flight_.push_back(InFlight{arrive, p.tx_time_us, p.src, dst, p.suffix, p.size,
                                      std::make_shared<const v1::LinkEnvelope>(p.env)});
        return;
      }
      ++e2e_ch.lost;
      outcome_locked(p.src, dst, p.env, p.size, hop_reason, p.tx_time_us, 0, out);
      return;
    }
  }

  Channel& ch = channel_locked(p.src, dst);
  const LinkProfile& prof = profile_locked(*s);
  ++ch.sent;
  std::uint64_t depart = p.tx_time_us;
  if (reason == v1::DROP_REASON_NONE && !ch.bucket.admit(p.tx_time_us, p.size, depart))
    reason = v1::DROP_REASON_QUEUE_OVERFLOW;
  if (reason == v1::DROP_REASON_NONE && ch.ge.lost(prof.ge, ch.rng)) reason = v1::DROP_REASON_BURST_LOSS;
  if (reason == v1::DROP_REASON_NONE && in_flight_.size() >= cfg_.max_in_flight) reason = v1::DROP_REASON_QUEUE_OVERFLOW;
  if (reason == v1::DROP_REASON_NONE) {
    // DEC-102: 같은 (송신, 수신, 인터페이스) 링크는 송신 순서대로 전달한다. 지연 표본이 앞 메시지보다 짧아도 도착은
    // 직전 도착보다 앞서지 않는다. 같은 도착 시각이면 in_flight_ 순서(= 처리 순서)가 deliver_locked의 안정 정렬로
    // 유지된다. 처리 순서는 (tx 시각, priority, 송신, 키, seq)라 같은 키·우선순위 안에서는 송신 순서와 같다. 처리량 상한 대기(depart)와
    // 틱 상한 이월(다음 틱 처리)도 이 한 곳을 지난다. 브로드캐스트는 수신자별로 이 함수를 부르므로 수신자별 링크다
    std::uint64_t& last = ch.last_arrive_us[static_cast<int>(p.env.iface())];
    const std::uint64_t arrive = std::max(depart + sample_delay_us(prof, ch.rng), last);
    last = arrive;
    in_flight_.push_back(InFlight{arrive, p.tx_time_us, p.src, dst, p.suffix, p.size,
                                  std::make_shared<const v1::LinkEnvelope>(p.env)});
    return;
  }
  ++ch.lost;
  outcome_locked(p.src, dst, p.env, p.size, reason, p.tx_time_us, 0, out);
}

void Datalink::deliver_locked(std::vector<Out>& out) {
  auto due_end = std::stable_partition(in_flight_.begin(), in_flight_.end(),
                                       [this](const InFlight& f) { return f.arrive_us <= now_us_; });
  std::vector<InFlight> due(std::make_move_iterator(in_flight_.begin()), std::make_move_iterator(due_end));
  in_flight_.erase(in_flight_.begin(), due_end);
  std::stable_sort(due.begin(), due.end(), [](const InFlight& a, const InFlight& b) {
    return std::tie(a.arrive_us, a.src, a.dst) < std::tie(b.arrive_us, b.src, b.dst);
  });

  for (const auto& f : due) {
    // 전송 중에 수신자가 죽거나 링크 고장이 들어오면 버린다
    const auto id = nodes_.find(f.dst);
    v1::DropReason reason = v1::DROP_REASON_NONE;
    if (id == nodes_.end() || !id->second.alive)
      reason = v1::DROP_REASON_NODE_DEAD;
    else if (cut_locked(f.src, f.dst))
      reason = v1::DROP_REASON_FAULT_INJECTED;
    if (reason != v1::DROP_REASON_NONE) {
      if (auto it = channels_.find({f.src, f.dst}); it != channels_.end()) ++it->second.lost;
      outcome_locked(f.src, f.dst, *f.env, f.size, reason, f.tx_time_us, 0, out);
      continue;
    }
    // DEC-054: lockstep에서 틱 k가 내는 rx는 rx_time >= T_k다. 지연 0, 틱 사이 도착, 처리량 상한 이월이 모두 이 한 곳을
    // 지난다. realtime·free-run은 도착 시각을 그대로 쓴다. 링크별 도착이 단조(DEC-102)이고 T_k도 단조이므로 max를 해도
    // 같은 링크의 rx_time은 송신 순서대로 단조다
    const std::uint64_t rx_us = lockstep_ ? std::max(f.arrive_us, now_us_) : f.arrive_us;
    v1::LinkEnvelope env = *f.env;
    env.set_rx_time_us(rx_us);
    out.push_back(Out{"swarm/" + f.dst + "/rx/" + f.suffix, env.SerializeAsString(), encoding_of<v1::LinkEnvelope>()});
    outcome_locked(f.src, f.dst, *f.env, f.size, v1::DROP_REASON_NONE, f.tx_time_us, rx_us, out);
  }
}

void Datalink::emit_heartbeat_locked(HeartbeatLink& hb, std::vector<Out>& out) {
  if (const auto it = nodes_.find(hb.uav); it == nodes_.end() || it->second.stowed) return;  // IMP-LNK-033 (DEC-138)
  static const std::string kMsg(v1::GcsHeartbeat::descriptor()->name());
  static const std::string kSuffix = std::string(keys::to_string(keys::Iface::C2)) + "/" + kMsg;
  static const std::string kFullName(v1::GcsHeartbeat::descriptor()->full_name());

  ++hb.sequence;  // 링크 판정 전에 올린다. 끊긴 구간은 수신 측에서 번호 공백으로 보인다
  v1::GcsHeartbeat beat;
  auto* h = beat.mutable_header();
  h->set_source(hb.gcs);
  h->set_frame(frame_);
  h->set_sim_time_us(now_us_);
  h->set_seq(hb.sequence);
  beat.set_sequence(hb.sequence);

  v1::LinkEnvelope env;
  *env.mutable_header() = *h;
  env.set_publisher(cfg_.participant_id);
  env.add_dst(hb.uav);
  env.set_iface(v1::L1_INTERFACE_C2);
  env.set_msg_type(kFullName);
  env.set_payload(beat.SerializeAsString());
  const std::size_t size = env.ByteSizeLong();
  Pending p{now_us_, env.priority(), hb.gcs, keys::tx(hb.gcs, keys::Iface::C2, kMsg), hb.sequence, 0, kSuffix, size,
            std::move(env)};
  route_locked(p, hb.uav, out);
}

// DEC-078, DEC-136(O-43): GCS Heartbeat를 DEC-084와 같은 주기 창·슬롯 패턴으로 분산 발행한다.
// 창 w = now / 주기의 첫 틱에서 정렬된 heartbeats_((GCS, 기체) 순, 크기 N)의 i번째 대상에
// 슬롯 floor(i·S/N)(S = 주기 / dt, 예정 시각 = 창 시작 + k·dt)를 배정해 틱당 최대 ceil(N/S)건만 라우팅한다.
// 50 Hz·1 Hz 기본 설정에서 50프레임에 균등 분산되어 1 Hz 프레임 스파이크(O-43)를 해소한다.
// 모의 시간·dt·정렬된 대상 순서로만 정해지므로 lockstep에서 실행마다 같고, tx 키를 거치지 않아
// DEC-044 장벽과 무관하며 처리량 상한·입력 큐 폭주에도 밀리지 않는다.
void Datalink::heartbeats_locked(std::vector<Out>& out) {
  if (cfg_.heartbeat_hz <= 0.0 || heartbeats_.empty()) {
    heartbeat_plan_ = {};
    return;
  }
  const auto period_us =
      std::max<std::uint64_t>(1, static_cast<std::uint64_t>(std::llround(1e6 / cfg_.heartbeat_hz)));
  const std::uint64_t window = now_us_ / period_us;
  HeartbeatPlan& pl = heartbeat_plan_;
  if (pl.valid && (pl.window != window || pl.period_us != period_us || pl.due_us.size() != heartbeats_.size())) {
    if (pl.due_us.size() == heartbeats_.size()) {
      for (; pl.next < heartbeats_.size(); ++pl.next) emit_heartbeat_locked(heartbeats_[pl.next], out);
    }
    pl.valid = false;
  }
  if (!pl.valid) {
    pl = HeartbeatPlan{};
    pl.valid = true;
    pl.window = window;
    pl.period_us = period_us;
    const std::uint64_t start = window * period_us;
    const std::uint64_t dt = dt_us_ > 0 && dt_us_ < period_us ? dt_us_ : period_us;
    const std::uint64_t slots = period_us / dt;
    const auto n = static_cast<std::uint64_t>(heartbeats_.size());
    pl.due_us.reserve(heartbeats_.size());
    for (std::uint64_t i = 0; i < n; ++i) pl.due_us.push_back(start + (i * slots / n) * dt);
  }
  for (; pl.next < heartbeats_.size() && pl.due_us[pl.next] <= now_us_; ++pl.next)
    emit_heartbeat_locked(heartbeats_[pl.next], out);
}

// DEC-084: link/state를 주기 창 안의 틱에 나눠 낸다. 창 w = now / 주기의 첫 틱에서 그때의 쌍 목록(a < b 사전순)을 정하고,
// i번째 쌍을 슬롯 floor(i·S/N)(S = 주기 / dt, 슬롯 k의 예정 시각 = 창 시작 + k·dt)에 둔다. 쌍의 값은 그 쌍을 내는 틱의 상태다.
// 모의 시간·dt·쌍 목록으로만 정해지므로 lockstep에서 실행마다 같다(DEC-005, DEC-039). 쌍마다 창당 정확히 1건이다:
// - 창이 바뀔 때 남은 쌍(틱을 건너뛰었거나 주기를 바꾼 경우)은 그 틱에 먼저 낸다
// - 창 중간에 생긴 쌍(스폰·종류 변경)은 다음 창부터 낸다. 죽은 엔티티의 쌍은 DOWN으로 계속 낸다
void Datalink::publish_states_locked(std::vector<Out>& out) {
  if (cfg_.state_period_s <= 0.0) {
    state_plan_ = {};
    return;
  }
  const auto period_us =
      std::max<std::uint64_t>(1, static_cast<std::uint64_t>(std::llround(cfg_.state_period_s * 1e6)));
  const std::uint64_t window = now_us_ / period_us;
  StatePlan& pl = state_plan_;
  if (pl.valid && (pl.window != window || pl.period_us != period_us)) {
    for (; pl.next < pl.pairs.size(); ++pl.next) emit_state_locked(*pl.pairs[pl.next].first, *pl.pairs[pl.next].second, out);
    pl.valid = false;
  }
  if (!pl.valid) {
    pl = StatePlan{};
    pl.valid = true;
    pl.window = window;
    pl.period_us = period_us;
    std::vector<const Node*> comm;
    for (const auto& [id, n] : nodes_)
      if (comm_node(n)) comm.push_back(&n);
    for (std::size_t i = 0; i < comm.size(); ++i)
      for (std::size_t j = i + 1; j < comm.size(); ++j)
        if (peers(*comm[i], *comm[j])) pl.pairs.emplace_back(comm[i], comm[j]);
    const std::uint64_t start = window * period_us;
    const std::uint64_t dt = dt_us_ > 0 && dt_us_ < period_us ? dt_us_ : period_us;
    const std::uint64_t slots = period_us / dt;
    const auto n = static_cast<std::uint64_t>(pl.pairs.size());
    pl.due_us.reserve(pl.pairs.size());
    for (std::uint64_t i = 0; i < n; ++i) pl.due_us.push_back(start + (i * slots / n) * dt);
  }
  for (; pl.next < pl.pairs.size() && pl.due_us[pl.next] <= now_us_; ++pl.next)
    emit_state_locked(*pl.pairs[pl.next].first, *pl.pairs[pl.next].second, out);
}

// IMP-LNK-026: 계획의 Node 포인터로 바로 낸다(ID 재조회 없음). 채널은 string_view 쌍으로 찾고, LinkState 메시지와
// encoding 문자열은 재사용한다. 값·순서·바이트는 이전과 같다
void Datalink::emit_state_locked(const Node& a, const Node& b, std::vector<Out>& out) {
  if (!comm_node(a) || !comm_node(b) || !peers(a, b)) return;  // 창 중간에 종류·편이 바뀐 경우
  {
    {
      const PairState ps = pair_state_locked(a, b);

      std::uint64_t sent = 0, lost = 0;
      using Key = std::pair<std::string_view, std::string_view>;
      for (const Key& k : {Key(a.id, b.id), Key(b.id, a.id)}) {
        if (auto it = channels_.find(k); it != channels_.end()) {
          sent += it->second.sent;
          lost += it->second.lost;
          it->second.sent = it->second.lost = 0;
        }
      }
      const double loss = sent ? static_cast<double>(lost) / static_cast<double>(sent) : 0.0;

      v1::LinkState& st = state_msg_;
      auto* h = st.mutable_header();
      h->set_sim_time_us(now_us_);
      h->set_frame(frame_);
      h->set_source(cfg_.participant_id);
      h->set_seq(state_seq_++);
      st.set_a(a.id);
      st.set_b(b.id);
      st.set_snr_db(ps.snr_db);
      st.set_loss_rate(loss);
      st.set_los(ps.known && ps.los);
      st.set_jammed(ps.jammed);
      const LinkProfile& pa = profile_locked(a);
      const LinkProfile& pb = profile_locked(b);
      const bool unlimited = pa.unlimited_range || pb.unlimited_range;
      if (!ps.known || ps.dead || ps.cut || ps.jammed || !ps.in_range || !ps.los)
        st.set_state(v1::LINK_STATE_KIND_DOWN);
      else if ((!unlimited && ps.snr_db < std::max(pa.snr_min_db, pb.snr_min_db) + cfg_.degraded_margin_db) ||
               loss >= cfg_.degraded_loss_rate)
        st.set_state(v1::LINK_STATE_KIND_DEGRADED);
      else
        st.set_state(v1::LINK_STATE_KIND_UP);
      Out& o = out.emplace_back(Out{keys::link_state(a.id, b.id), {}, encoding_of<v1::LinkState>()});
      if (!st.SerializeToString(&o.bytes)) o.bytes.clear();  // SerializeAsString과 같다(실패 시 빈 값)
    }
  }
}

void Datalink::outcome_locked(const std::string& src, const std::string& dst, const v1::LinkEnvelope& env,
                              std::size_t size, v1::DropReason reason, std::uint64_t tx_us, std::uint64_t rx_us,
                              std::vector<Out>& out) {
  if (emit_agg_) {
    const bool delivered = reason == v1::DROP_REASON_NONE;
    const float lat = delivered && rx_us >= tx_us ? static_cast<float>(static_cast<double>(rx_us - tx_us) * 1e-3) : 0.0f;
    EntAcc& ea = agg_ent_[src];
    PairAcc& pa = agg_pair_[{src, dst}];
    if (delivered) {
      ++ea.deliv;
      ++pa.deliv;
      ea.lat.push_back(lat);
      pa.lat.push_back(lat);
      agg_lat_.push_back(lat);
    } else {
      ++ea.drop;
      ++pa.drop;
      ++ea.reasons[static_cast<std::uint32_t>(reason)];
      ++pa.reasons[static_cast<std::uint32_t>(reason)];
    }
  }
  if (!emit_raw_ && watched_.find(src) == watched_.end() && watched_.find(dst) == watched_.end()) return;
  v1::LinkOutcome o;
  o.set_src(src);
  o.set_dst(dst);
  o.set_seq(env.header().seq());
  o.set_iface(env.iface());
  o.set_msg_type(env.msg_type());
  o.set_size_bytes(static_cast<std::uint32_t>(size));
  o.set_outcome(reason == v1::DROP_REASON_NONE ? v1::LINK_OUTCOME_KIND_DELIVERED : v1::LINK_OUTCOME_KIND_DROPPED);
  o.set_reason(reason);
  o.set_tx_time_us(tx_us);
  o.set_rx_time_us(rx_us);
  out.push_back(Out{keys::link_outcome(src, dst), o.SerializeAsString(), encoding_of<v1::LinkOutcome>()});
}

void Datalink::publish(std::vector<Out>& out) {
  for (const auto& o : out) {
    constexpr std::string_view kPrefix = "swarm/";
    const std::string_view key = o.key;
    const auto slash = key.find('/', kPrefix.size());
    if (key.substr(0, kPrefix.size()) == kPrefix && slash != std::string_view::npos && key.substr(slash, 4) == "/rx/") {
      std::lock_guard lock(mu_);
      const std::string_view e = key.substr(kPrefix.size(), slash - kPrefix.size());
      if (auto it = rx_sent_.find(e); it != rx_sent_.end())
        ++it->second;
      else
        rx_sent_.emplace(std::string(e), 1);
    }
  }
  for (const auto& o : out) {
    Bus& target = std::string_view(o.key).starts_with("swarm/") ? l1_bus_ : bus_;
    target.put(o.key, std::span(reinterpret_cast<const std::uint8_t*>(o.bytes.data()), o.bytes.size()), o.encoding);
  }
}

// ---- IMP-LNK-035: 1 Hz 링크 집계 (OPN-034) ----

bool Datalink::raw_outcomes_enabled() const {
  std::lock_guard lock(mu_);
  return emit_raw_;
}

void Datalink::watch_outcomes(const std::vector<std::string>& ids) {
  std::lock_guard lock(mu_);
  watched_.clear();
  for (const auto& id : ids) {
    if (watched_.size() >= cfg_.max_watch) break;
    if (keys::is_valid_entity_id(id)) watched_.insert(id);
  }
}

void Datalink::reset_aggregate_locked() {
  agg_ent_.clear();
  agg_pair_.clear();
  agg_lat_.clear();
  agg_start_us_ = 0;
  agg_seq_ = 0;
}

void Datalink::count_tx_locked(const Pending& p) {
  if (!emit_agg_) return;
  EntAcc& ea = agg_ent_[p.src];
  ++ea.tx;
  ea.bytes += p.size;
}

namespace {
float percentile(std::vector<float>& v, double q) {
  if (v.empty()) return 0.0f;
  std::sort(v.begin(), v.end());
  std::size_t idx = static_cast<std::size_t>(std::ceil(q * static_cast<double>(v.size())));
  if (idx > 0) --idx;
  return v[std::min(idx, v.size() - 1)];
}
std::uint32_t top_reason(const std::map<std::uint32_t, std::uint32_t>& m) {
  std::uint32_t best = 0, n = 0;
  for (const auto& [r, c] : m)
    if (c > n) {
      best = r;
      n = c;
    }
  return best;
}
}  // namespace

void Datalink::publish_aggregate_locked(std::vector<Out>& out) {
  if (!emit_agg_) return;
  std::map<std::string, std::uint32_t> depth;
  for (const auto& p : pending_) ++depth[p.src];
  for (const auto& [e, n] : depth) {
    EntAcc& ea = agg_ent_[e];
    ea.qmax = std::max(ea.qmax, n);
  }
  const std::uint64_t period_us = static_cast<std::uint64_t>(cfg_.aggregate_period_s * 1e6);
  if (period_us == 0 || now_us_ < agg_start_us_ + period_us) return;

  v1::LinkStatsAggregate agg;
  agg.mutable_header()->set_sim_time_us(now_us_);
  agg.mutable_header()->set_seq(++agg_seq_);
  agg.set_window_us(now_us_ - agg_start_us_);
  std::uint32_t tx = 0, deliv = 0, drop = 0;
  std::map<std::uint32_t, std::uint32_t> reasons;
  for (auto& [id, ea] : agg_ent_) {
    auto* e = agg.add_entities();
    e->set_entity_id(id);
    e->set_tx_packets(ea.tx);
    e->set_delivered_outcomes(ea.deliv);
    e->set_dropped_outcomes(ea.drop);
    e->set_tx_bytes(ea.bytes);
    for (const auto& [r, c] : ea.reasons) {
      (*e->mutable_drop_by_reason())[r] = c;
      reasons[r] += c;
    }
    e->set_latency_p50_ms(percentile(ea.lat, 0.50));
    e->set_latency_p95_ms(percentile(ea.lat, 0.95));
    e->set_queue_depth_max(ea.qmax);
    tx += ea.tx;
    deliv += ea.deliv;
    drop += ea.drop;
  }
  agg.set_total_tx_packets(tx);
  agg.set_total_delivered(deliv);
  agg.set_total_dropped(drop);
  for (const auto& [r, c] : reasons) (*agg.mutable_total_drop_by_reason())[r] = c;
  agg.set_global_latency_p50_ms(percentile(agg_lat_, 0.50));
  agg.set_global_latency_p95_ms(percentile(agg_lat_, 0.95));

  struct Hot {
    double loss;
    std::uint32_t drop;
    const std::pair<std::string, std::string>* key;
    PairAcc* acc;
  };
  std::vector<Hot> hot;
  for (auto& [k, pa] : agg_pair_) {
    if (pa.drop == 0) continue;
    const double loss = static_cast<double>(pa.drop) / static_cast<double>(pa.drop + pa.deliv);
    if (loss > 0.05) hot.push_back(Hot{loss, pa.drop, &k, &pa});
  }
  std::sort(hot.begin(), hot.end(), [](const Hot& a, const Hot& b) {
    if (a.loss != b.loss) return a.loss > b.loss;
    if (a.drop != b.drop) return a.drop > b.drop;
    return *a.key < *b.key;
  });
  if (hot.size() > cfg_.aggregate_top_k) hot.resize(cfg_.aggregate_top_k);
  for (const auto& h : hot) {
    auto* pr = agg.add_hot_pairs();
    pr->set_src(h.key->first);
    pr->set_dst(h.key->second);
    pr->set_delivered(h.acc->deliv);
    pr->set_dropped(h.acc->drop);
    pr->set_top_drop_reason(static_cast<v1::DropReason>(top_reason(h.acc->reasons)));
    pr->set_latency_p95_ms(percentile(h.acc->lat, 0.95));
    pr->set_snr_db_avg(0.0f);  // 판정 시점 SNR은 누적하지 않는다(미지원)
  }
  const bool active = tx != 0 || deliv != 0 || drop != 0;
  if (active) out.push_back(Out{std::string(keys::kLinkStatsAggregate), agg.SerializeAsString(), encoding_of<v1::LinkStatsAggregate>()});
  agg_ent_.clear();
  agg_pair_.clear();
  agg_lat_.clear();
  agg_start_us_ = now_us_;
}

}  // namespace swarm::lnk
