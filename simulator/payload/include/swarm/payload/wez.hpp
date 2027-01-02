// IMP-PAY-010: 동적 WEZ(WeaponEngagementZone, MA_WEZ) 계산기 (DEC-119, DEC-019)
// 발사 기체의 운동 상태(고도·속력·자세/기수), 무장 프로파일, 선택적 표적 정보로부터
// 공개 6.0a XSD MA_WEZ 필수 6종 사거리(Rmin, Rnez, Rpi, Rmax_guid, Ropt, Rmax_aero)를
// 방위각 샘플(-fov..+fov, 오프보어사이트 cos 감쇄)로 물리적 단조 산출한다.
#pragma once

#include <cstdint>
#include <optional>
#include <string>

#include "swarm/payload/geometry.hpp"
#include "swarm/payload/weapon.hpp"
#include "swarm/v1/ms.pb.h"

namespace swarm::payload {

struct WezTargetInput {
  std::string target_id;
  Geo pos;
  Vec3 vel_ned;
};

struct WezInput {
  std::string entity_id;
  std::string payload_id;
  WeaponType weapon_type = WeaponType::kAam;
  WeaponParams params;
  Geo shooter_pos;
  Vec3 shooter_vel_ned;
  double shooter_quat_wxyz[4] = {1.0, 0.0, 0.0, 0.0};
  std::optional<WezTargetInput> target;
  std::uint64_t sim_time_us = 0;
  std::uint64_t frame = 0;
};

// 발사 기체·무장 스테이션·표적(선택)에 대한 동적 WEZ 계산 (벽시계·난수 없음, 결정적)
v1::WeaponEngagementZone compute_wez(const WezInput& in);

}  // namespace swarm::payload
