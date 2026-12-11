from dataclasses import dataclass


@dataclass(frozen=True)
class CustomerTierRule:
    bronze_limit: float = 500
    silver_limit: float = 1500
    gold_limit: float = 5000
