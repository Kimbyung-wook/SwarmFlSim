// IMP-DYN-006 (REQ-DYN-001, REQ-DYN-004)
#include "swarm/dyn/factory.hpp"

#include <stdexcept>
#include <utility>

#include "swarm/dyn/dof5_f16.hpp"
#include "swarm/dyn/dof6_fighter.hpp"
#include "swarm/dyn/integrators.hpp"
#include "swarm/dyn/models.hpp"

namespace swarm::dyn {
namespace {

// 파라미터 이름 → 필드 포인터 표로 Params를 덮어쓴다
template <class T>
using FieldTable = std::vector<std::pair<std::string_view, double T::*>>;

template <class T>
T apply(T value, const FieldTable<T>& fields, const Params& params, std::string_view owner) {
  for (const auto& [key, v] : params) {
    bool known = false;
    for (const auto& [name, member] : fields) {
      if (name == key) {
        value.*member = v;
        known = true;
        break;
      }
    }
    if (!known) throw std::invalid_argument(std::string(owner) + ": unknown parameter '" + key + "'");
  }
  return value;
}

const FieldTable<Dof2Model::Params> kDof2Fields = {
    {"tau_speed_s", &Dof2Model::Params::tau_speed_s},
    {"tau_heading_rate_s", &Dof2Model::Params::tau_heading_rate_s},
    {"tau_climb_s", &Dof2Model::Params::tau_climb_s},
    {"min_speed_mps", &Dof2Model::Params::min_speed_mps},
    {"max_speed_mps", &Dof2Model::Params::max_speed_mps},
    {"max_heading_rate_rps", &Dof2Model::Params::max_heading_rate_rps},
    {"max_climb_rate_mps", &Dof2Model::Params::max_climb_rate_mps},
};

const FieldTable<Dof3Model::Params> kDof3Fields = {
    {"tau_speed_s", &Dof3Model::Params::tau_speed_s},
    {"tau_bank_s", &Dof3Model::Params::tau_bank_s},
    {"tau_gamma_s", &Dof3Model::Params::tau_gamma_s},
    {"min_speed_mps", &Dof3Model::Params::min_speed_mps},
    {"max_speed_mps", &Dof3Model::Params::max_speed_mps},
    {"max_bank_rad", &Dof3Model::Params::max_bank_rad},
    {"max_climb_rate_mps", &Dof3Model::Params::max_climb_rate_mps},
    {"max_gamma_rad", &Dof3Model::Params::max_gamma_rad},
};

const FieldTable<Dof5F16Model::Params> kDof5Fields = {
    {"mass_kg", &Dof5F16Model::Params::mass_kg},
    {"wing_area_m2", &Dof5F16Model::Params::wing_area_m2},
    {"omega_n_alpha", &Dof5F16Model::Params::omega_n_alpha},
    {"zeta_alpha", &Dof5F16Model::Params::zeta_alpha},
    {"tau_roll_s", &Dof5F16Model::Params::tau_roll_s},
    {"tau_power_s", &Dof5F16Model::Params::tau_power_s},
    {"max_throttle", &Dof5F16Model::Params::max_throttle},
    {"alpha_min_rad", &Dof5F16Model::Params::alpha_min_rad},
    {"alpha_max_rad", &Dof5F16Model::Params::alpha_max_rad},
    {"nz_min", &Dof5F16Model::Params::nz_min},
    {"nz_max", &Dof5F16Model::Params::nz_max},
    {"roll_rate_max_rps", &Dof5F16Model::Params::roll_rate_max_rps},
    {"min_speed_mps", &Dof5F16Model::Params::min_speed_mps},
    {"max_speed_mps", &Dof5F16Model::Params::max_speed_mps},
};

const FieldTable<Dof6Model::Params> kDof6Fields = {
    {"mass_kg", &Dof6Model::Params::mass_kg},
    {"jx_kgm2", &Dof6Model::Params::jx_kgm2},
    {"jy_kgm2", &Dof6Model::Params::jy_kgm2},
    {"jz_kgm2", &Dof6Model::Params::jz_kgm2},
    {"jxz_kgm2", &Dof6Model::Params::jxz_kgm2},
    {"wing_area_m2", &Dof6Model::Params::wing_area_m2},
    {"wing_span_m", &Dof6Model::Params::wing_span_m},
    {"chord_m", &Dof6Model::Params::chord_m},
    {"min_speed_mps", &Dof6Model::Params::min_speed_mps},
    {"max_speed_mps", &Dof6Model::Params::max_speed_mps},
    {"act_bw_rps", &Dof6Model::Params::act_bw_rps},
    {"engine_tau_s", &Dof6Model::Params::engine_tau_s},
    {"max_deflection_rad", &Dof6Model::Params::max_deflection_rad},
};

const FieldTable<Dof6FighterModel::Params> kDof6FighterFields = {
    {"mass_kg", &Dof6FighterModel::Params::mass_kg},
    {"wing_area_m2", &Dof6FighterModel::Params::wing_area_m2},
    {"nz_max", &Dof6FighterModel::Params::nz_max},
    {"alpha_lim_rad", &Dof6FighterModel::Params::alpha_lim_rad},
    {"roll_rate_max_rps", &Dof6FighterModel::Params::roll_rate_max_rps},
    {"min_speed_mps", &Dof6FighterModel::Params::min_speed_mps},
    {"max_speed_mps", &Dof6FighterModel::Params::max_speed_mps},
};

const FieldTable<Rk4Integrator::Config> kRk4Fields = {
    {"max_step_s", &Rk4Integrator::Config::max_step_s},
    {"event_time_tol_s", &Rk4Integrator::Config::event_time_tol_s},
};

const FieldTable<Rk45Integrator::Config> kRk45Fields = {
    {"rtol", &Rk45Integrator::Config::rtol},
    {"atol", &Rk45Integrator::Config::atol},
    {"min_step_s", &Rk45Integrator::Config::min_step_s},
    {"max_step_s", &Rk45Integrator::Config::max_step_s},
    {"event_time_tol_s", &Rk45Integrator::Config::event_time_tol_s},
};

}  // namespace

std::unique_ptr<DynamicsModel> make_model(std::string_view name, const Params& params) {
  if (name == "dof2") return std::make_unique<Dof2Model>(apply(Dof2Model::Params{}, kDof2Fields, params, name));
  if (name == "dof3") return std::make_unique<Dof3Model>(apply(Dof3Model::Params{}, kDof3Fields, params, name));
  if (name == "dof5") return std::make_unique<Dof5F16Model>(apply(Dof5F16Model::Params{}, kDof5Fields, params, name));
  if (name == "dof6") return std::make_unique<Dof6Model>(apply(Dof6Model::Params{}, kDof6Fields, params, name));
  if (name == "dof6_fighter")
    return std::make_unique<Dof6FighterModel>(apply(Dof6FighterModel::Params::f16_dof6(), kDof6FighterFields, params, name));
  return nullptr;
}

std::unique_ptr<DynamicsModel> make_model(swarm::v1::DynamicsKind kind, const Params& params) {
  const auto name = model_name(kind);
  return name.empty() ? nullptr : make_model(name, params);
}

std::unique_ptr<DynamicsModel> make_dof5_model(std::string_view airframe, const Params& params) {
  auto base = Dof5F16Model::Params::from_airframe(airframe);
  return std::make_unique<Dof5F16Model>(apply(base, kDof5Fields, params, "dof5"));
}

std::unique_ptr<DynamicsModel> make_dof6_fighter_model(std::string_view airframe, const Params& params) {
  auto base = Dof6FighterModel::Params::from_airframe(airframe);
  return std::make_unique<Dof6FighterModel>(apply(base, kDof6FighterFields, params, "dof6_fighter"));
}

std::unique_ptr<Integrator> make_integrator(std::string_view name, const Params& params) {
  if (name == "rk4") return std::make_unique<Rk4Integrator>(apply(Rk4Integrator::Config{}, kRk4Fields, params, name));
  if (name == "rk45") {
    Params rest = params;
    Rk45Integrator::Config cfg;
    if (auto it = rest.find("max_substeps"); it != rest.end()) {
      cfg.max_substeps = static_cast<int>(it->second);
      rest.erase(it);
    }
    return std::make_unique<Rk45Integrator>(apply(cfg, kRk45Fields, rest, name));
  }
  return nullptr;
}

std::string_view model_name(swarm::v1::DynamicsKind kind) {
  switch (kind) {
    case swarm::v1::DYNAMICS_KIND_DOF2: return "dof2";
    case swarm::v1::DYNAMICS_KIND_DOF3: return "dof3";
    case swarm::v1::DYNAMICS_KIND_DOF5: return "dof5";
    case swarm::v1::DYNAMICS_KIND_DOF6: return "dof6";
    case swarm::v1::DYNAMICS_KIND_DOF6_FIGHTER: return "dof6_fighter";
    default: return {};
  }
}

std::vector<std::string> model_names() { return {"dof2", "dof3", "dof5", "dof6", "dof6_fighter"}; }
std::vector<std::string> reserved_model_names() { return {}; }
std::vector<std::string> integrator_names() { return {"rk4", "rk45"}; }

}  // namespace swarm::dyn
