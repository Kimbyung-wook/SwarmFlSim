// IMP-LNK-011: 실행 파일 swarm_datalink (PRP-LNK-002, DEC-026)
// IMP-LNK-029: --terrain-dem DEM 지형 적재 및 --terrain-flat 동시 지정 시 DEM 우선 경고 (DEC-053, DEC-061)
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <memory>
#include <sstream>
#include <string>
#include <thread>

#include <google/protobuf/util/json_util.h>

#include "swarm/bus/open_bus.hpp"
#include "swarm/dyn/terrain.hpp"
#include "swarm/lnk/emulator.hpp"

namespace {

constexpr const char* kUsage = R"(usage: swarm_datalink [options]
  --scenario <file>        시나리오 파일(.pb 또는 proto JSON). 없으면 sim/ctrl/cmd의 LoadScenario를 기다린다.
                           엔티티는 truth/state로도 등록된다
  --participant <id>       lockstep 참여자 ID. sim/clock/done/<id>에 FrameDone을 보낸다 (기본 datalink-0)
  --no-frame-done          FrameDone을 보내지 않는다
  --seed <n>               난수 시드 (LoadScenario.run.seed, Start.seed가 0이 아니면 그 값을 쓴다)
  --terrain-flat <m>       평지 지형 고도 (기본 0). 가시선 판정에 쓴다
  --terrain-dem <json>     DEM 지형 머리글(scripts/fetch_dem.py가 만든 data/dem/korea_glo90.json, DEC-053).
                           --terrain-flat 대신 가시선 판정에 쓴다. 격자 밖은 0 m
  --no-los                 가시선 판정을 끈다
  --state-period <s>       link/state 발행 주기, 시뮬레이션 초 (기본 1, 0이면 끔)
  --heartbeat-hz <hz>      GCS Heartbeat 주기, 시뮬레이션 시각 기준 (기본 1, 0이면 끔)
  --outcome-mode <m>       Raw link/outcome 발행: both(기본, Raw+집계)|aggregate(집계만, watch한 엔티티만 Raw)|auto(<=50기 both, 초과 aggregate)
  --aggregate-period <s>   link/stats/aggregate 창 길이, 시뮬레이션 초 (기본 1, 0이면 집계 끔)
  --multihop-max-hops <n>  P2P 멀티홉 중계 최대 홉 수 (기본 1 = 단홉, IMP-LNK-036)
  --quiet                  로그를 끈다
)";

swarm::lnk::Datalink* g_link = nullptr;

void on_signal(int) {
  if (g_link) g_link->request_shutdown();
}

swarm::v1::Scenario read_scenario(const std::string& path) {
  std::ifstream in(path, std::ios::binary);
  if (!in) throw std::invalid_argument("cannot open " + path);
  std::ostringstream ss;
  ss << in.rdbuf();
  const std::string text = ss.str();
  swarm::v1::Scenario sc;
  if (path.size() >= 3 && path.compare(path.size() - 3, 3, ".pb") == 0) {
    if (!sc.ParseFromString(text)) throw std::invalid_argument("scenario pb: parse failed: " + path);
    return sc;
  }
  google::protobuf::util::JsonParseOptions opt;
  opt.ignore_unknown_fields = true;
  if (auto st = google::protobuf::util::JsonStringToMessage(text, &sc, opt); !st.ok())
    throw std::invalid_argument("scenario proto json: " + std::string(st.message()));
  return sc;
}

}  // namespace

int main(int argc, char** argv) {
  using namespace swarm;
  std::string scenario_file;
  std::string dem_file;
  double terrain_flat_m = 0.0;
  bool flat_given = false;
  bool los = true, quiet = false;
  lnk::DatalinkConfig cfg;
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
    else if (a == "--participant") cfg.participant_id = next();
    else if (a == "--no-frame-done") cfg.participant_id.clear();
    else if (a == "--seed") cfg.seed = std::stoull(next());
    else if (a == "--terrain-flat") {
      terrain_flat_m = std::stod(next());
      flat_given = true;
    }
    else if (a == "--terrain-dem") dem_file = next();
    else if (a == "--no-los") los = false;
    else if (a == "--state-period") cfg.state_period_s = std::stod(next());
    else if (a == "--heartbeat-hz") cfg.heartbeat_hz = std::stod(next());
    else if (a == "--outcome-mode") {
      const std::string m = next();
      if (m == "both") cfg.outcome_mode = lnk::OutcomeMode::kBoth;
      else if (m == "aggregate") cfg.outcome_mode = lnk::OutcomeMode::kAggregate;
      else if (m == "auto") cfg.outcome_mode = lnk::OutcomeMode::kAuto;
      else {
        std::cerr << "invalid --outcome-mode: " << m << "\n";
        return 2;
      }
    } else if (a == "--aggregate-period") cfg.aggregate_period_s = std::stod(next());
    else if (a == "--multihop-max-hops") {
      const long long n = std::stoll(next());
      if (n < 1) {
        std::cerr << "invalid --multihop-max-hops: must be >= 1\n";
        return 2;
      }
      cfg.multihop_max_hops = static_cast<std::size_t>(n);
    }
    else if (a == "--quiet") quiet = true;
    else if (bus::parse_bus_arg(bus_cfg, a, next)) continue;
    else {
      std::cerr << kUsage << bus::kBusUsage;
      return a == "--help" || a == "-h" ? 0 : 2;
    }
  }
  if (!quiet) cfg.log = [](const std::string& m) { std::fprintf(stderr, "[swarm_datalink] %s\n", m.c_str()); };

  try {
    v1::Scenario initial_scenario;
    const bool has_scenario = !scenario_file.empty();
    if (has_scenario) {
      initial_scenario = read_scenario(scenario_file);
      if (initial_scenario.run().mode() == v1::RUN_MODE_LOCKSTEP) bus_cfg.dds_reliable_all = true;
    }
    const std::string bus_kind = bus_cfg.backend.empty() ? bus::default_backend() : bus_cfg.backend;
    std::unique_ptr<Bus> bus = bus::open_bus(bus_cfg);
    std::unique_ptr<Bus> l1_bus = bus::open_l1_bus(bus_cfg);
    const std::string l1_kind = l1_bus ? bus_cfg.l1_backend : bus_kind;
    // IMP-LNK-029: --terrain-dem이면 RawDemLoader + GridTerrain을 쓰고, --terrain-flat과 동시 지정 시 DEM 우선 + 경고 (DEC-053, DEC-061)
    std::unique_ptr<dyn::Terrain> terrain;
    std::string terrain_desc = "off";
    if (los) {
      if (!dem_file.empty()) {
        if (flat_given)
          std::fprintf(stderr,
                       "[swarm_datalink] warning: both --terrain-flat and --terrain-dem given; using DEM, flat value "
                       "%g m ignored (DEC-061)\n",
                       terrain_flat_m);
        std::unique_ptr<dyn::GridTerrain> dem = dyn::RawDemLoader{}.load(dem_file);
        const auto& g = dem->spec();
        char buf[200];
        std::snprintf(buf, sizeof buf, "dem %zux%zu lat %.4f..%.4f lon %.4f..%.4f", g.rows, g.cols, g.lat0_deg,
                      g.lat0_deg + static_cast<double>(g.rows - 1) * g.dlat_deg, g.lon0_deg,
                      g.lon0_deg + static_cast<double>(g.cols - 1) * g.dlon_deg);
        terrain_desc = buf;
        terrain = std::move(dem);
      } else {
        terrain_desc = "flat " + std::to_string(terrain_flat_m) + " m";
        terrain = std::make_unique<dyn::FlatTerrain>(terrain_flat_m);
      }
    }
    lnk::Datalink link(*bus, terrain.get(), cfg, l1_bus.get());
    if (has_scenario) link.load(initial_scenario);

    g_link = &link;
    std::signal(SIGINT, on_signal);
    std::signal(SIGTERM, on_signal);
#ifdef SIGBREAK
    // Windows: 별도 프로세스 그룹으로 띄운 경우 Ctrl+Break로 멈춘다 (IMP-LNK-011)
    std::signal(SIGBREAK, on_signal);
#endif
    std::fprintf(stderr, "[swarm_datalink] bus=%s, l1_bus=%s, participant=%s, terrain=%s, waiting for sim/clock/tick\n",
                 bus_kind.c_str(), l1_kind.c_str(), cfg.participant_id.empty() ? "(none)" : cfg.participant_id.c_str(),
                 terrain_desc.c_str());
    link.wait_shutdown();
    g_link = nullptr;
    std::fprintf(stderr, "[swarm_datalink] stopped at sim_time %.3f s\n", link.sim_time_us() * 1e-6);
    std::this_thread::sleep_for(std::chrono::milliseconds(100));
  } catch (const std::exception& e) {
    std::cerr << "swarm_datalink: " << e.what() << "\n";
    return 1;
  }
  return 0;
}
