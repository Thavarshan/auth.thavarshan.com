"""Cryptographic and token primitives used by the authentication service.

This layer owns key loading, access-token signing and verification, and opaque
token generation and hashing. It does not depend on HTTP or persistence.
"""
