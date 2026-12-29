// IMP-PAY-010: 동적 WEZ(WeaponEngagementZone, MA_WEZ) 계산기 (DEC-119, DEC-019)
#include "swarm/payload/wez.hpp"

#include <algorithm>
#include <array>
#include <cmath>

#include "swarm/dyn/geo.hpp"

namespace swarm::payload {

namespace geo = swarm::dyn::geo;

namespace {

// 방위각 오프보어사이트 감쇄 계수 (cos 기반, 전 구간 양수·대칭·0 rad 최대)
double off_boresight_factor(WeaponType type, double az_rad) {
  const double c = std::cos(az_rad);
  if (type == WeaponType::kGun20mm) {
    // 기관포: 좁은 보어사이트 콘(2~5°) 내에서 cos 감쇄 [0.90, 1.00]
    return 0.90 + 0.10 * c;
  }
  if (type == WeaponType::kFpv) {
    // FPV(전방위 발사): 완만한 cos 감쇄 [0.70, 1.00]
    return 0.85 + 0.15 * c;
  }
  // 공대공·공대지 유도탄: 선회 유도항력에 따른 cos 감쇄 [0.20, 1.00] (45°에서 약 0.883)
  return 0.60 + 0.40 * c;
}

void add_sample(google::protobuf::RepeatedPtrField<v1::WezRangeSample>* out, double az_rad, double range_m) {
  auto* s = out->Add();
  s->set_azimuth_rad(az_rad);
  s->set_range_m(range_m);
}

}  // namespace

v1::WeaponEngagementZone compute_wez(const WezInput& in) {
  v1::WeaponEngagementZone wez;
  auto* h = wez.mutable_header();
  h->set_sim_time_us(in.sim_time_us);
  h->set_frame(in.frame);
  h->set_source(in.entity_id);

  wez.set_wez_id("wez-" + in.entity_id + "-" + in.payload_id);
  wez.set_payload_id(in.payload_id);
  if (in.target) wez.set_target_id(in.target->target_id);

  const WeaponParams& p = in.params;
  const double alt_m = std::isfinite(in.shooter_pos.alt_m) ? std::max(0.0, in.shooter_pos.alt_m) : 0.0;
  const Vec3 nose = unit(frd_to_ned(in.shooter_quat_wxyz, {1.0, 0.0, 0.0}));
  const double v_speed = std::isfinite(norm(in.shooter_vel_ned)) ? norm(in.shooter_vel_ned) : 0.0;
  const double v_fwd = std::isfinite(dot(in.shooter_vel_ned, nose)) ? std::max(0.0, dot(in.shooter_vel_ned, nose)) : 0.0;
  // 기수 정렬 전방 성분을 우선하되 전체 속력도 반영
  const double v_launch_contrib = 0.7 * v_fwd + 0.3 * v_speed;

  // ISA 지수 대기 밀도비 (고도 상승 시 항력 감소·활공 여유 증가)
  const double rho_ratio = std::exp(-std::clamp(alt_m, 0.0, 25000.0) / 8500.0);

  // 탐색기 허용 방위 반각 (rad)
  const double fov_half_deg = p.seeker_fov_deg >= 360.0 ? 180.0 : std::clamp(0.5 * p.seeker_fov_deg, 1.0, 180.0);
  const double fov_half_rad = fov_half_deg * geo::kDegToRad;
  wez.set_fov_half_angle_rad(fov_half_rad);

  const double base_max_range = std::max(100.0, p.max_range_m);
  double r_max_aero_0 = base_max_range;
  double r_min_0 = 50.0;
  double v_ref_weapon = 100.0;
  double nez_ratio = 0.50;
  double pi_ratio = 0.68;
  double opt_ratio = 0.78;

  if (in.weapon_type == WeaponType::kAam) {
    const double alt_factor = 1.0 + 0.45 * (1.0 - rho_ratio);
    const double v_peak = std::max(100.0, p.launch_speed_mps + p.thrust_accel_mps2 * p.burn_time_s * 0.75);
    v_ref_weapon = v_peak;
    const double speed_factor = 1.0 + std::clamp(v_launch_contrib / v_peak, 0.0, 0.6) * 0.65;
    const double max_kin_range =
        p.max_flight_time_s > 0.0 ? (v_peak + v_launch_contrib) * p.max_flight_time_s : base_max_range * 2.0;
    r_max_aero_0 = std::min(base_max_range * alt_factor * speed_factor, max_kin_range);
    const double v_arm = std::max(50.0, v_launch_contrib + p.launch_speed_mps +
                                            0.5 * p.thrust_accel_mps2 * std::min(p.arm_time_s, p.burn_time_s));
    r_min_0 = v_arm * std::max(p.arm_time_s, 0.5) * 2.0;
    nez_ratio = 0.50;
    pi_ratio = 0.68;
    opt_ratio = 0.78;
  } else if (in.weapon_type == WeaponType::kAgm) {
    const double glide_bonus = std::min(0.60, (alt_m / 4000.0) * 0.35 + 0.25 * (1.0 - rho_ratio));
    const double alt_factor = 1.0 + glide_bonus;
    const double v_peak = std::max(80.0, p.launch_speed_mps + p.thrust_accel_mps2 * p.burn_time_s * 0.70);
    v_ref_weapon = v_peak;
    const double speed_factor = 1.0 + std::clamp(v_launch_contrib / v_peak, 0.0, 0.6) * 0.50;
    const double max_kin_range =
        p.max_flight_time_s > 0.0 ? (v_peak + v_launch_contrib) * p.max_flight_time_s : base_max_range * 2.0;
    r_max_aero_0 = std::min(base_max_range * alt_factor * speed_factor, max_kin_range);
    const double v_arm = std::max(30.0, v_launch_contrib + p.launch_speed_mps +
                                            0.5 * p.thrust_accel_mps2 * std::min(p.arm_time_s, p.burn_time_s));
    r_min_0 = v_arm * std::max(p.arm_time_s, 0.5) * 1.5;
    nez_ratio = 0.58;
    pi_ratio = 0.74;
    opt_ratio = 0.82;
  } else if (in.weapon_type == WeaponType::kGun20mm) {
    v_ref_weapon = std::max(200.0, p.launch_speed_mps);
    r_max_aero_0 = base_max_range;
    r_min_0 = p.min_range_m > 0.0 ? p.min_range_m : 152.4;
    nez_ratio = 0.55;
    pi_ratio = 0.72;
    opt_ratio = 0.85;
  } else {  // WeaponType::kFpv
    const double alt_factor = 1.0 + 0.15 * (1.0 - rho_ratio);
    const double v_ref = std::max(10.0, p.max_speed_mps);
    v_ref_weapon = v_ref;
    const double speed_factor = 1.0 + std::clamp(v_launch_contrib / v_ref, 0.0, 1.5) * 0.12;
    const double max_kin_range = p.max_flight_time_s > 0.0 ? v_ref * p.max_flight_time_s : base_max_range * 2.0;
    r_max_aero_0 = std::min(base_max_range * alt_factor * speed_factor, max_kin_range);
    r_min_0 = std::max(v_ref, v_launch_contrib) * std::max(p.arm_time_s, 1.0) * 1.5;
    nez_ratio = 0.42;
    pi_ratio = 0.48;
    opt_ratio = 0.53;
  }

  // 선택적 표적 정보 반영 (정면 접근/이탈 기하 및 고도 우위)
  double tgt_dist = 0.0;
  double tgt_az_rad = 0.0;
  Vec3 tgt_r_vec{};
  if (in.target) {
    tgt_r_vec = ned_between(in.shooter_pos, in.target->pos);
    tgt_dist = norm(tgt_r_vec);
    if (std::isfinite(tgt_dist) && tgt_dist > 1e-3) {
      const Vec3 u_r = unit(tgt_r_vec);
      // 표적이 발사체 쪽으로 접근하면 양(+), 이탈하면 음(-)
      const double v_tgt_closing = -dot(u_r, in.target->vel_ned);
      const double aspect_ratio = std::clamp(v_tgt_closing / std::max(v_ref_weapon, 30.0), -0.35, 0.35);
      const double d_alt = in.shooter_pos.alt_m - in.target->pos.alt_m;
      const double alt_adv = std::clamp(d_alt / 10000.0, -0.15, 0.20);
      r_max_aero_0 *= (1.0 + 0.35 * aspect_ratio) * (1.0 + alt_adv);

      // 기수 기준 수평 방위 오프보어사이트 각도
      const double cos_az = std::clamp(dot(nose, u_r), -1.0, 1.0);
      tgt_az_rad = std::acos(cos_az);
    }
  }

  r_max_aero_0 = std::max(r_max_aero_0, 100.0);
  // IMP-PAY-012 (DEC-119): range_max_guidance 상한을 on_strike_cmd 락온/최대사거리 계약 min(max_range_m, lock_range_m)과 일치시킨다.
  const double lock_cap = p.lock_range_m > 0.0 ? std::min(p.max_range_m, p.lock_range_m) : p.max_range_m;
  const double r_max_guid_0 = std::max(10.0, std::min(r_max_aero_0, lock_cap));
  r_min_0 = (in.weapon_type == WeaponType::kGun20mm)
                ? std::clamp(r_min_0, 10.0, 0.5 * r_max_guid_0)
                : std::clamp(r_min_0, 10.0, std::min(0.20 * r_max_aero_0, 0.5 * r_max_guid_0));

  const double r_nez_0 = std::clamp(nez_ratio * r_max_aero_0, r_min_0, r_max_guid_0);
  const double r_pi_0 = std::clamp(pi_ratio * r_max_aero_0, r_nez_0, r_max_guid_0);
  const double r_opt_0 = std::clamp(opt_ratio * r_max_aero_0, r_pi_0, r_max_guid_0);

  // 방위각 샘플 5점 (-fov, -0.5*fov, 0, +0.5*fov, +fov)
  const std::array<double, 5> az_samples = {-fov_half_rad, -0.5 * fov_half_rad, 0.0, 0.5 * fov_half_rad, fov_half_rad};
  for (double az : az_samples) {
    const double off = off_boresight_factor(in.weapon_type, az);
    const double r_aero = std::max(50.0, r_max_aero_0 * off);
    const double r_guid = std::clamp(r_max_guid_0 * off, 10.0, r_aero);
    const double r_opt = std::clamp(r_opt_0 * off, 10.0, r_guid);
    const double r_pi = std::clamp(r_pi_0 * off, 10.0, r_opt);
    const double r_nez = std::clamp(r_nez_0 * off, 10.0, r_pi);
    const double r_min = std::clamp(r_min_0 * (0.90 + 0.10 * std::cos(az)), 1.0, std::min(r_nez, 0.5 * r_nez));

    add_sample(wez.mutable_range_minimum(), az, r_min);
    add_sample(wez.mutable_range_turn_and_run(), az, r_nez);
    add_sample(wez.mutable_range_prob_intercept(), az, r_pi);
    add_sample(wez.mutable_range_max_guidance(), az, r_guid);
    add_sample(wez.mutable_range_optimal(), az, r_opt);
    add_sample(wez.mutable_range_max_aero(), az, r_aero);
  }

  // TimeToRelease (>= 0): 표적이 있으면 최적 사거리 도달까지 예상 시간, 없으면 0
  double ttr = 0.0;
  if (in.target && std::isfinite(tgt_dist) && tgt_dist > 1e-3) {
    const double az_clamped = std::min(tgt_az_rad, fov_half_rad);
    const double r_opt_at_tgt = r_opt_0 * off_boresight_factor(in.weapon_type, az_clamped);
    if (tgt_dist > r_opt_at_tgt) {
      const Vec3 u_r = unit(tgt_r_vec);
      const double v_close = dot(u_r, in.shooter_vel_ned - in.target->vel_ned);
      const double v_approach = v_close > 1.0 ? v_close : std::max(v_speed, 15.0);
      ttr = (tgt_dist - r_opt_at_tgt) / v_approach;
    }
  }
  wez.set_time_to_release_s(std::isfinite(ttr) ? std::max(0.0, ttr) : 0.0);
  return wez;
}

}  // namespace swarm::payload
