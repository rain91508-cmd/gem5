"""Quick runner for rv64ui-p-bge without debug tracing."""
import os
import sys

os.environ["PYTHONHASHSEED"] = "0"
os.environ["PYMTL3_SEED"] = "0"

_REPO = r"z:\home\cp\gem5"
_TB_DIR = os.path.join(_REPO, "src", "cpu", "pyo3", "pymtl3")
sys.path.insert(0, _TB_DIR)

from o3_testbench.o3_core_bare_metal_tb_cl import run_elf

ELF = os.path.join(
    _REPO, "src", "cpu", "pyo3", "riscv-tests", "isa", "rv64ui-p-bge"
)

try:
    exit_code = run_elf(ELF, exit_addr=0x80001000, max_cycles=200_000)
    print(f"exit_code={exit_code}")
    sys.exit(0 if exit_code == 1 else 1)
except TimeoutError as e:
    print(f"TIMEOUT: {e}")
    sys.exit(2)
