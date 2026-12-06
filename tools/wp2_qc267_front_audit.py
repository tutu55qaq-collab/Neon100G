"""Trace first-use FFs and the native URAM registers in the routed ingress."""
import json
import shutil

from common import ROOT,digest,stage,run_synthesis
from wp2_hardware import publish


def main():
    tcl='vivado/qc267_front_audit.tcl';name='wp2-qc267-front-native-audit'
    files=[tcl,'tools/wp2_qc267_front_audit.py']
    work=stage(name,files)
    inputs={}
    for src,filename,to in (
        ('wp2-qc267-first-use-synth','neon_qc267_first_use.dcp','first-use.dcp'),
        ('wp2-qc-recycling-channel-column-ooc','unit.dcp','column-ring.dcp')):
        path=ROOT/'build'/src/filename
        expected=json.loads((ROOT/'results'/(src+'.json')).read_bytes())['evidence_sha256'][filename]
        if digest(path)!=expected: raise ValueError('Changed native checkpoint '+src)
        shutil.copyfile(path,work/to);inputs[src]=expected
    run_synthesis(work,tcl,[])
    rows=(work/'first-use-ff.txt').read_text().splitlines()
    columns=[line.split() for line in rows if line.startswith('column ')]
    result=dict(source='Vivado 2019.1 query of real synthesized flip-flop cells and routed ingress UltraRAM properties',
                checkpoints_sha256=inputs,total_ff=int(rows[0].split()[1]),column_count=len(columns),
                flip_flops_in_column_captures=sum(int(k[2]) for k in columns),
                uram_cells=len((work/'ring-uram.txt').read_text().splitlines()))
    publish(name,work,files,['native.txt','first-use-hierarchy.rpt','first-use-ff.txt','ring-uram.txt',
          'ring-internal-setup.rpt','ring-internal-hold.rpt'],result)


if __name__=='__main__': main()
