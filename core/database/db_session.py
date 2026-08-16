# core/database/db_session.py
import os
import yaml
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# 动态获取项目根目录，防止相对路径报错
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(BASE_DIR, "config.yaml")

# 读取配置
if os.path.exists(CONFIG_PATH):
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
else:
    config = {"database": {"url": "sqlite:///./test_workspace.db"}}

DATABASE_URL = config.get("database", {}).get("url", "sqlite:///./test_workspace.db")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# 导入模型并建表
from core.database.base import Base
from core.models.case_model import (
    TestCase, TestCaseStep, TestPlan, TestPlanCase, TestLog,
    NavigationLink, Note, DbConnection, DiffTask,
    LogSource, LogCollection, PreconditionGroup, PreconditionCheck,
)
Base.metadata.create_all(bind=engine)