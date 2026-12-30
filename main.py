#!/usr/bin/env python3
"""Sandbox entrypoint: hand the bind receipt to the scorer, byte for byte."""

import os
import shutil
import sys


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = ["/bot/PREDICTED.json", os.path.join(here, "PREDICTED.json")]
    source = next((path for path in candidates if os.path.exists(path)), candidates[0])
    out_dir = "/output" if os.path.isdir("/output") else os.path.join(here, "output")
    os.makedirs(out_dir, exist_ok=True)
    shutil.copyfile(source, os.path.join(out_dir, "PREDICTED.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
