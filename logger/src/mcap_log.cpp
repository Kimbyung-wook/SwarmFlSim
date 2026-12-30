// IMP-LOG-001~004: MCAP 기록·재생 (DEC-011, PRP-LOG-001)
#define MCAP_IMPLEMENTATION
#include <mcap/mcap.hpp>

#include "swarm/logger/mcap_log.hpp"

#include <google/protobuf/descriptor.h>
#include <google/protobuf/descriptor.pb.h>

#include <algorithm>
#include <cstdio>
#include <chrono>
#include <condition_variable>
#include <deque>
#include <map>
#include <unordered_map>
#include <mutex>
#include <set>
#include <stdexcept>
#include <thread>
#include <utility>
#include <vector>

#include "swarm/v1/c2.pb.h"
#include "swarm/v1/common.pb.h"
#include "swarm/v1/entity.pb.h"
#include "swarm/v1/fa.pb.h"
#include "swarm/v1/link.pb.h"
#include "swarm/v1/mp.pb.h"
#include "swarm/v1/ms.pb.h"
#include "swarm/v1/p2p.pb.h"
#include "swarm/v1/sim.pb.h"
#include "swarm/v1/truth.pb.h"
#include "swarm/v1/vi.pb.h"

namespace swarm::logger {

namespace {
constexpr std::string_view kProtobufPrefix = "application/protobuf;";
constexpr std::string_view kRawEncoding = "application/octet-stream";

void add_file(const google::protobuf::FileDescriptor* f, std::set<std::string>& seen,
              google::protobuf::FileDescriptorSet& out) {
  if (!seen.insert(std::string(f->name())).second) return;
  for (int i = 0; i < f->dependency_count(); ++i) add_file(f->dependency(i), seen, out);
  f->CopyTo(out.add_file());
}
}  // namespace

std::uint64_t system_clock_ns() {
  using namespace std::chrono;
  return static_cast<std::uint64_t>(duration_cast<nanoseconds>(system_clock::now().time_since_epoch()).count());
}

std::uint64_t steady_clock_ns() {
  using namespace std::chrono;
  return static_cast<std::uint64_t>(duration_cast<nanoseconds>(steady_clock::now().time_since_epoch()).count());
}

std::string file_descriptor_set(const google::protobuf::Descriptor* d) {
  google::protobuf::FileDescriptorSet set;
  std::set<std::string> seen;
  add_file(d->file(), seen, set);
  return set.SerializeAsString();
}

std::string_view protobuf_type_of(std::string_view encoding) {
  if (!encoding.starts_with(kProtobufPrefix)) return {};
  return encoding.substr(kProtobufPrefix.size());
}

void ensure_swarm_descriptors() {
  // .proto 파일마다 메시지 하나를 참조하면 그 파일의 디스크립터가 등록된다
  static const bool done = [] {
    (void)v1::TaskCommand::descriptor();
    (void)v1::Header::descriptor();
    (void)v1::EntitySpec::descriptor();
    (void)v1::ControlOutput::descriptor();
    (void)v1::LinkEnvelope::descriptor();
    (void)v1::MissionPlan::descriptor();
    (void)v1::Detection::descriptor();
    (void)v1::PeerStatus::descriptor();
    (void)v1::SimCommand::descriptor();
    (void)v1::TruthFrame::descriptor();
    (void)v1::FlightCommand::descriptor();
    return true;
  }();
  (void)done;
}

// ---------------------------------------------------------------- Recorder

struct Recorder::Impl {
  // IMP-LOG-012: 콜백은 (키, 인코딩) 문자열을 복사하지 않고 정수 id만 달아 둔다
  struct Item {
    std::uint64_t t;
    std::uint32_t kid;  // keys[kid] = (키, 인코딩)
    std::uint32_t overhead;  // 키·인코딩 길이 (큐 바이트 계산용, 이전과 같은 값)
    std::vector<std::uint8_t> payload;
    std::size_t bytes() const { return payload.size() + overhead; }
  };

  RecorderOptions opts;
  mutable std::mutex mu;  // writer, 맵, count, open
  mcap::McapWriter writer;
  bool open = false;
  std::map<std::string, mcap::SchemaId> schemas;                          // 타입 이름 → id
  std::map<std::pair<std::string, std::string>, mcap::ChannelId> channels;  // (키, 인코딩) → id
  std::vector<mcap::ChannelId> chan_of;  // kid → 채널 id (0 = 아직 없음; MCAP 채널 id는 0부터라 +1로 저장)
  std::vector<std::uint32_t> seq;        // kid → 다음 sequence
  std::uint64_t count = 0;
  std::uint64_t last_t = 0;
  std::unique_ptr<Subscription> sub;
  std::unique_ptr<Subscription> l1_sub;

  // IMP-LOG-010: 쓰기 큐
  mutable std::mutex qmu;
  std::condition_variable qcv;
  std::deque<Item> queue;
  std::size_t queue_bytes = 0;
  std::size_t peak_messages = 0, peak_bytes = 0;
  std::uint64_t dropped = 0;
  bool stopping = false;
  bool writer_waiting = false;  // 쓰기 스레드가 잠들어 있을 때만 깨운다
  std::thread worker;
  // (키 NUL 인코딩) → kid. qmu로 보호. keys는 qmu 아래에서만 늘어나고 쓰기 스레드는 사본을 읽는다
  std::unordered_map<std::string, std::uint32_t> intern;
  std::vector<std::pair<std::string, std::string>> keys;

  mcap::SchemaId schema_for(std::string_view type_name) {
    if (type_name.empty()) return 0;
    const std::string name(type_name);
    if (auto it = schemas.find(name); it != schemas.end()) return it->second;
    mcap::SchemaId id = 0;
    if (const auto* d = google::protobuf::DescriptorPool::generated_pool()->FindMessageTypeByName(name)) {
      mcap::Schema schema(name, "protobuf", file_descriptor_set(d));
      writer.addSchema(schema);
      id = schema.id;
    }
    schemas.emplace(name, id);  // 모르는 타입은 스키마 없이(0) 기록한다
    return id;
  }

  mcap::ChannelId channel_for(const std::string& skey, const std::string& sencoding) {
    auto key = std::make_pair(skey, sencoding);
    if (auto it = channels.find(key); it != channels.end()) return it->second;
    const auto type_name = protobuf_type_of(sencoding);
    const auto schema_id = schema_for(type_name);
    std::string msg_encoding = schema_id != 0 ? "protobuf" : (sencoding.empty() ? std::string(kRawEncoding) : sencoding);
    mcap::Channel ch(skey, msg_encoding, schema_id, {{std::string(kEncodingMetaKey), sencoding}});
    writer.addChannel(ch);
    channels.emplace(std::move(key), ch.id);
    return ch.id;
  }

  // mu를 쥔 채 호출. kinfo는 이 항목의 (키, 인코딩) 사본
  void write_item(const Item& s, const std::pair<std::string, std::string>& kinfo) {
    if (!open) return;
    if (chan_of.size() <= s.kid) {
      chan_of.resize(s.kid + 1, 0);
      seq.resize(s.kid + 1, 0);
    }
    if (chan_of[s.kid] == 0) chan_of[s.kid] = channel_for(kinfo.first, kinfo.second) + 1;
    mcap::Message m;
    m.channelId = chan_of[s.kid] - 1;
    m.sequence = seq[s.kid]++;
    // 색인 없이도 파일 순서 = log_time 순이도록 시각이 거꾸로 가지 않게 한다 (IMP-LOG-011)
    last_t = std::max(last_t, s.t);
    m.logTime = last_t;
    m.publishTime = last_t;
    m.data = reinterpret_cast<const std::byte*>(s.payload.data());
    m.dataSize = s.payload.size();
    if (const auto st = writer.write(m); !st.ok()) {
      std::fprintf(stderr, "swarm_logger: mcap write: %s\n", st.message.c_str());
      return;
    }
    ++count;
  }

  // 구독 콜백(여러 스레드): 복사해 큐에 넣는다. 상한을 넘으면 버리고 센다
  void on_sample(const Sample& s) {
    const auto t = opts.clock();
    const auto overhead = static_cast<std::uint32_t>(s.key.size() + s.encoding.size());
    Item it{t, 0, overhead, {s.payload.begin(), s.payload.end()}};
    const auto bytes = it.bytes();
    bool wake = false;
    {
      std::lock_guard lock(qmu);
      if (stopping) return;
      if (queue.size() >= opts.max_queue_messages || queue_bytes + bytes > opts.max_queue_bytes) {
        ++dropped;
        return;
      }
      thread_local std::string scratch;
      scratch.assign(s.key);
      scratch.push_back('\0');
      scratch.append(s.encoding);
      auto f = intern.find(scratch);
      if (f == intern.end()) {
        f = intern.emplace(scratch, static_cast<std::uint32_t>(keys.size())).first;
        keys.emplace_back(s.key, s.encoding);
      }
      it.kid = f->second;
      queue_bytes += bytes;
      wake = writer_waiting && queue.empty();
      queue.push_back(std::move(it));
      peak_messages = std::max(peak_messages, queue.size());
      peak_bytes = std::max(peak_bytes, queue_bytes);
    }
    if (wake) qcv.notify_one();
  }

  void run() {
    std::deque<Item> batch;
    std::vector<std::pair<std::string, std::string>> known;  // keys의 쓰기 스레드 쪽 사본
    for (;;) {
      {
        std::unique_lock lock(qmu);
        writer_waiting = true;
        qcv.wait(lock, [&] { return stopping || !queue.empty(); });
        if (queue.empty()) return;  // stopping이고 다 비웠다
        // IMP-LOG-012: 첫 항목에 바로 깨지 말고 잠깐 모아 한 번에 쓴다 (깨우기·문맥 전환 비용)
        if (!stopping && queue.size() < kCoalesceMessages)
          qcv.wait_for(lock, kCoalesce, [&] { return stopping || queue.size() >= kCoalesceMessages; });
        writer_waiting = false;
        batch.swap(queue);
        for (auto i = known.size(); i < keys.size(); ++i) known.push_back(keys[i]);
      }
      {
        std::lock_guard lock(mu);
        for (const auto& it : batch) write_item(it, known[it.kid]);
      }
      {
        std::lock_guard lock(qmu);
        for (const auto& it : batch) queue_bytes -= it.bytes();
      }
      batch.clear();
    }
  }

  static constexpr std::chrono::milliseconds kCoalesce{2};
  static constexpr std::size_t kCoalesceMessages = 256;
};

bool compression_supported(Compression c) {
  switch (c) {
    case Compression::kNone: return true;
    case Compression::kLz4:
#ifdef MCAP_COMPRESSION_NO_LZ4
      return false;
#else
      return true;
#endif
    case Compression::kZstd:
#ifdef MCAP_COMPRESSION_NO_ZSTD
      return false;
#else
      return true;
#endif
  }
  return false;
}

Recorder::Recorder(Bus& bus, const std::filesystem::path& path, RecorderOptions opts, Bus* l1_bus)
    : impl_(std::make_unique<Impl>()) {
  ensure_swarm_descriptors();
  impl_->opts = std::move(opts);
  if (!compression_supported(impl_->opts.compression)) {
    throw std::invalid_argument("mcap compression not supported in this build");
  }
  mcap::McapWriterOptions wopts("");
  wopts.library = "swarm-logger";
  switch (impl_->opts.compression) {
    case Compression::kNone: wopts.compression = mcap::Compression::None; break;
    case Compression::kLz4: wopts.compression = mcap::Compression::Lz4; break;
    case Compression::kZstd: wopts.compression = mcap::Compression::Zstd; break;
  }
  // IMP-LOG-011: 메시지 색인은 청크마다 채널 수만큼 writer 메모리에 쌓여 부하에 비례해 RSS가 늘어난다 (QA-006)
  wopts.noMessageIndex = !impl_->opts.message_index;
  if (const auto st = impl_->writer.open(path.string(), wopts); !st.ok())
    throw std::runtime_error("mcap open " + path.string() + ": " + st.message);
  impl_->open = true;
  impl_->worker = std::thread([impl = impl_.get()] { impl->run(); });
  impl_->sub = bus.subscribe(impl_->opts.keyexpr, [impl = impl_.get()](const Sample& s) { impl->on_sample(s); });
  if (l1_bus != nullptr && l1_bus != &bus) {
    // IMP-LOG-015 (DEC-142): 별도 L1 버스 동시 구독. opts.keyexpr가 swarm/·cal/이면 그대로, 아니면 swarm/** 구독
    const std::string l1_key =
        (impl_->opts.keyexpr.starts_with("swarm/") || impl_->opts.keyexpr.starts_with("cal/"))
            ? impl_->opts.keyexpr
            : std::string("swarm/**");
    impl_->l1_sub = l1_bus->subscribe(l1_key, [impl = impl_.get()](const Sample& s) {
      if (keys::keyexpr_matches(impl->opts.keyexpr, s.key)) impl->on_sample(s);
    });
  }
}

Recorder::~Recorder() { close(); }

void Recorder::close() {
  impl_->l1_sub.reset();
  impl_->sub.reset();
  {
    std::lock_guard lock(impl_->qmu);
    impl_->stopping = true;
  }
  impl_->qcv.notify_all();
  if (impl_->worker.joinable()) impl_->worker.join();  // 큐에 남은 것을 모두 쓴 뒤 끝난다
  std::lock_guard lock(impl_->mu);
  if (!impl_->open) return;
  impl_->writer.close();
  impl_->open = false;
}

std::uint64_t Recorder::message_count() const {
  std::lock_guard lock(impl_->mu);
  return impl_->count;
}

std::uint64_t Recorder::dropped_count() const {
  std::lock_guard lock(impl_->qmu);
  return impl_->dropped;
}

RecorderStats Recorder::stats() const {
  RecorderStats r;
  {
    std::lock_guard lock(impl_->mu);
    r.written = impl_->count;
  }
  std::lock_guard lock(impl_->qmu);
  r.dropped = impl_->dropped;
  r.queue_messages = impl_->queue.size();
  r.queue_bytes = impl_->queue_bytes;
  r.peak_queue_messages = impl_->peak_messages;
  r.peak_queue_bytes = impl_->peak_bytes;
  return r;
}

std::size_t Recorder::channel_count() const {
  std::lock_guard lock(impl_->mu);
  return impl_->channels.size();
}

// ---------------------------------------------------------------- Replay

namespace {
std::string replay_encoding(const mcap::Channel& ch, const mcap::SchemaPtr& schema) {
  if (auto it = ch.metadata.find(std::string(kEncodingMetaKey)); it != ch.metadata.end()) return it->second;
  if (schema && schema->encoding == "protobuf") return protobuf_encoding(schema->name);  // 외부 도구가 만든 파일
  return ch.messageEncoding;
}

class Reader {
 public:
  explicit Reader(const std::filesystem::path& path) {
    if (const auto st = reader_.open(path.string()); !st.ok())
      throw std::runtime_error("mcap open " + path.string() + ": " + st.message);
  }
  ~Reader() { reader_.close(); }

  template <typename F>
  void for_each(F&& f) {
    mcap::ReadMessageOptions o;
    // 메시지 색인이 있으면 log_time 순, 없으면(기록기 기본) 파일 순서 = log_time 순 (IMP-LOG-011)
    o.readOrder = indexed() ? mcap::ReadMessageOptions::ReadOrder::LogTimeOrder
                            : mcap::ReadMessageOptions::ReadOrder::FileOrder;
    std::string problem;
    auto view = reader_.readMessages([&](const mcap::Status& st) { problem = st.message; }, o);
    for (const auto& mv : view)
      if (!f(mv)) return;
    if (!problem.empty()) throw std::runtime_error("mcap read: " + problem);
  }

 private:
  bool indexed() {
    if (!reader_.readSummary(mcap::ReadSummaryMethod::AllowFallbackScan, [](const mcap::Status&) {}).ok()) return false;
    const auto& chunks = reader_.chunkIndexes();
    if (chunks.empty()) return false;
    return std::all_of(chunks.begin(), chunks.end(), [](const mcap::ChunkIndex& c) { return !c.messageIndexOffsets.empty(); });
  }

  mcap::McapReader reader_;
};
}  // namespace

ReplayStats replay(Bus& bus, const std::filesystem::path& path, const ReplayOptions& opts, std::stop_token stop,
                   Bus* l1_bus) {
  ReplayStats stats;
  Reader reader(path);
  std::map<mcap::ChannelId, std::string> encodings;
  bool first = true;
  bool seen_any = false;
  std::uint64_t file_log0 = 0;
  std::uint64_t log0 = 0, wall0 = 0;
  std::function<void(std::uint64_t)> wait = opts.wait_until;
  if (!wait) {
    wait = [&opts](std::uint64_t until) {
      const auto now = opts.now();
      if (until > now) std::this_thread::sleep_for(std::chrono::nanoseconds(until - now));
    };
  }

  reader.for_each([&](const mcap::MessageView& mv) {
    if (stop.stop_requested()) {
      stats.stopped = true;
      return false;
    }
    const auto t = mv.message.logTime;
    if (!seen_any) {
      file_log0 = t;
      seen_any = true;
    }
    // IMP-LOG-016: 시간축 Seek 필터링 (첫 메시지 log_time 기준 상대 시각 [s])
    const double rel_s = static_cast<double>(t - file_log0) * 1e-9;
    if (opts.end_s >= 0.0 && rel_s > opts.end_s) {
      return false;
    }
    if (opts.start_s >= 0.0 && rel_s < opts.start_s) {
      ++stats.skipped;
      return true;
    }
    const auto& ch = *mv.channel;
    if (!keys::keyexpr_matches(opts.keyexpr, ch.topic)) {
      ++stats.skipped;
      return true;
    }
    if (first) {
      log0 = t;
      wall0 = opts.now();
      first = false;
    } else if (opts.rate > 0) {
      wait(wall0 + static_cast<std::uint64_t>(static_cast<double>(t - log0) / opts.rate));
    }
    auto it = encodings.find(ch.id);
    if (it == encodings.end()) it = encodings.emplace(ch.id, replay_encoding(ch, mv.schema)).first;
    const std::span<const std::uint8_t> data{reinterpret_cast<const std::uint8_t*>(mv.message.data),
                                             mv.message.dataSize};
    // IMP-LOG-008: 재생 중임을 SimStatus.replay로 알린다 (DEC-031)
    // IMP-LOG-015: l1_bus가 있으면 swarm/·cal/ 키는 l1_bus로 발행한다 (DEC-142)
    const bool is_l1 = std::string_view(ch.topic).starts_with("swarm/") || std::string_view(ch.topic).starts_with("cal/");
    Bus& target = (l1_bus != nullptr && is_l1) ? *l1_bus : bus;
    v1::SimStatus status;
    if (ch.topic == keys::kSimCtrlStatus && status.ParseFromArray(data.data(), static_cast<int>(data.size()))) {
      status.set_replay(true);
      const auto bytes = status.SerializeAsString();
      target.put(ch.topic, {reinterpret_cast<const std::uint8_t*>(bytes.data()), bytes.size()}, it->second);
    } else {
      target.put(ch.topic, data, it->second);
    }
    stats.log_span_ns = t - log0;
    ++stats.messages;
    return true;
  });
  return stats;
}

McapInfo inspect(const std::filesystem::path& path) {
  McapInfo info;
  std::map<std::string, ChannelInfo> by_topic;
  Reader reader(path);
  reader.for_each([&](const mcap::MessageView& mv) {
    auto& ci = by_topic[mv.channel->topic];
    if (ci.messages == 0) {
      ci.topic = mv.channel->topic;
      ci.encoding = replay_encoding(*mv.channel, mv.schema);
      ci.schema_name = mv.schema ? mv.schema->name : "";
    }
    ++ci.messages;
    const auto t = mv.message.logTime;
    if (info.messages == 0) info.start_ns = t;
    info.end_ns = t;
    ++info.messages;
    return true;
  });
  for (auto& [_, ci] : by_topic) info.channels.push_back(std::move(ci));
  return info;
}

}  // namespace swarm::logger
