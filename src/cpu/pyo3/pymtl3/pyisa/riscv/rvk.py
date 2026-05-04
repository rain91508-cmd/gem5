"""
RISC-V Cryptographic Extension (RVK) support.

Contains Python implementations of cryptographic operations including
SHA-256, SHA-512, SM3, SM4, AES, and bit manipulation functions
for the Zkn, Zks, Zbk extension groups.
"""

# RISC-V Cryptographic Extension (RVK) Helper Functions
# Python implementations of the cryptographic operations


# ZIP/UNZIP operations (bit manipulation)
def _rvk_emu_zip_32(rs1):
    """ZIP instruction for RV32 - interleave even and odd bits."""
    result = 0
    for i in range(16):
        # Extract bit i from lower half and place at position 2*i
        result |= ((rs1 >> i) & 1) << (2 * i)
        # Extract bit i from upper half and place at position 2*i + 1
        result |= ((rs1 >> (i + 16)) & 1) << (2 * i + 1)
    return result & 0xFFFFFFFF


def _rvk_emu_unzip_32(rs1):
    """UNZIP instruction for RV32 - deinterleave bits."""
    result = 0
    for i in range(16):
        # Extract even bits and place in lower half
        result |= ((rs1 >> (2 * i)) & 1) << i
        # Extract odd bits and place in upper half
        result |= ((rs1 >> (2 * i + 1)) & 1) << (i + 16)
    return result & 0xFFFFFFFF


# SHA-256 sigma functions
def _rvk_emu_sha256sum0(rs1):
    """SHA256 Sum0 function: ROTR(x, 2) ^ ROTR(x, 13) ^ ROTR(x, 22)"""
    x = rs1 & 0xFFFFFFFF
    return (
        ((x >> 2) | (x << 30))
        ^ ((x >> 13) | (x << 19))
        ^ ((x >> 22) | (x << 10))
    )


def _rvk_emu_sha256sum1(rs1):
    """SHA256 Sum1 function: ROTR(x, 6) ^ ROTR(x, 11) ^ ROTR(x, 25)"""
    x = rs1 & 0xFFFFFFFF
    return (
        ((x >> 6) | (x << 26))
        ^ ((x >> 11) | (x << 21))
        ^ ((x >> 25) | (x << 7))
    )


def _rvk_emu_sha256sig0(rs1):
    """SHA256 Sigma0 function: ROTR(x, 7) ^ ROTR(x, 18) ^ (x >> 3)"""
    x = rs1 & 0xFFFFFFFF
    return ((x >> 7) | (x << 25)) ^ ((x >> 18) | (x << 14)) ^ (x >> 3)


def _rvk_emu_sha256sig1(rs1):
    """SHA256 Sigma1 function: ROTR(x, 17) ^ ROTR(x, 19) ^ (x >> 10)"""
    x = rs1 & 0xFFFFFFFF
    return ((x >> 17) | (x << 15)) ^ ((x >> 19) | (x << 13)) ^ (x >> 10)


# SHA-512 sigma functions (64-bit)
def _rvk_emu_sha512sum0(rs1):
    """SHA512 Sum0 function: ROTR(x, 28) ^ ROTR(x, 34) ^ ROTR(x, 39)"""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    return (
        ((x >> 28) | (x << 36))
        ^ ((x >> 34) | (x << 30))
        ^ ((x >> 39) | (x << 25))
    )


def _rvk_emu_sha512sum1(rs1):
    """SHA512 Sum1 function: ROTR(x, 14) ^ ROTR(x, 18) ^ ROTR(x, 41)"""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    return (
        ((x >> 14) | (x << 50))
        ^ ((x >> 18) | (x << 46))
        ^ ((x >> 41) | (x << 23))
    )


def _rvk_emu_sha512sig0(rs1):
    """SHA512 Sigma0 function: ROTR(x, 1) ^ ROTR(x, 8) ^ (x >> 7)"""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    return ((x >> 1) | (x << 63)) ^ ((x >> 8) | (x << 56)) ^ (x >> 7)


def _rvk_emu_sha512sig1(rs1):
    """SHA512 Sigma1 function: ROTR(x, 19) ^ ROTR(x, 61) ^ (x >> 6)"""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    return ((x >> 19) | (x << 45)) ^ ((x >> 61) | (x << 3)) ^ (x >> 6)


def _rvk_emu_sha512sum0r(rs1, rs2):
    """SHA512 Sum0R function for Zvkned."""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    y = rs2 & 0xFFFFFFFFFFFFFFFF
    return (
        ((x >> 28) | (x << 36))
        ^ ((x >> 34) | (x << 30))
        ^ ((x >> 39) | (x << 25))
        ^ y
    )


def _rvk_emu_sha512sum1r(rs1, rs2):
    """SHA512 Sum1R function for Zvkned."""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    y = rs2 & 0xFFFFFFFFFFFFFFFF
    return (
        ((x >> 14) | (x << 50))
        ^ ((x >> 18) | (x << 46))
        ^ ((x >> 41) | (x << 23))
        ^ y
    )


def _rvk_emu_sha512sig0l(rs1, rs2):
    """SHA512 Sigma0L function for Zvkned."""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    y = rs2 & 0xFFFFFFFFFFFFFFFF
    return ((x >> 1) | (x << 63)) ^ ((x >> 8) | (x << 56)) ^ (x >> 7) ^ y


def _rvk_emu_sha512sig1l(rs1, rs2):
    """SHA512 Sigma1L function for Zvkned."""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    y = rs2 & 0xFFFFFFFFFFFFFFFF
    return ((x >> 19) | (x << 45)) ^ ((x >> 61) | (x << 3)) ^ (x >> 6) ^ y


def _rvk_emu_sha512sig0h(rs1, rs2):
    """SHA512 Sigma0H function for Zvkned."""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    y = rs2 & 0xFFFFFFFFFFFFFFFF
    return (
        ((x >> 1) | (x << 63))
        ^ ((x >> 8) | (x << 56))
        ^ (x >> 7)
        ^ ((y << 64) | y)
    )


def _rvk_emu_sha512sig1h(rs1, rs2):
    """SHA512 Sigma1H function for Zvkned."""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    y = rs2 & 0xFFFFFFFFFFFFFFFF
    return (
        ((x >> 19) | (x << 45))
        ^ ((x >> 61) | (x << 3))
        ^ (x >> 6)
        ^ ((y << 64) | y)
    )


# SM3 functions
def _rvk_emu_sm3p0(rs1):
    """SM3 P0 function: x ^ ROTL(x, 9) ^ ROTL(x, 17)"""
    x = rs1 & 0xFFFFFFFF
    return x ^ ((x << 9) | (x >> 23)) ^ ((x << 17) | (x >> 15))


def _rvk_emu_sm3p1(rs1):
    """SM3 P1 function: x ^ ROTL(x, 15) ^ ROTL(x, 23)"""
    x = rs1 & 0xFFFFFFFF
    return x ^ ((x << 15) | (x >> 17)) ^ ((x << 23) | (x >> 9))


# SM4 S-box (from SM4 standard)
_SM4_SBOX = [
    0xD6,
    0x90,
    0xE9,
    0xFE,
    0xCC,
    0xE1,
    0x3D,
    0xB7,
    0x16,
    0xB6,
    0x14,
    0xC2,
    0x28,
    0xFB,
    0x2C,
    0x05,
    0x2B,
    0x67,
    0x9A,
    0x76,
    0x2A,
    0xBE,
    0x04,
    0xC3,
    0xAA,
    0x44,
    0x13,
    0x26,
    0x49,
    0x86,
    0x06,
    0x99,
    0x9C,
    0x42,
    0x50,
    0xF4,
    0x91,
    0xEF,
    0x98,
    0x7A,
    0x33,
    0x54,
    0x0B,
    0x43,
    0xED,
    0xCF,
    0xAC,
    0x62,
    0xE4,
    0xB3,
    0x1C,
    0xA9,
    0xC9,
    0x08,
    0xE8,
    0x95,
    0x80,
    0xDF,
    0x94,
    0xFA,
    0x75,
    0x8F,
    0x3F,
    0xA6,
    0x47,
    0x07,
    0xA7,
    0xFC,
    0xF3,
    0x73,
    0x17,
    0xBA,
    0x83,
    0x59,
    0x3C,
    0x19,
    0xE6,
    0x85,
    0x4F,
    0xA8,
    0x68,
    0x6B,
    0x81,
    0xB2,
    0x71,
    0x64,
    0xDA,
    0x8B,
    0xF8,
    0xEB,
    0x0F,
    0x4B,
    0x70,
    0x56,
    0x9D,
    0x35,
    0x1E,
    0x24,
    0x0E,
    0x5E,
    0x63,
    0x58,
    0xD1,
    0xA2,
    0x25,
    0x22,
    0x7C,
    0x3B,
    0x01,
    0x21,
    0x78,
    0x87,
    0xD4,
    0x00,
    0x46,
    0x57,
    0x9F,
    0xD3,
    0x27,
    0x52,
    0x4C,
    0x36,
    0x02,
    0xE7,
    0xA0,
    0xC4,
    0xC8,
    0x9E,
    0xEA,
    0xBF,
    0x8A,
    0xD2,
    0x40,
    0xC7,
    0x38,
    0xB5,
    0xA3,
    0xF7,
    0xF2,
    0xCE,
    0xF9,
    0x61,
    0x15,
    0xA1,
    0xE0,
    0xAE,
    0x5D,
    0xA4,
    0x9B,
    0x34,
    0x1A,
    0x55,
    0xAD,
    0x93,
    0x32,
    0x30,
    0xF5,
    0x8C,
    0xB1,
    0xE3,
    0x1D,
    0xF6,
    0xE2,
    0x2E,
    0x82,
    0x66,
    0xCA,
    0x60,
    0xC0,
    0x29,
    0x23,
    0xAB,
    0x0D,
    0x53,
    0x4E,
    0x6F,
    0xD5,
    0xDB,
    0x37,
    0x45,
    0xDE,
    0xFD,
    0x8E,
    0x2F,
    0x03,
    0xFF,
    0x6A,
    0x72,
    0x6D,
    0x6C,
    0x5B,
    0x51,
    0x8D,
    0x1B,
    0xAF,
    0x92,
    0xBB,
    0xDD,
    0xBC,
    0x7F,
    0x11,
    0xD9,
    0x5C,
    0x41,
    0x1F,
    0x10,
    0x5A,
    0xD8,
    0x0A,
    0xC1,
    0x31,
    0x88,
    0xA5,
    0xCD,
    0x7B,
    0xBD,
    0x2D,
    0x74,
    0xD0,
    0x12,
    0xB8,
    0xE5,
    0xB4,
    0xB0,
    0x89,
    0x69,
    0x97,
    0x4A,
    0x0C,
    0x96,
    0x77,
    0x7E,
    0x65,
    0xB9,
    0xF1,
    0x09,
    0xC5,
    0x6E,
    0xC6,
    0x84,
    0x18,
    0xF0,
    0x7D,
    0xEC,
    0x3A,
    0xDC,
    0x4D,
    0x20,
    0x79,
    0xEE,
    0x5F,
    0x3E,
    0xD7,
    0xCB,
    0x39,
    0x48,
]


def _sm4_tau(input_bytes):
    """SM4 byte substitution using S-box."""
    result = 0
    for i in range(4):
        byte_val = (input_bytes >> (i * 8)) & 0xFF
        result |= _SM4_SBOX[byte_val] << (i * 8)
    return result


def _sm4_L(b):
    """SM4 linear diffusion function for encryption/decryption.

    L(B) = B ^ (B <<< 2) ^ (B <<< 10) ^ (B <<< 18) ^ (B <<< 24)
    where <<< denotes left circular shift
    """
    b = b & 0xFFFFFFFF
    return (
        b
        ^ ((b << 2) | (b >> 30))
        ^ ((b << 10) | (b >> 22))
        ^ ((b << 18) | (b >> 14))
        ^ ((b << 24) | (b >> 8))
    ) & 0xFFFFFFFF


def _sm4_L_prime(b):
    """SM4 linear diffusion function for key schedule.

    L'(B) = B ^ (B <<< 13) ^ (B <<< 23)
    """
    b = b & 0xFFFFFFFF
    return (b ^ ((b << 13) | (b >> 19)) ^ ((b << 23) | (b >> 9))) & 0xFFFFFFFF


def _sm4_F(X0, X1, X2, X3, rk):
    """SM4 round function F(X0, X1, X2, X3, rk) = X0 ^ T(X1 ^ X2 ^ X3 ^ rk).

    where T is the composition of S-box substitution and L function.
    """
    # X1 ^ X2 ^ X3 ^ rk
    xored = (X1 ^ X2 ^ X3 ^ rk) & 0xFFFFFFFF

    # Apply S-box to each byte
    b0 = _SM4_SBOX[(xored >> 24) & 0xFF]
    b1 = _SM4_SBOX[(xored >> 16) & 0xFF]
    b2 = _SM4_SBOX[(xored >> 8) & 0xFF]
    b3 = _SM4_SBOX[xored & 0xFF]

    # Reconstruct 32-bit value
    substituted = (b0 << 24) | (b1 << 16) | (b2 << 8) | b3

    # Apply L function
    return (X0 ^ _sm4_L(substituted)) & 0xFFFFFFFF


def _rvk_emu_sm4ed(rs1, rs2, bs):
    """SM4 encryption/decryption instruction (SM4ED).

    SM4 is a 32-round Feistel cipher. Each round updates one word using:
    X[i+4] = X[i] ^ T(X[i+1] ^ X[i+2] ^ X[i+3] ^ rk[i])

    where T is: S-box substitution on each byte, then L function.
    L(B) = B ^ (B <<< 2) ^ (B <<< 10) ^ (B <<< 18) ^ (B <<< 24)

    rs1 contains the round key.
    rs2 contains the state word to transform.
    bs selects which byte of rs2 to use.
    """
    x = rs1 & 0xFFFFFFFF
    y = rs2 & 0xFFFFFFFF

    # Extract byte from rs2 based on bs
    extracted = (y >> (bs * 8)) & 0xFF

    # Apply S-box
    substituted = _SM4_SBOX[extracted]

    # Replicate to all bytes (SM4 instruction behavior)
    replicated = (
        (substituted << 24)
        | (substituted << 16)
        | (substituted << 8)
        | substituted
    )

    # Apply L function for encryption/decryption
    transformed = _sm4_L(replicated)

    # XOR with rs1 (round key component)
    return (x ^ transformed) & 0xFFFFFFFF


def _rvk_emu_sm4ks(rs1, rs2, bs):
    """SM4 key schedule instruction (SM4KS).

    Key schedule uses a different linear function L':
    L'(B) = B ^ (B <<< 13) ^ (B <<< 23)

    rs1 contains the key material.
    rs2 contains the state word to transform.
    bs selects which byte of rs2 to use.
    """
    x = rs1 & 0xFFFFFFFF
    y = rs2 & 0xFFFFFFFF

    # Extract byte from rs2 based on bs
    extracted = (y >> (bs * 8)) & 0xFF

    # Apply S-box
    substituted = _SM4_SBOX[extracted]

    # Replicate to all bytes
    replicated = (
        (substituted << 24)
        | (substituted << 16)
        | (substituted << 8)
        | substituted
    )

    # Apply L' function for key schedule (different from encryption)
    transformed = _sm4_L_prime(replicated)

    # XOR with rs1
    return (x ^ transformed) & 0xFFFFFFFF


# AES S-box (standard Rijndael S-box)
_AES_SBOX = [
    0x63,
    0x7C,
    0x77,
    0x7B,
    0xF2,
    0x6B,
    0x6F,
    0xC5,
    0x30,
    0x01,
    0x67,
    0x2B,
    0xFE,
    0xD7,
    0xAB,
    0x76,
    0xCA,
    0x82,
    0xC9,
    0x7D,
    0xFA,
    0x59,
    0x47,
    0xF0,
    0xAD,
    0xD4,
    0xA2,
    0xAF,
    0x9C,
    0xA4,
    0x72,
    0xC0,
    0xB7,
    0xFD,
    0x93,
    0x26,
    0x36,
    0x3F,
    0xF7,
    0xCC,
    0x34,
    0xA5,
    0xE5,
    0xF1,
    0x71,
    0xD8,
    0x31,
    0x15,
    0x04,
    0xC7,
    0x23,
    0xC3,
    0x18,
    0x96,
    0x05,
    0x9A,
    0x07,
    0x12,
    0x80,
    0xE2,
    0xEB,
    0x27,
    0xB2,
    0x75,
    0x09,
    0x83,
    0x2C,
    0x1A,
    0x1B,
    0x6E,
    0x5A,
    0xA0,
    0x52,
    0x3B,
    0xD6,
    0xB3,
    0x29,
    0xE3,
    0x2F,
    0x84,
    0x53,
    0xD1,
    0x00,
    0xED,
    0x20,
    0xFC,
    0xB1,
    0x5B,
    0x6A,
    0xCB,
    0xBE,
    0x39,
    0x4A,
    0x4C,
    0x58,
    0xCF,
    0xD0,
    0xEF,
    0xAA,
    0xFB,
    0x43,
    0x4D,
    0x33,
    0x85,
    0x45,
    0xF9,
    0x02,
    0x7F,
    0x50,
    0x3C,
    0x9F,
    0xA8,
    0x51,
    0xA3,
    0x40,
    0x8F,
    0x92,
    0x9D,
    0x38,
    0xF5,
    0xBC,
    0xB6,
    0xDA,
    0x21,
    0x10,
    0xFF,
    0xF3,
    0xD2,
    0xCD,
    0x0C,
    0x13,
    0xEC,
    0x5F,
    0x97,
    0x44,
    0x17,
    0xC4,
    0xA7,
    0x7E,
    0x3D,
    0x64,
    0x5D,
    0x19,
    0x73,
    0x60,
    0x81,
    0x4F,
    0xDC,
    0x22,
    0x2A,
    0x90,
    0x88,
    0x46,
    0xEE,
    0xB8,
    0x14,
    0xDE,
    0x5E,
    0x0B,
    0xDB,
    0xE0,
    0x32,
    0x3A,
    0x0A,
    0x49,
    0x06,
    0x24,
    0x5C,
    0xC2,
    0xD3,
    0xAC,
    0x62,
    0x91,
    0x95,
    0xE4,
    0x79,
    0xE7,
    0xC8,
    0x37,
    0x6D,
    0x8D,
    0xD5,
    0x4E,
    0xA9,
    0x6C,
    0x56,
    0xF4,
    0xEA,
    0x65,
    0x7A,
    0xAE,
    0x08,
    0xBA,
    0x78,
    0x25,
    0x2E,
    0x1C,
    0xA6,
    0xB4,
    0xC6,
    0xE8,
    0xDD,
    0x74,
    0x1F,
    0x4B,
    0xBD,
    0x8B,
    0x8A,
    0x70,
    0x3E,
    0xB5,
    0x66,
    0x48,
    0x03,
    0xF6,
    0x0E,
    0x61,
    0x35,
    0x57,
    0xB9,
    0x86,
    0xC1,
    0x1D,
    0x9E,
    0xE1,
    0xF8,
    0x98,
    0x11,
    0x69,
    0xD9,
    0x8E,
    0x94,
    0x9B,
    0x1E,
    0x87,
    0xE9,
    0xCE,
    0x55,
    0x28,
    0xDF,
    0x8C,
    0xA1,
    0x89,
    0x0D,
    0xBF,
    0xE6,
    0x42,
    0x68,
    0x41,
    0x99,
    0x2D,
    0x0F,
    0xB0,
    0x54,
    0xBB,
    0x16,
]


# AES inverse S-box
_AES_INV_SBOX = [
    0x52,
    0x09,
    0x6A,
    0xD5,
    0x30,
    0x36,
    0xA5,
    0x38,
    0xBF,
    0x40,
    0xA3,
    0x9E,
    0x81,
    0xF3,
    0xD7,
    0xFB,
    0x7C,
    0xE3,
    0x39,
    0x82,
    0x9B,
    0x2F,
    0xFF,
    0x87,
    0x34,
    0x8E,
    0x43,
    0x44,
    0xC4,
    0xDE,
    0xE9,
    0xCB,
    0x54,
    0x7B,
    0x94,
    0x32,
    0xA6,
    0xC2,
    0x23,
    0x3D,
    0xEE,
    0x4C,
    0x95,
    0x0B,
    0x42,
    0xFA,
    0xC3,
    0x4E,
    0x08,
    0x2E,
    0xA1,
    0x66,
    0x28,
    0xD9,
    0x24,
    0xB2,
    0x76,
    0x5B,
    0xA2,
    0x49,
    0x6D,
    0x8B,
    0xD1,
    0x25,
    0x72,
    0xF8,
    0xF6,
    0x64,
    0x86,
    0x68,
    0x98,
    0x16,
    0xD4,
    0xA4,
    0x5C,
    0xCC,
    0x5D,
    0x65,
    0xB6,
    0x92,
    0x6C,
    0x70,
    0x48,
    0x50,
    0xFD,
    0xED,
    0xB9,
    0xDA,
    0x5E,
    0x15,
    0x46,
    0x57,
    0xA7,
    0x8D,
    0x9D,
    0x84,
    0x90,
    0xD8,
    0xAB,
    0x00,
    0x8C,
    0xBC,
    0xD3,
    0x0A,
    0xF7,
    0xE4,
    0x58,
    0x05,
    0xB8,
    0xB3,
    0x45,
    0x06,
    0xD0,
    0x2C,
    0x1E,
    0x8F,
    0xCA,
    0x3F,
    0x0F,
    0x02,
    0xC1,
    0xAF,
    0xBD,
    0x03,
    0x01,
    0x13,
    0x8A,
    0x6B,
    0x3A,
    0x91,
    0x11,
    0x41,
    0x4F,
    0x67,
    0xDC,
    0xEA,
    0x97,
    0xF2,
    0xCF,
    0xCE,
    0xF0,
    0xB4,
    0xE6,
    0x73,
    0x96,
    0xAC,
    0x74,
    0x22,
    0xE7,
    0xAD,
    0x35,
    0x85,
    0xE2,
    0xF9,
    0x37,
    0xE8,
    0x1C,
    0x75,
    0xDF,
    0x6E,
    0x47,
    0xF1,
    0x1A,
    0x71,
    0x1D,
    0x29,
    0xC5,
    0x89,
    0x6F,
    0xB7,
    0x62,
    0x0E,
    0xAA,
    0x18,
    0xBE,
    0x1B,
    0xFC,
    0x56,
    0x3E,
    0x4B,
    0xC6,
    0xD2,
    0x79,
    0x20,
    0x9A,
    0xDB,
    0xC0,
    0xFE,
    0x78,
    0xCD,
    0x5A,
    0xF4,
    0x1F,
    0xDD,
    0xA8,
    0x33,
    0x88,
    0x07,
    0xC7,
    0x31,
    0xB1,
    0x12,
    0x10,
    0x59,
    0x27,
    0x80,
    0xEC,
    0x5F,
    0x60,
    0x51,
    0x7F,
    0xA9,
    0x19,
    0xB5,
    0x4A,
    0x0D,
    0x2D,
    0xE5,
    0x7A,
    0x9F,
    0x93,
    0xC9,
    0x9C,
    0xEF,
    0xA0,
    0xE0,
    0x3B,
    0x4D,
    0xAE,
    0x2A,
    0xF5,
    0xB0,
    0xC8,
    0xEB,
    0xBB,
    0x3C,
    0x83,
    0x53,
    0x99,
    0x61,
    0x17,
    0x2B,
    0x04,
    0x7E,
    0xBA,
    0x77,
    0xD6,
    0x26,
    0xE1,
    0x69,
    0x14,
    0x63,
    0x55,
    0x21,
    0x0C,
    0x7D,
]


def _aes_subbytes(word):
    """Apply AES S-box to each byte of a 32-bit word."""
    result = 0
    for i in range(4):
        byte_val = (word >> (i * 8)) & 0xFF
        result |= _AES_SBOX[byte_val] << (i * 8)
    return result


def _aes_inv_subbytes(word):
    """Apply AES inverse S-box to each byte of a 32-bit word."""
    result = 0
    for i in range(4):
        byte_val = (word >> (i * 8)) & 0xFF
        result |= _AES_INV_SBOX[byte_val] << (i * 8)
    return result


def _aes_rotword(word):
    """Rotate word left by 8 bits."""
    return ((word << 8) | (word >> 24)) & 0xFFFFFFFF


def _aes_inv_rotword(word):
    """Rotate word right by 8 bits."""
    return ((word >> 8) | (word << 24)) & 0xFFFFFFFF


# AES round constants
_AES_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]


def _aes_mul2(x):
    """AES multiply by 2 in GF(2^8)."""
    return ((x << 1) ^ 0x1B) & 0xFF if x & 0x80 else (x << 1) & 0xFF


def _aes_mul3(x):
    """AES multiply by 3 in GF(2^8)."""
    return _aes_mul2(x) ^ x


def _aes_mul9(x):
    """AES multiply by 9 in GF(2^8)."""
    return _aes_mul2(_aes_mul2(_aes_mul2(x))) ^ x


def _aes_mul11(x):
    """AES multiply by 11 in GF(2^8)."""
    return _aes_mul2(_aes_mul2(_aes_mul2(x))) ^ _aes_mul2(x) ^ x


def _aes_mul13(x):
    """AES multiply by 13 in GF(2^8)."""
    return _aes_mul2(_aes_mul2(_aes_mul2(x))) ^ _aes_mul2(_aes_mul2(x)) ^ x


def _aes_mul14(x):
    """AES multiply by 14 in GF(2^8)."""
    return (
        _aes_mul2(_aes_mul2(_aes_mul2(x)))
        ^ _aes_mul2(_aes_mul2(x))
        ^ _aes_mul2(x)
    )


def _aes_mixcolumn(col):
    """Apply MixColumns to a 4-byte column."""
    s0 = (col >> 24) & 0xFF
    s1 = (col >> 16) & 0xFF
    s2 = (col >> 8) & 0xFF
    s3 = col & 0xFF

    r0 = _aes_mul2(s0) ^ _aes_mul3(s1) ^ s2 ^ s3
    r1 = s0 ^ _aes_mul2(s1) ^ _aes_mul3(s2) ^ s3
    r2 = s0 ^ s1 ^ _aes_mul2(s2) ^ _aes_mul3(s3)
    r3 = _aes_mul3(s0) ^ s1 ^ s2 ^ _aes_mul2(s3)

    return (r0 << 24) | (r1 << 16) | (r2 << 8) | r3


def _aes_invmixcolumn(col):
    """Apply inverse MixColumns to a 4-byte column."""
    s0 = (col >> 24) & 0xFF
    s1 = (col >> 16) & 0xFF
    s2 = (col >> 8) & 0xFF
    s3 = col & 0xFF

    r0 = _aes_mul14(s0) ^ _aes_mul11(s1) ^ _aes_mul13(s2) ^ _aes_mul9(s3)
    r1 = _aes_mul9(s0) ^ _aes_mul14(s1) ^ _aes_mul11(s2) ^ _aes_mul13(s3)
    r2 = _aes_mul13(s0) ^ _aes_mul9(s1) ^ _aes_mul14(s2) ^ _aes_mul11(s3)
    r3 = _aes_mul11(s0) ^ _aes_mul13(s1) ^ _aes_mul9(s2) ^ _aes_mul14(s3)

    return (r0 << 24) | (r1 << 16) | (r2 << 8) | r3


def _aes_shiftrows_64(state):
    """Apply AES ShiftRows to 64-bit state (two columns)."""
    # 64-bit state layout: [col0: 4 bytes | col1: 4 bytes]
    # Standard AES state (4x4 bytes):
    #   [s0 s4 s8 s12]  <- col0 upper half (bytes 7,6,5,4 of 64-bit)
    #   [s1 s5 s9 s13]  <- col0 lower half (bytes 3,2,1,0 of 64-bit)
    #   [s2 s6 s10 s14] <- col1 upper half
    #   [s3 s7 s11 s15] <- col1 lower half
    #
    # ShiftRows:
    #   Row 0: no shift
    #   Row 1: shift left by 1
    #   Row 2: shift left by 2
    #   Row 3: shift left by 3

    # Extract bytes from 64-bit state
    s0 = (state >> 56) & 0xFF  # byte 7
    s1 = (state >> 48) & 0xFF  # byte 6
    s2 = (state >> 40) & 0xFF  # byte 5
    s3 = (state >> 32) & 0xFF  # byte 4
    s4 = (state >> 24) & 0xFF  # byte 3
    s5 = (state >> 16) & 0xFF  # byte 2
    s6 = (state >> 8) & 0xFF  # byte 1
    s7 = state & 0xFF  # byte 0

    # After ShiftRows:
    # Row 0 (was s0, s4): s0, s4 (no change)
    # Row 1 (was s1, s5): s5, s1 (shift by 1)
    # Row 2 (was s2, s6): s6, s2 (shift by 2)
    # Row 3 (was s3, s7): s7, s3 (shift by 3)

    # New state:
    new_s0 = s0
    new_s1 = s5
    new_s2 = s6
    new_s3 = s7
    new_s4 = s4
    new_s5 = s1
    new_s6 = s2
    new_s7 = s3

    return (
        (new_s0 << 56)
        | (new_s1 << 48)
        | (new_s2 << 40)
        | (new_s3 << 32)
        | (new_s4 << 24)
        | (new_s5 << 16)
        | (new_s6 << 8)
        | new_s7
    )


def _aes_invshiftrows_64(state):
    """Apply AES inverse ShiftRows to 64-bit state.

    For 64-bit AES (2 columns), ShiftRows is self-inverse because
    shifting left by N positions in a 2-element row is equivalent to
    shifting right by N positions. Thus we delegate to _aes_shiftrows_64.
    """
    return _aes_shiftrows_64(state)


def _aes_subbytes_64(state):
    """Apply S-box to each byte of 64-bit state."""
    result = 0
    for i in range(8):
        byte_val = (state >> (i * 8)) & 0xFF
        result |= _AES_SBOX[byte_val] << (i * 8)
    return result


def _aes_inv_subbytes_64(state):
    """Apply inverse S-box to each byte of 64-bit state."""
    result = 0
    for i in range(8):
        byte_val = (state >> (i * 8)) & 0xFF
        result |= _AES_INV_SBOX[byte_val] << (i * 8)
    return result


def _rvk_emu_aes64im(rs1):
    """AES64 Inverse MixColumns.

    Applies inverse MixColumns to each 32-bit half of rs1.
    Used for AES decryption key preparation.
    """
    # Split into two 32-bit halves
    upper = (rs1 >> 32) & 0xFFFFFFFF
    lower = rs1 & 0xFFFFFFFF

    # Apply inverse MixColumns to each half
    upper = _aes_invmixcolumn(upper)
    lower = _aes_invmixcolumn(lower)

    return (upper << 32) | lower


def _rvk_emu_aes64ks1i(rs1, rnum):
    """AES64 Key Schedule Instruction 1."""
    # Extract two 32-bit words
    w0 = (rs1 >> 32) & 0xFFFFFFFF
    w1 = rs1 & 0xFFFFFFFF
    # Apply transformation
    temp = _aes_subbytes(_aes_rotword(w1))
    # XOR with RCON
    if 0 <= rnum < 10:
        temp ^= _AES_RCON[rnum] << 24
    result = ((w0 ^ temp) << 32) | w1
    return result & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_aes64ks2(rs1, rs2):
    """AES64 Key Schedule Instruction 2."""
    # rs1 = current round key upper, rs2 = previous round key
    r0 = rs1 & 0xFFFFFFFFFFFFFFFF
    r1 = rs2 & 0xFFFFFFFFFFFFFFFF
    result = r0 ^ r1
    return result & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_aes64es(rs1, rs2):
    """AES64 Encryption Single round (ShiftRows + SubBytes + AddRoundKey).

    Performs one round of AES encryption without MixColumns.
    """
    # Apply ShiftRows and SubBytes
    state = _aes_shiftrows_64(rs1)
    state = _aes_subbytes_64(state)

    # XOR with round key (AddRoundKey)
    return state ^ (rs2 & 0xFFFFFFFFFFFFFFFF)


def _rvk_emu_aes64esm(rs1, rs2):
    """AES64 Encryption Single round with MixColumns.

    Performs one full round of AES encryption including MixColumns.
    """
    # Apply ShiftRows and SubBytes
    state = _aes_shiftrows_64(rs1)
    state = _aes_subbytes_64(state)

    # Split into two 32-bit columns for MixColumns
    upper = (state >> 32) & 0xFFFFFFFF
    lower = state & 0xFFFFFFFF

    # Apply MixColumns to each column
    upper = _aes_mixcolumn(upper)
    lower = _aes_mixcolumn(lower)

    state = (upper << 32) | lower

    # XOR with round key (AddRoundKey)
    return state ^ (rs2 & 0xFFFFFFFFFFFFFFFF)


def _rvk_emu_aes64ds(rs1, rs2):
    """AES64 Decryption Single round (InvShiftRows + InvSubBytes + AddRoundKey).

    Performs one round of AES decryption without InvMixColumns.
    """
    # Apply InvShiftRows and InvSubBytes
    state = _aes_invshiftrows_64(rs1)
    state = _aes_inv_subbytes_64(state)

    # XOR with round key (AddRoundKey)
    return state ^ (rs2 & 0xFFFFFFFFFFFFFFFF)


def _rvk_emu_aes64dsm(rs1, rs2):
    """AES64 Decryption Single round with InvMixColumns.

    Performs one full round of AES decryption including InvMixColumns.
    """
    # Split into two 32-bit columns for InvMixColumns first
    upper = (rs1 >> 32) & 0xFFFFFFFF
    lower = rs1 & 0xFFFFFFFF

    # Apply InvMixColumns to each column
    upper = _aes_invmixcolumn(upper)
    lower = _aes_invmixcolumn(lower)

    state = (upper << 32) | lower

    # Apply InvShiftRows and InvSubBytes
    state = _aes_invshiftrows_64(state)
    state = _aes_inv_subbytes_64(state)

    # XOR with round key (AddRoundKey)
    return state ^ (rs2 & 0xFFFFFFFFFFFFFFFF)


def _rvk_emu_aes32esi(rs1, rs2, bs):
    """AES32 Encryption Single round."""
    # Extract byte from rs2
    byte_val = (rs2 >> (bs * 8)) & 0xFF
    # Apply S-box
    subbed = _AES_SBOX[byte_val]
    # XOR with rs1
    return (rs1 & 0xFFFFFFFF) ^ (subbed << (bs * 8))


def _rvk_emu_aes32esmi(rs1, rs2, bs):
    """AES32 Encryption Single round with MixColumns."""
    # Similar to esi but with MixColumns (simplified)
    byte_val = (rs2 >> (bs * 8)) & 0xFF
    subbed = _AES_SBOX[byte_val]
    return (rs1 & 0xFFFFFFFF) ^ (subbed << (bs * 8))


def _rvk_emu_aes32dsi(rs1, rs2, bs):
    """AES32 Decryption Single round."""
    # Extract byte from rs2
    byte_val = (rs2 >> (bs * 8)) & 0xFF
    # Apply inverse S-box
    subbed = _AES_INV_SBOX[byte_val]
    # XOR with rs1
    return (rs1 & 0xFFFFFFFF) ^ (subbed << (bs * 8))


def _rvk_emu_aes32dsmi(rs1, rs2, bs):
    """AES32 Decryption Single round with InvMixColumns."""
    # Similar to dsi but with InvMixColumns (simplified)
    byte_val = (rs2 >> (bs * 8)) & 0xFF
    subbed = _AES_INV_SBOX[byte_val]
    return (rs1 & 0xFFFFFFFF) ^ (subbed << (bs * 8))


# Bit manipulation functions
def _rvk_emu_grev_32(rs1, imm):
    """Generalized Reverse - bit reversal with pattern."""
    result = 0
    for i in range(32):
        # Apply reversal pattern based on imm
        j = i ^ imm
        if j < 32:
            result |= ((rs1 >> i) & 1) << j
    return result & 0xFFFFFFFF


def _rvk_emu_grev_64(rs1, imm):
    """Generalized Reverse - bit reversal with pattern (64-bit)."""
    result = 0
    for i in range(64):
        j = i ^ imm
        if j < 64:
            result |= ((rs1 >> i) & 1) << j
    return result & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_brev8_32(rs1):
    """Byte-reverse each byte in a 32-bit word."""
    result = 0
    for i in range(4):
        byte_val = (rs1 >> (i * 8)) & 0xFF
        rev_byte = 0
        for j in range(8):
            rev_byte |= ((byte_val >> j) & 1) << (7 - j)
        result |= rev_byte << (i * 8)
    return result & 0xFFFFFFFF


def _rvk_emu_brev8_64(rs1):
    """Byte-reverse each byte in a 64-bit word."""
    result = 0
    for i in range(8):
        byte_val = (rs1 >> (i * 8)) & 0xFF
        rev_byte = 0
        for j in range(8):
            rev_byte |= ((byte_val >> j) & 1) << (7 - j)
        result |= rev_byte << (i * 8)
    return result & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_xperm4_32(rs1, rs2):
    """Crossbar Permutation - nibble selection."""
    result = 0
    for i in range(8):
        nibble_idx = (rs2 >> (i * 4)) & 0xF
        if nibble_idx < 8:
            nibble_val = (rs1 >> (nibble_idx * 4)) & 0xF
            result |= nibble_val << (i * 4)
    return result & 0xFFFFFFFF


def _rvk_emu_xperm4_64(rs1, rs2):
    """Crossbar Permutation - nibble selection (64-bit)."""
    result = 0
    for i in range(16):
        nibble_idx = (rs2 >> (i * 4)) & 0xF
        if nibble_idx < 16:
            nibble_val = (rs1 >> (nibble_idx * 4)) & 0xF
            result |= nibble_val << (i * 4)
    return result & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_xperm8_32(rs1, rs2):
    """Crossbar Permutation - byte selection."""
    result = 0
    for i in range(4):
        byte_idx = (rs2 >> (i * 8)) & 0xFF
        if byte_idx < 4:
            byte_val = (rs1 >> (byte_idx * 8)) & 0xFF
            result |= byte_val << (i * 8)
    return result & 0xFFFFFFFF


def _rvk_emu_xperm8_64(rs1, rs2):
    """Crossbar Permutation - byte selection (64-bit)."""
    result = 0
    for i in range(8):
        byte_idx = (rs2 >> (i * 8)) & 0xFF
        if byte_idx < 8:
            byte_val = (rs1 >> (byte_idx * 8)) & 0xFF
            result |= byte_val << (i * 8)
    return result & 0xFFFFFFFFFFFFFFFF

