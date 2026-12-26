// IMP-UI-099, IMP-UI-101: UI·Traffic Monitor 공용 시간·좌표·수치 포맷 유틸 (OPN-032)

/** 시뮬레이션 시각 µs → mm:ss.mmm */
export function fmtSimTime(us: number | bigint): string {
  const t = Number(us) / 1e6;
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  return `${String(m).padStart(2, "0")}:${s.toFixed(3).padStart(6, "0")}`;
}

/** 시뮬레이션 경과 시각 µs → HH:MM:SS.d */
export function fmtElapsed(us: bigint): string {
  const s = Number(us / 1000n) / 1000;
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${sec.toFixed(1).padStart(4, "0")}`;
}

/** DEC-098: epoch_utc_us > 0이면 UTC = epoch_utc_us + sim_time_us를 HH:MM:SSZ로 표기 */
export function fmtUtc(epochUtcUs: bigint, simTimeUs: bigint): string | null {
  if (epochUtcUs <= 0n) return null;
  const totalMs = Number((epochUtcUs + simTimeUs) / 1000n);
  if (!Number.isFinite(totalMs)) return null;
  const d = new Date(totalMs);
  if (Number.isNaN(d.getTime())) return null;
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  const ss = String(d.getUTCSeconds()).padStart(2, "0");
  return `${hh}:${mm}:${ss}Z`;
}

/** 위·경도·고도 요약 문자열 */
export function fmtLatLon(latDeg: number, lonDeg: number, altM?: number): string {
  const base = `${latDeg.toFixed(4)}°, ${lonDeg.toFixed(4)}°`;
  return altM === undefined ? base : `${base} (${Math.round(altM)} m)`;
}

export function fmtRate(v: number): string {
  if (v === 0) return "0";
  if (v < 10) return v.toFixed(1);
  return Math.round(v).toLocaleString("en-US");
}

export function fmtBytes(v: number): string {
  if (v < 1024) return `${Math.round(v)} B`;
  if (v < 1024 * 1024) return `${(v / 1024).toFixed(1)} KiB`;
  return `${(v / 1024 / 1024).toFixed(2)} MiB`;
}

export function fmtMs(us: number): string {
  if (us === 0) return "–";
  const ms = us / 1000;
  return ms < 10 ? ms.toFixed(2) : ms < 100 ? ms.toFixed(1) : Math.round(ms).toString();
}

export function fmtPct(r: number): string {
  if (r === 0) return "0%";
  return r < 0.001 ? "<0.1%" : `${(r * 100).toFixed(1)}%`;
}

/** JSON.stringify가 bigint를 못 다루므로 문자열로 바꾼다 */
export function stringifyJson(v: unknown): string {
  return JSON.stringify(v, (_k, x) => (typeof x === "bigint" ? x.toString() : x), 2);
}
