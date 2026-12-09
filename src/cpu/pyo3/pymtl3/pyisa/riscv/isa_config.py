# ISA configuration of record for the checked-in generated
# artifacts under pyisa/out/. Generation (gen_riscv.py) emits
# from these values; the hand-written runtime reads them.
# VLEN is a configuration constant, currently fixed to 128
# (user ruling, 2026-12-07); the generated artifacts record it
# in static_isa.codon.abi.json's "vlen" stamp.
VLEN = 128
VLENB = VLEN // 8
