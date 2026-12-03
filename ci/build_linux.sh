#!/usr/bin/env bash
set -euo pipefail

: "${BUILD_PYTHON:?}" "${NVDIFFRAST_BUILD_TORCH:?}" "${BUILD_CUDA:?}"
: "${TORCH_CUDA_ARCH_LIST:?}" "${TORCH_INDEX:?}"
export DEBIAN_FRONTEND=noninteractive TZ=Etc/UTC
export CUDA_HOME="${CUDA_HOME:-/usr/local/cuda}"
export PATH="$CUDA_HOME/bin:$PATH"
unset PYTHONPATH

if [[ "$BUILD_PYTHON" == 3.11 && "$NVDIFFRAST_BUILD_TORCH" == 2.5.1+cu124 && "$BUILD_CUDA" == 12.4 ]]; then
    # CUDA 12.4.1 / Ubuntu 22.04 / deadsnakes Python 3.11 build environment.
    apt-get update
    apt-get install -y --no-install-recommends software-properties-common git build-essential ninja-build
    add-apt-repository ppa:deadsnakes/ppa -y
    apt-get update
    apt-get install -y --no-install-recommends python3.11 python3.11-dev python3.11-venv
    build_python=python3.11
elif [[ "$BUILD_PYTHON" == 3.12 && "$NVDIFFRAST_BUILD_TORCH" == 2.12.1+cu130 && "$BUILD_CUDA" == 13.0 ]]; then
    # Verify the development image before creating the selected build venv.
    python /src/ci/verify_environment.py
    apt-get update
    apt-get install -y --no-install-recommends git build-essential ninja-build python3.12-dev python3.12-venv
    build_python=python
else
    echo "Unsupported release build combination" >&2
    exit 1
fi

# Explicit venvs avoid system pip / externally-managed-environment failures.
"$build_python" -m venv /tmp/nvdiffrast-build
export PATH="/tmp/nvdiffrast-build/bin:$PATH"
python -m pip install --upgrade pip 'setuptools>=64' wheel ninja packaging numpy
python -m pip install "torch==$NVDIFFRAST_BUILD_TORCH" --index-url "$TORCH_INDEX"
python /src/ci/verify_environment.py
python -m pip wheel . --no-build-isolation --no-deps -w dist
python /src/ci/validate_wheel.py dist --write-manifest

# A second, clean environment, with no inherited Torch or source installation.
"$build_python" -m venv /tmp/nvdiffrast-check
check_python=/tmp/nvdiffrast-check/bin/python
"$check_python" -m pip install --upgrade pip
"$check_python" -m pip install numpy
"$check_python" -m pip install "torch==$NVDIFFRAST_BUILD_TORCH" --index-url "$TORCH_INDEX"
wheel=(/src/dist/*.whl)
test "${#wheel[@]}" -eq 1
"$check_python" -m pip install --no-index --no-deps --only-binary=:all: "${wheel[0]}"
cd /tmp
"$check_python" -m pip check
"$check_python" /src/ci/smoke_test.py
