from decimal import Decimal, ROUND_HALF_UP

OMR_QUANTUM = Decimal("0.001")
CORPORATE_TAX_RATE = Decimal("0.05")


def to_decimal(value) -> Decimal:
    if value is None:
        return Decimal("0.000")
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def quantize_omr(value) -> Decimal:
    return to_decimal(value).quantize(OMR_QUANTUM, rounding=ROUND_HALF_UP)


def money_float(value) -> float:
    return float(quantize_omr(value))


def corporate_tax_payable(profit) -> Decimal:
    taxable_profit = max(to_decimal("0.000"), quantize_omr(profit))
    return quantize_omr(taxable_profit * CORPORATE_TAX_RATE)
