"""Validate the unsigned application and extension against their device Mach-O headers."""
import argparse
import hashlib
import plistlib
import struct
from pathlib import Path
from zipfile import ZipFile


def require(test, message):
    if not test:
        raise ValueError(message)


def check_device_binary(data, expected_os):
    # A generic iOS device build of this project is a thin, little-endian arm64 MH_EXECUTE.
    require(len(data) >= 32, "Truncated Mach-O header")
    magic, cpu, _, kind, count, commands_size, _, _ = struct.unpack_from("<8I", data)
    require((magic, cpu, kind) == (0xfeedfacf, 0x0100000c, 2), "Expected a thin arm64 executable")
    end, offset, platforms = 32 + commands_size, 32, []
    require(end <= len(data), "Malformed load command area")
    for _ in range(count):
        require(offset + 8 <= end, "Truncated load command")
        cmd, size = struct.unpack_from("<II", data, offset)
        require(size >= 8 and offset + size <= end, "Invalid load command size")
        if cmd == 0x32:  # LC_BUILD_VERSION, platform 2 is iPhoneOS; 7 is the iOS simulator.
            require(size >= 24, "Incomplete build version")
            platforms.append(struct.unpack_from("<II", data, offset + 8))
        offset += size
    require(offset == end, "Mach-O load command size mismatch")
    require(platforms == [(2, expected_os)], "Incorrect target platform or minimum iOS: " + repr(platforms))


def verify(path, version, build):
    app = "Payload/TiebaPure.app/"
    extension = app + "PlugIns/TiebaPureOpenIn.appex/"
    with ZipFile(path) as ipa:
        require(ipa.testzip() is None, "ZIP CRC failure")
        names = set(ipa.namelist())
        require(not any("_CodeSignature/" in p or p.endswith("embedded.mobileprovision") for p in names),
                "Unexpected signing materials")
        app_info = plistlib.loads(ipa.read(app + "Info.plist"))
        require(app_info.get("CFBundleDisplayName") == "Tieba Pro", "Unexpected display name")
        require(any(p.startswith(app + "AppIcon") and p.endswith(".png") for p in names) or
                app_info.get("CFBundleIcons", {}).get("CFBundlePrimaryIcon", {}).get("CFBundleIconName") == "AppIcon",
                "Missing packaged app icon")
        for root, bundle, typ in [(app, "dev.infinityf4p.tiebapure", "APPL"),
                                  (extension, "dev.infinityf4p.tiebapure.open-in", "XPC!")]:
            d = plistlib.loads(ipa.read(root + "Info.plist"))
            for key, value in {"CFBundleIdentifier": bundle, "CFBundlePackageType": typ,
                               "CFBundleShortVersionString": version, "CFBundleVersion": build,
                               "MinimumOSVersion": "16.4"}.items():
                require(d.get(key) == value, f"{bundle}: {key} = {d.get(key)!r}, wanted {value!r}")
            require(d.get("CFBundleSupportedPlatforms") == ["iPhoneOS"], "Expect device iPhoneOS platform")
            check_device_binary(ipa.read(root + d["CFBundleExecutable"]), (16 << 16) | (4 << 8))
        require(all(app + item in names for item in ["Assets.car", "PrivacyInfo.xcprivacy", "LICENSE",
                                                     "SwiftProtobuf-Apache-2.0.txt"]), "Missing bundled resources")
        print(f"Tieba Pro {version} ({build}); app + extension: iPhoneOS arm64, iOS 16.4+")
        print(f"{path.stat().st_size:,} bytes; sha256={hashlib.sha256(path.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", type=Path)
    parser.add_argument("version")
    parser.add_argument("build")
    args = parser.parse_args()
    verify(args.ipa, args.version, args.build)
