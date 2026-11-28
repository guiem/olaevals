"""Country and instrument identity, separate from loading and scoring."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CountryConfig:
    country_code: str
    country_name: str
    language: str
    instrument_id: str
    instrument_name: str
    original_author: str


SPAIN = CountryConfig(
    country_code="ES",
    country_name="Spain",
    language="es",
    instrument_id="afinidad_politica",
    instrument_name="Afinidad Política",
    original_author="Fadrique García Font",
)


def get_country_config(country: str = "ES") -> CountryConfig:
    """Reject unsupported countries instead of silently substituting Spain."""
    if country != SPAIN.country_code:
        raise ValueError(f"Unsupported country: {country!r}. Available: ES")
    return SPAIN
