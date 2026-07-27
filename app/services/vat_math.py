from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

OMR_QUANT = Decimal("0.001")


def to_decimal(value) -> Decimal:
    if value is None:
        return Decimal("0.000")
    return Decimal(str(value))


def quantize_omr(value) -> Decimal:
    return to_decimal(value).quantize(OMR_QUANT, rounding=ROUND_HALF_UP)


def money_float(value) -> float:
    return float(quantize_omr(value))


def vat_from_inclusive(total_amount, vat_rate) -> Decimal:
    total = to_decimal(total_amount)
    rate = to_decimal(vat_rate)
    if total <= 0 or rate <= 0:
        return Decimal("0.000")
    return quantize_omr(total * (rate / (Decimal("1.0") + rate)))


def vat_from_exclusive(net_amount, vat_rate) -> Decimal:
    net = to_decimal(net_amount)
    rate = to_decimal(vat_rate)
    if net <= 0 or rate <= 0:
        return Decimal("0.000")
    return quantize_omr(net * rate)


def gross_from_exclusive(net_amount, vat_rate) -> Decimal:
    return quantize_omr(to_decimal(net_amount) + vat_from_exclusive(net_amount, vat_rate))


def net_from_inclusive(total_amount, vat_rate) -> Decimal:
    return quantize_omr(to_decimal(total_amount) - vat_from_inclusive(total_amount, vat_rate))
