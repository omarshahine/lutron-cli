"""Offline regression tests for release preparation, never publication."""

import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def workflow_step(workflow, name):
    text = (ROOT / ".github/workflows" / workflow).read_text()
    block = text.split(f"      - name: {name}\n", 1)[1].split("\n      - name:", 1)[0]
    return textwrap.dedent(block.split("        run: |\n", 1)[1])


MANIFESTS = [
    "pyproject.toml",
    "openclaw/package.json",
    "openclaw/openclaw.plugin.json",
    ".claude-plugin/plugin.json",
    "marketplace.json",
]


@pytest.mark.skipif(
    sys.version_info < (3, 11), reason="Version script requires tomllib (Python 3.11+)"
)
@pytest.mark.parametrize("manifest", MANIFESTS)
@pytest.mark.parametrize("version", ["", None, 123, "one\ntwo", "1.0\n", "   "])
def test_version_check_rejects_invalid_versions(tmp_path, manifest, version):
    (tmp_path / "scripts").mkdir()
    shutil.copy(ROOT / "scripts/check-versions.sh", tmp_path / "scripts")
    for name in MANIFESTS:
        value = version if name == manifest else "1.0"
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        if name.endswith(".toml"):
            path.write_text(
                "[project]\nversion = " + json.dumps(value if value is not None else "") + "\n"
            )
        else:
            data = {"version": value}
            path.write_text(json.dumps({"plugins": [data]} if name == "marketplace.json" else data))
    result = subprocess.run(
        ["bash", "scripts/check-versions.sh"], cwd=tmp_path, capture_output=True, text=True
    )
    assert result.returncode != 0
    assert manifest in result.stderr


def test_changelog_delimiter_does_not_collide(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "EOF",
        ],
        cwd=tmp_path,
        check=True,
    )
    output = tmp_path / "output"
    result = subprocess.run(
        [
            "bash",
            "-c",
            workflow_step("publish-clawhub.yml", "Extract changelog from tag annotation"),
        ],
        cwd=tmp_path,
        env={**os.environ, "GITHUB_OUTPUT": str(output), "TAG_NAME": "v-test"},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    lines = output.read_text().splitlines()
    delimiter = lines[0].split("<<", 1)[1]
    assert lines[-1] == delimiter
    assert delimiter not in lines[1:-1]
    assert lines[1:-1] == ["EOF"]


@pytest.mark.parametrize(
    "gap",
    [
        "",
        "\n",
        "  # Source checksum\n",
        '  version "1"\n',
        '\n  # Source metadata\n  version "1"\n\n',
    ],
)
@pytest.mark.parametrize("kind", ["valid", "missing", "duplicate"])
def test_formula_updates_only_matching_source_pair(tmp_path, kind, gap):
    tap = tmp_path / "tap"
    tap.mkdir()
    source = '  url "https://github.com/example/project/archive/refs/tags/v1.tar.gz"\n'
    source += gap
    source += '  sha256 "' + "a" * 64 + '"\n'
    resource = '  resource "dependency" do\n    url "https://example.invalid/dependency.tar.gz"\n'
    resource += '    sha256 "' + "b" * 64 + '"\n  end\n'
    original = resource + source * {"valid": 1, "missing": 0, "duplicate": 2}[kind]
    formula = tap / "formula.rb"
    formula.write_text(original)
    script = workflow_step("publish-homebrew.yml", "Update formula")
    script = script.replace(
        "${{ steps.meta.outputs.tarball }}", "https://example.invalid/new.tar.gz"
    )
    script = script.replace("${{ steps.meta.outputs.sha256 }}", "c" * 64)
    script = script.replace("${{ steps.meta.outputs.version }}", "2")
    result = subprocess.run(
        ["bash", "-c", script],
        cwd=tmp_path,
        env={**os.environ, "FORMULA_PATH": "formula.rb", "GITHUB_REPOSITORY": "example/project"},
        capture_output=True,
        text=True,
    )
    if kind == "valid":
        assert result.returncode == 0, result.stderr
        assert formula.read_text() == resource + source.replace(
            "https://github.com/example/project/archive/refs/tags/v1.tar.gz",
            "https://example.invalid/new.tar.gz",
        ).replace("a" * 64, "c" * 64).replace('version "1"', 'version "2"')
    else:
        assert result.returncode != 0
        assert formula.read_text() == original


def test_version_check_explains_missing_tomllib(tmp_path):
    # Simulate Python 3.10 on every CI interpreter without an extra runtime.
    (tmp_path / "sitecustomize.py").write_text('import sys\nsys.modules["tomllib"] = None\n')
    result = subprocess.run(
        ["bash", str(ROOT / "scripts/check-versions.sh")],
        env={**os.environ, "PYTHONPATH": str(tmp_path)},
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "Python 3.11 or newer" in result.stderr
    assert "Traceback" not in result.stderr
    assert result.stdout == ""
