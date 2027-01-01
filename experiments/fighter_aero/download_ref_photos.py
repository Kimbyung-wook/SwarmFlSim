"""Fetch crisp 3/4 isometric Wikimedia Commons photos for F-16C and F/A-18C."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UA = "SwarmFlSim-AeroResearch/1.0 (https://github.com/swarmflsim; public-domain academic modeling)"

TARGETS: dict[str, list[str]] = {
    "fighter_f16": [
        "F-16_June_2008.jpg",
        "F-16_Fighting_Falcon_(33688996236).jpg",
        "USAF_F-16_flying_in_Afghanistan.jpg",
        "General_Dynamic_F-16_USAF.jpg",
    ],
    "fighter_fa18": [
        "FA-18C_Hornet_of_VFA-192_in_flight_in_2009.jpg",
        "FA-18_Hornet_breaking_sound_barrier_(7_July_1999)_-_filtered.jpg",
        "US_Navy_030203-N-6213R-003_An_F-A-18C_Hornet_flies_over_the_Arabian_Gulf.jpg",
        "F-A-18C_Hornet_in_flight.jpg",
    ],
}

SEARCH_FALLBACK: dict[str, str] = {
    "fighter_f16": "F-16C Fighting Falcon in flight",
    "fighter_fa18": "F/A-18C Hornet in flight",
}


def _resolve_commons_image(filename: str) -> str | None:
    q = urllib.parse.urlencode(
        {
            "action": "query",
            "titles": f"File:{filename}",
            "prop": "imageinfo",
            "iiprop": "url",
            "iiurlwidth": "1280",
            "format": "json",
        }
    )
    req = urllib.request.Request(f"https://commons.wikimedia.org/w/api.php?{q}", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    for page in data.get("query", {}).get("pages", {}).values():
        infos = page.get("imageinfo")
        if infos:
            return infos[0].get("thumburl") or infos[0].get("url")
    return None


def _search_commons_files(query: str) -> list[str]:
    q = urllib.parse.urlencode(
        {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srnamespace": "6",
            "srlimit": "8",
            "format": "json",
        }
    )
    req = urllib.request.Request(f"https://commons.wikimedia.org/w/api.php?{q}", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    out = []
    for item in data.get("query", {}).get("search", []):
        title = item.get("title", "")
        if title.startswith("File:") and title.lower().endswith(".jpg"):
            out.append(title[5:].replace(" ", "_"))
    return out


def main() -> None:
    src_path = ROOT / "ref_photo_sources.json"
    sources = json.loads(src_path.read_text(encoding="utf-8")) if src_path.exists() else {}

    for fid, names in TARGETS.items():
        cands = list(names) + _search_commons_files(SEARCH_FALLBACK[fid])
        for fname in cands:
            if "condensation" in fname.lower() or "vapor" in fname.lower() or "sound_barrier" in fname.lower():
                continue
            try:
                url = _resolve_commons_image(fname)
                if not url:
                    continue
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    raw = resp.read()
                if len(raw) < 25_000:
                    continue
                (ROOT / fid / "ref_photo.jpg").write_bytes(raw)
                sources[fid] = {
                    "filename": fname,
                    "commons_page": f"https://commons.wikimedia.org/wiki/File:{fname}",
                    "download_url": url,
                    "bytes": str(len(raw)),
                }
                print(f"[OK] {fid}: {fname} ({len(raw):,} bytes)")
                break
            except Exception as exc:
                print(f"[WARN] {fid} ({fname}): {exc}")

    src_path.write_text(json.dumps(sources, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
