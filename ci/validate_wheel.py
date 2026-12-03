"""Inspect the actual wheel, not a renamed filename. Run in its build environment."""
import argparse
from email.parser import BytesParser
import hashlib
import json
import os
from pathlib import Path
import sys
import tomllib
import zipfile

from packaging.requirements import Requirement
from packaging.utils import parse_wheel_filename


def inspect_wheel(path, python, torch, cuda, project):
    name, version, build, tags = parse_wheel_filename(path.name)
    tag = "cp" + python.replace(".", "")
    expected_tag = f"{tag}-{tag}-linux_x86_64"
    assert name == project["name"] and str(version) == project["version"]
    assert not build and {str(t) for t in tags} == {expected_tag}
    prefix = f"nvdiffrast-{version}.dist-info/"
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
        metadata = BytesParser().parsebytes(archive.read(prefix + "METADATA"))
        wheel = BytesParser().parsebytes(archive.read(prefix + "WHEEL"))
        assert metadata["Name"] == name and metadata["Version"] == str(version)
        assert metadata["Requires-Python"] == project["requires-python"]
        requirements = [Requirement(r) for r in metadata.get_all("Requires-Dist", [])]
        assert sorted(str(r) for r in requirements) == sorted(["numpy", f"torch=={torch}"])
        assert wheel["Root-Is-Purelib"] == "false"
        assert wheel.get_all("Tag") == [expected_tag]
        extensions = [n for n in archive.namelist() if n.startswith("_nvdiffrast_c.") and n.endswith(".so")]
        assert len(extensions) == 1 and f"cpython-{python.replace('.', '')}-" in extensions[0]
        assert not any(n.startswith(("torch/", "venv/", ".venv/")) for n in archive.namelist())
        print(path.name, "\n", metadata, "\n", wheel)
    return {
        "filename": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "version": str(version), "python": python, "torch": torch, "cuda_toolkit": cuda,
        "platform": "linux_x86_64", "tag": expected_tag,
        "torch_cuda_arch_list": os.environ.get("TORCH_CUDA_ARCH_LIST"),
        "build_python_executable": sys.executable,
        "validation": "Wheel metadata inspected; see CI logs for clean-install CPU import results. GPU validation is separate.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    parser.add_argument("--write-manifest", action="store_true")
    args = parser.parse_args()
    project = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text())["project"]
    wheels = list(args.dist.glob("*.whl"))
    assert len(wheels) == 1, f"Expected one wheel, found {wheels}"
    result = inspect_wheel(wheels[0], os.environ["BUILD_PYTHON"], os.environ["NVDIFFRAST_BUILD_TORCH"], os.environ["BUILD_CUDA"], project)
    if args.write_manifest:
        wheels[0].with_suffix(".stack.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
