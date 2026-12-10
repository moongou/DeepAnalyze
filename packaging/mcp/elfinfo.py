"""ELF64 读取：机器架构、依赖的共享库、搜索路径以及要求的 glibc / libstdc++ 符号版本。

只读 ELF 文件头、节头和动态段，不依赖 readelf/objdump，构建机（macOS）也能
直接检查为 Linux 构建的文件。用于确认安装包里的每个二进制都是 aarch64，并且
对系统 C 库和 C++ 运行库的要求不高于目标系统（麒麟 V10：glibc 2.28、
libstdc++ 3.4.25）所能提供的版本。
"""
from __future__ import annotations

import os
import re
import struct
from pathlib import Path
from typing import Iterator

ELF_MAGIC = b"\x7fELF"
ELFCLASS64 = 2
SHT_DYNAMIC = 6
EM_NAMES = {183: "aarch64", 62: "x86-64", 40: "arm", 3: "x86"}
DT_NEEDED, DT_STRTAB, DT_RPATH, DT_RUNPATH = 1, 5, 15, 29
_VERSION_NAME = re.compile(rb"^(GLIBC|GLIBCXX|CXXABI|GCC)_([0-9]+(?:\.[0-9]+)*)$")


def _version_key(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


class ElfInfo:
    """Summary of one ELF file."""

    def __init__(self, path: Path, machine: str, needed: list[str], runpath: str, versions: dict[str, str]):
        self.path = path
        self.machine = machine
        self.needed = needed
        self.runpath = runpath
        self.versions = versions

    def search_dirs(self) -> list[str]:
        """Directories this object searches for its dependencies, relative to itself."""
        dirs: list[str] = []
        for entry in (self.runpath or "").split(":"):
            if not entry:
                continue
            if entry.startswith("$ORIGIN"):
                dirs.append(str(Path(self.path).parent / entry[len("$ORIGIN"):].lstrip("/")))
            elif entry and not entry.startswith("$"):
                dirs.append(entry)
        return dirs


def parse_elf(data: bytes, path: Path = Path("<memory>")) -> ElfInfo | None:
    """Parse an ELF64 little-endian image; None when it is not one (a script, an ar archive, ...)."""
    if len(data) < 64 or data[:4] != ELF_MAGIC or data[4] != ELFCLASS64 or data[5] != 1:
        return None
    e_type, e_machine = struct.unpack_from("<HH", data, 16)
    # 可执行文件、共享库，以及随包分发的目标文件（.o）都按架构检查。
    if e_type not in (1, 2, 3) or len(data) < 64 + struct.unpack_from("<H", data, 52)[0]:
        return None
    machine = EM_NAMES.get(e_machine, str(e_machine))

    section_count = struct.unpack_from("<H", data, 60)[0]
    if section_count == 0:
        return None
    section_offset = struct.unpack_from("<Q", data, 40)[0]
    section_size = struct.unpack_from("<H", data, 58)[0]
    sections = [struct.unpack_from("<IIQQQQIIQQ", data, section_offset + index * section_size) for index in range(section_count)]

    needed: list[str] = []
    runpath = ""
    versions: dict[str, str] = {}
    for header in sections:
        if header[1] != SHT_DYNAMIC:
            continue
        entries_offset, entries_size, string_section = header[4], header[5], header[6]
        strings = b""
        if string_section < len(sections):
            str_offset, str_size = sections[string_section][4], sections[string_section][5]
            strings = data[str_offset:str_offset + str_size]
        for offset in range(entries_offset, entries_offset + entries_size, 16):
            tag, value = struct.unpack_from("<qQ", data, offset)
            if tag == 0:
                break
            if tag in (DT_NEEDED, DT_RPATH, DT_RUNPATH):
                start = value
                text = strings[start:strings.find(b"\0", start)].decode("utf-8", "replace") if start < len(strings) else ""
                if tag == DT_NEEDED:
                    needed.append(text)
                elif tag == DT_RPATH and not runpath:
                    runpath = text
                else:
                    runpath = text
        for raw in strings.split(b"\0"):
            match = _VERSION_NAME.match(raw)
            if match:
                family, number = match.group(1).decode(), match.group(2).decode()
                if family not in versions or _version_key(number) > _version_key(versions[family]):
                    versions[family] = number
    return ElfInfo(path, machine, needed, runpath, versions)


def read_elf(path: Path) -> ElfInfo | None:
    """Read a file and parse it; None when it cannot be read or is not an ELF image."""
    try:
        with open(path, "rb") as handle:
            return parse_elf(handle.read(), path)
    except OSError:
        return None


def iter_elf_files(root: Path) -> Iterator[ElfInfo]:
    for directory, _dirs, files in os.walk(root):
        for name in files:
            path = Path(directory) / name
            if path.is_symlink() or os.access(path, os.X_OK) or name.endswith((".so", ".so.1", ".so.0")):
                info = read_elf(path)
                if info is not None:
                    yield info


def bundled_library(path: Path, soname: str) -> bool:
    return path.name == soname or path.name.startswith(soname + "-") or path.name.startswith(soname + ".")


def system_requirements(infos: list[ElfInfo]) -> dict[str, object]:
    """Aggregate what the binaries need from the operating system.

    A dependency on a library such as libstdc++.so.6 is satisfied by the system unless the
    binary's own search path (``$ORIGIN``-relative, set by auditwheel) contains a copy.
    """
    machines: dict[str, int] = {}
    needed_sonames: dict[str, int] = {}
    system_versions: dict[str, str] = {}
    glibc_max = ""
    vendored: dict[str, list[str]] = {}
    for info in infos:
        machines[info.machine] = machines.get(info.machine, 0) + 1
        search_dirs = info.search_dirs()
        for soname in info.needed:
            needed_sonames[soname] = needed_sonames.get(soname, 0) + 1
        if "GLIBC" in info.versions and _version_key(info.versions["GLIBC"]) > _version_key(glibc_max or "0"):
            glibc_max = info.versions["GLIBC"]
        for family in ("GLIBCXX", "CXXABI", "GCC"):
            required = info.versions.get(family)
            if not required:
                continue
            soname = {"GLIBCXX": "libstdc++.so.6", "CXXABI": "libstdc++.so.6", "GCC": "libgcc_s.so.1"}[family]
            copies = [
                str(candidate) for directory in search_dirs if Path(directory).is_dir()
                for candidate in Path(directory).iterdir() if bundled_library(candidate, soname)
            ]
            if copies:
                vendored.setdefault(family, []).extend(copies)
                continue
            if _version_key(required) > _version_key(system_versions.get(family, "0")):
                system_versions[family] = required
    return {
        "machines": machines,
        "needed_sonames": dict(sorted(needed_sonames.items(), key=lambda item: -item[1])),
        "glibc_max": glibc_max,
        "system_symbol_versions": system_versions,
        "vendored_runtime_libraries": {family: sorted(set(paths))[:3] for family, paths in vendored.items()},
    }


def standard_library_names() -> set[str]:
    """Shared libraries every glibc system provides."""
    return {
        "libc.so.6", "libm.so.6", "libpthread.so.0", "libdl.so.2", "librt.so.1", "libutil.so.1", "ld-linux-aarch64.so.1",
    }
