"""Account for the 54 physical partitions of the production QC core before linking."""
import argparse
import json
from pathlib import Path
import re
import shutil

from common import ROOT, digest, stage
from wp2_hardware import publish
from wp2_qc_batch_impl import utilization


def main(inner,receiver):
    name='wp2-qc267-core-partitions-synth'
    files=['tools/wp2_qc267_core_audit.py','rtl/qc267_tapped_add.sv']
    work=stage(name,files)
    manifest=json.loads((receiver/'production.json').read_bytes())
    modules=(inner/'parts.txt').read_text().splitlines()
    if len(modules)!=len(set(modules)) or len(modules)!=54: raise ValueError('Expected 54 distinct partitions')
    logs=[];totals={};counts={};checkpoints={};rank=addresses=selectors=0
    for m in modules:
        src='rtl/'+m+'.sv'
        if digest(inner/src)!=manifest['files'].get(src): raise ValueError('Physical/source mismatch for '+m)
        checkpoint=inner/(m+'.dcp')
        if not checkpoint.is_file(): raise ValueError('Unfinished partition '+m)
        checkpoints[m]=digest(checkpoint)
        rpt=m+'.rpt';shutil.copyfile(inner/rpt,work/rpt);logs.append(rpt)
        kind=m.split('_')[1]
        counts[kind]=counts.get(kind,0)+1
        area=totals.setdefault(kind,{})
        for key,units in utilization(work/rpt).items(): area[key]=area.get(key,0)+units
        rtl=(inner/src).read_text()
        rank+=rtl.count('.CARRY_RANK(1)')
        addresses+=len(re.findall(r'neon_qc267_joint_orbit\s*#\(',rtl))
        selectors+=len(re.findall(r'neon_qc267_carry_select\s*#\(',rtl))
    for p in ('rtl/qc_recycling_checks.sv','rtl/qc_min_sum_lane.sv','rtl/qc267_min_merge.sv','rtl/qc267_joint_orbit.sv','rtl/cyclic_shell.sv'):
        if digest(inner/p)!=manifest['files'][p]: raise ValueError('Physical core differs: '+p)
    unit=(inner/'rtl/qc_recycling_checks.sv').read_text()
    selected=(inner/'rtl/qc_min_sum_lane.sv').read_text()
    update=re.search(r'^module neon_qc267_tapped_add\b.*?endmodule',(work/files[1]).read_text(),re.S|re.M)[0]
    if update.replace('module neon_qc267_tapped_add','module neon_qc_selected_add',1) not in selected or '.POSTERIOR_CAP(31)' not in unit:
        raise ValueError('Missing verified tapped update or six-bit posterior')
    if counts!={'compute':30,'memory':24} or (rank,addresses,selectors)!=(89,664,1024):
        raise ValueError('Unaccounted physical optimization')
    baseline='wp2-qc267-build-progress-20261206'
    before=json.loads((ROOT/'results'/(baseline+'.json')).read_bytes())['partition_synthesis']
    baseline_rows=next(row for row in before.values() if row['compute']['sum_lut']==totals['compute']['lut']
                       and row['memory']['completed']==24)
    saved=baseline_rows['memory']['sum_lut']-totals['memory']['lut']
    publish(name,work,files,logs,dict(source='Vivado 2019.1 individual partition synthesis; excludes shell, linking, placement and routing',
        receiver_sha256=manifest['rtl_sha256'],partitions=counts,resources_by_kind=totals,
        combined_resources={k:a+totals['memory'][k] for k,a in totals['compute'].items()},
        matching_partition_checkpoint_sha256=checkpoints,carry_rank_triplets=rank,posterior_signed_cap=31,
        tapped_update_matches_validated_module=True,regular_compact_addresses=addresses,bounded_write_selectors=selectors,
        previous_tapped_memory_lut=baseline_rows['memory']['sum_lut'],memory_lut_saved=saved))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inner',type=Path);parser.add_argument('receiver',type=Path)
    args=parser.parse_args();main(args.inner,args.receiver)
