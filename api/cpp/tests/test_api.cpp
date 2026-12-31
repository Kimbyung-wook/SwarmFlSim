// TC-API-003: C++ 키·InMemoryBus·생성 코드 링크 확인
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

#include "swarm/api/bus.hpp"
#include "swarm/api/dynamics.hpp"
#include "swarm/api/keys.hpp"
#include "swarm/api/plugin.hpp"
#include "swarm/v1/c2.pb.h"
#include "swarm/v1/entity.pb.h"
#include "swarm/v1/link.pb.h"
#include "swarm/v1/mp.pb.h"
#include "swarm/v1/sim.pb.h"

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

  // TC-API-015: 계약 0.28.0 kSimCtrlAgentState 및 DataPayloadTx/Rx·AgentStateSnapshot 왕복 (DEC-141)
  check(std::string_view(keys::kSimCtrlAgentState) == "sim/ctrl/agent_state", "kSimCtrlAgentState key");

  v1::DataPayloadTx dtx;
  dtx.mutable_header()->set_source("uav-001");
  dtx.set_command_id("cmd-dms-1");
  dtx.set_content_type("application/octet-stream");
  dtx.set_payload("hello-dms");
  dtx.add_destinations("gcs-01");
  dtx.set_summary("status-blob");
  v1::DataPayloadTx dtx_back;
  check(dtx_back.ParseFromString(dtx.SerializeAsString()), "DataPayloadTx roundtrip parse");
  check(dtx_back.command_id() == "cmd-dms-1" && dtx_back.content_type() == "application/octet-stream" &&
            dtx_back.payload() == "hello-dms" && dtx_back.destinations_size() == 1 &&
            dtx_back.destinations(0) == "gcs-01" && dtx_back.summary() == "status-blob",
        "DataPayloadTx roundtrip values");

  v1::DataPayloadRx drx;
  drx.mutable_header()->set_source("gcs-01");
  drx.set_payload_id("pay-dms-1");
  drx.set_originator("gcs-01");
  drx.set_content_type("text/plain");
  drx.set_payload("ack");
  drx.set_summary("rx-blob");
  v1::DataPayloadRx drx_back;
  check(drx_back.ParseFromString(drx.SerializeAsString()), "DataPayloadRx roundtrip parse");
  check(drx_back.payload_id() == "pay-dms-1" && drx_back.originator() == "gcs-01" &&
            drx_back.content_type() == "text/plain" && drx_back.payload() == "ack" &&
            drx_back.summary() == "rx-blob",
        "DataPayloadRx roundtrip values");

  v1::AgentStateSnapshot snap;
  auto* snap_env = snap.add_envelopes();
  snap_env->mutable_header()->set_source("uav-001");
  snap_env->set_msg_type("swarm.v1.TaskStatus");
  v1::AgentStateSnapshot snap_back;
  check(snap_back.ParseFromString(snap.SerializeAsString()), "AgentStateSnapshot roundtrip parse");
  check(snap_back.envelopes_size() == 1 && snap_back.envelopes(0).header().source() == "uav-001" &&
            snap_back.envelopes(0).msg_type() == "swarm.v1.TaskStatus",
        "AgentStateSnapshot roundtrip values");

  // TC-API-019: 계약 0.29.0 PlanModificationRequest / PlanModificationStatus 왕복 (DEC-130)
  v1::PlanModificationRequest pmr;
  pmr.mutable_header()->set_source("uav-001");
  pmr.set_request_id("pmr-1");
  pmr.set_plan_id("plan-1");
  pmr.set_entity_id("uav-001");
  pmr.set_source("AUTO_RETARGET");
  pmr.set_reason("retarget tgt-001");
  auto* added = pmr.add_added_tasks();
  added->set_task_id("t-add-1");
  added->add_assignees("uav-001");
  added->mutable_track()->set_target_id("tgt-001");
  pmr.add_cancelled_task_ids("t-old-1");
  v1::PlanModificationRequest pmr_back;
  check(pmr_back.ParseFromString(pmr.SerializeAsString()), "PlanModificationRequest roundtrip parse");
  check(pmr_back.request_id() == "pmr-1" && pmr_back.plan_id() == "plan-1" &&
            pmr_back.entity_id() == "uav-001" && pmr_back.source() == "AUTO_RETARGET" &&
            pmr_back.reason() == "retarget tgt-001" && pmr_back.added_tasks_size() == 1 &&
            pmr_back.added_tasks(0).task_id() == "t-add-1" && pmr_back.cancelled_task_ids_size() == 1 &&
            pmr_back.cancelled_task_ids(0) == "t-old-1",
        "PlanModificationRequest roundtrip values");

  v1::PlanModificationStatus pms;
  pms.mutable_header()->set_source("uav-001");
  pms.set_request_id("pmr-1");
  pms.set_plan_id("plan-1");
  pms.set_entity_id("uav-001");
  pms.set_state(v1::COMMAND_STATE_COMPLETED);
  pms.set_reason("applied");
  v1::PlanModificationStatus pms_back;
  check(pms_back.ParseFromString(pms.SerializeAsString()), "PlanModificationStatus roundtrip parse");
  check(pms_back.request_id() == "pmr-1" && pms_back.plan_id() == "plan-1" &&
            pms_back.entity_id() == "uav-001" && pms_back.state() == v1::COMMAND_STATE_COMPLETED &&
            pms_back.reason() == "applied",
        "PlanModificationStatus roundtrip values");

  // TC-API-020: 계약 0.30.0 kLinkStatsAggregate 및 LinkStatsAggregate 왕복 (OPN-034)
  check(keys::kLinkStatsAggregate == "link/stats/aggregate", "kLinkStatsAggregate key");
  v1::LinkStatsAggregate agg;
  agg.mutable_header()->set_source("datalink-0");
  agg.mutable_header()->set_sim_time_us(1000000);
  agg.set_window_us(1000000);
  agg.set_total_tx_packets(10);
  agg.set_total_delivered(20);
  agg.set_total_dropped(3);
  (*agg.mutable_total_drop_by_reason())[static_cast<uint32_t>(v1::DROP_REASON_JAMMED)] = 3;
  agg.set_global_latency_p50_ms(5.0f);
  agg.set_global_latency_p95_ms(12.5f);
  auto* ent = agg.add_entities();
  ent->set_entity_id("uav-001");
  ent->set_tx_packets(10);
  ent->set_delivered_outcomes(20);
  ent->set_dropped_outcomes(3);
  auto* hp = agg.add_hot_pairs();
  hp->set_src("uav-001");
  hp->set_dst("uav-002");
  hp->set_dropped(3);
  hp->set_top_drop_reason(v1::DROP_REASON_JAMMED);
  v1::LinkStatsAggregate agg_back;
  check(agg_back.ParseFromString(agg.SerializeAsString()), "LinkStatsAggregate roundtrip parse");
  check(agg_back.window_us() == 1000000 && agg_back.total_delivered() == 20 && agg_back.total_dropped() == 3 &&
            agg_back.entities_size() == 1 && agg_back.entities(0).entity_id() == "uav-001" &&
            agg_back.hot_pairs_size() == 1 && agg_back.hot_pairs(0).top_drop_reason() == v1::DROP_REASON_JAMMED,
        "LinkStatsAggregate roundtrip values");

  // TC-API-021: 계약 0.31.0 DYNAMICS_KIND_EXTERNAL 및 ExternalState 왕복 (DEC-145)
  check(static_cast<int>(v1::DYNAMICS_KIND_EXTERNAL) == 7, "DYNAMICS_KIND_EXTERNAL == 7");
  check(keys::kExternalStateAll == "onboard/*/ExternalState", "kExternalStateAll key");
  check(keys::external_state("uav-001") == "onboard/uav-001/ExternalState", "external_state key");
  v1::ExternalState es;
  es.mutable_header()->set_source("uav-001");
  es.mutable_header()->set_sim_time_us(100000);
  es.mutable_kinematics()->mutable_position()->set_lat_deg(37.5);
  es.mutable_kinematics()->mutable_position()->set_lon_deg(127.0);
  es.mutable_kinematics()->mutable_position()->set_alt_m(150.0);
  es.set_energy_frac(0.82);
  es.set_armed(true);
  v1::ExternalState es_back;
  check(es_back.ParseFromString(es.SerializeAsString()), "ExternalState roundtrip parse");
  check(es_back.header().source() == "uav-001" && es_back.kinematics().position().alt_m() == 150.0 &&
            es_back.energy_frac() == 0.82 && es_back.armed(),
        "ExternalState roundtrip values");

  if (g_failures == 0) std::puts("swarm_api_tests: ok");
  return g_failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
}
