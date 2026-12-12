"""Random victim choices are bounded, reproducible and local to each policy."""

from random import Random

import pytest

from src.cache.replacement_policy import RandomReplacementPolicy, ReplacementPolicy


def test_replacement_policy_is_abstract():
    with pytest.raises(TypeError):
        ReplacementPolicy()


def test_random_policy_implements_replacement_interface():
    assert isinstance(RandomReplacementPolicy(), ReplacementPolicy)


@pytest.mark.parametrize("ways", [1, 2, 4, 8])
@pytest.mark.parametrize("seed", [0, 7, 42])
def test_seeded_random_selection_and_reset(ways, seed):
    policy = RandomReplacementPolicy(seed)
    expected = Random(seed)
    choices = [policy.choose_victim(ways) for _ in range(32)]
    assert choices == [expected.randrange(ways) for _ in range(32)]
    assert all(0 <= way < ways for way in choices)
    policy.reset()
    assert [policy.choose_victim(ways) for _ in range(32)] == choices


def test_other_policy_does_not_change_random_sequence():
    first, other, reference = (RandomReplacementPolicy(5) for _ in range(3))
    for _ in range(20):
        other.choose_victim(4)
        assert first.choose_victim(4) == reference.choose_victim(4)
