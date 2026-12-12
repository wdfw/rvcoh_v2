"""Drive a single component generator through its waits for stage-level tests."""


def run_task(task, cycle=0):
    while True:
        try:
            event = next(task)
        except StopIteration as completed:
            return completed.value
        event.start(cycle)
        cycle += event.required_cycles
        assert event.done(cycle)


def finish_execute(task, cycle=0):
    """Complete the first CPU wait, leaving the instruction paused before memory."""
    event = next(task)
    assert event.message.startswith("CPU execute ")
    event.start(cycle)
    if event.required_cycles:
        assert not event.done(cycle)
    assert event.done(cycle + event.required_cycles)
    return event


def pending_events(system):
    """Read current waits from active transactions without a separate event queue."""
    return [
        (transaction.hart_id, transaction.events[-1]) for transaction in system.active_transactions
    ]
