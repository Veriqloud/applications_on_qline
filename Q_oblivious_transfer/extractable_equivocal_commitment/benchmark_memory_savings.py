#!/usr/bin/env python3
import tracemalloc
import numpy as np

from eec import (
    ComH,
    ComH_old,
    ComH_opt,
    OpenH,
    OpenH_old,
    OpenH_opt,
)


def measure_memory(func, *args, **kwargs):
    tracemalloc.start()
    res = func(*args, **kwargs)
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return res, peak / (1024 * 1024)


def format_mb(mb):
    return f"{mb:.2f} MB"


def benchmark_memory_savings():
    print("\n" + "=" * 80)
    print("MEMORY EFFICIENCY BENCHMARK: List-Based Optimizations")
    print("=" * 80)

    # Use small default test sizes to keep smoke test fast. You can increase them for real benchmarking.
    test_cases = [
        (5, 1000, "Small: 5 keys × 1K bits"),
        (10, 20000, "Medium: 10 keys × 20K bits"),
        (10, 70000, "Large: 10 keys × 70K bits"),
    ]

    for num_keys, bits_per_key, desc in test_cases:
        print(f"\n{desc}")
        print("-" * 80)
        b_dict = {f"key_{i}": [j % 2 for j in range(bits_per_key)] for i in range(num_keys)}
        b_array = np.array([j % 2 for j in range(bits_per_key)])
        total_bits = num_keys * bits_per_key
        print(f"Total bits: {total_bits:,} | Keys: {num_keys} | Bits/key: {bits_per_key:,}")

        _, mem_orig =  measure_memory(ComH_old, 64, b_dict)
        _, mem_opt = measure_memory(ComH, 64, b_dict)
        _, mem_opt_np = measure_memory(ComH_opt, 64, b_array)

        print(f"\nComH Memory:")
        print(f"  Original (dict): {format_mb(mem_orig):>12}")
        print(f"  Randomness-only (dict): {format_mb(mem_opt):>12}  ({(mem_orig-mem_opt)/mem_orig*100 if mem_orig>0 else 0:+.1f}%)")
        print(f"  NumPy-optimized: {format_mb(mem_opt_np):>12}  ({(mem_orig-mem_opt_np)/mem_orig*100 if mem_orig>0 else 0:+.1f}%)")


        # OpenH
        T = list(range(0, bits_per_key, 2))  # open half
        T_array = np.array(T)
        
        st_orig, coms_orig =  ComH_old(64, b_dict)
        _, mem_open_orig = measure_memory(OpenH_old, st_orig , T)

        st_opt, coms_opt = ComH(64, b_dict)
        _, mem_open_opt = measure_memory(OpenH, st_opt, b_dict, T)
        
        st_opt_np, coms_opt_np = ComH_opt(64, b_array)
        _, mem_open_opt_np = measure_memory(OpenH_opt, st_opt_np, b_array, T_array)

        print(f"\nOpenH Memory:")
        print(f"  Original (dict): {format_mb(mem_open_orig):>12}")
        print(f"  Optimized (dict): {format_mb(mem_open_opt):>12}  ({(mem_open_orig-mem_open_opt)/mem_open_orig*100 if mem_open_orig>0 else 0:+.1f}%)")
        print(f"  NumPy-optimized: {format_mb(mem_open_opt_np):>12}  ({(mem_open_orig-mem_open_opt_np)/mem_open_orig*100 if mem_open_orig>0 else 0:+.1f}%)")

        
        total_orig = mem_orig + mem_open_orig 
        total_opt = mem_opt + mem_open_opt
        total_opt_np = mem_opt_np + mem_open_opt_np
        print(f"\nTotal (approx):")
        print(f"  Original: {format_mb(total_orig):>12}")
        print(f"  Dict-optimized: {format_mb(total_opt):>12}  ({(total_orig-total_opt)/total_orig*100 if total_orig>0 else 0:+.1f}%)")
        print(f"  NumPy-optimized: {format_mb(total_opt_np):>12}  ({(total_orig-total_opt_np)/total_orig*100 if total_orig>0 else 0:+.1f}%)")

    print("\nDone.")

if __name__ == '__main__':
    benchmark_memory_savings()
