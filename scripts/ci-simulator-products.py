#!/usr/bin/env python3
"""Validate the portable xctestrun tree before upload and after extraction."""
from __future__ import annotations

import argparse
import plistlib
from pathlib import Path

RUN_FILE = "TiebaPure-ci.xctestrun"
EXPECTED_TARGETS = {"TiebaPureTests", "TiebaPureUITests"}


def normalize_products_paths(value, products: Path):
    """Replace an absolute path to these products with Xcode's relocation token."""
    if isinstance(value, dict):
        return {key: normalize_products_paths(item, products) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize_products_paths(item, products) for item in value]
    if isinstance(value, str):
        return value.replace(f"{products}/", "__TESTROOT__/")
    return value


def resolve_product(value: str, products: Path, test_host: Path | None = None) -> Path:
    if not isinstance(value, str):
        raise ValueError(f"Invalid xctestrun product path: {value!r}")
    path = value.replace("__TESTROOT__", str(products))
    if test_host is not None:
        path = path.replace("__TESTHOST__", str(test_host))
    path = Path(path).resolve(strict=True)
    if not path.is_relative_to(products):
        raise ValueError(f"Product outside portable tree: {value}")
    return path


def validate(products: Path, run_data: dict) -> None:
    # Xcode can emit either the classic target dictionary or format 2 with
    # a list of configurations and BlueprintName on each test target.
    if "TestConfigurations" in run_data:
        entries = [
            (target["BlueprintName"], target)
            for config in run_data["TestConfigurations"] if config.get("IsEnabled", True)
            for target in config["TestTargets"] if target.get("IsEnabled", True)
        ]
    else:
        entries = [(name, run_data[name]) for name in EXPECTED_TARGETS if name in run_data]
    checked = set()
    for name, target in entries:
        if name not in EXPECTED_TARGETS:
            continue
        host = resolve_product(target["TestHostPath"], products)
        bundle = resolve_product(target["TestBundlePath"], products, host)
        if not host.is_dir() or not bundle.is_dir():
            raise ValueError(f"Missing host or test bundle for {name}")
        if not (host / "Info.plist").is_file() or not (bundle / "Info.plist").is_file():
            raise ValueError(f"Incomplete host or test bundle for {name}")
        if not (bundle / name).is_file():
            raise ValueError(f"Missing test executable for {name}")
        if name == "TiebaPureUITests":
            app = resolve_product(target["UITargetAppPath"], products)
            if not (app / "TiebaPure").is_file() or not (app / "Assets.car").is_file():
                raise ValueError("UI target app is missing the executable or bundled assets")
        checked.add(name)
    if checked != EXPECTED_TARGETS:
        raise ValueError(f"Missing XCTest targets: {sorted(EXPECTED_TARGETS - checked)}")
    print(f"Verified relocated simulator XCTest products: {', '.join(sorted(checked))}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("products", type=Path)
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    products = args.products.resolve(strict=True)
    run_file = products / RUN_FILE
    if args.prepare:
        generated = sorted(products.glob("*.xctestrun"))
        if len(generated) != 1:
            raise ValueError(f"Expected one XCTest run manifest, found {generated}")
        with generated[0].open("rb") as stream:
            run_data = normalize_products_paths(plistlib.load(stream), products)
        validate(products, run_data)
        with run_file.open("wb") as stream:
            plistlib.dump(run_data, stream)
        if generated[0] != run_file:
            generated[0].unlink()
    else:
        with run_file.open("rb") as stream:
            validate(products, plistlib.load(stream))


if __name__ == "__main__":
    main()
