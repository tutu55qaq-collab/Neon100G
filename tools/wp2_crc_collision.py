"""Exercise a CRC-undetected application error through actual product decoding and frame release."""
import argparse
import subprocess
import zlib

from common import digest, stage
from wp2_compare import build
from wp2_hardware import publish
from wp2_payload import BASE, K, SIZE, PAYLOAD_RTL, RECEIVER_RTL, simulate_cases


def records():
    result = []
    for sequence in range(3):
        payload = bytes((29 * j + (j >> 5) + 17 * sequence) & 255 for j in range(3524))
        body = (BASE + sequence).to_bytes(8, "big") + payload
        result.append(body + zlib.crc32(body).to_bytes(4, "big"))
    return result


def encode(records, model, binary, env):
    stream = b"".join(records)
    (model / "information.bin").write_bytes(bytes((stream[i // 8] >> (7 - i % 8)) & 1 for i in range(K)))
    subprocess.run([str(binary), "--encode-word"], cwd=model, env=env, check=True)
    word = (model / "encoded.bin").read_bytes()
    if len(word) != 65536 or max(word) > 1:
        raise ValueError("Incomplete product codeword")
    return word


def read_port(work, reference, groups):
    payloads = [[] for _ in groups]
    pending = [bytearray() for _ in groups]
    decisions = [[] for _ in groups]
    words = [[] for _ in groups]
    for line in (work / "collision-port.txt").read_text().splitlines():
        kind, group_text, *fields = line.split()
        group = int(group_text)
        if kind == "W":
            words[group].append([int(value) for value in fields])
        elif kind == "D":
            decisions[group].append(int(fields[0], 2))
        elif kind == "P":
            last, enables, value = fields
            keep = int(enables, 16)
            data = int(value, 16).to_bytes(64, "little")
            pending[group].extend(byte for i, byte in enumerate(data) if keep & (1 << i))
            if int(last):
                payloads[group].append(bytes(pending[group]))
                pending[group].clear()
        else:
            raise ValueError("Unexpected receiver capture event")
    out = []
    for index, name in enumerate(groups):
        if pending[index] or [len(payload) for payload in payloads[index]] != [3524, 3524]:
            raise ValueError("Incomplete application transfers")
        if decisions[index] != [7, 7] or len(words[index]) != 1 or words[index][0][2] != 1:
            raise ValueError("Expected two accepted frames from one valid word")
        errors = [sum((a ^ b).bit_count() for a, b in zip(frame[8:-4], actual))
                  for frame, actual in zip(reference, payloads[index])]
        errors_expected = [0, 0] if index == 0 else [15, 0]
        if errors != errors_expected:
            raise ValueError(f"{name}: received {errors}, expected {errors_expected}")
        iterations, replayed, _ = words[index][0]
        if iterations != (4 if index == 2 else 0) or bool(replayed) != (index == 2):
            raise ValueError(f"{name}: unexpected decode path {words[index]}")
        out.append({"case": name, "iterations": iterations, "channel_repair": bool(replayed),
                    "delivered_frames": 2, "rejected_frames": 0, "delivered_bits": 2 * 3524 * 8,
                    "crc_misses": sum(value != 0 for value in errors), "delivered_bit_errors_by_frame": errors})
    return out


def main(paired):
    names = ["clean control", "valid alternate product word", "alternate word with a correctable 4x4 pattern"]
    sources, model, env, binary = build()
    files = [*RECEIVER_RTL, *PAYLOAD_RTL, "sim/tb_fec_payload.sv", "sim/tb_fec_crc_collision.sv",
             "tools/wp2_crc_collision.py", "tools/wp2_payload.py", *sources]
    name = "wp2-paired-crc-collision-xsim" if paired else "wp2-crc-collision-xsim"
    if paired:
        files += ["rtl/fec_paired_payload.sv", "rtl/fec_paired_receiver.sv"]
    work = stage(name, files)
    if any(digest(model / src) != digest(work / src) for src in sources):
        raise ValueError("Encoder source changed between builds")
    reference = records()
    alt_first = bytearray(reference[0])
    for i, mask in enumerate(bytes.fromhex("41 06 71 db 01")):
        alt_first[24 + i] ^= mask
    if zlib.crc32(alt_first[:-4]) != int.from_bytes(reference[0][-4:], "big"):
        raise ValueError("Directed burst must preserve the original CRC")
    alternate = [bytes(alt_first), *reference[1:]]
    original_word = encode(reference, model, binary, env)
    alternate_word = encode(alternate, model, binary, env)
    disturbed = bytearray(alternate_word)
    for r in range(4):
        for c in range(4):
            disturbed[(33 + 11 * r) * 256 + 42 + 13 * c] ^= 1
    (work / "transmitted-records.bin").write_bytes(b"".join(reference))
    (work / "alternate-records.bin").write_bytes(b"".join(alternate))
    cases, distances = [], []
    for word, expected in ((original_word, reference), (alternate_word, alternate), (disturbed, alternate)):
        rows = []
        for start in range(0, len(word), 256):
            section = word[start:start + 256]
            soft = "".join("9" if bit else "7" for bit in reversed(section))
            rows.append((1, soft, "0"))
        cases.append((0, 0, BASE, rows, [(7, frame) for frame in expected[:2]]))
        distances.append(sum(a != b for a, b in zip(word, original_word)))
    bench = "tb_fec_paired_crc_collision" if paired else "tb_fec_crc_collision"
    counters = simulate_cases(work, files, cases, bench)
    measured = read_port(work, reference[:2], names)
    for row, distance in zip(measured, distances):
        row["channel_hard_flips_relative_to_transmitter"] = distance
    out = {"source": "Directed Vivado 2019.1 XSim from signed LLR to captured payload bytes; excluded from AWGN",
           "top": "neon_fec_paired_receiver" if paired else "neon_fec_receiver",
           "frames_per_word_checked": 2, "record_bytes": SIZE, "coded_bits_per_word": 65536,
           "original_and_alternate_first_frame_crc_hex": reference[0][-4:].hex(),
           "nominal_channel_llr_magnitude": 7, "cases": measured, "native_counters": counters}
    publish(name, work, files,
            ["payload-input.txt", "transmitted-records.bin", "alternate-records.bin", "collision-port.txt",
             "compile.txt", "elab.txt", "sim.txt"], out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paired", action="store_true", help="Exercise the two-row output and locally verified repair")
    main(parser.parse_args().paired)
