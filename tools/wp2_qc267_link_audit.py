"""Archive a resolved whole-receiver link superseded before physical routing."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from common import digest
from wp2_hardware import publish
from wp2_qc_batch_impl import utilization


def archive(work):
    manifest=json.loads((work/'production.json').read_bytes())
    identity=sha256(json.dumps(manifest['files'],sort_keys=True).encode()).hexdigest()
    if identity!=manifest['rtl_sha256'] or any(digest(work/f)!=h for f,h in manifest['files'].items()):
        raise ValueError('Incomplete frozen receiver identity')
    log=(work/'native.txt').read_text(errors='replace')
    if '# opt_design' not in log or 'ERROR:' in log.split('# opt_design')[0]:
        raise ValueError('Full receiver checkpoint has not completed')
    with ZipFile(work/'linked-receiver.dcp') as data:
        if data.testzip() is not None: raise ValueError('Damaged linked receiver')
    files=[*manifest['files'],'vivado/qc267_full.tcl','vivado/internal-clock.xdc']
    logs=['production.json','native.txt','linked-utilization.rpt','linked-hierarchy.rpt']
    record=dict(source='Vivado 2019.1 complete receiver link, native hierarchy before opt_design',
        production_sha256=identity,resources=utilization(work/'linked-utilization.rpt'),
        linked_checkpoint_sha256=digest(work/'linked-receiver.dcp'),routed=False,qualifies_release=False)
    publish('wp2-qc267-linked-'+identity[:12],work,files,logs,record)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work',type=Path);archive(parser.parse_args().work)
