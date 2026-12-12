"""Decoded instruction fields passed between CPU execution stages."""

from dataclasses import dataclass


@dataclass(frozen=True)
class FunctionFields:
    """Function selectors within an instruction word."""

    funct3: int
    funct7: int
    funct5: int


@dataclass(frozen=True)
class Instruction:
    """Keep encoded operands; unused fields remain None."""

    word: int  # original instruction word
    op: str  # uppercase mnemonic
    rd: int | None = None  # destination register index
    rs1: int | None = None  # first source register index
    rs2: int | None = None  # second source register index
    imm: int | None = None  # signed immediate, or unsigned shift amount
    pred: int | None = None  # FENCE predecessor mask
    succ: int | None = None  # FENCE successor mask
    fm: int | None = None  # FENCE mode
    aq: bool = False  # AMO acquire：後續 memory access 不可提前
    rl: bool = False  # AMO release：先前 memory access 不可延後
