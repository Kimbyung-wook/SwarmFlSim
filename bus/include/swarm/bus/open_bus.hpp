// IMP-API-007: 버스 생성 공통화 (DEC-026, PRP-NET-001)
// IMP-API-031: A-GRA MA L1 선택적 Cyclone DDS 백엔드 확장 (DEC-142)
// 프로세스는 버스 구현을 직접 만들지 않고 open_bus()로 연다. 명령행 옵션도 같은 이름을 쓴다.
#pragma once

#include <functional>
#include <memory>
#include <string>
#include <string_view>
#include <vector>

#include "swarm/api/bus.hpp"

namespace swarm::bus {

struct BusConfig {
  std::string backend;               // "zenoh" | "dds" | "memory". 비우면 default_backend()
  std::string l1_backend;            // A-GRA MA L1 경계 전용 백엔드 ("zenoh" | "dds" | "memory"). 비우면 backend와 동일 세션 공유
  std::string zenoh_config_file;     // json5 설정 파일
  std::string zenoh_mode;            // peer | client | router
  std::vector<std::string> connect;  // 예: tcp/192.168.0.10:7447
  std::vector<std::string> listen;   // 예: tcp/0.0.0.0:7447
  bool multicast_scouting = true;

  // 선택적 Cyclone DDS 백엔드 옵션 (DEC-142, SWARM_BUS_WITH_DDS)
  int dds_domain = 0;                          // 0..232
  std::string dds_config_file;                 // Cyclone DDS XML 설정 파일 경로
  std::vector<std::string> dds_peers;          // 유니캐스트 피어 IP 목록 (기본 127.0.0.1)
  std::string dds_partition_prefix = "swarm";  // L1 파티션 접두어
  std::string dds_wire_format = "swarm";       // "swarm" (SwarmEnvelope) | "cal" (lacal::CalEnvelope)
  bool dds_reliable_all = false;               // lockstep 시 전 채널 RELIABLE 강제
};

// 이 빌드에 Zenoh 백엔드가 들어 있는지
bool zenoh_available();

// 이 빌드에 Cyclone DDS 백엔드가 들어 있는지 (DEC-142)
bool dds_available();

// Zenoh가 있으면 "zenoh", 없으면 "memory" (기존 기본값 유지)
std::string default_backend();

// 지원하지 않는 백엔드(또는 미빌드 dds 명시 요청)면 std::invalid_argument (Silent fallback 금지)
std::unique_ptr<Bus> open_bus(const BusConfig& config = {});

// A-GRA MA L1 경계용 별도 버스 열기 (DEC-142 Phase 2).
// l1_backend가 비어 있거나 기본/내부 백엔드와 같으면 nullptr를 반환한다(기존 세션 공유).
std::unique_ptr<Bus> open_l1_bus(const BusConfig& config);

// 공통 명령행 옵션을 해석한다. flag가 버스 옵션이면 필요한 값을 next()로 읽고 true
bool parse_bus_arg(BusConfig& config, std::string_view flag, const std::function<std::string()>& next);

inline constexpr const char* kBusUsage =
    "  --bus <zenoh|dds|memory>    버스 백엔드 (기본: Zenoh가 있으면 zenoh)\n"
    "  --l1-bus <zenoh|dds|memory> A-GRA MA L1 경계 백엔드 (비우면 --bus와 동일 세션 공유)\n"
    "  --zenoh-config <file>       Zenoh json5 설정 파일\n"
    "  --zenoh-mode <m>         peer | client | router\n"
    "  --connect <endpoint>     접속할 Zenoh 엔드포인트 (반복 가능)\n"
    "  --listen <endpoint>      들을 Zenoh 엔드포인트 (반복 가능)\n"
    "  --no-multicast           멀티캐스트 스카우팅을 끈다\n"
    "  --dds-domain <id>        Cyclone DDS 도메인 ID (0..232, 기본 0)\n"
    "  --dds-config <file>      Cyclone DDS XML 설정 파일\n"
    "  --dds-peer <ip>          Cyclone DDS 유니캐스트 피어 IP (반복 가능)\n"
    "  --dds-format <swarm|cal> DDS 와이어 형식 (기본 swarm)\n"
    "  --dds-reliable-all       DDS 전 채널 RELIABLE 강제 (lockstep용)\n";

}  // namespace swarm::bus
