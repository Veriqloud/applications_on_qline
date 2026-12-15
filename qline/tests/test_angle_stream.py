import asyncio
import json
import random

import pytest

from qline.angle_stream import acquire_alice, acquire_bob

# Angle -> basis, and the bit (Alice) or flip (Bob) it carries; mirrors the Qline convention.
ALICE = {0: (0, 1), 1: (1, 0), 2: (0, 0), 3: (1, 1)}  # angle: (bit, basis)
BOB = {0: (0, 0), 1: (1, 1), 2: (0, 1), 3: (1, 0)}    # angle: (flip, basis)


def pack(angles):
    """Two Angles per byte, first Angle in the low nibble."""
    return bytes(a | (b << 4) for a, b in zip(angles[0::2], angles[1::2]))


def write_fake_stream(tmp_path, num_angles, qber, seed):
    """Write a correlated Alice/Bob Angle stream and the two path configs pointing at it."""
    rng = random.Random(seed)
    alice_angles = [rng.randrange(4) for _ in range(num_angles)]
    bob_angles = [rng.randrange(4) for _ in range(num_angles)]
    results = []
    for a, b in zip(alice_angles, bob_angles):
        alice_bit, alice_basis = ALICE[a]
        flip, bob_basis = BOB[b]
        if alice_basis == bob_basis:
            bob_bit = alice_bit ^ (rng.random() < qber)
        else:
            bob_bit = rng.randrange(2)
        results.append(bob_bit ^ flip)

    (tmp_path / "alice_angle").write_bytes(pack(alice_angles))
    (tmp_path / "bob_angle").write_bytes(pack(bob_angles))
    (tmp_path / "bob_result").write_bytes(bytes(results))

    socket_path = str(tmp_path / "gc.sock")
    alice_config = tmp_path / "alice.json"
    bob_config = tmp_path / "bob.json"
    alice_config.write_text(json.dumps({
        "angle": {"hwsim": str(tmp_path / "alice_angle")},
        "command": {"hwsim": socket_path},
    }))
    bob_config.write_text(json.dumps({
        "angle": {"hwsim": str(tmp_path / "bob_angle")},
        "result": {"hwsim": str(tmp_path / "bob_result")},
    }))
    return str(alice_config), str(bob_config), socket_path


async def run_with_fake_gc(socket_path, coro_fn):
    """Serve start/stop commands like GC does (echo 5 bytes) while running coro_fn."""
    commands = []

    async def handle(reader, writer):
        try:
            while True:
                command = await reader.readexactly(5)
                commands.append(command)
                writer.write(command)
                await writer.drain()
        except asyncio.IncompleteReadError:
            pass
        writer.close()

    server = await asyncio.start_unix_server(handle, path=socket_path)
    async with server:
        try:
            return await coro_fn(), commands
        except Exception as e:
            e.commands = commands
            raise


START = bytes([1, 0, 0, 0, 0])
STOP = bytes([1, 0, 0, 0, 1])


@pytest.mark.parametrize("qber", [0.0, 0.1])
def test_alice_and_bob_agree_where_bases_match(tmp_path, qber):
    num_batches, batch_size = 50, 100
    alice_config, bob_config, socket_path = write_fake_stream(tmp_path, 2 * num_batches * batch_size, qber, seed=1)

    (alice_bases, alice_bits), commands = asyncio.run(run_with_fake_gc(
        socket_path, lambda: acquire_alice("hwsim", alice_config, num_batches, batch_size)))
    bob_bases, bob_bits = acquire_bob("hwsim", bob_config, num_batches, batch_size)

    assert commands == [START, STOP]
    n = 2 * num_batches * batch_size
    assert len(alice_bases) == len(alice_bits) == len(bob_bases) == len(bob_bits) == n

    matching = [i for i in range(n) if alice_bases[i] == bob_bases[i]]
    assert 0.45 < len(matching) / n < 0.55
    errors = sum(alice_bits[i] != bob_bits[i] for i in matching) / len(matching)
    assert errors == pytest.approx(qber, abs=0.015)


def test_alice_short_read_raises_and_still_stops(tmp_path):
    alice_config, _, socket_path = write_fake_stream(tmp_path, 200, 0.0, seed=2)

    with pytest.raises(EOFError) as excinfo:
        asyncio.run(run_with_fake_gc(socket_path, lambda: acquire_alice("hwsim", alice_config, 2, 100)))

    assert excinfo.value.commands == [START, STOP]


def test_bob_short_read_raises(tmp_path):
    _, bob_config, _ = write_fake_stream(tmp_path, 200, 0.0, seed=3)

    with pytest.raises(EOFError):
        acquire_bob("hwsim", bob_config, 2, 100)


def test_alice_failed_start_raises(tmp_path):
    alice_config, _, _ = write_fake_stream(tmp_path, 200, 0.0, seed=4)  # no GC listening

    with pytest.raises(OSError):
        asyncio.run(acquire_alice("hwsim", alice_config, 1, 100))


def test_unknown_mode_raises(tmp_path):
    _, bob_config, _ = write_fake_stream(tmp_path, 200, 0.0, seed=5)

    with pytest.raises(ValueError):
        acquire_bob("test", bob_config, 1, 100)
