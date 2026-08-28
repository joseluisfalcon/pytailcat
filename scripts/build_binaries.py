#!/usr/bin/env python3
"""Build and packaging script for pytailcat.

Supports:
    --local: Compiles tailcat for the current host and places it in src/pytailcat/bin/
    --all:   Cross-compiles for Linux, macOS, and Windows, generating wheels in dist/
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional

ROOT_DIR = Path(__file__).resolve().parents[1]
TAILCAT_GO_DIR = ROOT_DIR / "tailcat"
SRC_PYTAILCAT = ROOT_DIR / "src" / "pytailcat"
PKG_BIN_DIR = SRC_PYTAILCAT / "bin"
DIST_DIR = ROOT_DIR / "dist"

VERSION = "0.1.4"


class PlatformTarget(NamedTuple):
    name: str
    goos: str
    goarch: str
    wheel_tag: str
    binary_name: str


TARGETS: List[PlatformTarget] = [
    PlatformTarget(
        name="linux-x86_64",
        goos="linux",
        goarch="amd64",
        wheel_tag="manylinux_2_17_x86_64",
        binary_name="tailcat",
    ),
    PlatformTarget(
        name="linux-aarch64",
        goos="linux",
        goarch="arm64",
        wheel_tag="manylinux_2_17_aarch64",
        binary_name="tailcat",
    ),
    PlatformTarget(
        name="macos-arm64",
        goos="darwin",
        goarch="arm64",
        wheel_tag="macosx_11_0_arm64",
        binary_name="tailcat",
    ),
    PlatformTarget(
        name="macos-x86_64",
        goos="darwin",
        goarch="amd64",
        wheel_tag="macosx_10_9_x86_64",
        binary_name="tailcat",
    ),
    PlatformTarget(
        name="windows-x86_64",
        goos="windows",
        goarch="amd64",
        wheel_tag="win_amd64",
        binary_name="tailcat.exe",
    ),
]


def get_host_target() -> PlatformTarget:
    system = sys.platform
    machine = platform.machine().lower()

    if system.startswith("linux"):
        goos = "linux"
        bin_name = "tailcat"
        if machine in ("x86_64", "amd64"):
            return PlatformTarget("linux-x86_64", goos, "amd64", "manylinux_2_17_x86_64", bin_name)
        elif machine in ("aarch64", "arm64"):
            return PlatformTarget("linux-aarch64", goos, "arm64", "manylinux_2_17_aarch64", bin_name)
    elif system == "darwin":
        goos = "darwin"
        bin_name = "tailcat"
        if machine in ("arm64", "aarch64"):
            return PlatformTarget("macos-arm64", goos, "arm64", "macosx_11_0_arm64", bin_name)
        else:
            return PlatformTarget("macos-x86_64", goos, "amd64", "macosx_10_9_x86_64", bin_name)
    elif system.startswith("win"):
        return PlatformTarget("windows-x86_64", "windows", "amd64", "win_amd64", "tailcat.exe")

    raise RuntimeError(f"Unsupported host platform: {system} ({machine})")


def ensure_submodule_initialized() -> None:
    """Ensure the tailcat git submodule is initialized and contains go.mod."""
    go_mod = TAILCAT_GO_DIR / "go.mod"
    if not go_mod.is_file():
        print("tailcat submodule not found or not initialized. Attempting to initialize...")
        if shutil.which("git"):
            subprocess.run(
                ["git", "submodule", "update", "--init", "--recursive"],
                cwd=ROOT_DIR,
                check=False,
            )
        if not go_mod.is_file():
            raise RuntimeError(
                f"Missing {go_mod}. Please ensure the submodule is initialized:\n"
                "  git submodule update --init --recursive"
            )


def apply_submodule_patches() -> None:
    """Ensure Windows compatibility patches are applied to the tailcat Go source."""
    ssh_go = TAILCAT_GO_DIR / "cmd" / "tailcat" / "ssh.go"
    if ssh_go.is_file():
        content = ssh_go.read_text(encoding="utf-8")
        if 'if runtime.GOOS == "windows"' not in content:
            old_str = '\terr = syscall.Exec(sshExe, argv, os.Environ())\n\tlog.Fatalf("failed to exec: %v", err)'
            new_str = '''\tif runtime.GOOS == "windows" {
\t\tcmd := exec.Command(argv[0], argv[1:]...)
\t\tcmd.Stdin = os.Stdin
\t\tcmd.Stdout = os.Stdout
\t\tcmd.Stderr = os.Stderr
\t\tif err := cmd.Run(); err != nil {
\t\t\tif exitErr, ok := err.(*exec.ExitError); ok {
\t\t\t\tos.Exit(exitErr.ExitCode())
\t\t\t}
\t\t\tlog.Fatalf("failed to run ssh: %v", err)
\t\t}
\t\treturn
\t}

\terr = syscall.Exec(sshExe, argv, os.Environ())
\tlog.Fatalf("failed to exec: %v", err)'''
            if old_str in content:
                content = content.replace(old_str, new_str)
            if '"path/filepath"' not in content:
                content = content.replace('"os/exec"', '"os/exec"\n\t"path/filepath"\n\t"runtime"')
            old_proxy = 'fmt.Sprintf("ProxyCommand=%s --key=%q %s %s", exe, *flagKey, connBlobStr, portOrIPPort)'
            new_proxy = 'cleanExe := filepath.ToSlash(exe)\n\tproxyCmd := fmt.Sprintf("ProxyCommand=%s --key=%q %s %s", cleanExe, *flagKey, connBlobStr, portOrIPPort)\n\tif strings.Contains(cleanExe, " ") {\n\t\tproxyCmd = fmt.Sprintf("ProxyCommand=\\"%s\\" --key=%q %s %s", cleanExe, *flagKey, connBlobStr, portOrIPPort)\n\t}'
            if old_proxy in content:
                content = content.replace(old_proxy, new_proxy)
                content = content.replace('"-o", fmt.Sprintf("ProxyCommand=', '"-o", proxyCmd,\n\t\t// "-o", fmt.Sprintf("ProxyCommand=')
            ssh_go.write_text(content, encoding="utf-8")
            print("  [PATCH] Applied Windows ssh.go compatibility patch.")


def build_go_binary(target: PlatformTarget, dest_path: Path) -> None:
    ensure_submodule_initialized()
    apply_submodule_patches()
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["CGO_ENABLED"] = "0"
    env["GOOS"] = target.goos
    env["GOARCH"] = target.goarch

    cmd = [
        "go",
        "build",
        "-ldflags=-s -w",
        "-o",
        str(dest_path),
        "./cmd/tailcat",
    ]

    print(f"  -> Building {target.name} ({target.goos}/{target.goarch}) -> {dest_path.name}...")
    result = subprocess.run(cmd, cwd=TAILCAT_GO_DIR, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        sys.stderr.write(f"Error building for {target.name}:\n{result.stderr}\n")
        raise RuntimeError(f"go build failed for {target.name}")

    if target.goos != "windows":
        dest_path.chmod(0o755)


def build_local() -> Path:
    target = get_host_target()
    dest = PKG_BIN_DIR / target.binary_name
    print(f"Building local development binary for {target.name}...")
    build_go_binary(target, dest)
    size_mb = dest.stat().st_size / (1024 * 1024)
    print(f"Successfully built {dest} ({size_mb:.1f} MB)")
    return dest


def make_record_entry(data: bytes, path_in_wheel: str) -> str:
    sha256 = hashlib.sha256(data).digest()
    b64_hash = base64.urlsafe_b64encode(sha256).decode("ascii").rstrip("=")
    return f"{path_in_wheel},sha256={b64_hash},{len(data)}"


def generate_wheel(target: PlatformTarget, binary_path: Path, output_dir: Path) -> Path:
    wheel_filename = f"pytailcat-{VERSION}-py3-none-{target.wheel_tag}.whl"
    wheel_path = output_dir / wheel_filename
    dist_info = f"pytailcat-{VERSION}.dist-info"

    records: List[str] = []

    with zipfile.ZipFile(wheel_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # 1. Package Python files
        py_files = ["__init__.py", "cli.py", "__main__.py"]
        for py_file in py_files:
            src_file = SRC_PYTAILCAT / py_file
            content = src_file.read_bytes()
            arcname = f"pytailcat/{py_file}"
            zf.writestr(arcname, content)
            records.append(make_record_entry(content, arcname))

        # 2. Binary file
        bin_content = binary_path.read_bytes()
        bin_arcname = f"pytailcat/bin/{target.binary_name}"
        # Set executable permissions in zip external_attr (0o755 << 16)
        zinfo = zipfile.ZipInfo(bin_arcname)
        zinfo.create_system = 3  # Unix system attributes
        zinfo.external_attr = 0o755 << 16 if target.goos != "windows" else 0o644 << 16
        zf.writestr(zinfo, bin_content)
        records.append(make_record_entry(bin_content, bin_arcname))

        # 3. METADATA
        readme_text = (ROOT_DIR / "README.md").read_text(encoding="utf-8") if (ROOT_DIR / "README.md").exists() else ""
        metadata = (
            "Metadata-Version: 2.1\n"
            "Name: pytailcat\n"
            f"Version: {VERSION}\n"
            "Summary: Peer-to-peer WireGuard tunnels with NAT traversal and zero coordination server\n"
            "Author: pytailcat contributors\n"
            "License: BSD-3-Clause\n"
            "Requires-Python: >=3.8\n"
            "Description-Content-Type: text/markdown\n"
            "Classifier: Development Status :: 4 - Beta\n"
            "Classifier: License :: OSI Approved :: BSD License\n"
            "Classifier: Operating System :: OS Independent\n"
            "Classifier: Programming Language :: Python :: 3\n"
            "Classifier: Topic :: System :: Networking\n"
            "\n"
            f"{readme_text}\n"
        ).encode("utf-8")
        zf.writestr(f"{dist_info}/METADATA", metadata)
        records.append(make_record_entry(metadata, f"{dist_info}/METADATA"))

        # 4. WHEEL
        wheel_meta = (
            "Wheel-Version: 1.0\n"
            "Generator: pytailcat-builder 0.1.0\n"
            "Root-Is-Purelib: false\n"
            "Tag: py3-none-" + target.wheel_tag + "\n"
        ).encode("utf-8")
        zf.writestr(f"{dist_info}/WHEEL", wheel_meta)
        records.append(make_record_entry(wheel_meta, f"{dist_info}/WHEEL"))

        # 5. entry_points.txt
        entry_points = (
            "[console_scripts]\n"
            "tailcat = pytailcat.cli:main\n"
        ).encode("utf-8")
        zf.writestr(f"{dist_info}/entry_points.txt", entry_points)
        records.append(make_record_entry(entry_points, f"{dist_info}/entry_points.txt"))

        # 6. LICENSE
        license_path = ROOT_DIR / "LICENSE"
        if license_path.exists():
            lic_data = license_path.read_bytes()
            lic_arc = f"{dist_info}/licenses/LICENSE"
            zf.writestr(lic_arc, lic_data)
            records.append(make_record_entry(lic_data, lic_arc))

        # 7. RECORD
        records.append(f"{dist_info}/RECORD,,")
        record_content = "\n".join(records).encode("utf-8") + b"\n"
        zf.writestr(f"{dist_info}/RECORD", record_content)

    return wheel_path


def build_sdist(output_dir: Path) -> Path:
    sdist_name = f"pytailcat-{VERSION}.tar.gz"
    sdist_path = output_dir / sdist_name
    print(f"Building sdist -> {sdist_name}...")

    # Prefer standard PEP 517 build tool (uv build or python -m build)
    for cmd in (
        ["uv", "build", "--sdist", "--out-dir", str(output_dir)],
        [sys.executable, "-m", "build", "--sdist", "--out-dir", str(output_dir)],
    ):
        if shutil.which(cmd[0]):
            res = subprocess.run(cmd, cwd=ROOT_DIR, capture_output=True, text=True)
            if res.returncode == 0 and sdist_path.exists():
                return sdist_path

    # Fallback to manual tar with valid PKG-INFO
    metadata = (
        "Metadata-Version: 2.1\n"
        "Name: pytailcat\n"
        f"Version: {VERSION}\n"
        "Summary: Peer-to-peer WireGuard tunnels with NAT traversal and zero coordination server\n"
        "Author: pytailcat contributors\n"
        "License: BSD-3-Clause\n"
        "Requires-Python: >=3.8\n"
        "Description-Content-Type: text/markdown\n"
        "\n"
        + ((ROOT_DIR / "README.md").read_text(encoding="utf-8") if (ROOT_DIR / "README.md").exists() else "")
    ).encode("utf-8")

    with tarfile.open(sdist_path, "w:gz") as tar:
        import io
        pkg_info = tarfile.TarInfo(name=f"pytailcat-{VERSION}/PKG-INFO")
        pkg_info.size = len(metadata)
        tar.addfile(pkg_info, io.BytesIO(metadata))

        # Include Python source
        tar.add(SRC_PYTAILCAT, arcname=f"pytailcat-{VERSION}/src/pytailcat", filter=lambda ti: None if "bin/tailcat" in ti.name else ti)
        tar.add(ROOT_DIR / "pyproject.toml", arcname=f"pytailcat-{VERSION}/pyproject.toml")
        tar.add(ROOT_DIR / "README.md", arcname=f"pytailcat-{VERSION}/README.md")
        if (ROOT_DIR / "LICENSE").exists():
            tar.add(ROOT_DIR / "LICENSE", arcname=f"pytailcat-{VERSION}/LICENSE")
        if (ROOT_DIR / "scripts").exists():
            tar.add(ROOT_DIR / "scripts", arcname=f"pytailcat-{VERSION}/scripts")
        tar.add(TAILCAT_GO_DIR, arcname=f"pytailcat-{VERSION}/tailcat", filter=lambda ti: None if ".git" in ti.name or ti.name.endswith("/tailcat") else ti)

    return sdist_path


def build_all() -> None:
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Cross-compiling tailcat binaries and building wheels for {len(TARGETS)} platforms...")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        wheels: List[Path] = []
        for target in TARGETS:
            bin_dest = tmppath / target.name / target.binary_name
            build_go_binary(target, bin_dest)
            wheel = generate_wheel(target, bin_dest, DIST_DIR)
            wheels.append(wheel)
            size_mb = wheel.stat().st_size / (1024 * 1024)
            print(f"  [OK] Wheel created: {wheel.name} ({size_mb:.1f} MB)")

    sdist = build_sdist(DIST_DIR)
    print(f"  [OK] Source distribution created: {sdist.name} ({sdist.stat().st_size / 1024:.1f} KB)")

    print(f"\nAll artifacts generated in: {DIST_DIR}/")
    for f in sorted(DIST_DIR.iterdir()):
        size_mb = f.stat().st_size / (1024 * 1024)
        print(f"  - {f.name} ({size_mb:.1f} MB)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build binaries and wheels for pytailcat.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--local", action="store_true", help="Build local host binary for development")
    group.add_argument("--all", action="store_true", help="Cross-compile and generate wheels for all platforms")
    args = parser.parse_args()

    if args.all:
        build_all()
    else:
        # Default to local
        build_local()


if __name__ == "__main__":
    main()
