// IMP-LNK-008~010: Datalink Emulator (PRP-LNK-001, PRP-LNK-002, REQ-LNK-001~004, DEC-009, DEC-005)
//
// - swarm/*/tx/** (LinkEnvelope)를 받아 링크 모델을 적용하고 swarm/<dst>/rx/<iface>/<msg>로 전달한다.
// - 위치·생존은 truth/state, 재밍 영역은 truth/event/jam_zone, 엔티티 목록·링크 프로파일은
//   sim/ctrl/cmd의 LoadScenario.scenario(또는 load())에서 얻는다.
// - 시간은 sim/clock/tick만 따른다. 받은 송신은 다음 tick에서 (송신 시각, priority, src, 키, seq) 순으로 처리하고,
//   도착 시각이 지난 메시지를 그 tick에 전달한다. 난수는 방향 링크(src→dst)마다 따로 두어
//   메시지 도착 순서가 프로세스마다 달라도 결과가 같다(lockstep 결정론).
// - 구독 콜백은 버스 스레드에서 불린다. 내부 상태는 뮤텍스로 보호하고, 발행은 잠금 밖에서 한다.
#pragma once

#include <condition_variable>
#include <cstdint>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <set>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "swarm/api/bus.hpp"
#include "swarm/api/dynamics.hpp"
#include "swarm/lnk/channel.hpp"
#include "swarm/lnk/profile.hpp"
#include "swarm/v1/link.pb.h"
#include "swarm/v1/sim.pb.h"
#include "swarm/v1/truth.pb.h"

namespace swarm::lnk {

// IMP-LNK-035 (OPN-034, DEC-093): Raw link/outcome 발행 방식. 기본 kBoth는 기존 동작(Raw 전수) + 1 Hz 집계 추가.
enum class OutcomeMode { kBoth, kAggregate, kAuto };

struct DatalinkConfig {
  std::string participant_id = "datalink-0";  // FrameDone 발행 ID. 비우면 FrameDone을 보내지 않는다
  std::uint64_t seed = 0;                     // LoadScenario.run.seed, Start.seed가 0이 아니면 덮어쓴다
  double state_period_s = 1.0;                // link/state 발행 주기(시뮬레이션 시각). 0이면 발행하지 않는다
  double heartbeat_hz = 1.0;                  // GCS Heartbeat 주기(시뮬레이션 시각, DEC-078). 0이면 끈다. 틱당 최대 1회
  double degraded_margin_db = 6.0;            // SNR이 snr_min + 이 값보다 낮으면 DEGRADED
  double degraded_loss_rate = 0.1;            // 최근 구간 손실률이 이 값 이상이면 DEGRADED
  double los_step_m = 100.0;
  // 입력 폭주 보호 (DEC-039). 한도를 넘는 메시지는 QUEUE_OVERFLOW로 기록하고 버린다
  std::size_t max_pending = 20000;           // 처리 전 입력 큐 상한(메시지 수)
  std::size_t max_routes_per_tick = 20000;   // 틱당 처리하는 (메시지, 수신자) 쌍 상한. 남은 것은 다음 틱으로 넘긴다
  std::size_t max_in_flight = 100000;        // 전송 중 목록 상한
  std::size_t max_overflow_outcomes = 1000;  // 틱당 폭주 폐기 LinkOutcome 상한. 넘는 분은 건수만 기록한다
  OutcomeMode outcome_mode = OutcomeMode::kBoth;  // kAuto: 통신 엔티티 <= auto_threshold면 kBoth, 초과면 kAggregate
  std::size_t auto_threshold = 50;
  double aggregate_period_s = 1.0;  // link/stats/aggregate 창 길이(시뮬레이션 시각). 0이면 집계 끔
  std::size_t aggregate_top_k = 64;  // hot_pairs 상한
  std::size_t max_watch = 10;        // 집계 모드 온디맨드 Raw 엔티티 상한
  // IMP-LNK-036: P2P 멀티홉 중계 최대 홉 수 (기본 1 = 기존 단홉 100% 하위 호환)
  std::size_t multihop_max_hops = 1;
  std::map<std::string, LinkProfile> profiles;  // 내장 프로파일에 더하거나 덮어쓴다
  std::function<void(const std::string&)> log;
};

// LinkState 계산 결과(시험·진단용)
struct PairState {
  bool known = false;  // 두 엔티티의 위치를 안다
  double range_m = 0.0;
  double snr_db = 0.0;  // 두 방향 중 낮은 값
  bool in_range = false;
  bool los = false;
  bool jammed = false;
  bool cut = false;
  bool dead = false;
};

class Datalink {
 public:
  // terrain은 Datalink보다 오래 살아야 한다. nullptr이면 가시선 판정을 하지 않는다.
  // l1_bus가 주어지면 A-GRA MA L1 경계(swarm/*/tx/**, swarm/*/rx/**)만 l1_bus로 분리한다 (IMP-LNK-034, DEC-142).
  Datalink(Bus& bus, const dyn::Terrain* terrain, DatalinkConfig cfg = {}, Bus* l1_bus = nullptr);
  ~Datalink();

  Datalink(const Datalink&) = delete;
  Datalink& operator=(const Datalink&) = delete;

  // 시나리오를 불러온다. 엔티티 표·링크 상태·지연 큐·고장·재밍 영역을 모두 초기화한다
  void load(const v1::Scenario& sc);

  // Shutdown 명령을 받을 때까지 기다린다. timeout_ms < 0이면 무한
  bool wait_shutdown(int timeout_ms = -1);
  void request_shutdown();

  std::uint64_t sim_time_us() const;
  std::uint64_t seed() const;
  std::size_t in_flight() const;
  std::size_t pending() const;
  PairState pair_state(const std::string& a, const std::string& b) const;
  // 집계 모드에서 Raw link/outcome을 발행할 엔티티(src 또는 dst)를 지정한다. 상한 max_watch (IMP-LNK-035)
  void watch_outcomes(const std::vector<std::string>& ids);
  bool raw_outcomes_enabled() const;  // 시험용: 유효 모드가 Raw 전수 발행인가

 private:
  struct Node {
    std::string id;
    v1::EntityKind kind = v1::ENTITY_KIND_UNSPECIFIED;
    v1::Side side = v1::SIDE_UNSPECIFIED;
    std::string profile_name;
    GeoPoint pos;
    bool has_pos = false;
    bool alive = true;
    bool stowed = false;          // IMP-LNK-033 (DEC-138): 모기 탑재 예약 슬롯(미발사·비활성)
    bool initial_stowed = false;  // IMP-LNK-033 (DEC-138): Reset 복원용 초기 stowed 플래그
  };

  struct Channel {
    Rng rng;
    GilbertElliottChannel ge;
    TokenBucket bucket;
    std::uint64_t sent = 0;  // LinkState 구간 통계
    std::uint64_t lost = 0;
    // DEC-102: 인터페이스별 직전 도착 시각. 같은 (송신, 수신, 인터페이스) 링크는 이보다 앞서 도착하지 않는다
    std::map<int, std::uint64_t> last_arrive_us;
  };

  struct Pending {
    std::uint64_t tx_time_us;
    std::uint32_t priority;  // LinkEnvelope.priority (0이 가장 높음, IMP-LNK-031)
    std::string src;
    std::string key;
    std::uint32_t seq;
    std::uint64_t arrival;  // 받은 순서. 같은 키·seq가 겹칠 때만 쓴다
    std::string suffix;     // tx 뒤의 <iface>/<msg>
    std::size_t size;
    v1::LinkEnvelope env;
  };

  struct InFlight {
    std::uint64_t arrive_us;
    std::uint64_t tx_time_us;
    std::string src;
    std::string dst;
    std::string suffix;
    std::size_t size;
    std::shared_ptr<const v1::LinkEnvelope> env;
  };

  // GCS → 통제 기체 Heartbeat 쌍 (DEC-078)
  struct HeartbeatLink {
    std::string gcs;
    std::string uav;
    std::uint32_t sequence = 0;
  };

  struct Fault {
    std::string entity;
    v1::FaultKind kind;
    std::uint64_t until_us;  // 0이면 해제 명령까지
  };

  struct Out {
    std::string key;
    std::string bytes;
    std::string_view encoding;  // encoding_of<M>()의 정적 문자열 (IMP-LNK-026)
  };

  // channels_ 키 비교: (src, dst) 사전순. std::less<pair<string, string>>와 같은 순서이고, string_view 쌍으로도
  // 찾을 수 있다(조회마다 문자열 복사 없음, IMP-LNK-026)
  struct PairLess {
    using is_transparent = void;
    template <class A, class B>
    bool operator()(const A& x, const B& y) const {
      const std::string_view xf(x.first), yf(y.first);
      if (xf != yf) return xf < yf;
      return std::string_view(x.second) < std::string_view(y.second);
    }
  };

  void on_tx(const Sample& s);
  void enqueue_locked(const std::string& src, const std::string& suffix, const Sample& s, v1::LinkEnvelope&& env);
  void on_tick(const Sample& s);
  void on_done(const Sample& s);
  void run_tick();
  void on_truth(const Sample& s);
  void on_event(const Sample& s);
  void on_cmd(const Sample& s);
  void on_scenario(const Sample& s);

  // 아래는 mu_를 잡은 상태에서 부른다
  void load_locked(const v1::Scenario& sc);
  void reset_locked();
  Node& node_locked(const std::string& id);
  const LinkProfile& profile_locked(const Node& n) const;
  Channel& channel_locked(const std::string& src, const std::string& dst);
  bool comm_node(const Node& n) const;
  bool peers(const Node& a, const Node& b) const;
  bool jammed_locked(const Node& n) const;
  bool cut_locked(const std::string& a, const std::string& b) const;
  PairState pair_state_locked(const Node& a, const Node& b) const;
  v1::DropReason static_check_locked(const Node* src, const Node* dst) const;
  void process_locked(Pending& p, std::vector<Out>& out);
  void route_locked(const Pending& p, const std::string& dst, std::vector<Out>& out);
  std::size_t route_count_locked(const Pending& p) const;
  void overflow_locked(Pending&& p);
  void flush_overflow_locked(std::vector<Out>& out);
  void deliver_locked(std::vector<Out>& out);
  void publish_states_locked(std::vector<Out>& out);
  void emit_state_locked(const Node& a, const Node& b, std::vector<Out>& out);
  void emit_heartbeat_locked(HeartbeatLink& hb, std::vector<Out>& out);
  void heartbeats_locked(std::vector<Out>& out);
  void outcome_locked(const std::string& src, const std::string& dst, const v1::LinkEnvelope& env, std::size_t size,
                      v1::DropReason reason, std::uint64_t tx_us, std::uint64_t rx_us, std::vector<Out>& out);
  void log(const std::string& msg) const;
  void count_tx_locked(const Pending& p);
  void publish_aggregate_locked(std::vector<Out>& out);
  void reset_aggregate_locked();

  void publish(std::vector<Out>& out);
  // DEC-037: lockstep 시나리오를 적재했으면 FrameDone{frame=0} 준비 신호를 보낸다
  void send_ready(bool lockstep);

  Bus& bus_;
  Bus& l1_bus_;
  const dyn::Terrain* terrain_;
  DatalinkConfig cfg_;

  std::recursive_mutex run_mu_;  // run_tick 전체(계산·발행·FrameDone) 직렬화
  mutable std::mutex mu_;
  std::map<std::string, LinkProfile, std::less<>> profiles_;
  std::map<std::string, Node> nodes_;
  std::map<std::pair<std::string, std::string>, Channel, PairLess> channels_;
  std::map<std::string, LinkProfile, std::less<>> base_profiles_;  // 내장 + cfg_.profiles. 시나리오 재정의 전
  std::map<std::string, JamArea> jam_zones_;          // 소유자 → 영역
  std::vector<Fault> faults_;
  std::vector<Pending> pending_;
  std::vector<Pending> overflow_;  // 폭주로 버린 입력(payload 제거). 틱에서 LinkOutcome으로 내보낸다
  std::uint64_t overflow_dropped_ = 0;  // overflow_에 담지 못하고 건수만 센 것
  std::vector<InFlight> in_flight_;
  std::uint64_t seed_ = 0;
  std::string loaded_name_;  // 마지막으로 적재한 시나리오 이름. sim/ctrl/scenario 중복 판정 (DEC-037)
  bool loaded_ = false;
  std::uint64_t now_us_ = 0;
  bool lockstep_ = false;  // 처리 중인 틱의 모드 (DEC-054 rx 하한)
  std::uint64_t frame_ = 0;
  std::uint64_t arrival_ = 0;
  // lockstep 대기 (DEC-039): 다른 참여자의 FrameDone을 받은 뒤에 틱을 처리한다
  std::vector<std::string> required_;
  std::map<std::string, std::uint64_t> done_frame_;  // 참여자 → 다음 틱 번호(마지막 FrameDone frame + 1)
  v1::ClockTick waiting_;
  bool has_waiting_ = false;
  std::uint64_t ticks_seen_ = 0;
  // 송신 개수 장벽 (DEC-044, DEC-142): 참여자 → 프레임 → 엔티티별 누적 송신 수
  std::map<std::string, std::uint64_t> tx_recv_;  // 엔티티 → 받은 swarm/<e>/tx/** 누적 수
  std::map<std::string, std::uint64_t, std::less<>> rx_sent_;  // 엔티티 → 발행한 swarm/<e>/rx/** 누적 수
  std::map<std::string, std::map<std::uint64_t, std::map<std::string, std::uint64_t>>> peer_sent_;
  // link/state 분산 발행 (DEC-084). 주기 창(now / 주기)마다 쌍 목록과 발행 예정 시각을 한 번 정한다
  struct StatePlan {
    bool valid = false;
    std::uint64_t window = 0;
    std::uint64_t period_us = 0;
    // a < b 사전순. nodes_는 std::map이고 지우는 곳은 load_locked뿐(그때 계획도 비운다)이라 포인터가 창 동안 유효하다
    std::vector<std::pair<const Node*, const Node*>> pairs;
    std::vector<std::uint64_t> due_us;                       // pairs와 같은 순서, 오름차순
    std::size_t next = 0;                                    // 아직 내지 않은 첫 쌍
  };
  StatePlan state_plan_;
  std::uint64_t dt_us_ = 0;  // 마지막 틱의 dt
  std::vector<HeartbeatLink> heartbeats_;  // (GCS, 기체) 순 정렬
  // GcsHeartbeat 분산 발행 (DEC-136, O-43). DEC-084와 같은 주기 창·슬롯 패턴으로
  // 정렬된 heartbeats_의 i번째 대상에 예정 시각 start + floor(i * slots / N) * dt를 배정한다
  struct HeartbeatPlan {
    bool valid = false;
    std::uint64_t window = 0;
    std::uint64_t period_us = 0;
    std::vector<std::uint64_t> due_us;  // heartbeats_와 같은 순서, 오름차순
    std::size_t next = 0;               // 현재 창에서 아직 내지 않은 첫 인덱스
  };
  HeartbeatPlan heartbeat_plan_;
  std::uint32_t state_seq_ = 0;
  mutable std::map<std::string, bool, std::less<>> warned_;
  v1::LinkState state_msg_;  // emit_state_locked가 매번 모든 필드를 다시 쓴다. 할당 재사용 (IMP-LNK-026)

  // IMP-LNK-035: 1 Hz 집계기. 엔티티는 src 기준으로 센다
  struct EntAcc {
    std::uint32_t tx = 0, deliv = 0, drop = 0, qmax = 0;
    std::uint64_t bytes = 0;
    std::map<std::uint32_t, std::uint32_t> reasons;
    std::vector<float> lat;
  };
  struct PairAcc {
    std::uint32_t deliv = 0, drop = 0;
    std::map<std::uint32_t, std::uint32_t> reasons;
    std::vector<float> lat;
  };
  bool emit_raw_ = true;
  bool emit_agg_ = true;
  std::map<std::string, EntAcc> agg_ent_;
  std::map<std::pair<std::string, std::string>, PairAcc> agg_pair_;
  std::vector<float> agg_lat_;
  std::uint64_t agg_start_us_ = 0;
  std::set<std::string> watched_;
  std::uint32_t agg_seq_ = 0;

  std::mutex shutdown_mu_;
  std::condition_variable shutdown_cv_;
  bool shutdown_ = false;

  std::vector<std::unique_ptr<Subscription>> subs_;
};

}  // namespace swarm::lnk
