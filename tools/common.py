"""Shared staging for native 2019.1 tool runs, including Windows Unicode project paths."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BIN = Path(os.environ.get("VIVADO_BIN", "C:/Xilinx/Vivado/2019.1/bin"))

GROUP_RTL = ["rtl/"+name+".sv" for name in ("block_window","complex_mul","fde32_group","fft",
                                             "output_quantizer","sample_quota","td7_group")]
MIXED_RTL = ["rtl/"+name+".sv" for name in ("block_window","complex_mul","dsp_complex","mixed_fft",
                                             "mixed_group","output_quantizer","td7_group")]

def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_plan(path, record, *, sort_keys=False):
    """Publish a complete deterministic plan when simultaneous native runs share it."""
    encoded=(json.dumps(record,indent=2,sort_keys=sort_keys)+"\n").encode()
    if path.is_file() and path.read_bytes()==encoded:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as pending:
        pending.write(encoded)
    scratch=Path(pending.name)
    try:
        scratch.replace(path)
    except PermissionError:
        if not path.is_file() or path.read_bytes()!=encoded:
            raise
    finally:
        scratch.unlink(missing_ok=True)

def stage(name, files):
    work = Path(tempfile.mkdtemp(prefix=f"neon100g-{name}-"))
    for file in files:
        target = work / file
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / file, target)
    print(f"{name} native work {work}", flush=True)
    return work

def run_tool(bin_dir, program, arguments, work, log_name):
    executable = bin_dir / (program + (".bat" if os.name == "nt" else ""))
    log = work / log_name
    with log.open("wb") as stream:
        result = subprocess.run([str(executable), *arguments], cwd=work, stdout=stream,
                                stderr=subprocess.STDOUT)
    if result.returncode:
        tail = log.read_text(errors="replace").splitlines()[-18:]
        raise RuntimeError(f"{program} exited {result.returncode} in {work}\n" + "\n".join(tail))


def run_synthesis(work,tcl,arguments):
    """Retry a fresh batch synthesis when the installed Windows Tcl reader fails transiently."""
    attempts=[]
    for number in range(1,4):
        try:
            run_tool(DEFAULT_BIN,'vivado',['-mode','batch','-nolog','-nojournal','-source',tcl,'-tclargs',*arguments],work,'native.txt')
            return attempts
        except RuntimeError:
            log=work/'native.txt'
            match=re.search(r'''couldn't read file "([^"]+\.tcl)"''',log.read_text(errors='replace'))
            if not match or not Path(match[1]).is_file() or number==3: raise
            # A Vivado helper on Windows can retain a read handle after the
            # batch process exits. Preserve the failed log without renaming
            # the open file; the next invocation reopens it for writing.
            saved=f'native-attempt-{number}.txt';shutil.copyfile(log,work/saved);attempts.append(saved)
