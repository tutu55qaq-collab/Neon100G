"""Shared staging for native 2019.1 tool runs, including Windows Unicode project paths."""
import hashlib
import os
from pathlib import Path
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
