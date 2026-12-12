"""Shared write encoding retains truncation, byte order and byte snapshots."""

import pytest

from src.core.data_encoding import encode_write_data


@pytest.mark.parametrize(
    "value,size,expected",
    [
        (0, 4, b"\x00\x00\x00\x00"),
        (0x12345678, 4, b"\x78\x56\x34\x12"),
        (0x12345678, 2, b"\x78\x56"),
        (0x12345678, 1, b"\x78"),
        (-1, 4, b"\xff\xff\xff\xff"),
        (-128, 1, b"\x80"),
    ],
)
def test_integer_encoding(value, size, expected):
    assert encode_write_data(value, size) == expected


def test_byte_encoding_preserves_bytes_and_captures_mutable_input():
    assert encode_write_data(b"a\x00\xff", 3, write_byte=True) == b"a\x00\xff"
    source = bytearray(b"abcd")
    encoded = encode_write_data(source, 4, write_byte=True)
    source[:] = b"efgh"
    assert type(encoded) is bytes and encoded == b"abcd"


@pytest.mark.parametrize("data", [b"abc", b"abcde"])
def test_byte_length_must_match_size(data):
    with pytest.raises(ValueError, match="byte data length must match memory access size"):
        encode_write_data(data, 4, write_byte=True)
