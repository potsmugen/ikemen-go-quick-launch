# Build settings for PyInstaller
# The exe unpacks its files every time it opens, so leaving out the ones the launcher doesn't use makes it open faster

UNUSED_FILES = (
    # Time zones, translations and pictures of Tcl/Tk
    "_tcl_data/tzdata/",
    "_tcl_data/msgs/",
    "_tk_data/msgs/",
    "_tk_data/images/",
    "_tk_data/demos/",
    # Already part of Windows 10 and newer
    "api-ms-win-",
    "ucrtbase.dll",
)


def used(files):
    return [f for f in files if not f[0].replace("\\", "/").lower().startswith(UNUSED_FILES)]


a = Analysis(
    ["ikemen_go_quick_launch.pyw"],
    # Encryption, big decimals, rare archive formats, email, statistics and Unicode names
    excludes=["_hashlib", "_ssl", "ssl", "decimal", "_decimal", "_pydecimal", "fractions", "statistics",
              "_bz2", "_lzma", "tarfile", "email", "unicodedata"],
)
exe = EXE(
    PYZ(a.pure),
    a.scripts,
    used(a.binaries),
    used(a.datas),
    name="ikemen_go_quick_launch",
    icon="assets/icon.ico",
    console=False,
    upx=False,
)
