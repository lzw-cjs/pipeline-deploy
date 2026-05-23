"""
数据存储模块 - data_store.py
为数据分析流水线提供统一的数据持久化层，支持 MySQL 存储
"""

import pandas as pd
import re
import os
import sys
import io
import logging
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional, Union, List, Dict, Any
from contextlib import contextmanager

# 仅在 Windows 平台修复终端编码（避免重复包装）
if sys.platform == 'win32' and not isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    except (ValueError, AttributeError):
        pass
if sys.platform == 'win32' and not isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
    except (ValueError, AttributeError):
        pass

logger = logging.getLogger(__name__)


# ==================== 配置类 ====================

class StoreConfig:
    """
    数据库连接配置
    """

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
        """
        Args:
            host: 数据库主机地址
            port: 数据库端口
            user: 数据库用户名
            password: 数据库密码（留空则从环境变量 DATA_STORE_PASSWORD 读取）
            database: 数据库名称
            charset: 字符集
            pool_size: 连接池大小（暂未实现，预留未来连接池使用）
        """
        self.host = host
        self.port = port
        self.user = user
        # 优先使用传入的密码，否则从环境变量读取
        self.password = password if password else os.environ.get("DATA_STORE_PASSWORD", "")
        self.database = database
        self.charset = charset
        self.pool_size = pool_size


# ==================== 抽象基类 ====================

class BaseAdapter(ABC):
    """
    数据库适配器抽象基类

    定义所有适配器必须实现的方法接口
    """

    @abstractmethod
    def connect(self) -> bool:
        """
        建立数据库连接

        Returns:
            bool: 连接是否成功
        """
        ...

    @abstractmethod
    def close(self):
        """关闭数据库连接"""
        ...

    @abstractmethod
    def save_df(self, df: pd.DataFrame, table_name: str, if_exists: str = "append", chunk_size: int = 10000) -> Dict[str, Any]:
        """
        保存 DataFrame 到数据库

        Args:
            df: 要保存的 DataFrame
            table_name: 表名
            if_exists: 'append' / 'replace' / 'fail'
            chunk_size: 分批写入时每批的行数（默认 10000）

        Returns:
            dict: 包含 row_count, col_count 等信息
        """
        ...

    @abstractmethod
    def load_df(self, table_name: str) -> pd.DataFrame:
        """
        从数据库加载 DataFrame

        Args:
            table_name: 表名

        Returns:
            pd.DataFrame: 加载的数据
        """
        ...

    @abstractmethod
    def execute_sql(self, sql: str, params: Optional[tuple] = None) -> pd.DataFrame:
        """
        执行 SQL 查询

        Args:
            sql: SQL 语句
            params: 参数元组（用于参数化查询）

        Returns:
            pd.DataFrame: 查询结果
        """
        ...

    @abstractmethod
    def list_tables(self, prefix: str = "_data_") -> List[str]:
        """
        列出所有表名

        Args:
            prefix: 表名前缀过滤

        Returns:
            list: 表名列表
        """
        ...

    @abstractmethod
    def table_exists(self, table_name: str) -> bool:
        """
        检查表是否存在

        Args:
            table_name: 表名

        Returns:
            bool: 是否存在
        """
        ...

    @abstractmethod
    def create_table(self, table_name: str, df: pd.DataFrame) -> bool:
        """
        创建表

        Args:
            table_name: 表名
            df: 用于推断表结构的 DataFrame

        Returns:
            bool: 是否成功
        """
        ...

    @abstractmethod
    def drop_table(self, table_name: str) -> bool:
        """
        删除表

        Args:
            table_name: 表名

        Returns:
            bool: 是否成功
        """
        ...

    @abstractmethod
    def test_connection(self) -> bool:
        """
        测试连接是否正常

        Returns:
            bool: 是否连接正常
        """
        ...

    @abstractmethod
    def generate_table_name(self, name: str) -> str:
        """
        根据数据集名称生成表名

        Args:
            name: 数据集名称

        Returns:
            str: 生成的表名
        """
        ...

    @abstractmethod
    def insert_meta(
        self,
        table_name: str,
        source: str,
        row_count: int,
        col_count: int,
        status: str = "raw",
        tags: Optional[List[str]] = None,
        note: str = "",
    ) -> int:
        """
        插入元数据记录

        Args:
            table_name: 表名
            source: 数据来源描述
            row_count: 行数
            col_count: 列数
            status: 状态
            tags: 标签列表
            note: 备注

        Returns:
            int: 插入记录的 ID
        """
        ...

    @abstractmethod
    def load_meta(
        self,
        table_name: Optional[str] = None,
        name: Optional[str] = None,
        status: Optional[str] = None,
    ) -> pd.DataFrame:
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

    @abstractmethod
    def delete_meta(self, table_name: str) -> bool:
        """
        删除元数据记录

        Args:
            table_name: 表名

        Returns:
            bool: 是否成功
        """
        ...


# ==================== MySQL 适配器 ====================

class MySQLAdapter(BaseAdapter):
    """
    MySQL 数据库适配器实现
    """

    # 表名安全校验正则（防止 SQL 注入）
    _SAFE_NAME_PATTERN = re.compile(r'^[a-zA-Z0-9_\u4e00-\u9fff]+$')

    def __init__(self, config: StoreConfig):
        """
        Args:
            config: 数据库连接配置
        """
        self.config = config
        self.connection = None
        self._connected = False

    def _get_connection(self):
        """获取数据库连接（延迟加载）"""
        try:
            import mysql.connector
            return mysql.connector.connect(
                host=self.config.host,
                port=self.config.port,
                user=self.config.user,
                password=self.config.password,
                database=self.config.database,
                charset=self.config.charset,
                autocommit=True,
            )
        except ImportError:
            raise ImportError(
                "mysql-connector-python 未安装，请运行: pip install mysql-connector-python"
            )
        except Exception as e:
            raise ConnectionError(f"MySQL 连接失败: {e}")

    def _validate_name(self, name: str, field_name: str = "name") -> str:
        """
        校验表名/数据集名称是否安全

        Args:
            name: 待校验的名称
            field_name: 字段名称（用于错误提示）

        Returns:
            str: 原名称（通过校验）

        Raises:
            ValueError: 名称不合法
        """
        if not name:
            raise ValueError(f"{field_name} 不能为空")
        if not self._SAFE_NAME_PATTERN.match(name):
            raise ValueError(
                f"{field_name} 包含非法字符，仅允许字母、数字、下划线、中文: {name}"
            )
        return name

    def generate_table_name(self, name: str) -> str:
        """
        根据数据集名称生成表名

        格式: _data_{name}_{timestamp}
        """
        name = self._validate_name(name, "数据集名称")
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"_data_{name}_{timestamp}"

    def _create_meta_table(self) -> bool:
        """创建元数据表（如果不存在）"""
        sql = """
        CREATE TABLE IF NOT EXISTS _data_store_meta (
            id          INT AUTO_INCREMENT PRIMARY KEY,
            table_name  VARCHAR(128) NOT NULL,
            source      VARCHAR(512),
            row_count   INT,
            col_count   INT,
            stored_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
            status      ENUM('raw', 'cleaned', 'analyzed') DEFAULT 'raw',
            tags        VARCHAR(512),
            note        TEXT,
            INDEX idx_table_name (table_name),
            INDEX idx_status (status),
            INDEX idx_stored_at (stored_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """
        try:
            with self._cursor() as cursor:
                cursor.execute(sql)
                return True
        except Exception as e:
            logger.error(f"创建元数据表失败: {e}")
            return False

    def connect(self) -> bool:
        """
        建立数据库连接

        Returns:
            bool: 连接是否成功
        """
        try:
            self.connection = self._get_connection()
            self._connected = True
            logger.info(f"成功连接 MySQL: {self.config.host}:{self.config.port}/{self.config.database}")
            # 确保元数据表存在
            self._create_meta_table()
            return True
        except Exception as e:
            logger.error(f"MySQL 连接失败: {e}")
            self._connected = False
            return False

    def close(self):
        """关闭数据库连接"""
        if self.connection and self._connected:
            self.connection.close()
            self._connected = False
            logger.info("MySQL 连接已关闭")

    @contextmanager
    def _cursor(self):
        """获取游标的上下文管理器"""
        conn = self.connection if self._connected else self._get_connection()
        cursor = conn.cursor()
        try:
            yield cursor
        finally:
            cursor.close()
            if not self._connected:
                conn.close()

    def save_df(self, df: pd.DataFrame, table_name: str, if_exists: str = "append", chunk_size: int = 10000) -> Dict[str, Any]:
        """
        保存 DataFrame 到数据库

        Args:
            df: 要保存的 DataFrame
            table_name: 表名
            if_exists: 'append' / 'replace' / 'fail'
            chunk_size: 分批写入时每批的行数（默认 10000）

        Returns:
            dict: 包含 row_count, col_count 等信息
        """
        if if_exists not in ("append", "replace", "fail"):
            raise ValueError(f"if_exists 参数无效: {if_exists}")

        table_name = self._validate_name(table_name, "表名")
        table_exists = self.table_exists(table_name)

        if table_exists:
            if if_exists == "fail":
                raise ValueError(f"表已存在: {table_name}")
            elif if_exists == "replace":
                self.drop_table(table_name)

        # 如果表不存在，创建表
        if not table_exists or if_exists == "replace":
            self.create_table(table_name, df)

        # 插入数据（分批写入）
        try:
            with self._cursor() as cursor:
                # 准备 INSERT 语句
                columns = list(df.columns)
                placeholders = ", ".join(["%s"] * len(columns))
                columns_str = ", ".join([f"`{col}`" for col in columns])
                sql = f"INSERT INTO `{table_name}` ({columns_str}) VALUES ({placeholders})"

                # 批量插入（分批处理大数据量）
                records = df.where(pd.notnull(df), None).values.tolist()
                total_rows = len(records)

                for i in range(0, total_rows, chunk_size):
                    chunk = records[i:i + chunk_size]
                    cursor.executemany(sql, chunk)

                logger.info(f"保存成功: {table_name}, 行数: {total_rows}")

                return {
                    "table_name": table_name,
                    "row_count": total_rows,
                    "col_count": len(df.columns),
                }
        except Exception as e:
            logger.error(f"保存数据失败: {e}")
            raise

    def load_df(self, table_name: str) -> pd.DataFrame:
        """
        从数据库加载 DataFrame

        Args:
            table_name: 表名

        Returns:
            pd.DataFrame: 加载的数据
        """
        table_name = self._validate_name(table_name, "表名")

        if not self.table_exists(table_name):
            raise ValueError(f"表不存在: {table_name}")

        sql = f"SELECT * FROM `{table_name}`"
        return self.execute_sql(sql)

    def execute_sql(self, sql: str, params: Optional[tuple] = None) -> pd.DataFrame:
        """
        执行 SQL 查询

        Args:
            sql: SQL 语句
            params: 参数元组（用于参数化查询）

        Returns:
            pd.DataFrame: 查询结果
        """
        try:
            with self._cursor() as cursor:
                if params:
                    cursor.execute(sql, params)
                else:
                    cursor.execute(sql)

                result = cursor.fetchall()
                columns = [desc[0] for desc in cursor.description]

                df = pd.DataFrame(result, columns=columns)
                logger.info(f"执行 SQL: {sql[:50]}... 返回 {len(df)} 行")
                return df
        except Exception as e:
            logger.error(f"执行 SQL 失败: {e}")
            raise

    def list_tables(self, prefix: str = "_data_") -> List[str]:
        """
        列出所有表名

        Args:
            prefix: 表名前缀过滤

        Returns:
            list: 表名列表
        """
        sql = """
        SELECT TABLE_NAME
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME LIKE %s
        ORDER BY TABLE_NAME
        """
        try:
            with self._cursor() as cursor:
                cursor.execute(sql, (self.config.database, f"{prefix}%"))
                result = cursor.fetchall()
                return [row[0] for row in result]
        except Exception as e:
            logger.error(f"列出表失败: {e}")
            return []

    def table_exists(self, table_name: str) -> bool:
        """
        检查表是否存在

        Args:
            table_name: 表名

        Returns:
            bool: 是否存在
        """
        sql = """
        SELECT COUNT(*)
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
        """
        try:
            with self._cursor() as cursor:
                cursor.execute(sql, (self.config.database, table_name))
                count = cursor.fetchone()[0]
                return count > 0
        except Exception as e:
            logger.error(f"检查表存在性失败: {e}")
            return False

    def create_table(self, table_name: str, df: pd.DataFrame) -> bool:
        """
        创建表

        Args:
            table_name: 表名
            df: 用于推断表结构的 DataFrame

        Returns:
            bool: 是否成功
        """
        table_name = self._validate_name(table_name, "表名")

        # 推断列类型
        column_defs = []
        for col in df.columns:
            dtype = df[col].dtype
            if pd.api.types.is_integer_dtype(dtype):
                col_type = "INT"
            elif pd.api.types.is_float_dtype(dtype):
                col_type = "DOUBLE"
            elif pd.api.types.is_bool_dtype(dtype):
                col_type = "TINYINT(1)"
            elif pd.api.types.is_datetime64_any_dtype(dtype):
                col_type = "DATETIME"
            else:
                col_type = "TEXT"

            column_defs.append(f"`{col}` {col_type}")

        # 添加主键列
        columns_str = "_id INT AUTO_INCREMENT PRIMARY KEY, " + ", ".join(column_defs)
        sql = f"CREATE TABLE `{table_name}` ({columns_str}) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"

        try:
            with self._cursor() as cursor:
                cursor.execute(sql)
                logger.info(f"创建表成功: {table_name}")
                return True
        except Exception as e:
            logger.error(f"创建表失败: {e}")
            raise

    def drop_table(self, table_name: str) -> bool:
        """
        删除表

        Args:
            table_name: 表名

        Returns:
            bool: 是否成功
        """
        table_name = self._validate_name(table_name, "表名")

        sql = f"DROP TABLE IF EXISTS `{table_name}`"
        try:
            with self._cursor() as cursor:
                cursor.execute(sql)
                logger.info(f"删除表成功: {table_name}")
                return True
        except Exception as e:
            logger.error(f"删除表失败: {e}")
            return False

    def test_connection(self) -> bool:
        """
        测试连接是否正常

        Returns:
            bool: 是否连接正常
        """
        try:
            sql = "SELECT 1"
            with self._cursor() as cursor:
                cursor.execute(sql)
                cursor.fetchone()
            logger.info("数据库连接测试通过")
            return True
        except Exception as e:
            logger.error(f"数据库连接测试失败: {e}")
            return False

    def insert_meta(
        self,
        table_name: str,
        source: str,
        row_count: int,
        col_count: int,
        status: str = "raw",
        tags: Optional[List[str]] = None,
        note: str = "",
    ) -> int:
        """
        插入元数据记录

        Args:
            table_name: 表名
            source: 数据来源描述
            row_count: 行数
            col_count: 列数
            status: 状态
            tags: 标签列表
            note: 备注

        Returns:
            int: 插入记录的 ID
        """
        tags_str = ",".join(tags) if tags else ""
        sql = """
        INSERT INTO _data_store_meta (table_name, source, row_count, col_count, status, tags, note)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """
        try:
            with self._cursor() as cursor:
                cursor.execute(sql, (table_name, source, row_count, col_count, status, tags_str, note))
                return cursor.lastrowid
        except Exception as e:
            logger.error(f"插入元数据失败: {e}")
            raise

    def load_meta(
        self,
        table_name: Optional[str] = None,
        name: Optional[str] = None,
        status: Optional[str] = None,
    ) -> pd.DataFrame:
        """
        查询存储元数据

        Args:
            table_name: 按表名过滤
            name: 按数据集名称过滤（模糊匹配）
            status: 按状态过滤

        Returns:
            pd.DataFrame: 元数据记录
        """
        conditions = []
        params = []

        if table_name:
            conditions.append("table_name = %s")
            params.append(table_name)

        if name:
            conditions.append("table_name LIKE %s")
            params.append(f"%_data_{name}_%")

        if status:
            conditions.append("status = %s")
            params.append(status)

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        sql = f"""
        SELECT id, table_name, source, row_count, col_count, stored_at, status, tags, note
        FROM _data_store_meta
        WHERE {where_clause}
        ORDER BY stored_at DESC
        """

        try:
            with self._cursor() as cursor:
                cursor.execute(sql, params)
                result = cursor.fetchall()
                columns = ["id", "table_name", "source", "row_count", "col_count", "stored_at", "status", "tags", "note"]
                return pd.DataFrame(result, columns=columns)
        except Exception as e:
            logger.error(f"查询元数据失败: {e}")
            raise RuntimeError(f"查询元数据失败: {e}")

    def delete_meta(self, table_name: str) -> bool:
        """
        删除元数据记录

        Args:
            table_name: 表名

        Returns:
            bool: 是否成功
        """
        sql = "DELETE FROM _data_store_meta WHERE table_name = %s"
        try:
            with self._cursor() as cursor:
                cursor.execute(sql, (table_name,))
                return True
        except Exception as e:
            logger.error(f"删除元数据失败: {e}")
            return False


# ==================== 门面类 ====================

class DataStore:
    """
    数据存储门面类

    提供统一的 save/load/delete/query 接口，内部路由到具体适配器
    """

    def __init__(self, config: Optional[StoreConfig] = None):
        """
        Args:
            config: 存储配置（连接参数等）
        """
        if config is None:
            config = StoreConfig()

        self.config = config
        self.adapter = MySQLAdapter(config)
        logger.info(f"初始化 DataStore: {config.host}:{config.port}/{config.database}")

    def save(
        self,
        df: pd.DataFrame,
        name: str,
        source: str = "",
        status: str = "raw",
        tags: Optional[List[str]] = None,
        note: str = "",
        if_exists: str = "append",
        chunk_size: int = 10000,
    ) -> Dict[str, Any]:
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
            chunk_size: 分批写入时每批的行数（默认 10000）

        Returns:
            dict: {
                "table_name": str,
                "row_count": int,
                "col_count": int,
                "stored_at": str,
                "meta_id": int
            }
        """
        if not isinstance(df, pd.DataFrame):
            raise TypeError("df 参数必须是 pandas.DataFrame")

        if status not in ("raw", "cleaned", "analyzed"):
            raise ValueError(f"status 参数无效: {status}，可选: raw, cleaned, analyzed")

        # 生成表名
        table_name = self.adapter.generate_table_name(name)

        # 保存数据
        save_result = self.adapter.save_df(df, table_name, if_exists, chunk_size)

        # 插入元数据
        meta_id = self.adapter.insert_meta(
            table_name=table_name,
            source=source,
            row_count=save_result["row_count"],
            col_count=save_result["col_count"],
            status=status,
            tags=tags,
            note=note,
        )

        logger.info(f"数据存储完成: {table_name}, 元数据 ID: {meta_id}")

        return {
            "table_name": table_name,
            "row_count": save_result["row_count"],
            "col_count": save_result["col_count"],
            "stored_at": datetime.now().isoformat(),
            "meta_id": meta_id,
        }

    def load(
        self,
        table_name: Optional[str] = None,
        name: Optional[str] = None,
        query: Optional[str] = None,
    ) -> pd.DataFrame:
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
        # 参数校验：必须指定其中一个
        if table_name is None and name is None and query is None:
            raise ValueError("必须指定 table_name / name / query 之一")

        if table_name is not None:
            # 按表名加载
            return self.adapter.load_df(table_name)

        elif query is not None:
            # 自定义 SQL 查询
            return self.adapter.execute_sql(query)

        elif name is not None:
            # 按数据集名称加载（取最新）
            meta_df = self.adapter.load_meta(name=name)
            if meta_df.empty:
                raise ValueError(f"未找到数据集: {name}")

            # 取最新的一条
            latest_table = meta_df.iloc[0]["table_name"]
            logger.info(f"加载最新数据集: {latest_table}")
            return self.adapter.load_df(latest_table)

    def load_meta(
        self,
        table_name: Optional[str] = None,
        name: Optional[str] = None,
        status: Optional[str] = None,
    ) -> pd.DataFrame:
        """
        查询存储元数据

        Args:
            table_name: 按表名过滤
            name: 按数据集名称过滤（模糊匹配）
            status: 按状态过滤

        Returns:
            pd.DataFrame: 元数据记录
        """
        return self.adapter.load_meta(table_name, name, status)

    def delete(self, table_name: str) -> bool:
        """
        删除数据表及其元数据

        Args:
            table_name: 要删除的表名

        Returns:
            bool: 是否成功
        """
        # 先删除元数据
        self.adapter.delete_meta(table_name)

        # 再删除数据表
        success = self.adapter.drop_table(table_name)

        if success:
            logger.info(f"删除成功: {table_name}")

        return success

    def list_tables(self) -> List[str]:
        """
        列出所有 _data_ 前缀的用户数据表

        Returns:
            list: 表名列表
        """
        return self.adapter.list_tables(prefix="_data_")

    def test_connection(self) -> bool:
        """
        测试数据库连接是否正常

        Returns:
            bool: 是否连接正常
        """
        return self.adapter.test_connection()

    def get_adapter(self) -> BaseAdapter:
        """
        获取底层适配器（高级用法）

        Returns:
            BaseAdapter: 底层适配器实例
        """
        return self.adapter

    def close(self):
        """关闭连接"""
        self.adapter.close()


# ==================== 独立测试代码 ====================

if __name__ == "__main__":
    import numpy as np

    logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')

    logger.info("=" * 60)
    logger.info("data_store.py 独立测试")
    logger.info("=" * 60)

    # 创建测试数据
    logger.info("\n[1] 创建测试数据...")
    test_data = {
        "id": [1, 2, 3, 4, 5],
        "name": ["张三", "李四", "王五", "赵六", "钱七"],
        "age": [25, 30, 35, 40, 25],
        "salary": [8000.0, 12000.0, 15000.0, 20000.0, 9000.0],
        "city": ["北京", "上海", "北京", "广州", "上海"],
        "join_date": pd.to_datetime(["2020-01-01", "2019-05-15", "2018-11-20", "2017-03-10", "2021-07-01"]),
    }
    df = pd.DataFrame(test_data)
    logger.info(f"测试数据: {len(df)} 行 x {len(df.columns)} 列")
    print(df)

    # 初始化 DataStore（注意：需要 MySQL 服务运行中）
    logger.info("\n[2] 初始化 DataStore...")
    config = StoreConfig(
        host="localhost",
        port=3306,
        user="root",
        password="",  # 从环境变量 DATA_STORE_PASSWORD 读取
        database="data_analysis",
    )
    store = DataStore(config)

    # 测试连接
    logger.info("\n[3] 测试数据库连接...")
    try:
        if store.test_connection():
            logger.info("[OK] 连接成功")
        else:
            logger.error("❌ 连接失败")
            sys.exit(1)
    except Exception as e:
        logger.error(f"❌ 连接失败: {e}")
        logger.warning("请确保 MySQL 服务已启动，并且数据库 'data_analysis' 已创建")
        logger.warning("可通过以下命令创建数据库: CREATE DATABASE data_analysis;")
        sys.exit(1)

    # 保存数据
    logger.info("\n[4] 保存数据到数据库...")
    try:
        result = store.save(
            df,
            name="test_employees",
            source="独立测试生成",
            status="raw",
            tags=["测试", "员工数据"],
            note="用于测试 data_store 模块",
        )
        table_name = result["table_name"]
        logger.info(f"[OK] 保存成功: {table_name}")
        logger.info(f"   行数: {result['row_count']}, 列数: {result['col_count']}, 元数据 ID: {result['meta_id']}")
    except Exception as e:
        logger.error(f"❌ 保存失败: {e}")
        sys.exit(1)

    # 加载数据
    logger.info("\n[5] 加载数据...")
    try:
        loaded_df = store.load(table_name=table_name)
        logger.info(f"[OK] 加载成功: {len(loaded_df)} 行 x {len(loaded_df.columns)} 列")
        print(loaded_df)
    except Exception as e:
        logger.error(f"❌ 加载失败: {e}")
        sys.exit(1)

    # 按名称加载
    logger.info("\n[6] 按名称加载最新数据...")
    try:
        loaded_by_name = store.load(name="test_employees")
        logger.info(f"[OK] 加载成功: {len(loaded_by_name)} 行")
    except Exception as e:
        logger.error(f"❌ 加载失败: {e}")

    # 列出所有表
    logger.info("\n[7] 列出所有数据表...")
    try:
        tables = store.list_tables()
        logger.info(f"[OK] 共找到 {len(tables)} 个数据表:")
        for t in tables:
            logger.info(f"   - {t}")
    except Exception as e:
        logger.error(f"❌ 列表获取失败: {e}")

    # 查询元数据
    logger.info("\n[8] 查询元数据...")
    try:
        meta_df = store.load_meta(name="test_employees")
        if not meta_df.empty:
            logger.info(f"[OK] 找到 {len(meta_df)} 条元数据记录:")
            for _, row in meta_df.iterrows():
                logger.info(f"   - 表: {row['table_name']}, 状态: {row['status']}, 来源: {row['source']}")
        else:
            logger.warning("[!]  未找到元数据")
    except Exception as e:
        logger.error(f"❌ 元数据查询失败: {e}")

    # 自定义 SQL 查询
    logger.info("\n[9] 自定义 SQL 查询...")
    try:
        query_df = store.load(query=f"SELECT * FROM `{table_name}` WHERE age > 30")
        logger.info(f"[OK] 查询成功: {len(query_df)} 行 (age > 30)")
        print(query_df)
    except Exception as e:
        logger.error(f"❌ 查询失败: {e}")

    # 删除数据
    logger.info("\n[10] 删除数据表...")
    try:
        if store.delete(table_name):
            logger.info(f"[OK] 删除成功: {table_name}")
        else:
            logger.warning(f"[!]  删除失败: {table_name}")
    except Exception as e:
        logger.error(f"❌ 删除失败: {e}")

    # 再次查询验证删除
    logger.info("\n[11] 验证删除...")
    try:
        remaining = store.list_tables()
        if table_name in remaining:
            logger.warning(f"[!]  表仍然存在: {table_name}")
        else:
            logger.info(f"[OK] 表已删除: {table_name}")
    except Exception as e:
        logger.error(f"❌ 验证失败: {e}")

    # 关闭连接
    logger.info("\n[12] 关闭连接...")
    store.close()

    logger.info("\n" + "=" * 60)
    logger.info("测试完成 [OK]")
    logger.info("=" * 60)
