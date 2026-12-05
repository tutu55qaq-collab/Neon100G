"""Generate elaboration-time constants from the frozen lift (no transmitted word data)."""
from common import ROOT


def generate():
    rows = [[tuple(map(int, item.split(":"))) for item in line.split()] for line in
            (ROOT/"results/wp2-qc-base.txt").read_text().splitlines() if line and not line.startswith("#")]
    colmap = [int(s,16) for s in (ROOT/"rtl/qc_column_bank.mem").read_text().splitlines()]
    by_col = [[(r,e,s) for r,row in enumerate(rows) for e,(v,s) in enumerate(row) if v==c] for c in range(256)]
    tables = {name: [v[occurrence][field] for v in by_col] for name,occurrence,field in (
        ("qc_first_row",0,0),("qc_last_row",-1,0),("qc_last_edge",-1,1),
        ("qc_first_shift",0,2),("qc_last_shift",-1,2))}
    tables["qc_color"] = [v//16 for v in colmap]
    tables["qc_slot"] = [v%16 for v in colmap]
    for b in range(36):
        cols = [c for c,k in enumerate(colmap) if k//16==b]
        assert len(set(k%16 for k in colmap if k//16==b))==len(cols)
        tables.setdefault("qc_slots",[]).append(len(cols))
        tables.setdefault("qc_width",[]).append(max((7*(len(by_col[c])+1)).bit_length()+1 for c in cols))
    out = []
    for name,items in tables.items():
        out += [f"function automatic integer {name}(input integer i);","    case(i)"]
        out += [f"        {i}: {name}={v};" for i,v in enumerate(items)]
        out += [f"        default: {name}=0;","    endcase","endfunction"]
    for name,idx in (("qc_check_column",0),("qc_check_shift",1)):
        out += [f"function automatic integer {name}(input integer r,e);","    case(32*r+e)"]
        for r,row in enumerate(rows):
            out += [f"        {32*r+e}: {name}={v[idx]};" for e,v in enumerate(row)]
        out += [f"        default: {name}=0;","    endcase","endfunction"]
    out += ["function automatic integer qc_check_degree(input integer r);","    case(r)"]
    out += [f"        {r}: qc_check_degree={len(row)};" for r,row in enumerate(rows)]
    out += ["        default: qc_check_degree=0;","    endcase","endfunction",""]
    out += ["function automatic [26:0] qc_desc(input integer b,r);","    case(32*b+r)"]
    for r,row in enumerate(rows):
        for e,(v,s) in enumerate(row):
            value=(int(r==by_col[v][0][0])<<25)|(v<<17)|(e<<12)|((colmap[v]%16)<<8)|s
            out += [f"        {32*(colmap[v]//16)+r}: qc_desc=27'h{value:07x};"]
    out += ["        default: qc_desc=27'h001f000;","    endcase","endfunction",""]
    (ROOT/"rtl/qc_matrix_geometry.svh").write_bytes("\n".join(out).encode("ascii"))
    loads=[f"                7'd{i}: begin present=(qc_color({2*i}+par)==B); slot=qc_slot({2*i}+par); end" for i in range(128)]
    (ROOT/"rtl/qc_load_cases.svh").write_bytes(("\n".join(loads)+"\n").encode("ascii"))


if __name__=="__main__":
    generate()
