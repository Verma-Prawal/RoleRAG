import pytest

from app.config import Settings
from app.models import User
from app.rag import RoleRAG


@pytest.fixture(scope="session")
def rag(tmp_path_factory) -> RoleRAG:
    audit = tmp_path_factory.mktemp("logs") / "audit.jsonl"
    return RoleRAG(Settings(audit_log=audit, llm_provider="extractive", embedder="hashing", reranker="lexical"))


USERS = {
    "intern": User(username="dev.intern", roles=["employee"]),
    "engineer": User(username="alice.engineer", roles=["employee", "engineer"]),
    "hr": User(username="bob.hr", roles=["employee", "hr"]),
    "finance": User(username="carol.finance", roles=["employee", "finance"]),
    "admin": User(username="erin.admin", roles=["employee", "admin"]),
}


@pytest.fixture
def users() -> dict[str, User]:
    return USERS
