from __future__ import annotations
SAVE10_OFF = 10


def total(prices: list[float], code: str | None) -> float:
    subtotal = sum(prices)
    if code == 'SAVE10':
        subtotal -= SAVE10_OFF
    return subtotal


if __name__ == '__main__':
    print(total([12.5, 8.0], 'SAVE10'))
