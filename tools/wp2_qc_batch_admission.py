"""Replay the real ordered pass counts against a word-parallel bank's admission times."""
import heapq
import json
from bisect import bisect_right
from common import ROOT, digest


PASS_CLOCKS = 29 * 32
CHUNKS_PER_WORD = 4096
FIFO_CHUNKS = 57344 // 4


def available_chunks(tick):
    frames, remainder = divmod(tick * 25, 2112)
    return frames * 2040 + max(0, remainder - 72)


def completion_tick(word_count):
    frames, offset = divmod(word_count * CHUNKS_PER_WORD - 1, 2040)
    return (frames * 2112 + 72 + offset + 1 + 24) // 25


def replay(passes, sizes, phases, balanced=False, target_waiting=None):
    # Each physical memory has its own layer/group address. Only words in the
    # same bank group share that address. A stopping word frees its own lane.
    slots = [[None] * size for size in sizes]
    visits = [0] * len(sizes)
    events = [(phase, i) for i, phase in enumerate(phases)]
    heapq.heapify(events)
    arrivals = [completion_tick(i + 1) for i in range(len(passes))]
    admitted = retired = maximum = 0
    worst_tick = 0
    first_excess = None
    while retired < len(passes):
        tick, group = heapq.heappop(events)
        available = bisect_right(arrivals, tick)
        buffered = min(available_chunks(tick), len(passes) * CHUNKS_PER_WORD) - admitted * CHUNKS_PER_WORD
        if buffered > maximum:
            maximum, worst_tick = buffered, tick
        if first_excess is None and buffered > FIFO_CHUNKS:
            first_excess = tick
        # Allocate a group's six-pass capacity across six successive visits.
        # Stagger the extra admission in groups whose size is not divisible by six.
        visit = visits[group]
        reserve_phase = 3 * group
        budget = sizes[group]
        if balanced:
            prior_quota = (visit * sizes[group] + reserve_phase) // 6
            next_quota = ((visit + 1) * sizes[group] + reserve_phase) // 6
            budget = next_quota - prior_quota
            if target_waiting is not None:
                budget = max(budget, available - admitted - target_waiting)
        visits[group] += 1
        for i, state in enumerate(slots[group]):
            if state is not None:
                state -= 1
                if state == 0:
                    retired += 1
                    state = None
            if state is None and budget and admitted < available:
                state = passes[admitted]
                admitted += 1
                budget -= 1
            slots[group][i] = state
        heapq.heappush(events, (tick + PASS_CLOCKS, group))
    return dict(words=retired, groups=sizes, phase_clocks=phases, reserved_six_pass_admission=balanced,
                extra_admissions_above_waiting_words=target_waiting,
                peak_unadmitted_dp_symbols=maximum * 4, peak_at_clock=worst_tick,
                first_event_over_front_fifo=first_excess, fits_front_fifo=maximum <= FIFO_CHUNKS,
                last_complete_input_clock=arrivals[-1], last_compute_clock=tick)


def main():
    source = ROOT / 'results/wp2-qc-sixbit.json'
    reference = json.loads(source.read_bytes())
    column = reference['columns'].index('ordered_passes')
    cases = {}
    for point in reference['points']:
        ordered = [int(n) for row in sorted(point['observations'], key=lambda r: r[0]) for n in row[column]]
        cases[f"awgn_{point['target']:.4f}"] = ordered
    cases['forced_six'] = [6] * len(cases['awgn_0.0165'])
    configurations = ([33], [9, 9, 9, 6], [6, 6, 6, 6, 6, 3])
    rows = {}
    for name, counts in cases.items():
        rows[name] = []
        for sizes in configurations:
            phases = [i * PASS_CLOCKS // len(sizes) for i in range(len(sizes))]
            rows[name].append(replay(counts, sizes, phases))
            rows[name].append(replay(counts, sizes, phases, balanced=True, target_waiting=2))
            if name == 'forced_six':
                rows[name].append(replay(counts, sizes, phases, balanced=True))
    result = dict(source='Cycle arithmetic on received AWGN stop counts with the exact 72/2040-chunk frame cadence',
                  frame_symbols=8448, protocol_chunks_per_clock=25, pass_issue_clocks=PASS_CLOCKS,
                  front_fifo_dp_symbols=57344, inputs_sha256={source.name:digest(source)}, cases=rows,
                  assumptions='Instantaneous transfer of a complete word into a free lane at a pass boundary; unlimited ingress for measuring the demand, no bank-load cycles or BCH retirement stalls. Equal deterministic phase offsets; per-word stop count affects release only.')
    (ROOT/'results/wp2-qc-batch-admission.json').write_bytes((json.dumps(result, indent=2)+'\n').encode())
    for name, values in rows.items():
        print(name, [row['peak_unadmitted_dp_symbols'] for row in values])


if __name__ == '__main__':
    main()
