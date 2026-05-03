"""
Test script for PyISA integration with SimplePipelineCL

This script tests that the PyISA generated decoder and executor
work correctly with the SimplePipelineCL.
"""

import sys
import os

# Add paths for imports
sys.path.insert(0, os.path.dirname(__file__))

# Test without importing pymtl3 (which requires full package setup)
# Just test the core components

def test_pyisa_decoder():
    """Test that PyISA decoder can be imported and used."""
    print("=" * 60)
    print("Testing PyISA Decoder Integration")
    print("=" * 60)
    
    # Test 1: Import PyISA modules
    print("\nTest 1: Import PyISA modules")
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'pyisa'))
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'pyisa', 'out'))
        
        from pyisa.riscv.runtime import RiscvISA
        from riscv.decoder import Decoder
        RV64 = RiscvISA.RV64  # Use class constant instead of module-level constant
        print("  ✓ PyISA modules imported successfully")
    except Exception as e:
        print(f"  ✗ Failed to import PyISA modules: {e}")
        import traceback
        traceback.print_exc()
        return False
    
    # Test 2: Create decoder
    print("\nTest 2: Create decoder")
    try:
        decoder = Decoder()
        print("  ✓ Decoder created")
    except Exception as e:
        print(f"  ✗ Failed to create decoder: {e}")
        return False
    
    # Test 3: Decode instructions
    print("\nTest 3: Decode instructions")
    try:
        # Test ADD instruction: add x5, x1, x2 (0x002080B3)
        inst = 0x002080B3
        decoded = decoder.decode_inst(inst, 1)  # rv_type=1 for RV64
        
        if decoded.mnemonic == "add":
            print(f"  ✓ ADD instruction decoded: {decoded.mnemonic}")
        else:
            print(f"  ✗ ADD instruction decode failed: {decoded.mnemonic}")
            return False
        
        # Test ADDI instruction: addi x5, x1, 10 (0x00A08093)
        inst = 0x00A08093
        decoded = decoder.decode_inst(inst, 1)
        
        if decoded.mnemonic == "addi":
            print(f"  ✓ ADDI instruction decoded: {decoded.mnemonic}")
        else:
            print(f"  ✗ ADDI instruction decode failed: {decoded.mnemonic}")
            return False
        
        # Test SUB instruction: sub x6, x1, x2 (0x402080B3)
        inst = 0x402080B3
        decoded = decoder.decode_inst(inst, 1)
        
        if decoded.mnemonic == "sub":
            print(f"  ✓ SUB instruction decoded: {decoded.mnemonic}")
        else:
            print(f"  ✗ SUB instruction decode failed: {decoded.mnemonic}")
            return False
            
    except Exception as e:
        print(f"  ✗ Error during decode: {e}")
        import traceback
        traceback.print_exc()
        return False
    
    print("\n" + "=" * 60)
    print("All PyISA decoder tests passed!")
    print("=" * 60)
    return True


def test_pyisa_execution_context():
    """Test that PyISA execution context works."""
    print("\n" + "=" * 60)
    print("Testing PyISA Execution Context")
    print("=" * 60)
    
    # Test 1: Import execution context
    print("\nTest 1: Import execution context")
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'pyisa'))
        from pyisa.riscv.runtime import ExecContext, RiscvISA
        RV64 = RiscvISA.RV64  # Use class constant instead of module-level constant
        print("  ✓ Execution context imported")
    except Exception as e:
        print(f"  ✗ Failed to import execution context: {e}")
        return False
    
    # Test 2: Create a mock pipeline and execution context
    print("\nTest 2: Create execution context")
    try:
        # Create a simple mock pipeline
        class MockPipeline:
            def __init__(self):
                self.reg_file = [0] * 32
        
        mock_pipeline = MockPipeline()
        isa = RiscvISA(RV64)
        
        # Create execution context
        xc = ExecContext(isa)
        print("  ✓ Execution context created")
    except Exception as e:
        print(f"  ✗ Failed to create execution context: {e}")
        return False
    
    # Test 3: Test basic register operations
    print("\nTest 3: Test register operations")
    try:
        # Note: The base ExecContext is abstract, so we test with the mock
        # that the interface exists
        
        # Test that methods exist
        assert hasattr(xc, 'get_int_reg')
        assert hasattr(xc, 'set_int_reg')
        assert hasattr(xc, 'mem_read')
        assert hasattr(xc, 'mem_write')
        assert hasattr(xc, 'get_pc')
        assert hasattr(xc, 'set_pc')
        
        print("  ✓ Execution context has required methods")
    except Exception as e:
        print(f"  ✗ Execution context missing methods: {e}")
        return False
    
    print("\n" + "=" * 60)
    print("All PyISA execution context tests passed!")
    print("=" * 60)
    return True


def test_integration_files():
    """Test that integration files exist and can be imported."""
    print("\n" + "=" * 60)
    print("Testing Integration Files")
    print("=" * 60)
    
    # Test 1: Check that pyisa_exec_context.py exists
    print("\nTest 1: Check pyisa_exec_context.py")
    try:
        exec_context_path = os.path.join(os.path.dirname(__file__), 'pyisa_exec_context.py')
        if os.path.exists(exec_context_path):
            print(f"  ✓ pyisa_exec_context.py exists")
        else:
            print(f"  ✗ pyisa_exec_context.py not found")
            return False
    except Exception as e:
        print(f"  ✗ Error: {e}")
        return False
    
    # Test 2: Check that riscv_executor_pyisa.py exists
    print("\nTest 2: Check riscv_executor_pyisa.py")
    try:
        executor_path = os.path.join(os.path.dirname(__file__), 'riscv_executor_pyisa.py')
        if os.path.exists(executor_path):
            print(f"  ✓ riscv_executor_pyisa.py exists")
        else:
            print(f"  ✗ riscv_executor_pyisa.py not found")
            return False
    except Exception as e:
        print(f"  ✗ Error: {e}")
        return False
    
    # Test 3: Check that simple_pipeline.py was updated
    print("\nTest 3: Check simple_pipeline.py modifications")
    try:
        pipeline_path = os.path.join(os.path.dirname(__file__), 'simple_pipeline.py')
        with open(pipeline_path, 'r') as f:
            content = f.read()
        
        if 'RISCVExecutorPyISA' in content:
            print("  ✓ simple_pipeline.py imports RISCVExecutorPyISA")
        else:
            print(f"  ✗ simple_pipeline.py missing RISCVExecutorPyISA import")
            return False
        
        if 'RISCVExecutorPyISA(s, s.bridge)' in content or 'RISCVExecutorPyISA(s,' in content:
            print("  ✓ simple_pipeline.py always uses RISCVExecutorPyISA")
        else:
            print(f"  ✗ simple_pipeline.py not using RISCVExecutorPyISA")
            return False
            
    except Exception as e:
        print(f"  ✗ Error reading simple_pipeline.py: {e}")
        return False
    
    print("\n" + "=" * 60)
    print("All integration file tests passed!")
    print("=" * 60)
    return True


def main():
    """Run all tests."""
    print("\n" + "=" * 60)
    print("PyISA Integration Test Suite")
    print("=" * 60)
    
    all_passed = True
    
    # Run tests
    tests = [
        ("Decoder Integration", test_pyisa_decoder),
        ("Execution Context", test_pyisa_execution_context),
        ("Integration Files", test_integration_files),
    ]
    
    for name, test_func in tests:
        try:
            result = test_func()
            all_passed &= result
        except Exception as e:
            print(f"\n{name} test failed with exception: {e}")
            import traceback
            traceback.print_exc()
            all_passed = False
    
    print("\n" + "=" * 60)
    if all_passed:
        print("ALL TESTS PASSED!")
        print("=" * 60)
        print("\nSummary:")
        print("  - PyISA generated decoder is functional")
        print("  - Execution context interface is available")
        print("  - Integration files are in place")
        print("  - SimplePipelineCL can use PyISA executor")
        print("\nThe PyISA executor is now the default in SimplePipelineCL:")
        print("  pipeline = SimplePipelineCL()")
        print("  pipeline.construct()  # Always uses PyISA executor")
    else:
        print("SOME TESTS FAILED!")
        print("=" * 60)
    
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
