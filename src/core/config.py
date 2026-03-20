from dotenv import load_dotenv
from pydantic_settings import BaseSettings

load_dotenv()


class Settings(BaseSettings):
    # Caps (production economics)
    max_text_comps_fetched: int = 40
    max_comps_kept: int = 20
    max_image_compares: int = 8

    # Caching
    cache_ttl_seconds: int = 86400  # 24h

    # Timing targets / budgets (ms)
    id_deadline_ms: int = 8000
    price_deadline_ms: int = 30000
    listing_deadline_ms: int = 60000

    # MCTS bounds
    mcts_budget_usd: float = 100.0
    mcts_max_variants: int = 15
    mcts_ref_set_min: int = 20
    mcts_ref_set_max: int = 25

    # UCB + virtual loss defaults
    ucb_c: float = 1.25
    vl_n: float = 1.0
    vl_w: float = 1.0

    # Scraper resilience
    scraper_stagger_ms: int = 500   # delay between parallel scraper launches
    scraper_max_retries: int = 1    # retry count on scraper failure


settings = Settings()
