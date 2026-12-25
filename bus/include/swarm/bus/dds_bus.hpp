// IMP-API-031: swarm::Bus의 선택적 Eclipse Cyclone DDS 백엔드 (DEC-142)
// A-GRA MA L1 경계 전송용. SWARM_BUS_WITH_DDS=ON 빌드에서만 컴파일된다.
#pragma once

#include <memory>
#include <string>
#include <vector>

#include "swarm/api/bus.hpp"

namespace swarm::bus {

struct DdsOptions {
  int domain = 0;
  std::string config_file;
  std::vector<std::string> peers;
  std::string partition_prefix = "swarm";
  std::string wire_format = "swarm";  // "swarm" | "cal"
  bool multicast_scouting = true;
  bool reliable_all = false;
};

class DdsBus final : public Bus {
 public:
  explicit DdsBus(const DdsOptions& options = {});
  ~DdsBus() override;

  DdsBus(const DdsBus&) = delete;
  DdsBus& operator=(const DdsBus&) = delete;

  void put(std::string_view key, std::span<const std::uint8_t> payload, std::string_view encoding) override;
  std::unique_ptr<Subscription> subscribe(std::string_view keyexpr, SampleCallback cb) override;
  std::unique_ptr<Subscription> serve(std::string_view keyexpr, QueryHandler handler) override;
  std::vector<Sample> get(std::string_view keyexpr, std::chrono::milliseconds timeout) override;

 private:
  struct Impl;
  std::shared_ptr<Impl> impl_;
};

}  // namespace swarm::bus
