"""Fail-closed regression for the hosted Space dependency environment."""

from __future__ import annotations

import hashlib
from pathlib import Path
import re
import unittest

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - hosted contract runs on Python 3.11
    tomllib = None


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "space-ci.yml"
RETIRED_HF_DEPLOY_WORKFLOW = ROOT / ".github" / "workflows" / "hf-deploy.yml"
README = ROOT / "README.md"
COMMAND_LAB_ROUTE = "https://szlholdings-szl-command-lab.hf.space/api/yarqa"
CI_LOCK = ROOT / ".github" / "requirements" / "space-ci.lock"
PRODUCTION_LOCK = ROOT / "space" / "requirements.lock"
PRODUCTION_REQUIREMENTS = ROOT / "space" / "requirements.txt"
DOCKERFILE = ROOT / "space" / "Dockerfile"
PYPROJECT = ROOT / "pyproject.toml"
SPACE_APP = ROOT / "space" / "app.py"
PACKAGE_INIT = ROOT / "yarqa" / "__init__.py"
STEP_NAME = "Install, attest, and test the locked graph"
EXPECTED_RUN_SHA256 = "55d8ff97f70aa40d2bf56d0e2fb9c9d08ab94523f0106d1599a19cbb1fdd533a"
EXPECTED_WORKFLOW_SHA256 = "375dbc7230b5b79531356219d7cadd39679284ef74a3784e15b30e81e7973f14"
EXPECTED_DOCKERFILE_SHA256 = "1181cf43c9f2ab490b83e810b11f00f770e86c3189c8844d3038ffbbfcea0d70"

PACKAGE_INSTALL = re.compile(
    r"(?ix)(?<![A-Za-z0-9_.-])(?:"
    r"(?:[A-Za-z0-9_.$/{}/-]+/)?pip(?:3(?:\.\d+)?)?"
    r"|(?:[A-Za-z0-9_.$/{}/-]+/)?python(?:3(?:\.\d+)?)?\s+-m\s+pip"
    r"|(?:[A-Za-z0-9_.$/{}/-]+/)?python(?:3(?:\.\d+)?)?\s+-m\s+ensurepip"
    r"|uv(?:\s+pip)?"
    r"|pipx"
    r"|poetry"
    r"|pdm"
    r"|rye"
    r"|pixi"
    r"|easy_install"
    r"|conda"
    r"|mamba"
    r")\b[^\n#]*\b(?:install|add|sync|upgrade)\b"
)
LOCK_ENTRY = re.compile(
    r"(?m)^([A-Za-z0-9_.-]+)(?:\[[^\]]+\])?==([^\s\\]+)\s*\\?\n"
)
LOCK_HASH = re.compile(r"--hash=sha256:([0-9a-f]{64})")


def _canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _lock_entries(path: Path) -> dict[str, tuple[str, frozenset[str]]]:
    text = path.read_text(encoding="utf-8")
    matches = list(LOCK_ENTRY.finditer(text))
    if not matches:
        raise AssertionError(f"no exact requirements found in {path}")
    entries: dict[str, tuple[str, frozenset[str]]] = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        hashes = frozenset(LOCK_HASH.findall(text[match.start() : end]))
        if not hashes:
            raise AssertionError(f"unhashed requirement {match.group(1)!r} in {path}")
        name = _canonical(match.group(1))
        if name in entries:
            raise AssertionError(f"duplicate requirement {name!r} in {path}")
        entries[name] = (match.group(2), hashes)
    return entries


def _extract_run_block(workflow: str) -> tuple[str, str]:
    marker = f"      - name: {STEP_NAME}\n        run: |\n"
    if workflow.count(marker) != 1:
        raise AssertionError(f"expected exactly one {STEP_NAME!r} step")
    start = workflow.index(marker)
    body_start = start + len(marker)
    lines = workflow[body_start:].splitlines(keepends=True)
    body_lines: list[str] = []
    for line in lines:
        if line.startswith("      - name:") or (
            line and not line.startswith(" ") and line.strip()
        ):
            break
        body_lines.append(line)
    body = "".join(body_lines).rstrip("\n") + "\n"
    without = workflow[:start] + workflow[body_start + len("".join(body_lines)) :]
    return body, without


def dependency_contract_errors(workflow: str) -> list[str]:
    errors: list[str] = []
    workflow_digest = hashlib.sha256(workflow.encode("utf-8")).hexdigest()
    if workflow_digest != EXPECTED_WORKFLOW_SHA256:
        errors.append("workflow bytes drifted")
    try:
        body, outside = _extract_run_block(workflow)
    except AssertionError as exc:
        return [str(exc)]

    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    if digest != EXPECTED_RUN_SHA256:
        errors.append("locked install/test run block drifted")

    for match in PACKAGE_INSTALL.finditer(outside):
        errors.append(f"package-manager command outside locked step: {match.group(0)!r}")
    return errors


class SpaceCiDependencyContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.workflow = WORKFLOW.read_text(encoding="utf-8")

    def assert_rejected(self, workflow: str, fragment: str) -> None:
        errors = dependency_contract_errors(workflow)
        self.assertTrue(
            any(fragment in error for error in errors),
            f"expected {fragment!r}; got {errors!r}",
        )

    def test_repository_workflow_satisfies_contract(self) -> None:
        self.assertEqual([], dependency_contract_errors(self.workflow))

    def test_environment_attestation_excludes_checkout_metadata(self) -> None:
        body, _ = _extract_run_block(self.workflow)
        self.assertEqual(1, body.count(".ci-venv/bin/python -I - <<'PY'"))

    def test_serving_process_cannot_shadow_the_installed_distribution(self) -> None:
        app_source = SPACE_APP.read_text(encoding="utf-8")
        self.assertNotIn("sys.path.insert", app_source)
        self.assertEqual(
            1,
            app_source.count(
                '_REPO == Path("/app") and _YARQA_PACKAGE_SOURCE != '
                '"installed-distribution"'
            ),
        )
        self.assertEqual(
            2,
            self.workflow.count(
                'body.get("yarqa_package_source") == "installed-distribution"'
            ),
        )

    @unittest.skipIf(tomllib is None, "TOML contract requires Python 3.11+")
    def test_package_metadata_runtime_and_workflow_versions_match(self) -> None:
        assert tomllib is not None
        project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
        package_source = PACKAGE_INIT.read_text(encoding="utf-8")
        match = re.search(r'(?m)^__version__ = "([0-9]+\.[0-9]+\.[0-9]+)"$', package_source)
        self.assertIsNotNone(match)
        assert match is not None
        version = match.group(1)
        self.assertEqual("0.5.0", version)
        self.assertEqual(version, project["project"]["version"])
        self.assertEqual(
            1,
            SPACE_APP.read_text(encoding="utf-8").count(
                "FastAPI(title=\"yarqa Space\", version=yarqa.__version__)"
            ),
        )
        self.assertEqual(
            2,
            self.workflow.count(f'expected["yarqa"] = "{version}"'),
        )

    def test_rejects_alternate_package_installs(self) -> None:
        marker = "  container-contract:\n"
        variants = (
            "      - name: Unhashed pip3\n        run: pip3 install requests\n\n",
            "      - name: Option before install\n        run: python -m pip --disable-pip-version-check install requests\n\n",
            "      - name: Unhashed uv\n        run: uv pip install requests\n\n",
            "      - name: Absolute pip\n        run: /usr/bin/pip3 install requests\n\n",
            "      - name: Shell indirection\n        run: sh -c 'pip install requests'\n\n",
            "      - name: Executable alias\n        run: ${PYTHON} -m pip install requests\n\n",
            "      - name: Unlocked uv sync\n        run: uv sync\n\n",
            "      - name: Unlocked pipx\n        run: pipx install requests\n\n",
            "      - name: Unlocked Poetry\n        run: poetry install\n\n",
            "      - name: Unlocked PDM\n        run: pdm sync\n\n",
            "      - name: Bootstrap ambient pip\n        run: python -m ensurepip --upgrade\n\n",
        )
        for variant in variants:
            with self.subTest(variant=variant):
                unsafe = self.workflow.replace(marker, variant + marker, 1)
                self.assertNotEqual(unsafe, self.workflow)
                self.assert_rejected(unsafe, "outside locked step")

    def test_rejects_any_other_workflow_drift(self) -> None:
        unsafe = self.workflow.replace("timeout-minutes: 10", "timeout-minutes: 11", 1)
        self.assertNotEqual(unsafe, self.workflow)
        self.assert_rejected(unsafe, "workflow bytes drifted")

    def test_rejects_locked_step_mutation(self) -> None:
        unsafe = self.workflow.replace(
            "          .ci-venv/bin/python -m pip check\n",
            "          .ci-venv/bin/python -m pip check\n"
            "          .ci-venv/bin/python -m pip install requests\n",
            1,
        )
        self.assertNotEqual(unsafe, self.workflow)
        self.assert_rejected(unsafe, "run block drifted")

    def test_rejects_missing_environment_attestation(self) -> None:
        unsafe = self.workflow.replace(
            "          from importlib.metadata import distributions\n",
            "",
            1,
        )
        self.assertNotEqual(unsafe, self.workflow)
        self.assert_rejected(unsafe, "run block drifted")

    def test_ci_lock_is_hashed_and_contains_the_exact_production_graph(self) -> None:
        production = _lock_entries(PRODUCTION_LOCK)
        ci = _lock_entries(CI_LOCK)
        self.assertTrue(production)
        self.assertTrue(ci)
        for name, requirement in production.items():
            self.assertIn(name, ci)
            self.assertEqual(requirement, ci[name], name)

        expected_versions = {
            "fastapi": "0.165.0",
            "httpx": "0.29.0",
            "pip": "26.3.1",
            "pytest": "9.2.0",
            "setuptools": "84.2.1",
            "uvicorn": "0.54.0",
            "wheel": "0.48.0",
        }
        self.assertEqual(
            expected_versions,
            {name: ci[name][0] for name in expected_versions},
        )

    @unittest.skipIf(tomllib is None, "TOML contract requires Python 3.11+")
    def test_project_declares_the_exact_ci_build_toolchain(self) -> None:
        assert tomllib is not None
        project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
        self.assertEqual(
            ["setuptools==84.2.1", "wheel==0.48.0"],
            project["build-system"]["requires"],
        )
        declared_test_extra = project["project"]["optional-dependencies"]["test"]
        self.assertEqual(
            [f"httpx=={_lock_entries(CI_LOCK)['httpx'][0]}"],
            [entry for entry in declared_test_extra if re.match(r"(?i)^httpx(?:\s|[<>=!~;\[]|$)", entry)],
            "HTTPX test extra must uniquely match the hashed Space CI lock",
        )
        test_extra = set(declared_test_extra)
        self.assertTrue(
            {
                "httpx==0.29.0",
                "pip==26.3.1",
                "pytest==9.2.0",
                "setuptools==84.2.1",
                "wheel==0.48.0",
            }.issubset(test_extra)
        )

    def test_production_build_uses_the_same_exact_hashed_toolchain(self) -> None:
        production = _lock_entries(PRODUCTION_LOCK)
        expected_build_tools = {
            "pip": "26.3.1",
            "setuptools": "84.2.1",
            "wheel": "0.48.0",
        }
        self.assertEqual(
            expected_build_tools,
            {name: production[name][0] for name in expected_build_tools},
        )
        declared = {
            line.strip()
            for line in PRODUCTION_REQUIREMENTS.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        }
        self.assertTrue(
            {f"{name}=={version}" for name, version in expected_build_tools.items()}
            .issubset(declared)
        )

        dockerfile = DOCKERFILE.read_text(encoding="utf-8")
        self.assertEqual(
            EXPECTED_DOCKERFILE_SHA256,
            hashlib.sha256(dockerfile.encode("utf-8")).hexdigest(),
        )
        for fragment in (
            "--require-hashes --force-reinstall -r space/requirements.lock",
            "--no-deps --no-build-isolation .",
            "python -m pip check",
            "PYTHONDONTWRITEBYTECODE=1",
        ):
            self.assertEqual(1, dockerfile.count(fragment), fragment)
        self.assertNotIn("--no-build-isolation -e .", dockerfile)
        self.assertNotIn("chown -R yarqa:yarqa /app", dockerfile)

    def test_space_has_exactly_one_committed_writer(self) -> None:
        self.assertFalse(RETIRED_HF_DEPLOY_WORKFLOW.exists())

        publisher_workflows = []
        for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
            text = path.read_text(encoding="utf-8")
            if "hf-repo: SZLHOLDINGS/yarqa" in text:
                publisher_workflows.append(path.name)
        self.assertEqual(["hf-space.yml"], publisher_workflows)

        readme = " ".join(README.read_text(encoding="utf-8").split())
        self.assertIn(COMMAND_LAB_ROUTE, readme)
        self.assertIn("its only writer is `.github/workflows/hf-space.yml`", readme.lower())


if __name__ == "__main__":
    unittest.main()
