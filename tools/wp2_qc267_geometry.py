"""Wire the 267 real check units to the first and final producer of every QC variable."""
from collections import Counter, defaultdict

from wp2_qc_recycling_fabric import cyclic_graph


LEAD = 84
PHASE_FRONTS=('phase','scheduled','streamed','folded','mapped','diagonal','striped','indexed','fine')


def bank_options(group):
    for name in PHASE_FRONTS:
        flag='--phase-banks' if name=='phase' else '--'+name
        group.add_argument(flag,action='store_const',const=name,dest='bank_geometry')


def concatenate(values):
    return '{' + ','.join(reversed(values)) + '}'


def column_groups(first):
    groups = []
    for row in range(29):
        group = []
        for col in sorted(c for c, item in first.items() if item[0] == row):
            # Even at one pair per clock, a new word cannot overwrite a
            # captured column during the 84 writes for the previous one.
            if len(group) == 6 or (group and col//2 - group[0]//2 >= 43):
                groups.append(group)
                group = []
            group.append(col)
        if group:
            groups.append(group)
    return groups


def write_interfaces(work, schedule, tiled=False, lead=LEAD, slots=16, stream_checks=False, banked_hard=False, natural=False):
    if lead%84 or lead<84: raise ValueError('First-use prefetch requires a previous complete visit on the inner phase origin')
    if banked_hard and not stream_checks: raise ValueError('The banked hard output uses the streaming QC stop')
    if slots not in (8,16) or slots==8 and tiled not in PHASE_FRONTS:
        raise ValueError('Eight resident slots require the banked first-use interface')
    rows, _ = cyclic_graph(schedule['layer_order'])
    starts, rotations = schedule['starts'], schedule['rotations']
    mult = schedule['lift_multiplier']
    first, last, helper = {}, {}, []
    ranks = Counter()
    for r, row in enumerate(rows):
        residue = (starts[r] + 20) % 21
        helper.append(87 + ranks[residue])
        ranks[residue] += 1
        for e, (c, shift) in enumerate(row):
            first.setdefault(c, (r, e, shift))
            last[c] = (r, e, shift)
    assert len(first) == len(last) == 256 and max(helper) == 88
    groups = column_groups(first)
    ultras = set(sorted(range(len(groups)), key=lambda n: -len(groups[n]))[:40])
    lines = ['''module neon_qc267_first_use(input wire clk,rst,put,input wire [6:0] pair_index,
        input wire [3:0] input_slot,input wire [2047:0] pair_data,input wire [6:0] phase,
        input wire [3:0] visit_index,input wire [1007:0] history,output wire [266:0] issue,load_first,
        output wire [46457:0] channel);
    wire [62:0] now[0:28],ahead[0:28];wire [6:0] ph[0:28],next_ph[0:28];
    wire [3:0] tag[0:28];wire [28:0] helper_cycle;
    function automatic [17:0] extend_llr(input [3:0] v);
        extend_llr={3{{{2{v[3]}},v}}};
    endfunction''']
    for r, start in enumerate(starts):
        lines.extend([
            f'    neon_qc267_layer_control #(.OFFSET({lead+start})) row{r}(phase,visit_index,history,now[{r}],ahead[{r}],ph[{r}],next_ph[{r}]);',
            f'    assign tag[{r}]=ahead[{r}][3] ? ahead[{r}][6+:4] : ahead[{r}][4] ? ahead[{r}][22+:4] : ahead[{r}][38+:4];',
            f'    assign helper_cycle[{r}]=(ph[{r}]==20 || ph[{r}]==41 || ph[{r}]==62 || ph[{r}]==83);'])
        for u in range(3*r, 3*r+3):
            lines.append(f'    assign issue[{3*u}+:3]=now[{r}][2:0];assign load_first[{3*u}+:3]=now[{r}][5:3];')
    nibble = {}
    hdata = defaultdict(dict)
    if tiled:
        from wp2_qc267_tiles import phase_connections,tile_connections
        args=(first,starts,rotations,mult,helper,lead,nibble,hdata)
        if tiled in PHASE_FRONTS:
            lines.extend(phase_connections(*args,direct=tiled!='phase',streamed=tiled not in ('phase','scheduled'),
                                           folded=tiled=='folded',mapped=tiled=='mapped',diagonal=tiled in ('diagonal','striped','indexed','fine'),
                                           striped=tiled in ('striped','indexed','fine'),indexed=tiled in ('indexed','fine'),fine=tiled=='fine',slots=slots))
        else: lines.extend(tile_connections(*args))
    for n, group in enumerate(() if tiled else groups):
        r = first[group[0]][0]
        count = len(group)
        lines.append(f'    wire [{1008*count-1}:0] values{n};wire [{16*count-1}:0] fourth{n};')
        for k, c in enumerate(group):
            _, e, shift = first[c]
            mapping = [None]*256
            for z in range(256):
                i = (mult*((z-shift) % 256) - rotations[r]) % 256
                mapping[i] = z
            assert len(set(mapping)) == 256
            lines.append(f'    reg [1023:0] col{c};always @(posedge clk) if(put && pair_index=={c//2}) col{c}<=pair_data[{1024*(c%2)}+:1024];')
            ordinary, extra = [], []
            for i, z in enumerate(mapping):
                (extra if i%64 == 63 else ordinary).append(f'col{c}[{4*z}+:4]')
            lines.append(f'    assign values{n}[{1008*k}+:1008]={concatenate(ordinary)};')
            lines.append(f'    assign fourth{n}[{16*k}+:16]={concatenate(extra)};')
            for role in range(3):
                nibble[3*r+role, e] = f'q{n}[{12*k+4*role}+:4]'
            hdata[helper[r], e][r] = f'x{n}[{4*k}+:4]'
        lines.append(f'    wire [{12*count-1}:0] q{n};wire [{4*count-1}:0] x{n};')
        lines.append(f'    neon_qc267_first_bank #(.N({count}),.ULTRA({int(n in ultras)}),.LAST_PAIR({group[-1]//2})) bank{n}(clk,rst,put,pair_index,input_slot,values{n},fourth{n},tag[{r}],next_ph[{r}],q{n},x{n});')
    for u in (87, 88):
        candidates = [r for r, assigned in enumerate(helper) if assigned == u]
        for name, field in [('issue','2:0'),('load_first','5:3')]:
            mux = ''.join(f'helper_cycle[{r}] ? now[{r}][{field}] : ' for r in candidates)
            lines.append(f"    assign {name}[{3*u}+:3]={mux}3'd0;")
        for e in range(29):
            mux = ''.join(f'helper_cycle[{r}] ? {v} : ' for r, v in hdata[u, e].items())
            if mux:
                nibble[u, e] = '(' + mux + "4'd0)"
    for u in range(89):
        for e in range(29):
            operand = f'extend_llr({nibble[u,e]})' if (u,e) in nibble else "18'd0"
            lines.append(f'    assign channel[{522*u+18*e}+:18]={operand};')
    (work/'rtl/qc267_first_use.sv').write_text('\n'.join(lines)+'\nendmodule\n',encoding='ascii')
    snap = lead + max(starts) + 84 + 8 + 1
    feedback_groups=schedule['visit_clocks']//84
    if natural:
        from wp2_qc267_quad_checks import generate
        from wp2_qc267_stream_checks import producers
        checks=generate(work,schedule)
        first_clock,last_clock=checks['first_physical_clock'],checks['last_physical_clock']
        if last_clock+2+3+2>=84*feedback_groups-5:
            raise ValueError('Four-lift QC verdict misses the round trip to the controller')
        (work/'rtl/qc267_stop_offset.svh').write_text(
            f'localparam FIRST_QUAD_CHECK={first_clock},LAST_QUAD_CHECK={last_clock};\n')
        pins=sorted({29*u+edge for row,edge,_,helper in producers(schedule).values()
                     for u in (3*row,3*row+1,3*row+2,helper)})
        if len(pins)!=826: raise ValueError('Unexpected number of last-update sign triplets')
        mapping=['function automatic integer qc267_sign_pin(input integer n);','    case(n)']
        mapping.extend(f'    {i}: qc267_sign_pin={pin};' for i,pin in enumerate(pins))
        mapping+=['    default: qc267_sign_pin=0;','    endcase','endfunction']
        (work/'rtl/qc267_sign_export.svh').write_text('\n'.join(mapping)+'\n')
        return dict(first_use_banks=56,input_slots=slots,snapshot_offset=snap,lead_clocks=lead,
                    feedback_groups=feedback_groups,natural_pairs_per_word=114,quad_checks=checks,
                    hard_sign_crossing_bits=3*len(pins),forward_stages=2,feedback_stages=2)
    if snap+60>=84*feedback_groups-5: raise ValueError('The final BCH decision misses the group feedback edge')
    lines = [f'''module neon_qc267_final_signs(input wire clk,rst,input wire [6:0] phase,input wire [3:0] visit_index,
        input wire [1007:0] history,input wire [46457:0] updated,output wire [2:0] inner_zero,outer_zero,scan_valid,
        output wire [47:0] scan_tags,output wire [5:0] scan_group,output wire [3068:0] scan_hard);
    wire capture=phase=={snap%84};wire [65535:0] natural[0:2];''']
    for c, (r, e, shift) in ([] if banked_hard else sorted(last.items())):
        pins = [f'updated[{522*u+18*e+6*j+5}]' for u in (3*r,3*r+1,3*r+2,helper[r]) for j in range(3)]
        lines.append(f'    wire [767:0] column{c};neon_qc267_sign_column #(.DISTANCE({snap-lead-starts[r]-8}),.ROT({rotations[r]}),.SHIFT({shift}),.M({mult})) col{c}(clk,capture,{concatenate(pins)},column{c});')
        for j in range(3):
            lines.append(f'    assign natural[{j}][{256*c}+:256]=column{c}[{256*j}+:256];')
    group_parameter='' if feedback_groups==12 else f',.GROUPS({feedback_groups})'
    if stream_checks:
        from wp2_qc267_stream_checks import LATENCY,write_stream
        if lead!=LEAD: raise ValueError('Different phase origins at final posterior pins')
        origin,_=write_stream(work,schedule)
        if origin!=snap or origin+LATENCY+86>=84*feedback_groups-5:
            raise ValueError('Last streaming syndrome misses the feedback decision')
        lines+=['    wire [7742:0] signs;wire [347:0] syndromes;',
                '    for(genvar p=0;p<7743;p=p+1) assign signs[p]=updated[6*p+5];',
                '    neon_qc267_stream_checks parity(clk,phase,signs,syndromes);',
                f'    neon_qc267_stream_stop #(.OFFSET({origin+LATENCY}),.GROUPS({feedback_groups})) stop(clk,rst,phase,visit_index,syndromes,inner_zero);']
        scan=snap
        if banked_hard:
            from wp2_qc267_bch_banks import generate
            scan+=generate(work,schedule)['scan_delay']
            lines.append('    neon_qc267_bch_banks gather(clk,phase,visit_index,signs,scan_group,scan_hard);')
        if scan+60>=84*feedback_groups-5: raise ValueError('Last outer decision misses the physical return visit')
        lines.append(f'    neon_qc267_stream_bch #(.SNAP({scan}),.GROUPS({feedback_groups})) checks(clk,rst,phase,visit_index,history,scan_hard,outer_zero,scan_valid,scan_tags,scan_group);')
        if not banked_hard:
            lines+=['    for(genvar j=0;j<3;j=j+1) begin : word',
                '        wire [58310:0] outer;',
                '        for(genvar k=0;k<58112;k=k+1) assign outer[k]=natural[j][(257*k)%58112];',
                "        assign outer[58310:58112]=0;",
                '        for(genvar bank=0;bank<32;bank=bank+1) begin : strip',
                '            localparam W=bank==31 ? 31 : 32;wire [1823:0] block;',
                '            for(genvar g=0;g<57;g=g+1) begin',
                '                assign block[32*g+:W]=outer[1023*g+32*bank+:W];',
                "                if(W==31) assign block[32*g+31]=1'b0;",
                '            end',
                '            assign scan_hard[1023*j+32*bank+:W]=block[32*scan_group+:W];',
                '        end',
                '    end']
    else:
        lines.append(f'    neon_qc267_verdict #(.SNAP({snap}){group_parameter}) checks(clk,rst,phase,visit_index,history,natural[0],natural[1],natural[2],inner_zero,outer_zero,scan_valid,scan_tags,scan_group,scan_hard);')
    (work/'rtl/qc267_final_signs.sv').write_text('\n'.join(lines)+'\nendmodule\n',encoding='ascii')
    banks=56 if tiled in PHASE_FRONTS else 64 if tiled else len(groups)
    return dict(first_use_banks=banks,ultra_first_banks=len(ultras),snapshot_offset=snap,
                cells=len(first)*256,lead_clocks=lead,input_slots=slots,feedback_groups=feedback_groups)
