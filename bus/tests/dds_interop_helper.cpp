// TC-API-016: C++ <-> Python Cyclone DDS 2-프로세스 교차 검증 도우미 (DEC-142).
// ctest 미등록. usage:
//   swarm_dds_interop_helper <pub|echo> <swarm|cal> <domain> <key_or_sub> <reply_key> <payload> <encoding>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "swarm/bus/open_bus.hpp"

int main(int argc, char** argv) {
  using namespace swarm;
  using namespace std::chrono_literals;

  if (argc < 7) {
    std::fprintf(stderr, "usage: %s <pub|echo> <swarm|cal> <domain> <key_or_sub> <reply_key> <payload> [encoding]\n",
                 argv[0]);
    return 2;
  }
  const std::string mode = argv[1];
  const std::string fmt = argv[2];
  const int domain = std::atoi(argv[3]);
  const std::string key = argv[4];
  const std::string reply_key = argv[5];
  const std::string payload_str = argv[6];
  const std::string encoding = argc > 7 ? argv[7] : "";

  bus::BusConfig cfg;
  cfg.backend = "dds";
  cfg.multicast_scouting = false;
  cfg.dds_domain = domain;
  cfg.dds_peers = {"127.0.0.1"};
  cfg.dds_wire_format = fmt;
  cfg.dds_reliable_all = true;

  auto bus = bus::open_bus(cfg);

  if (mode == "echo") {
    std::atomic<bool> got{false};
    std::mutex mu;
    Sample rx;
    auto sub = bus->subscribe(key, [&](const Sample& s) {
      std::lock_guard lock(mu);
      if (!got.exchange(true)) rx = s;
    });
    std::puts("READY");
    std::fflush(stdout);

    const auto deadline = std::chrono::steady_clock::now() + 10s;
    while (!got.load() && std::chrono::steady_clock::now() < deadline) {
      std::this_thread::sleep_for(20ms);
    }
    if (!got.load()) {
      std::fprintf(stderr, "TIMEOUT waiting for %s\n", key.c_str());
      return 1;
    }
    // 수신한 페이로드에 "cpp-ack:" 접두어를 붙여 reply_key로 응답
    std::string ack = "cpp-ack:" + std::string(rx.payload.begin(), rx.payload.end());
    std::vector<std::uint8_t> out(ack.begin(), ack.end());
    const std::string out_enc = encoding.empty() ? rx.encoding : encoding;
    for (int i = 0; i < 20; ++i) {
      bus->put(reply_key, out, out_enc);
      std::this_thread::sleep_for(50ms);
    }
    std::printf("GOT key=%s enc=%s len=%zu\n", rx.key.c_str(), rx.encoding.c_str(), rx.payload.size());
    std::fflush(stdout);
    return 0;
  }

  if (mode == "pub") {
    std::vector<std::uint8_t> data(payload_str.begin(), payload_str.end());
    for (int i = 0; i < 40; ++i) {
      bus->put(key, data, encoding);
      std::this_thread::sleep_for(50ms);
    }
    return 0;
  }

  std::fprintf(stderr, "unknown mode: %s\n", mode.c_str());
  return 2;
}
