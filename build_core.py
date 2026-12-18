#!/usr/bin/env python3
"""Build the XFOIL Fortran core and place it in xfoil_studio/lib.

Usage:  python build_core.py [--debug] [--clean]

Needs CMake (>= 3.15) and a Fortran compiler (gfortran). On Windows use
MSYS2/MinGW-w64:  cmake -G "MinGW Makefiles" is selected automatically.
"""
import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(ROOT, "core")
BUILD = os.path.join(CORE, "build")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--debug", action="store_true", help="bounds checking and debug symbols")
    ap.add_argument("--clean", action="store_true", help="remove the build directory first")
    args = ap.parse_args()

    for tool in ("cmake", "gfortran"):
        if shutil.which(tool) is None:
            print(f"error: '{tool}' was not found on PATH", file=sys.stderr)
            return 1
    if args.clean and os.path.isdir(BUILD):
        shutil.rmtree(BUILD)

    cfg = ["cmake", "-S", CORE, "-B", BUILD, f"-DCMAKE_BUILD_TYPE={'Debug' if args.debug else 'Release'}"]
    if sys.platform == "win32" and not os.path.isdir(BUILD):
        cfg += ["-G", "MinGW Makefiles"]
    subprocess.check_call(cfg)
    subprocess.check_call(["cmake", "--build", BUILD, "--parallel"])
    print("\nXFOIL core built into", os.path.join(ROOT, "xfoil_studio", "lib"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
