"""Installed-wheel import checks and optional GPU operations/gradient checks."""
import argparse
import importlib
from importlib.metadata import version
import os
from pathlib import Path
import sys
import sysconfig

import torch
from torch.utils import cpp_extension


def forbid_compilation(*args, **kwargs):
    raise AssertionError("An installed wheel must not JIT compile")


def gpu_test(dr, device):
    with torch.cuda.device(device):
        pos = torch.tensor([[[-0.8, -0.8, 0, 1], [0.8, -0.8, 0, 1], [0, 0.8, 0, 1]]], device=device, dtype=torch.float32, requires_grad=True)
        tri = torch.tensor([[0, 1, 2]], device=device, dtype=torch.int32)
        uv = torch.tensor([[[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]]], device=device, requires_grad=True)
        tex = (torch.arange(48, device=device, dtype=torch.float32).reshape(1, 4, 4, 3) / 48).requires_grad_()
        ctx = dr.RasterizeCudaContext(device=device)

        def render(p, a, t):
            rast, rast_db = dr.rasterize(ctx, p, tri, resolution=[32, 32])
            assert rast[0, 16, 16, 3].item() == 1, "Expected the triangle at the center pixel"
            coords, da = dr.interpolate(a, rast, tri, rast_db=rast_db, diff_attrs="all")
            bary = rast[0, 16, 16, :2]
            expected = a[0, 0] * bary[0] + a[0, 1] * bary[1] + a[0, 2] * (1 - bary.sum())
            torch.testing.assert_close(coords[0, 16, 16], expected)
            image = dr.texture(t, coords, filter_mode="linear", boundary_mode="clamp")
            reference = torch.nn.functional.grid_sample(t.permute(0, 3, 1, 2), coords[:, 16:17, 16:17] * 2 - 1, mode="bilinear", padding_mode="border", align_corners=False)
            torch.testing.assert_close(image[0, 16, 16], reference[0, :, 0, 0])
            # Also exercise texture derivatives and the mipmap path.
            mip = dr.texture(t, coords, uv_da=da, filter_mode="linear-mipmap-linear", boundary_mode="clamp")
            assert torch.isfinite(image).all() and torch.isfinite(mip).all()
            return image[0, 16, 16].sum()

        loss = render(pos, uv, tex)
        loss.backward()
        # Compare analytical and numerical derivatives away from triangle edges.
        for tensor in (pos, uv, tex):
            assert tensor.grad is not None and torch.isfinite(tensor.grad).all()
            index = tensor.grad.abs().reshape(-1).argmax().item()
            analytic = tensor.grad.reshape(-1)[index].item()
            assert abs(analytic) > 1e-6
            epsilon = 1e-3
            with torch.no_grad():
                original = tensor.reshape(-1)[index].item()
                tensor.reshape(-1)[index] = original + epsilon
                plus = render(pos, uv, tex).item()
                tensor.reshape(-1)[index] = original - epsilon
                minus = render(pos, uv, tex).item()
                tensor.reshape(-1)[index] = original
            numerical = (plus - minus) / (2 * epsilon)
            assert abs(analytic - numerical) <= 0.02 * max(abs(analytic), abs(numerical)) + 2e-3, (analytic, numerical)
        torch.cuda.synchronize(device)
        print(f"GPU PASS: {torch.cuda.get_device_name(device)}, SM {torch.cuda.get_device_capability(device)}; rasterize/interpolate/texture/mipmap and position/UV/texture gradients")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-gpu", action="store_true")
    args = parser.parse_args()
    cpp_extension.load = forbid_compilation
    cpp_extension.load_inline = forbid_compilation
    extension = importlib.import_module("_nvdiffrast_c")
    dr = importlib.import_module("nvdiffrast.torch")
    roots = [Path(sysconfig.get_path(key)).resolve() for key in ("purelib", "platlib")]
    for module in (torch, extension, dr):
        path = Path(module.__file__).resolve()
        assert any(path.is_relative_to(root) for root in roots), f"Not installed in this environment: {path}"
        print(f"Imported {module.__name__}: {path}")
    if os.environ.get("NVDIFFRAST_BUILD_TORCH"):
        assert torch.__version__ == os.environ["NVDIFFRAST_BUILD_TORCH"]
        assert torch.version.cuda == os.environ["BUILD_CUDA"]
        assert f"{sys.version_info.major}.{sys.version_info.minor}" == os.environ["BUILD_PYTHON"]
    print(f"CPU import PASS: Python {sys.version}; Torch {torch.__version__}; Torch CUDA {torch.version.cuda}; nvdiffrast {version('nvdiffrast')}")
    if not torch.cuda.is_available():
        if args.require_gpu:
            raise RuntimeError("GPU validation requested but no CUDA GPU is available")
        print("GPU SKIPPED: no CUDA GPU available; CPU imports do not validate GPU execution")
        return
    for index in range(torch.cuda.device_count()):
        gpu_test(dr, torch.device("cuda", index))


if __name__ == "__main__":
    main()
