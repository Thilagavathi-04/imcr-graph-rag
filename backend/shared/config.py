from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "icmr_graph_pass"

    kg_version: str = "v1.0"

    llm_provider: str = "none"  # none | openai | gemini
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"

    api_host: str = "0.0.0.0"
    api_port: int = 8000

    data_dir: Path = ROOT_DIR / "data"
    raw_pdfs_dir: Path = ROOT_DIR / "data" / "raw_pdfs"
    extracted_dir: Path = ROOT_DIR / "data" / "extracted"
    snapshots_dir: Path = ROOT_DIR / "snapshots"
    reports_dir: Path = ROOT_DIR / "reports"


settings = Settings()
