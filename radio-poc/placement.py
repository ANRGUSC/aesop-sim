# SPDX-License-Identifier: BSD-3-Clause
"""Translate a fixed C3 placement to the radio's profile and coordinate input."""
import math


DEFAULTS = dict(tx_power_dBm=15, freq_ghz=2.412, path_loss_exponent=2.46,
                reference_loss_db=29.53 + 23.8 * math.log10(2.412),
                shadow_fading_sigma=5.04, temporal_sigma_db=2,
                correlation_time_ms=125, update_ms=10, preamble_min_dbm=-98)


def placement_header(scenario, names, stop_us):
    entries = scenario["network"]["nodes"]
    coords = {}
    for entry in entries:
        p = entry["position"]
        coords[entry["id"]] = [float(p["x"]), float(p["y"]), float(p.get("z", 0))]
    if len(coords) != len(entries) or set(coords) != set(names) or len(names) != len(coords):
        raise ValueError("placement node ids must match each experiment node exactly once")
    cfg = scenario.get("config", {})
    rf = dict(DEFAULTS, **cfg.get("rf", {}))
    unknown = rf.keys() - DEFAULTS.keys()
    if unknown:
        raise ValueError(f"unsupported C3 RF options: {sorted(unknown)}")
    if not all(math.isfinite(float(v)) for v in rf.values()) or not all(
            math.isfinite(v) for p in coords.values() for v in p):
        raise ValueError("nonfinite placement or RF setting")
    if (rf["freq_ghz"] != DEFAULTS["freq_ghz"] or rf["path_loss_exponent"] <= 0
            or min(rf["shadow_fading_sigma"], rf["temporal_sigma_db"]) < 0
            or rf["correlation_time_ms"] <= 0 or rf["update_ms"] < 0.001):
        raise ValueError("invalid C3 channel-1 placement parameters")
    seed = cfg.get("seed", 41)
    if type(seed) is not int or not 1 <= seed < 4294944443:
        raise ValueError("invalid ns-3 seed")
    fields = ["tx_power_dBm", "path_loss_exponent", "reference_loss_db",
              "shadow_fading_sigma", "temporal_sigma_db", "correlation_time_ms",
              "update_ms", "preamble_min_dbm"]
    lines = [[seed, len(names), stop_us], [rf[k] for k in fields], *[coords[n] for n in names]]
    return "".join(" ".join(map(str, line)) + "\n" for line in lines)
