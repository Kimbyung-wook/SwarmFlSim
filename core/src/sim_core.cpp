// IMP-CORE-002, IMP-CORE-004: 프레임 스케줄러, 실행 모드, onboard 입출력
// IMP-CORE-009: 지면 충돌, IMP-CORE-011: 고장 주입, IMP-CORE-013: 동역학 매개변수
// IMP-CORE-024: 활성 재밍 구역 1 s 재발행 (DEC-052)
// IMP-CORE-026: DEM 아래 시작 공중 엔티티 경고·시작 프레임 kill (DEC-060)
// IMP-CORE-028: onboard/<id>/SystemStatus 발행 (DEC-073)
// IMP-CORE-029·030: 항법·제어 일괄 메시지 (DEC-081)
// IMP-CORE-031: 모의 시각 기준 RunSpec.epoch_utc_us 채우기 (DEC-098)
// IMP-CORE-032: sim/ctrl/scenario 조회 응답 (DEC-109)
// IMP-CORE-033: onboard/<id>/WeaponEngagementZone 발행 및 StrikeActivity.time_to_impact_s 전달 (DEC-119, DEC-124)
// IMP-CORE-034: KinematicState.acceleration_ned_mps2 채움 (DEC-134)
// IMP-CORE-035: 1 Hz SystemStatus 50프레임 위상 분산 발행 (DEC-136, O-44)
// IMP-CORE-037: 엔티티 동역학 적분 정적 블록 분할 병렬화 (REQ-PRF-002, DEC-005 결정성 보존)
#include "swarm/core/sim_core.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <limits>
#include <cstdio>
#include <set>
#include <stdexcept>
#include <thread>

#include "swarm/api/keys.hpp"
#include "swarm/dyn/dof5_f16.hpp"
#include "swarm/dyn/geo.hpp"
#include "swarm/dyn/models.hpp"
#include "swarm/dyn/terrain.hpp"
#include "swarm/v1/mp.pb.h"
#include "swarm/v1/truth.pb.h"

namespace swarm::core {

namespace {

constexpr std::uint64_t kZonePeriodUs = 1'000'000;  // JamZone 재발행 주기 (DEC-052)
constexpr std::uint64_t kSystemStatusPeriodUs = 1'000'000;  // SystemStatus 주기 발행 (DEC-073)
constexpr std::uint64_t kExternalStaleUs = 200'000;  // IMP-CORE-041 (DEC-145): EXTERNAL 200 ms 미수신 시 DEGRADED

// 지면 판정 대상인 공중 엔티티 (DEC-060). 지상 엔티티(GCS·지상 표적·재머 기지)는 지형 높이에 둔다
bool airborne(v1::EntityKind k) {
  return k == v1::ENTITY_KIND_UAV || k == v1::ENTITY_KIND_AIR_TARGET || k == v1::ENTITY_KIND_MISSILE ||
         k == v1::ENTITY_KIND_FPV;
}

template <class T>
bool parse(const Sample& s, T& msg) {
  return msg.ParseFromArray(s.payload.data(), static_cast<int>(s.payload.size()));
}

// onboard/<id>/<msg> → <id>
std::string onboard_entity(const std::string& key) {
  const auto a = key.find('/');
  const auto b = key.find('/', a + 1);
  return key.substr(a + 1, b - a - 1);
}

std::string state_name(v1::SimRunState s) { return v1::SimRunState_Name(s); }

// IMP-CORE-039: 동역학 모델별 정규화 추력/속도 소모 계수 [0.2..1.0]
double burn_factor(const dyn::DynamicsModel* model, std::span<const double> x, std::span<const double> u) {
  if (!model) return 0.0;
  if (dynamic_cast<const dyn::Dof5F16Model*>(model) && u.size() > dyn::Dof5F16Model::kThrottleCmd) {
    const double th = std::clamp(u[dyn::Dof5F16Model::kThrottleCmd] / 1.5, 0.0, 1.0);
    return 0.2 + 0.8 * th;
  }
  if (dynamic_cast<const dyn::Dof6Model*>(model) && u.size() > dyn::Dof6Model::kThrottleCmd) {
    const double th = std::clamp(u[dyn::Dof6Model::kThrottleCmd], 0.0, 1.0);
    return 0.2 + 0.8 * th;
  }
  if (x.size() > 3) {
    const double vmax = std::max(model->get_param("max_speed_mps"), 1.0);
    return std::clamp(std::abs(x[3]) / vmax, 0.2, 1.0);
  }
  return 1.0;
}

}  // namespace

// IMP-CORE-040: 시드 결정론적 가우시안 항법 잡음 훅 (NavigationReport 전용, truth/state 무오염)
NavNoiseFn make_gaussian_nav_noise(double pos_sigma_m, double vel_sigma_mps) {
  return [pos_sigma_m, vel_sigma_mps](const std::string& /*entity_id*/, v1::NavigationReport& nav, std::mt19937_64& rng) {
    std::normal_distribution<double> nd(0.0, 1.0);
    auto* ks = nav.mutable_kinematics();
    if (pos_sigma_m > 0.0) {
      auto* p = ks->mutable_position();
      const double dn = pos_sigma_m * nd(rng);
      const double de = pos_sigma_m * nd(rng);
      const double dd = pos_sigma_m * nd(rng);
      const double lat_rad = p->lat_deg() * dyn::geo::kDegToRad;
      const double cos_lat = std::max(std::cos(lat_rad), 1e-4);
      const double R = dyn::geo::kWgs84A + p->alt_m();
      p->set_lat_deg(p->lat_deg() + (dn / R) * dyn::geo::kRadToDeg);
      p->set_lon_deg(p->lon_deg() + (de / (R * cos_lat)) * dyn::geo::kRadToDeg);
      p->set_alt_m(p->alt_m() - dd);
    }
    if (vel_sigma_mps > 0.0) {
      auto* v = ks->mutable_velocity_ned_mps();
      v->set_x(v->x() + vel_sigma_mps * nd(rng));
      v->set_y(v->y() + vel_sigma_mps * nd(rng));
      v->set_z(v->z() + vel_sigma_mps * nd(rng));
    }
  };
}

// IMP-CORE-037 (REQ-PRF-002): 엔티티 동역학 적분용 상주 워커 스레드풀.
// 정적 블록 분할로 워커별 독립 엔티티·버퍼를 적분하고, 메인 스레드가 인덱스 오름차순으로 결과를 반영해
// lockstep 비트 단위 결정성(DEC-005)을 보존한다.
class SimCore::DynWorkerPool {
 public:
  explicit DynWorkerPool(std::size_t total_threads) : total_threads_(std::max<std::size_t>(1, total_threads)) {
    const std::size_t bg = total_threads_ > 1 ? total_threads_ - 1 : 0;
    workers_.reserve(bg);
    for (std::size_t w = 1; w <= bg; ++w) {
      workers_.emplace_back([this, w] { worker_loop(w); });
    }
  }

  ~DynWorkerPool() {
    {
      std::lock_guard lock(mu_);
      stop_ = true;
    }
    cv_start_.notify_all();
    for (auto& t : workers_) {
      if (t.joinable()) t.join();
    }
  }

  std::size_t max_threads() const { return total_threads_; }

  template <class Fn>
  void run(std::size_t active_threads, Fn&& fn) {
    const std::size_t n = std::clamp<std::size_t>(active_threads, 1, total_threads_);
    if (n <= 1) {
      fn(0, 1);
      return;
    }
    std::function<void(std::size_t, std::size_t)> job = std::ref(fn);
    {
      std::lock_guard lock(mu_);
      job_ = &job;
      active_ = n;
      remaining_.store(n - 1, std::memory_order_release);
      ++gen_;
    }
    cv_start_.notify_all();
    fn(0, n);
    if (remaining_.load(std::memory_order_acquire) != 0) {
      std::unique_lock lock(mu_);
      cv_done_.wait(lock, [this] { return remaining_.load(std::memory_order_acquire) == 0; });
    }
    {
      std::lock_guard lock(mu_);
      job_ = nullptr;
      active_ = 0;
    }
  }

 private:
  void worker_loop(std::size_t worker_id) {
    std::uint64_t seen = 0;
    for (;;) {
      const std::function<void(std::size_t, std::size_t)>* job = nullptr;
      std::size_t active = 0;
      {
        std::unique_lock lock(mu_);
        cv_start_.wait(lock, [this, seen] { return stop_ || gen_ != seen; });
        if (stop_) return;
        seen = gen_;
        if (worker_id < active_) {
          job = job_;
          active = active_;
        }
      }
      if (job) {
        (*job)(worker_id, active);
        if (remaining_.fetch_sub(1, std::memory_order_acq_rel) == 1) {
          std::lock_guard lock(mu_);
          cv_done_.notify_one();
        }
      }
    }
  }

  std::size_t total_threads_ = 1;
  std::vector<std::thread> workers_;
  std::mutex mu_;
  std::condition_variable cv_start_;
  std::condition_variable cv_done_;
  std::uint64_t gen_ = 0;
  std::size_t active_ = 0;
  const std::function<void(std::size_t, std::size_t)>* job_ = nullptr;
  std::atomic<std::size_t> remaining_{0};
  bool stop_ = false;
};

SimCore::SimCore(Bus& bus, DynamicsProvider provider, CoreConfig cfg)
    : bus_(bus), provider_(std::move(provider)), cfg_(std::move(cfg)) {
  keys::check_entity_id(cfg_.participant_id);
  // IMP-CORE-040: CLI/옵션 가우시안 항법 잡음 자동 연결 (기본 0.0이면 무잡음)
  if (!cfg_.nav_noise && (cfg_.nav_noise_pos_m > 0.0 || cfg_.nav_noise_vel_mps > 0.0)) {
    cfg_.nav_noise = make_gaussian_nav_noise(cfg_.nav_noise_pos_m, cfg_.nav_noise_vel_mps);
  }
  subs_.push_back(bus_.subscribe(keys::kSimCtrlCmd, [this](const Sample& s) {
    v1::SimCommand cmd;
    if (!parse(s, cmd)) return;
    submit(cmd);
  }));
  // IMP-CORE-030: 배치 전체를 받아 두고 적분 때 푼다 (DEC-081)
  subs_.push_back(bus_.subscribe(std::string(keys::kControlBatchAll), [this](const Sample& s) {
    v1::ControlBatch b;
    if (!parse(s, b)) return;
    std::string participant = s.key.substr(s.key.rfind('/') + 1);
    std::lock_guard lock(inbox_mu_);
    inbox_.control_batches[std::move(participant)].push_back(std::move(b));
  }));
  // IMP-CORE-041 (DEC-145): 외부 물리(PX4/ArduPilot SITL) 상태 입력 구독
  subs_.push_back(bus_.subscribe(std::string(keys::kExternalStateAll), [this](const Sample& s) {
    v1::ExternalState es;
    if (!parse(s, es)) return;
    std::string eid = onboard_entity(s.key);
    std::lock_guard lock(inbox_mu_);
    inbox_.external_states.emplace_back(std::move(eid), std::move(es));
  }));
  auto sub_cmd = [this](const char* pattern, auto member, auto tag) {
    using M = decltype(tag);
    subs_.push_back(bus_.subscribe(pattern, [this, member](const Sample& s) {
      M m;
      if (!parse(s, m)) return;
      std::lock_guard lock(inbox_mu_);
      (inbox_.*member).push_back({onboard_entity(s.key), std::move(m)});
    }));
  };
  sub_cmd("onboard/*/SensorCommand", &Inbox::sensor_cmds, v1::SensorCommand{});
  sub_cmd("onboard/*/JammerCommand", &Inbox::jammer_cmds, v1::JammerCommand{});
  sub_cmd("onboard/*/StrikeCommand", &Inbox::strike_cmds, v1::StrikeCommand{});
  subs_.push_back(bus_.subscribe("sim/clock/done/*", [this](const Sample& s) {
    v1::FrameDone d;
    if (!parse(s, d)) return;
    {
      std::lock_guard lock(inbox_mu_);
      inbox_.dones.push_back(std::move(d));
    }
    wake();
  }));
  // IMP-CORE-032: 조회에는 마지막 발행본 사본으로 답한다. 적재 전이면 빈 응답이다 (DEC-109).
  // 버스 스레드에서 불리며 잠금은 포인터 복사에만 쓰므로 시뮬레이션 루프를 막지 않는다
  try {
    subs_.push_back(bus_.serve(keys::kSimCtrlScenario, [reply = scenario_reply_](std::string_view) {
      std::shared_ptr<const Sample> cur;
      {
        std::lock_guard lock(reply->mu);
        cur = reply->sample;
      }
      std::vector<Sample> out;
      if (cur) out.push_back(*cur);
      return out;
    }));
  } catch (const std::logic_error& e) {
    log(std::string("scenario query disabled: ") + e.what());
  }
}

SimCore::~SimCore() { subs_.clear(); }

void SimCore::submit(const v1::SimCommand& cmd) {
  {
    std::lock_guard lock(inbox_mu_);
    inbox_.commands.push_back(cmd);
  }
  wake();
}

void SimCore::wake() {
  {
    std::lock_guard lock(wake_mu_);
    wake_flag_ = true;
  }
  wake_cv_.notify_one();
}

void SimCore::log(const std::string& msg) const {
  if (cfg_.log)
    cfg_.log(msg);
  else
    std::fprintf(stderr, "[swarm_core] %s\n", msg.c_str());
}

bool SimCore::load(const Scenario& sc) {
  if (state_ == v1::SIM_RUN_STATE_RUNNING || state_ == v1::SIM_RUN_STATE_PAUSED) {
    log("load rejected: reset first");
    return false;
  }
  EntityStore store;
  std::unique_ptr<payload::PayloadSystem> pay;
  std::set<std::string> parts(cfg_.participants.begin(), cfg_.participants.end());
  try {
    // IMP-CORE-017: 검증에 실패하면 기존 상태(시나리오·상태)를 그대로 두고 거부한다 (DEC-038)
    validate_scenario(sc);
    if (provider_.known_airframe)
      for (const auto& e : sc.entities)
        if (!e.airframe().empty() && !provider_.known_airframe(e.airframe()))
          throw std::invalid_argument("unknown airframe for " + e.id() + ": " + e.airframe());
    store.build(sc.entities, provider_);
    // IMP-CORE-022: 프로파일·재정의 오류는 적재 거부로 처리한다
    pay = std::make_unique<payload::PayloadSystem>(
        payload::ProfileLibrary::builtin(), sc.entities,
        provider_.terrain ? payload::make_terrain_los(*provider_.terrain) : payload::LosFn{}, provider_.terrain.get());
    parts.insert(sc.participants.begin(), sc.participants.end());
    for (const auto& p : parts) keys::check_entity_id(p);
  } catch (const std::exception& e) {
    log(std::string("load rejected: ") + e.what());
    return false;
  }

  scenario_ = sc;
  store_ = std::move(store);
  payload_ = std::move(pay);
  participants_.assign(parts.begin(), parts.end());
  sys_keys_.clear();
  for (std::size_t i = 0; i < store_.size(); ++i) sys_keys_.push_back(keys::onboard(store_.id(i), "SystemStatus"));
  id_order_.resize(store_.size());
  for (std::size_t i = 0; i < id_order_.size(); ++i) id_order_[i] = i;
  std::sort(id_order_.begin(), id_order_.end(), [&](std::size_t a, std::size_t b) { return store_.id(a) < store_.id(b); });
  onboard_order_.clear();
  for (const std::size_t i : id_order_)
    if (store_.has_onboard(i)) onboard_order_.push_back(i);

  mode_ = sc.mode == v1::RUN_MODE_UNSPECIFIED ? v1::RUN_MODE_REALTIME : sc.mode;
  frame_hz_ = sc.frame_hz;
  rate_ = mode_ == v1::RUN_MODE_REALTIME ? 1.0 : sc.rate;
  seed_ = sc.seed;
  fill_epoch();
  reset_run_state();
  ready_.clear();

  const auto now = Clock::now();
  publish_truth();
  publish_all_params();
  publish_scenario();
  last_params_wall_ = now;
  set_state(v1::SIM_RUN_STATE_LOADED, now);
  log("loaded scenario '" + sc.name + "', " + std::to_string(store_.size()) + " entities");
  // IMP-CORE-026: 적재는 계속하고 경고만 남긴다. 실행하면 시작 프레임에 kill한다 (DEC-060)
  for (const auto& b : below_start_) {
    char buf[64];
    std::snprintf(buf, sizeof buf, "alt %.1f m < terrain %.1f m", b.alt_m, b.terrain_m);
    log("warning: " + store_.id(b.index) + " starts below DEM terrain: " + buf +
        "; it will be killed (cause=ground) at the start frame (DEC-060)");
  }
  return true;
}

void SimCore::find_below_terrain_starts() {
  below_start_.clear();
  // 평지는 대상이 아니다(DEC-060은 DEM 지형 규칙)
  const auto* terrain = provider_.terrain.get();
  if (!terrain || dynamic_cast<const dyn::FlatTerrain*>(terrain)) return;
  for (std::size_t i = 0; i < store_.size(); ++i) {
    if (store_.stowed(i)) continue;  // IMP-CORE-036 (DEC-138): 미발사 예약 슬롯 제외
    const auto* model = store_.model(i);
    if (!model || !airborne(store_.kind(i))) continue;
    dyn::KinematicSample k;
    model->to_kinematic(store_.x(i), dyn::Environment{}, k);  // 위치만 쓴다
    const double h = terrain->elevation_m(k.lat_deg, k.lon_deg);
    if (k.alt_m < h) below_start_.push_back({i, k.alt_m, h});
  }
}

void SimCore::reset_run_state() {
  store_.reset();
  integrators_.clear();
  ground_events_.clear();
  for (std::size_t i = 0; i < store_.size(); ++i) {
    const auto* model = store_.model(i);
    integrators_.push_back(model && provider_.make_integrator ? provider_.make_integrator() : nullptr);
    ground_events_.push_back(model && provider_.make_ground_event ? provider_.make_ground_event(*model)
                                                                  : dyn::EventFn{});
  }
  faults_.clear();
  nav_seq_.assign(store_.size(), 0);
  nav_batch_seq_ = 0;
  frame_ = 0;
  sim_time_us_ = 0;
  frame_published_ = false;
  step_budget_ = 0;
  find_below_terrain_starts();
  done_.clear();
  for (const auto& p : participants_) done_[p] = 0;
  blocked_ = false;
  waiting_.clear();
  overruns_ = 0;
  rng_.seed(seed_);
  if (payload_) payload_->reset();
  weapons_.clear();
  onboard_seq_.clear();
  active_zones_.clear();
  next_zone_us_ = kZonePeriodUs;
  sys_last_sig_.assign(store_.size(), 0xFF);  // 첫 발행 프레임(0)에 초기 상태를 낸다
  sys_seq_.assign(store_.size(), 0);
  external_last_us_.assign(store_.size(), 0);
  external_seen_.assign(store_.size(), 0);
  std::lock_guard lock(inbox_mu_);
  inbox_.control_batches.clear();
  inbox_.dones.clear();
  inbox_.sensor_cmds.clear();
  inbox_.jammer_cmds.clear();
  inbox_.strike_cmds.clear();
  inbox_.external_states.clear();
}

bool SimCore::paced() const { return mode_ == v1::RUN_MODE_REALTIME || rate_ > 0.0; }

void SimCore::anchor(Clock::time_point now) {
  anchor_wall_ = now;
  anchor_frame_ = frame_;
}

SimCore::Clock::time_point SimCore::next_deadline() const {
  const double wall_s = static_cast<double>(frame_ - anchor_frame_ + 1) * dt_us_ * 1e-6 / rate_;
  return anchor_wall_ + std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(wall_s));
}

bool SimCore::barrier_ok() const {
  return std::all_of(done_.begin(), done_.end(), [&](const auto& kv) { return kv.second >= frame_ + 1; });
}

void SimCore::set_state(v1::SimRunState s, Clock::time_point now) {
  if (s != state_) log("state " + state_name(state_) + " -> " + state_name(s));
  state_ = s;
  publish_status(now);
}

void SimCore::handle_start(const v1::Start& s, Clock::time_point now) {
  if (state_ != v1::SIM_RUN_STATE_LOADED) {
    log("start rejected in " + state_name(state_));
    return;
  }
  const std::uint32_t hz = s.frame_hz() ? s.frame_hz() : frame_hz_;
  if (hz < 50 || hz > 100) {  // REQ-DYN-003
    log("start rejected: frame_hz must be 50..100, got " + std::to_string(hz));
    return;
  }
  const auto mode = s.mode() == v1::RUN_MODE_UNSPECIFIED ? mode_ : s.mode();
  if (mode != v1::RUN_MODE_REALTIME && !valid_rate(s.rate())) {  // IMP-CORE-017, DEC-038
    log("start rejected: rate must be finite and within 0.." + std::to_string(static_cast<int>(kMaxRate)) + ", got " +
        std::to_string(s.rate()));
    return;
  }
  mode_ = mode;
  frame_hz_ = hz;
  dt_us_ = 1000000u / hz;
  rate_ = mode_ == v1::RUN_MODE_REALTIME ? 1.0 : s.rate();
  if (s.seed()) seed_ = s.seed();
  rng_.seed(seed_);
  anchor(now);
  rate_wall_ = now;
  rate_sim_us_ = sim_time_us_;
  log("start mode=" + v1::RunMode_Name(mode_) + " hz=" + std::to_string(hz) + " rate=" + std::to_string(rate_) +
      " seed=" + std::to_string(seed_));
  set_state(v1::SIM_RUN_STATE_RUNNING, now);
}

void SimCore::handle_fault(const v1::InjectFault& f) {
  const auto kind = f.fault();
  // 링크 차단은 Datalink(WP4)가 sim/ctrl/cmd를 직접 구독해 처리한다.
  // Core는 SystemStatus의 link 상태로만 기록한다 (IMP-CORE-028, DEC-073)
  const bool link = kind == v1::FAULT_KIND_LINK_CUT || kind == v1::FAULT_KIND_GCS_LINK_CUT;
  const auto idx = store_.find(f.entity_id());
  if (!idx) {
    if (!link) log("fault: unknown entity " + f.entity_id());
    return;
  }
  const std::string name = v1::FaultKind_Name(kind);
  switch (kind) {
    case v1::FAULT_KIND_KILL:
      if (!f.clear() && store_.alive(*idx)) kill(*idx, "fault", sim_time_us_, frame_);
      return;
    case v1::FAULT_KIND_ENGINE:
    case v1::FAULT_KIND_NAV:
    case v1::FAULT_KIND_SENSOR:
    case v1::FAULT_KIND_LINK_CUT:
    case v1::FAULT_KIND_GCS_LINK_CUT:
      break;
    default:
      log("fault " + name + " ignored");
      return;
  }
  if (kind == v1::FAULT_KIND_ENGINE && (!store_.model(*idx) || !provider_.engine_out)) {
    log("fault ENGINE not supported for " + f.entity_id());
    return;
  }
  const auto key = std::make_pair(*idx, kind);
  if (f.clear()) {
    faults_.erase(key);
    log("fault " + name + " cleared on " + f.entity_id());
    return;
  }
  faults_[key] = f.duration_s() > 0.0
                     ? sim_time_us_ + static_cast<std::uint64_t>(std::llround(f.duration_s() * 1e6))
                     : std::numeric_limits<std::uint64_t>::max();
  // SENSOR 고장은 Payload 입력 sensor_fault로 넘겨 탐지를 막는다 (DEC-047)
  log("fault " + name + " on " + f.entity_id());
}

bool SimCore::fault_active(std::size_t i, v1::FaultKind kind) const {
  const auto it = faults_.find({i, kind});
  return it != faults_.end() && sim_time_us_ < it->second;
}

bool SimCore::fault_active(const std::string& entity_id, v1::FaultKind kind) const {
  const auto idx = store_.find(entity_id);
  return idx && fault_active(*idx, kind);
}

void SimCore::kill(std::size_t i, const char* cause, std::uint64_t sim_time_us, std::uint64_t frame) {
  store_.set_alive(i, false);
  store_.set_acc_ned(i, {0.0, 0.0, 0.0});
  v1::TruthEvent ev;
  auto* h = ev.mutable_header();
  h->set_sim_time_us(sim_time_us);
  h->set_frame(frame);
  h->set_source(cfg_.participant_id);
  h->set_seq(seq_event_++);
  ev.mutable_kill()->set_entity_id(store_.id(i));
  ev.mutable_kill()->set_cause(cause);
  publish(keys::truth_event("kill"), ev);
  log(std::string("kill ") + store_.id(i) + " cause=" + cause);
}

void SimCore::handle_set_params(const v1::SetParams& p) {
  // FA·MA 매개변수는 Agent 런타임이 처리한다
  if (p.owner() != v1::PARAM_OWNER_DYNAMICS) return;
  const auto idx = store_.find(p.entity_id());
  if (!idx || !store_.has_params(*idx)) {
    log("set_params: no dynamics parameters for " + p.entity_id());
    return;
  }
  const auto& rej = store_.apply_params(*idx, p.values(), true);
  for (const auto& r : rej) log("set_params " + p.entity_id() + "." + r.name() + " rejected: " + r.reason());
  publish_params(*idx);
}

void SimCore::publish_params(std::size_t i) {
  if (!store_.has_params(i)) return;
  v1::EntityParams ep;
  store_.fill_params(i, ep);
  ep.set_sim_time_us(sim_time_us_);
  publish(keys::sim_param(store_.id(i), "dynamics"), ep);
}

// IMP-CORE-031: 적재·Reset 직후와 대기 중 1초 재발행 모두 채운 기준 시각을 싣는다 (DEC-098)
void SimCore::publish_scenario() {
  v1::Scenario msg = to_proto(scenario_);
  msg.mutable_run()->set_epoch_utc_us(epoch_utc_us_);
  // IMP-CORE-032: 발행본과 같은 바이트·encoding을 조회 응답으로 둔다 (DEC-109)
  const std::string bytes = msg.SerializeAsString();
  auto sample = std::make_shared<Sample>(Sample{std::string(keys::kSimCtrlScenario),
                                                std::vector<std::uint8_t>(bytes.begin(), bytes.end()),
                                                protobuf_encoding(msg.GetDescriptor()->full_name())});
  {
    std::lock_guard lock(scenario_reply_->mu);
    scenario_reply_->sample = sample;
  }
  bus_.put(sample->key, sample->payload, sample->encoding);
}

// IMP-CORE-031: 시나리오에 적힌 값이 있으면 그대로, 없으면 지금의 벽시계 UTC로 채운다 (DEC-098)
void SimCore::fill_epoch() {
  if (scenario_.epoch_utc_us != 0) {
    epoch_utc_us_ = scenario_.epoch_utc_us;
    log("epoch_utc_us=" + std::to_string(epoch_utc_us_) + " (scenario)");
    return;
  }
  epoch_utc_us_ = cfg_.utc_now_us ? cfg_.utc_now_us()
                                  : std::chrono::duration_cast<std::chrono::microseconds>(
                                        std::chrono::system_clock::now().time_since_epoch())
                                        .count();
  log("epoch_utc_us=" + std::to_string(epoch_utc_us_) + " (wall clock)");
}

void SimCore::publish_all_params() {
  for (std::size_t i = 0; i < store_.size(); ++i) publish_params(i);
}

void SimCore::handle(const v1::SimCommand& cmd, Clock::time_point now) {
  using C = v1::SimCommand;
  switch (cmd.cmd_case()) {
    case C::kLoad:
      try {
        load(cmd.load().has_scenario() ? from_proto(cmd.load().scenario())
                                       : parse_scenario_json(cmd.load().scenario_json()));
      } catch (const std::exception& e) {
        log(std::string("load failed: ") + e.what());
      }
      break;
    case C::kStart:
      handle_start(cmd.start(), now);
      break;
    case C::kPause:
      if (state_ == v1::SIM_RUN_STATE_RUNNING) set_state(v1::SIM_RUN_STATE_PAUSED, now);
      break;
    case C::kResume:
      if (state_ == v1::SIM_RUN_STATE_PAUSED) {
        step_budget_ = 0;
        anchor(now);
        set_state(v1::SIM_RUN_STATE_RUNNING, now);
      }
      break;
    case C::kStep:
      if (state_ == v1::SIM_RUN_STATE_PAUSED) step_budget_ += cmd.step().frames();
      else log("step ignored: not paused");
      break;
    case C::kSetRate:
      if (mode_ == v1::RUN_MODE_REALTIME) {
        log("set_rate ignored in REALTIME");
      } else if (!valid_rate(cmd.set_rate().rate())) {  // IMP-CORE-017, DEC-038
        log("set_rate rejected: rate must be finite and within 0.." + std::to_string(static_cast<int>(kMaxRate)) +
            ", got " + std::to_string(cmd.set_rate().rate()));
      } else {
        rate_ = cmd.set_rate().rate();
        anchor(now);
        publish_status(now);
      }
      break;
    case C::kReset:
      if (state_ == v1::SIM_RUN_STATE_IDLE) break;
      reset_run_state();
      fill_epoch();  // 시나리오에 적힌 값이 없을 때만 다시 채운다 (DEC-098)
      publish_truth();
      publish_all_params();
      publish_scenario();
      last_params_wall_ = now;
      set_state(v1::SIM_RUN_STATE_LOADED, now);
      break;
    case C::kShutdown:
      set_state(v1::SIM_RUN_STATE_STOPPED, now);
      break;
    case C::kFault:
      handle_fault(cmd.fault());
      break;
    case C::kSetParams:
      handle_set_params(cmd.set_params());
      break;
    case C::CMD_NOT_SET:
      break;
  }
}

bool SimCore::poll(Clock::time_point now) {
  Inbox in;
  {
    std::lock_guard lock(inbox_mu_);
    in.commands.swap(inbox_.commands);
    in.dones.swap(inbox_.dones);
  }
  for (const auto& d : in.dones) {
    auto it = done_.find(d.participant());
    if (it == done_.end()) continue;
    // 첫 틱 전의 FrameDone{frame=0}은 준비 신호다 (DEC-037)
    if (frame_ == 0 && !frame_published_) ready_.insert(d.participant());
    else it->second = std::max(it->second, d.frame() + 1);
  }
  for (const auto& c : in.commands) handle(c, now);

  if (state_ != v1::SIM_RUN_STATE_RUNNING && state_ != v1::SIM_RUN_STATE_STOPPED &&
      now - last_status_wall_ >= std::chrono::seconds(1))
    publish_status(now);
  if (state_ == v1::SIM_RUN_STATE_LOADED && now - last_params_wall_ >= std::chrono::seconds(1)) {
    publish_all_params();
    publish_scenario();
    last_params_wall_ = now;
  }

  if (state_ != v1::SIM_RUN_STATE_RUNNING && blocked_) {  // 정지·중단하면 대기 표시를 거둔다. status는 1초 안에 나간다
    blocked_ = false;
    waiting_.clear();
  }
  const bool stepping = state_ == v1::SIM_RUN_STATE_PAUSED && step_budget_ > 0;
  if (state_ != v1::SIM_RUN_STATE_RUNNING && !stepping) return false;
  if (!frame_published_) {
    // lockstep은 참여자 전원이 준비되어야 첫 틱을 낸다. 시작 후 동적 참여는 없다 (DEC-037)
    if (mode_ == v1::RUN_MODE_LOCKSTEP && frame_ == 0 && ready_.size() < done_.size()) {
      // 준비 대기 중에도 시나리오를 1초마다 재발행해 늦게 켠 참여자가 받게 한다
      if (now - last_params_wall_ >= std::chrono::seconds(1)) {
        publish_scenario();
        last_params_wall_ = now;
      }
      update_waiting(now, true);
      log_waiting(now, true);
      return false;
    }
    clear_waiting(now);
    if (frame_ == 0) anchor(now);
    publish_frame();
  }
  if (mode_ == v1::RUN_MODE_LOCKSTEP && !barrier_ok()) {
    update_waiting(now, false);
    log_waiting(now, false);
    return false;
  }
  clear_waiting(now);

  if (!stepping && paced()) {
    const auto deadline = next_deadline();
    if (now < deadline) return false;
    // 한 프레임 이상 늦으면 따라잡지 않고 기준점을 다시 잡는다
    if (now - deadline > std::chrono::microseconds(static_cast<std::int64_t>(dt_us_ / rate_))) {
      ++overruns_;
      anchor_wall_ = now;
      anchor_frame_ = frame_ + 1;
    }
  }

  integrate_frame();
  ++frame_;
  sim_time_us_ += dt_us_;
  frame_published_ = false;
  publish_frame();

  if (stepping) {
    --step_budget_;
    anchor(now);
  }
  if (frame_ % frame_hz_ == 0) publish_status(now);
  const bool hit_frames = cfg_.stop_after_frames && frame_ >= cfg_.stop_after_frames;
  const bool hit_duration =
      scenario_.duration_s > 0.0 && sim_time_us_ >= static_cast<std::uint64_t>(std::llround(scenario_.duration_s * 1e6));
  if (hit_frames || hit_duration) set_state(v1::SIM_RUN_STATE_STOPPED, now);
  return true;
}

// IMP-CORE-018, IMP-CORE-021: 같은 대기가 5초 넘게 이어질 때만, 이후 5초마다 누구를 기다리는지 로그로 남긴다 (QA-004, D-14).
// 프레임마다 생기는 짧은 장벽 대기는 기록하지 않는다. update_waiting이 먼저 불려 wait_since_가 잡혀 있어야 한다
void SimCore::log_waiting(Clock::time_point now, bool ready_phase) {
  if (!blocked_) return;
  const auto ref = std::max(wait_since_, last_wait_log_);
  if (now - ref < std::chrono::seconds(5)) return;
  last_wait_log_ = now;
  std::string names;
  for (const auto& [p, next] : done_) {
    const bool waiting = ready_phase ? !ready_.count(p) : next < frame_ + 1;
    if (waiting) names += (names.empty() ? "" : ", ") + p;
  }
  log(std::string(ready_phase ? "waiting for ready: " : "waiting for frame done: ") + names + " (frame " +
      std::to_string(frame_) + ")");
}

// IMP-CORE-020: lockstep 장벽에서 5 s(벽시계) 넘게 기다리면 응답 없는 참여자를 SimStatus.waiting_participants에
// 싣고 status를 계속 발행한다. 참여자는 기다리는 동안에도 기다린 채 남는다 (재합류 미지원, DEC-038, DEC-041)
void SimCore::update_waiting(Clock::time_point now, bool ready_phase) {
  if (!blocked_) {
    blocked_ = true;
    wait_since_ = now;
    return;
  }
  if (now - wait_since_ < std::chrono::seconds(5)) return;
  std::vector<std::string> names;
  for (const auto& [p, next] : done_)
    if (ready_phase ? !ready_.count(p) : next < frame_ + 1) names.push_back(p);
  const bool changed = names != waiting_;
  waiting_ = std::move(names);
  if (changed || now - last_status_wall_ >= std::chrono::seconds(1)) publish_status(now);
}

void SimCore::clear_waiting(Clock::time_point now) {
  blocked_ = false;
  if (waiting_.empty()) return;
  waiting_.clear();
  publish_status(now);
}

void SimCore::apply_external_states() {
  std::vector<std::pair<std::string, v1::ExternalState>> ext;
  {
    std::lock_guard lock(inbox_mu_);
    ext.swap(inbox_.external_states);
  }
  for (const auto& [eid, es] : ext) {
    const auto idx = store_.find(eid);
    if (!idx || !store_.is_external(*idx) || !store_.alive(*idx) || store_.stowed(*idx)) continue;
    store_.set_external_kinematics(*idx, es.kinematics(), es.energy_frac());
    external_seen_[*idx] = 1;
    external_last_us_[*idx] = sim_time_us_;
  }
}

bool SimCore::external_stale(std::size_t i) const {
  if (!store_.is_external(i) || !store_.alive(i) || store_.stowed(i)) return false;
  if (!external_seen_[i]) return sim_time_us_ >= kExternalStaleUs;
  return sim_time_us_ >= external_last_us_[i] + kExternalStaleUs;
}

void SimCore::integrate_frame() {
  apply_external_states();
  std::map<std::string, std::vector<v1::ControlBatch>> control_batches;
  std::vector<payload::Addressed<v1::SensorCommand>> sensor_cmds;
  std::vector<payload::Addressed<v1::JammerCommand>> jammer_cmds;
  std::vector<payload::Addressed<v1::StrikeCommand>> strike_cmds;
  {
    std::lock_guard lock(inbox_mu_);
    control_batches.swap(inbox_.control_batches);
    sensor_cmds.swap(inbox_.sensor_cmds);
    jammer_cmds.swap(inbox_.jammer_cmds);
    strike_cmds.swap(inbox_.strike_cmds);
  }
  // IMP-CORE-030: 기체별 최신값을 고른다. 참여자는 이름 순, 한 참여자 안은 수신 순이다. 모르는 ID는 건너뛴다.
  // 두 참여자가 같은 기체를 보내면 이름이 뒤인 쪽이 이겨 도착 순서와 무관하다 (DEC-081, DEC-005, DEC-039)
  std::vector<const v1::ControlOutput*> latest(store_.size(), nullptr);
  for (const auto& [participant, batches] : control_batches)
    for (const auto& batch : batches)
      for (const auto& c : batch.controls()) {
        const auto idx = store_.find(c.header().source());
        if (idx && store_.model(*idx) && !store_.stowed(*idx)) latest[*idx] = &c;
      }
  for (std::size_t i = 0; i < latest.size(); ++i) {
    // 형식이 맞지 않는 입력은 버리고 이전 입력을 유지한다
    if (latest[i] && !store_.model(i)->map_control(*latest[i], store_.u(i))) ++control_mismatches_;
  }

  const double t0 = static_cast<double>(sim_time_us_) * 1e-6, dt = dt_us_ * 1e-6;
  // IMP-CORE-026: DEM 아래에서 시작한 공중 엔티티는 시작 프레임에 움직이기 전에 kill한다 (DEC-060).
  // 시각은 0, 이벤트 프레임은 지면 충돌과 같이 처음 죽은 채 발행되는 프레임(1)이다
  if (frame_ == 0)
    for (const auto& b : below_start_)
      if (store_.alive(b.index)) kill(b.index, "ground", sim_time_us_, frame_ + 1);
  // 임무장비는 프레임 시작 상태로 계산한다. 피격 살상된 엔티티는 같은 프레임 적분·지면 충돌 중복을 막기 위해 먼저 비활성화한다
  const std::vector<std::string> killed =
      step_payload(std::move(sensor_cmds), std::move(jammer_cmds), std::move(strike_cmds));
  for (const auto& id : killed)
    if (const auto idx = store_.find(id)) store_.set_alive(*idx, false);  // KillEvent는 payload가 냈다
  // IMP-CORE-037 (REQ-PRF-002): 엔티티 동역학 적분을 정적 블록 분할 워커 풀로 병렬 수행하고,
  // 지면 충돌·kill·가속도 반영은 메인 스레드에서 엔티티 인덱스 0..N-1 오름차순으로 결정론적 처리한다.
  const std::size_t n_entities = store_.size();
  active_indices_.clear();
  active_indices_.reserve(n_entities);
  engine_fault_.assign(n_entities, 0);
  for (std::size_t i = 0; i < n_entities; ++i) {
    if (!store_.model(i) || store_.stowed(i) || !store_.alive(i)) continue;
    active_indices_.push_back(i);
    // IMP-CORE-039: 연료 고갈(energy_frac <= 0) 시에도 추력/스로틀 0 차단(활공)
    if (fault_active(i, v1::FAULT_KIND_ENGINE) || (cfg_.fuel_burn_rate_per_s > 0.0 && store_.energy(i) <= 0.0))
      engine_fault_[i] = 1;
  }

  const std::size_t n_active = active_indices_.size();
  step_out_.resize(n_active);

  auto run_range = [&](std::size_t begin, std::size_t end, std::vector<double>& u_buf) {
    for (std::size_t k = begin; k < end; ++k) {
      const std::size_t i = active_indices_[k];
      const auto* model = store_.model(i);
      std::span<const double> u = store_.u(i);
      if (engine_fault_[i]) {
        // 명령은 그대로 두고 적분 입력만 바꾼다. 고장이 풀리면 마지막 명령으로 돌아간다
        u_buf.assign(u.begin(), u.end());
        provider_.engine_out(*model, u_buf);
        u = u_buf;
      }
      // 프레임 시작에 지면 위에 있을 때만 이벤트를 건다. 지상 엔티티는 지형 높이에 있어 제외되고,
      // DEM 아래에서 시작한 공중 엔티티는 위에서 이미 kill했다 (DEC-060). 평지 아래 시작은 제외로 남는다
      const auto& ground = ground_events_[i];
      const dyn::EventFn* event = ground && ground(t0, store_.x(i)) > 0.0 ? &ground : nullptr;
      const auto r = integrators_[i]->step(*model, t0, dt, store_.x(i), u, provider_.env, event);
      auto& out = step_out_[k];
      out.event = r.event;
      out.t_end = r.t_end;
      out.has_acc = false;
      if (!r.event && provider_.compute_acc_ned) {
        double acc[3]{0.0, 0.0, 0.0};
        if (provider_.compute_acc_ned(*model, store_.x(i), u, provider_.env, acc)) {
          out.has_acc = true;
          out.acc_ned = {acc[0], acc[1], acc[2]};
        }
      }
    }
  };

  constexpr std::size_t kParallelMinEntities = 48;
  if (n_active >= kParallelMinEntities) {
    if (!dyn_pool_) {
      const unsigned hw = std::thread::hardware_concurrency();
      const std::size_t pool_threads = std::clamp<std::size_t>(hw ? hw : 4, 1, 6);
      dyn_pool_ = std::make_unique<DynWorkerPool>(pool_threads);
    }
    const std::size_t want_threads = std::min(dyn_pool_->max_threads(), std::max<std::size_t>(1, n_active / 32));
    if (want_threads > 1) {
      if (worker_u_scratch_.size() < want_threads) worker_u_scratch_.resize(want_threads);
      dyn_pool_->run(want_threads, [&](std::size_t wid, std::size_t n_workers) {
        const std::size_t beg = (n_active * wid) / n_workers;
        const std::size_t end = (n_active * (wid + 1)) / n_workers;
        run_range(beg, end, worker_u_scratch_[wid]);
      });
    } else {
      run_range(0, n_active, u_scratch_);
    }
  } else {
    run_range(0, n_active, u_scratch_);
  }

  std::vector<payload::GroundImpact> ground_impacts;
  for (std::size_t k = 0; k < n_active; ++k) {
    const std::size_t i = active_indices_[k];
    const auto& out = step_out_[k];
    // 교차 시점 상태에서 멈춘다. 이벤트 프레임은 엔티티가 죽은 채 처음 발행되는 프레임(N+1)이다
    if (out.event) {
      const std::uint64_t at_us = static_cast<std::uint64_t>(std::llround(out.t_end * 1e6));
      if (payload_ && payload_->is_armed_external(store_.id(i))) {
        // IMP-CORE-036 (DEC-138): 무장 비행 중인 독립 FPV의 지면 교차는 외부 탄두 판정으로 넘긴다
        v1::KinematicState ks;
        store_.kinematics(i, ks);
        const auto& gp = ks.position();
        ground_impacts.push_back(payload::GroundImpact{store_.id(i), {gp.lat_deg(), gp.lon_deg(), gp.alt_m()}, at_us});
      } else {
        kill(i, "ground", at_us, frame_ + 1);
      }
    } else if (out.has_acc) {
      store_.set_acc_ned(i, out.acc_ned);
    }
    // IMP-CORE-039: 연료 실소모 (기본 0.0이면 무동작)
    if (cfg_.fuel_burn_rate_per_s > 0.0 && store_.alive(i) && store_.energy(i) > 0.0 && !engine_fault_[i]) {
      const double factor = burn_factor(store_.model(i), store_.x(i), store_.u(i));
      store_.set_energy(i, store_.energy(i) - cfg_.fuel_burn_rate_per_s * factor * dt);
    }
  }
  // IMP-CORE-036 (DEC-138): 적분 직후 독립 FPV 외부 탄두 근접신관·지면충돌·만료·1 Hz TTI 판정.
  // 비행 중인 외부 탄두와 지면 충돌이 없으면 300+ 엔티티 상태 복사를 건너뛴다 (IMP-CORE-037).
  if (payload_) {
    bool any_armed_external = !ground_impacts.empty();
    if (!any_armed_external) {
      for (std::size_t i = 0; i < n_entities; ++i) {
        if (!store_.stowed(i) && payload_->is_armed_external(store_.id(i))) {
          any_armed_external = true;
          break;
        }
      }
    }
    if (any_armed_external) {
      std::vector<payload::EntityInput> post_entities;
      post_entities.reserve(n_entities);
      for (std::size_t i = 0; i < n_entities; ++i) {
        if (store_.stowed(i)) continue;
        auto& ei = post_entities.emplace_back();
        store_.fill_state(i, ei.state);
        ei.sensor_fault = fault_active(i, v1::FAULT_KIND_SENSOR);
      }
      auto ext = payload_->step_external_warheads(post_entities, ground_impacts, sim_time_us_ + dt_us_, frame_, dt);
      emit_payload_output(ext);
      for (const auto& id : ext.killed) {
        if (const auto idx = store_.find(id)) {
          store_.set_alive(*idx, false);
          store_.set_acc_ned(*idx, {0.0, 0.0, 0.0});
        }
      }
    }
  }
}

void SimCore::emit_payload_output(payload::FrameOutput& out, std::set<std::string>* zone_sent) {
  auto put_onboard = [&](const std::string& entity, const char* msg, auto& m) {
    const std::string key = keys::onboard(entity, msg);
    m.mutable_header()->set_seq(onboard_seq_[key]++);
    publish(key, m);
  };
  for (auto& ob : out.onboard) {
    for (auto& m : ob.detections) put_onboard(ob.entity, "Detection", m);
    for (auto& m : ob.sensor_activity) put_onboard(ob.entity, "SensorActivity", m);
    for (auto& m : ob.jammer_activity) put_onboard(ob.entity, "JammerActivity", m);
    for (auto& m : ob.strike_activity) put_onboard(ob.entity, "StrikeActivity", m);
    for (auto& m : ob.wez) put_onboard(ob.entity, "WeaponEngagementZone", m);
    if (ob.loadout) put_onboard(ob.entity, "StoreLoadout", *ob.loadout);
  }
  for (auto& ev : out.events) {
    ev.mutable_header()->set_seq(seq_event_++);
    publish(keys::truth_event(payload::event_kind(ev)), ev);
    if (ev.has_jam_zone()) {
      const auto& owner = ev.jam_zone().owner();
      if (zone_sent) zone_sent->insert(owner);
      if (ev.jam_zone().active())
        active_zones_[owner] = ev;
      else
        active_zones_.erase(owner);
    }
  }
}

// IMP-CORE-022: 임무장비·무장 한 프레임. 명령은 엔티티 ID 순으로 정렬해 도착 순서와 무관하게 한다 (DEC-044, DEC-045)
std::vector<std::string> SimCore::step_payload(std::vector<payload::Addressed<v1::SensorCommand>> sensor,
                                               std::vector<payload::Addressed<v1::JammerCommand>> jammer,
                                               std::vector<payload::Addressed<v1::StrikeCommand>> strike) {
  if (!payload_) return {};
  auto by_entity = [](const auto& a, const auto& b) { return a.entity < b.entity; };
  std::stable_sort(sensor.begin(), sensor.end(), by_entity);
  std::stable_sort(jammer.begin(), jammer.end(), by_entity);
  std::stable_sort(strike.begin(), strike.end(), by_entity);

  payload::FrameInput in;
  in.frame = frame_;
  in.t_us = sim_time_us_;
  in.dt_s = dt_us_ * 1e-6;
  in.entities.reserve(store_.size());
  for (std::size_t i = 0; i < store_.size(); ++i) {
    if (store_.stowed(i)) continue;  // IMP-CORE-036 (DEC-138): 미발사 예약 슬롯은 탐지·피격·페이로드에서 제외
    auto& ei = in.entities.emplace_back();
    store_.fill_state(i, ei.state);
    ei.sensor_fault = fault_active(i, v1::FAULT_KIND_SENSOR);
  }
  in.sensor_cmds = std::move(sensor);
  in.jammer_cmds = std::move(jammer);
  in.strike_cmds = std::move(strike);
  auto out = payload_->step(in);

  std::set<std::string> zone_sent;  // 이번 프레임에 변화로 이미 낸 owner
  emit_payload_output(out, &zone_sent);

  // IMP-CORE-036 (DEC-138): 모기 발사로 활성화된 독립 FPV 예약 슬롯 deploy 및 onboard/<fpv>/MissionPlan 발행
  for (const auto& dep : out.deployed) {
    const auto idx = store_.find(dep.entity_id);
    if (!idx) continue;
    const auto& k = dep.initial_state.kinematics();
    dyn::KinematicSample sample;
    sample.lat_deg = k.position().lat_deg();
    sample.lon_deg = k.position().lon_deg();
    sample.alt_m = k.position().alt_m();
    sample.vel_ned_mps[0] = k.velocity_ned_mps().x();
    sample.vel_ned_mps[1] = k.velocity_ned_mps().y();
    sample.vel_ned_mps[2] = k.velocity_ned_mps().z();
    if (k.has_attitude()) {
      sample.quat_ned_frd[0] = k.attitude().w();
      sample.quat_ned_frd[1] = k.attitude().x();
      sample.quat_ned_frd[2] = k.attitude().y();
      sample.quat_ned_frd[3] = k.attitude().z();
    }
    store_.deploy(*idx, sample);
    sys_last_sig_[*idx] = 0xFF;  // 다음 프레임에 초기 SystemStatus(NOMINAL) 발행
    if (!dep.target_id.empty() || dep.aim_point.has_value()) {
      v1::MissionPlan mp;
      const std::string key = keys::onboard(dep.entity_id, "MissionPlan");
      auto* h = mp.mutable_header();
      h->set_sim_time_us(sim_time_us_);
      h->set_frame(frame_);
      h->set_source(dep.shooter);
      h->set_seq(onboard_seq_[key]++);
      mp.set_plan_id("deploy-" + dep.entity_id);
      auto* task = mp.add_tasks();
      auto* th = task->mutable_header();
      th->set_sim_time_us(sim_time_us_);
      th->set_frame(frame_);
      th->set_source(dep.shooter);
      task->set_task_id("deploy-" + dep.entity_id);
      task->add_assignees(dep.entity_id);
      auto* st = task->mutable_strike();
      if (!dep.target_id.empty()) st->set_target_id(dep.target_id);
      if (dep.aim_point.has_value()) *st->mutable_aim_point() = *dep.aim_point;
      st->set_weapon_type("fpv");
      publish(key, mp);
    }
  }
  // IMP-CORE-024: 모의 시간 1 s 경계를 지난 프레임에서 활성 구역을 owner 순으로 다시 낸다.
  // 벽시계가 아니라 프레임으로 정하므로 lockstep 결과가 실행마다 같다 (DEC-052, DEC-005)
  if (sim_time_us_ >= next_zone_us_) {
    while (next_zone_us_ <= sim_time_us_) next_zone_us_ += kZonePeriodUs;
    for (auto& [owner, ev] : active_zones_) {
      if (zone_sent.count(owner)) continue;
      auto* h = ev.mutable_header();
      h->set_sim_time_us(sim_time_us_);
      h->set_frame(frame_);
      h->set_seq(seq_event_++);
      publish(keys::truth_event("jam_zone"), ev);
    }
  }
  weapons_ = std::move(out.weapons);  // spawned는 weapons에 이번 프레임 끝 상태로 이미 들어 있다
  return std::move(out.killed);
}

// IMP-CORE-028: 고장 종류 → subsystem. engine(ENGINE), nav(NAV), sensor(SENSOR: 그 기체의 모든 센서, DEC-047),
// link(LINK_CUT은 FAILED, GCS_LINK_CUT만이면 DEGRADED). 네 항목을 늘 이 순서로 싣는다.
// 전체 health: 죽었거나 engine 고장이면 FAILED, 다른 고장이 하나라도 있으면 DEGRADED, 없으면 NOMINAL.
// energy_frac: 2/3-DoF·스크립트 모델에 에너지 상태가 없어 1.0으로 둔다 (DEC-073)
v1::SystemStatus SimCore::system_status(std::size_t i) const {
  v1::SystemStatus st;
  const bool dead = !store_.alive(i);
  const auto health_of = [&](bool failed) { return dead || failed ? v1::HEALTH_FAILED : v1::HEALTH_NOMINAL; };
  const bool engine = fault_active(i, v1::FAULT_KIND_ENGINE), nav = fault_active(i, v1::FAULT_KIND_NAV),
             sensor = fault_active(i, v1::FAULT_KIND_SENSOR), cut = fault_active(i, v1::FAULT_KIND_LINK_CUT),
             gcs_cut = fault_active(i, v1::FAULT_KIND_GCS_LINK_CUT);
  auto add = [&](const char* name, v1::Health h) {
    auto* s = st.add_subsystems();
    s->set_name(name);
    s->set_health(h);
  };
  add("engine", health_of(engine));
  add("nav", health_of(nav));
  add("sensor", health_of(sensor));
  add("link", dead || cut ? v1::HEALTH_FAILED : gcs_cut ? v1::HEALTH_DEGRADED : v1::HEALTH_NOMINAL);
  const bool ext_stale = external_stale(i);
  st.set_health(dead || engine                                  ? v1::HEALTH_FAILED
                : nav || sensor || cut || gcs_cut || ext_stale  ? v1::HEALTH_DEGRADED
                                                                : v1::HEALTH_NOMINAL);
  st.set_energy_frac(store_.energy(i));
  return st;
}

std::uint8_t SimCore::system_status_sig(std::size_t i) const {
  if (!store_.alive(i)) return 0x40;
  const bool engine = fault_active(i, v1::FAULT_KIND_ENGINE), nav = fault_active(i, v1::FAULT_KIND_NAV),
             sensor = fault_active(i, v1::FAULT_KIND_SENSOR), cut = fault_active(i, v1::FAULT_KIND_LINK_CUT),
             gcs_cut = fault_active(i, v1::FAULT_KIND_GCS_LINK_CUT);
  const bool fuel_empty = cfg_.fuel_burn_rate_per_s > 0.0 && store_.energy(i) <= 0.0;
  const bool ext_stale = external_stale(i);
  return static_cast<std::uint8_t>((engine ? 1u : 0u) | (nav ? 2u : 0u) | (sensor ? 4u : 0u) |
                                   (cut ? 8u : gcs_cut ? 16u : 0u) | (fuel_empty ? 32u : 0u) |
                                   (ext_stale ? 128u : 0u));
}

// IMP-CORE-028, IMP-CORE-035 (DEC-073, DEC-136, O-44):
// - 프레임 0은 sys_last_sig_ 초기값(0xFF)으로 모든 onboard 기체의 초기 상태를 ID 순으로 발행한다.
// - 이후 1 Hz 주기 발행은 DEC-084 패턴(slot = rank * period_frames / N)으로 period_frames(50 Hz 기준 50프레임)에
//   고르게 분산해 단일 프레임 몰림(O-44)을 없앤다.
// - 상태 변화(고장·해제·만료·사망)는 발생 즉시 그 프레임에 발행한다. 죽은 기체는 FAILED 1회 후 주기 발행을 멈춘다.
// - 모의 프레임과 정렬된 기체 색인으로만 정하므로 lockstep 결정적이다.
void SimCore::publish_system_status() {
  const std::size_t n = onboard_order_.size();
  if (n == 0) return;
  const std::uint64_t period_frames =
      std::max<std::uint64_t>(1, kSystemStatusPeriodUs / std::max<std::uint32_t>(1, dt_us_));
  const std::uint64_t phase = frame_ % period_frames;
  for (std::size_t rank = 0; rank < n; ++rank) {
    const std::size_t i = onboard_order_[rank];
    if (store_.stowed(i)) continue;  // IMP-CORE-036 (DEC-138): 미발사 예약 슬롯 제외
    const std::uint64_t slot = (static_cast<std::uint64_t>(rank) * period_frames) / static_cast<std::uint64_t>(n);
    const bool periodic = frame_ >= period_frames && phase == slot;
    const std::uint8_t sig = system_status_sig(i);
    const bool changed = sig != sys_last_sig_[i];
    if (!changed && (!periodic || !store_.alive(i))) continue;
    sys_last_sig_[i] = sig;
    v1::SystemStatus st = system_status(i);
    auto* h = st.mutable_header();
    h->set_sim_time_us(sim_time_us_);
    h->set_frame(frame_);
    h->set_source(store_.id(i));
    h->set_seq(sys_seq_[i]++);
    publish(sys_keys_[i], st);
  }
}

void SimCore::publish_truth() {
  v1::TruthFrame tf;
  tf.mutable_entities()->Reserve(static_cast<int>(store_.size() + weapons_.size()));
  auto* h = tf.mutable_header();
  h->set_sim_time_us(sim_time_us_);
  h->set_frame(frame_);
  h->set_source(cfg_.participant_id);
  h->set_seq(seq_truth_++);
  for (std::size_t i = 0; i < store_.size(); ++i) {
    if (store_.stowed(i)) continue;  // IMP-CORE-036 (DEC-138): 미발사 예약 슬롯 제외
    store_.fill_state(i, *tf.add_entities());
  }
  for (const auto& w : weapons_) *tf.add_entities() = w;  // 무장 엔티티는 시나리오 엔티티 뒤에 ID 순 (IMP-CORE-022)
  publish(std::string(keys::kTruthState), tf);
}

void SimCore::publish_frame() {
  apply_external_states();
  publish_truth();

  // IMP-CORE-029: 프레임당 1건, 기체 ID 순. 대상이 없어도 빈 배치를 낸다 (DEC-081).
  // 잡음 난수도 ID 순으로 뽑아 시나리오의 엔티티 나열 순서와 무관하다
  v1::NavigationBatch batch;
  batch.mutable_reports()->Reserve(static_cast<int>(id_order_.size()));
  auto* bh = batch.mutable_header();
  bh->set_sim_time_us(sim_time_us_);
  bh->set_frame(frame_);
  bh->set_source(cfg_.participant_id);
  bh->set_seq(nav_batch_seq_++);
  for (const std::size_t i : id_order_) {
    if (!store_.has_onboard(i) || store_.stowed(i) || !store_.alive(i) || fault_active(i, v1::FAULT_KIND_NAV)) continue;
    auto& nav = *batch.add_reports();
    auto* h = nav.mutable_header();
    h->set_sim_time_us(sim_time_us_);
    h->set_frame(frame_);
    h->set_source(store_.id(i));
    h->set_seq(nav_seq_[i]++);
    store_.kinematics(i, *nav.mutable_kinematics());
    if (cfg_.nav_noise) cfg_.nav_noise(store_.id(i), nav, rng_);
  }
  publish(std::string(keys::kNavigationBatch), batch);
  publish_system_status();

  v1::ClockTick tick;
  tick.set_frame(frame_);
  tick.set_sim_time_us(sim_time_us_);
  tick.set_dt_us(dt_us_);
  tick.set_mode(mode_);
  publish(std::string(keys::kClockTick), tick);
  frame_published_ = true;
}

v1::SimStatus SimCore::status() const {
  v1::SimStatus st;
  st.set_state(state_);
  st.set_mode(mode_);
  st.set_sim_time_us(sim_time_us_);
  st.set_frame(frame_);
  st.set_frame_hz(frame_hz_);
  st.set_rate_target(rate_);
  st.set_rate_actual(state_ == v1::SIM_RUN_STATE_RUNNING ? rate_actual_ : 0.0);
  st.set_entity_count(static_cast<std::uint32_t>(store_.size()));
  st.set_frame_overruns(overruns_);
  st.set_scenario_name(scenario_.name);
  for (const auto& p : waiting_) st.add_waiting_participants(p);
  return st;
}

void SimCore::publish_status(Clock::time_point now) {
  const double wall_s = std::chrono::duration<double>(now - rate_wall_).count();
  if (state_ == v1::SIM_RUN_STATE_RUNNING && wall_s > 0.0) {
    rate_actual_ = static_cast<double>(sim_time_us_ - rate_sim_us_) * 1e-6 / wall_s;
  }
  rate_wall_ = now;
  rate_sim_us_ = sim_time_us_;
  last_status_wall_ = now;
  publish(std::string(keys::kSimCtrlStatus), status());
}

void SimCore::publish(const std::string& key, const google::protobuf::Message& msg) {
  const std::string bytes = msg.SerializeAsString();
  bus_.put(key, {reinterpret_cast<const std::uint8_t*>(bytes.data()), bytes.size()},
           protobuf_encoding(msg.GetDescriptor()->full_name()));
}

void SimCore::run() {
  using namespace std::chrono_literals;
  while (state_ != v1::SIM_RUN_STATE_STOPPED) {
    const auto now = Clock::now();
    if (poll(now)) continue;

    auto until = now + 100ms;
    const bool waiting_deadline = state_ == v1::SIM_RUN_STATE_RUNNING && paced() &&
                                  (mode_ != v1::RUN_MODE_LOCKSTEP || barrier_ok());
    if (waiting_deadline) {
      const auto deadline = next_deadline();
      // 대기 정밀도가 낮은 플랫폼(Windows 기본 타이머)을 위해 마지막 2 ms는 양보하며 기다린다
      if (deadline - now < 2ms) {
        std::this_thread::yield();
        continue;
      }
      until = std::min(until, deadline - 2ms);
    }
    std::unique_lock lock(wake_mu_);
    wake_cv_.wait_until(lock, until, [this] { return wake_flag_; });
    wake_flag_ = false;
  }
}

}  // namespace swarm::core
