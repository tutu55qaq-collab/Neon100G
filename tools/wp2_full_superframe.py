"""Check every coded word and every committed byte in one continuously offered LLR superframe."""
import json
from common import ROOT, digest, stage
from wp2_hardware import publish
from wp2_payload import BASE, SIZE, PAYLOAD_RTL, RECEIVER_RTL, simulate_cases


def main():
    name = "wp2-full-superframe-xsim"
    files = [*RECEIVER_RTL, *PAYLOAD_RTL, "rtl/fec_paired_payload.sv", "rtl/fec_paired_receiver.sv",
             "sim/tb_fec_payload.sv", "sim/tb_fec_full_superframe.sv", "tools/wp2_payload.py", "tools/wp2_full_superframe.py"]
    work = stage(name, files)
    parent = "wp2-paired-payload-xsim"
    manifest = ROOT / "results" / (parent + ".json")
    upstream = json.loads(manifest.read_bytes())
    archive = ROOT / "build" / parent
    for filename in ("superframe-codewords.bin", "superframe-records.bin"):
        if digest(archive / filename) != upstream["evidence_sha256"][filename]:
            raise ValueError("Altered independent transmitted superframe")
    coded = bytearray((archive / "superframe-codewords.bin").read_bytes())
    reference = (archive / "superframe-records.bin").read_bytes()
    if len(coded) != 255 * 8192 or len(reference) != 512 * SIZE:
        raise ValueError("Incomplete superframe")
    # Full-strength errors in the first word and the last word carrying actual record bits.
    for word in (0, 253):
        for i in range(4):
            for j in range(4):
                bit = word * 65536 + 256 * (33 + 11 * i) + 42 + 13 * j
                coded[bit // 8] ^= 1 << (bit % 8)
    signs = ["".join("9" if value & (1 << bit) else "7" for bit in reversed(range(8))) for value in range(256)]
    rows = [(1, "".join(signs[b] for b in reversed(coded[i:i + 32])), "0") for i in range(0, len(coded), 32)]
    frames = [(7, reference[i:i + SIZE]) for i in range(0, len(reference), SIZE)]
    case = (0, 0, BASE, rows, frames)
    counts = simulate_cases(work, files, [case], "tb_fec_full_superframe")[0]
    log = (work / "sim.txt").read_text(errors="replace")
    if "NEON_FULL_SUPERFRAME words=255 four_rounds=2" not in log:
        raise ValueError("The native receiver did not check all product words")
    if counts["bytes"] != 512 * 3524 or counts["rejected"] or counts["out_stalls"]:
        raise ValueError("Incomplete application transfer")
    result = {"source": "Vivado 2019.1 native XSim from original LLRs to the two-row full receiver application port",
              "independent_transmitter_manifest_sha256": digest(manifest), "coded_bits": 255 * 65536,
              "llr_magnitude": 7, "injected_hard_errors": 32, "four_round_word_indices": [0, 253],
              "verified_decoded_words": 255, "clean_bypass_words": 253, "native_counters": counts,
              "application_bits_compared": counts["bytes"] * 8, "application_bit_errors": 0,
              "nominal_gbps_for_this_mixed_iteration_population": counts["bytes"] * 8 * .3125 / counts["ticks"]}
    publish(name, work, files, ["payload-input.txt", "compile.txt", "elab.txt", "sim.txt"], result)


if __name__ == "__main__":
    main()
