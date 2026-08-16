# core/models/case_model.py
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Enum as SQLEnum
from sqlalchemy.orm import relationship
from datetime import datetime
import enum
from core.database.base import Base 

# ================= 枚举定义 =================
class PriorityEnum(str, enum.Enum):
    P0 = "P0 - 致命"
    P1 = "P1 - 严重"
    P2 = "P2 - 一般"
    P3 = "P3 - 轻微"

class CaseStatusEnum(str, enum.Enum):
    DRAFT = "草稿"
    REVIEWED = "已评审"
    OBSOLETE = "废弃"

class PlanStatusEnum(str, enum.Enum):
    NOT_STARTED = "未开始"
    IN_PROGRESS = "进行中"
    COMPLETED = "已完成"
    BLOCKED = "已阻塞"

# 【新增】单条用例在计划中的执行状态
class ExecutionStatusEnum(str, enum.Enum):
    PENDING = "未执行"
    PASSED = "通过"
    FAILED = "失败"
    BLOCKED = "阻塞"
    SKIPPED = "跳过"

# ================= 测试用例主表 =================
class TestCase(Base):
    __tablename__ = "test_cases"
    id = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")
    title = Column(String(255), nullable=False, comment="用例标题")
    module = Column(String(100), nullable=True, comment="所属模块(用/拼接)")
    priority = Column(SQLEnum(PriorityEnum), default=PriorityEnum.P2, comment="优先级")
    precondition = Column(Text, nullable=True, comment="前置条件")
    status = Column(SQLEnum(CaseStatusEnum), default=CaseStatusEnum.DRAFT, comment="用例状态")
    steps = relationship("TestCaseStep", back_populates="test_case", cascade="all, delete-orphan")
    created_at = Column(DateTime, default=datetime.now, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, comment="更新时间")

# ================= 测试用例步骤表 =================
class TestCaseStep(Base):
    __tablename__ = "test_case_steps"
    id = Column(Integer, primary_key=True, autoincrement=True, comment="步骤主键")
    case_id = Column(Integer, ForeignKey("test_cases.id"), nullable=False, comment="所属用例ID")
    step_order = Column(Integer, nullable=False, comment="步骤序号")
    step_action = Column(Text, nullable=True, comment="具体操作步骤")
    expected_result = Column(Text, nullable=True, comment="该步骤的预期结果")
    test_case = relationship("TestCase", back_populates="steps")

# ================= 测试计划主表 =================
class TestPlan(Base):
    __tablename__ = "test_plans"
    id = Column(Integer, primary_key=True, autoincrement=True, comment="计划主键")
    name = Column(String(255), nullable=False, comment="计划名称")
    description = Column(Text, nullable=True, comment="计划描述/目标")
    requirement_link = Column(String(255), nullable=True, comment="关联需求文档/Story链接")
    sprint = Column(String(100), nullable=True, comment="关联迭代/版本号/系统名称")
    plan_type = Column(String(50), nullable=True, comment="计划类型(回归测试/冒烟测试/新功能测试)")
    environment = Column(String(50), nullable=True, comment="执行环境(DEV/TEST/PROD)")
    owner = Column(String(100), nullable=True, comment="计划负责人")
    start_date = Column(DateTime, nullable=True, comment="计划开始时间")
    end_date = Column(DateTime, nullable=True, comment="计划结束时间")
    actual_end_date = Column(DateTime, nullable=True, comment="实际完成时间")
    pass_rate_target = Column(Integer, nullable=True, comment="目标通过率(如: 95)")
    status = Column(SQLEnum(PlanStatusEnum), default=PlanStatusEnum.NOT_STARTED, comment="计划整体状态")
    plan_cases = relationship("TestPlanCase", back_populates="plan", cascade="all, delete-orphan")
    created_at = Column(DateTime, default=datetime.now, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, comment="更新时间")

# ================= 计划-用例关联表 =================
class TestPlanCase(Base):
    __tablename__ = "test_plan_cases"
    id = Column(Integer, primary_key=True, autoincrement=True, comment="关联记录主键")
    plan_id = Column(Integer, ForeignKey("test_plans.id"), nullable=False, comment="所属计划ID")
    case_id = Column(Integer, ForeignKey("test_cases.id"), nullable=False, comment="关联的用例ID")
    
    # 【修正】：这里必须使用 ExecutionStatusEnum，而不是 PlanStatusEnum
    execution_status = Column(SQLEnum(ExecutionStatusEnum), default=ExecutionStatusEnum.PENDING, comment="该用例在当前计划中的执行状态")
    
    actual_result = Column(Text, nullable=True, comment="实际测试结果")
    bug_link = Column(String(255), nullable=True, comment="关联的缺陷/Bug链接")
    executor = Column(String(100), nullable=True, comment="执行人")
    executed_at = Column(DateTime, nullable=True, comment="执行时间")
    
    # 执行环境信息（兼容测试等场景）
    machine_name = Column(String(100), nullable=True, comment="机器名称/IP")
    os_system = Column(String(100), nullable=True, comment="操作系统/版本")
    browser = Column(String(100), nullable=True, comment="浏览器/版本")
    env_notes = Column(Text, nullable=True, comment="环境备注")
    
    plan = relationship("TestPlan", back_populates="plan_cases")
    case = relationship("TestCase")

# ================= 测试记录表 =================
class TestLog(Base):
    __tablename__ = "test_logs"
    id = Column(Integer, primary_key=True, autoincrement=True, comment="记录主键")
    plan_id = Column(Integer, ForeignKey("test_plans.id"), nullable=False, comment="所属计划ID")
    plan_case_id = Column(Integer, ForeignKey("test_plan_cases.id"), nullable=True, comment="关联的计划用例ID")
    machine_name = Column(String(100), nullable=True, comment="机器名称/IP")
    os_system = Column(String(100), nullable=True, comment="操作系统/版本")
    browser = Column(String(100), nullable=True, comment="浏览器/版本")
    content = Column(Text, nullable=True, comment="记录内容")
    image_paths = Column(Text, nullable=True, comment="图片路径(JSON数组)")
    created_at = Column(DateTime, default=datetime.now, comment="创建时间")
    
    plan = relationship("TestPlan")
    plan_case = relationship("TestPlanCase")

# ================= 网址导航表 =================
class NavigationLink(Base):
    __tablename__ = "navigation_links"
    id = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")
    name = Column(String(255), nullable=False, comment="名称")
    url = Column(String(500), nullable=False, comment="网址链接")
    category = Column(String(50), nullable=True, comment="分类(环境地址/下载链接/工具链接/其他)")
    username = Column(String(100), nullable=True, comment="登录账号")
    password = Column(String(255), nullable=True, comment="登录密码")
    notes = Column(Text, nullable=True, comment="备注")
    sort_order = Column(Integer, default=0, comment="排序权重")
    created_at = Column(DateTime, default=datetime.now, comment="创建时间")

# ================= Markdown 笔记表 =================
class Note(Base):
    __tablename__ = "notes"
    id = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")
    title = Column(String(255), nullable=False, comment="笔记标题")
    content = Column(Text, nullable=True, comment="Markdown 内容")
    tags = Column(String(500), nullable=True, comment="标签(逗号分隔)")
    created_at = Column(DateTime, default=datetime.now, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, comment="更新时间")

# ================= PG 数据库连接配置表 =================
class DbConnection(Base):
    __tablename__ = "db_connections"
    id = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")
    name = Column(String(100), nullable=False, comment="连接名称")
    host = Column(String(200), nullable=False, comment="主机地址")
    port = Column(Integer, default=5432, comment="端口")
    dbname = Column(String(100), nullable=False, comment="数据库名")
    user = Column(String(100), nullable=False, comment="用户名")
    password = Column(String(255), nullable=True, comment="密码")
    created_at = Column(DateTime, default=datetime.now, comment="创建时间")

# ================= PG 数据比对任务表 =================
class DiffTask(Base):
    __tablename__ = "diff_tasks"
    id = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")
    name = Column(String(200), nullable=False, comment="任务名称")
    conn_id = Column(Integer, nullable=False, comment="关联连接ID")
    watch_tables = Column(Text, nullable=True, comment="监控表配置(JSON: [{table, pk}])")
    snapshot_pre = Column(Text, nullable=True, comment="前快照数据(JSON)")
    snapshot_post = Column(Text, nullable=True, comment="后快照数据(JSON)")
    report = Column(Text, nullable=True, comment="比对报告(JSON)")
    t_pre = Column(String(50), nullable=True, comment="前快照时间")
    status = Column(String(20), default="idle", comment="状态(idle/pre_done/done)")
    created_at = Column(DateTime, default=datetime.now, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, comment="更新时间")

# ================= 日志源配置表 =================
class LogSource(Base):
    __tablename__ = "log_sources"
    id = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")
    name = Column(String(100), nullable=False, comment="名称")
    source_type = Column(String(20), nullable=False, comment="类型(local/ssh)")
    host = Column(String(200), nullable=True, comment="主机地址(SSH)")
    port = Column(Integer, default=22, comment="端口(SSH)")
    username = Column(String(100), nullable=True, comment="用户名(SSH)")
    password = Column(String(255), nullable=True, comment="密码(SSH)")
    key_path = Column(String(500), nullable=True, comment="密钥路径(SSH)")
    log_paths = Column(Text, nullable=True, comment="日志文件路径(JSON数组)")
    created_at = Column(DateTime, default=datetime.now, comment="创建时间")

# ================= 日志采集记录表 =================
class LogCollection(Base):
    __tablename__ = "log_collections"
    id = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")
    source_ids = Column(Text, nullable=False, comment="采集的源ID列表(JSON)")
    mode = Column(String(20), nullable=False, comment="采集模式(time/keyword/both)")
    start_time = Column(String(50), nullable=True, comment="开始时间")
    end_time = Column(String(50), nullable=True, comment="结束时间")
    keyword = Column(String(500), nullable=True, comment="关键字")
    results = Column(Text, nullable=True, comment="采集结果(JSON)")
    status = Column(String(20), default="running", comment="状态(running/done/failed)")
    error_msg = Column(Text, nullable=True, comment="错误信息")
    created_at = Column(DateTime, default=datetime.now, comment="采集时间")

# ================= 前置条件检查组 =================
class PreconditionGroup(Base):
    __tablename__ = "precondition_groups"
    id = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")
    name = Column(String(100), nullable=False, comment="组名称")
    description = Column(Text, nullable=True, comment="描述")
    sort_order = Column(Integer, default=0, comment="排序")
    created_at = Column(DateTime, default=datetime.now, comment="创建时间")

# ================= 前置条件检查项 =================
class PreconditionCheck(Base):
    __tablename__ = "precondition_checks"
    id = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")
    group_id = Column(Integer, nullable=False, comment="所属检查组ID")
    name = Column(String(200), nullable=False, comment="检查项名称")
    check_type = Column(String(20), nullable=False, comment="类型(db/api)")
    config = Column(Text, nullable=True, comment="配置(JSON)")
    expected = Column(Text, nullable=True, comment="期望描述")
    sort_order = Column(Integer, default=0, comment="排序")
    created_at = Column(DateTime, default=datetime.now, comment="创建时间")