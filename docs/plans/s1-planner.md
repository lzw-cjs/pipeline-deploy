# S1 Planner 规格文档 — 数据存储层 (data_store.py)

**规划时间**: 2026-03-23 19:18 GMT+8
**Planner**: GLM5Turbo
**目标阶段**: S1 / 5
**产出文件**: `src/data_store.py`

---

## 1. 模块定位

为数据分析流水线提供 **统一的数据持久化层**：
- 读取阶段：从 MySQL 读取数据（与 data_reader.py 的文件读取并列）
- 存储阶段：将原始数据 / 清洗后数据 / 分析结果存入 MySQL
- 元数据管理：记录每次操作的来源、时间、状态

当前仅实现 MySQL，但接口设计需预留扩展（PostgreSQL / SQL Server 通过适配器模式接入）。

---

## 2. 架构设计

### 2.1 适配器模式（预留扩展）

```
                    ┌─────────────────┐
                    │  DataStore      │  ← 用户调用的统一接口
                    │  (门面类)        │
                    └────────┬────────┘
                             │ 委托
                    ┌────────▼────────┐
                    │ BaseAdapter     │  ← 抽象基类
                    │ (ABC)           │
                    └────────┬────────┘
                             │
              ┌──────────────┼──────────────┐
              ▼              ▼              ▼
     ┌────────────┐  ┌───────────┐  ┌──────────┐
     │MySQLAdapter│  │PgAdapter  │  │MsAdapter │
     │(S1 实现)   │  │(预留)     │  │(预留)    │
     └────────────┘  └───────────┘  └──────────┘
```

### 2.2 类职责

| 类 | 职责 |
|----|------|
| `DataStore` | 门面类，对用户暴露 save/load/delete/query 接口，内部路由到具体适配器 |
| `BaseAdapter` | ABC，定义 `connect / save_df / load_df / execute_sql / list_tables / test_connection` |
| `MySQLAdapter` | MySQL 实现，使用 `mysql-connector-python` |
| `StoreConfig` | 数据配置类，连接参数、默认数据库/表名 |

### 2.3 数据库 Schema

```sql
-- 元数据表：记录每次数据存储操作
CREATE TABLE IF NOT EXISTS _data_store_meta (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    table_name  VARCHAR(128) NOT NULL,
    source      VARCHAR(512),          -- 数据来源描述（文件路径 / 分析任务名 / 手动输入）
    row_count   INT,
    col_count   INT,
    stored_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
    status      ENUM('raw', 'cleaned', 'analyzed') DEFAULT 'raw',
    tags        VARCHAR(512),          -- 逗号分隔标签
    note        TEXT                   -- 备注
);

-- 用户数据表：动态创建，以 `_data_` 前缀标识
-- 例如: _data_sales_20260323_191800
```

**命名约定**：
- 元数据表前缀：`_data_store_meta`
- 用户数据表前缀：`_data_`
- 用户数据表格式：`_data_{用户指定名}_{时间戳8位}`

---

## 3. 接口定义

### 3.1 DataStore（门面类）

```python
class DataStore:
    """数据存储门面类"""

    def __init__(self, config: StoreConfig):
        """
        Args:
            config: 存储配置（连接参数等）
        """
        ...

    def save(
        self,
        df: pd.DataFrame,
        name: str,
        source: str = "",
        status: str = "raw",
        tags: list = None,
        note: str = "",
        if_exists: str = "append",
    ) -> dict:
        """
        存储 DataFrame 到数据库

        Args:
            df: 要存储的 DataFrame
            name: 数据集名称（用于生成表名）
            source: 数据来源描述
            status: 'raw' / 'cleaned' / 'analyzed'
            tags: 标签列表
            note: 备注
            if_exists: 'append' / 'replace' / 'fail'

        Returns:
            dict: {
                "table_name": str,
                "row_count": int,
                "col_count": int,
                "stored_at": str,
                "meta_id": int
            }
        """
        ...

    def load(self, table_name: str = None, name: str = None, query: str = None) -> pd.DataFrame:
        """
        从数据库加载数据

        Args:
            table_name: 直接指定表名
            name: 按数据集名称加载（取最新一条）
            query: 自定义 SQL 查询

        Returns:
            pd.DataFrame

        Note:
            table_name / name / query 三选一，优先级: table_name > query > name
        """
        ...

    def load_meta(self, table_name: str = None, name: str = None, status: str = None) -> pd.DataFrame:
        """
        查询存储元数据

        Args:
            table_name: 按表名过滤
            name: 按数据集名称过滤（模糊匹配）
            status: 按状态过滤

        Returns:
            pd.DataFrame: 元数据记录
        """
        ...

    def delete(self, table_name: str) -> bool:
        """
        删除数据表及其元数据

        Args:
            table_name: 要删除的表名

        Returns:
            bool: 是否成功
        """
        ...

    def list_tables(self) -> list:
        """列出所有 _data_ 前缀的用户数据表"""
        ...

    def test_connection(self) -> bool:
        """测试数据库连接是否正常"""
        ...

    def get_adapter(self) -> BaseAdapter:
        """获取底层适配器（高级用法）"""
        ...

    def close(self):
        """关闭连接"""
        ...
```

### 3.2 StoreConfig

```python
class StoreConfig:
    """数据库连接配置"""

    def __init__(
        self,
        host: str = "localhost",
        port: int = 3306,
        user: str = "root",
        password: str = "",
        database: str = "data_analysis",
        charset: str = "utf8mb4",
        pool_size: int = 5,
    ):
        ...
```

---

## 4. 编码规范（与现有模块保持一致）

1. **Windows 编码修复**：模块顶部添加 stdout/stderr TextIOWrapper（与其他模块一致）
2. **日志**：使用 `logging.getLogger(__name__)`
3. **类型注解**：所有公开方法必须有参数和返回值的类型注解
4. **链式调用**：DataStore 不需要链式（与 DataCleaner 不同，存储操作是幂等的），但 save 返回 self 也可接受
5. **错误处理**：
   - 连接失败 → 明确报错，提示检查配置
   - 表已存在 → 根据 if_exists 参数处理
   - SQL 注入 → 使用参数化查询，表名用白名单校验
6. **docstring**：中文 docstring，格式与现有模块一致
7. **依赖**：`mysql-connector-python`（不使用 SQLAIchemy，保持轻量）

---

## 5. 安全要求

- **表名白名单**：用户传入的 name 需经过正则校验 `^[a-zA-Z0-9_\u4e00-\u9fff]+$`，防止注入
- **参数化查询**：所有用户输入的值用 `?` 占位符，绝不拼 SQL
- **密码**：不在日志中打印密码，支持从环境变量 `DATA_STORE_PASSWORD` 读取
- **表名生成**：由代码生成，不可由用户直接指定完整表名

---

## 6. 预留扩展接口

BaseAdapter 中定义以下方法，当前 MySQLAdapter 实现，未来适配器也需实现：

```python
class BaseAdapter(ABC):
    @abstractmethod
    def connect(self) -> bool: ...

    @abstractmethod
    def close(self): ...

    @abstractmethod
    def save_df(self, df, table_name, if_exists) -> dict: ...

    @abstractmethod
    def load_df(self, table_name) -> pd.DataFrame: ...

    @abstractmethod
    def execute_sql(self, sql, params=None) -> pd.DataFrame: ...

    @abstractmethod
    def list_tables(self, prefix: str = "_data_") -> list: ...

    @abstractmethod
    def table_exists(self, table_name: str) -> bool: ...

    @abstractmethod
    def create_table(self, table_name: str, df: pd.DataFrame): ...

    @abstractmethod
    def drop_table(self, table_name: str) -> bool: ...

    @abstractmethod
    def test_connection(self) -> bool: ...
```

---

## 7. 文件结构

```
src/
├── data_reader.py          # (现有) 文件读取
├── data_quality_report.py  # (现有) 质量检测
├── data_cleaner.py         # (现有) 数据清洗
├── report_generator.py     # (现有) 基础报告
├── deep_analyzer.py        # (S2/S3 新增) 深度分析
├── data_store.py           # (S1 新增) 数据存储 ← 本次目标
└── __pycache__/
```

---

## 8. 验收标准

- [ ] `DataStore` 类可实例化并连接 MySQL
- [ ] `save()` 能将 DataFrame 写入数据库，自动创建表 + 写入元数据
- [ ] `load()` 能按表名/名称/SQL 查询三种方式加载数据
- [ ] `load_meta()` 能查询元数据
- [ ] `delete()` 能删除表+元数据
- [ ] `list_tables()` 列出所有用户数据表
- [ ] `test_connection()` 测试连接
- [ ] 表名安全校验（防注入）
- [ ] 密码支持环境变量
- [ ] BaseAdapter 抽象基类定义完整
- [ ] MySQLAdapter 实现所有抽象方法
- [ ] 代码风格与现有模块一致（中文 docstring、类型注解、日志格式）
- [ ] `if __name__ == "__main__"` 有独立测试代码（创建+写入+读取+删除）
- [ ] 新增依赖在 requirements 中声明

---

## 9. 依赖

```
mysql-connector-python>=8.0.0
```

（pandas, numpy 已有依赖）

---

*Planner: GLM5Turbo | 2026-03-23 19:18 GMT+8*
*下一步: 交给 Builder (GLM47) 实现 data_store.py*
