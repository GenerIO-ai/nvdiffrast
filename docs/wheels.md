# Linux wheel stacks and release 0.4.1

Two Linux x86_64 wheel stacks are offered for internal software. A wheel compiled
for one Torch/CUDA ABI must not be used with the other stack. Wheel tags encode Python and platform, not the
Torch/CUDA ABI; each release wheel has an exact Torch runtime requirement and a
companion `.stack.json` containing the stack, architectures and SHA-256 digest.

| Wheel tag | Python | Torch (official index) | Development image | Architectures |
| --- | --- | --- | --- | --- |
| `cp311` | 3.11 | `2.5.1+cu124` (`https://download.pytorch.org/whl/cu124`) | `nvidia/cuda:12.4.1-devel-ubuntu22.04` | `8.0;8.6;8.9;9.0+PTX` |
| `cp312` | 3.12 | `2.12.1+cu130` (`https://download.pytorch.org/whl/cu130`) | `pytorch/pytorch:2.12.1-cuda13.0-cudnn9-devel` | `8.6;8.9` (A6000 and RTX 4090) |

Release wheel environments are defined in `.github/workflows/main.yml`.
The Python 3.11 stack uses CUDA 12.4.1 / Ubuntu 22.04 with deadsnakes
Python 3.11. Windows wheels are not offered.

Version `0.4.1` identifies the changed package metadata and contents. The version
is authoritative in `pyproject.toml`; `setup.py` supplies dynamic dependencies.
Source builds declare `numpy` and `torch`. Prebuilt release builds set
`NVDIFFRAST_BUILD_TORCH`, which records `torch==2.5.1+cu124` or
`torch==2.12.1+cu130` and rejects a different installed build Torch. Torch is
deliberately absent from PEP 517 build dependencies: first select and install
Torch, then build with `--no-build-isolation`. No stable ABI conversion is used.

## Wheel installation

**The following 0.4.1 URLs are prospective and unpublished until a release is
explicitly published.**

Python 3.11 / Torch 2.5.1 / CUDA 12.4 wheel:
[nvdiffrast-0.4.1-cp311-cp311-linux_x86_64.whl](https://github.com/GenerIO-ai/nvdiffrast/releases/download/v0.4.1/nvdiffrast-0.4.1-cp311-cp311-linux_x86_64.whl)

Python 3.12 / Torch 2.12.1 / CUDA 13.0 wheel:
[nvdiffrast-0.4.1-cp312-cp312-linux_x86_64.whl](https://github.com/GenerIO-ai/nvdiffrast/releases/download/v0.4.1/nvdiffrast-0.4.1-cp312-cp312-linux_x86_64.whl)

Install the cp311 wheel in a Python 3.11 environment with Torch 2.5.1+cu124:

```bash
python --version  # must be 3.11
python -m pip install 'torch==2.5.1+cu124' --index-url https://download.pytorch.org/whl/cu124
python -m pip install numpy
python -m pip install --no-deps --only-binary=:all: \
  https://github.com/GenerIO-ai/nvdiffrast/releases/download/v0.4.1/nvdiffrast-0.4.1-cp311-cp311-linux_x86_64.whl
python -m pip check
```

Install the cp312 wheel in a Python 3.12 environment with Torch 2.12.1+cu130:

```bash
python --version  # must be 3.12
python -m pip install 'torch==2.12.1+cu130' --index-url https://download.pytorch.org/whl/cu130
python -m pip install numpy
python -m pip install --no-deps --only-binary=:all: \
  https://github.com/GenerIO-ai/nvdiffrast/releases/download/v0.4.1/nvdiffrast-0.4.1-cp312-cp312-linux_x86_64.whl
python -m pip check
```

`--no-deps` preserves the selected environment's Torch installation; `pip check`
then checks that it matches the wheel requirement. These commands do not create
a runtime environment or install a private Torch copy. A wheel already contains
`_nvdiffrast_c`, and import does not compile anything. A CUDA runtime/compatible
NVIDIA driver is required for GPU use; nvcc is required only for source builds.
These are native `linux_x86_64` wheels, not audited manylinux wheels; use compatible
Linux userspace (the development images are the reference environments).

## Source builds in an explicitly selected environment

Both examples run from this repository root on Linux x86_64 with a compiler,
matching CUDA development toolkit, Python development headers and venv support.
The venvs below isolate build tools. Installed wheels use the active Python/Torch
environment. `torch.utils.cpp_extension` comes from the selected build interpreter's
installed Torch.

Python 3.11 / Torch 2.5.1 / CUDA 12.4:

```bash
python3.11 -m venv .venv-build-cu124
source .venv-build-cu124/bin/activate
python -m pip install --upgrade pip 'setuptools>=64' wheel ninja packaging numpy
python -m pip install 'torch==2.5.1+cu124' --index-url https://download.pytorch.org/whl/cu124
export BUILD_PYTHON=3.11 NVDIFFRAST_BUILD_TORCH=2.5.1+cu124 BUILD_CUDA=12.4
export CUDA_HOME=/usr/local/cuda-12.4
export TORCH_CUDA_ARCH_LIST='8.0;8.6;8.9;9.0+PTX'
python ci/verify_environment.py
python -m pip wheel . --no-build-isolation --no-deps -w dist-cu124
python ci/validate_wheel.py dist-cu124 --write-manifest
```

Python 3.12 / Torch 2.12.1 / CUDA 13.0:

```bash
python3.12 -m venv .venv-build-cu130
source .venv-build-cu130/bin/activate
python -m pip install --upgrade pip 'setuptools>=64' wheel ninja packaging numpy
python -m pip install 'torch==2.12.1+cu130' --index-url https://download.pytorch.org/whl/cu130
export BUILD_PYTHON=3.12 NVDIFFRAST_BUILD_TORCH=2.12.1+cu130 BUILD_CUDA=13.0
export CUDA_HOME=/usr/local/cuda-13.0
export TORCH_CUDA_ARCH_LIST='8.6;8.9'
python ci/verify_environment.py
python -m pip wheel . --no-build-isolation --no-deps -w dist-cu130
python ci/validate_wheel.py dist-cu130 --write-manifest
```

Use separate clean checkouts/build directories when changing stacks; do not reuse
compiled `build/` or egg-info state across variants. Do not rename wheels or alter
their tags. Build output names and internal metadata must agree.

CI uses the same `ci/build_linux.sh` with separate explicit matrix environments.
It prints the pulled image digest, verifies the base image and final toolchain,
installs Torch from its official index into a fresh build venv, builds exactly
one wheel with `--no-deps`, inspects its filename/METADATA/WHEEL, then installs
it with `--only-binary=:all: --no-index --no-deps` into a second clean venv with
matching Torch. `pip check` and imports run outside the source directory. No
system-wide pip installation is assumed. CI verified that the CUDA 13 image
provides Python 3.12.3, Torch 2.12.1+cu130 and nvcc 13.0.88. The build checks these
against the selected stack on every run. The Python 3.12 setup explicitly installs
`python3.12-venv` for ensurepip and `python3.12-dev` for extension build headers.

## GPU validation and current limits

After installing a wheel in a matching clean environment, run from outside the
checkout (use an absolute script path):

```bash
python /absolute/path/to/nvdiffrast/ci/smoke_test.py --require-gpu
```

This imports `torch`, `_nvdiffrast_c` and `nvdiffrast.torch` from the installed
environment, disables Torch's JIT entry points, and tests every visible GPU.
It tests triangle rasterization, barycentric interpolation, linear texture
sampling and mipmapping, with finite/nonzero gradients for vertex position,
UVs and texture values, compared to finite differences. Without `--require-gpu`,
GPU-less CI explicitly reports CPU import success and skips GPU execution.
Repeat on both RTX 4090 (SM 8.9) and Ampere RTX A6000 (SM 8.6). Merely listing
both architectures does not establish hardware validation.

Current validation status for release 0.4.1: packaging/configuration tests pass
under Python 3.11 and 3.12. The Python 3.11 CI build was reported successful.
The Python 3.12 CI run verified the base toolchain, then failed before compilation
because `python3.12-venv` was missing; the prerequisite fix requires another CI
run. Python 3.12 wheel installation/import checks and GPU execution on RTX 4090
and A6000 remain pending. The packaging/configuration tests do not compile CUDA
extensions.

Run the packaging/configuration tests with a Python 3.11 or 3.12 interpreter
after installing `setuptools>=64`, `wheel`, `packaging` and `pyyaml` in a selected
test environment:

```bash
python -m unittest discover -s tests -v
bash -n ci/build_linux.sh
```

These tests exercise real setuptools metadata generation with stubbed Torch/CUDA
build objects and validate synthetic wheel archives, including rejection cases.
They are not substitutes for compiling and installing the two release wheels.

## Release instructions (explicit maintainer action)

1. Review changes and run the workflow manually or on a PR. Both Linux matrix
   jobs must pass. Download their uniquely named artifacts and inspect each
   wheel and stack manifest. Complete rasterization, interpolation, texture and
   gradient checks for both stacks on the target GPUs, recording exact
   Python/Torch/CUDA/GPU versions.
2. Commit the reviewed contents. Version 0.4.1 must be unused for changed package
   contents; if already released, increment `pyproject.toml` again and update
   these prospective URLs. Do not reuse an old release or rename an old wheel.
3. Only when authorized, create and push tag `v0.4.1`. CI checks the tag against
   package metadata, rebuilds both variants and uploads both wheels and stack
   manifests into a **draft** GitHub release. A non-tag workflow never releases.
4. Review the draft, record hardware validation, then explicitly publish it.
   The prospective URLs become available only after that step. Asset upload
   uses `gh release upload` without `--clobber`; duplicate names fail and
   existing assets/releases are never overwritten or removed. A rerun after
   successful upload is expected to fail on duplicates. Previously published
   release assets remain unchanged.
