#!/usr/bin/env python3
"""Sandbox entrypoint: copy the bind receipt to /output/PREDICTED.json.

The live trading bot (bot.py) runs on the entrant's own machine; the
sandbox program only publishes PREDICTED.json, byte-identical on
every run, so make.fun can read the bound agent's signed window.
"""

import os
import shutil


def main():
    source = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PREDICTED.json")
    os.makedirs("/output", exist_ok=True)
    shutil.copyfile(source, "/output/PREDICTED.json")


if __name__ == "__main__":
    main()
