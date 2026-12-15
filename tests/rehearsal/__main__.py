"""Run the fictional exercise in a disposable database and print the checks."""

import argparse
import json

from .workflow import run


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(run(), indent=2, allow_nan=False))
