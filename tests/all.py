"""Every test in this folder, for tests/run.sh: python3 tests/all.py [unittest options]."""

from pathlib import Path
from sys import argv
from sys import path as import_path
from unittest import main

here = str(Path(__file__).resolve().parent)
import_path.insert(0, here)
main(module=None, argv=[argv[0], "discover", "--start-directory", here, *argv[1:]])
