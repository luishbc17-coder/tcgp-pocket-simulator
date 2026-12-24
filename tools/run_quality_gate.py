"""Single entrypoint for active Phase 5 verification.

Historical stage workflows remain available until the consolidated gate is
validated; do not confuse a passing workflow with a competitive improvement.
"""
import argparse
import subprocess
import sys

CHECKS = {
    "unit": [sys.executable, "-m", "unittest", "test_pilot_v0921", "test_stage26_mobility_scenarios", "test_stage32_tactical_activation", "-v"],
    "speed": [sys.executable, "tools/benchmark_stage22_phase4_cumulative.py"],
    "competitive-control": [sys.executable, "tools/benchmark_stage23_competitive.py"],
}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checks", nargs="+", choices=tuple(CHECKS), default=list(CHECKS))
    args=parser.parse_args()
    for name in args.checks:
        print(f"=== {name} ===",flush=True)
        subprocess.run(CHECKS[name],check=True)
    print("All requested checks passed.",flush=True)

if __name__=="__main__":
    main()
