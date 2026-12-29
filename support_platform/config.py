from dataclasses import dataclass
import os

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    database_url: str
    knowledge_path: str
    bot_token: str
    operator_chat_id: str
    llm_url: str
    llm_model: str
    llm_key: str

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        return cls(
            os.getenv("DATABASE_URL", "sqlite:///./support.db"),
            os.getenv("KNOWLEDGE_PATH", "data/knowledge.json"),
            os.getenv("BOT_TOKEN", ""),
            os.getenv("OPERATOR_CHAT_ID", ""),
            os.getenv("LLM_CHAT_URL", ""),
            os.getenv("LLM_MODEL", ""),
            os.getenv("LLM_API_KEY", ""),
        )
