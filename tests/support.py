"""Shared test setup: the skill's scripts on the import path, kicad-cli found, a scratch folder per test."""

from collections.abc import Callable
from contextlib import redirect_stdout
from io import StringIO
from os import environ
from pathlib import Path
from shutil import which
from sys import path as import_path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

REPOSITORY = Path(__file__).resolve().parent.parent
SCRIPTS = REPOSITORY / "hardware-review" / "scripts"
import_path.insert(0, str(SCRIPTS))
import_path.insert(0, str(Path(__file__).resolve().parent))

# run.sh exports KICAD_CLI; otherwise look on the PATH, as the scripts do.
KICAD_CLI = environ.get("KICAD_CLI") or which("kicad-cli") or ""
environ.setdefault("KICAD_CLI", KICAD_CLI or "kicad-cli")
needs_kicad_cli = skipUnless(KICAD_CLI and Path(KICAD_CLI).exists(), "kicad-cli not found")
needs_pdftoppm = skipUnless(which("pdftoppm"), "pdftoppm not found")


def captured(function: Callable, *arguments, **keywords) -> str:
    """What a function prints."""
    output = StringIO()
    with redirect_stdout(output):
        function(*arguments, **keywords)
    return output.getvalue()


class ScratchTestCase(TestCase):
    def setUp(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.scratch = Path(folder.name)
