// IMP-CORE-006: 실행 파일 swarm_core
// IMP-CORE-012: WP2 동역학(--integrator), 평지 지형(--terrain-flat)
// IMP-CORE-014: Windows Ctrl+Break(SIGBREAK) 정상 종료
// IMP-CORE-023: --terrain-dem DEM 지형 적재 (DEC-053, DEC-004)
// IMP-CORE-027: --terrain-flat과 --terrain-dem을 함께 주면 순서와 무관하게 DEM을 쓰고 경고한다 (DEC-061)
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <memory>
#include <sstream>
#include <string>
#include <thread>

#include "swarm/bus/open_bus.hpp"
#include "swarm/core/sim_core.hpp"
#include "swarm/core/wp2_dynamics.hpp"
#include "swarm/dyn/terrain.hpp"

namespace {

constexpr const char* kUsage = R"(usage: swarm_core [options]
  --scenario <file>        시나리오 파일(.pb 또는 proto JSON, swarm-scenario export로 만든다).
                           없으면 내장 시나리오(고정익 --uavs 대 + GCS 1)
  --uavs <n>               내장 시나리오 기체 수 (기본 20)
  --autostart              불러온 뒤 바로 시작한다. 없으면 sim/ctrl/cmd의 Start를 기다린다
  --mode <m>               realtime | lockstep | freerun (--autostart 시)
  --rate <r>               목표 배속. 0이면 최대 속도 (lockstep/freerun)
  --hz <n>                 프레임 주파수 50..100
  --seed <n>               난수 시드
  --participant <id>       lockstep 장벽 참여자 (반복 가능)
  --frames <n>             n 프레임 진행 후 종료
  --integrator <name>      rk4 | rk45 (기본 rk45)
  --terrain-flat <m>       평지 지형 고도 (기본 0). 지면 아래로 내려가면 kill(cause=ground)
  --terrain-dem <json>     DEM 지형 머리글(scripts/fetch_dem.py가 만든 data/dem/korea_glo90.json, DEC-053).
                           --terrain-flat 대신 쓴다. 격자 밖은 0 m
  --fuel-burn-rate <per_s> 연료/배터리 실소모율 [1/s] (기본 0 = 1.0 고정, IMP-CORE-039)
  --nav-noise-pos-m <m>    NavigationReport 위치 가우시안 잡음 σ [m] (기본 0 = 무잡음, IMP-CORE-040)
  --nav-noise-vel-mps <v>  NavigationReport 속도 가우시안 잡음 σ [m/s] (기본 0 = 무잡음, IMP-CORE-040)
)";

swarm::core::SimCore* g_core = nullptr;

void on_signal(int) {
  if (!g_core) return;
  swarm::v1::SimCommand cmd;
  cmd.set_issuer("signal");
  cmd.mutable_shutdown();
  g_core->submit(cmd);
}

}  // namespace

int main(int argc, char** argv) {
  using namespace swarm;
  std::string scenario_file, mode, rate, hz, seed;
  int uavs = 20;
  bool autostart = false;
  core::CoreConfig cfg;
  core::Wp2DynamicsOptions dyn_opt;
  std::string dem_file;
  bool flat_given = false;
  bus::BusConfig bus_cfg;

  for (int i = 1; i < argc; ++i) {
    const std::string a = argv[i];
    auto next = [&]() -> std::string {
      if (i + 1 >= argc) {
        std::cerr << "missing value for " << a << "\n";
        std::exit(2);
      }
      return argv[++i];
    };
    if (a == "--scenario") scenario_file = next();
    else if (a == "--uavs") uavs = std::stoi(next());
    else if (a == "--autostart") autostart = true;
    else if (a == "--mode") mode = next();
    else if (a == "--rate") rate = next();
    else if (a == "--hz") hz = next();
    else if (a == "--seed") seed = next();
    else if (a == "--participant") cfg.participants.push_back(next());
    else if (a == "--frames") cfg.stop_after_frames = std::stoull(next());
    else if (a == "--integrator") dyn_opt.integrator = next();
    else if (a == "--terrain-flat") {
      dyn_opt.terrain_flat_m = std::stod(next());
      flat_given = true;
    }
    else if (a == "--terrain-dem") dem_file = next();
    else if (a == "--fuel-burn-rate") cfg.fuel_burn_rate_per_s = std::stod(next());
    else if (a == "--nav-noise-pos-m") cfg.nav_noise_pos_m = std::stod(next());
    else if (a == "--nav-noise-vel-mps") cfg.nav_noise_vel_mps = std::stod(next());
    else if (bus::parse_bus_arg(bus_cfg, a, next)) continue;
    else {
      std::cerr << kUsage << bus::kBusUsage;
      return a == "--help" || a == "-h" ? 0 : 2;
    }
  }

  try {
    // DEM은 동역학 지면 이벤트와 탑재체 가시선이 함께 쓴다 (IMP-CORE-023)
    std::string terrain_desc = "flat " + std::to_string(dyn_opt.terrain_flat_m) + " m";
    if (!dem_file.empty()) {
      if (flat_given)
        std::fprintf(stderr,
                     "[swarm_core] warning: both --terrain-flat and --terrain-dem given; using DEM, flat value %g m "
                     "ignored (DEC-061)\n",
                     dyn_opt.terrain_flat_m);
      std::shared_ptr<const dyn::GridTerrain> dem = dyn::RawDemLoader{}.load(dem_file);
      const auto& g = dem->spec();
      char buf[200];
      std::snprintf(buf, sizeof buf, "dem %zux%zu lat %.4f..%.4f lon %.4f..%.4f", g.rows, g.cols, g.lat0_deg,
                    g.lat0_deg + static_cast<double>(g.rows - 1) * g.dlat_deg, g.lon0_deg,
                    g.lon0_deg + static_cast<double>(g.cols - 1) * g.dlon_deg);
      terrain_desc = buf;
      dyn_opt.terrain = std::move(dem);
    }
    core::DynamicsProvider provider = core::wp2_provider(dyn_opt);

    const std::string bus_kind = bus_cfg.backend.empty() ? bus::default_backend() : bus_cfg.backend;
    std::unique_ptr<Bus> bus = bus::open_bus(bus_cfg);

    core::Scenario sc = scenario_file.empty() ? core::builtin_scenario(uavs)
                                              : core::read_scenario_file(scenario_file);
    // --mode/--rate/--hz/--seed 재정의는 적재할 시나리오와 재발행하는 Scenario.run에 반영한다 (DEC-037)
    core::apply_run_override(sc, {mode, rate, hz, seed});
    core::SimCore sim(*bus, std::move(provider), cfg);
    // 검증에 실패하면 종료하지 않고 sim/ctrl/cmd의 LoadScenario를 기다린다 (IMP-CORE-017, DEC-038)
    if (!sim.load(sc)) std::fprintf(stderr, "[swarm_core] scenario rejected, waiting for LoadScenario\n");

    g_core = &sim;
    std::signal(SIGINT, on_signal);
    std::signal(SIGTERM, on_signal);
#ifdef SIGBREAK
    // Windows: 별도 프로세스 그룹으로 띄운 경우 Ctrl+Break로 멈춘다 (IMP-CORE-014)
    std::signal(SIGBREAK, on_signal);
#endif

    if (autostart) {
      v1::SimCommand cmd;
      cmd.set_issuer("cli");
      auto* s = cmd.mutable_start();
      s->set_mode(sc.mode);
      s->set_rate(sc.rate);
      s->set_frame_hz(sc.frame_hz);
      s->set_seed(sc.seed);
      sim.submit(cmd);
    }

    std::fprintf(stderr, "[swarm_core] bus=%s, integrator=%s, terrain=%s, waiting for %s\n",
                 bus_kind.c_str(), dyn_opt.integrator.c_str(), terrain_desc.c_str(),
                 autostart ? "frames" : "sim/ctrl/cmd");
    sim.run();
    std::fprintf(stderr, "[swarm_core] stopped at frame %llu, sim_time %.3f s, overruns %llu\n",
                 static_cast<unsigned long long>(sim.frame()), sim.sim_time_us() * 1e-6,
                 static_cast<unsigned long long>(sim.frame_overruns()));
    g_core = nullptr;
    // 마지막 상태 보고가 네트워크로 나갈 시간을 준다
    std::this_thread::sleep_for(std::chrono::milliseconds(100));
  } catch (const std::exception& e) {
    std::cerr << "swarm_core: " << e.what() << "\n";
    return 1;
  }
  return 0;
}
