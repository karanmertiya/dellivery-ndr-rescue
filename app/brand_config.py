from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class BrandConfig:
    """Per-brand configuration for tone, allowed actions, and languages."""

    name: str
    tone: str = "polite, concise, helpful"
    allowed_actions: tuple[str, ...] = ("reattempt", "address_update", "prepaid", "rto")
    languages: tuple[str, ...] = ("en", "hi", "hinglish", "ta")
    allow_discounts: bool = False
    allow_refunds: bool = False


BRAND_CONFIGS: dict[str, BrandConfig] = {
    "Wakefit": BrandConfig(name="Wakefit", tone="warm and reassuring"),
    "Plum": BrandConfig(name="Plum", tone="friendly and upbeat"),
    "boAt": BrandConfig(name="boAt", tone="crisp and energetic"),
    "Bewakoof": BrandConfig(name="Bewakoof", tone="casual and friendly"),
    "Mamaearth": BrandConfig(name="Mamaearth", tone="warm and caring"),
    "Sugar Cosmetics": BrandConfig(name="Sugar Cosmetics", tone="polite and crisp"),
}


def get_brand_config(brand: str | None) -> BrandConfig:
    if brand and brand in BRAND_CONFIGS:
        return BRAND_CONFIGS[brand]
    return BrandConfig(name=brand or "Dellivery Partner")
