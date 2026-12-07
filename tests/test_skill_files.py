"""The files people install: the skill folder, the plugin marketplace that serves it, and what the repo must not hold.

Standard library only, so it runs without KiCad.
"""

from json import loads
from pathlib import Path
from re import findall, fullmatch
from subprocess import run
from unittest import SkipTest, TestCase

REPOSITORY = Path(__file__).resolve().parent.parent
SKILL = REPOSITORY / "hardware-review"
# The frontmatter keys the Agent Skills format allows.
ALLOWED_KEYS = {"name", "description", "license", "allowed-tools", "metadata", "compatibility"}


def frontmatter(text: str) -> dict[str, str]:
    """Top-level `key: value` lines between the opening and closing `---`."""
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return {}
    fields = {}
    for line in lines[1:lines.index("---", 1)]:
        if line and not line[0].isspace() and ":" in line:
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip()
    return fields


def tracked_files() -> list[str]:
    listing = run(["git", "-C", str(REPOSITORY), "ls-files", "-s"], capture_output=True, text=True)
    if listing.returncode:
        raise SkipTest(f"git cannot list the repository: {listing.stderr.strip()}")
    return listing.stdout.splitlines()


class SkillTest(TestCase):
    def setUp(self) -> None:
        self.text = (SKILL / "SKILL.md").read_text()
        self.fields = frontmatter(self.text)

    def test_frontmatter(self) -> None:
        self.assertTrue(self.fields, "SKILL.md must start with --- frontmatter ---")
        self.assertLessEqual(set(self.fields), ALLOWED_KEYS)
        name = self.fields.get("name", "")
        self.assertEqual(name, SKILL.name, "the name must match the skill's folder")
        self.assertTrue(fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) and len(name) <= 64, name)
        description = self.fields.get("description", "")
        self.assertTrue(description, "no description")
        self.assertLessEqual(len(description), 1024)
        self.assertNotRegex(description, r"[<>]")

    def test_length(self) -> None:
        self.assertLess(len(self.text.splitlines()), 500, "keep SKILL.md under 500 lines; move detail to references/")

    def test_references_exist_and_are_used(self) -> None:
        documents = [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]
        named = {name for document in documents for name in findall(r"references/([\w.-]+\.md)", document.read_text())}
        present = {path.name for path in (SKILL / "references").glob("*.md")}
        self.assertEqual(named - present, set(), "named but missing")
        self.assertEqual(present - named, set(), "never named, so never read")

    def test_scripts_exist_and_are_used(self) -> None:
        documents = [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]
        text = "\n".join(document.read_text() for document in documents)
        named = set(findall(r"\b([a-z_]+\.py)\b", text))
        present = {path.name for path in (SKILL / "scripts").glob("*.py")}
        self.assertEqual(named - present, set(), "named but missing")
        helpers = {"copper_graph.py"}  # imported by the others, not run on its own
        self.assertEqual(present - named - helpers, set(), "never named, so never run")

    def test_python_scripts_compile(self) -> None:
        for path in (SKILL / "scripts").glob("*.py"):
            compile(path.read_text(), str(path), "exec")


class RepositoryTest(TestCase):
    def test_run_sh_is_executable_in_git(self) -> None:
        """An install from the repo gets git's file modes: run.sh must be committed executable."""
        modes = {line.split("\t")[1]: line.split()[0] for line in tracked_files()}
        for path in ("hardware-review/scripts/run.sh", "tests/run.sh"):
            if path in modes:
                self.assertEqual(modes[path], "100755", f"{path}: git update-index --chmod=+x {path}")
            self.assertTrue((REPOSITORY / path).stat().st_mode & 0o111, f"{path} is not executable")

    def test_no_board_data_or_build_files(self) -> None:
        """Real boards, eval cases and their results stay out of the repo (CLAUDE.md); so do build leftovers."""
        paths = [line.split("\t")[1] for line in tracked_files()]
        forbidden = (r"(evals|[^/]*-workspace)/.*|.*__pycache__/.*|.*\.pyc|.*-backups/.*"
                     r"|.*\.(kicad_pcb|kicad_sch|kicad_pro|kicad_prl|kicad_dru|gbr|drl|zip)")
        self.assertEqual([path for path in paths if fullmatch(forbidden, path)], [])


class LicenseTest(TestCase):
    def test_license_is_stated_the_same_everywhere(self) -> None:
        self.assertIn("GNU GENERAL PUBLIC LICENSE", (REPOSITORY / "LICENSE").read_text()[:200])
        marketplace = loads((REPOSITORY / ".claude-plugin" / "marketplace.json").read_text())
        self.assertEqual(frontmatter((SKILL / "SKILL.md").read_text()).get("license"), "GPL-3.0-or-later")
        self.assertEqual([plugin.get("license") for plugin in marketplace["plugins"]], ["GPL-3.0-or-later"])


class MarketplaceTest(TestCase):
    def setUp(self) -> None:
        self.marketplace = loads((REPOSITORY / ".claude-plugin" / "marketplace.json").read_text())

    def test_plugins_point_at_the_skill(self) -> None:
        self.assertTrue(fullmatch(r"[a-z0-9][a-z0-9._-]*", self.marketplace["name"]))
        self.assertTrue(self.marketplace["owner"]["name"])
        plugins = self.marketplace["plugins"]
        self.assertEqual([plugin["name"] for plugin in plugins], [SKILL.name])
        for plugin in plugins:
            root = REPOSITORY / plugin["source"]
            self.assertTrue(root.is_dir(), plugin["source"])
            self.assertTrue(plugin.get("description"))
            for folder in plugin["skills"]:
                self.assertTrue(folder.startswith("./"), folder)
                self.assertTrue((root / folder / "SKILL.md").is_file(), folder)

    def test_readme_install_commands_match(self) -> None:
        readme = (REPOSITORY / "README.md").read_text()
        self.assertIn("plugin marketplace add far-north-tech/claude-plugins", readme)
        self.assertIn(f"plugin install {SKILL.name}@far-north-tech", readme)
        self.assertIn(f"plugin install {SKILL.name}@{self.marketplace['name']}", readme)
