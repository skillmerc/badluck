# SPDX-License-Identifier: AGPL-3.0-only
import asyncio

import pytest

from badluck.decide import first_hopeless


@pytest.mark.parametrize("last", [1, 2, 3, 985])
def test_the_first_hopeless_moment_is_found_with_few_looks(last: int) -> None:
    for answer in range(1, last + 1):
        looks: list[int] = []

        async def hopeless(number: int, answer: int = answer, looks: list[int] = looks) -> bool:
            looks.append(number)
            return number >= answer

        assert asyncio.run(first_hopeless(hopeless, last)) == answer
        assert len(looks) <= last.bit_length()
