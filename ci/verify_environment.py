"""Fail before compiling if the actual toolchain differs from the selected stack."""
import os
import platform
import re
import shutil
import subprocess
import sys

import torch
from torch.utils import cpp_extension


def main():
    print(f"Python executable: {sys.executable}\nPython: {sys.version}")
    print(f"Torch: {torch.__version__}\nTorch CUDA: {torch.version.cuda}")
    print(f"cpp_extension: {cpp_extension.__file__}\nCUDA_HOME: {cpp_extension.CUDA_HOME}")
    assert cpp_extension.CUDA_HOME, "No CUDA development toolkit found"
    nvcc_path = os.path.join(cpp_extension.CUDA_HOME, "bin", "nvcc")
    print(f"nvcc: {nvcc_path}; PATH nvcc: {shutil.which('nvcc')}", flush=True)
    nvcc = subprocess.check_output([nvcc_path, "--version"], text=True)
    print(nvcc, flush=True)
    assert platform.system() == "Linux" and platform.machine() == "x86_64"
    assert f"{sys.version_info.major}.{sys.version_info.minor}" == os.environ["BUILD_PYTHON"]
    assert torch.__version__ == os.environ["NVDIFFRAST_BUILD_TORCH"]
    assert torch.version.cuda == os.environ["BUILD_CUDA"]
    assert re.search(r"release " + re.escape(os.environ["BUILD_CUDA"]) + r"\b", nvcc)
    supported = subprocess.check_output([nvcc_path, "--list-gpu-code"], text=True).split()
    for arch in os.environ["TORCH_CUDA_ARCH_LIST"].split(";"):
        assert "sm_" + arch.removesuffix("+PTX").replace(".", "") in supported, arch


if __name__ == "__main__":
    main()
