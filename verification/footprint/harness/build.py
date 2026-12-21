"""Build the footprint workload with a RISC-V GCC.

Sources are copied into the output directory and compiled from there by
relative name, so the linker map and the compiler's records hold no absolute
path and a rebuild anywhere gives the same files.

The image is linked twice. The measurement link uses the real region origins
with generous lengths, so an image that does not fit still links and its
overflow can be measured. The strict link uses the real 4 KiB lengths; its
outcome is kept as the linker's own opinion and compared with the accounting.
"""

import hashlib
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field

FIRMWARE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "firmware")
SOURCES = ("crt0.S", "uartmon.c", "soc.h", "link.ld", "rom_stub.S", "rom.ld")
PREFIXES = ("riscv64-unknown-elf", "riscv-none-elf", "riscv32-unknown-elf")

ARCH = ("-march=rv32imc_zicsr", "-mabi=ilp32")
CFLAGS = (
    "-ffreestanding",
    "-fno-builtin",
    "-ffunction-sections",
    "-fdata-sections",
    "-Wall",
    "-Wextra",
    "-Werror",
    "-fstack-usage",
    "-fcallgraph-info=su",
)
LDFLAGS = ("-nostdlib", "-nostartfiles", "-Wl,--gc-sections")
MEASURE_LENGTH = "0x100000"  # 1 MiB per region: far more than any image here


class BuildError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    name: str
    optimize: str
    defines: tuple = ()
    purpose: str = ""
    expect_overflow: tuple = None  # region keys a limit-check build must overflow; None: measured, no expectation

    @property
    def cflags(self):
        return ARCH + (self.optimize,) + CFLAGS + tuple(f"-D{d}" for d in self.defines)


CONFIGS = {
    "baseline": Config("baseline", "-Os", (), "the measured workload"),
    "O0": Config("O0", "-O0", (), "limit check: the same source unoptimized", ("isram",)),
    "log512": Config(
        "log512", "-Os", ("LOG_DEPTH=512u",), "limit check: the sample log deepened from 32 to 512 entries", ("dsram",)
    ),
}


@dataclass
class Build:
    config: Config
    directory: str
    elf: str
    map: str
    ci: str
    rom_elf: str
    commands: list = field(default_factory=list)
    strict_link_ok: bool = False
    strict_link_message: str = ""

    def strict_overflow(self):
        """Bytes by which the linker says each region overflowed in the strict link."""
        found = re.findall(r"region `(\w+)' overflowed by (\d+) bytes", self.strict_link_message)
        return {region.lower(): int(count) for region, count in found}


def find_toolchain():
    """The tool prefix to use, or None when no RISC-V GCC is on PATH."""
    candidates = (os.environ["RISCV_PREFIX"],) if os.environ.get("RISCV_PREFIX") else PREFIXES
    for prefix in candidates:
        if shutil.which(f"{prefix}-gcc"):
            return prefix
    return None


def toolchain_versions(prefix):
    def first_line(*command):
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout.splitlines()[0]

    return {
        "prefix": prefix,
        "gcc": first_line(f"{prefix}-gcc", "--version"),
        "ld": first_line(f"{prefix}-ld", "--version"),
    }


def source_hashes(directory=FIRMWARE_DIR):
    hashes = {}
    for name in SOURCES:
        with open(os.path.join(directory, name), "rb") as f:
            hashes[name] = hashlib.sha256(f.read()).hexdigest()
    return hashes


def workload_digest(hashes):
    """One digest over all sources: the workload revision, independent of git history."""
    joined = "".join(f"{name}:{hashes[name]}\n" for name in sorted(hashes))
    return hashlib.sha256(joined.encode()).hexdigest()


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def build(config, out_dir, prefix):
    os.makedirs(os.path.join(out_dir, "src"), exist_ok=True)
    for name in SOURCES:
        shutil.copyfile(os.path.join(FIRMWARE_DIR, name), os.path.join(out_dir, "src", name))

    gcc = f"{prefix}-gcc"
    result = Build(
        config,
        out_dir,
        os.path.join(out_dir, "uartmon.elf"),
        os.path.join(out_dir, "uartmon.map"),
        os.path.join(out_dir, "uartmon.ci"),
        os.path.join(out_dir, "rom.elf"),
    )

    def run(*args, check=True):
        result.commands.append(" ".join(args))
        done = subprocess.run(args, cwd=out_dir, capture_output=True, text=True, check=False)
        if check and done.returncode != 0:
            raise BuildError(f"{' '.join(args)}\n{done.stderr}")
        return done

    run(gcc, *config.cflags, "-Isrc", "-c", "src/uartmon.c", "-o", "uartmon.o")
    run(gcc, *ARCH, "-c", "src/crt0.S", "-o", "crt0.o")
    run(
        gcc,
        "-E",
        "-P",
        "-x",
        "c",
        f"-DISRAM_LEN={MEASURE_LENGTH}",
        f"-DDSRAM_LEN={MEASURE_LENGTH}",
        "src/link.ld",
        "-o",
        "link.measure.ld",
    )
    run(gcc, "-E", "-P", "-x", "c", "src/link.ld", "-o", "link.strict.ld")
    link = (gcc, *ARCH, *LDFLAGS)
    run(*link, "-Wl,-T,link.measure.ld", "-Wl,-Map,uartmon.map", "-o", "uartmon.elf", "crt0.o", "uartmon.o")
    strict = run(*link, "-Wl,-T,link.strict.ld", "-o", "uartmon.strict.elf", "crt0.o", "uartmon.o", check=False)
    result.strict_link_ok = strict.returncode == 0
    # Keep what the linker said, without the host path it was installed under.
    result.strict_link_message = "\n".join(
        re.sub(r"^\S*/(ld|collect2)\b", r"\1", line) for line in strict.stderr.strip().splitlines()
    )

    run(gcc, *ARCH, "-c", "src/rom_stub.S", "-o", "rom_stub.o")
    run(*link, "-Wl,-T,src/rom.ld", "-o", "rom.elf", "rom_stub.o")
    return result
