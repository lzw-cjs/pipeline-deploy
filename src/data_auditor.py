"""
数据审查模块 v2.1 - data_auditor.py
在深度分析之前对数据进行多维度画像和方法适用性评估
"""

import pandas as pd
import numpy as np
import os
import sys
import io
import logging
import re
from datetime import datetime
from typing import Optional, List, Dict, Any, Tuple
from scipy import stats
from scipy.stats import shapiro, kstest, skew as scipy_skew
from statsmodels.stats.outliers_influence import variance_inflation_factor
import warnings

# Windows 编码修复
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

# 抑制警告
warnings.filterwarnings('ignore')

logger = logging.getLogger(__name__)

# 10 个全部方法列表
ALL_METHODS = [
    'normality', 'ttest', 'anova', 'chi_square',
    'linear_regression', 'logistic_regression',
    'kmeans', 'dbscan', 'time_series', 'moving_average'
]


class DataAuditor:
    """
    数据审查器 — 在深度分析之前对数据进行多维度画像和方法推荐

    支持审查维度:
    - 数据类型画像 (语义类型识别)
    - 日期识别增强 (object 列日期检测)
    - 样本量评估 (各方法最低要求检查)
    - 共线性检测 (Pearson + VIF)
    - 正态性预检 (Shapiro / K-S)
    - 分类分布 (类别数、均衡性)
    - 缺失值残留 (清洗后残留统计)
    - 时间维度检测 (有序性、间隔规律、粒度)
    - 综合推荐 (10 个方法的决策树)
    """

    # ========== 类常量 ==========
    # 日期识别
    DATE_SAMPLE_ROWS = 100
    DATE_PARSE_THRESHOLD = 0.90
    DATE_MIN_UNIQUE = 2

    # 样本量
    SAMPLE_MIN_SHAPIRO = 3
    SAMPLE_MAX_SHAPIRO = 5000
    SAMPLE_MIN_TTEST_GROUP = 2
    SAMPLE_MIN_ANOVA_GROUP = 2
    SAMPLE_MIN_CHI2 = 20
    SAMPLE_MIN_LOGISTIC_CLASS = 10
    SAMPLE_MIN_CLUSTER = 50
    SAMPLE_MIN_TS_MONTHLY = 24
    SAMPLE_MIN_TS_YEARLY = 8
    SAMPLE_MIN_MA = 8

    # 共线性
    COLLINEARITY_THRESHOLD = 0.8
    VIF_THRESHOLD = 10.0
    HIGH_COLLINEARITY_THRESHOLD = 0.95

    # 正态性
    NORMALITY_ALPHA = 0.05
    SKEWNESS_THRESHOLD = 2.0

    # 分类分布
    IMBALANCE_THRESHOLD = 0.80
    MAX_ANOVA_GROUPS = 30
    MAX_CHI2_UNIQUE = 50

    # 时序
    INVERSION_RATE_THRESHOLD = 0.05
    MODE_RATIO_THRESHOLD = 0.60

    def __init__(
        self,
        df: pd.DataFrame,
        output_dir: str,
        title: str = "数据审查报告",
        language: str = 'zh',
    ):
        """
        Args:
            df: 清洗后的 DataFrame（不会被修改）
            output_dir: 报告输出目录
            title: 报告标题
            language: 报告语言 ('zh' / 'en')
        """
        self.df = df.copy()
        self.output_dir = output_dir
        self.title = title
        self.language = language

        # 审查结果存储
        self.column_profiles: List[Dict] = []
        self.date_detection_result: Dict = {}
        self.sample_assessment: Dict = {}
        self.collinearity_result: Dict = {}
        self.normality_result: Dict = {}
        self.categorical_dist_result: Dict = {}
        self.missing_result: Dict = {}
        self.time_dimension_result: Dict = {}
        self.recommendations: Dict = {}

        # 语义类型映射
        self.semantic_types: Dict[str, str] = {}

        logger.info(f"初始化 DataAuditor: {len(self.df)} 行 x {len(self.df.columns)} 列")

    # ========== 核心公开方法 ==========

    def audit(self) -> dict:
        """
        执行完整审查，返回推荐结果。

        Returns:
            dict: 完整审查结果结构
        """
        logger.info("开始数据审查...")

        if self.df.empty or len(self.df.columns) == 0:
            logger.warning("数据为空，返回全部跳过")
            return self._empty_result()

        # 依次执行各维度审查
        self.column_profiles = self._build_column_profile()
        self.date_detection_result = self._detect_date_columns()
        self.sample_assessment = self._assess_sample_size()
        self.collinearity_result = self._check_collinearity()
        self.normality_result = self._check_normality()
        self.categorical_dist_result = self._check_categorical_dist()
        self.missing_result = self._check_missing_residual()
        self.time_dimension_result = self._detect_time_dimension()
        self.recommendations = self._generate_recommendations()

        result = {
            'recommended_methods': self.recommendations.get('recommended', []),
            'skipped_methods': self.recommendations.get('skipped', []),
            'reasons': self.recommendations.get('reasons', {}),
            'warnings': self.recommendations.get('warnings', []),
            'date_columns_detected': [d['column'] for d in self.date_detection_result.get('detected', [])],
            'profile': {
                'column_cards': self.column_profiles,
                'date_detection': self.date_detection_result,
                'sample_assessment': self.sample_assessment,
                'collinearity': self.collinearity_result,
                'normality_check': self.normality_result,
                'categorical_dist': self.categorical_dist_result,
                'missing_residual': self.missing_result,
                'time_dimension': self.time_dimension_result,
            }
        }

        logger.info(f"审查完成: 推荐 {len(result['recommended_methods'])} 个方法, "
                     f"跳过 {len(result['skipped_methods'])} 个方法")
        return result

    def save_report(self, path: str = None) -> str:
        """
        保存审查报告为 Markdown 文件。

        Args:
            path: 输出路径（为 None 时使用 output_dir/audit_report.md）

        Returns:
            str: 保存后的文件绝对路径
        """
        if path is None:
            path = os.path.join(self.output_dir, 'audit_report.md')

        os.makedirs(os.path.dirname(path) if os.path.dirname(path) else '.', exist_ok=True)
        content = self._render_report()

        with open(path, 'w', encoding='utf-8') as f:
            f.write(content)

        logger.info(f"审查报告已保存: {path}")
        return os.path.abspath(path)

    # ========== 内部方法 ==========

    def _empty_result(self) -> dict:
        """空数据时返回全部跳过"""
        return {
            'recommended_methods': [],
            'skipped_methods': [{'method': m, 'reason': '数据为空'} for m in ALL_METHODS],
            'reasons': {m: '数据为空' for m in ALL_METHODS},
            'warnings': ['数据为空，无法执行任何分析'],
            'date_columns_detected': [],
            'profile': {}
        }

    def _build_column_profile(self) -> List[Dict]:
        """构建全部列画像"""
        profiles = []
        for col in self.df.columns:
            profile = self._build_single_column_profile(col)
            profiles.append(profile)
            self.semantic_types[col] = profile['semantic_type']
        logger.debug(f"列画像完成: {len(profiles)} 列")
        return profiles

    def _build_single_column_profile(self, col: str) -> Dict:
        """构建单列画像"""
        series = self.df[col]
        dtype = str(series.dtype)
        n_total = len(series)
        n_non_null = series.notna().sum()
        n_unique = series.nunique(dropna=True)
        missing_rate = (n_total - n_non_null) / n_total if n_total > 0 else 0
        unique_ratio = n_unique / n_non_null if n_non_null > 0 else 0

        semantic_type = self._classify_semantic_type(col, series, n_unique, n_total)

        profile = {
            'name': col,
            'dtype': dtype,
            'semantic_type': semantic_type,
            'cardinality': n_unique,
            'unique_ratio': round(unique_ratio, 4),
            'missing_rate': round(missing_rate, 4),
            'non_null_count': n_non_null,
            'sample_values': self._get_sample_values(series, semantic_type),
        }

        if semantic_type in ['numeric', 'binary']:
            numeric_data = pd.to_numeric(series, errors='coerce').dropna()
            if len(numeric_data) > 0:
                profile['stats'] = {
                    'mean': round(float(numeric_data.mean()), 2),
                    'std': round(float(numeric_data.std()), 2),
                    'min': round(float(numeric_data.min()), 2),
                    'max': round(float(numeric_data.max()), 2),
                    'median': round(float(numeric_data.median()), 2),
                }

        return profile

    def _classify_semantic_type(self, col: str, series: pd.Series,
                                n_unique: int, n_total: int) -> str:
        """语义类型分类（按优先级）"""
        # 优先级 1: identifier
        # 仅当列名匹配 ID 模式，或者 (唯一值==行数 且 dtype 为 object/int 且 非浮点)
        id_patterns = [r'id', r'ID', r'uuid', r'UUID', r'序号', r'编号']
        is_id_name = any(re.search(p, col) for p in id_patterns)
        is_all_unique = n_unique == n_total and n_total > 0
        # 浮点型列即使全唯一也不当 identifier（可能是连续数值）
        is_float_like = pd.api.types.is_float_dtype(series)
        if is_id_name or (is_all_unique and not is_float_like):
            return 'identifier'

        # 优先级 2: binary
        if pd.api.types.is_numeric_dtype(series):
            unique_vals = set(series.dropna().unique())
            if unique_vals.issubset({0, 1}):
                return 'binary'

        # 优先级 3: datetime
        if pd.api.types.is_datetime64_any_dtype(series):
            return 'datetime'

        # 优先级 4: numeric
        if pd.api.types.is_numeric_dtype(series):
            return 'numeric'

        # 优先级 5: categorical
        if pd.api.types.is_object_dtype(series):
            return 'categorical'

        return 'unknown'

    def _get_sample_values(self, series: pd.Series, semantic_type: str, n: int = 5) -> List:
        """获取样本值"""
        if semantic_type == 'datetime':
            return [str(v) for v in series.dropna().head(n)]
        return [self._format_sample(v) for v in series.dropna().unique()[:n]]

    def _format_sample(self, val) -> Any:
        """格式化样本值"""
        if pd.isna(val):
            return None
        if isinstance(val, float):
            return round(val, 4)
        return val

    def _detect_date_columns(self) -> Dict:
        """日期识别增强：对 object 列尝试 pd.to_datetime"""
        detected = []
        warnings_list = []

        object_cols = [c for c in self.df.columns
                       if pd.api.types.is_object_dtype(self.df[c])
                       and not pd.api.types.is_datetime64_any_dtype(self.df[c])]

        for col in object_cols:
            series = self.df[col]
            sample_size = min(self.DATE_SAMPLE_ROWS, len(series))
            sample = series.head(sample_size)

            try:
                parsed = pd.to_datetime(sample, errors='coerce')
                success_count = parsed.notna().sum()
                success_rate = success_count / sample_size if sample_size > 0 else 0

                if success_rate >= self.DATE_PARSE_THRESHOLD:
                    unique_parsed = parsed.dropna().nunique()
                    if unique_parsed >= self.DATE_MIN_UNIQUE:
                        detected.append({
                            'column': col,
                            'dtype': 'object',
                            'suggested_dtype': 'datetime64[ns]',
                            'parse_success_rate': round(success_rate, 4),
                            'sample_original': sample.head(5).tolist(),
                            'sample_parsed': [str(v) for v in parsed.head(5)],
                            'unique_count': unique_parsed,
                            'date_range': (
                                str(parsed.min()),
                                str(parsed.max())
                            ) if unique_parsed > 0 else (None, None)
                        })
                        self.semantic_types[col] = 'datetime'
            except Exception as e:
                logger.debug(f"日期解析失败 [{col}]: {e}")

        return {'detected': detected, 'warnings': warnings_list}

    def _assess_sample_size(self) -> Dict:
        """样本量评估"""
        n = len(self.df)
        assessments = {}

        numeric_cols = [c for c, t in self.semantic_types.items() if t == 'numeric']
        binary_cols = [c for c, t in self.semantic_types.items() if t == 'binary']
        cat_cols = [c for c, t in self.semantic_types.items() if t == 'categorical']
        date_cols = [c for c, t in self.semantic_types.items() if t == 'datetime']

        # normality
        assessments['normality'] = {
            'met': n >= self.SAMPLE_MIN_SHAPIRO,
            'detail': f'N={n}, 需要≥{self.SAMPLE_MIN_SHAPIRO}'
        }

        # ttest
        if binary_cols:
            groups = self.df[binary_cols[0]].value_counts()
            if len(groups) >= 2:
                n0, n1 = groups.iloc[0], groups.iloc[1]
                assessments['ttest'] = {
                    'met': n0 >= self.SAMPLE_MIN_TTEST_GROUP and n1 >= self.SAMPLE_MIN_TTEST_GROUP,
                    'detail': f'组{groups.index[0]}: {n0}行, 组{groups.index[1]}: {n1}行'
                }
            else:
                assessments['ttest'] = {'met': False, 'detail': '二值列只有1个唯一值'}
        else:
            assessments['ttest'] = {'met': False, 'detail': '无二值列'}

        # anova
        if cat_cols and numeric_cols:
            cat_col = min(cat_cols, key=lambda c: self.df[c].nunique())
            groups = self.df[cat_col].value_counts()
            min_group = groups.min() if len(groups) > 0 else 0
            assessments['anova'] = {
                'met': len(groups) >= 2 and min_group >= self.SAMPLE_MIN_ANOVA_GROUP,
                'detail': f'{len(groups)}组, 最小组: {min_group}行'
            }
        else:
            assessments['anova'] = {'met': False, 'detail': '无分类列或无数值列'}

        # chi_square
        low_card_cats = [c for c in cat_cols if self.df[c].nunique() <= self.MAX_CHI2_UNIQUE]
        assessments['chi_square'] = {
            'met': len(low_card_cats) >= 2 and n >= self.SAMPLE_MIN_CHI2,
            'detail': f'低基数分类列: {len(low_card_cats)}, N={n}'
        }

        # linear_regression
        feature_count = len(numeric_cols)
        assessments['linear_regression'] = {
            'met': len(numeric_cols) >= 2 and n >= feature_count + 2,
            'detail': f'数值列={len(numeric_cols)}, N={n}'
        }

        # logistic_regression
        if binary_cols:
            groups = self.df[binary_cols[0]].value_counts()
            min_class = groups.min() if len(groups) >= 2 else 0
            assessments['logistic_regression'] = {
                'met': len(numeric_cols) >= 2 and min_class >= self.SAMPLE_MIN_LOGISTIC_CLASS,
                'detail': f'数值列={len(numeric_cols)}, 最少类: {min_class}行'
            }
        else:
            assessments['logistic_regression'] = {'met': False, 'detail': '无二值列'}

        # kmeans / dbscan
        for m in ['kmeans', 'dbscan']:
            assessments[m] = {
                'met': len(numeric_cols) >= 2 and n >= self.SAMPLE_MIN_CLUSTER,
                'detail': f'数值列={len(numeric_cols)}, N={n}'
            }

        # time_series / moving_average
        if date_cols:
            assessments['time_series'] = {'met': True, 'detail': f'日期列={len(date_cols)}, N={n}'}
            assessments['moving_average'] = {'met': n >= self.SAMPLE_MIN_MA, 'detail': f'N={n}'}
        else:
            assessments['time_series'] = {'met': False, 'detail': '无日期列'}
            assessments['moving_average'] = {'met': False, 'detail': '无日期列'}

        return {'total_rows': n, 'assessments': assessments}

    def _check_collinearity(self) -> Dict:
        """共线性检测：Pearson 相关系数 + VIF"""
        numeric_cols = [c for c, t in self.semantic_types.items() if t == 'numeric']

        if len(numeric_cols) < 2:
            return {'matrix': [], 'columns': numeric_cols,
                    'high_corr_pairs': [], 'vif': {},
                    'warnings': ['数值列不足2个，跳过共线性检测']}

        data = self.df[numeric_cols].copy()
        data = data.replace([np.inf, -np.inf], np.nan).dropna()

        if len(data) < 3:
            return {'matrix': [], 'columns': numeric_cols,
                    'high_corr_pairs': [], 'vif': {},
                    'warnings': ['有效数据不足，跳过共线性检测']}

        corr_matrix = data.corr().values

        high_corr_pairs = []
        for i in range(len(numeric_cols)):
            for j in range(i + 1, len(numeric_cols)):
                r = corr_matrix[i][j]
                if abs(r) > self.COLLINEARITY_THRESHOLD:
                    level = 'severe' if abs(r) > self.HIGH_COLLINEARITY_THRESHOLD else 'moderate'
                    high_corr_pairs.append({
                        'col1': numeric_cols[i], 'col2': numeric_cols[j],
                        'r': round(r, 4), 'level': level
                    })

        vif_results = {}
        try:
            from sklearn.preprocessing import StandardScaler
            scaler = StandardScaler()
            scaled = scaler.fit_transform(data)
            scaled_const = np.column_stack([np.ones(len(scaled)), scaled])
            for i, col in enumerate(numeric_cols):
                try:
                    vif = variance_inflation_factor(scaled_const, i + 1)
                    vif_results[col] = round(vif, 2)
                except Exception:
                    vif_results[col] = None
        except Exception:
            pass

        warnings_list = []
        for pair in high_corr_pairs:
            warnings_list.append(
                f"[!] {pair['col1']} 与 {pair['col2']} 高度共线 (r={pair['r']})，"
                f"线性回归时建议移除其一"
            )
        for col, vif in vif_results.items():
            if vif and vif > self.VIF_THRESHOLD:
                warnings_list.append(f"[!] {col} VIF={vif} > {self.VIF_THRESHOLD}，存在多重共线性风险")

        return {'matrix': corr_matrix.tolist(), 'columns': numeric_cols,
                'high_corr_pairs': high_corr_pairs, 'vif': vif_results,
                'warnings': warnings_list}

    def _check_normality(self) -> Dict:
        """正态性预检：Shapiro (≤5000) / K-S (>5000)"""
        numeric_cols = [c for c, t in self.semantic_types.items() if t == 'numeric']
        results = {}
        normal_count = skewed_count = other_count = 0

        for col in numeric_cols:
            series = self.df[col].dropna().replace([np.inf, -np.inf], np.nan).dropna()
            n = len(series)
            if n < self.SAMPLE_MIN_SHAPIRO:
                continue

            try:
                if n <= self.SAMPLE_MAX_SHAPIRO:
                    statistic, p_value = shapiro(series)
                    method = "Shapiro-Wilk"
                else:
                    standardized = (series - series.mean()) / series.std()
                    statistic, p_value = kstest(standardized, 'norm')
                    method = "Kolmogorov-Smirnov"
            except Exception:
                continue

            skewness = float(scipy_skew(series))

            if p_value >= self.NORMALITY_ALPHA:
                distribution = 'normal'
                normal_count += 1
            elif abs(skewness) > self.SKEWNESS_THRESHOLD:
                distribution = 'skewed'
                skewed_count += 1
            else:
                distribution = 'other'
                other_count += 1

            results[col] = {
                'distribution': distribution, 'method': method,
                'statistic': round(statistic, 4), 'p_value': round(p_value, 4),
                'skewness': round(skewness, 4), 'sample_size': n
            }

        return {'results': results, 'summary': {
            'normal_count': normal_count, 'skewed_count': skewed_count, 'other_count': other_count
        }}

    def _check_categorical_dist(self) -> Dict:
        """分类分布检查"""
        cat_cols = [c for c, t in self.semantic_types.items() if t == 'categorical']
        results = {}
        balanced_count = imbalanced_count = 0

        for col in cat_cols:
            series = self.df[col].dropna()
            n_unique = series.nunique()
            if n_unique == 0:
                continue

            vc = series.value_counts()
            max_cat = vc.index[0]
            max_ratio = vc.iloc[0] / len(series) if len(series) > 0 else 0
            is_balanced = max_ratio <= self.IMBALANCE_THRESHOLD

            if is_balanced:
                balanced_count += 1
            else:
                imbalanced_count += 1

            results[col] = {
                'n_categories': n_unique,
                'max_category': str(max_cat),
                'max_ratio': round(max_ratio, 4),
                'is_balanced': is_balanced,
                'distribution': {str(k): round(v / len(series), 4) for k, v in vc.head(5).items()}
            }

        return {'results': results, 'summary': {
            'total_categorical': len(cat_cols),
            'balanced_count': balanced_count,
            'imbalanced_count': imbalanced_count
        }}

    def _check_missing_residual(self) -> Dict:
        """缺失值残留检查"""
        n_rows, n_cols = self.df.shape
        total_cells = n_rows * n_cols
        total_missing = int(self.df.isna().sum().sum())
        overall_rate = total_missing / total_cells if total_cells > 0 else 0

        by_column = {}
        for col in self.df.columns:
            missing = int(self.df[col].isna().sum())
            if missing > 0:
                by_column[col] = {'missing': missing, 'rate': round(missing / n_rows, 4) if n_rows > 0 else 0}

        missing_per_row = self.df.isna().sum(axis=1)
        by_row = {}
        for i in range(n_cols + 1):
            count = int((missing_per_row == i).sum())
            if count > 0:
                by_row[f'rows_with_{i}_missing'] = count

        warnings_list = []
        for col, info in by_column.items():
            if info['rate'] > 0.05:
                warnings_list.append(f"{col} 列仍有 {info['rate']*100:.1f}% 缺失值 ({info['missing']}/{n_rows})")

        return {'total_missing': total_missing, 'total_cells': total_cells,
                'overall_rate': round(overall_rate, 6),
                'by_column': by_column, 'by_row': by_row, 'warnings': warnings_list}

    def _detect_time_dimension(self) -> Dict:
        """时间维度检测"""
        date_cols = [c for c, t in self.semantic_types.items() if t == 'datetime']
        for item in self.date_detection_result.get('detected', []):
            if item['column'] not in date_cols:
                date_cols.append(item['column'])

        if not date_cols:
            return {'date_columns': [], 'results': {},
                    'overall_ts_feasibility': False, 'recommended_granularity': None,
                    'warnings': ['无日期列，时序分析不可用']}

        results = {}
        overall_feasible = False

        for col in date_cols:
            try:
                dates = pd.to_datetime(self.df[col], errors='coerce').dropna()
            except Exception:
                continue
            if len(dates) < 2:
                continue

            sorted_dates = dates.sort_values()
            is_sorted = dates.equals(sorted_dates)
            inversions = sum(1 for i in range(len(dates) - 1) if dates.iloc[i] > dates.iloc[i + 1])
            inversion_rate = inversions / len(dates)

            diffs = dates.diff().dropna()
            if len(diffs) > 0:
                mode_diff = diffs.mode()
                mode_ratio = (diffs == mode_diff[0]).sum() / len(diffs) if len(mode_diff) > 0 else 0
                is_regular = mode_ratio >= self.MODE_RATIO_THRESHOLD
                median_diff = diffs.median()
                granularity = self._infer_granularity(median_diff)
            else:
                mode_ratio = 0
                is_regular = False
                granularity = 'unknown'

            if inversion_rate <= self.INVERSION_RATE_THRESHOLD and is_regular:
                ts_feature = 'strong'
                overall_feasible = True
            elif inversion_rate <= self.INVERSION_RATE_THRESHOLD:
                ts_feature = 'weak'
                overall_feasible = True
            else:
                ts_feature = 'none'

            results[col] = {
                'is_sorted': is_sorted,
                'inversion_rate': round(inversion_rate, 4),
                'interval_stats': {
                    'median': str(median_diff) if len(diffs) > 0 else None,
                    'mode_ratio': round(mode_ratio, 4),
                    'is_regular': is_regular,
                },
                'granularity': granularity,
                'time_range': (str(dates.min()), str(dates.max())),
                'n_points': len(dates),
                'ts_feature': ts_feature
            }

        return {
            'date_columns': date_cols, 'results': results,
            'overall_ts_feasibility': overall_feasible,
            'recommended_granularity': list(results.values())[0].get('granularity') if results else None,
            'warnings': []
        }

    def _infer_granularity(self, td: pd.Timedelta) -> str:
        """根据时间差推断粒度"""
        s = td.total_seconds()
        if s < 60: return 'second'
        if s < 3600: return 'minute'
        if s < 86400: return 'hour'
        if s < 604800: return 'day'
        if s < 2592000: return 'week'
        if s < 31536000: return 'month'
        return 'year'

    # ========== 综合推荐算法 ==========

    def _generate_recommendations(self) -> Dict:
        """
        综合推荐：10 个方法的决策树
        返回 recommended/skipped/reasons/warnings
        """
        n = len(self.df)
        numeric_cols = [c for c, t in self.semantic_types.items() if t == 'numeric']
        binary_cols = [c for c, t in self.semantic_types.items() if t == 'binary']
        cat_cols = [c for c, t in self.semantic_types.items() if t == 'categorical']
        date_cols = [c for c, t in self.semantic_types.items() if t == 'datetime']
        low_card_cats = [c for c in cat_cols if self.df[c].nunique() <= self.MAX_CHI2_UNIQUE]
        low_card_anova = [c for c in cat_cols if self.df[c].nunique() <= self.MAX_ANOVA_GROUPS]

        recommended = []
        skipped = []
        reasons = {}
        warnings = []

        # 收集全局警告
        warnings.extend(self.collinearity_result.get('warnings', []))
        warnings.extend(self.missing_result.get('warnings', []))

        # --- normality ---
        if len(numeric_cols) >= 1:
            norm_summary = self.normality_result.get('summary', {})
            reasons['normality'] = f"{len(numeric_cols)} 个数值列可执行正态性检验"
            if norm_summary:
                reasons['normality'] += f"（{norm_summary.get('normal_count', 0)} 个近似正态, {norm_summary.get('skewed_count', 0)} 个偏态）"
            recommended.append({'method': 'normality', 'priority': 3, 'status': 'recommended'})
        else:
            reasons['normality'] = '无数值列可供检验'
            skipped.append({'method': 'normality', 'reason': reasons['normality']})

        # --- ttest ---
        if not binary_cols:
            reasons['ttest'] = '无二值列作为分组变量'
            skipped.append({'method': 'ttest', 'reason': reasons['ttest']})
        elif len(numeric_cols) == 0:
            reasons['ttest'] = '无数值列作为因变量'
            skipped.append({'method': 'ttest', 'reason': reasons['ttest']})
        else:
            groups = self.df[binary_cols[0]].value_counts()
            n0, n1 = (groups.iloc[0], groups.iloc[1]) if len(groups) >= 2 else (0, 0)
            if n0 < 2 or n1 < 2:
                reasons['ttest'] = f'二值列 {binary_cols[0]} 组样本不足（组0: {n0}行, 组1: {n1}行）'
                skipped.append({'method': 'ttest', 'reason': reasons['ttest']})
            else:
                min_ratio = min(n0, n1) / (n0 + n1)
                if min_ratio < 0.05:
                    reasons['ttest'] = f'二值列 {binary_cols[0]} 极度不均衡（{n0}/{n1}），t 检验结果需谨慎解读'
                    recommended.append({'method': 'ttest', 'priority': 5, 'status': 'recommended_with_warning'})
                else:
                    reasons['ttest'] = f'二值列 {binary_cols[0]} 可做分组（组0: {n0}行, 组1: {n1}行），数值列 {numeric_cols[:3]} 可做因变量'
                    recommended.append({'method': 'ttest', 'priority': 5, 'status': 'recommended'})

        # --- anova ---
        if not low_card_anova:
            reasons['anova'] = '无低基数分类列（≤30个类别）'
            skipped.append({'method': 'anova', 'reason': reasons['anova']})
        elif len(numeric_cols) == 0:
            reasons['anova'] = '无数值列作为因变量'
            skipped.append({'method': 'anova', 'reason': reasons['anova']})
        else:
            best_cat = min(low_card_anova, key=lambda c: self.df[c].nunique())
            groups = self.df[best_cat].value_counts()
            min_group = groups.min() if len(groups) > 0 else 0
            if min_group < 2:
                reasons['anova'] = f'分类列 {best_cat} 的某些组样本不足'
                skipped.append({'method': 'anova', 'reason': reasons['anova']})
            elif len(groups) > self.MAX_ANOVA_GROUPS:
                reasons['anova'] = f'分类列 {best_cat} 有 {len(groups)} 个类别，Tukey 事后检验计算量过大'
                skipped.append({'method': 'anova', 'reason': reasons['anova']})
            else:
                reasons['anova'] = f'分类列 {best_cat}（{len(groups)}组）可做分组，数值列可做因变量'
                status = 'recommended'
                if self.categorical_dist_result.get('results', {}).get(best_cat, {}).get('is_balanced') == False:
                    warnings.append(f"[!] ANOVA 分组列 {best_cat} 不均衡，组间差异可能不显著")
                recommended.append({'method': 'anova', 'priority': 5, 'status': status})

        # --- chi_square ---
        if len(low_card_cats) < 2:
            reasons['chi_square'] = '低基数分类列（≤50个类别）不足 2 个'
            skipped.append({'method': 'chi_square', 'reason': reasons['chi_square']})
        elif n < self.SAMPLE_MIN_CHI2:
            reasons['chi_square'] = f'样本量 N={n} < {self.SAMPLE_MIN_CHI2}'
            skipped.append({'method': 'chi_square', 'reason': reasons['chi_square']})
        else:
            reasons['chi_square'] = f'{low_card_cats[0]} × {low_card_cats[1]} 可构建列联表'
            recommended.append({'method': 'chi_square', 'priority': 6, 'status': 'recommended'})

        # --- linear_regression ---
        if len(numeric_cols) < 2:
            reasons['linear_regression'] = '数值列不足 2 个'
            skipped.append({'method': 'linear_regression', 'reason': reasons['linear_regression']})
        elif n < len(numeric_cols) + 2:
            reasons['linear_regression'] = f'样本量 N={n} < 特征数+2={len(numeric_cols)+2}，自由度不足'
            skipped.append({'method': 'linear_regression', 'reason': reasons['linear_regression']})
        else:
            status = 'recommended'
            reason = f'{len(numeric_cols)} 个数值列可构建回归模型'
            severe_pairs = [p for p in self.collinearity_result.get('high_corr_pairs', []) if p['level'] == 'severe']
            if severe_pairs:
                reason += f'（[!] 存在严重共线性）'
                status = 'recommended_with_warning'
            reasons['linear_regression'] = reason
            recommended.append({'method': 'linear_regression', 'priority': 7, 'status': status})

        # --- logistic_regression ---
        if not binary_cols:
            reasons['logistic_regression'] = '无二值列作为目标变量'
            skipped.append({'method': 'logistic_regression', 'reason': reasons['logistic_regression']})
        elif len(numeric_cols) < 2:
            reasons['logistic_regression'] = '数值特征列不足 2 个'
            skipped.append({'method': 'logistic_regression', 'reason': reasons['logistic_regression']})
        else:
            groups = self.df[binary_cols[0]].value_counts()
            min_class = groups.min() if len(groups) >= 2 else 0
            if min_class < self.SAMPLE_MIN_LOGISTIC_CLASS:
                reasons['logistic_regression'] = f'二值列 {binary_cols[0]} 类 {groups.idxmin()} 仅 {min_class} 行（需要≥{self.SAMPLE_MIN_LOGISTIC_CLASS}）'
                skipped.append({'method': 'logistic_regression', 'reason': reasons['logistic_regression']})
            else:
                min_ratio = min_class / len(self.df)
                status = 'recommended'
                reason = f'二值列 {binary_cols[0]} 可做目标（0: {groups.get(0, 0)}行, 1: {groups.get(1, 0)}行）'
                if min_ratio < 0.05 or min_ratio > 0.95:
                    reason += '（[!] 目标变量极度不均衡）'
                    status = 'recommended_with_warning'
                reasons['logistic_regression'] = reason
                recommended.append({'method': 'logistic_regression', 'priority': 7, 'status': status})

        # --- kmeans ---
        if len(numeric_cols) < 2:
            reasons['kmeans'] = '数值特征列不足 2 个'
            skipped.append({'method': 'kmeans', 'reason': reasons['kmeans']})
        elif n < self.SAMPLE_MIN_CLUSTER:
            reasons['kmeans'] = f'样本量 N={n} < {self.SAMPLE_MIN_CLUSTER}，聚类分析无意义'
            skipped.append({'method': 'kmeans', 'reason': reasons['kmeans']})
        else:
            reasons['kmeans'] = f'{len(numeric_cols)} 个数值列可作为聚类特征（{n} 行数据）'
            recommended.append({'method': 'kmeans', 'priority': 8, 'status': 'recommended'})

        # --- dbscan ---
        if len(numeric_cols) < 2:
            reasons['dbscan'] = '数值特征列不足 2 个'
            skipped.append({'method': 'dbscan', 'reason': reasons['dbscan']})
        elif n < self.SAMPLE_MIN_CLUSTER:
            reasons['dbscan'] = f'样本量 N={n} < {self.SAMPLE_MIN_CLUSTER}'
            skipped.append({'method': 'dbscan', 'reason': reasons['dbscan']})
        else:
            reason = f'{len(numeric_cols)} 个数值列可作为密度聚类特征'
            if len(numeric_cols) > 10:
                reason += '（[!] 高维空间中 DBSCAN 效果可能不佳，建议先降维）'
            if n > 10000:
                reason += '（[!] DBSCAN 在大数据集上较慢）'
            reasons['dbscan'] = reason
            recommended.append({'method': 'dbscan', 'priority': 8, 'status': 'recommended'})

        # --- time_series ---
        if not date_cols:
            reasons['time_series'] = '无日期列，时序分析不可用'
            skipped.append({'method': 'time_series', 'reason': reasons['time_series']})
        else:
            ts = self.time_dimension_result
            col_result = ts.get('results', {}).get(date_cols[0], {})
            ts_feat = col_result.get('ts_feature', 'none')
            n_pts = col_result.get('n_points', 0)
            gran = col_result.get('granularity', 'day')
            min_req = self.SAMPLE_MIN_TS_YEARLY if gran == 'year' else self.SAMPLE_MIN_TS_MONTHLY

            if ts_feat == 'none':
                reasons['time_series'] = f'日期列 {date_cols[0]} 非时序数据（无序）'
                skipped.append({'method': 'time_series', 'reason': reasons['time_series']})
            elif n_pts < min_req:
                reasons['time_series'] = f'日期列数据点过少（{n_pts} 个，需要≥{min_req}）'
                skipped.append({'method': 'time_series', 'reason': reasons['time_series']})
            else:
                reasons['time_series'] = f'日期列 {date_cols[0]} 具有时序特征（粒度: {gran}, {n_pts} 个数据点）'
                recommended.append({'method': 'time_series', 'priority': 6, 'status': 'recommended'})

        # --- moving_average ---
        if not date_cols:
            reasons['moving_average'] = '无日期列'
            skipped.append({'method': 'moving_average', 'reason': reasons['moving_average']})
        else:
            ts = self.time_dimension_result
            col_result = ts.get('results', {}).get(date_cols[0], {})
            ts_feat = col_result.get('ts_feature', 'none')
            n_pts = col_result.get('n_points', 0)

            if ts_feat == 'none':
                reasons['moving_average'] = '无时序特征'
                skipped.append({'method': 'moving_average', 'reason': reasons['moving_average']})
            elif n_pts < self.SAMPLE_MIN_MA:
                reasons['moving_average'] = f'数据点过少（{n_pts} 个，需要≥{self.SAMPLE_MIN_MA}）'
                skipped.append({'method': 'moving_average', 'reason': reasons['moving_average']})
            elif len(numeric_cols) == 0:
                reasons['moving_average'] = '无数值列作为移动平均目标'
                skipped.append({'method': 'moving_average', 'reason': reasons['moving_average']})
            else:
                reasons['moving_average'] = f'日期列 {date_cols[0]} + 数值列可执行移动平均'
                recommended.append({'method': 'moving_average', 'priority': 6, 'status': 'recommended'})

        # 去重警告
        warnings = list(dict.fromkeys(warnings))

        return {'recommended': recommended, 'skipped': skipped, 'reasons': reasons, 'warnings': warnings}

    # ========== 报告渲染 ==========

    def _render_report(self) -> str:
        """渲染 Markdown 审查报告"""
        lines = []
        ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        lines.append(f"# 📋 数据审查报告\n")
        lines.append(f"**标题**: {self.title}")
        lines.append(f"**生成时间**: {ts}")
        lines.append(f"**数据规模**: {len(self.df)} 行 × {len(self.df.columns)} 列\n")
        lines.append("---\n")

        # ===== 1. 数据类型画像 =====
        lines.append("## 1. 数据类型画像\n")

        TYPE_EMOJI = {
            'identifier': '🆔 标识符', 'binary': '🔢 二值',
            'datetime': '📅 日期', 'numeric': '🔢 数值',
            'categorical': '🏷️ 分类', 'unknown': '❓ 未知'
        }

        for card in self.column_profiles:
            st = TYPE_EMOJI.get(card['semantic_type'], card['semantic_type'])
            lines.append(f"### 列: {card['name']}")
            lines.append(f"| 属性 | 值 |")
            lines.append(f"|------|-----|")
            lines.append(f"| dtype | {card['dtype']} |")
            lines.append(f"| 语义类型 | {st} |")
            lines.append(f"| 基数 | {card['cardinality']} (唯一值占比 {card['unique_ratio']*100:.1f}%) |")
            miss = f"{card['missing_rate']*100:.1f}%" if card['missing_rate'] > 0 else "0%"
            lines.append(f"| 缺失率 | {miss} |")
            if 'stats' in card:
                s = card['stats']
                lines.append(f"| 均值 | {s['mean']:,.2f} |")
                lines.append(f"| 标准差 | {s['std']:,.2f} |")
                lines.append(f"| 范围 | {s['min']:,.2f} ~ {s['max']:,.2f} |")
            samples = ', '.join(str(v) for v in card['sample_values'][:5])
            lines.append(f"| 样本值 | {samples} |")
            lines.append("")

        # 概要统计
        type_count = {}
        for card in self.column_profiles:
            t = TYPE_EMOJI.get(card['semantic_type'], card['semantic_type'])
            type_count.setdefault(t, []).append(card['name'])

        lines.append("### 概要统计\n")
        lines.append("| 语义类型 | 列数 | 列名 |")
        lines.append("|----------|------|------|")
        for t, cols in type_count.items():
            lines.append(f"| {t} | {len(cols)} | {', '.join(cols)} |")
        lines.append("")

        # ===== 2. 日期识别增强 =====
        lines.append("## 2. 日期识别增强\n")
        detected = self.date_detection_result.get('detected', [])
        if detected:
            lines.append("### 发现的日期列\n")
            lines.append("| 列名 | 原始 dtype | 解析成功率 | 建议转换 |")
            lines.append("|------|-----------|-----------|---------|")
            for d in detected:
                lines.append(f"| {d['column']} | {d['dtype']} | {d['parse_success_rate']*100:.1f}% | {d['suggested_dtype']} |")
        else:
            lines.append("未发现需要转换的日期列。")
        lines.append("")

        # ===== 3. 样本量评估 =====
        lines.append("## 3. 样本量评估\n")
        lines.append("| 方法 | 要求 | 实际 | 是否满足 |")
        lines.append("|------|------|------|----------|")
        assessments = self.sample_assessment.get('assessments', {})
        for method in ALL_METHODS:
            a = assessments.get(method, {})
            met = "[OK]" if a.get('met') else "❌"
            lines.append(f"| {method} | — | {a.get('detail', '—')} | {met} |")
        lines.append("")

        # ===== 4. 共线性检测 =====
        lines.append("## 4. 共线性检测\n")
        pairs = self.collinearity_result.get('high_corr_pairs', [])
        if pairs:
            lines.append("### [!] 共线性警告\n")
            lines.append("| 列对 | 相关系数 | 严重程度 |")
            lines.append("|------|---------|---------|")
            for p in pairs:
                emoji = "[!!]" if p['level'] == 'severe' else "🟡"
                lines.append(f"| {p['col1']} ↔ {p['col2']} | {p['r']} | {emoji} {p['level']} |")
            lines.append("")
            vif = self.collinearity_result.get('vif', {})
            high_vif = {k: v for k, v in vif.items() if v and v > self.VIF_THRESHOLD}
            if high_vif:
                lines.append("### VIF 分析\n")
                lines.append("| 列名 | VIF | 状态 |")
                lines.append("|------|-----|------|")
                for col, val in high_vif.items():
                    lines.append(f"| {col} | {val} | [!] > {self.VIF_THRESHOLD} |")
                lines.append("")
        else:
            lines.append(f"未检测到显著共线性（|r| < {self.COLLINEARITY_THRESHOLD}）。")
        lines.append("")

        # ===== 5. 正态性预检 =====
        lines.append("## 5. 正态性预检\n")
        norm_results = self.normality_result.get('results', {})
        if norm_results:
            lines.append("| 列名 | 分布形态 | 检验方法 | p 值 | 偏度 |")
            lines.append("|------|---------|---------|------|------|")
            dist_emoji = {'normal': '正态 [OK]', 'skewed': '偏态 [!]', 'other': '非正态'}
            for col, r in norm_results.items():
                d = dist_emoji.get(r['distribution'], r['distribution'])
                lines.append(f"| {col} | {d} | {r['method']} | {r['p_value']} | {r['skewness']} |")
        else:
            lines.append("无数值列或样本量不足，跳过正态性预检。")
        lines.append("")

        # ===== 6. 分类分布 =====
        lines.append("## 6. 分类分布\n")
        cat_results = self.categorical_dist_result.get('results', {})
        if cat_results:
            lines.append("| 列名 | 类别数 | 最大类 | 最大占比 | 均衡性 |")
            lines.append("|------|--------|--------|---------|--------|")
            for col, r in cat_results.items():
                bal = "[OK] 均衡" if r['is_balanced'] else "❌ 不均衡"
                lines.append(f"| {col} | {r['n_categories']} | {r['max_category']} | {r['max_ratio']*100:.1f}% | {bal} |")
        else:
            lines.append("无分类列。")
        lines.append("")

        # ===== 7. 缺失值残留 =====
        lines.append("## 7. 缺失值残留\n")
        by_col = self.missing_result.get('by_column', {})
        if by_col:
            lines.append("### 残留缺失统计\n")
            lines.append("| 列名 | 缺失数 | 缺失率 |")
            lines.append("|------|--------|--------|")
            for col, info in by_col.items():
                lines.append(f"| {col} | {info['missing']} | {info['rate']*100:.1f}% |")
            lines.append(f"\n**总体缺失率**: {self.missing_result['overall_rate']*100:.4f}% ({self.missing_result['total_missing']} / {self.missing_result['total_cells']})\n")
        else:
            lines.append("数据无缺失值，清洗完整。")
        lines.append("")

        # ===== 8. 时间维度检测 =====
        lines.append("## 8. 时间维度检测\n")
        ts_results = self.time_dimension_result.get('results', {})
        if ts_results:
            lines.append("| 列名 | 有序性 | 间隔规律 | 粒度 | 数据点 | 时序特征 |")
            lines.append("|------|--------|---------|------|--------|---------|")
            for col, r in ts_results.items():
                sorted_e = "[OK]" if r['is_sorted'] else "❌"
                reg_e = "[OK]" if r['interval_stats']['is_regular'] else "❌"
                feat_e = {'strong': '强 [OK]', 'weak': '弱 🟡', 'none': '无 ❌'}.get(r['ts_feature'], r['ts_feature'])
                lines.append(f"| {col} | {sorted_e} | {reg_e} | {r['granularity']} | {r['n_points']} | {feat_e} |")
            feasible = "[OK] 可执行" if self.time_dimension_result.get('overall_ts_feasibility') else "❌ 不可用"
            lines.append(f"\n**时序分析可行性**: {feasible}\n")
        else:
            lines.append("无日期列，时序分析不可用。")
        lines.append("")

        # ===== 9. 综合推荐 =====
        lines.append("## 9. 综合推荐\n")

        rec = self.recommendations.get('recommended', [])
        skip = self.recommendations.get('skipped', [])
        warns = self.recommendations.get('warnings', [])

        if rec:
            # 按优先级排序
            rec_sorted = sorted(rec, key=lambda x: x.get('priority', 99))
            lines.append("### [OK] 推荐执行的方法\n")
            lines.append("| 优先级 | 方法 | 状态 | 说明 |")
            lines.append("|--------|------|------|------|")
            for r in rec_sorted:
                method_names = {
                    'normality': '正态性检验', 'ttest': 't 检验', 'anova': 'ANOVA',
                    'chi_square': '卡方检验', 'linear_regression': '线性回归',
                    'logistic_regression': '逻辑回归', 'kmeans': 'K-Means',
                    'dbscan': 'DBSCAN', 'time_series': '时序分解', 'moving_average': '移动平均'
                }
                name = method_names.get(r['method'], r['method'])
                status = r.get('status', 'recommended')
                status_e = "[OK]" if status == 'recommended' else "[!]"
                reason = self.recommendations.get('reasons', {}).get(r['method'], '')
                lines.append(f"| {r.get('priority', '-')} | {name} | {status_e} {status} | {reason} |")
            lines.append("")

        if skip:
            lines.append("### ❌ 跳过的方法\n")
            lines.append("| 方法 | 原因 |")
            lines.append("|------|------|")
            for s in skip:
                lines.append(f"| {s['method']} | {s['reason']} |")
            lines.append("")

        if warns:
            lines.append("### [!] 全局警告\n")
            for w in warns:
                lines.append(f"- {w}")
            lines.append("")

        rec_count = len(rec)
        skip_count = len(skip)
        lines.append(f"\n*审查完成。推荐 {rec_count} 个方法，跳过 {skip_count} 个方法。*\n")

        return '\n'.join(lines)
