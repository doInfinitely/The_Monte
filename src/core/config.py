from dotenv import load_dotenv
from pydantic_settings import BaseSettings

load_dotenv()


class Settings(BaseSettings):
    # MCTS bounds
    mcts_budget_usd: float = 100.0
    mcts_max_variants: int = 15

    # UCB + virtual loss defaults
    ucb_c: float = 1.25
    vl_n: float = 1.0
    vl_w: float = 1.0


settings = Settings()
