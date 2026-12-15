"""Angle stream: acquire Angles from GC and interpret them as bases and bits.

Alice's side switches the stream on and off; Bob's side only reads it.
Each call is one-shot: it acquires num_batches * batch_size bytes of Angles
(two Angles per byte) and returns two equally long lists, (bases, bits).
"""

import asyncio
import json
import logging
import time

MODES = ("hwsim", "real")

_START = bytes([0x1, 0x0, 0x0, 0x0, 0x0])
_STOP = bytes([0x1, 0x0, 0x0, 0x0, 0x1])
_COMMAND_TIMEOUT = 5.0

# Angle -> (bit, basis) for Alice, (flip, basis) for Bob.
_ALICE_MAPPING = {0: (0, 1), 1: (1, 0), 2: (0, 0), 3: (1, 1)}
_BOB_MAPPING = {0: (0, 0), 1: (1, 1), 2: (0, 1), 3: (1, 0)}


async def acquire_alice(mode, path_config, num_batches, batch_size):
    """Start the Angle stream, read Alice's Angles, stop it; return (bases, bits)."""
    angle_path, command_path = _load_paths(mode, path_config, "angle", "command")

    reader, writer = await asyncio.open_unix_connection(command_path)
    try:
        await _send_command(reader, writer, _START)
        logging.info("[angle_stream] Start command sent.")
        t0 = time.perf_counter()
        with open(angle_path, "rb") as f:
            angle_bytes = b"".join(_read_exactly(f, batch_size) for _ in range(num_batches))
        logging.info(f"[angle_stream] Read {len(angle_bytes)} angle bytes in {time.perf_counter() - t0:.2f} s")
    finally:
        try:
            await _send_command(reader, writer, _STOP)
            logging.info("[angle_stream] Stop command sent.")
        except (OSError, EOFError, asyncio.TimeoutError, asyncio.IncompleteReadError) as e:
            logging.warning(f"[angle_stream] Stop command failed: {e}")
        finally:
            writer.close()

    t0 = time.perf_counter()
    bits, bases = _interpret(angle_bytes, _ALICE_MAPPING)
    logging.info(f"[angle_stream] Interpreted {len(bases)} angles in {time.perf_counter() - t0:.2f} s")
    return bases, bits


def acquire_bob(mode, path_config, num_batches, batch_size):
    """Read Bob's Angles and Results; return (bases, bits)."""
    angle_path, result_path = _load_paths(mode, path_config, "angle", "result")

    t0 = time.perf_counter()
    angle_chunks, result_chunks = [], []
    with open(angle_path, "rb") as af, open(result_path, "rb") as rf:
        for _ in range(num_batches):
            result_chunks.append(_read_exactly(rf, 2 * batch_size))
            angle_chunks.append(_read_exactly(af, batch_size))
    logging.info(f"[angle_stream] Read {num_batches * batch_size} angle bytes in {time.perf_counter() - t0:.2f} s")

    t0 = time.perf_counter()
    flips, bases = _interpret(b"".join(angle_chunks), _BOB_MAPPING)
    results = b"".join(result_chunks)
    bits = [result ^ flip for result, flip in zip(results, flips)]
    logging.info(f"[angle_stream] Interpreted {len(bases)} angles in {time.perf_counter() - t0:.2f} s")
    return bases, bits


def _load_paths(mode, path_config, *names):
    if mode not in MODES:
        raise ValueError(f"Unknown mode: {mode!r}, expected one of {MODES}")
    with open(path_config, "r") as f:
        config = json.load(f)
    return [config[name][mode] for name in names]


async def _send_command(reader, writer, command):
    writer.write(command)
    await writer.drain()
    await asyncio.wait_for(reader.readexactly(len(command)), timeout=_COMMAND_TIMEOUT)


def _read_exactly(f, n):
    chunks = []
    remaining = n
    while remaining > 0:
        chunk = f.read(remaining)
        if not chunk:
            raise EOFError(f"Angle stream ended early: expected {n} bytes, got {n - remaining}")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _interpret(angle_bytes, mapping):
    """Unpack two Angles per byte (low nibble first) and map each to a pair of lists."""
    firsts, seconds = [], []
    for byte in angle_bytes:
        for angle in (byte & 0xF, byte >> 4):
            if angle not in mapping:
                logging.warning(f"[angle_stream] Angle value {angle} not in mapping.")
                a, b = 0, 0
            else:
                a, b = mapping[angle]
            firsts.append(a)
            seconds.append(b)
    return firsts, seconds
