"""Generate the frozen QC layer's conflict-free SRAM mapping and the thin BCH ROMs."""
from common import ROOT


def write_table(name, values, digits):
    (ROOT / "rtl" / (name + ".mem")).write_bytes(
        "".join(f"{value:0{digits}x}\n" for value in values).encode("ascii"))


def generate():
    rows = [[tuple(map(int, entry.split(":"))) for entry in line.split()]
            for line in (ROOT / "results/wp2-qc-base.txt").read_text().splitlines()
            if line and not line.startswith("#")]
    neighbours = {v: set() for v in range(256)}
    for row in rows:
        columns = {v for v, shift in row}
        for column in columns:
            neighbours[column].update(columns - {column})
    colors = {}
    while len(colors) < 256:
        def priority(v):
            return len({colors[n] for n in neighbours[v] if n in colors}), len(neighbours[v]), -v
        column = max((v for v in neighbours if v not in colors), key=priority)
        occupied = {colors[n] for n in neighbours[column] if n in colors}
        colors[column] = next(c for c in range(256) if c not in occupied)
    banks = max(colors.values()) + 1
    if banks != 36:
        raise ValueError("Changed QC banking geometry")
    counts = [0] * banks
    column_map = []
    for v in range(256):
        c = colors[v]
        column_map.append((c << 4) | counts[c])
        counts[c] += 1
    descriptors = [31 << 12] * (32 * banks)
    edge_bank = [0] * (29 * 32)
    for layer, row in enumerate(rows):
        if len({colors[v] for v, shift in row}) != len(row):
            raise ValueError("Two live variables address the same memory port")
        for edge, (v, shift) in enumerate(row):
            bank = colors[v]
            descriptors[32 * bank + layer] = (edge << 12) | ((column_map[v] & 15) << 8) | shift
            edge_bank[32 * edge + layer] = bank
    write_table("qc_column_bank", column_map, 3)
    write_table("qc_layer_banks", descriptors, 5)
    write_table("qc_edge_banks", edge_bank, 2)
    write_table("qc_degrees", [len(r) for r in rows] + [0] * 3, 2)
    # GF(2^10) with the reference's primitive polynomial x^10+x^3+1.
    powers = [1]
    for _ in range(1022):
        v = powers[-1]
        powers.append((v << 1) ^ (0x409 if v & 512 else 0))
    logs = {v: j for j, v in enumerate(powers)}
    if len(logs) != 1023:
        raise ValueError("Incorrect GF(1024) generator")
    tags=[powers[i] | (powers[(3*i)%1023] << 10) for i in range(1023)]
    masks=[sum(((value>>k)&1)<<i for i,value in enumerate(tags)) for k in range(20)]
    clauses=[f"        {k}: qc_bch_mask=1023'h{mask:0256x};" for k,mask in enumerate(masks)]
    header=["function automatic [1022:0] qc_bch_mask(input integer k);","    case(k)",*clauses,
            "        default: qc_bch_mask=0;","    endcase","endfunction",""]
    (ROOT/"rtl/qc_outer_masks.svh").write_bytes("\n".join(header).encode("ascii"))
    write_table("qc_outer_log", [0] + [((3 * logs[v] % 1023) << 10) | logs[v]
                                       for v in range(1, 1024)], 5)
    roots = [0] * 1024
    for v in range(2, 1024):
        other = v ^ 1
        if v > other:
            continue
        ratio = 1 ^ powers[2 * logs[v] % 1023] ^ v
        address = logs[ratio] if ratio else 1023
        if roots[address]:
            raise ValueError("Duplicate normalized BCH root pair")
        roots[address] = (1 << 20) | (logs[v] << 10) | logs[other]
    write_table("qc_outer_roots", roots, 6)
    return counts


if __name__ == "__main__":
    print("Variable columns per bank", generate())
