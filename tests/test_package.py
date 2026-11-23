"""The built wheel and sdist carry the font licenses next to the fonts."""

import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LICENSES = ("OFL-Fraunces.txt", "OFL-SourceSans3.md")


def test_font_licenses_sit_next_to_the_fonts():
    fonts = ROOT / "src" / "memoryforge" / "static" / "fonts"
    for name in LICENSES:
        assert "SIL OPEN FONT LICENSE Version 1.1" in (fonts / name).read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not installed")
def test_wheel_and_sdist_contain_the_font_licenses(tmp_path):
    subprocess.run(["uv", "build", "-q", "-o", str(tmp_path), str(ROOT)], check=True)
    wheel = next(tmp_path.glob("*.whl"))
    sdist = next(tmp_path.glob("*.tar.gz"))
    with zipfile.ZipFile(wheel) as archive:
        wheel_names = archive.namelist()
        metadata = next(name for name in wheel_names if name.endswith(".dist-info/METADATA"))
        lines = archive.read(metadata).decode().splitlines()
    with tarfile.open(sdist) as archive:
        sdist_names = archive.getnames()
    for name in LICENSES:
        assert f"memoryforge/static/fonts/{name}" in wheel_names
        assert any(item.endswith(f"src/memoryforge/static/fonts/{name}") for item in sdist_names)
    requires = [line for line in lines if line.startswith("Requires-Dist:")]
    fastembed = [line for line in requires if "fastembed" in line]
    assert fastembed and all("extra == 'embed'" in line for line in fastembed)
