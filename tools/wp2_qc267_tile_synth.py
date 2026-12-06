"""Measure the standalone physical resource cost of the received-column transpose."""
import argparse
import json
from common import stage,run_synthesis
from wp2_hardware import publish
from wp2_qc267_geometry import PHASE_FRONTS,bank_options,write_interfaces
from wp2_qc_batch_impl import utilization
from wp2_qc_recycling_awgn import physical_layout


def main(variant,slots=16):
    suffix='' if slots==16 else f'-slots{slots}'
    tcl='vivado/qc267_first_tile.tcl';name='wp2-qc267-first-use-'+variant+suffix+'-synth'
    files=['rtl/qc267_control.sv','rtl/qc267_tile_ingress.sv',
           'tools/wp2_qc267_tiles.py','tools/wp2_qc267_geometry.py','tools/wp2_qc267_tile_synth.py',
           tcl,'vivado/internal-clock.xdc']
    if variant in PHASE_FRONTS: files.append('rtl/qc267_phase_ingress.sv')
    work=stage(name,files)
    layout=json.loads(physical_layout(True,12,True)[0].read_bytes())
    write_interfaces(work,layout['schedule'],tiled=variant,slots=slots)
    files.append('rtl/qc267_first_use.sv')
    retries=run_synthesis(work,tcl,[])
    area=utilization(work/'utilization.rpt')
    publish(name,work,files,['native.txt','utilization.rpt','hierarchy.rpt','first-use.dcp',*retries],
            dict(source='Vivado 2019.1 synthesis at the actual 267-lane first-use pins, '+variant+' input banks',
                 resources=area,input_slots=slots,area_target_met=area['lut']<=25000 and area['ff']<=25000))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    impl=p.add_mutually_exclusive_group()
    bank_options(impl)
    p.add_argument('--input-slots',type=int,choices=(8,16),default=16)
    args=p.parse_args()
    main(args.bank_geometry or 'tiled',args.input_slots)
