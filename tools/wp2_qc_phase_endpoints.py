"""Map each scheduled RAM bit to its actual QC arithmetic pins and cost their selectors."""
from array import array
from collections import Counter, defaultdict
from hashlib import sha256
import argparse
import json
import random

from common import DEFAULT_BIN, ROOT, digest, run_synthesis, run_tool, stage, write_plan
from wp2_hardware import XDC, publish
from wp2_qc_batch_impl import utilization
from wp2_qc_link_banks import allocation
from wp2_qc_segmented_ports import PERIOD, VISIT, banks, demands, pack, phase_options, ultra_selection


# Each check exposes 29 six-bit posteriors followed by its 38-bit old/new state.
CHECK_BITS = 29 * 6 + 38
CHECKS = 272


def issue(layer, lift):
    groups = 4 if layer < 28 else 16
    return 12 * layer + lift % groups, 64 * (layer // 7) + lift // groups


def pins():
    """Two pin lists per phase/lifetime class, in the same natural graph traversal."""
    streams = defaultdict(lambda: (array('H'), array('H')))

    def add(write, read, producer, consumer, bits):
        key = write % PERIOD, read % PERIOD, read // PERIOD - write // PERIOD
        src, dst = streams[key]
        src.extend(range(producer, producer + bits))
        dst.extend(range(consumer, consumer + bits))

    _, links = allocation()
    for edge in links:
        previous, current = edge['producer'], edge['consumer']
        for z in range(256):
            w, src = issue(previous, (z + edge['shift']) % 256)
            r, dst = issue(current, z)
            add(w + 8, r + (VISIT if current <= previous else 0),
                CHECK_BITS * src + 6 * edge['write_edge'], CHECK_BITS * dst + 6 * edge['read_edge'], 6)
    for layer in range(29):
        for z in range(256):
            start, lane = issue(layer, z)
            pin = CHECK_BITS * lane + 29 * 6
            add(start + 8, start + VISIT, pin, pin, 38)
    if {k: len(v[0]) for k, v in streams.items()} != demands():
        raise ValueError('Check pin counts differ from frozen state schedule')
    return streams


def wiring():
    traffic = demands()
    ledger = json.loads((ROOT / 'results/wp2-qc-segmented-ports.json').read_bytes())
    slack = ledger['selected_slack']
    packets, _, _, _ = pack(traffic, slack)
    ultra = ultra_selection(packets)
    u_edges, b_edges = [], []
    for i, ((w, r, _), _, count) in enumerate(packets):
        if i in ultra:
            u_edges.append((w, r, (i, 0)))
        else:
            b_edges.append((w, r, (i, 0)))
            if count > 36:
                b_edges.append((w, r, (i, 1)))
    nu, umap = banks(u_edges)
    nb, bmap = banks(b_edges)
    nbits = nu * 72 + nb * 36
    endpoints = pins()
    cursor = Counter()
    digest_layout = sha256()
    options = {k: dict(phase_options(k, slack)) for k in traffic}
    write = [array('i', [-1]) * nbits for _ in range(PERIOD)]
    read = [array('i', [-1]) * (CHECKS * CHECK_BITS) for _ in range(PERIOD)]
    write_pins = [bytearray(CHECKS * CHECK_BITS) for _ in range(PERIOD)]
    for i, packet in enumerate(packets):
        (w, r, age), pieces, count = packet
        locations = [umap.get((i, 0), -1), bmap.get((i, 0), -1), bmap.get((i, 1), -1)]
        digest_layout.update(repr((packet, locations)).encode('ascii'))
        offset = 0
        for key, length in pieces:
            late, early = options[key][w, r, age]
            src, dst = endpoints[key]
            for j in range(cursor[key], cursor[key] + length):
                if locations[0] >= 0:
                    bus = 72 * locations[0] + offset
                else:
                    bus = nu * 72 + 36 * locations[1 + offset // 36] + offset % 36
                if write[w][bus] >= 0 or read[key[1]][dst[j]] >= 0 or write_pins[key[0]][src[j]]:
                    raise ValueError('Two active operands drive the same phase or port')
                write[w][bus] = 2 * src[j] + late
                read[key[1]][dst[j]] = 2 * bus + early
                write_pins[key[0]][src[j]] = 1
                offset += 1
            cursor[key] += length
        if offset != count:
            raise ValueError('Lost part of a physical write')
    if cursor != traffic or digest_layout.hexdigest() != ledger['cases'][-1]['transport_sha256']:
        raise ValueError('Selected physical bank certificate differs')
    return write, read, nu, nb


def degrees(matrix):
    return Counter(len(set(col) - {-1}) for col in zip(*matrix))


def select(matrix, outputs):
    return [[row[i] for i in outputs] for row in matrix]


def emit_selector(work, role, mapping):
    # Compact the actual input pin numbers so the technology cut has only
    # connected ports. The table itself keeps every distinct phase and delay.
    sources = sorted({v // 2 for row in mapping for v in row if v >= 0})
    index = {v: j for j, v in enumerate(sources)}
    width = len(mapping[0])
    lines = [f'module neon_qc_select_{role}(input wire clk,input wire [4:0] phase,',
             f'    input wire [{len(sources)-1}:0] data,output reg [{width-1}:0] value);',
             f'    reg [{len(sources)-1}:0] prior; always @(posedge clk) prior<=data;',
             '    always @* begin', '        case(phase)']
    for phase, row in enumerate(mapping):
        terms = ["1'b0" if v < 0 else f'{"prior" if v & 1 else "data"}[{index[v//2]}]' for v in reversed(row)]
        lines.append(f"            5'd{phase}: value = {{" + ','.join(terms) + '};')
    lines += ["            default: value=0;", "        endcase", "    end", "endmodule"]
    name = 'rtl/qc_select_' + role + '.sv'
    (work / name).write_bytes(('\n'.join(lines) + '\n').encode())
    return name, index


def native(mode, write, read, nu, nb, record, prefix='wp2-qc-phase-endpoints', extra=(), dedicated=0):
    # Sample the first, central and last hard bank in each technology and
    # one complete check lane at the centre of each of the five engines.
    ub = [dedicated, (nu+dedicated) // 2, nu - 1]
    bb = [0, nb // 2, nb - 1]
    outputs = [b*72+i for b in ub for i in range(72)]
    outputs += [nu*72+b*36+i for b in bb for i in range(36)]
    lanes = [32, 96, 160, 224, 264]
    consumers = [lane*CHECK_BITS+i for lane in lanes for i in range(CHECK_BITS)]
    tables = [select(write, outputs), select(read, consumers)]
    name = prefix + '-' + mode
    tcl = 'vivado/qc_storage_cut.tcl'
    tb = 'sim/tb_qc_phase_endpoints.sv'
    files = ['tools/wp2_qc_phase_endpoints.py', 'tools/wp2_qc_segmented_ports.py', 'tools/wp2_qc_link_banks.py',
             'results/wp2-qc-base.txt', 'results/wp2-qc-segmented-ports.json', 'results/'+prefix+'.json', *extra,
             tcl if mode == 'synth' else tb]
    if mode == 'synth':
        files.append(XDC)
    work = stage(name, files)
    (work / 'rtl').mkdir(exist_ok=True)
    written = [emit_selector(work, role, table) for role, table in zip(('write', 'read'), tables)]
    hdl, indices = zip(*written)
    config = 'rtl/qc_select_config.svh'
    iw, ir = map(len, indices)
    ow, ore = len(outputs), len(consumers)
    (work / config).write_bytes((f'`define QC_SEL_IW {iw}\n`define QC_SEL_IR {ir}\n'
                                 f'`define QC_SEL_OW {ow}\n`define QC_SEL_OR {ore}\n').encode())
    top = 'rtl/qc_phase_endpoints.sv'
    (work / top).write_bytes((f'module neon_qc_phase_endpoints(input wire clk,input wire [4:0] phase,'
                              f'input wire [{iw-1}:0] producer,input wire [{ir-1}:0] ram_q,'
                              f'output wire [{ow-1}:0] store,output wire [{ore-1}:0] consume);\n'
                              '    neon_qc_select_write sources(clk,phase,producer,store);\n'
                              '    neon_qc_select_read destinations(clk,phase,ram_q,consume);\nendmodule\n').encode())
    generated = [*hdl, config, top]
    report = dict(source='Native ' + mode + ' of selectors at actual QC posterior and message pins',
                  sampled_uram=ub, sampled_ramb18=bb, sampled_check_lanes=lanes, write_outputs=ow, read_outputs=ore,
                  distinct_source_pins=iw, distinct_ram_return_pins=ir, full_state_bits_each_visit=record['bits_each_visit'],
                  excludes='other endpoint selectors, RAM primitive, check arithmetic, routing and application port')
    if mode == 'synth':
        retries = run_synthesis(work, tcl, ['phase-endpoints'])
        report['metrics'] = utilization(work / 'utilization.rpt')
        publish(name, work, files, generated + ['native.txt', 'utilization.rpt', 'hierarchy.rpt', 'storage.dcp', *retries], report)
        return
    # Compare selectors, including one-clock retiming at the phase wrap.
    # The writer's current producer pins and the reader's returned RAM pins
    # are distinct input domains with independent patterns.
    rng = random.Random(0x28570723)
    last = [0, 0]
    with (work / 'vectors.hex').open('w', encoding='ascii') as stream:
        for tick in range(3 * PERIOD):
            phase = tick % PERIOD
            values = [rng.getrandbits(iw), rng.getrandbits(ir)]
            expected = []
            for side, (table, ix) in enumerate(zip(tables, indices)):
                row = table[phase]
                value = sum(((last[side] if v&1 else values[side]) >> ix[v//2] & 1) << j
                            for j, v in enumerate(row) if v >= 0)
                expected.append(value)
            stream.write(' '.join(format(v, 'x') for v in [*values, *expected]) + '\n')
            last = values
    run_tool(DEFAULT_BIN, 'xvlog', ['--sv', *hdl, top, tb], work, 'compile.txt')
    run_tool(DEFAULT_BIN, 'xelab', ['--mt', '2', '--timescale', '1ns/1ps', 'tb_qc_phase_endpoints', '-s', 'selector'], work, 'elab.txt')
    run_tool(DEFAULT_BIN, 'xsim', ['selector', '-R'], work, 'sim.txt')
    if 'NEON_QC_SELECTOR_PASS clocks=84' not in (work/'sim.txt').read_text(errors='replace'):
        raise ValueError('Endpoint comparison failed')
    report.update(compared_bits=3*PERIOD*(ow+ore), mismatches=0)
    publish(name, work, files, generated+['compile.txt', 'elab.txt', 'sim.txt', 'vectors.hex'], report)


def main(mode):
    write, read, nu, nb = wiring()
    record = dict(source='Static mapping of every bit to its physical producer and consumer pins, frozen 272-check schedule',
                  bits_each_visit=sum(n for n in demands().values()), producer_or_consumer_bus_bits=CHECK_BITS*CHECKS,
                  physical_bus_bits=len(write[0]), distinct_sources_per_write_bit=degrees(write),
                  distinct_ram_sources_per_consumer_bit=degrees(read),
                  identity='a pin delayed by one clock counts as a different selector input',
                  graph_sha256=digest(ROOT/'results/wp2-qc-base.txt'),
                  port_certificate_sha256=digest(ROOT/'results/wp2-qc-segmented-ports.json'),
                  generator_sha256=digest(ROOT/'tools/wp2_qc_phase_endpoints.py'))
    target = ROOT / 'results/wp2-qc-phase-endpoints.json'
    write_plan(target,record,sort_keys=True)
    print('Write and read selector fan-in:', record['distinct_sources_per_write_bit'], record['distinct_ram_sources_per_consumer_bit'], flush=True)
    if mode != 'plan':
        native(mode, write, read, nu, nb, record)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('plan', 'xsim', 'synth'), default='plan', nargs='?')
    main(parser.parse_args().mode)
