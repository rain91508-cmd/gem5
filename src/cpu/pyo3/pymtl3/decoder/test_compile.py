import os
import py_compile

generated_dir = os.path.join(os.path.dirname(__file__), "generated")

files_to_test = [
    "bitfields.py",
    "instructions.py",
    "decode_method.py",
    "decoder.py",
]

all_passed = True

for fname in files_to_test:
    fpath = os.path.join(generated_dir, fname)
    try:
        py_compile.compile(fpath, doraise=True)
        print(f"✓ {fname} passed")
    except Exception as e:
        print(f"✗ {fname} failed: {e}")
        all_passed = False

print("\n" + ("All tests passed!" if all_passed else "Some tests failed!"))
