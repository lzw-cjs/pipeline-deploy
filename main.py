"""
数据分析流水线 v2.0 - main.py
整合读取、质量检测、清洗、基础报告、深度分析、统一报告、MySQL存储七大模块

v1.0 流程: 读取 -> 质量检测 -> 清洗 -> 基础报告
v2.0 流程: 读取 -> 质量检测 -> 清洗 -> 基础报告 -> [深度分析] -> [统一报告] -> [MySQL存储]
"""

import argparse
import os
import traceback
import sys
import io
import logging
import time
import re
import pandas as pd
from datetime import datetime
from typing import List, Dict, Any, Optional

# Windows 终端编码修复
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

# 添加 src 到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

# 导入 v1.0 模块
try:
    from data_reader import read_data, show_data_info
    from data_quality_report import generate_quality_report
    from data_cleaner import DataCleaner
    from report_generator import ReportGenerator
except ImportError as e:
    print(f"[ERROR] 导入 v1.0 模块失败: {e}")
    print("[INFO] 请确保 src/ 目录包含以下模块: data_reader, data_quality_report, data_cleaner, report_generator")
    sys.exit(1)

# 导入 v2.0 模块 (可选)
try:
    from deep_analyzer import DeepAnalyzer
    HAS_DEEP_ANALYZER = True
except ImportError as e:
    HAS_DEEP_ANALYZER = False
    DeepAnalyzer = None

try:
    from analysis_report import AnalysisReport
    HAS_ANALYSIS_REPORT = True
except ImportError as e:
    HAS_ANALYSIS_REPORT = False
    logger.warning(f"AnalysisReport 不可用: {e}")

try:
    from plain_report import PlainReportGenerator
    HAS_PLAIN_REPORT = True
except ImportError:
    HAS_PLAIN_REPORT = False
    HAS_ANALYSIS_REPORT = False
    AnalysisReport = None

try:
    from data_auditor import DataAuditor
    HAS_DATA_AUDITOR = True
except ImportError as e:
    HAS_DATA_AUDITOR = False
    DataAuditor = None

try:
    from data_store import DataStore, StoreConfig
    HAS_DATA_STORE = True
except ImportError as e:
    HAS_DATA_STORE = False
    DataStore = None
    StoreConfig = None

logger = logging.getLogger(__name__)

# 版本号
VERSION = "3.0.0"

# 大数据集采样阈值 (超过此行数自动采样)
LARGE_DATA_THRESHOLD = 50000
SAMPLE_SIZE = 10000


def maybe_sample(df: pd.DataFrame) -> pd.DataFrame:
    """
    大数据集自动采样

    当数据量超过 LARGE_DATA_THRESHOLD 时，
    随机采样 SAMPLE_SIZE 行用于深度分析。

    Args:
        df: 原始 DataFrame

    Returns:
        采样后的 DataFrame (或原始 DataFrame)
    """
    if len(df) > LARGE_DATA_THRESHOLD:
        logger.info(f"数据量 {len(df)} 行超过阈值 {LARGE_DATA_THRESHOLD}，随机采样 {SAMPLE_SIZE} 行用于深度分析")
        return df.sample(n=min(SAMPLE_SIZE, len(df)), random_state=42)
    return df

# 深度分析方法映射
METHOD_MAP = {
    'normality': lambda a, df: a.add_normality_test(
        columns=df.select_dtypes(include='number').columns[:5].tolist()
    ),
    'ttest': lambda a, df: _auto_ttest(a, df),
    'anova': lambda a, df: _auto_anova(a, df),
    'chi_square': lambda a, df: _auto_chi_square(a, df),
    'linear_regression': lambda a, df: _auto_linear_regression(a, df),
    'logistic_regression': lambda a, df: _auto_logistic_regression(a, df),
    'kmeans': lambda a, df: a.add_kmeans_clustering(
        features=df.select_dtypes(include='number').columns[:5].tolist()
    ),
    'dbscan': lambda a, df: a.add_dbscan_clustering(
        features=df.select_dtypes(include='number').columns[:5].tolist()
    ),
    'time_series': lambda a, df: _auto_time_series(a, df),
    'moving_average': lambda a, df: _auto_time_series(a, df, method='ma'),
}


def _auto_ttest(analyzer, df):
    """自动选择 t 检验参数: 找第一个二值列做 group_col"""
    binary_cols = [c for c in df.columns if set(df[c].dropna().unique()) <= {0, 1}]
    numeric_cols = df.select_dtypes(include='number').columns.tolist()
    if binary_cols and numeric_cols:
        analyzer.add_t_test(value_col=numeric_cols[0], group_col=binary_cols[0])


def _auto_anova(analyzer, df):
    """自动选择 ANOVA 参数: 找低基数(<=30)分类列做 group_col"""
    cat_cols = df.select_dtypes(include='object').columns.tolist()
    numeric_cols = df.select_dtypes(include='number').columns.tolist()
    # 优先选唯一值最少的分类列，避免分组过多导致 Tukey 事后检验爆炸
    low_card = sorted(cat_cols, key=lambda c: df[c].nunique())
    group_col = next((c for c in low_card if df[c].nunique() <= 30), None)
    if group_col and numeric_cols:
        analyzer.add_anova(value_col=numeric_cols[0], group_col=group_col)


def _auto_chi_square(analyzer, df):
    """自动选择卡方检验参数: 选低基数(<=50)分类列"""
    cat_cols = df.select_dtypes(include='object').columns.tolist()
    low_card = [c for c in cat_cols if df[c].nunique() <= 50]
    if len(low_card) >= 2:
        analyzer.add_chi_square(col1=low_card[0], col2=low_card[1])


def _auto_linear_regression(analyzer, df):
    """v3.0: 智能选择线性回归目标 — 排除整数/ID列，优先选方差最大的"""
    numeric_cols = df.select_dtypes(include='number').columns.tolist()

    # v3.0: 排除标识符/整数列（year, ID 等）
    import re
    id_patterns = re.compile(
        r'^(id$|.*_id$|.*_no$|.*_code$|.*_num$|'
        r'year\w*|.*[Yy]ear\w*)$', re.IGNORECASE,
    )
    candidate_targets = []
    for c in numeric_cols:
        # 排除名称匹配标识符的列
        if id_patterns.match(c):
            continue
        # 排除整数列（很可能是 ID/年份/编码）
        if pd.api.types.is_integer_dtype(df[c]):
            # 允许有足够多唯一值的整数列（如年龄）
            if df[c].nunique() > len(df) * 0.5:
                pass  # 可能是连续值
            else:
                continue
        # 排除常量列
        if df[c].nunique() <= 2:
            continue
        candidate_targets.append(c)

    if len(candidate_targets) >= 2:
        # v3.0: 按方差降序排列，选方差最大的作为目标
        variances = df[candidate_targets].var()
        target = variances.idxmax()
        features = [c for c in candidate_targets if c != target][:5]
        analyzer.add_linear_regression(target=target, features=features)
    elif len(numeric_cols) >= 2:
        # 回退：用原逻辑
        analyzer.add_linear_regression(target=numeric_cols[0], features=numeric_cols[1:5])


def _auto_logistic_regression(analyzer, df):
    """自动选择逻辑回归参数: 找二值列做 target"""
    binary_cols = [c for c in df.columns if set(df[c].dropna().unique()) <= {0, 1}]
    numeric_cols = df.select_dtypes(include='number').columns.tolist()
    if binary_cols and len(numeric_cols) >= 2:
        features = [c for c in numeric_cols if c != binary_cols[0]][:5]
        analyzer.add_logistic_regression(target=binary_cols[0], features=features)


def _auto_time_series(analyzer, df, method='decompose'):
    """自动选择时序分析参数: 找日期列"""
    import pandas as pd
    date_cols = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]
    numeric_cols = df.select_dtypes(include='number').columns.tolist()
    if date_cols and numeric_cols:
        if method == 'ma':
            analyzer.add_moving_average(date_col=date_cols[0], value_col=numeric_cols[0])
        else:
            analyzer.add_time_series_decomposition(date_col=date_cols[0], value_col=numeric_cols[0])


def auto_select_methods(df) -> List[str]:
    """
    自动选择适合的深度分析方法

    规则 (含大数据安全阈值):
    - 数值列 >= 1: 正态性检验
    - 数值列 >= 1 且 有二值列: t 检验
    - 数值列 >= 1 且 有低基数分类列(唯一值<=30): ANOVA
    - 有两个低基数分类列(唯一值均<=50): 卡方检验
    - 数值列 >= 2: 线性回归
    - 有二值列 且 数值列 >= 2: 逻辑回归
    - 数值列 >= 2: K-Means 聚类
    - 数值列 >= 2: DBSCAN 聚类
    - 存在日期列 且 数值列 >= 1: 时序分解 + 移动平均

    Returns:
        list[str]: 方法名列表
    """
    import pandas as pd
    
    methods = []
    
    numeric_cols = df.select_dtypes(include='number').columns.tolist()
    cat_cols = df.select_dtypes(include='object').columns.tolist()
    date_cols = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]
    binary_cols = [c for c in df.columns if set(df[c].dropna().unique()) <= {0, 1}]
    
    # 低基数分类列 (唯一值 <= 阈值，适合做分组)
    LOW_CARD_CAT = [c for c in cat_cols if df[c].nunique() <= 30]
    CHI_MAX_UNIQUE = 50

    # 正态性检验
    if len(numeric_cols) >= 1:
        methods.append('normality')
    
    # t 检验 (需要数值列 + 二值分类列)
    if len(numeric_cols) >= 1 and len(binary_cols) >= 1:
        methods.append('ttest')
    
    # ANOVA (需要数值列 + 低基数分类列，分组数过多会导致 Tukey 事后检验爆炸)
    if len(numeric_cols) >= 1 and LOW_CARD_CAT:
        methods.append('anova')
    
    # 卡方检验 (需要两个低基数分类列，否则交叉表维度爆炸)
    low_card_chi = [c for c in cat_cols if df[c].nunique() <= CHI_MAX_UNIQUE]
    if len(low_card_chi) >= 2:
        methods.append('chi_square')
    
    # 线性回归 (需要至少2个数值列)
    if len(numeric_cols) >= 2:
        methods.append('linear_regression')
    
    # 逻辑回归 (需要二值列)
    if len(binary_cols) >= 1 and len(numeric_cols) >= 2:
        methods.append('logistic_regression')
    
    # K-Means 聚类 (需要至少2个数值列)
    if len(numeric_cols) >= 2:
        methods.append('kmeans')
    
    # DBSCAN 聚类 (需要至少2个数值列)
    if len(numeric_cols) >= 2:
        methods.append('dbscan')
    
    # 时序分析 (需要日期列 + 数值列)
    if len(date_cols) >= 1 and len(numeric_cols) >= 1:
        methods.append('time_series')
        methods.append('moving_average')
    
    return methods


def create_parser() -> argparse.ArgumentParser:
    """创建命令行参数解析器"""
    parser = argparse.ArgumentParser(
        description="数据分析流水线 v2.0 - 读取、检测、清洗、分析、报告、存储",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 基础分析 (v1.0 兼容)
  python main.py data/sample_data.csv
  python main.py --demo

  # 深度分析 (v2.0)
  python main.py --demo --deep
  python main.py data.csv --deep --methods normality,ttest,anova

  # 指定输出格式和主题
  python main.py --demo --deep --format md,html --theme dark

  # MySQL 存储
  python main.py --demo --deep --store --db-url mysql://user:pass@localhost:3306/db

  # 其他选项
  python main.py --list-methods    # 列出所有深度分析方法
  python main.py --version         # 显示版本号
        """
    )

    # 位置参数
    parser.add_argument(
        'file',
        nargs='?',
        default=None,
        help='输入数据文件 (CSV/Excel)'
    )

    # 基本选项
    parser.add_argument(
        '-o', '--output',
        default=None,
        help='输出目录 (默认: outputs/)'
    )
    parser.add_argument(
        '--fill',
        default='median',
        choices=['mean', 'median', 'mode', 'constant', 'ffill', 'bfill', 'drop', 'smart'],
        help='缺失值填充策略 (默认: smart, 按缺失率分层处理)'
    )
    parser.add_argument(
        '--outlier',
        default='clip',
        choices=['clip', 'remove', 'keep', 'iqr', 'zscore'],
        help='异常值处理策略 (默认: clip; iqr=标记不修改; zscore=3σ截断)'
    )
    parser.add_argument(
        '--drop-high-missing',
        action='store_true',
        help='删除缺失率>50%%的列 (配合 --fill smart 使用)'
    )
    parser.add_argument(
        '--group-by',
        default=None,
        help='分组分析列名 (默认: 自动选择第一个分类列)'
    )
    parser.add_argument(
        '--no-clean',
        action='store_true',
        help='跳过数据清洗步骤'
    )
    parser.add_argument(
        '--no-quality',
        action='store_true',
        help='跳过质量检测步骤'
    )
    parser.add_argument(
        '--demo',
        action='store_true',
        help='使用内置示例数据运行'
    )

    # v2.0 新增选项
    parser.add_argument(
        '--deep',
        action='store_true',
        help='启用深度分析'
    )
    parser.add_argument(
        '--no-audit',
        action='store_true',
        help='跳过数据审查步骤，回退到自动方法选择'
    )
    parser.add_argument(
        '--methods',
        default='all',
        help='指定深度分析方法，逗号分隔 (默认: all)。可用方法见 --list-methods'
    )
    parser.add_argument(
        '--theme',
        default='default',
        choices=['default', 'dark', 'minimal'],
        help='HTML 报告主题 (默认: default)'
    )
    parser.add_argument(
        '--format',
        default='html',
        help='输出格式: md/html/pdf (默认: html, 可多选: md,html)'
    )
    parser.add_argument(
        '--store',
        action='store_true',
        help='启用 MySQL 存储'
    )
    parser.add_argument(
        '--db-url',
        default='mysql://root:password@localhost:3306/data_analysis',
        help='MySQL 连接 URL (默认: mysql://root:password@localhost:3306/data_analysis)'
    )
    parser.add_argument(
        '--no-report',
        action='store_true',
        help='跳过报告生成 (仅清洗+存储)'
    )

    # 信息选项
    parser.add_argument(
        '--list-methods',
        action='store_true',
        help='列出所有可用的深度分析方法并退出'
    )
    parser.add_argument(
        '--version',
        action='store_true',
        help='显示版本号'
    )

    return parser


def list_methods():
    """列出所有可用的深度分析方法"""
    print("""
可用深度分析方法:

  normality         正态性检验 (Shapiro-Wilk / K-S)
  ttest             独立样本 t 检验
  anova             单因素方差分析 (ANOVA)
  chi_square        卡方独立性检验
  linear_regression 线性回归 (OLS)
  logistic_regression 逻辑回归
  kmeans            K-Means 聚类分析
  dbscan            DBSCAN 密度聚类
  time_series       时序分解 (趋势/季节性/残差)
  moving_average    移动平均 (SMA/EMA)

  all               执行所有自动选择的方法

使用 --deep 启用深度分析，--methods 指定方法 (逗号分隔)。
""")


def parse_db_url(url: str) -> Dict[str, Any]:
    """解析 MySQL 连接 URL"""
    # 格式: mysql://user:password@host:port/database
    pattern = r'mysql://([^:]+):([^@]+)@([^:]+):(\d+)/(\w+)'
    match = re.match(pattern, url)
    if match:
        return {
            'user': match.group(1),
            'password': match.group(2),
            'host': match.group(3),
            'port': int(match.group(4)),
            'database': match.group(5)
        }
    else:
        raise ValueError(f"无效的 MySQL URL 格式: {url}")


def run_pipeline(args: argparse.Namespace) -> dict:
    """
    v2.0 完整流水线

    Steps:
    1. 读取数据 (CSV/Excel/demo)
    2. 质量检测 (可跳过)
    3. 数据清洗 (可跳过)
    4. 基础分析报告 (ReportGenerator) - 始终执行
    5. 深度分析 (DeepAnalyzer) - 仅当 --deep
    6. 统一报告 (AnalysisReport) - 仅当 --deep
    7. MySQL 存储 (DataStore) - 仅当 --store
    8. 输出结果摘要
    """
    import pandas as pd
    
    project_dir = os.path.dirname(os.path.abspath(__file__))
    results = {
        'success': True,
        'steps': {},
        'files': {},
    }
    start_time = time.time()

    # 打印标题
    print("=" * 60)
    print("  数据分析流水线 v2.0")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)
    print()

    # ========== 步骤 1: 读取数据 ==========
    step_num = 1
    total_steps = 7 if args.deep else 4
    if args.deep and not args.no_audit:
        total_steps += 1
    if args.store:
        total_steps += 1
    
    print(f"[{step_num}/{total_steps}] 读取数据...", end=' ')
    
    if args.demo:
        data_path = os.path.join(project_dir, 'data', 'sample_data.csv')
        # 确保示例数据存在
        if not os.path.exists(data_path):
            os.makedirs(os.path.dirname(data_path), exist_ok=True)
            sample = pd.DataFrame({
                "姓名": ["张三", "李四", "王五", "赵六", "钱七", None],
                "年龄": [25, 30, 35, 40, 25, 28],
                "城市": ["北京", "上海", "北京", "广州", "上海", "深圳"],
                "工资": [8000, 12000, 15000, None, 9000, 11000],
                "部门": ["技术", "市场", "技术", "销售", "市场", "财务"],
                "绩效": [85, 90, 78, 88, 82, 75],
                "晋升": [0, 1, 0, 1, 0, 0],
            })
            sample.to_csv(data_path, index=False, encoding='utf-8-sig')
    elif args.file:
        data_path = args.file
        if not os.path.exists(data_path):
            print(f"\n[ERROR] 文件不存在: {data_path}")
            sys.exit(1)
    else:
        print("\n[ERROR] 请指定输入文件或使用 --demo 模式")
        create_parser().print_help()
        sys.exit(1)

    try:
        df = read_data(data_path)
        results['steps']['read'] = {'status': 'ok', 'rows': len(df), 'cols': len(df.columns)}
        print(f"OK ({len(df)} 行 x {len(df.columns)} 列)")
    except Exception as e:
        print(f"\n[ERROR] 读取失败: {e}")
        results['success'] = False
        sys.exit(1)

    # 设置输出目录
    if args.output:
        output_dir = args.output
    else:
        output_dir = os.path.join(project_dir, 'outputs')
    os.makedirs(output_dir, exist_ok=True)
    reports_dir = os.path.join(output_dir, 'reports')
    charts_dir = os.path.join(output_dir, 'charts')
    os.makedirs(reports_dir, exist_ok=True)
    os.makedirs(charts_dir, exist_ok=True)

    # ========== 步骤 2: 质量检测 ==========
    step_num += 1
    quality_report_path = None
    
    if not args.no_quality:
        print(f"[{step_num}/{total_steps}] 质量检测...", end=' ')
        try:
            quality_report_path = os.path.join(reports_dir, 'quality_report.md')
            quality_report = generate_quality_report(df, quality_report_path)
            results['steps']['quality'] = {'status': 'ok', 'path': quality_report_path}
            results['files']['quality_report'] = quality_report_path
            print(f"OK (quality_report.md)")
        except Exception as e:
            print(f"\n[WARN] 质量检测失败: {e}")
            results['steps']['quality'] = {'status': 'failed', 'error': str(e)}
    else:
        print(f"[{step_num}/{total_steps}] 跳过质量检测 (--no-quality)")
        results['steps']['quality'] = {'status': 'skipped'}

    # ========== 步骤 3: 数据清洗 ==========
    step_num += 1
    cleaning_log_path = None
    rows_before = len(df)
    
    if not args.no_clean:
        print(f"[{step_num}/{total_steps}] 数据清洗...", end=' ')
        try:
            cleaner = DataCleaner(df)

            # v3.0: smart 模式按缺失率分层处理，其他模式保持原行为
            if args.fill == 'smart':
                cleaner.smart_fill_missing(
                    high_action='drop' if args.drop_high_missing else 'fill'
                )
            else:
                cleaner.fill_missing(strategy=args.fill)

            cleaner.remove_duplicates()
            cleaner.fix_dtypes(auto=True)
            cleaner.handle_outliers(strategy=args.outlier)

            # v3.0: 传递清洗警告和常量列信息给下游
            cleaning_warnings = cleaner.get_cleaning_warnings()
            constant_columns = cleaner.get_constant_columns()
            high_missing_filled = cleaner.high_missing_filled if hasattr(cleaner, 'high_missing_filled') else []

            cleaning_log_path = os.path.join(reports_dir, 'cleaning_log.md')
            cleaner.save_log(cleaning_log_path)

            df = cleaner.get_result()
            summary = cleaner.get_changes_summary()
            rows_after = summary['rows_after']
            nulls_removed = summary['nulls_removed']
            
            results['steps']['cleaning'] = {
                'status': 'ok',
                'path': cleaning_log_path,
                'rows_before': summary['rows_before'],
                'rows_after': rows_after,
                'nulls_removed': nulls_removed,
                'warnings': cleaning_warnings,
                'constant_columns': constant_columns,
                'high_missing_filled': high_missing_filled,
            }
            results['files']['cleaning_log'] = cleaning_log_path
            print(f"OK ({summary['rows_before']}->{rows_after}行, 缺失值 -{nulls_removed})")
            # v3.0: 打印清洗警告
            if cleaning_warnings:
                for w in cleaning_warnings[:3]:  # 最多显示3条
                    print(f"  {w}")
                if len(cleaning_warnings) > 3:
                    print(f"  ... 共 {len(cleaning_warnings)} 条警告")
        except Exception as e:
            print(f"\n[WARN] 数据清洗失败: {e}")
            results['steps']['cleaning'] = {'status': 'failed', 'error': str(e)}
            rows_after = len(df)
    else:
        print(f"[{step_num}/{total_steps}] 跳过数据清洗 (--no-clean)")
        results['steps']['cleaning'] = {'status': 'skipped'}
        rows_after = len(df)

    # ========== 步骤 4: 基础分析报告 ==========
    step_num += 1
    basic_report_path = None
    
    if not args.no_report:
        print(f"[{step_num}/{total_steps}] 基础分析...", end=' ')
        try:
            basic_report_path = os.path.join(reports_dir, 'basic_report.md')
            gen = ReportGenerator(df, f"数据分析报告 - {os.path.basename(data_path)}")
            gen.add_descriptive_stats()
            gen.add_categorical_distribution()
            gen.add_correlation_analysis()
            gen.add_group_analysis(group_by=args.group_by)
            gen.save(basic_report_path)
            
            sampled_info = " (已采样)" if gen._sampled else ""
            results['steps']['basic_analysis'] = {
                'status': 'ok',
                'path': basic_report_path,
                'sections': len(gen.sections),
                'sampled': gen._sampled
            }
            results['files']['basic_report'] = basic_report_path
            print(f"OK ({len(gen.sections)} 个分析段落{sampled_info})")
        except Exception as e:
            print(f"\n[WARN] 基础分析失败: {e}")
            traceback.print_exc()
            results['steps']['basic_analysis'] = {'status': 'failed', 'error': str(e)}
    else:
        print(f"[{step_num}/{total_steps}] 跳过报告生成 (--no-report)")
        results['steps']['basic_analysis'] = {'status': 'skipped'}

    # ========== 步骤 5: 数据审查 (v2.1) ==========
    audit_result = None
    if args.deep and not args.no_audit:
        step_num += 1
        print(f"[{step_num}/{total_steps}] 数据审查...", end=' ')

        if not HAS_DATA_AUDITOR:
            print("\n[WARN] DataAuditor 模块不可用，回退到自动方法选择")
            results['steps']['audit'] = {'status': 'skipped', 'reason': 'module_not_available'}
        else:
            try:
                auditor = DataAuditor(
                    df,
                    output_dir=reports_dir,
                    title=f"数据审查报告 - {os.path.basename(data_path)}"
                )
                audit_result = auditor.audit()

                audit_report_path = auditor.save_report(
                    os.path.join(reports_dir, 'audit_report.md')
                )

                recommended = [m['method'] for m in audit_result['recommended_methods']]
                skipped_list = [m['method'] for m in audit_result['skipped_methods']]

                results['steps']['audit'] = {
                    'status': 'ok',
                    'path': audit_report_path,
                    'recommended': recommended,
                    'skipped': skipped_list,
                    'warnings': audit_result['warnings'],
                }
                results['files']['audit_report'] = audit_report_path

                print(f"OK (推荐 {len(recommended)}, 跳过 {len(skipped_list)})")
                if audit_result['warnings']:
                    for w in audit_result['warnings'][:3]:
                        print(f"      {w}")
            except Exception as e:
                print(f"\n[WARN] 数据审查失败: {e}")
                traceback.print_exc()
                results['steps']['audit'] = {'status': 'failed', 'error': str(e)}
    elif args.deep and args.no_audit:
        step_num += 1
        print(f"[{step_num}/{total_steps}] 跳过数据审查 (--no-audit)")
        results['steps']['audit'] = {'status': 'skipped'}

    # ========== 步骤 6: 深度分析 (v2.0) ==========
    deep_analyzer = None
    if args.deep:
        step_num += 1
        print(f"[{step_num}/{total_steps}] 深度分析...", end=' ')
        
        if not HAS_DEEP_ANALYZER:
            print("\n[WARN] DeepAnalyzer 模块不可用，跳过深度分析")
            results['steps']['deep_analysis'] = {'status': 'skipped', 'reason': 'module_not_available'}
        else:
            try:
                # 确定要执行的方法
                if args.methods == 'all':
                    if audit_result:
                        methods_to_run = [m['method'] for m in audit_result['recommended_methods']]
                    else:
                        methods_to_run = auto_select_methods(df)
                else:
                    methods_to_run = [m.strip() for m in args.methods.split(',')]
                
                # 过滤无效方法
                valid_methods = [m for m in methods_to_run if m in METHOD_MAP]
                
                if not valid_methods:
                    print(f"\n[WARN] 没有有效的深度分析方法")
                    results['steps']['deep_analysis'] = {'status': 'failed', 'error': 'no_valid_methods'}
                else:
                    # 大数据集自动采样
                    df_analysis = maybe_sample(df)
                    sampled = len(df_analysis) != len(df)

                    # 创建分析器
                    deep_analyzer = DeepAnalyzer(
                        df_analysis,
                        output_dir=charts_dir,
                        title=f"深度分析报告 - {os.path.basename(data_path)}"
                    )

                    # 执行各方法
                    method_results = []
                    for method in valid_methods:
                        try:
                            METHOD_MAP[method](deep_analyzer, df_analysis)
                            method_results.append({'method': method, 'status': 'ok'})
                        except Exception as e:
                            print(f"\n[ERROR] 方法 {method} 失败: {e}", file=sys.stderr)
                            traceback.print_exc()
                            method_results.append({'method': method, 'status': 'failed', 'error': str(e)})
                    
                    success_count = sum(1 for m in method_results if m['status'] == 'ok')
                    chart_count = len(deep_analyzer.chart_files) if hasattr(deep_analyzer, 'chart_files') else 0

                    # v3.0: 检测回归低解释力和共线性
                    analysis_flags = {}
                    if hasattr(deep_analyzer, 'sections') and deep_analyzer.sections:
                        all_text = '\n'.join(deep_analyzer.sections)
                        if 'R²' in all_text or 'R2' in all_text:
                            import re as _re
                            # 找 R² 值
                            r2_matches = _re.findall(r'R[²2]\s*[=:]\s*([\d.]+)', all_text)
                            for r2_str in r2_matches:
                                try:
                                    if float(r2_str) < 0.1:
                                        analysis_flags['low_r2'] = True
                                        break
                                except ValueError:
                                    pass
                        if 'VIF > 10' in all_text or 'VIF >10' in all_text:
                            analysis_flags['high_vif'] = True
                    sample_info = f" (采样 {len(df_analysis)} 行)" if sampled else ""
                    
                    results['steps']['deep_analysis'] = {
                        'status': 'ok',
                        'methods': method_results,
                        'success_count': success_count,
                        'total_count': len(valid_methods),
                        'chart_count': chart_count,
                        'sampled': sampled,
                        'sample_size': len(df_analysis),
                    }
                    if analysis_flags:
                        results['steps']['deep_analysis']['flags'] = analysis_flags
                    print(f"OK ({success_count}/{len(valid_methods)} 方法完成, {chart_count} 张图表{sample_info})")
            except Exception as e:
                print(f"\n[WARN] 深度分析失败: {e}")
                results['steps']['deep_analysis'] = {'status': 'failed', 'error': str(e)}

    # ========== 步骤 7: 统一报告 (v2.0) ==========
    if args.deep and not args.no_report:
        step_num += 1
        print(f"[{step_num}/{total_steps}] 统一报告...", end=' ')
        
        if not HAS_ANALYSIS_REPORT:
            print("\n[WARN] AnalysisReport 模块不可用，跳过统一报告")
            results['steps']['unified_report'] = {'status': 'skipped', 'reason': 'module_not_available'}
        elif deep_analyzer is None:
            print("\n[WARN] 深度分析未执行，跳过统一报告")
            results['steps']['unified_report'] = {'status': 'skipped', 'reason': 'deep_analysis_not_run'}
        else:
            try:
                # v3.0: 收集分析上下文信息
                da_step = results['steps'].get('deep_analysis', {})
                analysis_info = {
                    'methods': da_step.get('methods', []),
                    'total_count': da_step.get('total_count', 0),
                }
                # v3.0: DBSCAN 有效性 + 分析标记
                if deep_analyzer is not None and hasattr(deep_analyzer, '_dbscan_effective'):
                    analysis_info['dbscan_effective'] = getattr(deep_analyzer, '_dbscan_effective', True)
                da_flags = da_step.get('flags', {})
                if da_flags.get('low_r2'):
                    analysis_info['low_r2'] = True
                if da_flags.get('high_vif'):
                    analysis_info['high_vif'] = True

                # v3.0: 收集清洗上下文信息
                cleaning_info = results['steps'].get('cleaning', {})
                cleaning_ctx = {
                    'constant_columns': cleaning_info.get('constant_columns', []),
                    'high_missing_filled': cleaning_info.get('high_missing_filled', []),
                    'warnings': cleaning_info.get('warnings', []),
                }

                # v3.0: 获取原始质量评分
                quality_score = results['steps'].get('quality', {}).get('score', None)

                # 创建统一报告 (使用采样后的数据计算健康度)
                report = AnalysisReport(
                    df_analysis if sampled else df,
                    title=f"数据分析综合报告 - {os.path.basename(data_path)}",
                    output_dir=reports_dir,
                    theme=args.theme,
                    quality_score=quality_score,
                    cleaning_info=cleaning_ctx,
                    analysis_info=analysis_info,
                )
                
                # 注入基础分析结果
                if 'gen' in locals():
                    report.add_basic_report(gen)
                
                # 注入深度分析结果
                report.add_deep_analysis(deep_analyzer)
                
                # 注入质量报告和清洗日志
                if quality_report_path and os.path.exists(quality_report_path):
                    with open(quality_report_path, 'r', encoding='utf-8') as f:
                        report.add_quality_report(f.read())
                if cleaning_log_path and os.path.exists(cleaning_log_path):
                    with open(cleaning_log_path, 'r', encoding='utf-8') as f:
                        report.add_cleaning_summary(f.read())
                
                # 生成报告文件
                formats = [f.strip().lower() for f in args.format.split(',')]
                generated_files = []
                
                if 'md' in formats:
                    md_path = os.path.join(reports_dir, 'analysis_report.md')
                    report.save_markdown(md_path)
                    generated_files.append(md_path)
                
                if 'html' in formats:
                    html_path = os.path.join(reports_dir, 'analysis_report.html')
                    report.save_html(html_path)
                    generated_files.append(html_path)
                
                if 'pdf' in formats:
                    pdf_path = os.path.join(reports_dir, 'analysis_report.pdf')
                    result_path = report.save_pdf(pdf_path)
                    if result_path:
                        generated_files.append(result_path)
                
                # 获取健康度评分和建议
                health = report._health_score()
                suggestions = report._generate_business_suggestions()
                
                results['steps']['unified_report'] = {
                    'status': 'ok',
                    'files': generated_files,
                    'formats': formats,
                    'health_score': health['score'],
                    'health_grade': health['grade'],
                    'suggestions_count': len(suggestions)
                }
                
                for f in generated_files:
                    if f.endswith('.md'):
                        results['files']['analysis_report_md'] = f
                    elif f.endswith('.html'):
                        results['files']['analysis_report_html'] = f
                    elif f.endswith('.pdf'):
                        results['files']['analysis_report_pdf'] = f

                # v3.0: 生成通俗报告
                if HAS_PLAIN_REPORT and deep_analyzer is not None:
                    try:
                        plain_gen = PlainReportGenerator(
                            df_analysis if sampled else df,
                            title=f"{os.path.basename(data_path)} - 通俗解读版"
                        )
                        plain_gen.set_deep_analysis(deep_analyzer)
                        plain_gen.set_health_score(health)
                        plain_gen.set_quality_score(quality_score)
                        plain_gen.set_cleaning_info(cleaning_ctx)
                        plain_path = plain_gen.save(reports_dir, "plain_report.md")
                        results['files']['plain_report'] = plain_path
                        print(f"  + 通俗报告: {os.path.basename(plain_path)}")
                    except Exception as e:
                        logger.warning(f"通俗报告生成失败: {e}")
                
                print(f"OK ({','.join(formats).upper()}, {len(suggestions)} 条建议, 健康度 {health['score']}/{health['grade']})")
            except Exception as e:
                print(f"\n[WARN] 统一报告失败: {e}")
                results['steps']['unified_report'] = {'status': 'failed', 'error': str(e)}

    # ========== 步骤 8: MySQL 存储 (v2.0) ==========
    if args.store:
        step_num += 1
        print(f"[{step_num}/{total_steps}] MySQL 存储...", end=' ')
        
        if not HAS_DATA_STORE:
            print("\n[WARN] DataStore 模块不可用，跳过存储")
            print("      请安装 mysql-connector-python: pip install mysql-connector-python")
            results['steps']['storage'] = {'status': 'skipped', 'reason': 'module_not_available'}
        else:
            try:
                # 解析数据库连接 URL
                db_config = parse_db_url(args.db_url)
                config = StoreConfig(**db_config)
                store = DataStore(config)
                
                # 测试连接
                if not store.test_connection():
                    raise ConnectionError("无法连接到 MySQL 数据库")
                
                # 保存数据
                base_name = os.path.splitext(os.path.basename(data_path))[0]
                store_result = store.save(
                    df,
                    name=base_name,
                    source=data_path,
                    status='analyzed' if args.deep else 'cleaned',
                    tags=['pipeline'] + (['deep_analysis'] if args.deep else []),
                    note=f"Generated by data analysis pipeline v{VERSION}"
                )
                
                results['steps']['storage'] = {
                    'status': 'ok',
                    'table_name': store_result['table_name'],
                    'row_count': store_result['row_count'],
                    'col_count': store_result['col_count'],
                    'meta_id': store_result['meta_id']
                }
                
                store.close()
                print(f"OK (表: {store_result['table_name']}, ID: {store_result['meta_id']})")
            except ImportError as e:
                print(f"\n[WARN] MySQL 存储失败: {e}")
                print("      请安装 mysql-connector-python: pip install mysql-connector-python")
                results['steps']['storage'] = {'status': 'failed', 'error': str(e)}
            except Exception as e:
                print(f"\n[WARN] MySQL 存储失败: {e}")
                results['steps']['storage'] = {'status': 'failed', 'error': str(e)}

    # ========== 完成摘要 ==========
    elapsed = time.time() - start_time
    results['elapsed'] = round(elapsed, 2)

    print()
    print("=" * 60)
    print("  完成!")
    print(f"  耗时: {elapsed:.2f}s")
    print("=" * 60)
    print()

    # 打印数据健康度 (如果可用)
    if 'unified_report' in results['steps'] and results['steps']['unified_report'].get('status') == 'ok':
        health_score = results['steps']['unified_report']['health_score']
        health_grade = results['steps']['unified_report']['health_grade']
        print(f"[数据健康度] {health_score}/100 (等级 {health_grade})")
        print()

    # 打印智能建议 (如果可用)
    if 'unified_report' in results['steps'] and results['steps']['unified_report'].get('suggestions_count', 0) > 0:
        suggestions_count = results['steps']['unified_report']['suggestions_count']
        print(f"[智能建议] {suggestions_count} 条")
        print()

    # 打印输出文件
    print("[输出文件]")
    if 'quality_report' in results['files']:
        print(f"  - 质量报告: {results['files']['quality_report']}")
    if 'audit_report' in results['files']:
        print(f"  - 审查报告: {results['files']['audit_report']}")
    if 'cleaning_log' in results['files']:
        print(f"  - 清洗日志: {results['files']['cleaning_log']}")
    if 'basic_report' in results['files']:
        print(f"  - 基础报告: {results['files']['basic_report']}")
    if 'analysis_report_md' in results['files']:
        print(f"  - 统一报告 (MD): {results['files']['analysis_report_md']}")
    if 'analysis_report_html' in results['files']:
        print(f"  - 统一报告 (HTML): {results['files']['analysis_report_html']}")
    if 'analysis_report_pdf' in results['files']:
        print(f"  - 统一报告 (PDF): {results['files']['analysis_report_pdf']}")
    
    # 打印图表目录
    if args.deep and deep_analyzer and hasattr(deep_analyzer, 'chart_files'):
        print(f"  - 图表目录: {charts_dir} ({len(deep_analyzer.chart_files)} 张图表)")
    
    # 打印存储信息
    if 'storage' in results['steps'] and results['steps']['storage'].get('status') == 'ok':
        print(f"  - MySQL 表: {results['steps']['storage']['table_name']}")

    print()
    return results


if __name__ == "__main__":
    parser = create_parser()
    args = parser.parse_args()

    # 设置日志
    logging.basicConfig(
        level=logging.INFO,
        format='[%(levelname)s] %(message)s'
    )
    
    # 处理 --version
    if args.version:
        print(f"数据分析流水线 v{VERSION}")
        sys.exit(0)
    
    # 处理 --list-methods
    if args.list_methods:
        list_methods()
        sys.exit(0)

    # 运行流水线
    run_pipeline(args)
