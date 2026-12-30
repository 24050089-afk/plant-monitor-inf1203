"""Fuzzy demand scores. Motor authorization stays in Brain and Controller."""
from statistics import median


def ramp(delta, width):
    return max(0.0, min(1.0, 0.5 + delta / width))


def demand(samples, config, minimum):
    # Only use uninterrupted measurements ending at the current sample.
    def degree(index, threshold, width):
        values = []
        for row in reversed(samples):
            if row[index] is None:
                break
            values.append(row[index])
        if len(values) < minimum or samples[-1][0] - samples[-len(values)][0] < minimum - 1:
            return None
        return ramp(median(values) - threshold, width)

    # Soil is stored as negative moisture so larger values always mean more need.
    dry = degree(1, -config.dry_trigger_pct, 20)
    hot = degree(2, config.fan_temp_c, 8)
    humid = degree(3, config.fan_humidity_pct, 20)
    heat, damp = hot or 0, humid or 0
    # Fuzzy AND / OR. Hot dry air reinforces irrigation, hot humid air ventilation.
    pump = None if dry is None else 0.8 * dry + 0.2 * min(
        dry, heat, 1 - humid if humid is not None else 0
    )
    fan = None if hot is None and humid is None else (
        0.8 * max(heat, damp) + 0.2 * min(heat, damp)
    )
    return pump, fan, hot, humid
