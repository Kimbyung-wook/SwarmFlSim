// IMP-API-031: swarm::Bus의 선택적 Eclipse Cyclone DDS 백엔드 (DEC-142)
// 공개 OMG DDS 1.4 C API(libddsc)와 공개 OMG IDL(bus/idl/swarm_dds.idl)만 사용한다.
#include "swarm/bus/dds_bus.hpp"

#include <dds/dds.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cstring>
#include <fstream>
#include <map>
#include <mutex>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <unordered_map>
#include <utility>
#include <vector>

#include "swarm/api/keys.hpp"
#include "swarm_dds.h"

namespace swarm::bus {

namespace {

constexpr std::array<std::string_view, 5> kL1Ifaces = {"c2", "vi", "ms", "mp", "p2p"};
constexpr std::array<std::string_view, 2> kL1Dirs = {"tx", "rx"};

std::vector<std::string_view> split_key(std::string_view s) {
  std::vector<std::string_view> out;
  std::size_t start = 0;
  for (std::size_t i = 0; i <= s.size(); ++i) {
    if (i == s.size() || s[i] == '/') {
      out.push_back(s.substr(start, i - start));
      start = i + 1;
    }
  }
  return out;
}

bool is_l1_dir(std::string_view s) { return s == "tx" || s == "rx"; }

bool is_l1_iface(std::string_view s) {
  return std::find(kL1Ifaces.begin(), kL1Ifaces.end(), s) != kL1Ifaces.end();
}

// 주기 텔레메트리 보고는 realtime에서 BEST_EFFORT, 명령/상태 전이 및 lockstep은 RELIABLE
bool is_best_effort_msg(std::string_view msg) {
  return msg == "NavigationReport" || msg == "PeerStatus" || msg == "TrackShare" || msg == "Detection" ||
         msg == "PeerAlgorithmMessage" || msg == "MA_NavigationReport" || msg == "MA_PositionReport" ||
         msg == "PositionReport" || msg == "MA_PackagePartnerStatusReport" || msg == "MA_Entity";
}

bool is_reliable_swarm(std::string_view iface, std::string_view msg, bool reliable_all) {
  if (reliable_all) return true;
  if (iface == "c2" || iface == "mp") return true;
  return !is_best_effort_msg(msg);
}

bool is_reliable_cal(std::string_view msg, bool reliable_all) {
  if (reliable_all) return true;
  return !is_best_effort_msg(msg);
}

// agra_lacal backend_dds.py와 동일한 가역 토픽 이스케이프 규칙
std::string escape_cal_topic(std::string_view cal_topic) {
  std::string out;
  out.reserve(cal_topic.size() + 8);
  for (char c : cal_topic) {
    if (c == '_') out += "__";
    else if (c == '-') out += "_h";
    else if (c == '.') out += '/';
    else out += c;
  }
  return out;
}

std::string cal_dds_topic(std::string_view cal_topic, bool reliable) {
  return std::string("cal/") + (reliable ? "r/" : "b/") + escape_cal_topic(cal_topic);
}

std::string build_unicast_xml(const std::vector<std::string>& peers) {
  const auto is_loopback = [](const std::string& p) {
    return p == "127.0.0.1" || p == "localhost" || p == "::1";
  };
  const bool loopback_only =
      peers.empty() || std::all_of(peers.begin(), peers.end(), is_loopback);
  std::ostringstream oss;
  oss << "<CycloneDDS><Domain><General>";
  if (loopback_only) {
    oss << "<Interfaces><NetworkInterface address=\"127.0.0.1\"/></Interfaces>";
  }
  oss << "<AllowMulticast>false</AllowMulticast></General>"
         "<Discovery><ParticipantIndex>auto</ParticipantIndex>"
         "<MaxAutoParticipantIndex>64</MaxAutoParticipantIndex><Peers>";
  if (peers.empty()) {
    oss << "<Peer address=\"127.0.0.1\"/>";
  } else {
    for (const auto& p : peers) {
      oss << "<Peer address=\"" << p << "\"/>";
    }
  }
  oss << "</Peers></Discovery></Domain></CycloneDDS>";
  return oss.str();
}

std::string read_text_file(const std::string& path) {
  std::ifstream ifs(path);
  if (!ifs) throw std::runtime_error("failed to open DDS config file: " + path);
  std::ostringstream oss;
  oss << ifs.rdbuf();
  return oss.str();
}

dds_qos_t* make_data_qos(bool reliable, bool reliable_all) {
  dds_qos_t* qos = dds_create_qos();
  if (reliable) {
    dds_qset_reliability(qos, DDS_RELIABILITY_RELIABLE, DDS_SECS(1));
    if (reliable_all) {
      dds_qset_history(qos, DDS_HISTORY_KEEP_ALL, 0);
      dds_qset_resource_limits(qos, 4096, DDS_LENGTH_UNLIMITED, DDS_LENGTH_UNLIMITED);
    } else {
      dds_qset_history(qos, DDS_HISTORY_KEEP_LAST, 100);
    }
  } else {
    dds_qset_reliability(qos, DDS_RELIABILITY_BEST_EFFORT, 0);
    dds_qset_history(qos, DDS_HISTORY_KEEP_LAST, 10);
  }
  return qos;
}

dds_qos_t* make_partition_qos(const std::string& partition) {
  dds_qos_t* qos = dds_create_qos();
  if (!partition.empty()) {
    const char* p = partition.c_str();
    dds_qset_partition(qos, 1, &p);
  }
  return qos;
}

struct EndpointTarget {
  std::string topic;
  std::string partition;
  bool reliable = true;
};

struct SubRecord {
  std::uint64_t id = 0;
  std::string keyexpr;
  SampleCallback cb;
  bool active = true;
};

}  // namespace

struct DdsBus::Impl {
  DdsOptions opt;
  bool cal_format = false;
  dds_entity_t participant = 0;
  dds_entity_t waitset = 0;
  dds_entity_t wakeup = 0;

  std::mutex mu;
  std::map<std::string, dds_entity_t> topics;
  std::map<std::string, dds_entity_t> publishers;
  std::map<std::pair<std::string, std::string>, dds_entity_t> writers;
  std::map<std::string, dds_entity_t> subscribers;

  struct ReaderSlot {
    dds_entity_t reader = 0;
    dds_entity_t cond = 0;
  };
  std::map<std::pair<std::string, std::string>, ReaderSlot> readers;
  std::unordered_map<dds_attach_t, dds_entity_t> rc_to_reader;
  std::vector<std::shared_ptr<SubRecord>> subs;
  std::uint64_t next_sub_id = 1;

  std::atomic<bool> running{true};
  std::thread rx_thread;

  explicit Impl(const DdsOptions& o) : opt(o) {
    if (opt.domain < 0 || opt.domain > 232) {
      throw std::invalid_argument("dds_domain must be in 0..232, got " + std::to_string(opt.domain));
    }
    if (opt.wire_format != "swarm" && opt.wire_format != "cal") {
      throw std::invalid_argument("unsupported dds_wire_format: " + opt.wire_format + " (expected swarm or cal)");
    }
    cal_format = (opt.wire_format == "cal");
    if (opt.partition_prefix.empty()) opt.partition_prefix = "swarm";

    // 멀티캐스트 차단 또는 명시 XML 파일 지정 시 도메인 구성 사전 등록
    std::string xml;
    if (!opt.config_file.empty()) {
      xml = read_text_file(opt.config_file);
    } else if (!opt.multicast_scouting) {
      xml = build_unicast_xml(opt.peers);
    }
    if (!xml.empty()) {
      const dds_entity_t dom = dds_create_domain(static_cast<dds_domainid_t>(opt.domain), xml.c_str());
      if (dom < 0 && dom != DDS_RETCODE_PRECONDITION_NOT_MET) {
        throw std::runtime_error(std::string("dds_create_domain failed: ") + dds_strretcode(dom));
      }
    }

    participant = dds_create_participant(static_cast<dds_domainid_t>(opt.domain), nullptr, nullptr);
    if (participant < 0) {
      throw std::runtime_error(std::string("dds_create_participant failed: ") + dds_strretcode(participant));
    }
    waitset = dds_create_waitset(participant);
    wakeup = dds_create_guardcondition(participant);
    if (waitset < 0 || wakeup < 0) {
      dds_delete(participant);
      throw std::runtime_error("failed to create Cyclone DDS waitset/guardcondition");
    }
    dds_waitset_attach(waitset, wakeup, wakeup);
    rx_thread = std::thread([this] { rx_loop(); });
  }

  ~Impl() { shutdown(); }

  void shutdown() {
    if (running.exchange(false)) {
      if (wakeup > 0) dds_set_guardcondition(wakeup, true);
      if (rx_thread.joinable()) rx_thread.join();
      if (waitset > 0) {
        dds_delete(waitset);
        waitset = 0;
      }
      if (participant > 0) {
        dds_delete(participant);
        participant = 0;
      }
    }
  }

  const dds_topic_descriptor_t* descriptor() const {
    return cal_format ? &lacal_CalEnvelope_desc : &swarm_dds_SwarmEnvelope_desc;
  }

  dds_entity_t ensure_topic_locked(const std::string& topic_name) {
    auto it = topics.find(topic_name);
    if (it != topics.end()) return it->second;
    const dds_entity_t t = dds_create_topic(participant, descriptor(), topic_name.c_str(), nullptr, nullptr);
    if (t < 0) {
      throw std::runtime_error("dds_create_topic(" + topic_name + ") failed: " + dds_strretcode(t));
    }
    topics.emplace(topic_name, t);
    return t;
  }

  dds_entity_t ensure_publisher_locked(const std::string& partition) {
    auto it = publishers.find(partition);
    if (it != publishers.end()) return it->second;
    dds_qos_t* pqos = make_partition_qos(partition);
    const dds_entity_t pub = dds_create_publisher(participant, pqos, nullptr);
    dds_delete_qos(pqos);
    if (pub < 0) {
      throw std::runtime_error("dds_create_publisher failed: " + std::string(dds_strretcode(pub)));
    }
    publishers.emplace(partition, pub);
    return pub;
  }

  dds_entity_t ensure_writer_locked(const EndpointTarget& ep, bool& created) {
    const auto wkey = std::make_pair(ep.topic, ep.partition);
    auto it = writers.find(wkey);
    if (it != writers.end()) {
      created = false;
      return it->second;
    }
    const dds_entity_t topic = ensure_topic_locked(ep.topic);
    const dds_entity_t pub = ensure_publisher_locked(ep.partition);
    dds_qos_t* qos = make_data_qos(ep.reliable, opt.reliable_all);
    const dds_entity_t w = dds_create_writer(pub, topic, qos, nullptr);
    dds_delete_qos(qos);
    if (w < 0) {
      throw std::runtime_error("dds_create_writer failed: " + std::string(dds_strretcode(w)));
    }
    writers.emplace(wkey, w);
    created = true;
    return w;
  }

  static void wait_publication_matched(dds_entity_t w) {
    // lockstep 프레임 0 유실 방지 (DEC-142 Phase 2): 락 밖에서 최초 1회 SEDP 매칭 대기(최대 100 ms, 즉시 탈출)
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(100);
    while (std::chrono::steady_clock::now() < deadline) {
      dds_publication_matched_status_t st{};
      if (dds_get_publication_matched_status(w, &st) == DDS_RETCODE_OK && st.current_count > 0) return;
      std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
  }

  dds_entity_t ensure_subscriber_locked(const std::string& partition) {
    auto it = subscribers.find(partition);
    if (it != subscribers.end()) return it->second;
    dds_qos_t* sqos = make_partition_qos(partition);
    const dds_entity_t sub = dds_create_subscriber(participant, sqos, nullptr);
    dds_delete_qos(sqos);
    if (sub < 0) {
      throw std::runtime_error("dds_create_subscriber failed: " + std::string(dds_strretcode(sub)));
    }
    subscribers.emplace(partition, sub);
    return sub;
  }

  void ensure_reader_locked(const EndpointTarget& ep) {
    const auto rkey = std::make_pair(ep.topic, ep.partition);
    if (readers.find(rkey) != readers.end()) return;
    const dds_entity_t topic = ensure_topic_locked(ep.topic);
    const dds_entity_t sub = ensure_subscriber_locked(ep.partition);
    dds_qos_t* qos = make_data_qos(ep.reliable, opt.reliable_all);
    const dds_entity_t r = dds_create_reader(sub, topic, qos, nullptr);
    dds_delete_qos(qos);
    if (r < 0) {
      throw std::runtime_error("dds_create_reader failed: " + std::string(dds_strretcode(r)));
    }
    const dds_entity_t rc = dds_create_readcondition(r, DDS_ANY_STATE);
    if (rc < 0) {
      dds_delete(r);
      throw std::runtime_error("dds_create_readcondition failed: " + std::string(dds_strretcode(rc)));
    }
    dds_waitset_attach(waitset, rc, rc);
    readers.emplace(rkey, ReaderSlot{r, rc});
    rc_to_reader.emplace(static_cast<dds_attach_t>(rc), r);
  }

  std::vector<EndpointTarget> resolve_subscribe_targets(std::string_view keyexpr) const {
    std::vector<EndpointTarget> out;
    const auto segs = split_key(keyexpr);
    auto add_qos_variants = [&](const std::string& base_prefix, const std::string& suffix,
                                const std::string& partition) {
      out.push_back({base_prefix + "r/" + suffix, partition, true});
      if (!opt.reliable_all) out.push_back({base_prefix + "b/" + suffix, partition, false});
    };

    if (cal_format) {
      if (!segs.empty() && segs[0] == "cal" && segs.size() >= 2) {
        const std::string escaped = escape_cal_topic(segs[1]);
        add_qos_variants("cal/", escaped, "");
        return out;
      }
      if (!segs.empty() && segs[0] == "swarm") {
        const std::string_view entity_seg = segs.size() > 1 ? segs[1] : "**";
        const std::string_view dir_seg = segs.size() > 2 ? segs[2] : "**";
        const std::string_view iface_seg = segs.size() > 3 ? segs[3] : "**";
        const std::string part =
            (entity_seg.find('*') != std::string_view::npos)
                ? (opt.partition_prefix + ".*")
                : (opt.partition_prefix + "." + std::string(entity_seg));
        std::vector<std::string_view> dirs;
        if (is_l1_dir(dir_seg)) dirs.push_back(dir_seg);
        else dirs.assign(kL1Dirs.begin(), kL1Dirs.end());
        std::vector<std::string_view> ifaces;
        if (is_l1_iface(iface_seg)) ifaces.push_back(iface_seg);
        else ifaces.assign(kL1Ifaces.begin(), kL1Ifaces.end());
        for (auto d : dirs) {
          for (auto i : ifaces) {
            const std::string cal_t = "swarm." + std::string(d) + "." + std::string(i);
            add_qos_variants("cal/", escape_cal_topic(cal_t), part);
          }
        }
        return out;
      }
      // 기타 키 폴백
      add_qos_variants("cal/", escape_cal_topic("swarm.other"), opt.partition_prefix + "._other");
      return out;
    }

    // SwarmEnvelope 와이어 형식
    if (!segs.empty() && segs[0] == "swarm") {
      const std::string_view entity_seg = segs.size() > 1 ? segs[1] : "**";
      const std::string_view dir_seg = segs.size() > 2 ? segs[2] : "**";
      const std::string_view iface_seg = segs.size() > 3 ? segs[3] : "**";
      const std::string part =
          (entity_seg.find('*') != std::string_view::npos)
              ? (opt.partition_prefix + ".*")
              : (opt.partition_prefix + "." + std::string(entity_seg));
      std::vector<std::string_view> dirs;
      if (is_l1_dir(dir_seg)) dirs.push_back(dir_seg);
      else dirs.assign(kL1Dirs.begin(), kL1Dirs.end());
      std::vector<std::string_view> ifaces;
      if (is_l1_iface(iface_seg)) ifaces.push_back(iface_seg);
      else ifaces.assign(kL1Ifaces.begin(), kL1Ifaces.end());
      for (auto d : dirs) {
        for (auto i : ifaces) {
          out.push_back({"swarm/" + std::string(d) + "/r/" + std::string(i), part, true});
          if (!opt.reliable_all) {
            out.push_back({"swarm/" + std::string(d) + "/b/" + std::string(i), part, false});
          }
        }
      }
      return out;
    }

    if (keyexpr == "**") {
      const std::string all_part = opt.partition_prefix + ".*";
      for (auto d : kL1Dirs) {
        for (auto i : kL1Ifaces) {
          out.push_back({"swarm/" + std::string(d) + "/r/" + std::string(i), all_part, true});
          if (!opt.reliable_all) {
            out.push_back({"swarm/" + std::string(d) + "/b/" + std::string(i), all_part, false});
          }
        }
      }
    }
    out.push_back({"swarm/other/r", opt.partition_prefix + "._other", true});
    if (!opt.reliable_all) out.push_back({"swarm/other/b", opt.partition_prefix + "._other", false});
    return out;
  }

  void rx_loop() {
    std::vector<dds_attach_t> triggered(64);
    constexpr int kBatch = 32;
    void* raw_samples[kBatch];
    dds_sample_info_t infos[kBatch];

    while (running.load(std::memory_order_acquire)) {
      std::size_t expected = 64;
      {
        std::lock_guard lock(mu);
        expected = std::max<std::size_t>(64, readers.size() + 2);
      }
      if (triggered.size() < expected) triggered.resize(expected);

      const dds_return_t ntrig = dds_waitset_wait(waitset, triggered.data(), triggered.size(), DDS_MSECS(100));
      dds_set_guardcondition(wakeup, false);
      if (!running.load(std::memory_order_acquire)) break;
      if (ntrig <= 0) continue;

      std::vector<dds_entity_t> active_readers;
      std::vector<std::shared_ptr<SubRecord>> active_subs;
      {
        std::lock_guard lock(mu);
        active_readers.reserve(static_cast<std::size_t>(ntrig));
        for (dds_return_t i = 0; i < ntrig; ++i) {
          if (triggered[static_cast<std::size_t>(i)] == static_cast<dds_attach_t>(wakeup)) continue;
          if (auto it = rc_to_reader.find(triggered[static_cast<std::size_t>(i)]); it != rc_to_reader.end()) {
            active_readers.push_back(it->second);
          }
        }
        active_subs = subs;
      }
      if (active_readers.empty()) continue;

      std::vector<Sample> batch;
      for (dds_entity_t r : active_readers) {
        for (;;) {
          std::memset(raw_samples, 0, sizeof(raw_samples));
          const dds_return_t n = dds_take(r, raw_samples, infos, kBatch, kBatch);
          if (n <= 0) break;
          for (dds_return_t i = 0; i < n; ++i) {
            if (!infos[i].valid_data || raw_samples[i] == nullptr) continue;
            Sample s;
            if (cal_format) {
              const auto* env = static_cast<const lacal_CalEnvelope*>(raw_samples[i]);
              const std::string_view svc = env->src_service ? std::string_view(env->src_service) : std::string_view{};
              if (svc.starts_with("swarm/")) {
                s.key = std::string(svc);
                s.encoding = env->server_id ? std::string(env->server_id) : std::string{};
              } else {
                const std::string_view ct = env->cal_topic ? std::string_view(env->cal_topic) : std::string_view{};
                const std::string_view mn =
                    env->message_name ? std::string_view(env->message_name) : std::string_view{};
                s.key = "cal/" + std::string(ct) + "/" + std::string(mn);
                if (env->encoding == 1) s.encoding = "application/json";
                else if (env->encoding == 2) s.encoding = "application/protobuf";
              }
              if (env->payload._buffer && env->payload._length > 0) {
                s.payload.assign(env->payload._buffer, env->payload._buffer + env->payload._length);
              }
            } else {
              const auto* env = static_cast<const swarm_dds_SwarmEnvelope*>(raw_samples[i]);
              s.key = env->key ? std::string(env->key) : std::string{};
              s.encoding = env->encoding ? std::string(env->encoding) : std::string{};
              if (env->payload._buffer && env->payload._length > 0) {
                s.payload.assign(env->payload._buffer, env->payload._buffer + env->payload._length);
              }
            }
            batch.push_back(std::move(s));
          }
          dds_return_loan(r, raw_samples, static_cast<uint32_t>(n));
          if (n < kBatch) break;
        }
      }

      for (const auto& sample : batch) {
        for (const auto& sub : active_subs) {
          if (!sub->active) continue;
          if (keys::keyexpr_matches(sub->keyexpr, sample.key)) {
            sub->cb(sample);
          }
        }
      }
    }
  }
  std::unique_ptr<Subscription> make_subscription(std::shared_ptr<Impl> self, std::shared_ptr<SubRecord> rec) {
    struct Handle final : public Subscription {
      std::weak_ptr<Impl> impl;
      std::shared_ptr<SubRecord> rec;
      Handle(std::weak_ptr<Impl> i, std::shared_ptr<SubRecord> r) : impl(std::move(i)), rec(std::move(r)) {}
      ~Handle() override {
        if (!rec) return;
        if (auto sp = impl.lock()) {
          std::lock_guard lock(sp->mu);
          rec->active = false;
          sp->subs.erase(std::remove(sp->subs.begin(), sp->subs.end(), rec), sp->subs.end());
          if (sp->wakeup > 0) dds_set_guardcondition(sp->wakeup, true);
        }
        rec.reset();
      }
    };
    return std::make_unique<Handle>(std::move(self), std::move(rec));
  }
};

DdsBus::DdsBus(const DdsOptions& options) : impl_(std::make_shared<Impl>(options)) {}

DdsBus::~DdsBus() {
  if (impl_) impl_->shutdown();
}

void DdsBus::put(std::string_view key, std::span<const std::uint8_t> payload, std::string_view encoding) {
  if (key.find('*') != std::string_view::npos) throw std::invalid_argument("wildcard in put key");

  const auto segs = split_key(key);
  EndpointTarget ep;

  if (impl_->cal_format) {
    lacal_CalEnvelope env{};
    std::string msg_name, cal_topic, src_system, src_service, server_id;
    if (segs.size() >= 3 && segs[0] == "cal") {
      cal_topic = std::string(segs[1]);
      msg_name = std::string(segs[2]);
      const bool reliable = is_reliable_cal(msg_name, impl_->opt.reliable_all);
      ep = {cal_dds_topic(cal_topic, reliable), "", reliable};
      env.encoding = (encoding.empty() || encoding.find("json") != std::string_view::npos) ? 1 : 2;
    } else if (segs.size() >= 5 && segs[0] == "swarm" && is_l1_dir(segs[2]) && is_l1_iface(segs[3])) {
      src_system = std::string(segs[1]);
      cal_topic = "swarm." + std::string(segs[2]) + "." + std::string(segs[3]);
      msg_name = std::string(segs[4]);
      src_service = std::string(key);
      server_id = std::string(encoding);
      const bool reliable = is_reliable_swarm(segs[3], segs[4], impl_->opt.reliable_all);
      ep = {cal_dds_topic(cal_topic, reliable), impl_->opt.partition_prefix + "." + src_system, reliable};
      env.encoding = (encoding.find("json") != std::string_view::npos) ? 1 : 2;
    } else {
      cal_topic = "swarm.other";
      msg_name = segs.empty() ? std::string(key) : std::string(segs.back());
      src_service = std::string(key);
      server_id = std::string(encoding);
      const bool reliable = impl_->opt.reliable_all;
      ep = {cal_dds_topic(cal_topic, reliable), impl_->opt.partition_prefix + "._other", reliable};
      env.encoding = (encoding.find("json") != std::string_view::npos) ? 1 : 2;
    }

    env.message_name = const_cast<char*>(msg_name.c_str());
    env.cal_topic = const_cast<char*>(cal_topic.c_str());
    env.src_system = const_cast<char*>(src_system.c_str());
    env.src_service = const_cast<char*>(src_service.c_str());
    env.server_id = const_cast<char*>(server_id.c_str());
    env.payload._length = static_cast<uint32_t>(payload.size());
    env.payload._maximum = static_cast<uint32_t>(payload.size());
    env.payload._buffer = const_cast<uint8_t*>(payload.data());
    env.payload._release = false;

    dds_entity_t w = 0;
    bool created = false;
    {
      std::lock_guard lock(impl_->mu);
      w = impl_->ensure_writer_locked(ep, created);
    }
    if (created && impl_->opt.reliable_all) DdsBus::Impl::wait_publication_matched(w);
    const dds_return_t rc = dds_write(w, &env);
    if (rc < 0) throw std::runtime_error(std::string("dds_write(CalEnvelope) failed: ") + dds_strretcode(rc));
    return;
  }

  // SwarmEnvelope 와이어 형식
  if (segs.size() >= 5 && segs[0] == "swarm" && is_l1_dir(segs[2]) && is_l1_iface(segs[3])) {
    const bool reliable = is_reliable_swarm(segs[3], segs[4], impl_->opt.reliable_all);
    ep = {"swarm/" + std::string(segs[2]) + "/" + (reliable ? "r/" : "b/") + std::string(segs[3]),
          impl_->opt.partition_prefix + "." + std::string(segs[1]), reliable};
  } else {
    const bool reliable = impl_->opt.reliable_all;
    ep = {std::string("swarm/other/") + (reliable ? "r" : "b"), impl_->opt.partition_prefix + "._other", reliable};
  }

  std::string key_str(key);
  std::string enc_str(encoding);
  swarm_dds_SwarmEnvelope env{};
  env.key = const_cast<char*>(key_str.c_str());
  env.encoding = const_cast<char*>(enc_str.c_str());
  env.payload._length = static_cast<uint32_t>(payload.size());
  env.payload._maximum = static_cast<uint32_t>(payload.size());
  env.payload._buffer = const_cast<uint8_t*>(payload.data());
  env.payload._release = false;

  dds_entity_t w = 0;
  bool created = false;
  {
    std::lock_guard lock(impl_->mu);
    w = impl_->ensure_writer_locked(ep, created);
  }
  if (created && impl_->opt.reliable_all) DdsBus::Impl::wait_publication_matched(w);
  const dds_return_t rc = dds_write(w, &env);
  if (rc < 0) throw std::runtime_error(std::string("dds_write(SwarmEnvelope) failed: ") + dds_strretcode(rc));
}

std::unique_ptr<Subscription> DdsBus::subscribe(std::string_view keyexpr, SampleCallback cb) {
  const auto targets = impl_->resolve_subscribe_targets(keyexpr);
  auto rec = std::make_shared<SubRecord>();
  rec->keyexpr = std::string(keyexpr);
  rec->cb = std::move(cb);
  {
    std::lock_guard lock(impl_->mu);
    rec->id = impl_->next_sub_id++;
    for (const auto& ep : targets) impl_->ensure_reader_locked(ep);
    impl_->subs.push_back(rec);
    if (impl_->wakeup > 0) dds_set_guardcondition(impl_->wakeup, true);
  }
  return impl_->make_subscription(impl_, std::move(rec));
}

std::unique_ptr<Subscription> DdsBus::serve(std::string_view, QueryHandler) {
  throw std::logic_error("dds backend does not support queryable; use zenoh for sim/ctrl/**");
}

std::vector<Sample> DdsBus::get(std::string_view, std::chrono::milliseconds) {
  throw std::logic_error("dds backend does not support queryable; use zenoh for sim/ctrl/**");
}

}  // namespace swarm::bus
