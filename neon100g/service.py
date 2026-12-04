"""Exact integer service and occupancy at the four ADC inputs.

One raw beat contains 128 samples on each identical-rate ADC channel. The FIFO
accounts in samples per channel. A simultaneous read frees room for the write.
The consumer chooses 100, 104, 108 or 112 symbols, preserving its cursor across
stalls. An optional binary-grant control reproduces the original residual debt.
"""
from fractions import Fraction

ADC_BEAT = 128
NORMAL = 100
PEAK = 112

def quota(phase, symbols):
    if not 0 <= phase < 25 or symbols not in (100, 104, 108, 112):
        raise ValueError("Invalid cursor or symbol quota")
    samples, next_phase = divmod(phase + 32 * symbols, 25)
    return samples, next_phase

def trace(stopped, running, rounds, depth_beats=256, partial_grants=True):
    if min(stopped, running, rounds) < 0 or depth_beats < 1:
        raise ValueError("Invalid stall schedule")
    backlog = phase = dropped = received = consumed = taken = high_water = 0
    fast_phases = set()
    for _ in range(rounds):
        for tick in range(stopped + running):
            room = depth_beats * ADC_BEAT - backlog
            received += ADC_BEAT
            used = 0
            if tick >= stopped:
                fast, _ = quota(phase, PEAK)
                available = backlog + ADC_BEAT
                if available >= fast:
                    symbols = PEAK
                    fast_phases.add(phase)
                else:
                    symbols = NORMAL
                    if partial_grants:
                        for grant in (108, 104):
                            if quota(phase, grant)[0] <= available:
                                symbols = grant
                                break
                used, phase = quota(phase, symbols)
                consumed += used
                taken += symbols
            if room + used < ADC_BEAT:
                dropped += ADC_BEAT
                backlog -= used
            else:
                backlog += ADC_BEAT - used
            high_water = max(high_water, backlog)
            assert 0 <= backlog <= depth_beats * ADC_BEAT
    assert received == consumed + dropped + backlog
    assert 25 * consumed + phase == 32 * taken
    return {"input_samples_per_adc": received, "consumed_samples_per_adc": consumed,
            "dropped_raw_beats": dropped // ADC_BEAT, "ending_samples_per_adc": backlog,
            "peak_samples_per_adc": high_water, "fast_cursor_states": len(fast_phases),
            "symbols_processed": taken}

def summary():
    efficiency = Fraction(963, 1000)
    return {"source": "integer service model, independent of memory implementation",
            "gross_gbps": 125, "adc_samples_per_symbol": "32/25",
            "net_gbps_with_rate_0_867": float(125 * efficiency * Fraction(867, 1000)),
            "net_gbps_with_exact_15pct_overhead": float(125 * efficiency / Fraction(115, 100)),
            "maximum_sustained_stall_fraction": str(1 - Fraction(NORMAL, PEAK)),
            "ideal_clocks_to_pay_back_64_120_stalls": [(NORMAL*s + PEAK-NORMAL-1)//(PEAK-NORMAL) for s in (64, 120)],
            "stop64_run534_binary_quota": trace(64, 534, 1, partial_grants=False),
            "stop64_run534_with_tail": trace(64, 534, 1),
            "stop120_run1000_with_tail": trace(120, 1000, 1),
            "stop64_run576_1000": trace(64, 576, 1000),
            "overload_stop64_run256_1000": trace(64, 256, 1000)}
