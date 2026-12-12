"""Shared byte encoding for Cache and Memory writes."""


def encode_write_data(value: int | bytes, size: int, *, write_byte: bool = False) -> bytes:
    """Encode low-order integer bytes, or copy an exactly sized byte payload."""
    if write_byte:
        data = bytes(value)
        if len(data) != size:
            raise ValueError("byte data length must match memory access size")
        return data
    mask = (1 << (size * 8)) - 1
    return (value & mask).to_bytes(size, byteorder="little")
