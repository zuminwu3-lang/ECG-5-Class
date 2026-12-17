"""Host link for the STM32 mixed JSON-command/binary-waveform protocol."""
from __future__ import annotations

import json
import struct
import time

import numpy as np

from .ito_ecgsyn import LEAD_NAMES, validate_single_label_mask
from .profile import GeneratorProfile

FRAME_SIZE = 39
SYNC = b"\xAA\x55"


class GeneratorProtocolError(RuntimeError):
    pass


def crc16_ccitt(data: bytes) -> int:
    crc = 0xFFFF
    for value in data:
        crc ^= value << 8
        for _ in range(8):
            crc = ((crc << 1) ^ (0x1021 if crc & 0x8000 else 0)) & 0xFFFF
    return crc


class STM32GeneratorLink:
    def __init__(self, transport, *, timeout: float = 5.0, profile_version: int = 0):
        self.transport = transport
        self.timeout = timeout
        self.sequence = 0
        self.profile_version = profile_version

    def _write_line(self, command: str) -> None:
        payload = (command + "\r\n").encode("ascii")
        if self.transport.write(payload) != len(payload):
            raise GeneratorProtocolError("串口命令未完整发送。")
        self.transport.flush()

    def _json_line(self, expected: str, sequence: int | None = None, timeout: float | None = None):
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        while time.monotonic() < deadline:
            raw = self.transport.readline()
            if not raw:
                continue
            try:
                message = json.loads(raw.decode("ascii"))
            except (UnicodeDecodeError, ValueError):
                continue
            if not isinstance(message, dict):
                continue
            if sequence is not None and message.get("seq") != sequence:
                continue
            if message.get("type") == "error":
                raise GeneratorProtocolError(f"芯片返回错误：{message.get('code', 'unknown')}")
            if message.get("type") == expected:
                return message
        raise GeneratorProtocolError(f"等待芯片 {expected} 超时。")

    def handshake(self):
        self._write_line("$P")
        hello = self._json_line("hello")
        if (hello.get("protocol") != 1 or hello.get("ready") is not True
                or "ito_generate" not in hello.get("capabilities", [])):
            raise GeneratorProtocolError("当前固件不是心电分类与伊藤发生一体化固件。")
        generator = hello.get("generator", {})
        if generator.get("rate_hz") != 100 or generator.get("leads") != 12:
            raise GeneratorProtocolError("芯片发生器采样契约不匹配。")
        self.profile_version = generator.get("profile_version", 0)
        return hello

    def _read_exact(self, size: int, deadline: float) -> bytes:
        chunks = bytearray()
        while len(chunks) < size and time.monotonic() < deadline:
            part = self.transport.read(size - len(chunks))
            if part:
                chunks.extend(part)
        if len(chunks) != size:
            raise GeneratorProtocolError("接收心电二进制帧超时。")
        return bytes(chunks)

    def _read_frame(self, deadline: float, sequence: int, index: int, label_mask: int) -> np.ndarray:
        sync = self._read_exact(2, deadline)
        while sync != SYNC:
            sync = sync[-1:] + self._read_exact(1, deadline)
        frame = sync + self._read_exact(FRAME_SIZE - 2, deadline)
        received_crc = struct.unpack_from("<H", frame, 37)[0]
        if crc16_ccitt(frame[:37]) != received_crc:
            raise GeneratorProtocolError(f"第{index}个采样帧CRC错误。")
        version, kind, seq, sample_index, _mask = struct.unpack_from("<BBIIB", frame, 2)
        if version != 1 or kind != 1 or seq != sequence or sample_index != index:
            raise GeneratorProtocolError("心电帧版本、序号或采样位置错误。")
        if _mask != label_mask:
            raise GeneratorProtocolError("芯片返回的波形类别与指定分类不一致。")
        return np.asarray(struct.unpack_from("<12h", frame, 13), dtype=np.float32) / 1000.0

    def generate(self, label_mask: int, *, heart_rate_bpm: int = 72,
                 duration_s: int = 10, seed: int = 1, noise: float = 0.12,
                 progress=None, profile: GeneratorProfile = GeneratorProfile()) -> np.ndarray:
        label_mask = validate_single_label_mask(label_mask)
        if not 0 <= noise <= 1:
            raise ValueError("noise must be in [0, 1].")
        if not isinstance(profile, GeneratorProfile):
            raise ValueError("Invalid parameter profile")
        if not profile.is_default and self.profile_version != 1:
            raise GeneratorProtocolError("当前固件不支持优化参数。请更新本次固件，或选择电脑本地模拟；没有偷偷改用默认参数。")
        self.sequence = (self.sequence + 1) & 0x7FFFFFFF
        sequence = self.sequence
        permille = int(round(noise * 1000))
        suffix = "" if profile.is_default else "," + ",".join(format(v, ".9g") for v in profile.values)
        self._write_line(f"$G,{sequence},{int(label_mask)},{int(heart_rate_bpm)},"
                         f"{int(duration_s)},{int(seed) & 0xFFFFFFFF},{permille}{suffix}")
        start = self._json_line("generation_started", sequence)
        if not profile.is_default:
            echoed = np.asarray(start.get("profile_values", []), dtype=float)
            if echoed.shape != (8,) or not np.allclose(echoed, profile.values, atol=1e-6, rtol=0):
                raise GeneratorProtocolError("芯片未确认请求的优化参数。")
        count = int(start.get("samples", 0))
        if count != duration_s * 100 or start.get("frame_bytes") != FRAME_SIZE:
            raise GeneratorProtocolError("芯片返回的发生任务长度无效。")
        result = np.empty((12, count), dtype=np.float32)
        deadline = time.monotonic() + max(self.timeout, duration_s + 5.0)
        for index in range(count):
            result[:, index] = self._read_frame(deadline, sequence, index, label_mask)
            if progress and (index + 1 == count or (index + 1) % 10 == 0):
                progress((index + 1) / count)
        done = self._json_line("generation_done", sequence, timeout=self.timeout)
        if done.get("samples") != count:
            raise GeneratorProtocolError("芯片完成消息的采样数不匹配。")
        return result

    def selftest(self, label_mask: int, *, heart_rate_bpm: int = 72,
                 seed: int = 1, noise: float = 0.12) -> dict:
        """Run the generator-to-classifier path entirely on the STM32."""
        label_mask = validate_single_label_mask(label_mask)
        if not 0 <= noise <= 1:
            raise ValueError("noise must be in [0, 1].")
        self.sequence = (self.sequence + 1) & 0x7FFFFFFF
        sequence = self.sequence
        permille = int(round(noise * 1000))
        self._write_line(f"$V,{sequence},{int(label_mask)},{int(heart_rate_bpm)},"
                         f"{int(seed) & 0xFFFFFFFF},{permille}")
        started = self._json_line("selftest_started", sequence)
        if started.get("samples") != 1000:
            raise GeneratorProtocolError("芯片返回的闭环自检长度无效。")
        result = self._json_line("selftest_result", sequence, timeout=max(self.timeout, 15.0))
        if result.get("target_mask") != int(label_mask):
            raise GeneratorProtocolError("芯片闭环自检的目标标签不匹配。")
        probabilities = result.get("probabilities")
        if (not isinstance(probabilities, list) or len(probabilities) != 5
                or not all(isinstance(value, (int, float)) for value in probabilities)):
            raise GeneratorProtocolError("芯片闭环自检概率格式无效。")
        from src.inference.classification import select_class
        try:
            decision = select_class(probabilities)
        except ValueError as error:
            raise GeneratorProtocolError(str(error)) from error
        if result.get("decision") == "argmax" and result.get("predicted_mask") != decision["mask"]:
            raise GeneratorProtocolError("芯片自检分类与概率不一致。")
        result["wire_predicted_mask"] = result["predicted_mask"]
        result.update(decision)
        result["predicted_mask"] = decision["mask"]
        result["target_detected"] = result["exact_match"] = decision["mask"] == label_mask
        return result

    def stop(self):
        self.sequence = (self.sequence + 1) & 0x7FFFFFFF
        self._write_line(f"$S,{self.sequence}")
        return self._json_line("stopped", self.sequence)


__all__ = ["STM32GeneratorLink", "GeneratorProtocolError", "crc16_ccitt", "LEAD_NAMES"]
