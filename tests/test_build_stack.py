"""Packaging checks only: synthetic wheels and metadata, no CUDA compilation."""
from contextlib import redirect_stdout
from email.parser import BytesParser
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
import zipfile

from packaging.requirements import Requirement
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
from validate_wheel import inspect_wheel

ROOT = Path(__file__).resolve().parents[1]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]


class BuildStackTests(unittest.TestCase):
    def test_explicit_matrix(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/main.yml").read_text())
        builds = workflow["jobs"]["build-wheels"]["strategy"]["matrix"]["include"]
        self.assertEqual(len(builds), 2)
        self.assertEqual(
            [(b["python"], b["torch"], b["cuda"], b["arch"]) for b in builds],
            [("3.11", "2.5.1+cu124", "12.4", "8.0;8.6;8.9;9.0+PTX"),
             ("3.12", "2.12.1+cu130", "13.0", "8.6;8.9")],
        )
        self.assertEqual(builds[0]["image"], "nvidia/cuda:12.4.1-devel-ubuntu22.04")
        for build in builds:
            self.assertEqual(build["index"], "https://download.pytorch.org/whl/" + build["torch"].split("+")[1])

    def metadata(self, build_torch=None, installed_torch="2.5.1+cu124"):
        # Exercise real setuptools metadata processing. Stub only the CUDA/Torch
        # build objects: these tests cannot establish extension ABI correctness.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("pyproject.toml", "setup.py", "README.md"):
                shutil.copyfile(ROOT / name, root / name)
            (root / "nvdiffrast/torch").mkdir(parents=True)
            (root / "nvdiffrast/__init__.py").touch()
            (root / "nvdiffrast/torch/__init__.py").touch()
            (root / "metadata").mkdir()
            script = """
import sys, types
import setuptools
from setuptools.command.build_ext import build_ext
from setuptools.build_meta import prepare_metadata_for_build_wheel
torch = types.ModuleType('torch')
torch.__version__ = sys.argv[1]
extension = types.ModuleType('torch.utils.cpp_extension')
extension.BuildExtension = build_ext
extension.CUDAExtension = setuptools.Extension
sys.modules.update({'torch': torch, 'torch.utils': types.ModuleType('torch.utils'), 'torch.utils.cpp_extension': extension})
print(prepare_metadata_for_build_wheel('metadata'))
"""
            env = dict(os.environ)
            env.pop("NVDIFFRAST_BUILD_TORCH", None)
            if build_torch:
                env["NVDIFFRAST_BUILD_TORCH"] = build_torch
            result = subprocess.run([sys.executable, "-c", script, installed_torch], cwd=root, env=env, text=True, capture_output=True)
            if result.returncode:
                raise RuntimeError(result.stdout + result.stderr)
            return BytesParser().parsebytes(next((root / "metadata").glob("*.dist-info/METADATA")).read_bytes())

    def test_authoritative_metadata(self):
        for target in (None, "2.5.1+cu124", "2.12.1+cu130"):
            with self.subTest(target=target):
                metadata = self.metadata(target, target or "2.5.1+cu124")
                self.assertEqual(metadata["Version"], PROJECT["version"])
                self.assertEqual(metadata["Requires-Python"], PROJECT["requires-python"])
                self.assertEqual(
                    sorted(str(Requirement(r)) for r in metadata.get_all("Requires-Dist")),
                    sorted(["numpy", f"torch=={target}" if target else "torch"]),
                )

    def test_reject_wrong_build_torch(self):
        with self.assertRaisesRegex(RuntimeError, "Requested Torch 2.12.1"):
            self.metadata("2.12.1+cu130", "2.5.1+cu124")

    def synthetic_wheel(self, root, python, torch, *, dependency=None, internal_tag=None, version=None):
        version = version or PROJECT["version"]
        tag = "cp" + python.replace(".", "")
        path = root / f"nvdiffrast-{version}-{tag}-{tag}-linux_x86_64.whl"
        prefix = f"nvdiffrast-{version}.dist-info/"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(prefix + "METADATA", f"Metadata-Version: 2.2\nName: nvdiffrast\nVersion: {version}\nRequires-Python: {PROJECT['requires-python']}\nRequires-Dist: numpy\nRequires-Dist: torch=={dependency or torch}\n")
            archive.writestr(prefix + "WHEEL", f"Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: {internal_tag or f'{tag}-{tag}-linux_x86_64'}\n")
            # Deliberately fake binary; this tests archive validation, not imports.
            archive.writestr(f"_nvdiffrast_c.cpython-{python.replace('.', '')}-x86_64-linux-gnu.so", b"synthetic")
        return path

    def test_wheel_validator(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            for python, torch, cuda in (("3.11", "2.5.1+cu124", "12.4"), ("3.12", "2.12.1+cu130", "13.0")):
                with self.subTest(python=python):
                    path = self.synthetic_wheel(root, python, torch)
                    manifest = inspect_wheel(path, python, torch, cuda, PROJECT)
                    self.assertEqual(manifest["torch"], torch)
                    for changes in ({"dependency": "9.9.9"}, {"internal_tag": "cp310-cp310-linux_x86_64"}, {"version": "0.4.0"}):
                        path = self.synthetic_wheel(root, python, torch, **changes)
                        with self.assertRaises(AssertionError):
                            inspect_wheel(path, python, torch, cuda, PROJECT)


if __name__ == "__main__":
    unittest.main()
