from .answers import AnswerService
from .config import Settings
from .db import Database
from .knowledge import KnowledgeBase
from .services import SupportService


def build_service(settings: Settings) -> SupportService:
    knowledge = KnowledgeBase.load(settings.knowledge_path)
    return SupportService(Database(settings.database_url), AnswerService(knowledge, settings),
                          settings.operator_chat_id)
