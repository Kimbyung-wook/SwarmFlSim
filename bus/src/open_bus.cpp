// IMP-API-007: open_bus (DEC-026)
// IMP-API-031: 선택적 Cyclone DDS 백엔드 연결 (DEC-142)
#include "swarm/bus/open_bus.hpp"

#include <stdexcept>
#include <string>

#ifdef SWARM_BUS_WITH_ZENOH
#include "swarm/bus/zenoh_bus.hpp"
#endif

#ifdef SWARM_BUS_WITH_DDS
#include "swarm/bus/dds_bus.hpp"
#endif

namespace swarm::bus {

namespace {

std::string available_backends_list() {
  std::string out;
  if (zenoh_available()) out += "zenoh, ";
  if (dds_available()) out += "dds, ";
  out += "memory";
  return out;
}

}  // namespace

bool zenoh_available() {
#ifdef SWARM_BUS_WITH_ZENOH
  return true;
#else
  return false;
#endif
}

bool dds_available() {
#ifdef SWARM_BUS_WITH_DDS
  return true;
#else
  return false;
#endif
}

std::string default_backend() { return zenoh_available() ? "zenoh" : "memory"; }

std::unique_ptr<Bus> open_bus(const BusConfig& config) {
  const std::string backend = config.backend.empty() ? default_backend() : config.backend;
  if (backend == "memory") return std::make_unique<InMemoryBus>();
#ifdef SWARM_BUS_WITH_ZENOH
  if (backend == "zenoh") {
    ZenohOptions o;
    o.config_file = config.zenoh_config_file;
    o.mode = config.zenoh_mode;
    o.connect = config.connect;
    o.listen = config.listen;
    o.multicast_scouting = config.multicast_scouting;
    return std::make_unique<ZenohBus>(o);
  }
#endif
  if (backend == "dds") {
#ifdef SWARM_BUS_WITH_DDS
    DdsOptions o;
    o.domain = config.dds_domain;
    o.config_file = config.dds_config_file;
    o.peers = config.dds_peers;
    o.partition_prefix = config.dds_partition_prefix;
    o.wire_format = config.dds_wire_format;
    o.multicast_scouting = config.multicast_scouting;
    o.reliable_all = config.dds_reliable_all;
    return std::make_unique<DdsBus>(o);
#else
    // DEC-142: 명시적 dds 요청 시 Silent fallback 금지
    throw std::invalid_argument(
        "bus backend 'dds' requested, but this binary was built with SWARM_BUS_WITH_DDS=OFF. "
        "Rebuild with -DSWARM_BUS_WITH_DDS=ON (vcpkg feature 'dds' or apt cyclonedds-dev) "
        "(available: " +
        available_backends_list() + ")");
#endif
  }
  throw std::invalid_argument("unsupported bus backend: " + backend + " (available: " + available_backends_list() +
                              ")");
}

std::unique_ptr<Bus> open_l1_bus(const BusConfig& config) {
  if (config.l1_backend.empty()) return nullptr;
  const std::string base = config.backend.empty() ? default_backend() : config.backend;
  if (config.l1_backend == base) return nullptr;
  BusConfig l1 = config;
  l1.backend = config.l1_backend;
  return open_bus(l1);
}

bool parse_bus_arg(BusConfig& config, std::string_view flag, const std::function<std::string()>& next) {
  if (flag == "--bus") config.backend = next();
  else if (flag == "--l1-bus") config.l1_backend = next();
  else if (flag == "--zenoh-config") config.zenoh_config_file = next();
  else if (flag == "--zenoh-mode") config.zenoh_mode = next();
  else if (flag == "--connect") config.connect.push_back(next());
  else if (flag == "--listen") config.listen.push_back(next());
  else if (flag == "--no-multicast") config.multicast_scouting = false;
  else if (flag == "--dds-domain") config.dds_domain = std::stoi(next());
  else if (flag == "--dds-config") config.dds_config_file = next();
  else if (flag == "--dds-peer") config.dds_peers.push_back(next());
  else if (flag == "--dds-format") config.dds_wire_format = next();
  else if (flag == "--dds-reliable-all") config.dds_reliable_all = true;
  else return false;
  return true;
}

}  // namespace swarm::bus
