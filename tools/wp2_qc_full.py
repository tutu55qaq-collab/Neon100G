"""Simulate or route the integrated 256+16-lane production-code candidate."""
import argparse
import json
from pathlib import Path
import re
import shutil
from statistics import NormalDist
import subprocess
import tempfile

from common import DEFAULT_BIN, ROOT, digest, run_tool, stage
from ooc import read_metrics
from wp2_compare import build
from wp2_hardware import publish, XDC
from wp2_qc_parallel import RTL as BACK

RTL = ["rtl/llr_rate_fifo.sv","rtl/qc_min_sum_lane.sv","rtl/qc_matrix_geometry.svh","rtl/qc_load_cases.svh",
       "rtl/qc_link_layout.svh","rtl/qc_link_banks.mem","rtl/qc_link_slots.mem","rtl/qc_wide_post.sv","rtl/qc_link_update.sv",
       "rtl/qc_matrix_bank.sv","rtl/qc_outer_probe.sv","rtl/qc_matrix_engine.sv",*BACK,"rtl/qc_pair_buffer.sv","rtl/qc_full_receiver.sv"]
SOURCES = RTL+["results/wp2-qc-base.txt","rtl/qc_column_bank.mem","tools/wp2_qc_matrix_tables.py","tools/wp2_qc_full.py"]


def get_vectors(adaptive,strict=False,six_bit=False):
    names=("channel.bin","outer.bin","ordered.bin","terminal.bin","qc_bch.json")
    expected={}
    if adaptive and not strict:
        folder=ROOT/"build/wp2-qc-adaptive"
        expected=json.loads((ROOT/"results/wp2-qc-adaptive.json").read_bytes())["witness_sha256"]
        if all((folder/f).is_file() and digest(folder/f)==h for f,h in expected.items()): return folder
    else:
        folder=ROOT/"build"/(("wp2-qc-strict7" if strict else "wp2-qc-force6")+("-sixbit" if six_bit else "")+"-vectors")
    target=.0165 if adaptive else .016
    driver="tools/wp2_qc_profile.cpp"
    sources,work,env,exe=build([driver],driver=driver)
    folder.mkdir(parents=True,exist_ok=True)
    args=[str(exe),str(1/NormalDist().inv_cdf(1-target)),"28570723",
          "7" if adaptive else "6","2" if six_bit else "0",str(int(adaptive)),"1",str(int(strict))]
    subprocess.run(args,
                   cwd=work,env=env,stderr=subprocess.DEVNULL,check=True)
    observed=json.loads((work/"qc_bch.json").read_bytes())
    if observed["delivered_frames"]!=512 or observed["known_application_errors"] or (not adaptive and observed["iteration_histogram"]!={"6":255}):
        raise ValueError(f"Invalid full-rate population {observed}")
    if any(digest(work/f)!=h for f,h in expected.items()): raise ValueError("Regenerated AWGN fixture differs from its frozen hash")
    for k in names:
        # Concurrent runs of this deterministic workload can share the cache.
        # Publish only closed, complete files so a second reader never sees a prefix.
        if (folder/k).is_file() and digest(folder/k)==digest(work/k): continue
        with tempfile.NamedTemporaryFile(dir=folder,delete=False) as scratch:
            with (work/k).open('rb') as data: shutil.copyfileobj(data,scratch)
        partial=Path(scratch.name)
        try:
            partial.replace(folder/k)
        except PermissionError:
            if not (folder/k).is_file() or digest(folder/k)!=digest(work/k): raise
        finally:
            partial.unlink(missing_ok=True)
    return folder


def vectors(work,folder,words,adaptive):
    count=words*65536
    llr=(folder/"channel.bin").read_bytes()[:count]
    packed=bytes((a&15)|((b&15)<<4) for a,b in zip(llr[::2],llr[1::2]))
    cursor=tick=0
    with (work/"ingress.txt").open("w",encoding="ascii",newline="\n") as f:
        # 72 training/pilot chunks and 2040 coded chunks per 8448-symbol
        # frame. Each 3.2 ns interval spans exactly 25 four-symbol chunks.
        while cursor<count//16:
            n=sum((25*tick+i)%2112>=72 for i in range(25))
            n=min(n,count//16-cursor)
            raw=packed[cursor*8:(cursor+n)*8]
            f.write(f"{n} {raw[::-1].hex() or '0'}\n")
            tick+=1;cursor+=n
    hard=(folder/"outer.bin").read_bytes()
    binary=bytes.maketrans(bytes((0,1)),b"01")
    with (work/"outer.txt").open("w",encoding="ascii",newline="\n") as f:
        for w in range(words):
            word=hard[58112*w:58112*(w+1)]
            for off in range(0,len(word),1023):
                bits=word[off:off+1023].translate(binary)
                f.write(f"{int(bits[::-1],2):x}\n")
    passes=(folder/"ordered.bin").read_bytes()[:words]
    (work/"passes.txt").write_bytes("".join(f"{n}\n" for n in passes).encode())
    if adaptive and passes[5]!=7: raise ValueError("Missing sixth-word seven-pass witness")
    frames=min(512,words*56972//(3536*8))
    tx=(folder/"terminal.bin").read_bytes()
    app=b"".join(tx[i*3536+8:i*3536+3532] for i in range(frames))
    if len(app)!=frames*3524: raise ValueError("Application reference length")
    (work/"app.bin").write_bytes(app)
    first,last=(32,480) if words==255 else (2,frames)
    (work/"case.txt").write_bytes(f"{words} {frames} {first} {last} {int(adaptive)}\n".encode())


def place_partition(snapshot):
    from wp2_qc_batch_impl import utilization
    parent=Path(snapshot)
    name="wp2-qc-partition-narrow-sixbit-ooc"
    tcl="vivado/qc_partition_place.tcl"
    work=stage(name,[tcl])
    files=[tcl]
    for src in sorted((parent/"rtl").iterdir()):
        if src.is_file():
            target="rtl/"+src.name
            (work/"rtl").mkdir(exist_ok=True);shutil.copyfile(src,work/target);files.append(target)
    original=parent/"narrow-linked.dcp"
    shutil.copyfile(original,work/"partition.dcp")
    shutil.copyfile(parent/"narrow-linked.rpt",work/"linked-utilization.rpt")
    error=None
    try:
        run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",tcl],work,"native.txt")
    except RuntimeError as exc: error=str(exc)
    logs=[f for f in ("linked-utilization.rpt","optimized-utilization.rpt","optimized-hierarchy.rpt","pblock-demand.rpt",
                       "route.rpt","timing.rpt","utilization.rpt","unit.dcp","native.txt") if (work/f).exists()]
    measurements={f:utilization(work/f) for f in logs if "utilization.rpt" in f}
    publish(name,work,files,logs,dict(source="Vivado 2019.1 standalone implementation of the frozen 16-lane helper partition",
            parent_checkpoint_sha256=digest(original),lanes=16,contexts=4,clock_ns=3.2,routed="route.rpt" in logs,
            measurements=measurements,tool_error=error,application_port_measured=False))
    if error: raise RuntimeError(error)


def go(mode,words,snapshot=None,helper_period=17,oldest=False,replay=False,balance=False,scatter=False,fold=False,fold_main=False,queue=False,prefetch=False):
    link=mode.startswith("link-")
    six_bit="sixbit" in mode
    varied=helper_period!=17 or oldest or balance or scatter or fold or fold_main or queue or prefetch
    if not 2<=helper_period<=32: raise ValueError("Helper period exceeds the dispatch counter")
    if (scatter or fold or fold_main) and not link: raise ValueError("The compact memories require the forwarding-bank topology")
    if prefetch and not six_bit: raise ValueError("The imported eight-bank first-use layout has 16 main contexts")
    tag=(f"-period{helper_period}"+("-oldest" if oldest else "")) if varied or replay else ""
    if balance: tag+=("-adaptive-balance" if balance==2 else "-balance")
    if scatter: tag+="-scatter"
    if fold: tag+="-scan" if fold==2 else "-fold"
    if fold_main: tag+="-mainhold" if fold_main==3 else "-mainfold"
    if queue: tag+="-queue"
    if prefetch: tag+="-prefetch-ahead" if prefetch==2 else "-prefetch"
    scatter_files=["rtl/qc_channel_scatter.sv","rtl/qc_scatter_layout.svh"] if scatter else []
    if fold: scatter_files.append("rtl/qc_hard_snapshot16.sv")
    if fold==2: scatter_files.append("rtl/qc_scan_syndrome16.sv")
    if fold_main: scatter_files.append("rtl/qc_hard_snapshot256.sv")
    if prefetch:
        scatter_files+=["rtl/qc_channel_prefetch.sv","rtl/qc_prefetch_map.svh","rtl/qc_prefetch_columns.mem","rtl/qc_prefetch_reads.mem"]
    control=dict(helper_period=None if balance==1 else helper_period,oldest_ready_helper=oldest,scattered_helper_input=scatter,
                 folded_helper_decisions=bool(fold),streamed_helper_syndrome=fold==2,folded_main_decisions=bool(fold_main),
                 buffered_main_output=fold_main==3,main_commit_queue=queue,prefetched_main_channel=int(prefetch),
                 work_balanced={0:"off",1:"both modes",2:"adaptive only"}[balance])
    if mode in ("ooc","strict-ooc","link-ooc","link-sixbit-ooc"):
        if replay: raise ValueError("Scheduling replay cannot be implemented as a decoder")
        hierarchical=mode!="ooc" or varied
        name=("wp2-qc-full-272-link-sixbit-hier-ooc" if six_bit else "wp2-qc-full-272-link-hier-ooc" if link else
              "wp2-qc-full-272-strict-hier-ooc" if hierarchical else "wp2-qc-full-272-ooc")
        if varied: name=name.replace("-hier-ooc",tag+"-hier-ooc")
        files=SOURCES+scatter_files+[XDC,"vivado/qc_full.tcl"]
        if varied and not link: files.append("vivado/qc_column_channel_cut.sv")
        if six_bit and scatter and not prefetch: files.append("vivado/qc_wide_channel_cut.sv")
        work=stage(name,files)
        if snapshot:
            cache=Path(snapshot)
            frozen=sorted(p.relative_to(cache).as_posix() for p in (cache/"rtl").iterdir() if p.is_file())
            for s in set(RTL)-set(frozen):
                (work/s).unlink()
            files=[s for s in files if not s.startswith("rtl/")]+frozen
            for s in frozen:
                if not (cache/s).is_file(): raise ValueError("Missing frozen implementation source "+s)
                shutil.copyfile(cache/s,work/s)
            if "replay_events" in (work/"rtl/qc_matrix_engine.sv").read_text():
                raise ValueError("A scheduling-only snapshot cannot qualify a physical decoder")
        if hierarchical:
            src=(work/"rtl/qc_min_sum_lane.sv").read_text()
            head=src.index("module neon_qc_min_sum_lane")
            ports=src.index(");",head)+2
            after=src.index("endmodule",ports)+len("endmodule")
            stub="(* black_box *) "+src[head:ports]+"\nendmodule\n"+src[after:]
            (work/"rtl/qc_lane_shell.sv").write_bytes(stub.encode())
            engine=(work/"rtl/qc_matrix_engine.sv").read_text()
            start=engine.index("module neon_qc_matrix_engine")
            end=engine.index(");",start)+2
            (work/"rtl/qc_engine_shell.sv").write_bytes(("(* black_box *) "+engine[start:end]+"\nendmodule\n").encode())
        failure=None;prior_logs=[]
        args=["-mode","batch","-nolog","-nojournal","-source","vivado/qc_full.tcl"]
        if hierarchical: args+=["-tclargs","link-sixbit" if six_bit else "link-hierarchical" if link else "strict-hierarchical"]
        if varied: args += [str(helper_period),str(int(oldest)),str(int(balance)),str(int(scatter)),str(int(fold)),str(int(fold_main)),str(int(queue)),str(int(prefetch))]
        for attempt in range(1,4):
            try:
                run_tool(DEFAULT_BIN,"vivado",args,work,"native.txt")
                failure=None;break
            except RuntimeError as exc:
                failure=str(exc)
                log=(work/"native.txt").read_text(errors="replace")
                missing=re.search(r'''couldn't read file "([^"]+\.tcl)"''',log)
                if not missing or not Path(missing[1]).is_file() or attempt==3: break
                previous=f"native-attempt-{attempt}.txt"
                shutil.copyfile(work/"native.txt",work/previous);prior_logs.append(previous)
        names=("channel-cut-utilization.rpt","channel-cut-hierarchy.rpt","channel-cut-demand.rpt","channel-cut.dcp",
               "lane-utilization.rpt","lane.dcp","shell-utilization.rpt","shell.dcp","wide-shell.rpt","narrow-shell.rpt",
               "wide-linked.rpt","narrow-linked.rpt","wide-linked.dcp","narrow-linked.dcp",
               "synth-utilization.rpt","synth-hierarchy.rpt","synth.dcp","pblock-demand.rpt","unit.dcp",
               "utilization.rpt","route.rpt","timing.rpt","drc.rpt","internal-paths.txt","native.txt")
        logs=prior_logs+[f for f in names if (work/f).is_file()]
        result=dict(source="Vivado 2019.1 full QC+BCH SLR3 OOC attempt",part="xcvu13p-flga2577-2-i",
                    check_lanes=272,clock_ns=3.2,routed=(work/"route.rpt").is_file(),tool_error=failure,
                    native_lane_checkpoint_linking=hierarchical,sixth_outer_zero_stop=hierarchical,posterior_banks=29 if link else 36,
                    posterior_magnitude_limit=31 if six_bit else None,**control)
        if hierarchical:
            files+=["rtl/qc_lane_shell.sv","rtl/qc_engine_shell.sv"]
        note=work/"physical-capacity-stop.json"
        if note.is_file():
            stop=json.loads(note.read_bytes())
            if result["routed"] or stop["channel_checkpoint_sha256"]!=digest(work/"channel-cut.dcp"):
                raise ValueError("Capacity stop refers to a different implementation")
            result["stopped_after_native_capacity_failure"]=stop
            logs.append(note.name)
        if result["routed"]:
            result["metrics"]=read_metrics(work)
            result["register_paths"]=dict(s.split(" ",1) for s in (work/"internal-paths.txt").read_text().splitlines())
        publish(name,work,files,logs,result)
        if failure: raise RuntimeError(failure)
        return
    adaptive=mode in ("adaptive","strict","link-strict","link-sixbit")
    strict=mode in ("strict","forced-strict","link-strict","link-forced","link-sixbit","link-sixbit-forced")
    if replay and (snapshot or not strict): raise ValueError("Scheduling replay requires strict mode and a fresh elaboration")
    name=f"wp2-qc-"+("dispatch-replay" if replay else "full-272-leading")+f"-{mode}{tag}-{words}-xsim"
    files=SOURCES+["sim/tb_qc_full.sv"]
    files+=scatter_files
    if replay: files+=["sim/qc_dispatch_replay.svh"]
    if snapshot:
        # A second workload must use exactly the first workload's elaborated
        # hardware, even if a later timing experiment changed the workspace.
        cache=Path(snapshot)
        current_inputs=[p for p in files if not p.startswith(("rtl/","sim/"))]
        work=stage(name,current_inputs)
        frozen=[p.relative_to(cache).as_posix() for p in sorted((cache/"rtl").iterdir()) if p.is_file()]
        frozen+=["sim/tb_qc_full.sv"]
        for s in frozen:
            (work/s).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(cache/s,work/s)
            if digest(cache/s)!=digest(work/s): raise ValueError("Corrupt frozen source "+s)
        files=current_inputs+frozen
    else:
        work=stage(name,files)
    rx_folder=get_vectors(adaptive,strict and adaptive,six_bit)
    vectors(work,rx_folder,words,adaptive)
    bench="tb_qc_full_link_sixbit" if six_bit else "tb_qc_full_link" if link else "tb_qc_full_outer_early" if strict else "tb_qc_full"
    extra_sources=[f for f in scatter_files if f.endswith(".sv")]
    if varied or replay:
        bench="tb_qc_dispatch"
        wrapper="sim/tb_qc_dispatch.sv"
        settings=dict(OUTER_EARLY=int(strict),LINK_BANKS=int(link),POSTERIOR_CAP=31 if six_bit else 0,
                      HELPER_PERIOD=helper_period,OLDEST_HELPER=int(oldest),BALANCE_WORK=int(balance),SCATTER_HELPER=int(scatter),FOLD_HELPER=int(fold),FOLD_MAIN=int(fold_main),MAIN_QUEUE=int(queue))
        if prefetch: settings["PREFETCH_MAIN"]=int(prefetch)
        if snapshot:
            original=(cache/wrapper).read_bytes()
            actual={n:int(v) for n,v in re.findall(r'\.(\w+)\((\d+)\)',original.decode())}
            if any(actual.get(n,17 if n=="HELPER_PERIOD" else 0)!=v for n,v in settings.items()):
                raise ValueError("Different frozen dispatch configuration")
            (work/wrapper).write_bytes(original)
        else:
            config=','.join(f'.{n}({v})' for n,v in settings.items())
            (work/wrapper).write_bytes(f"module {bench}; tb_qc_full #({config}) test(); endmodule\n".encode())
        extra_sources.append(wrapper);files.append(wrapper)
        if snapshot and digest(cache/wrapper)!=digest(work/wrapper): raise ValueError("Different frozen dispatch configuration")
    if replay:
        # Keep the two exact RTL scheduling state machines. Substitute only
        # their expensive check/hard-decision datapaths with receive-side events.
        engine=work/"rtl/qc_matrix_engine.sv"
        real_engine=engine.read_text()
        start=real_engine.index("    wire [L*203-1:0] results;")
        end=real_engine.index("    if(OUTER_EARLY) begin\n        neon_qc_outer_probe",start)
        engine.write_bytes((real_engine[:start]+(work/"sim/qc_dispatch_replay.svh").read_text()+real_engine[end:]).encode())
        stops=(rx_folder/"ordered.bin").read_bytes()
        inner=(get_vectors(True)/"ordered.bin").read_bytes() if adaptive else stops
        events=[(w<<7)|(inner[w]<<4)|stops[w] for w in range(words)]
        (work/"receive-events.hex").write_bytes("".join(f"{v:04x}\n" for v in events+[0]*(255-len(events))).encode())
    if snapshot:
        elaboration=(cache/"elab.txt").read_text(errors="replace")
        if "Built simulation snapshot full" not in elaboration and "Created simulation snapshot full" not in elaboration:
            raise ValueError("Incomplete elaboration")
        if not re.search(r"\b"+bench+r" -s full\b",elaboration):
            raise ValueError("XSim snapshot has a different early-stop configuration")
        shutil.copytree(cache/"xsim.dir",work/"xsim.dir")
        for f in ("elab.txt","compile.txt"): shutil.copyfile(cache/f,work/f)
    else:
        run_tool(DEFAULT_BIN,"xvlog",["--sv",*[s for s in RTL if s.endswith(".sv")],"sim/tb_qc_full.sv",*extra_sources],work,"compile.txt")
        run_tool(DEFAULT_BIN,"xelab",["--mt","2","-L","unisims_ver","--timescale","1ns/1ps",bench,"-s","full"],work,"elab.txt")
    failure=None
    try:
        run_tool(DEFAULT_BIN,"xsim",["full","-R"],work,"sim.txt")
    except RuntimeError as exc:
        failure=str(exc)
    log=(work/"sim.txt").read_text(errors="replace")
    marker=re.search(r"NEON_FULL_PASS ([^\r\n]+)",log)
    if not marker or failure:
        names=[f for f in ("case.txt","passes.txt","frame-times.txt","word-times.txt","compile.txt","elab.txt","sim.txt") if (work/f).is_file()]
        reason=failure or log[-1800:]
        publish(name,work,files,names,dict(source="Native XSim of integrated QC+BCH",adaptive=adaptive,words=words,
                                           passes_full_gate=False,failure=reason))
        raise ValueError(reason)
    c={k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",marker[1])}
    rate=c["interval_bytes"]*8*.3125/c["interval_ticks"]
    times={int(f):(int(t),int(b)) for f,t,b in (s.split() for s in (work/"frame-times.txt").read_text().splitlines())}
    def app_rate(start,end):
        return (times[end][1]-times[start][1])*8*.3125/(times[end][0]-times[start][0])
    witness_rate=app_rate(2,18)
    result=dict(source="Vivado 2019.1 XSim, real FIFO, all 29 QC layers, BCH x57, CRC, ordered 512-bit output",
                adaptive=adaptive,sixth_outer_zero_stop=strict and adaptive,helper_schedule_position=0,words=words,posterior_banks=29 if link else 36,
                posterior_magnitude_limit=31 if six_bit else None,
                noise_seed=28570723,counters=c,steady_application_gbps=rate,witness_frame_boundaries=[2,18],
                witness_window_application_gbps=witness_rate,first_to_last_frame_application_gbps=app_rate(1,c["frames"]),
                cold_start_application_gbps=c["bytes"]*8*.3125/c["ticks"],payload_bit_mismatches=0,
                passes_full_gate=(words==255 and min(rate,app_rate(1,c["frames"]))>=104 and (not adaptive or witness_rate>=104) and c["stalls"]==0),
                interval_frame_boundaries=[32,480] if words==255 else [2,c["frames"]])
    result.update(control)
    logs=["case.txt","ingress.txt","outer.txt","passes.txt","app.bin","frame-times.txt","word-times.txt","compile.txt","elab.txt","sim.txt"]
    if "received-app.bin" in (work/"sim/tb_qc_full.sv").read_text():
        if digest(work/"received-app.bin")!=digest(work/"app.bin"): raise ValueError("Handshaken byte capture differs from the transmitter payload")
        logs.append("received-app.bin")
        result["captured_application_bytes"]=(work/"received-app.bin").stat().st_size
    if replay:
        result.update(source="Vivado 2019.1 XSim scheduling replay from recorded receive-side decisions and iteration counts",
                      real_inner_decoder=False,passes_full_gate=False)
        logs+=["receive-events.hex"]
    publish(name,work,files,logs,result)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("ooc","strict-ooc","adaptive","strict","forced","forced-strict","link-strict","link-forced","link-ooc","link-sixbit","link-sixbit-forced","link-sixbit-ooc","partition-narrow-ooc"))
    p.add_argument("--words",type=int,choices=(9,34,255),default=255)
    p.add_argument("--snapshot",help="reuse the original compiled snapshot and archive its exact HDL inputs")
    p.add_argument("--helper-period",type=int,default=17)
    p.add_argument("--oldest-helper",action="store_true")
    work_policy=p.add_mutually_exclusive_group()
    work_policy.add_argument("--balance",dest="balance",action="store_const",const=1,help="choose an engine from its measured remaining check work")
    work_policy.add_argument("--adaptive-balance",dest="balance",action="store_const",const=2,help="fixed service for forced six and work-aware dispatch for early stop")
    p.set_defaults(balance=0)
    p.add_argument("--control-replay",action="store_true",help="scheduling-only comparison using receive-side events")
    p.add_argument("--scatter-helper",action="store_true",help="repack the helper channel columns into 16-lift hard RAM banks")
    hard=p.add_mutually_exclusive_group()
    hard.add_argument("--fold-helper",dest="fold_helper",action="store_const",const=1,help="store final signs by producing layer and gather a 16-read snapshot")
    hard.add_argument("--scan-helper",dest="fold_helper",action="store_const",const=2,help="fold the helper syndrome checks into 16 lift phases")
    p.set_defaults(fold_helper=0)
    wide=p.add_mutually_exclusive_group()
    wide.add_argument("--fold-main",dest="fold_main",action="store_const",const=1,help="capture final signs in 29 main-engine RAM banks")
    wide.add_argument("--buffer-main-output",dest="fold_main",action="store_const",const=3,help="release the main verification scanner during the 57-group output or probe")
    p.set_defaults(fold_main=0)
    p.add_argument("--main-queue",action="store_true",help="buffer completed main BCH groups while the oldest helper is still running")
    fetch=p.add_mutually_exclusive_group()
    fetch.add_argument("--prefetch-main",dest="prefetch",action="store_const",const=1,help="stage the first-pass operands from eight synchronous main-channel banks")
    fetch.add_argument("--prefetch-ahead",dest="prefetch",action="store_const",const=2,help="issue the buffered layer on its final synchronous RAM response")
    p.set_defaults(prefetch=0)
    args=p.parse_args()
    if args.mode=="partition-narrow-ooc":
        if not args.snapshot: p.error("partition-narrow-ooc requires the parent --snapshot")
        place_partition(args.snapshot)
    else: go(args.mode,args.words,args.snapshot,args.helper_period,args.oldest_helper,args.control_replay,args.balance,args.scatter_helper,args.fold_helper,args.fold_main,args.main_queue,args.prefetch)
