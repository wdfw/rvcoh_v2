"""Hart registers, instruction text, stages and the current transaction wait."""

from src.config import DISPLAY_CONFIG
from src.config.hart import INSTRUCTION_SIZE, MEMORY_WIDTHS, REGISTER_ABI_NAMES
from src.core.event import EventComponent
from src.core.hart_stage import HartStage
from src.cpu.decoder import decode
from src.ui.hart_status import event_status, hart_status, status_color
from src.ui.theme import (
    DIM_TEXT,
    HIGHLIGHT,
    LINE_HEIGHT,
    PADDING,
    TEXT,
    draw_panel,
    draw_text,
    format_word,
    hart_color,
)

STAGES = (  # sequential Hart 的五階段，不代表五條指令同時執行
    (HartStage.FETCH, "FETCH"),
    (HartStage.DECODE, "DECODE"),
    (HartStage.EXECUTE, "EXEC"),
    (HartStage.MEMORY_ACCESS, "MEM"),
    (HartStage.WRITE_BACK, "WB"),
)


def instruction_text(instruction) -> str:
    op = instruction.op
    names = REGISTER_ABI_NAMES
    mnemonic = op.lower()
    if op.startswith("AMO") or op in ("LR.W", "SC.W"):
        suffix = ""
        if instruction.aq and instruction.rl:
            suffix = ".aqrl"
        elif instruction.aq:
            suffix = ".aq"
        elif instruction.rl:
            suffix = ".rl"
        operands = [names[instruction.rd]]
        if op != "LR.W":
            operands.append(names[instruction.rs2])
        operands.append(f"({names[instruction.rs1]})")
        return f"{mnemonic}{suffix} {', '.join(operands)}"
    if op in MEMORY_WIDTHS or op == "JALR":
        register = instruction.rs2 if op in ("SB", "SH", "SW") else instruction.rd
        return f"{mnemonic} {names[register]}, {instruction.imm}({names[instruction.rs1]})"
    if op == "FENCE":
        return f"fence pred={instruction.pred:x}, succ={instruction.succ:x}, fm={instruction.fm:x}"
    operands = [
        names[reg] for reg in (instruction.rd, instruction.rs1, instruction.rs2) if reg is not None
    ]
    if instruction.imm is not None:
        operands.append(hex(instruction.imm) if op in ("LUI", "AUIPC") else str(instruction.imm))
    return " ".join((mnemonic, ", ".join(operands))).rstrip()


def displayed_instruction(hart, transaction) -> str:
    if transaction is not None and hart.current_instruction is not None:
        return "current: " + instruction_text(hart.current_instruction)
    if hart.exited:
        return (
            "last: " + instruction_text(hart.current_instruction)
            if hart.current_instruction
            else "exited"
        )
    try:
        return "next: " + instruction_text(decode(hart.imem.peek(hart.pc, INSTRUCTION_SIZE)))
    except (ValueError, IndexError):
        return "next: (not a valid instruction)"


def draw_hart(
    surface,
    fonts,
    rect,
    hart,
    previous,
    transaction,
    cycle,
    selected=False,
):
    draw_panel(surface, rect, selected)
    clip = surface.get_clip()
    surface.set_clip(rect.inflate(-4, -4))
    x, y = rect.left + PADDING, rect.top + PADDING
    width = rect.width - 2 * PADDING
    try:
        _draw_heading(surface, fonts, x, y, width, hart, transaction)
        y += 24 + LINE_HEIGHT
        _draw_registers(surface, fonts, x, y, width, hart, previous)
        y += 8 * LINE_HEIGHT
        _draw_flow(surface, fonts, x, y, width, hart, transaction, cycle)
    finally:
        surface.set_clip(clip)


def draw_summary(surface, fonts, rect, hart, image):
    draw_panel(surface, rect)
    x, y = rect.left + PADDING, rect.top + PADDING
    status = hart_status(hart)
    draw_text(surface, fonts.text, f"H{hart.hart_id}", (x, y), hart_color(hart.hart_id))
    draw_text(surface, fonts.text, status, (x + 50, y), status_color(status), 150)
    text = f"PC {DISPLAY_CONFIG.format_address(hart.pc)}"
    if hart.exited:
        text += f"  exit={hart.exit_code}"
    source = image.source_at(hart.pc)
    if source is not None:
        text += f"  {source.path}:{source.line}"
    draw_text(surface, fonts.text, text, (x + 210, y), width=rect.width - 226)


def _draw_heading(surface, fonts, x, y, width, hart, transaction):
    draw_text(surface, fonts.title, f"HART {hart.hart_id}", (x, y), hart_color(hart.hart_id))
    status = hart_status(hart)
    draw_text(surface, fonts.text, status, (x + 108, y + 2), status_color(status))
    y += 24
    draw_text(surface, fonts.small, f"PC {DISPLAY_CONFIG.format_address(hart.pc)}", (x, y))
    draw_text(
        surface,
        fonts.small,
        displayed_instruction(hart, transaction),
        (x + 120, y),
        HIGHLIGHT,
        width - 120,
    )


def _draw_registers(surface, fonts, x, y, width, hart, previous):
    for index, name in enumerate(REGISTER_ABI_NAMES):
        column, row = divmod(index, 8)
        value = hart.read_reg(index)
        color = HIGHLIGHT if value != previous[index] else TEXT
        text = f"{name:>4} {format_word(value)}"
        draw_text(
            surface,
            fonts.small,
            text,
            (x + column * (width // 4), y + row * LINE_HEIGHT),
            color,
            max(0, width // 4 - 4),
        )


def _draw_flow(surface, fonts, x, y, width, hart, transaction, cycle):
    left = x
    for stage, label in STAGES:
        color = status_color(hart_status(hart)) if hart.stage is stage else DIM_TEXT
        draw_text(surface, fonts.small, label, (left, y), color)
        left += fonts.small.size(label)[0] + 18
    y += LINE_HEIGHT
    if hart.exited:
        text = f"EXITED  exit_code={hart.exit_code}"
    elif transaction is None:
        text = "Ready for next instruction"
    else:
        event = transaction.events[-1]
        remaining = max(0, event.start_cycle + event.required_cycles - cycle)
        text = (
            "STDIN / WAIT  input in Terminal"
            if event.component is EventComponent.CONSOLE
            else f"{event_status(event)}  remaining={remaining} cycles"
        )
    draw_text(surface, fonts.small, text, (x, y), width=width)
    if transaction is not None:
        event = transaction.events[-1]
        text = (
            f"Wait event start={event.start_cycle}  delay={event.required_cycles}"
            if event.component is EventComponent.CONSOLE
            else (
                f"address={DISPLAY_CONFIG.format_address(event.address)} "
                f" start={event.start_cycle}  delay={event.required_cycles}"
            )
        )
        draw_text(surface, fonts.small, text, (x, y + LINE_HEIGHT), DIM_TEXT, width)
