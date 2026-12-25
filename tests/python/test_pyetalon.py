"""
test_pyetalon.py: Comprehensive test suite for the pyetalon Python bindings and CLI.

Copyright (c) 2026 Aneesh Krishna. All rights reserved.
Distributed under the MIT License.
"""

import subprocess
import sys
from pathlib import Path

# Add bindings/python to sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "bindings" / "python"))

from pyetalon.core import (
    EtalonStatus,
    ModulationFormat,
    FecType,
    SignalState,
    ProtectionMode,
    has_native_lib,
)
from pyetalon.gn_model import (
    FiberSpan,
    OpticalAmplifier,
    evaluate_lightpath,
    compute_nli,
)
from pyetalon.otn import (
    OtnFrame,
    FEC_OFFSET,
    FRAME_COLS,
    FRAME_ROWS,
    compute_bip8,
    rs255_239_encode,
    rs255_239_decode,
)
from pyetalon.protection import (
    ProtectionPair,
    trigger_failover,
    benchmark_failover_latency,
)
from pyetalon.topology import (
    OpticalFiberLink,
    OpticalNode,
    OpticalTopology,
    load_standard_topology,
)

def test_native_library_loaded():
    assert has_native_lib(), "libetalon native library must be compiled and loaded"

def test_bip8_parity():
    # One-hot powers of 2 XOR to 0xFF
    data1 = bytes([0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80])
    assert compute_bip8(data1) == 0xFF

    # Duplicate pairs XOR to 0x00
    data2 = bytes([0xAA, 0x55, 0xAA, 0x55])
    assert compute_bip8(data2) == 0x00

def test_rs255_239_codeword():
    codeword = bytearray(255)
    for i in range(239):
        codeword[i] = (i * 3 + 7) & 0xFF
    rs255_239_encode(codeword)
    assert any(b != 0 for b in codeword[239:255]), "Parity bytes must be populated"

    # Inject 3 byte errors
    codeword[10] ^= 0x55
    codeword[50] ^= 0xAA
    codeword[120] ^= 0x33

    ok, errors_corrected = rs255_239_decode(codeword)
    assert ok, "RS(255, 239) must correct up to 8 symbol errors"
    assert errors_corrected == 3, f"Expected 3 errors corrected, got {errors_corrected}"

def test_otn_frame_fec():
    frame = OtnFrame(frame_index=42)
    payload = b"ETALON_TEST_PAYLOAD_" * 200
    frame.set_payload(payload)
    frame.encode_fec()
    assert frame.fec_encoded

    # Corrupt two bytes in different rows
    frame.raw_data[100] ^= 0x01
    frame.raw_data[5000] ^= 0x02

    ok, errors_corrected = frame.decode_fec()
    assert ok, "16-way interleaved FEC must correct injected errors"
    assert errors_corrected == 2

def test_otn_payload_replacement():
    frame = OtnFrame()
    capacity = FEC_OFFSET - 16
    frame.set_payload(b"X" * (capacity * FRAME_ROWS))
    frame.encode_fec()
    overhead = [frame.raw_data[row * FRAME_COLS:row * FRAME_COLS + 16] for row in range(FRAME_ROWS)]
    parity = [frame.raw_data[row * FRAME_COLS + FEC_OFFSET:(row + 1) * FRAME_COLS]
              for row in range(FRAME_ROWS)]
    for replacement in (b"A" * capacity + b"YZ", b"", b"Z" * (capacity * FRAME_ROWS + 1)):
        frame.set_payload(replacement)
        payload = b"".join(frame.raw_data[row * FRAME_COLS + 16:row * FRAME_COLS + FEC_OFFSET]
                           for row in range(FRAME_ROWS))
        assert payload == replacement[:capacity * FRAME_ROWS].ljust(capacity * FRAME_ROWS, b"\0")
        for row in range(FRAME_ROWS):
            offset = row * FRAME_COLS
            assert frame.raw_data[offset:offset + 16] == overhead[row]
            assert frame.raw_data[offset + FEC_OFFSET:offset + FRAME_COLS] == parity[row]

def test_gn_model_evaluation():
    spans = [FiberSpan(length_km=80.0, loss_db_per_km=0.20) for _ in range(5)]
    amplifiers = [OpticalAmplifier(gain_db=16.0, noise_figure_db=4.5) for _ in range(5)]

    metrics = evaluate_lightpath(
        spans=spans,
        amplifiers=amplifiers,
        launch_power_dbm=0.0,
        symbol_rate_baud=64e9,
        modulation=ModulationFormat.DP_16QAM,
        fec=FecType.SOFT_DECISION_15,
    )

    assert metrics.snr_db > 20.0, f"Expected SNR > 20 dB, got {metrics.snr_db}"
    assert metrics.fec_margin_db > 0.0, "Expected positive FEC operating margin"
    assert metrics.feasible, "5x80km lightpath must be feasible under 16-QAM and 15% SD-FEC"

def test_lightpath_explicit_carrier_contract():
    import math
    from unittest.mock import patch
    spans, amps = [FiberSpan()], [OpticalAmplifier()]
    low = evaluate_lightpath(spans, amps, carrier_freq_hz=180e12)
    high = evaluate_lightpath(spans, amps, carrier_freq_hz=200e12)
    assert low.carrier_freq_hz == 180e12 and high.carrier_freq_hz == 200e12
    assert math.isclose(low.ase_noise_power_w/high.ase_noise_power_w, .9, rel_tol=1e-12)
    assert low.nli_noise_power_w != high.nli_noise_power_w
    from types import SimpleNamespace
    from pyetalon.core import get_lib
    lib = get_lib()
    legacy = SimpleNamespace(etalon_evaluate_lightpath=lib.etalon_evaluate_lightpath,
                             etalon_gn_compute_nli=lib.etalon_gn_compute_nli)
    with patch("pyetalon.gn_model.get_lib", return_value=legacy):
        replay = evaluate_lightpath(spans, amps, carrier_freq_hz=180e12)
        assert replay.carrier_freq_hz == 180e12
        assert replay.ase_noise_power_w > 0
    with patch("pyetalon.gn_model.has_native_lib", return_value=False):
        low = evaluate_lightpath(spans, amps, carrier_freq_hz=180e12)
        high = evaluate_lightpath(spans, amps, carrier_freq_hz=200e12)
        assert math.isclose(low.ase_noise_power_w/high.ase_noise_power_w, .9, rel_tol=1e-12)
        assert low.nli_noise_power_w != high.nli_noise_power_w
        no_ase = evaluate_lightpath(spans, [OpticalAmplifier(ase_enabled=False)])
        assert no_ase.ase_noise_power_w == 0.0
    for invalid in (0.0, float("nan"), float("inf")):
        try:
            evaluate_lightpath(spans, amps, carrier_freq_hz=invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid carrier accepted")
    for invalid_spans, invalid_amps in (([], []), (spans, [])):
        try:
            evaluate_lightpath(invalid_spans, invalid_amps)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid span count accepted")


def test_protection_switching():
    pair = ProtectionPair(service_id=202, primary_path_id=10, backup_path_id=20)
    assert pair.primary_active

    ok, latency_us = trigger_failover(pair, SignalState.LOSS_OF_SIGNAL)
    assert ok
    assert not pair.primary_active
    assert pair.switch_count == 1
    assert latency_us < 50000.0, f"Failover latency must be < 50ms, got {latency_us / 1000.0} ms"

def test_fallback_does_not_switch_on_healthy_or_degraded_signal():
    from unittest.mock import patch

    for signal in (SignalState.HEALTHY, SignalState.DEGRADED):
        pair = ProtectionPair(101, 10, 20, failover_latency_us=12.0, switch_count=2)
        with patch("pyetalon.protection.has_native_lib", return_value=False):
            ok, latency_us = trigger_failover(pair, signal)
        assert ok
        assert pair.primary_active
        assert pair.switch_count == 2
        assert latency_us == pair.failover_latency_us == 12.0


def test_failover_p99_uses_nearest_rank_without_rounding_up():
    from unittest.mock import patch
    from pyetalon.protection import benchmark_failover_latency

    for count, expected in ((1, 1), (99, 99), (100, 99), (200, 198)):
        measured = [(True, float(i)) for i in range(count, 0, -1)]
        with patch("pyetalon.protection.trigger_failover", side_effect=measured):
            stats = benchmark_failover_latency(count)
        assert stats["p99_latency_us"] == expected, (count, stats)
        assert stats["max_latency_us"] == count, (count, stats)


def test_topologies_loading():
    usnet = load_standard_topology("usnet")
    assert usnet.node_count == 24
    assert usnet.link_count == 28
    assert usnet.total_fiber_km > 20000.0

    tokyo = load_standard_topology("tokyo")
    assert tokyo.node_count == 16
    assert tokyo.link_count == 32

def test_cli_execution():
    cli_path = REPO_ROOT / "bin" / "etalon-cli"
    # Test status
    res = subprocess.run([sys.executable, str(cli_path), "status"], capture_output=True, text=True)
    assert res.returncode == 0
    assert "ETALON OPTICAL TRANSPORT NETWORK ENGINE" in res.stdout

    # Test gn-sim
    res = subprocess.run([sys.executable, str(cli_path), "gn-sim", "--spans", "3"], capture_output=True, text=True)
    assert res.returncode == 0
    assert "Generalized OSNR" in res.stdout

    # Nonphysical or non-finite inputs must not emit a simulation report.
    for option, value in (
        ("--span-length", "-1"), ("--span-length", "nan"),
        ("--baud-rate", "0"), ("--baud-rate", "inf"),
        ("--launch-power", "inf"), ("--noise-figure", "nan"),
    ):
        invalid = subprocess.run(
            [sys.executable, str(cli_path), "gn-sim", "--spans", "2", option, value],
            capture_output=True, text=True,
        )
        assert invalid.returncode == 2, (option, value, invalid.stdout, invalid.stderr)
        assert option in invalid.stderr and "Traceback" not in invalid.stderr
        assert "Feasibility Status" not in invalid.stdout

    # Test failover-bench
    res = subprocess.run([sys.executable, str(cli_path), "failover-bench", "--iterations", "50"], capture_output=True, text=True)
    assert res.returncode == 0
    assert "Simulated 50ms target:" in res.stdout and "PASS" in res.stdout
    assert "does not measure live hardware or establish an SLA" in res.stdout
    assert "GUARANTEE" not in res.stdout

def test_link_replacement_keeps_adjacency_in_sync():
    topology = OpticalTopology(name="Three-node test")
    for node_id in (1, 2, 3):
        topology.add_node(OpticalNode(node_id, str(node_id)))
    topology.add_link(OpticalFiberLink(8, 1, 2, 10))
    topology.add_link(OpticalFiberLink(8, 1, 3, 11))
    assert topology.adjacency[1] == [8], topology.adjacency
    topology.add_link(OpticalFiberLink(8, 2, 3, 12))
    assert topology.adjacency == {1: [], 2: [8], 3: []}, topology.adjacency
    assert topology.links[8].src_node == 2
    assert topology.link_count == 1
    assert topology.total_fiber_km == 12
    for src, dst in ((9, 3), (2, 9)):
        try:
            topology.add_link(OpticalFiberLink(8, src, dst, 13))
        except ValueError as error:
            assert "unknown endpoint" in str(error)
        else:
            raise AssertionError("unknown endpoint was accepted")
        assert topology.adjacency == {1: [], 2: [8], 3: []}
        assert topology.links[8].distance_km == 12


def test_heatmap_shows_model_slots_not_synthetic_occupancy():
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "bin" / "etalon-cli"), "heatmap", "--topology", "core"],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr
    rows = [line.split("|") for line in result.stdout.splitlines() if "| Node " in line]
    assert len(rows) == 8
    for row in rows:
        assert row[-2].strip() == "0.0%", row
        assert row[-1].strip() == "[" + "." * 40 + "]", row


def test_heatmap_bins_include_the_last_slot_and_report_exact_percentage():
    from argparse import Namespace
    from contextlib import redirect_stdout
    from io import StringIO
    from unittest.mock import patch

    from pyetalon.cli import cmd_heatmap

    topology = OpticalTopology("Occupied fixture")
    topology.add_node(OpticalNode(node_id=1, name="Near"))
    topology.add_node(OpticalNode(node_id=2, name="Far"))
    topology.add_link(OpticalFiberLink(
        link_id=1, src_node=1, dst_node=2, distance_km=90.0,
        spectrum_slots=[True] + [False] * 78 + [True],
    ))
    output = StringIO()
    with patch("pyetalon.cli.load_standard_topology", return_value=topology), redirect_stdout(output):
        cmd_heatmap(Namespace(topology="core"))
    row, = [line.split("|") for line in output.getvalue().splitlines() if "| Node " in line]
    assert row[-2].strip() == "2.5%", row
    assert row[-1].strip() == "[#" + "." * 38 + "#]", row


if __name__ == "__main__":
    test_fallback_does_not_switch_on_healthy_or_degraded_signal()
    test_failover_p99_uses_nearest_rank_without_rounding_up()
    print("[PASS] test_failover_p99_uses_nearest_rank_without_rounding_up")
    test_link_replacement_keeps_adjacency_in_sync()
    print("[PASS] test_link_replacement_keeps_adjacency_in_sync")
    test_native_library_loaded()
    print("[PASS] test_native_library_loaded")
    test_bip8_parity()
    print("[PASS] test_bip8_parity")
    test_rs255_239_codeword()
    print("[PASS] test_rs255_239_codeword")
    test_otn_frame_fec()
    print("[PASS] test_otn_frame_fec")
    test_otn_payload_replacement()
    print("[PASS] test_otn_payload_replacement")
    test_gn_model_evaluation()
    print("[PASS] test_gn_model_evaluation")
    test_lightpath_explicit_carrier_contract()
    print("[PASS] test_lightpath_explicit_carrier_contract")
    test_protection_switching()
    print("[PASS] test_protection_switching")
    test_topologies_loading()
    print("[PASS] test_topologies_loading")
    test_cli_execution()
    print("[PASS] test_cli_execution")
    test_heatmap_shows_model_slots_not_synthetic_occupancy()
    print("[PASS] test_heatmap_shows_model_slots_not_synthetic_occupancy")
    test_heatmap_bins_include_the_last_slot_and_report_exact_percentage()
    print("[PASS] test_heatmap_bins_include_the_last_slot_and_report_exact_percentage")
    print("ALL PYTHON TESTS PASSED.")
