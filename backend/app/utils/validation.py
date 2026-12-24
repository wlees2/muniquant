import logging

logger = logging.getLogger(__name__)


def validate_snapshot(
    ticker: str,
    price: float | None,
    nav: float | None,
    discount_pct: float | None,
) -> bool:
    if not price or price <= 0:
        logger.warning("SKIP %s — invalid price: %s", ticker, price)
        return False
    if not nav or nav <= 0:
        logger.warning("SKIP %s — invalid nav: %s", ticker, nav)
        return False
    if discount_pct is not None and not (-50 < discount_pct < 50):
        logger.warning("SKIP %s — discount out of range: %.2f", ticker, discount_pct)
        return False
    if discount_pct is not None:
        expected = (price - nav) / nav * 100
        if abs(expected - discount_pct) > 1.0:
            logger.warning(
                "SKIP %s — price/NAV inconsistency: reported=%.2f computed=%.2f",
                ticker, discount_pct, expected,
            )
            return False
    return True
