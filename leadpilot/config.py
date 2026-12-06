"""Environment-driven settings. One frozen object, built once per process."""
from __future__ import annotations

import os
from dataclasses import dataclass, field, replace

from dotenv import load_dotenv

_DEFAULT_SECRETS = {"change-me", "change-me-long-random", "dev-secret-change-me", "dev-hmac-secret", "dev-internal-token"}


def _b(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_env: str = "dev"
    secret_key: str = "dev-secret-change-me"
    database_url: str = "sqlite:///data/leadpilot.db"
    scorer_path: str = "data/scorer.joblib"
    custom_scorer_path: str = ""
    scoring_engine: str = "points"
    ml_extractor_path: str = "data/ml_extractor.joblib"
    dataset_dir: str = "data/dataset/leadpilot_package/dataset"
    extractor_chain: tuple[str, ...] = ("ensemble", "rules")
    model_timeout_s: float = 30.0
    job_max_attempts: int = 3
    custom_http_url: str = "http://127.0.0.1:11434/api/chat"
    custom_http_dialect: str = "ollama"
    custom_http_model: str = ""
    custom_http_key: str = field(default="", repr=False)
    custom_extractor: str = ""
    hybrid: bool = False
    anthropic_model: str = "claude-haiku-4-5-20251001"
    anthropic_api_key: str = ""
    llm_daily_cap: int = 500
    hmac_secret: str = "dev-hmac-secret"
    hmac_secret_previous: str = ""
    internal_token: str = "dev-internal-token"
    n8n_base_url: str = "http://127.0.0.1:5678"
    n8n_w1_path: str = "leadpilot-w1"
    n8n_header_token: str = ""
    base_url: str = "http://127.0.0.1:8000"
    hot_threshold: int = 70
    warm_threshold: int = 40
    sla_minutes: int = 30
    trust_proxy: bool = False
    ratelimit_enabled: bool = True
    web_host: str = "127.0.0.1"
    web_port: int = 8000
    chat_api_url: str = "https://api.groq.com/openai/v1/chat/completions"
    chat_api_key: str = field(default="", repr=False)
    chat_model: str = "openai/gpt-oss-20b"
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    embedder: str = "fastembed,sentence-transformers,api"

    @property
    def job_lease_s(self) -> float:
        # Longest chain: model call + one retry + a second adapter, plus margin.
        return 3 * self.model_timeout_s + 30

    @property
    def is_prod(self) -> bool:
        return self.app_env == "prod"

    def with_(self, **kw) -> Settings:
        return replace(self, **kw)

    @classmethod
    def from_env(cls) -> Settings:
        load_dotenv()
        chain = tuple(x.strip() for x in os.getenv("EXTRACTOR_CHAIN", "ensemble,rules").split(",") if x.strip())
        s = cls(
            app_env=os.getenv("APP_ENV", "dev"),
            secret_key=os.getenv("FLASK_SECRET_KEY", cls.secret_key),
            database_url=os.getenv("DATABASE_URL", cls.database_url),
            scorer_path=os.getenv("SCORER_PATH", cls.scorer_path),
            custom_scorer_path=os.getenv("CUSTOM_SCORER_PATH", ""),
            scoring_engine=os.getenv("SCORING_ENGINE", "points"),
            ml_extractor_path=os.getenv("ML_EXTRACTOR_PATH", cls.ml_extractor_path),
            dataset_dir=os.getenv("DATASET_DIR", cls.dataset_dir),
            extractor_chain=chain,
            model_timeout_s=float(os.getenv("MODEL_TIMEOUT_S", "30")),
            job_max_attempts=int(os.getenv("JOB_MAX_ATTEMPTS", "3")),
            custom_http_url=os.getenv("CUSTOM_HTTP_URL", cls.custom_http_url),
            custom_http_dialect=os.getenv("CUSTOM_HTTP_DIALECT", "ollama"),
            custom_http_model=os.getenv("CUSTOM_HTTP_MODEL", ""),
            custom_http_key=os.getenv("CUSTOM_HTTP_KEY", ""),
            custom_extractor=os.getenv("CUSTOM_EXTRACTOR", ""),
            hybrid=_b("HYBRID"),
            anthropic_model=os.getenv("ANTHROPIC_MODEL", cls.anthropic_model),
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", ""),
            llm_daily_cap=int(os.getenv("LLM_DAILY_CAP", "500")),
            hmac_secret=os.getenv("LP_HMAC_SECRET", cls.hmac_secret),
            hmac_secret_previous=os.getenv("LP_HMAC_SECRET_PREVIOUS", ""),
            internal_token=os.getenv("LP_INTERNAL_TOKEN", cls.internal_token),
            n8n_base_url=os.getenv("N8N_BASE_URL", cls.n8n_base_url).rstrip("/"),
            n8n_w1_path=os.getenv("N8N_W1_PATH", cls.n8n_w1_path),
            n8n_header_token=os.getenv("N8N_HEADER_TOKEN", ""),
            base_url=os.getenv("BASE_URL", cls.base_url).rstrip("/"),
            hot_threshold=int(os.getenv("HOT_THRESHOLD", "70")),
            warm_threshold=int(os.getenv("WARM_THRESHOLD", "40")),
            sla_minutes=int(os.getenv("SLA_MINUTES", "30")),
            trust_proxy=_b("TRUST_PROXY"),
            chat_api_url=os.getenv("CHAT_API_URL", cls.chat_api_url),
            chat_api_key=os.getenv("CHAT_API_KEY", "") or os.getenv("GROQ_API_KEY", ""),
            chat_model=os.getenv("CHAT_MODEL", cls.chat_model),
            smtp_host=os.getenv("SMTP_HOST", cls.smtp_host),
            smtp_port=int(os.getenv("SMTP_PORT", "587")),
            smtp_user=os.getenv("SMTP_USER", "").strip(),
            smtp_password=os.getenv("SMTP_PASSWORD", "").replace(" ", ""),  # Gmail shows it in groups
            embedder=os.getenv("LEADPILOT_EMBEDDER", "fastembed,sentence-transformers,api"),
        )
        s.validate()
        return s

    def validate(self) -> None:
        if self.is_prod:
            bad = [n for n, v in (("FLASK_SECRET_KEY", self.secret_key), ("LP_HMAC_SECRET", self.hmac_secret),
                                  ("LP_INTERNAL_TOKEN", self.internal_token)) if v in _DEFAULT_SECRETS or len(v) < 16]
            if bad:
                raise RuntimeError(f"APP_ENV=prod requires real secrets for: {', '.join(bad)}")
        if self.warm_threshold >= self.hot_threshold:
            raise RuntimeError("WARM_THRESHOLD must be lower than HOT_THRESHOLD")
