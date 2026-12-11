# SPDX-License-Identifier: BSD-3-Clause
"""Translate a fixed C3 placement to the radio's profile and coordinate input."""
import math


# ITU-R P.1238-12 (08/2023), Annex 1, Sec. 3.1, Eq. (1) and Table 2, Office NLoS.
# Alpha=2.46, beta=29.53, gamma=2.38 and sigma=5.04 dB; fit range 4-30 m.
# https://www.itu.int/dms_pubrec/itu-r/rec/p/R-REC-P.1238-12-202308-S%21%21PDF-E.pdf#page=8
# The 2.412 GHz carrier is the scenario's choice of Wi-Fi channel 1.
#
# ESP32-C3-WROOM-02/02U datasheet v1.7, Sec. 7.1, Tables 7-2 and 7-4 (1 Mbps).
# https://documentation.espressif.com/esp32-c3-wroom-02_datasheet_en.pdf
# The module's typical -98 dBm sensitivity motivates the provisional preamble gate.
# The 15 dBm transmit power is an AESOP setting. Its empirical motivation is
# NZN Electronics, ESP32-C3 SuperMini Datasheet, Rev. 10, p. 3 (two-board broadcast test).
# https://www.nznelectronics.co.nz/apps/nzn/doc/esp32-c3-supermini-usb-c/28392179269728#page=3
#
# Erceg et al., TGn Channel Models, IEEE 802.11-03/940r4 (May 2004), p. 18,
# motivates the time scale only. The 2 dB stationary SD, 125 ms e-folding time,
# and 10 ms grid are AESOP assumptions for a Gaussian dB process.
# https://www.forenzawireless.com/reports/forenza_tgn_2004.pdf#page=18
# RF-PROFILE.md records measurement context and the calibration scope.
DEFAULTS = dict(tx_power_dBm=15, freq_ghz=2.412, path_loss_exponent=2.46,
                reference_loss_db=29.53 + 23.8 * math.log10(2.412),
                shadow_fading_sigma=5.04, temporal_sigma_db=2,
                correlation_time_ms=125, update_ms=10, preamble_min_dbm=-98)


def placement_header(scenario, names, stop_us):
    # The node/position and config/RF structure follows NCSim at 45c0145.
    # https://github.com/ANRGUSC/ncsim/blob/45c0145e396deb85da823a0859298475dcc3c8f8/scenarios/wifi_test.yaml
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
