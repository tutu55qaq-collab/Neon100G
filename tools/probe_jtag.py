"""Enumerate JTAG devices using an isolated local hw_server. This only reads the chain."""
import argparse
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]

def probe(bin_dir):
    win = os.name == "nt"
    suffix = ".bat" if win else ""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="neon100g-jtag-") as stage:
        with open(Path(stage) / "server.txt", "wb") as server_log:
            server = subprocess.Popen(
                [str(bin_dir / ("hw_server" + suffix)), f"-stcp:127.0.0.1:{port}", "-p0", "-I90"],
                cwd=stage, stdout=server_log, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if win else 0)
            try:
                for _ in range(80):
                    if server.poll() is not None:
                        raise RuntimeError("The dedicated hardware server exited before enumeration")
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                            break
                    except OSError:
                        time.sleep(0.15)
                else:
                    raise RuntimeError("The dedicated hardware server did not listen")
                import shutil
                shutil.copyfile(ROOT / "tools" / "identify.tcl", Path(stage) / "identify.tcl")
                run = subprocess.run([str(bin_dir / ("vivado" + suffix)), "-mode", "batch",
                                      "-nolog", "-nojournal", "-source", "identify.tcl",
                                      "-tclargs", f"127.0.0.1:{port}"], cwd=stage, timeout=100,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     errors="replace")
                if run.returncode:
                    raise RuntimeError(run.stdout[-2000:])
                count = re.search(r"^NEON_TARGETS (\d+)\s*$", run.stdout, re.M)
                if not count:
                    raise ValueError("Vivado did not report the JTAG target count")
                return {"source": "digital bench, read-only JTAG enumeration", "tool": "Vivado 2019.1",
                        "jtag_targets": int(count[1]),
                        "devices": re.findall(r"^NEON_DEVICE (\S+)", run.stdout, re.M)}
            finally:
                if server.poll() is None:
                    if win:
                        subprocess.run(["taskkill", "/T", "/F", "/PID", str(server.pid)],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    else:
                        server.terminate()
                server.wait(timeout=15)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, default=Path("C:/Xilinx/Vivado/2019.1/bin"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = json.dumps(probe(args.bin), indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result, encoding="utf-8")
    print(result, end="")
