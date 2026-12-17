"""Fixed outstanding tasks and open-loop pressure at matching GPU splits."""

from itertools import product
from .near import execute, DEFAULT_MIX


def main():
    high = [
        ((36, 10, 2), 800, True),
        ((36, 9, 3), 800, True),
        ((36, 9, 3), 800, False),
        ((36, 10, 2), 800, False),
        ((36, 11, 1), 800, True),
        ((40, 7, 1), 650, True),
        ((32, 14, 2), 875, True),
        ((28, 18, 2), 950, True),
        ((36, 10, 2), 750, True),
        ((36, 10, 2), 850, True),
        ((36, 10, 2), 900, True),
    ]
    execute(
        "closed",
        (
            (cards, n, s, 900, 180, DEFAULT_MIX, revised, True)
            for s, (cards, n, revised) in product(range(501, 506), high)
        ),
    )
    execute(
        "open",
        (
            ((36, 10, 2), n, s, 1200, 300, DEFAULT_MIX, True)
            for s, n in product(range(501, 506), (750, 800, 825, 850))
        ),
    )


if __name__ == "__main__":
    main()
