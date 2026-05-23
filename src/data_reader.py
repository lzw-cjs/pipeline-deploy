"""
数据读取模块 - data_reader.py
支持 CSV 和 Excel 文件读取，自动处理编码问题
"""

import pandas as pd
import os
import sys
import io
import logging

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

import chardet

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='[%(levelname)s] %(message)s'
)
logger = logging.getLogger(__name__)

# 编码检测参数
ENCODING_SAMPLE_MIN = 5120    # 最少采样 5KB
ENCODING_SAMPLE_MAX = 100000  # 最多采样 100KB
ENCODING_SAMPLE_RATIO = 0.1   # 采样文件前 10%


def detect_encoding(file_path: str) -> str:
    """
    检测文件编码，动态计算采样大小

    Args:
        file_path: 文件路径

    Returns:
        str: 检测到的编码名称
    """
    try:
        file_size = os.path.getsize(file_path)
        sample_size = max(
            ENCODING_SAMPLE_MIN,
            min(int(file_size * ENCODING_SAMPLE_RATIO), ENCODING_SAMPLE_MAX)
        )
        sample_size = min(sample_size, file_size)

        with open(file_path, 'rb') as f:
            raw_data = f.read(sample_size)
            result = chardet.detect(raw_data)
            confidence = result.get('confidence', 0)
            encoding = result.get('encoding', 'utf-8') or 'utf-8'

            if confidence < 0.5:
                logger.warning(f"编码检测置信度较低: {confidence:.2f}，结果: {encoding}")

            return encoding
    except Exception as e:
        logger.warning(f"编码检测失败: {e}，使用默认 utf-8")
        return 'utf-8'


def read_data(file_path: str, **kwargs) -> pd.DataFrame:
    """
    读取 CSV 或 Excel 文件

    Args:
        file_path: 文件路径
        **kwargs: 传递给 pandas 的额外参数

    Returns:
        pd.DataFrame: 读取的数据

    Raises:
        FileNotFoundError: 文件不存在
        ValueError: 不支持的文件格式
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"文件不存在: {file_path}")

    ext = os.path.splitext(file_path)[1].lower()

    if ext == '.csv':
        return _read_csv(file_path, **kwargs)
    elif ext in ('.xlsx', '.xls'):
        return _read_excel(file_path, **kwargs)
    else:
        raise ValueError(f"不支持的文件格式: {ext}，仅支持 .csv, .xlsx, .xls")


def _read_csv(file_path: str, **kwargs) -> pd.DataFrame:
    """读取 CSV 文件，自动处理编码"""
    encoding = kwargs.pop('encoding', None)

    if encoding is None:
        encoding = detect_encoding(file_path)

    encodings = [encoding, 'utf-8', 'gbk', 'gb2312', 'latin1']

    for enc in encodings:
        try:
            df = pd.read_csv(file_path, encoding=enc, **kwargs)
            logger.info(f"成功读取，编码: {enc}")
            return df
        except (UnicodeDecodeError, pd.errors.ParserError):
            continue

    raise ValueError(f"无法解码文件: {file_path}，尝试的编码: {encodings}")


def _read_excel(file_path: str, **kwargs) -> pd.DataFrame:
    """
    读取 Excel 文件，自动选择引擎

    优先尝试 openpyxl，失败后尝试 xlrd
    """
    engines = [
        ('openpyxl', '.xlsx'),
        ('xlrd', '.xls'),
        ('openpyxl', '.xls'),  # openpyxl 也能读部分 .xls
    ]

    last_error = None
    for engine, supported_ext in engines:
        try:
            df = pd.read_excel(file_path, engine=engine, **kwargs)
            logger.info(f"成功读取 Excel 文件 (engine: {engine})")
            return df
        except (ImportError, Exception) as e:
            last_error = e
            logger.debug(f"引擎 {engine} 失败: {e}")
            continue

    raise ImportError(
        f"读取 Excel 失败，所有引擎均不可用。"
        f"请运行: pip install openpyxl xlrd"
    ) from last_error


def show_data_info(df: pd.DataFrame, title: str = "数据概览") -> None:
    """
    输出 DataFrame 的基本信息

    Args:
        df: 数据
        title: 标题
    """
    sep = "=" * 50
    print(f"\n{sep}")
    print(f"  {title}")
    print(sep)
    print(f"  行数: {len(df)}")
    print(f"  列数: {len(df.columns)}")
    print(f"  内存占用: {df.memory_usage(deep=True).sum() / 1024:.1f} KB")
    print(sep)

    print("\n[列信息]")
    for col in df.columns:
        dtype = df[col].dtype
        non_null = df[col].count()
        null_count = df[col].isnull().sum()
        null_pct = null_count / len(df) * 100 if len(df) > 0 else 0
        print(f"  - {col:<25} 类型: {str(dtype):<12} 非空: {non_null:<8} 缺失: {null_count} ({null_pct:.1f}%)")

    print(f"\n[前5行预览]")
    print(df.head().to_string())

    print(f"\n[数值列统计]")
    numeric_cols = df.select_dtypes(include='number').columns
    if len(numeric_cols) > 0:
        print(df[numeric_cols].describe().to_string())
    else:
        print("  (无数值列)")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        file_path = sys.argv[1]
    else:
        logger.info("未指定文件，使用示例数据")
        data = {
            "姓名": ["张三", "李四", "王五", "赵六", "钱七", None],
            "年龄": [25, 30, 35, 40, 25, 28],
            "城市": ["北京", "上海", "北京", "广州", "上海", "深圳"],
            "工资": [8000, 12000, 15000, None, 9000, 11000],
        }
        df = pd.DataFrame(data)
        sample_path = os.path.join(os.path.dirname(__file__), '..', 'data', 'sample_data.csv')
        os.makedirs(os.path.dirname(sample_path), exist_ok=True)
        df.to_csv(sample_path, index=False, encoding='utf-8-sig')
        logger.info(f"示例数据已保存: {sample_path}")
        file_path = sample_path

    df = read_data(file_path)
    show_data_info(df, f"数据概览: {os.path.basename(file_path)}")
