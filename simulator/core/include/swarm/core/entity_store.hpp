// IMP-CORE-003: 엔티티 저장소 (SoA). 상태·입력 벡터는 연속 버퍼에 둔다 (DEC-006, REQ-PRF-001)
// IMP-CORE-013: 동역학 매개변수 (DEC-035). 기본값 → airframe 표 → EntitySpec.dynamics_params → SetParams
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <unordered_map>
#include <vector>

#include "swarm/core/dynamics_provider.hpp"
#include "swarm/v1/entity.pb.h"
#include "swarm/v1/sim.pb.h"

namespace swarm::core {

class EntityStore {
 public:
  // 사양 목록으로 저장소를 만든다. ID 형식 오류·중복·지원하지 않는 동역학이면 예외
  void build(const std::vector<v1::EntitySpec>& specs, const DynamicsProvider& provider);
  // 초기 상태로 되돌린다
  void reset();

  std::size_t size() const { return id_.size(); }
  std::optional<std::size_t> find(const std::string& id) const;

  const std::string& id(std::size_t i) const { return id_[i]; }
  v1::EntityKind kind(std::size_t i) const { return kind_[i]; }
  v1::Side side(std::size_t i) const { return side_[i]; }
  bool alive(std::size_t i) const { return alive_[i] != 0; }
  void set_alive(std::size_t i, bool a) { alive_[i] = a ? 1 : 0; }
  // IMP-CORE-036 (DEC-138): 모기 탑재 예약 슬롯 여부(미발사) 및 발사 시점 활성화
  bool stowed(std::size_t i) const { return stowed_[i] != 0; }
  void deploy(std::size_t i, const dyn::KinematicSample& sample);
  double energy(std::size_t i) const { return energy_[i]; }
  void set_energy(std::size_t i, double e) { energy_[i] = e < 0.0 ? 0.0 : (e > 1.0 ? 1.0 : e); }
  bool is_external(std::size_t i) const { return external_[i] != 0; }
  void set_external_kinematics(std::size_t i, const v1::KinematicState& ks, double energy_frac);
  bool has_onboard(std::size_t i) const { return onboard_[i] != 0; }
  // 모델이 없으면(STATIC 등) nullptr. 위치는 초기 상태에 고정된다
  const dyn::DynamicsModel* model(std::size_t i) const { return model_[i].get(); }

  std::span<double> x(std::size_t i) { return {x_.data() + x_off_[i], x_len_[i]}; }
  std::span<const double> x(std::size_t i) const { return {x_.data() + x_off_[i], x_len_[i]}; }
  std::span<double> u(std::size_t i) { return {u_.data() + u_off_[i], u_len_[i]}; }
  std::span<const double> u(std::size_t i) const { return {u_.data() + u_off_[i], u_len_[i]}; }

  // 동역학 매개변수 (DEC-035). 모델이 선언한 매개변수가 없으면 has_params가 false
  bool has_params(std::size_t i) const { return model_[i] && !model_[i]->param_descs().empty(); }
  // values의 이름을 모델에 적용하고 거부한 항목을 돌려준다(이름순). runtime_only면 runtime=false 항목은 not_runtime으로 거부한다.
  // 거부 목록은 rejected(i)가 되고, 적용한 항목은 바로 모델에 반영된다
  const std::vector<v1::ParamRejection>& apply_params(std::size_t i, const google::protobuf::Struct& values,
                                                      bool runtime_only);
  const std::vector<v1::ParamRejection>& rejected(std::size_t i) const { return rejected_[i]; }
  // 선언(specs), 적용 중인 값 전체(values), 직전 거부(rejected)를 채운다. sim_time_us는 호출자가 채운다
  void fill_params(std::size_t i, v1::EntityParams& out) const;

  // 현재 상태를 KinematicState(proto)로 꺼낸다
  void set_acc_ned(std::size_t i, const std::array<double, 3>& acc);
  void kinematics(std::size_t i, v1::KinematicState& out) const;
  void fill_state(std::size_t i, v1::EntityState& out) const;

 private:
  std::vector<std::string> id_;
  std::vector<v1::EntityKind> kind_;
  std::vector<v1::Side> side_;
  std::vector<std::uint8_t> alive_;
  std::vector<std::uint8_t> stowed_, stowed0_;  // IMP-CORE-036 (DEC-138): 미발사 예약 슬롯 플래그
  std::vector<std::uint8_t> external_;          // IMP-CORE-041 (DEC-145): 외부 물리(PX4/ArduPilot SITL) 플래그
  std::vector<std::uint8_t> onboard_;  // 기체 런타임이 붙는 엔티티: NavigationReport 발행 대상
  std::vector<double> energy_;
  std::vector<std::unique_ptr<dyn::DynamicsModel>> model_;
  dyn::Environment env_{};  // to_kinematic의 바람·중력 (DEC-023)
  std::function<void(const dyn::DynamicsModel&, std::span<const double>, std::span<double>)> init_input_;
  std::vector<v1::KinematicState> fixed_, fixed0_;  // 모델이 없는 엔티티(STATIC/EXTERNAL)의 상태 및 초기 상태
  std::vector<std::size_t> x_off_, x_len_, u_off_, u_len_;
  std::vector<double> x_, u_, x0_, u0_;
  // IMP-CORE-034 (DEC-134): 마지막 스텝에서 계산한 관성 가속도 NED [m/s²] (초기/리셋 시 미설정 → to_kinematic 사용)
  std::vector<std::array<double, 3>> acc_ned_;
  std::vector<std::uint8_t> has_acc_ned_;
  std::vector<std::vector<double>> param0_;            // 적재 시점(시나리오 적용 후) 매개변수 값. Reset이 되돌린다
  std::vector<std::vector<v1::ParamRejection>> rejected_, rejected0_;
  std::unordered_map<std::string, std::size_t> index_;
};

}  // namespace swarm::core
