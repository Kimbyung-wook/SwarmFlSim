// TC-API-003: C++ 키·InMemoryBus·생성 코드 링크 확인
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

#include "swarm/api/bus.hpp"
#include "swarm/api/dynamics.hpp"
#include "swarm/api/keys.hpp"
#include "swarm/api/plugin.hpp"
#include "swarm/v1/entity.pb.h"
#include "swarm/v1/link.pb.h"

namespace {
int g_failures = 0;

void check(bool cond, const char* what) {
  if (!cond) {
    std::fprintf(stderr, "FAIL: %s\n", what);
    ++g_failures;
  }
}
}  // namespace

int main() {
  using namespace swarm;

  check(keys::tx("uav-001", keys::Iface::VI, "NavigationReport") == "swarm/uav-001/tx/vi/NavigationReport", "tx key");
  check(keys::link_state("uav-002", "uav-001") == "link/state/uav-001/uav-002", "link_state order");
  check(keys::is_valid_entity_id("gcs-01"), "valid id");
  check(!keys::is_valid_entity_id("UAV-001"), "uppercase id");
  check(!keys::is_valid_entity_id("uav"), "id without dash");
  check(!keys::is_valid_entity_id("uav--1"), "double dash");
  check(keys::keyexpr_matches("swarm/*/tx/**", "swarm/uav-001/tx/vi/FlightCommand"), "tx_all match");
  check(!keys::keyexpr_matches("swarm/*/tx/**", "swarm/uav-001/rx/vi/FlightCommand"), "tx_all no match");
  check(keys::keyexpr_matches("truth/**", "truth"), "** matches zero chunks");

  InMemoryBus bus;
  std::vector<std::string> got;
  {
    auto sub = bus.subscribe(keys::rx_all("uav-002"), [&](const Sample& s) { got.push_back(s.key); });

    v1::LinkEnvelope env;
    env.mutable_header()->set_source("uav-001");
    env.set_msg_type("swarm.v1.PeerStatus");
    std::string bytes = env.SerializeAsString();
    std::span<const std::uint8_t> payload(reinterpret_cast<const std::uint8_t*>(bytes.data()), bytes.size());

    bus.put(keys::rx("uav-002", keys::Iface::P2P, "PeerStatus"), payload, protobuf_encoding("swarm.v1.LinkEnvelope"));
    bus.put(keys::rx("uav-003", keys::Iface::P2P, "PeerStatus"), payload, protobuf_encoding("swarm.v1.LinkEnvelope"));
  }
  bus.put(keys::rx("uav-002", keys::Iface::P2P, "PeerStatus"), {}, "");
  check(got.size() == 1, "bus delivers to matching subscriber only, and not after unsubscribe");

  // TC-API-013: 계약 0.26.0 KinematicSample::acc_ned_mps2 및 KinematicState::acceleration_ned_mps2 (DEC-134)
  dyn::KinematicSample ks;
  check(ks.acc_ned_mps2[0] == 0.0 && ks.acc_ned_mps2[1] == 0.0 && ks.acc_ned_mps2[2] == 0.0,
        "KinematicSample acc_ned_mps2 default zero");
  v1::KinematicState kproto;
  kproto.mutable_acceleration_ned_mps2()->set_x(1.5);
  kproto.mutable_acceleration_ned_mps2()->set_y(-2.25);
  kproto.mutable_acceleration_ned_mps2()->set_z(0.75);
  v1::KinematicState kback;
  check(kback.ParseFromString(kproto.SerializeAsString()), "KinematicState roundtrip parse");
  check(kback.acceleration_ned_mps2().x() == 1.5 && kback.acceleration_ned_mps2().y() == -2.25 &&
            kback.acceleration_ned_mps2().z() == 0.75,
        "KinematicState acceleration_ned_mps2 roundtrip values");

  // TC-API-014: 계약 0.27.0 PayloadSpec.deployed_* 및 EntitySpec.stowed/carrier_* (DEC-138)
  v1::PayloadSpec legacy_pay;
  legacy_pay.set_id("fpv0");
  legacy_pay.set_type("fpv");
  legacy_pay.set_count(2);
  check(!legacy_pay.has_deployed_autonomy(), "legacy PayloadSpec has no deployed_autonomy");
  check(legacy_pay.deployed_dynamics() == v1::DYNAMICS_KIND_UNSPECIFIED, "legacy deployed_dynamics default");

  v1::PayloadSpec deployed_pay;
  deployed_pay.set_id("bay1");
  deployed_pay.set_type("fpv");
  deployed_pay.set_profile("generic");
  deployed_pay.set_count(2);
  deployed_pay.mutable_deployed_autonomy()->set_ma_plugin("waypoint");
  deployed_pay.set_deployed_link_profile("fpv_default");
  deployed_pay.set_deployed_dynamics(v1::DYNAMICS_KIND_DOF3);
  deployed_pay.set_deployed_airframe("skywalker_x8");
  auto* sub = deployed_pay.add_deployed_payloads();
  sub->set_id("cam0");
  sub->set_type("camera");
  sub->set_profile("eo_wide");
  v1::PayloadSpec pay_back;
  check(pay_back.ParseFromString(deployed_pay.SerializeAsString()), "PayloadSpec deployed_* roundtrip parse");
  check(pay_back.has_deployed_autonomy() && pay_back.deployed_autonomy().ma_plugin() == "waypoint",
        "PayloadSpec deployed_autonomy roundtrip");
  check(pay_back.deployed_link_profile() == "fpv_default" &&
            pay_back.deployed_dynamics() == v1::DYNAMICS_KIND_DOF3 &&
            pay_back.deployed_airframe() == "skywalker_x8" && pay_back.deployed_payloads_size() == 1 &&
            pay_back.deployed_payloads(0).id() == "cam0",
        "PayloadSpec deployed_* fields roundtrip");

  v1::EntitySpec stowed_slot;
  stowed_slot.set_id("wpn-uav-001-01");
  stowed_slot.set_kind(v1::ENTITY_KIND_FPV);
  stowed_slot.set_stowed(true);
  stowed_slot.set_carrier_entity("uav-001");
  stowed_slot.set_carrier_payload_id("bay1");
  v1::EntitySpec slot_back;
  check(slot_back.ParseFromString(stowed_slot.SerializeAsString()), "EntitySpec stowed roundtrip parse");
  check(slot_back.stowed() && slot_back.carrier_entity() == "uav-001" && slot_back.carrier_payload_id() == "bay1",
        "EntitySpec stowed/carrier_* roundtrip");

  if (g_failures == 0) std::puts("swarm_api_tests: ok");
  return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
}
