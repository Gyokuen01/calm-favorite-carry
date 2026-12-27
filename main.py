"""Sandbox entrypoint: copy the bind receipt to /output, nothing else.

The live bot (bot.py) runs outside the sandbox on the entrant machine.
This file must stay deterministic and offline so two runs are identical.
"""

import os
import shutil


def main() -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    source = os.path.join(here, "PREDICTED.json")
    os.makedirs("/output", exist_ok=True)
    shutil.copyfile(source, "/output/PREDICTED.json")


if __name__ == "__main__":
    main()
