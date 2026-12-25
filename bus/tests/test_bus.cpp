// TC-API-004: open_bus 백엔드 선택·명령행 옵션, Zenoh가 있으면 두 세션 간 송수신 (DEC-026)
// TC-API-012: 조회 serve/get, memory와 Zenoh(다른 세션·같은 세션) (DEC-109)
// TC-API-016: 선택적 Cyclone DDS 백엔드(SwarmEnvelope·CalEnvelope, Partition 격리, Silent fallback 금지, DEC-142)
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#include "swarm/api/keys.hpp"
#include "swarm/bus/open_bus.hpp"

namespace {

using namespace swarm;
using namespace std::chrono_literals;

int g_failures = 0;

void check(bool cond, const char* what) {
  if (!cond) {
    std::fprintf(stderr, "FAIL: %s\n", what);
    ++g_failures;
  }
}

std::vector<std::uint8_t> bytes(std::string_view s) { return {s.begin(), s.end()}; }

}  // namespace

int main() {
  // 명령행 옵션: 버스 옵션만 소비한다 (Zenoh + DDS 플래그 포함)
  bus::BusConfig cfg;
  const std::vector<std::string> argv = {
      "--bus", "memory", "--connect", "tcp/10.0.0.1:7447", "--no-multicast",
      "--dds-domain", "42", "--dds-peer", "127.0.0.1", "--dds-format", "cal", "--dds-reliable-all",
      "--frames"};
  std::size_t i = 0, consumed = 0;
  while (i < argv.size()) {
    const std::string flag = argv[i++];
    if (!bus::parse_bus_arg(cfg, flag, [&] { return argv.at(i++); })) break;
    ++consumed;
  }
  check(consumed == 7 && cfg.backend == "memory" && cfg.connect.size() == 1 && !cfg.multicast_scouting &&
            cfg.dds_domain == 42 && cfg.dds_peers.size() == 1 && cfg.dds_peers[0] == "127.0.0.1" &&
            cfg.dds_wire_format == "cal" && cfg.dds_reliable_all,
        "parse_bus_arg consumes bus and DDS options only");

  // memory 백엔드
  auto mem = bus::open_bus(cfg);
  int got = 0;
  {
    auto sub = mem->subscribe("truth/**", [&](const Sample&) { ++got; });
    const auto p = bytes("x");
    mem->put(keys::kTruthState, p, "");
  }
  check(got == 1, "memory backend delivers");

  // TC-API-012: memory 조회. 응답자 해제 뒤 빈 목록
  {
    auto srv = mem->serve(keys::kSimCtrlScenario, [](std::string_view) {
      return std::vector<Sample>{{std::string(keys::kSimCtrlScenario), bytes("scn"), "application/protobuf;swarm.v1.Scenario"}};
    });
    const auto r = mem->get(keys::kSimCtrlScenario, 100ms);
    check(r.size() == 1 && r[0].payload == bytes("scn") && r[0].encoding == "application/protobuf;swarm.v1.Scenario",
          "memory get returns served sample");
    check(mem->get("sim/ctrl/**", 100ms).size() == 1, "memory get with wildcard");
    check(mem->get("truth/state", 100ms).empty(), "memory get without server is empty");
  }
  check(mem->get(keys::kSimCtrlScenario, 100ms).empty(), "memory serve stops on release");

  // 알 수 없는 백엔드 거부
  bool threw_unknown = false;
  try {
    bus::BusConfig bad;
    bad.backend = "unknown_backend";
    bus::open_bus(bad);
  } catch (const std::invalid_argument&) {
    threw_unknown = true;
  }
  check(threw_unknown, "unknown backend throws");
  check(bus::default_backend() == (bus::zenoh_available() ? "zenoh" : "memory"), "default backend");

  // TC-API-016: 미빌드 시 dds 명시 요청은 Silent fallback 없이 빌드 안내와 함께 예외 발생 (DEC-142)
  if (!bus::dds_available()) {
    bool threw_dds = false;
    std::string err_msg;
    try {
      bus::BusConfig dds_cfg;
      dds_cfg.backend = "dds";
      bus::open_bus(dds_cfg);
    } catch (const std::invalid_argument& e) {
      threw_dds = true;
      err_msg = e.what();
    }
    check(threw_dds && err_msg.find("SWARM_BUS_WITH_DDS=ON") != std::string::npos,
          "dds backend throws build hint without silent fallback when disabled");

    bool threw_l1_dds = false;
    try {
      bus::BusConfig l1_dds;
      l1_dds.backend = "memory";
      l1_dds.l1_backend = "dds";
      (void)bus::open_l1_bus(l1_dds);
    } catch (const std::invalid_argument&) {
      threw_l1_dds = true;
    }
    check(threw_l1_dds, "open_l1_bus(dds) throws without silent fallback when disabled");
  }

  // Phase 2: --l1-bus 파싱 및 open_l1_bus() 공유/분리 동작 (DEC-142)
  {
    bus::BusConfig parsed;
    int idx = 0;
    const std::vector<std::string> vals = {"dds"};
    check(bus::parse_bus_arg(parsed, "--l1-bus", [&]() { return vals[static_cast<std::size_t>(idx++)]; }),
          "parse --l1-bus");
    check(parsed.l1_backend == "dds", "--l1-bus sets l1_backend");

    bus::BusConfig same;
    same.backend = "memory";
    same.l1_backend = "";
    check(bus::open_l1_bus(same) == nullptr, "open_l1_bus empty returns nullptr");
    same.l1_backend = "memory";
    check(bus::open_l1_bus(same) == nullptr, "open_l1_bus same as base returns nullptr");
    if (bus::zenoh_available()) {
      bus::BusConfig split;
      split.backend = "zenoh";
      split.l1_backend = "memory";
      auto l1 = bus::open_l1_bus(split);
      check(l1 != nullptr, "open_l1_bus different backend opens separate bus");
    }
  }

  // Zenoh 백엔드: 멀티캐스트에 의존하지 않도록 한쪽이 듣고 다른 쪽이 접속한다
  if (bus::zenoh_available()) {
    bus::BusConfig a;
    a.backend = "zenoh";
    a.zenoh_mode = "peer";
    a.listen = {"tcp/127.0.0.1:17457"};
    a.multicast_scouting = false;
    bus::BusConfig b;
    b.backend = "zenoh";
    b.zenoh_mode = "peer";
    b.connect = {"tcp/127.0.0.1:17457"};
    b.multicast_scouting = false;
    auto za = bus::open_bus(a);
    auto zb = bus::open_bus(b);
    std::atomic<int> n{0};
    std::mutex mu;
    std::string enc;
    auto sub = zb->subscribe(keys::kTxAll, [&](const Sample& s) {
      if (s.payload == bytes("hello")) {
        std::lock_guard lock(mu);
        enc = s.encoding;
        ++n;
      }
    });
    const auto key = keys::tx("uav-001", keys::Iface::P2P, "PeerStatus");
    const auto payload = bytes("hello");
    const auto end = std::chrono::steady_clock::now() + 5s;
    while (n == 0 && std::chrono::steady_clock::now() < end) {
      za->put(key, payload, protobuf_encoding("swarm.v1.LinkEnvelope"));
      std::this_thread::sleep_for(50ms);
    }
    check(n > 0, "zenoh backend delivers across sessions");
    std::lock_guard lock(mu);
    check(enc == protobuf_encoding("swarm.v1.LinkEnvelope"), "zenoh preserves encoding");

    // TC-API-012: Zenoh 조회. 다른 세션과 같은 세션 모두 응답을 받는다
    std::atomic<int> served{0};
    auto srv = za->serve(keys::kSimCtrlScenario, [&](std::string_view) {
      ++served;
      return std::vector<Sample>{{std::string(keys::kSimCtrlScenario), bytes("scn"), protobuf_encoding("swarm.v1.Scenario")}};
    });
    std::vector<Sample> r;
    const auto qend = std::chrono::steady_clock::now() + 5s;
    while (r.empty() && std::chrono::steady_clock::now() < qend) r = zb->get(keys::kSimCtrlScenario, 500ms);
    check(r.size() == 1 && r[0].key == std::string(keys::kSimCtrlScenario) && r[0].payload == bytes("scn") &&
              r[0].encoding == protobuf_encoding("swarm.v1.Scenario"),
          "zenoh get across sessions");
    const auto local = za->get(keys::kSimCtrlScenario, 500ms);
    check(local.size() == 1 && local[0].payload == bytes("scn"), "zenoh get in same session");
    srv.reset();
    check(zb->get(keys::kSimCtrlScenario, 300ms).empty(), "zenoh serve stops on release");
  } else {
    std::puts("swarm_bus_tests: zenoh not built, zenoh case skipped");
  }

  // TC-API-016: Cyclone DDS 백엔드 (SWARM_BUS_WITH_DDS=ON 빌드에서 실행, DEC-142)
  if (bus::dds_available()) {
    // 1. SwarmEnvelope: 양방향 송수신, Partition 격리, 와일드카드, 인코딩 보존
    bus::BusConfig da;
    da.backend = "dds";
    da.multicast_scouting = false;
    da.dds_domain = 42;
    da.dds_peers = {"127.0.0.1"};
    da.dds_wire_format = "swarm";
    da.dds_reliable_all = true;

    auto dds_a = bus::open_bus(da);
    auto dds_b = bus::open_bus(da);

    std::mutex mu;
    std::vector<Sample> uav1_rx;
    std::vector<Sample> uav2_rx;
    std::vector<Sample> all_tx;

    auto sub_u1 = dds_b->subscribe(keys::rx_all("uav-001"), [&](const Sample& s) {
      std::lock_guard lock(mu);
      uav1_rx.push_back(s);
    });
    auto sub_u2 = dds_b->subscribe(keys::rx_all("uav-002"), [&](const Sample& s) {
      std::lock_guard lock(mu);
      uav2_rx.push_back(s);
    });
    auto sub_tx = dds_b->subscribe(keys::kTxAll, [&](const Sample& s) {
      std::lock_guard lock(mu);
      all_tx.push_back(s);
    });

    const std::string k_rx1 = keys::rx("uav-001", keys::Iface::C2, "TaskCommand");
    const std::string k_tx2 = keys::tx("uav-002", keys::Iface::P2P, "PeerStatus");
    const std::string enc = protobuf_encoding("swarm.v1.LinkEnvelope");
    const auto p1 = bytes("cmd-for-uav1");
    const auto p2 = bytes("peer-from-uav2");

    const auto deadline = std::chrono::steady_clock::now() + 5s;
    while (std::chrono::steady_clock::now() < deadline) {
      dds_a->put(k_rx1, p1, enc);
      dds_a->put(k_tx2, p2, enc);
      {
        std::lock_guard lock(mu);
        if (!uav1_rx.empty() && !all_tx.empty()) break;
      }
      std::this_thread::sleep_for(50ms);
    }
    std::this_thread::sleep_for(100ms);
    {
      std::lock_guard lock(mu);
      check(!uav1_rx.empty() && uav1_rx[0].key == k_rx1 && uav1_rx[0].payload == p1 && uav1_rx[0].encoding == enc,
            "dds SwarmEnvelope delivers rx with key and encoding");
      check(uav2_rx.empty(), "dds Partition isolates uav-001 from uav-002");
      check(!all_tx.empty() && all_tx[0].key == k_tx2 && all_tx[0].payload == p2 && all_tx[0].encoding == enc,
            "dds wildcard swarm/*/tx/** delivers");
    }

    // serve() / get() 명시 예외
    bool serve_threw = false, get_threw = false;
    try {
      (void)dds_a->serve(keys::kSimCtrlScenario, [](std::string_view) { return std::vector<Sample>{}; });
    } catch (const std::logic_error&) {
      serve_threw = true;
    }
    try {
      (void)dds_a->get(keys::kSimCtrlScenario, 100ms);
    } catch (const std::logic_error&) {
      get_threw = true;
    }
    check(serve_threw && get_threw, "dds serve/get throw std::logic_error");

    sub_u1.reset();
    sub_u2.reset();
    sub_tx.reset();
    dds_a.reset();
    dds_b.reset();

    // 2. CalEnvelope (dds_wire_format="cal"): cal/swarm.c2/MA_TaskCommand 및 swarm/uav-001/rx/c2/TaskCommand 왕복
    bus::BusConfig ca = da;
    ca.dds_wire_format = "cal";
    auto cal_a = bus::open_bus(ca);
    auto cal_b = bus::open_bus(ca);

    std::vector<Sample> cal_rx;
    std::vector<Sample> swarm_cal_rx;
    auto sub_cal = cal_b->subscribe("cal/swarm.c2/*", [&](const Sample& s) {
      std::lock_guard lock(mu);
      cal_rx.push_back(s);
    });
    auto sub_swarm_cal = cal_b->subscribe(keys::rx_all("uav-001"), [&](const Sample& s) {
      std::lock_guard lock(mu);
      swarm_cal_rx.push_back(s);
    });

    const std::string cal_key = "cal/swarm.c2/MA_TaskCommand";
    const auto cal_json = bytes(R"({"CommandID":"1"})");
    const auto end2 = std::chrono::steady_clock::now() + 5s;
    while (std::chrono::steady_clock::now() < end2) {
      cal_a->put(cal_key, cal_json, "application/json");
      cal_a->put(k_rx1, p1, enc);
      {
        std::lock_guard lock(mu);
        if (!cal_rx.empty() && !swarm_cal_rx.empty()) break;
      }
      std::this_thread::sleep_for(50ms);
    }
    {
      std::lock_guard lock(mu);
      check(!cal_rx.empty() && cal_rx[0].key == cal_key && cal_rx[0].payload == cal_json &&
                cal_rx[0].encoding == "application/json",
            "dds CalEnvelope delivers cal/swarm.c2/MA_TaskCommand");
      check(!swarm_cal_rx.empty() && swarm_cal_rx[0].key == k_rx1 && swarm_cal_rx[0].payload == p1 &&
                swarm_cal_rx[0].encoding == enc,
            "dds CalEnvelope delivers swarm/uav-001/rx/c2/TaskCommand");
    }
  } else {
    std::puts("swarm_bus_tests: dds not built, dds case skipped");
  }

  if (g_failures == 0) std::puts("swarm_bus_tests: ok");
  return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
}
