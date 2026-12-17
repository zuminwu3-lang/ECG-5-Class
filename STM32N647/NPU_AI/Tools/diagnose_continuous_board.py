"""Run one physical-board continuous-generation protocol diagnostic."""
from __future__ import annotations

from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "PC"))

from ecg250_link import Link, load_package, open_serial  # noqa: E402


def main(port: str) -> None:
    manifest, _ = load_package()
    serial_port = open_serial(port)
    link = Link(serial_port, manifest)
    started = False
    try:
        identity = link.handshake()
        print("identity", identity.get("lcd_extension"), identity.get("generator_profile"))
        sample_id = link.start_stream(0, 75, 120, 1234)
        started = True
        print("stream_started", hex(sample_id))
        deadline = time.monotonic() + 11.0
        reads = 0
        while time.monotonic() < deadline:
            first, values = link.read_stream(1)
            reads += 1
            print("preview", reads, first, len(values))
            time.sleep(0.35)
        raw, record = link.snapshot_stream()
        print("snapshot", hex(record), raw.shape, float(raw.min()), float(raw.max()))
        result = link.predict(raw, None, record, readback=True, reuse_generated=True)
        print("classification", result["predicted_labels"], result["probabilities"])
    finally:
        if started:
            try:
                link.stop_stream()
                print("stream_stopped")
            except Exception as error:
                print("stop_failed", repr(error))
        serial_port.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: diagnose_continuous_board.py COMx")
    main(sys.argv[1])
