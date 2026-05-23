"""
深度分析模块 - deep_analyzer.py
统计检验与回归分析，生成结构化 Markdown 报告和可视化图表
"""

import pandas as pd
import numpy as np
import os
import sys
import io
import logging
from datetime import datetime
from typing import Optional, List, Dict, Any, Tuple
import warnings

# 科学计算和可视化依赖
import matplotlib
matplotlib.use('Agg')  # 非交互式后端
import matplotlib.pyplot as plt
import seaborn as sns
from scipy import stats
from scipy.stats import shapiro, kstest, norm, mannwhitneyu, f_oneway
import statsmodels.api as sm
from statsmodels.formula.api import ols, logit
from statsmodels.stats.multicomp import pairwise_tukeyhsd
from statsmodels.stats.outliers_influence import variance_inflation_factor
from sklearn.model_selection import train_test_split
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_curve, auc, confusion_matrix, classification_report
from sklearn.cluster import KMeans, DBSCAN
from sklearn.preprocessing import StandardScaler
from sklearn.decomposition import PCA
from sklearn.metrics import silhouette_score, silhouette_samples
from statsmodels.tsa.seasonal import seasonal_decompose
from scipy.signal import periodogram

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


class DeepAnalyzer:
    """
    深度分析器 - 统计检验与回归分析

    支持分析:
    - 正态性检验 (Shapiro-Wilk / Kolmogorov-Smirnov)
    - 独立样本 t 检验
    - 单因素方差分析 (ANOVA)
    - 卡方独立性检验
    - 线性回归 (OLS)
    - 逻辑回归 (S2)
    """

    def __init__(
        self,
        df: pd.DataFrame,
        output_dir: str = "./outputs/charts",
        title: str = "深度分析报告",
        figsize: tuple = (10, 6),
        dpi: int = 150,
        style: str = "whitegrid",
        palette: str = "Set2",
        language: str = "zh",
    ):
        """
        Args:
            df: 数据 (不会被修改)
            output_dir: 图表输出目录
            title: 报告标题
            figsize: 默认图表大小
            dpi: 图表分辨率
            style: seaborn 样式
            palette: 配色方案
            language: 建议语言 ('zh' / 'en')
        """
        self.df = df.copy()
        self.output_dir = output_dir
        self.title = title
        self.figsize = figsize
        self.dpi = dpi
        self.style = style
        self.palette = palette
        self.language = language

        # 分析结果存储
        self.sections = []  # Markdown 报告段落
        self.chart_files = []  # 图表文件路径
        self.all_suggestions = []  # 所有建议

        # 设置绘图样式
        self._setup_plot_style()

        logger.info(f"初始化 DeepAnalyzer: {len(self.df)} 行 x {len(self.df.columns)} 列")

    # ==================== 绘图工具 ====================

    def _setup_plot_style(self):
        """设置绘图样式和中文字体"""
        sns.set_style(self.style)
        sns.set_palette(self.palette)

        # 中文字体处理（支持三平台）
        if sys.platform == 'win32':
            # Windows
            plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'DejaVu Sans']
        elif sys.platform == 'darwin':
            # macOS
            plt.rcParams['font.sans-serif'] = ['Arial Unicode MS', 'PingFang SC', 'DejaVu Sans']
        else:
            # Linux
            plt.rcParams['font.sans-serif'] = ['WenQuanYi Micro Hei', 'DejaVu Sans']

        plt.rcParams['axes.unicode_minus'] = False

    def _save_figure(self, fig, filename: str) -> str:
        """
        保存图表到文件

        Args:
            fig: matplotlib Figure 对象
            filename: 文件名（不含路径和扩展名）

        Returns:
            str: 保存后的完整文件路径
        """
        os.makedirs(self.output_dir, exist_ok=True)
        filepath = os.path.join(self.output_dir, f"{filename}.png")
        fig.savefig(filepath, dpi=self.dpi, bbox_inches='tight')
        plt.close(fig)
        self.chart_files.append(filepath)
        logger.debug(f"图表已保存: {filepath}")
        return filepath

    def _get_timestamp(self) -> str:
        """获取时间戳字符串"""
        return datetime.now().strftime("%Y%m%d_%H%M%S")

    # ==================== 辅助方法 ====================

    def _auto_detect_columns(self) -> Tuple[List[str], List[str]]:
        """
        自动检测数值列和分类列

        Returns:
            (数值列列表, 分类列列表)
        """
        numeric_cols = list(self.df.select_dtypes(include='number').columns)
        categorical_cols = list(self.df.select_dtypes(include='object').columns)
        return numeric_cols, categorical_cols

    def _check_normality(self, data: np.ndarray, alpha: float = 0.05) -> Dict[str, Any]:
        """
        检查数据正态性

        Args:
            data: 要检查的数据数组
            alpha: 显著性水平

        Returns:
            dict: 检验结果
        """
        data = data[~np.isnan(data)]

        if len(data) < 3:
            return {"is_normal": False, "method": "样本量不足", "p_value": None}

        # 根据样本量选择方法
        if len(data) < 5000:
            # Shapiro-Wilk
            statistic, p_value = shapiro(data)
            method = "Shapiro-Wilk"
        else:
            # Kolmogorov-Smirnov
            statistic, p_value = kstest(data, 'norm')
            method = "Kolmogorov-Smirnov"

        return {
            "is_normal": p_value >= alpha,
            "method": method,
            "statistic": statistic,
            "p_value": p_value,
            "sample_size": len(data),
        }

    def _effect_size_cohen_d(self, group1: np.ndarray, group2: np.ndarray) -> float:
        """
        计算 Cohen's d 效应量

        Args:
            group1: 第一组数据
            group2: 第二组数据

        Returns:
            float: Cohen's d
        """
        group1 = group1[~np.isnan(group1)]
        group2 = group2[~np.isnan(group2)]

        n1, n2 = len(group1), len(group2)
        var1, var2 = np.var(group1, ddof=1), np.var(group2, ddof=1)

        pooled_std = np.sqrt(((n1 - 1) * var1 + (n2 - 1) * var2) / (n1 + n2 - 2))

        if pooled_std == 0:
            return 0.0

        return (np.mean(group1) - np.mean(group2)) / pooled_std

    def _effect_size_eta_squared(self, f_statistic: float, df_between: int, df_within: int) -> float:
        """
        计算 η² 效应量（用于 ANOVA）

        Args:
            f_statistic: F 统计量
            df_between: 组间自由度
            df_within: 组内自由度

        Returns:
            float: η²
        """
        return (f_statistic * df_between) / (f_statistic * df_between + df_within)

    def _cramers_v(self, chi2: float, n: int, dof: int) -> float:
        """
        计算 Cramér's V 效应量（用于卡方检验）

        Args:
            chi2: 卡方统计量
            n: 总样本量
            dof: 自由度

        Returns:
            float: Cramér's V
        """
        phi2 = chi2 / n
        # 直接使用传入的 dof 参数（调用处已传正确的 min(row_count-1, col_count-1)）
        if dof == 0:
            return 0.0
        return np.sqrt(phi2 / dof)

    # ==================== 建议引擎 ====================

    def _generate_suggestions(
        self,
        analysis_type: str,
        finding: str,
        level: str,
        rule_context: Dict[str, Any]
    ) -> List[str]:
        """
        建议生成总入口

        Args:
            analysis_type: 分析类型
            finding: 发现
            level: 级别 ("significant" / "warning" / "info")
            rule_context: 规则上下文

        Returns:
            list: 建议列表
        """
        if analysis_type in ["t_test", "anova"]:
            return self._suggest_statistical_test(analysis_type, finding, level, rule_context)
        elif analysis_type in ["linear_regression", "logistic_regression"]:
            return self._suggest_regression(analysis_type, finding, level, rule_context)
        elif analysis_type == "normality_test":
            return self._suggest_normality(finding, level, rule_context)
        elif analysis_type == "chi_square":
            return self._suggest_chi_square(finding, level, rule_context)
        elif analysis_type in ["kmeans_clustering", "dbscan_clustering"]:
            return self._suggest_clustering(analysis_type, finding, level, rule_context)
        elif analysis_type in ["time_series", "moving_average"]:
            return self._suggest_time_series(finding, level, rule_context)
        else:
            return [f"基于 {analysis_type} 的结果，建议进一步深入分析。"]

    def _suggest_normality(self, finding: str, level: str, ctx: Dict[str, Any]) -> List[str]:
        """正态性检验建议"""
        suggestions = []

        if ctx.get("is_normal"):
            suggestions.append("数据呈正态分布，可以放心使用参数检验方法。")
        else:
            suggestions.append("数据不符合正态分布，建议使用非参数检验方法（如 Mann-Whitney U 检验替代 t 检验）。")
            suggestions.append("考虑对数据进行对数变换或 Box-Cox 变换以改善正态性。")

        if ctx.get("sample_size", 0) < 30:
            suggestions.append("样本量较小（<30），正态性检验结果可能不够稳定。")

        return suggestions

    def _suggest_statistical_test(
        self,
        analysis_type: str,
        finding: str,
        level: str,
        ctx: Dict[str, Any]
    ) -> List[str]:
        """统计检验建议"""
        suggestions = []

        p_value = ctx.get("p_value", 1.0)

        if p_value < 0.001:
            suggestions.append("差异极显著（p < 0.001），结论高度可靠。")
        elif p_value < 0.05:
            suggestions.append("差异显著（p < 0.05），可以拒绝原假设。")
            if "effect_size" in ctx:
                es = ctx["effect_size"]
                if analysis_type == "t_test":
                    if abs(es) < 0.2:
                        suggestions.append(f"效应量较小（Cohen's d = {es:.3f}），虽统计显著但实际意义有限。")
                    elif abs(es) > 0.8:
                        suggestions.append(f"效应量较大（Cohen's d = {es:.3f}），具有较强实际意义。")
                elif analysis_type == "anova":
                    if es < 0.01:
                        suggestions.append(f"效应量较小（η² = {es:.3f}），实际意义有限。")
                    elif es > 0.14:
                        suggestions.append(f"效应量较大（η² = {es:.3f}），实际意义明显。")
        elif p_value < 0.10:
            suggestions.append("边缘显著（p < 0.10），建议增加样本量进一步验证。")
        else:
            suggestions.append("差异不显著，不能拒绝原假设。")
            if ctx.get("sample_size", 0) < 50:
                suggestions.append("样本量可能不足，建议增加样本量重新检验。")

        if ctx.get("non_normal_warning"):
            suggestions.append("[!] 警告：数据不满足正态性假设，建议使用非参数检验方法。")

        if ctx.get("equal_var_warning"):
            suggestions.append("[!] 警告：方差不齐，已使用 Welch 校正（结果更稳健）。")

        return suggestions

    def _suggest_regression(
        self,
        analysis_type: str,
        finding: str,
        level: str,
        ctx: Dict[str, Any]
    ) -> List[str]:
        """回归分析建议"""
        suggestions = []

        # R² 建议
        r_squared = ctx.get("r_squared")
        if r_squared is not None:
            if r_squared > 0.8:
                suggestions.append(f"模型解释力很强（R² = {r_squared:.3f}），拟合效果优秀。")
            elif r_squared > 0.5:
                suggestions.append(f"模型解释力中等（R² = {r_squared:.3f}），可考虑增加特征或使用非线性模型。")
            else:
                suggestions.append(f"模型解释力较弱（R² = {r_squared:.3f}），建议增加更多特征或尝试其他模型。")

        # VIF 建议
        if "vif_max" in ctx:
            vif_max = ctx["vif_max"]
            if vif_max > 10:
                suggestions.append(f"[!] 警告：存在严重多重共线性（最大 VIF = {vif_max:.2f}），建议删除相关性高的特征。")
            elif vif_max > 5:
                suggestions.append(f"注意：存在中度多重共线性（最大 VIF = {vif_max:.2f}），需关注。")
            else:
                suggestions.append("注：VIF 基于原始尺度计算，若特征量级差异较大建议先标准化。")

        # AUC 建议（逻辑回归）
        if analysis_type == "logistic_regression" and "auc" in ctx:
            auc = ctx["auc"]
            if auc > 0.9:
                suggestions.append(f"分类能力极强（AUC = {auc:.3f}）。")
            elif auc > 0.8:
                suggestions.append(f"分类能力良好（AUC = {auc:.3f}）。")
            elif auc > 0.7:
                suggestions.append(f"分类能力一般（AUC = {auc:.3f}），建议优化特征。")
            else:
                suggestions.append(f"分类能力较弱（AUC = {auc:.3f}），需要重新设计特征。")

        # 残差建议
        if ctx.get("residual_non_normal"):
            suggestions.append("[!] 警告：残差不满足正态性，模型假设不满足，建议对目标变量进行对数变换。")

        # 显著特征建议
        if "significant_features" in ctx and ctx["significant_features"]:
            sig_feats = ctx["significant_features"]
            suggestions.append(f"以下特征对目标有显著影响：{', '.join(sig_feats[:5])}" +
                              (f" 等 {len(sig_feats)} 个特征" if len(sig_feats) > 5 else ""))

        return suggestions

    def _suggest_chi_square(self, finding: str, level: str, ctx: Dict[str, Any]) -> List[str]:
        """卡方检验建议"""
        suggestions = []

        p_value = ctx.get("p_value", 1.0)

        if p_value < 0.05:
            suggestions.append("两个变量存在显著关联（p < 0.05）。")
            if "effect_size" in ctx:
                v = ctx["effect_size"]
                if v < 0.1:
                    suggestions.append(f"关联强度较弱（Cramér's V = {v:.3f}）。")
                elif v < 0.3:
                    suggestions.append(f"关联强度中等（Cramér's V = {v:.3f}）。")
                else:
                    suggestions.append(f"关联强度较强（Cramér's V = {v:.3f}）。")

            if "max_residual" in ctx and abs(ctx["max_residual"]) > 2:
                suggestions.append(f"存在显著偏差的单元格（标准化残差 = {ctx['max_residual']:.2f}），建议进一步分析具体类别组合。")
        else:
            suggestions.append("两个变量相互独立，不存在显著关联。")

        if ctx.get("expected_freq_warning"):
            suggestions.append("[!] 警告：存在期望频次 < 5 的单元格，卡方检验结果可能不可靠。")

        return suggestions

    def _suggest_clustering(
        self,
        algorithm: str,
        finding: str,
        level: str,
        ctx: Dict[str, Any]
    ) -> List[str]:
        """聚类分析建议"""
        suggestions = []

        silhouette = ctx.get("silhouette_score", 0)
        n_clusters = ctx.get("n_clusters", 0)
        cluster_sizes = ctx.get("cluster_sizes", {})

        # 轮廓系数建议
        if silhouette > 0.7:
            suggestions.append("聚类效果优秀，各聚类分离度高。")
        elif silhouette > 0.5:
            suggestions.append("聚类效果良好。")
        elif silhouette > 0.25:
            suggestions.append("聚类效果一般，可调整聚类数 K 优化结果。")
        else:
            if algorithm == "kmeans":
                suggestions.append("聚类效果较差，数据可能不适合 K-Means 算法，考虑尝试 DBSCAN。")
            else:
                suggestions.append("聚类效果较差，可能需要调整参数（eps 或 min_samples）。")

        # 聚类大小建议
        total_samples = sum(cluster_sizes.values()) if cluster_sizes else 0
        if cluster_sizes and total_samples > 0:
            for cluster_id, size in cluster_sizes.items():
                ratio = size / total_samples
                if ratio < 0.05:
                    suggestions.append(f"聚类 {cluster_id} 样本量过小（{size}/{total_samples}, {ratio:.1%}），考虑合并或调整 K。")
                elif ratio > 0.6:
                    suggestions.append(f"聚类 {cluster_id} 样本量过大（{size}/{total_samples}, {ratio:.1%}），可能需要增加 K。")

        # DBSCAN 特定建议
        if algorithm == "dbscan":
            noise_ratio = ctx.get("noise_ratio", 0)
            if noise_ratio > 0.3:
                suggestions.append(f"噪声点比例过高（{noise_ratio:.1%}），建议调大 eps 参数。")
            elif noise_ratio > 0.1:
                suggestions.append(f"噪声点比例适中（{noise_ratio:.1%}），可能是正常的离群值。")

            n_clusters_found = len([k for k in cluster_sizes.keys() if k != -1])
            if n_clusters_found == 1:
                suggestions.append("只找到 1 个聚类，数据可能无聚类结构，或 eps 参数过大。")
            elif n_clusters_found > 10:
                suggestions.append(f"找到过多聚类（{n_clusters_found} 个），eps 参数可能过小。")

        return suggestions

    def _suggest_time_series(
        self,
        finding: str,
        level: str,
        ctx: Dict[str, Any]
    ) -> List[str]:
        """时序分析建议"""
        suggestions = []

        trend_direction = ctx.get("trend_direction", "unknown")
        seasonal_significant = ctx.get("seasonal_significant", False)
        period = ctx.get("period", None)
        residual_random = ctx.get("residual_random", False)

        # 趋势建议
        if trend_direction == "increasing":
            suggestions.append("整体呈显著上升趋势，适合进行增长预测。")
        elif trend_direction == "decreasing":
            suggestions.append("整体呈显著下降趋势，需关注下降原因。")
        elif trend_direction == "stable":
            suggestions.append("无明显趋势，数据相对稳定。")

        # 季节性建议
        if seasonal_significant:
            suggestions.append(f"存在显著的周期性波动，周期 = {period}，可做季节性预测。")
        else:
            suggestions.append("未检测到显著的季节性模式。")

        # 残差建议
        if residual_random:
            suggestions.append("残差呈随机分布，趋势和季节性已充分提取，分解效果良好。")
        else:
            suggestions.append("残差中仍有未捕获的模式，考虑使用 ARIMA 等更高级的时序模型。")

        # 波动性建议
        volatility = ctx.get("volatility", "normal")
        if volatility in ("increasing", "high"):
            suggestions.append("近期波动加大，不确定性增加，建议加强风险管控。")

        return suggestions

    # ==================== 分析模块: 统计检验 ====================

    def add_normality_test(
        self,
        columns: Optional[List[str]] = None,
        alpha: float = 0.05,
        method: str = "auto",
    ) -> "DeepAnalyzer":
        """
        正态性检验

        Args:
            columns: 待检验列 (None=所有数值列)
            alpha: 显著性水平
            method: 检验方法 ("auto" / "shapiro" / "kstest" / "both")

        Returns:
            self (链式调用)
        """
        lines = []
        lines.append("## 1. 正态性检验\n")

        numeric_cols, _ = self._auto_detect_columns()

        if columns is None:
            columns = numeric_cols
        else:
            columns = [c for c in columns if c in self.df.columns]

        if not columns:
            lines.append("无数值列可检验。")
            self.sections.append("\n".join(lines))
            return self

        results = []
        all_data = []

        # 收集数据和检验结果
        for col in columns:
            data = self.df[col].dropna().values
            if len(data) < 3:
                results.append({
                    "column": col,
                    "sample_size": len(data),
                    "method": "样本量不足",
                    "statistic": None,
                    "p_value": None,
                    "is_normal": False,
                })
                continue

            # 选择检验方法
            if method == "auto":
                if len(data) < 5000:
                    use_method = "shapiro"
                else:
                    use_method = "kstest"
            else:
                use_method = method

            # 检验
            if use_method in ["shapiro", "both"]:
                stat, p = shapiro(data)
                results.append({
                    "column": col,
                    "sample_size": len(data),
                    "method": "Shapiro-Wilk",
                    "statistic": stat,
                    "p_value": p,
                    "is_normal": p >= alpha,
                })
                all_data.append((col, data))

            if use_method in ["kstest", "both"]:
                stat, p = kstest(data, 'norm')
                if use_method != "both":
                    results.append({
                        "column": col,
                        "sample_size": len(data),
                        "method": "Kolmogorov-Smirnov",
                        "statistic": stat,
                        "p_value": p,
                        "is_normal": p >= alpha,
                    })
                if use_method != "both":
                    all_data.append((col, data))

        # Markdown 表格
        lines.append("### 检验结果\n")
        header = "| 列名 | 样本量 | 方法 | 统计量 | p值 | 是否正态 |"
        sep = "|------|--------|------|--------|-----|----------|"
        lines.append(header)
        lines.append(sep)

        for r in results:
            p_str = f"{r['p_value']:.4f}" if r['p_value'] is not None else "-"
            stat_str = f"{r['statistic']:.4f}" if r['statistic'] is not None else "-"
            normal_str = "[OK] 是" if r['is_normal'] else "[X] 否"
            lines.append(f"| {r['column']} | {r['sample_size']} | {r['method']} | {stat_str} | {p_str} | {normal_str} |")

        # QQ 图和直方图
        if all_data:
            # 使用 len(all_data) 行，每行 2 列（直方图+QQ图），更简洁可靠
            fig, axes = plt.subplots(len(all_data), 2, figsize=(10, len(all_data) * 4))
            if len(all_data) == 1:
                axes = np.array([axes])

            for idx, (col, data) in enumerate(all_data):
                ax_hist = axes[idx, 0]
                ax_qq = axes[idx, 1]

                # 直方图
                ax_hist.hist(data, bins=30, edgecolor='black', alpha=0.7)
                ax_hist.set_title(f'{col} - 直方图', fontsize=10)
                ax_hist.set_xlabel('值', fontsize=8)
                ax_hist.set_ylabel('频次', fontsize=8)

                # QQ 图
                sm.qqplot(data, line='45', fit=True, ax=ax_qq)
                ax_qq.set_title(f'{col} - QQ图', fontsize=10)
                ax_qq.tick_params(labelsize=8)

            plt.tight_layout()
            chart_path = self._save_figure(fig, f"normality_test_{'_'.join(columns[:3])}_{self._get_timestamp()}")
            lines.append(f"\n### 可视化\n")
            lines.append(f"![正态性检验]({os.path.relpath(chart_path)})\n")

        # 生成建议
        for r in results:
            if r['is_normal']:
                ctx = {"is_normal": True, "sample_size": r['sample_size']}
            else:
                ctx = {"is_normal": False, "sample_size": r['sample_size']}

            suggestions = self._generate_suggestions(
                "normality_test",
                f"{r['column']} {'符合' if r['is_normal'] else '不符合'}正态分布",
                "info" if r['is_normal'] else "warning",
                ctx
            )

            self.all_suggestions.append({
                "analysis": f"正态性检验: {r['column']}",
                "finding": f"{r['column']} {'符合' if r['is_normal'] else '不符合'}正态分布 (p={r['p_value']:.4f})" if r['p_value'] else f"{r['column']} 样本量不足",
                "level": "info" if r['is_normal'] else "warning",
                "suggestions": suggestions,
            })

        self.sections.append("\n".join(lines))
        return self

    def add_t_test(
        self,
        value_col: Optional[str] = None,
        group_col: Optional[str] = None,
        alpha: float = 0.05,
        equal_var: bool = False,
    ) -> "DeepAnalyzer":
        """
        独立样本 t 检验

        Args:
            value_col: 数值列 (None=自动选第一个)
            group_col: 分类列 (None=自动选第一个二分类列)
            alpha: 显著性水平
            equal_var: 是否假设方差齐 (False=使用 Welch 校正)

        Returns:
            self
        """
        lines = []
        lines.append("## 2. 独立样本 t 检验\n")

        numeric_cols, categorical_cols = self._auto_detect_columns()

        # 自动选择列
        if value_col is None:
            value_col = numeric_cols[0] if numeric_cols else None

        if group_col is None:
            for col in categorical_cols:
                if self.df[col].nunique() == 2:
                    group_col = col
                    break

        # 检查列存在性
        if value_col not in self.df.columns:
            lines.append(f"[X] 数值列 '{value_col}' 不存在。")
            self.sections.append("\n".join(lines))
            return self

        if group_col not in self.df.columns:
            lines.append(f"[X] 分类列 '{group_col}' 不存在。")
            self.sections.append("\n".join(lines))
            return self

        # 检查分组数
        groups = self.df[group_col].unique()
        if len(groups) != 2:
            lines.append(f"[X] '{group_col}' 必须恰好有 2 个唯一值，实际有 {len(groups)} 个。建议使用 ANOVA。")
            self.sections.append("\n".join(lines))
            return self

        # 获取两组数据
        group1_name, group2_name = groups[0], groups[1]
        group1_data = self.df[self.df[group_col] == group1_name][value_col].dropna().values
        group2_data = self.df[self.df[group_col] == group2_name][value_col].dropna().values

        if len(group1_data) < 3 or len(group2_data) < 3:
            lines.append(f"[X] 某组数据量不足（需要至少3个样本）。")
            self.sections.append("\n".join(lines))
            return self

        # 正态性检查
        norm1 = self._check_normality(group1_data, alpha)
        norm2 = self._check_normality(group2_data, alpha)
        non_normal_warning = not (norm1['is_normal'] and norm2['is_normal'])

        # 方差齐性检查 (Levene 检验)
        levene_stat, levene_p = stats.levene(group1_data, group2_data)
        equal_var_warning = levene_p < alpha  # 方差不齐时才设为 True

        # t 检验
        t_stat, p_value = stats.ttest_ind(group1_data, group2_data, equal_var=equal_var)

        # 效应量
        cohens_d = self._effect_size_cohen_d(group1_data, group2_data)

        # Markdown 输出
        lines.append(f"### {value_col} ~ {group_col}\n")
        lines.append(f"- **组别**: {group1_name} (n={len(group1_data)}) vs {group2_name} (n={len(group2_data)})")
        lines.append(f"- **均值**: {np.mean(group1_data):.2f} vs {np.mean(group2_data):.2f}")
        lines.append(f"- **标准差**: {np.std(group1_data):.2f} vs {np.std(group2_data):.2f}")
        lines.append(f"- **t 统计量**: {t_stat:.4f}")
        lines.append(f"- **p 值**: {p_value:.4f}")
        lines.append(f"- **效应量 (Cohen's d)**: {cohens_d:.4f}")

        if non_normal_warning:
            lines.append(f"- [!] **警告**: 数据不满足正态性假设，结果可能不可靠")

        if p_value < alpha:
            lines.append(f"\n**结论**: 两组差异显著（p < {alpha}），拒绝原假设。")
        else:
            lines.append(f"\n**结论**: 两组差异不显著（p >= {alpha}），不能拒绝原假设。")

        # 图表
        fig, axes = plt.subplots(1, 2, figsize=self.figsize)

        # 箱线图
        data_to_plot = [group1_data, group2_data]
        bp = axes[0].boxplot(data_to_plot, labels=[str(group1_name), str(group2_name)], patch_artist=True)
        for patch, color in zip(bp['boxes'], sns.color_palette()[:2]):
            patch.set_facecolor(color)
        axes[0].set_title(f'箱线图: {value_col} by {group_col}', fontsize=10)
        axes[0].set_ylabel(value_col, fontsize=8)
        axes[0].tick_params(labelsize=8)

        # KDE 图
        from scipy.stats import gaussian_kde
        kde1 = gaussian_kde(group1_data)
        kde2 = gaussian_kde(group2_data)
        x_range = np.linspace(min(np.min(group1_data), np.min(group2_data)),
                               max(np.max(group1_data), np.max(group2_data)), 200)
        axes[1].plot(x_range, kde1(x_range), label=str(group1_name), alpha=0.7)
        axes[1].plot(x_range, kde2(x_range), label=str(group2_name), alpha=0.7)
        axes[1].set_title(f'分布密度: {value_col} by {group_col}', fontsize=10)
        axes[1].set_xlabel(value_col, fontsize=8)
        axes[1].set_ylabel('密度', fontsize=8)
        axes[1].legend(fontsize=8)
        axes[1].tick_params(labelsize=8)

        plt.tight_layout()
        chart_path = self._save_figure(fig, f"ttest_{value_col}_{group_col}_{self._get_timestamp()}")
        lines.append(f"\n### 可视化\n")
        lines.append(f"![t检验]({os.path.relpath(chart_path)})\n")

        # 生成建议
        finding = f"{group1_name} vs {group2_name}: 均值={np.mean(group1_data):.2f} vs {np.mean(group2_data):.2f}, p={p_value:.4f}"
        level = "significant" if p_value < alpha else "info"

        ctx = {
            "p_value": p_value,
            "effect_size": cohens_d,
            "non_normal_warning": non_normal_warning,
            "equal_var_warning": equal_var_warning,
            "sample_size": len(group1_data) + len(group2_data),
        }

        suggestions = self._generate_suggestions("t_test", finding, level, ctx)

        self.all_suggestions.append({
            "analysis": f"t检验: {value_col} ~ {group_col}",
            "finding": finding,
            "level": level,
            "suggestions": suggestions,
        })

        self.sections.append("\n".join(lines))
        return self

    def add_anova(
        self,
        value_col: Optional[str] = None,
        group_col: Optional[str] = None,
        alpha: float = 0.05,
        post_hoc: Optional[str] = "tukey",
    ) -> "DeepAnalyzer":
        """
        单因素方差分析

        Args:
            value_col: 数值列 (None=自动选第一个)
            group_col: 分类列 (None=自动选第一个多分类列)
            alpha: 显著性水平
            post_hoc: 事后检验方法 ("tukey" / "bonferroni" / None)

        Returns:
            self
        """
        lines = []
        lines.append("## 3. 单因素方差分析 (ANOVA)\n")

        numeric_cols, categorical_cols = self._auto_detect_columns()

        # 自动选择列
        if value_col is None:
            value_col = numeric_cols[0] if numeric_cols else None

        if group_col is None:
            for col in categorical_cols:
                if self.df[col].nunique() >= 3:
                    group_col = col
                    break

        # 检查列存在性
        if value_col not in self.df.columns:
            lines.append(f"[X] 数值列 '{value_col}' 不存在。")
            self.sections.append("\n".join(lines))
            return self

        if group_col not in self.df.columns:
            lines.append(f"[X] 分类列 '{group_col}' 不存在。")
            self.sections.append("\n".join(lines))
            return self

        # 检查分组数
        groups = self.df[group_col].unique()
        if len(groups) < 3:
            lines.append(f"[X] '{group_col}' 需要 >= 3 个唯一值，实际有 {len(groups)} 个。建议使用 t 检验。")
            self.sections.append("\n".join(lines))
            return self

        # 准备数据
        group_data = []
        group_names = []
        group_stats = []

        for g in groups:
            data = self.df[self.df[group_col] == g][value_col].dropna().values
            if len(data) >= 2:
                group_data.append(data)
                group_names.append(str(g))
                group_stats.append({
                    "name": g,
                    "n": len(data),
                    "mean": np.mean(data),
                    "std": np.std(data),
                })

        if len(group_data) < 2:
            lines.append(f"[X] 有效分组不足（至少需要2组）。")
            self.sections.append("\n".join(lines))
            return self

        # 方差齐性检验 (Levene's test)
        levene_stat, levene_p = stats.levene(*group_data)
        equal_var = levene_p >= alpha

        # ANOVA
        f_stat, p_value = f_oneway(*group_data)

        # 效应量
        df_between = len(group_data) - 1
        df_within = sum(len(g) - 1 for g in group_data)
        eta_squared = self._effect_size_eta_squared(f_stat, df_between, df_within)

        # Markdown 输出
        lines.append(f"### {value_col} ~ {group_col}\n")
        lines.append(f"- **分组数**: {len(group_data)}")
        lines.append(f"- **总样本量**: {sum(len(g) for g in group_data)}")
        lines.append(f"- **F 统计量**: {f_stat:.4f}")
        lines.append(f"- **p 值**: {p_value:.4f}")
        lines.append(f"- **效应量 (η²)**: {eta_squared:.4f}")
        lines.append(f"- **方差齐性**: Levene 检验 p={levene_p:.4f} {'[OK] 齐性' if equal_var else '[X] 不齐'}")

        lines.append(f"\n**各组统计**:")
        for s in group_stats:
            lines.append(f"  - {s['name']}: n={s['n']}, 均值={s['mean']:.2f}, 标准差={s['std']:.2f}")

        if p_value < alpha:
            lines.append(f"\n**结论**: 组间差异显著（p < {alpha}），拒绝原假设。")
        else:
            lines.append(f"\n**结论**: 组间差异不显著（p >= {alpha}），不能拒绝原假设。")

        # 事后检验 (分组数过多时跳过，避免 C(n,2) 组合爆炸)
        post_hoc_results = None
        MAX_POST_HOC_GROUPS = 20
        if post_hoc and p_value < alpha:
            if len(group_data) > MAX_POST_HOC_GROUPS:
                lines.append(f"\n**事后检验**: 分组数 ({len(group_data)}) 超过安全阈值 ({MAX_POST_HOC_GROUPS})，跳过事后检验以避免计算量爆炸。")
            else:
                lines.append(f"\n**事后检验 ({post_hoc.upper()})**:\n")

                # 展平数据
                all_values = []
                all_groups = []
                for i, g in enumerate(group_data):
                    all_values.extend(g)
                    all_groups.extend([group_names[i]] * len(g))

                if post_hoc == "tukey":
                    tukey = pairwise_tukeyhsd(all_values, all_groups)
                    post_hoc_results = tukey

                    # 使用 summary() 方法，避免依赖私有属性
                    lines.append("```")
                    lines.append(str(tukey.summary()))
                    lines.append("```")
                elif post_hoc == "bonferroni":
                    lines.append("[!] 警告：Bonferroni 事后检验暂未实现，已回退到 Tukey 检验。")
                    tukey = pairwise_tukeyhsd(all_values, all_groups)
                    post_hoc_results = tukey

                lines.append("```")
                lines.append(str(tukey.summary()))
                lines.append("```")

        # 图表
        fig, axes = plt.subplots(1, 2, figsize=self.figsize)

        # 箱线图
        bp = axes[0].boxplot(group_data, labels=group_names, patch_artist=True)
        for patch, color in zip(bp['boxes'], sns.color_palette()[:len(group_data)]):
            patch.set_facecolor(color)
        axes[0].set_title(f'箱线图: {value_col} by {group_col}', fontsize=10)
        axes[0].set_ylabel(value_col, fontsize=8)
        axes[0].tick_params(labelsize=8)
        plt.setp(axes[0].xaxis.get_majorticklabels(), rotation=45, ha='right')

        # 均值折线图 + 误差棒
        means = [s['mean'] for s in group_stats]
        stds = [s['std'] for s in group_stats]
        x_pos = np.arange(len(group_stats))
        axes[1].errorbar(x_pos, means, yerr=stds, fmt='o-', capsize=5, capthick=2)
        axes[1].set_xticks(x_pos)
        axes[1].set_xticklabels(group_names)
        axes[1].set_title(f'均值±标准差: {value_col} by {group_col}', fontsize=10)
        axes[1].set_ylabel(value_col, fontsize=8)
        axes[1].tick_params(labelsize=8)
        plt.setp(axes[1].xaxis.get_majorticklabels(), rotation=45, ha='right')

        plt.tight_layout()
        chart_path = self._save_figure(fig, f"anova_{value_col}_{group_col}_{self._get_timestamp()}")
        lines.append(f"\n### 可视化\n")
        lines.append(f"![ANOVA]({os.path.relpath(chart_path)})\n")

        # 生成建议
        finding = f"F={f_stat:.4f}, p={p_value:.4f}, η²={eta_squared:.4f}"
        level = "significant" if p_value < alpha else "info"

        ctx = {
            "p_value": p_value,
            "effect_size": eta_squared,
            "equal_var_warning": not equal_var,
            "sample_size": sum(len(g) for g in group_data),
        }

        suggestions = self._generate_suggestions("anova", finding, level, ctx)

        self.all_suggestions.append({
            "analysis": f"ANOVA: {value_col} ~ {group_col}",
            "finding": finding,
            "level": level,
            "suggestions": suggestions,
        })

        self.sections.append("\n".join(lines))
        return self

    def add_chi_square(
        self,
        col1: Optional[str] = None,
        col2: Optional[str] = None,
        alpha: float = 0.05,
    ) -> "DeepAnalyzer":
        """
        卡方独立性检验

        Args:
            col1: 分类列1 (None=自动选第一个)
            col2: 分类列2 (None=自动选第二个)
            alpha: 显著性水平

        Returns:
            self
        """
        lines = []
        lines.append("## 4. 卡方独立性检验\n")

        _, categorical_cols = self._auto_detect_columns()

        # 自动选择列
        if col1 is None:
            col1 = categorical_cols[0] if len(categorical_cols) >= 1 else None

        if col2 is None:
            col2 = categorical_cols[1] if len(categorical_cols) >= 2 else None

        # 检查列存在性
        if col1 not in self.df.columns:
            lines.append(f"[X] 分类列 '{col1}' 不存在。")
            self.sections.append("\n".join(lines))
            return self

        if col2 not in self.df.columns:
            lines.append(f"[X] 分类列 '{col2}' 不存在。")
            self.sections.append("\n".join(lines))
            return self

        # 交叉表 (维度过大时跳过，避免计算爆炸)
        contingency = pd.crosstab(self.df[col1], self.df[col2])
        row_count, col_count = contingency.shape

        MAX_CROSSTAB_DIM = 100
        if row_count > MAX_CROSSTAB_DIM or col_count > MAX_CROSSTAB_DIM:
            lines.append(f"[X] 交叉表维度 ({row_count}x{col_count}) 过大（阈值 {MAX_CROSSTAB_DIM}x{MAX_CROSSTAB_DIM}），跳过卡方检验。建议选择唯一值较少的列。")
            self.sections.append("\n".join(lines))
            return self

        if row_count < 2 or col_count < 2:
            lines.append(f"[X] 交叉表维度不足（需要至少 2x2）。")
            self.sections.append("\n".join(lines))
            return self

        # 卡方检验
        chi2, p_value, dof, expected = stats.chi2_contingency(contingency)

        # 效应量 (Cramér's V)
        cramers_v = self._cramers_v(chi2, contingency.sum().sum(), min(row_count - 1, col_count - 1))

        # 期望频次检查
        expected_freq_warning = (expected < 5).sum() > 0

        # 标准化残差
        observed = contingency.values
        residuals = (observed - expected) / np.sqrt(expected)
        max_residual = np.max(np.abs(residuals))

        # Markdown 输出
        lines.append(f"### {col1} × {col2}\n")
        lines.append(f"- **卡方统计量**: {chi2:.4f}")
        lines.append(f"- **p 值**: {p_value:.4f}")
        lines.append(f"- **自由度**: {dof}")
        lines.append(f"- **效应量 (Cramér's V)**: {cramers_v:.4f}")

        if expected_freq_warning:
            lines.append(f"- [!] **警告**: 存在 {(expected < 5).sum()} 个期望频次 < 5 的单元格")

        lines.append(f"\n**交叉表 (观测频次)**:")
        # 使用 str() 输出 DataFrame，避免 tabulate 依赖
        lines.append(str(contingency))

        if p_value < alpha:
            lines.append(f"\n**结论**: 两个变量存在显著关联（p < {alpha}），拒绝独立性假设。")
        else:
            lines.append(f"\n**结论**: 两个变量相互独立（p >= {alpha}），不能拒绝独立性假设。")

        # 图表
        fig, axes = plt.subplots(1, 2, figsize=self.figsize)

        # 堆叠条形图（百分比）
        contingency_pct = contingency.div(contingency.sum(axis=1), axis=0)
        contingency_pct.plot(kind='bar', stacked=True, ax=axes[0], colormap=self.palette)
        axes[0].set_title(f'堆叠条形图: {col1} by {col2} (%)', fontsize=10)
        axes[0].set_ylabel('比例', fontsize=8)
        axes[0].tick_params(labelsize=8)
        axes[0].legend(title=col2, fontsize=8, bbox_to_anchor=(1.05, 1), loc='upper left')
        plt.setp(axes[0].xaxis.get_majorticklabels(), rotation=45, ha='right')

        # 热力图
        sns.heatmap(contingency, annot=True, fmt='d', cmap='YlOrRd', ax=axes[1], cbar_kws={'label': '频次'})
        axes[1].set_title(f'热力图: {col1} × {col2}', fontsize=10)
        axes[1].tick_params(labelsize=8)
        axes[1].set_xlabel(col2, fontsize=9)
        axes[1].set_ylabel(col1, fontsize=9)

        plt.tight_layout()
        chart_path = self._save_figure(fig, f"chisquare_{col1}_{col2}_{self._get_timestamp()}")
        lines.append(f"\n### 可视化\n")
        lines.append(f"![卡方检验]({os.path.relpath(chart_path)})\n")

        # 生成建议
        finding = f"χ²={chi2:.4f}, p={p_value:.4f}, V={cramers_v:.4f}"
        level = "significant" if p_value < alpha else "info"

        ctx = {
            "p_value": p_value,
            "effect_size": cramers_v,
            "expected_freq_warning": expected_freq_warning,
            "max_residual": max_residual,
        }

        suggestions = self._generate_suggestions("chi_square", finding, level, ctx)

        self.all_suggestions.append({
            "analysis": f"卡方检验: {col1} × {col2}",
            "finding": finding,
            "level": level,
            "suggestions": suggestions,
        })

        self.sections.append("\n".join(lines))
        return self

    # ==================== 分析模块: 回归分析 ====================

    def add_linear_regression(
        self,
        target: str,
        features: Optional[List[str]] = None,
        alpha: float = 0.05,
        test_size: float = 0.2,
        random_state: int = 42,
    ) -> "DeepAnalyzer":
        """
        线性回归分析

        Args:
            target: 目标变量（数值列）
            features: 特征列 (None=所有其他数值列)
            alpha: 显著性水平
            test_size: 测试集比例
            random_state: 随机种子

        Returns:
            self
        """
        lines = []
        lines.append("## 5. 线性回归分析\n")

        # 检查目标列
        if target not in self.df.columns:
            lines.append(f"[X] 目标列 '{target}' 不存在。")
            self.sections.append("\n".join(lines))
            return self

        if target not in self.df.select_dtypes(include='number').columns:
            lines.append(f"[X] 目标列 '{target}' 不是数值列。")
            self.sections.append("\n".join(lines))
            return self

        # 自动选择特征
        numeric_cols = list(self.df.select_dtypes(include='number').columns)
        if features is None:
            features = [c for c in numeric_cols if c != target]
        else:
            features = [c for c in features if c in numeric_cols and c != target]

        if not features:
            lines.append(f"[X] 无可用特征列。")
            self.sections.append("\n".join(lines))
            return self

        # 准备数据（删除缺失值）
        data = self.df[[target] + features].dropna()

        if len(data) < 30:
            lines.append(f"[X] 有效数据量不足（需要至少30行）。")
            self.sections.append("\n".join(lines))
            return self

        # 划分训练/测试集
        X = data[features]
        y = data[target]
        X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=test_size, random_state=random_state)

        # 添加常数项
        X_train_const = sm.add_constant(X_train)
        X_test_const = sm.add_constant(X_test)

        # 拟合 OLS 模型
        try:
            model = sm.OLS(y_train, X_train_const).fit()
        except Exception as e:
            lines.append(f"[X] 模型拟合失败: {e}")
            self.sections.append("\n".join(lines))
            return self

        # 预测
        y_train_pred = model.predict(X_train_const)
        y_test_pred = model.predict(X_test_const)

        # VIF 计算
        vif_data = []
        for i, feature in enumerate(features):
            vif = variance_inflation_factor(X_train_const.values, i + 1)  # +1 跳过常数项
            vif_data.append({'feature': feature, 'VIF': vif})

        vif_df = pd.DataFrame(vif_data)
        vif_max = vif_df['VIF'].max()

        # 残差正态性检查
        residuals = model.resid
        residual_norm = self._check_normality(residuals, alpha)

        # Markdown 输出
        lines.append(f"### 目标: {target}\n")
        lines.append(f"- **特征数**: {len(features)}")
        lines.append(f"- **训练集**: {len(X_train)} 行, 测试集: {len(X_test)} 行")
        lines.append(f"- **R²**: {model.rsquared:.4f}")
        lines.append(f"- **调整 R²**: {model.rsquared_adj:.4f}")
        lines.append(f"- **F 统计量**: {model.fvalue:.4f}")
        lines.append(f"- **F 检验 p值**: {model.f_pvalue:.4f}")
        lines.append(f"- **最大 VIF**: {vif_max:.2f}")
        lines.append(f"- **残差正态性**: {residual_norm['method']} p={residual_norm['p_value']:.4f} {'[OK]' if residual_norm['is_normal'] else '[X]'}")

        lines.append(f"\n**回归系数**:")
        coef_df = pd.DataFrame({
            '系数': model.params,
            '标准误': model.bse,
            't值': model.tvalues,
            'p值': model.pvalues,
        })
        coef_df['显著性'] = coef_df['p值'].apply(lambda p: '[OK] 显著' if p < alpha else '[X] 不显著')
        lines.append(str(coef_df))

        # 显著特征
        significant_features = [feat for feat in features if model.pvalues.get(feat, 1) < alpha]

        if model.f_pvalue < alpha:
            conclusion = f"\n**结论**: 模型整体显著（p < {alpha}），R²={model.rsquared:.3f}。"
        else:
            conclusion = f"\n**结论**: 模型整体不显著（p >= {alpha}）。"

        # v3.0: R² 低解释力警告
        if model.rsquared < 0.1:
            conclusion += f"\n\n[!!] **警告**: R²={model.rsquared:.3f} < 0.1，模型解释力极低，结果可能无意义。建议检查目标变量选择是否合理，或考虑非线性模型。"
        elif model.rsquared < 0.3:
            conclusion += f"\n\n[!] **注意**: R²={model.rsquared:.3f} < 0.3，模型解释力较低，仅能解释目标变量较小比例的变异。"

        # v3.0: VIF 共线性警告
        high_vif_cols = vif_df[vif_df['VIF'] > 10]['feature'].tolist()
        if high_vif_cols:
            conclusion += f"\n\n[!] **共线性警告**: {', '.join(high_vif_cols)} 的 VIF > 10，存在严重多重共线性，回归系数不可靠。"

        lines.append(conclusion)

        # 图表
        fig, axes = plt.subplots(2, 2, figsize=(12, 10))

        # 实际值 vs 预测值
        axes[0, 0].scatter(y_test, y_test_pred, alpha=0.6)
        min_val, max_val = min(y_test.min(), y_test_pred.min()), max(y_test.max(), y_test_pred.max())
        axes[0, 0].plot([min_val, max_val], [min_val, max_val], 'r--', lw=2)
        axes[0, 0].set_xlabel('实际值', fontsize=9)
        axes[0, 0].set_ylabel('预测值', fontsize=9)
        axes[0, 0].set_title('实际值 vs 预测值 (测试集)', fontsize=10)
        axes[0, 0].tick_params(labelsize=8)

        # 残差直方图
        axes[0, 1].hist(residuals, bins=30, edgecolor='black', alpha=0.7)
        axes[0, 1].axvline(0, color='red', linestyle='--', lw=2)
        axes[0, 1].set_xlabel('残差', fontsize=9)
        axes[0, 1].set_ylabel('频次', fontsize=9)
        axes[0, 1].set_title('残差分布', fontsize=10)
        axes[0, 1].tick_params(labelsize=8)

        # QQ 图
        sm.qqplot(residuals, line='45', fit=True, ax=axes[1, 0])
        axes[1, 0].set_title('残差 QQ 图', fontsize=10)
        axes[1, 0].tick_params(labelsize=8)

        # 系数重要性图
        coef_importance = model.params[1:]  # 排除常数项
        p_values = model.pvalues[1:]
        colors = ['green' if p < alpha else 'gray' for p in p_values]
        y_pos = np.arange(len(features))
        axes[1, 1].barh(y_pos, coef_importance, color=colors, alpha=0.7)
        axes[1, 1].set_yticks(y_pos)
        axes[1, 1].set_yticklabels(features)
        axes[1, 1].set_xlabel('系数值', fontsize=9)
        axes[1, 1].set_title(f'系数重要性 (绿色=显著 p<{alpha})', fontsize=10)
        axes[1, 1].axvline(0, color='black', linestyle='-', lw=1)
        axes[1, 1].tick_params(labelsize=8)

        plt.tight_layout()
        chart_path = self._save_figure(fig, f"linear_regression_{target}_{self._get_timestamp()}")
        lines.append(f"\n### 可视化\n")
        lines.append(f"![线性回归]({os.path.relpath(chart_path)})\n")

        # 生成建议
        finding = f"R²={model.rsquared:.3f}, F={model.fvalue:.2f}, p={model.f_pvalue:.4f}"
        level = "significant" if model.f_pvalue < alpha else "info"

        ctx = {
            "r_squared": model.rsquared,
            "vif_max": vif_max,
            "residual_non_normal": not residual_norm['is_normal'],
            "significant_features": significant_features,
        }

        suggestions = self._generate_suggestions("linear_regression", finding, level, ctx)

        self.all_suggestions.append({
            "analysis": f"线性回归: {target} ~ {', '.join(features)}",
            "finding": finding,
            "level": level,
            "suggestions": suggestions,
        })

        self.sections.append("\n".join(lines))
        return self

    def add_logistic_regression(
        self,
        target: str,
        features: Optional[List[str]] = None,
        alpha: float = 0.05,
        test_size: float = 0.2,
        threshold: float = 0.5,
        random_state: int = 42,
    ) -> "DeepAnalyzer":
        """
        逻辑回归分析

        Args:
            target: 目标变量（二分类列）
            features: 特征列 (None=所有其他数值列)
            alpha: 显著性水平
            test_size: 测试集比例
            threshold: 分类阈值
            random_state: 随机种子

        Returns:
            self
        """
        lines = []
        lines.append("## 6. 逻辑回归分析\n")

        # 检查目标列
        if target not in self.df.columns:
            lines.append(f"[X] 目标列 '{target}' 不存在。")
            self.sections.append("\n".join(lines))
            return self

        # 检查目标是否为二分类
        unique_vals = self.df[target].dropna().unique()
        if len(unique_vals) != 2:
            lines.append(f"[X] 目标列 '{target}' 需要2个唯一值，实际有 {len(unique_vals)} 个。")
            self.sections.append("\n".join(lines))
            return self

        # 映射为 0/1
        target_map = {unique_vals[0]: 0, unique_vals[1]: 1}
        y = self.df[target].map(target_map)

        # 自动选择特征
        numeric_cols = list(self.df.select_dtypes(include='number').columns)
        if features is None:
            features = [c for c in numeric_cols if c != target]
        else:
            features = [c for c in features if c in numeric_cols and c != target]

        if not features:
            lines.append(f"[X] 无可用特征列。")
            self.sections.append("\n".join(lines))
            return self

        # 准备数据
        X = self.df[features].copy()
        data = pd.concat([X, y], axis=1).dropna()

        if len(data) < 30:
            lines.append(f"[X] 有效数据量不足（需要至少30行）。")
            self.sections.append("\n".join(lines))
            return self

        X_clean = data[features]
        y_clean = data[target]

        # 划分训练/测试集
        X_train, X_test, y_train, y_test = train_test_split(
            X_clean, y_clean, test_size=test_size, random_state=random_state, stratify=y_clean
        )

        # 拟合模型 - 使用 statsmodels Logit 以获取 p 值
        try:
            # 先用 sklearn 拟合获取初始系数（用于后续预测）
            sklearn_model = LogisticRegression(random_state=random_state, max_iter=1000)
            sklearn_model.fit(X_train, y_train)

            # 用 statsmodels Logit 获取统计信息（p 值等）
            X_train_const = sm.add_constant(X_train)
            sm_model = logit(y_train, X_train_const).fit(disp=0)

            # 预测概率（用 sklearn 模型保持一致性）
            y_train_pred_proba = sklearn_model.predict_proba(X_train)[:, 1]
            y_test_pred_proba = sklearn_model.predict_proba(X_test)[:, 1]
            y_train_pred = (y_train_pred_proba >= threshold).astype(int)
            y_test_pred = (y_test_pred_proba >= threshold).astype(int)

            # 获取统计信息
            odds_ratios = np.exp(sm_model.params[1:])  # 排除常数项
            p_values = sm_model.pvalues[1:]  # 排除常数项
            significant_features = [feat for feat, p in zip(features, p_values) if p < alpha]
        except Exception as e:
            lines.append(f"[X] 模型拟合失败: {e}")
            self.sections.append("\n".join(lines))
            return self

        # ROC 和 AUC
        fpr, tpr, _ = roc_curve(y_test, y_test_pred_proba)
        roc_auc = auc(fpr, tpr)

        # 混淆矩阵
        cm = confusion_matrix(y_test, y_test_pred)
        tn, fp, fn, tp = cm.ravel()

        # 分类报告
        class_report = classification_report(y_test, y_test_pred, output_dict=True)

        # Markdown 输出
        lines.append(f"### 目标: {target} ({unique_vals[0]}={target_map[unique_vals[0]]}, {unique_vals[1]}={target_map[unique_vals[1]]})\n")
        lines.append(f"- **特征数**: {len(features)}")
        lines.append(f"- **训练集**: {len(X_train)} 行, 测试集: {len(X_test)} 行")
        lines.append(f"- **AUC**: {roc_auc:.4f}")
        lines.append(f"- **准确率 (测试集)**: {class_report['accuracy']:.4f}")
        lines.append(f"- **召回率 (正类)**: {class_report['1']['recall']:.4f}")
        lines.append(f"- **精确率 (正类)**: {class_report['1']['precision']:.4f}")
        lines.append(f"- **F1 分数 (正类)**: {class_report['1']['f1-score']:.4f}")

        lines.append(f"\n**混淆矩阵**:")
        lines.append(f"| | 预测0 | 预测1 |")
        lines.append(f"|---|-------|-------|")
        lines.append(f"| 实际0 | {tn} | {fp} |")
        lines.append(f"| 实际1 | {fn} | {tp} |")

        lines.append(f"\n**Odds Ratio (含 p 值)**:")
        or_df = pd.DataFrame({
            '特征': features,
            '系数': sm_model.params[1:],
            'Odds Ratio': odds_ratios,
            'p值': p_values,
            '显著性': ['[OK] 显著' if p < alpha else '[X] 不显著' for p in p_values],
        })
        lines.append(str(or_df))

        if roc_auc > 0.7:
            lines.append(f"\n**结论**: 模型分类能力良好（AUC = {roc_auc:.3f}）。")
        else:
            lines.append(f"\n**结论**: 模型分类能力较弱（AUC = {roc_auc:.3f}），建议优化特征。")

        # 图表
        fig, axes = plt.subplots(1, 2, figsize=self.figsize)

        # ROC 曲线
        axes[0].plot(fpr, tpr, color='darkorange', lw=2, label=f'ROC曲线 (AUC = {roc_auc:.3f})')
        axes[0].plot([0, 1], [0, 1], color='navy', lw=2, linestyle='--')
        axes[0].set_xlim([0.0, 1.0])
        axes[0].set_ylim([0.0, 1.05])
        axes[0].set_xlabel('假阳性率', fontsize=9)
        axes[0].set_ylabel('真阳性率', fontsize=9)
        axes[0].set_title('ROC 曲线', fontsize=10)
        axes[0].legend(loc="lower right", fontsize=8)
        axes[0].tick_params(labelsize=8)

        # 混淆矩阵热力图
        sns.heatmap(cm, annot=True, fmt='d', cmap='Blues', ax=axes[1],
                    xticklabels=['预测0', '预测1'], yticklabels=['实际0', '实际1'])
        axes[1].set_title('混淆矩阵', fontsize=10)
        axes[1].set_xlabel('预测类别', fontsize=9)
        axes[1].set_ylabel('实际类别', fontsize=9)
        axes[1].tick_params(labelsize=8)

        plt.tight_layout()
        chart_path = self._save_figure(fig, f"logistic_regression_{target}_{self._get_timestamp()}")
        lines.append(f"\n### 可视化\n")
        lines.append(f"![逻辑回归]({os.path.relpath(chart_path)})\n")

        # 生成建议
        finding = f"AUC={roc_auc:.3f}, 准确率={class_report['accuracy']:.3f}"
        level = "significant" if roc_auc > 0.7 else "warning"

        ctx = {
            "auc": roc_auc,
            "accuracy": class_report['accuracy'],
            "significant_features": significant_features,
        }

        suggestions = self._generate_suggestions("logistic_regression", finding, level, ctx)

        self.all_suggestions.append({
            "analysis": f"逻辑回归: {target} ~ {', '.join(features)}",
            "finding": finding,
            "level": level,
            "suggestions": suggestions,
        })

        self.sections.append("\n".join(lines))
        return self

    # ==================== 分析模块: 聚类分析 ====================

    def add_kmeans_clustering(
        self,
        features: list = None,
        n_clusters: int = 3,
        scale: bool = True,
        init_method: str = "k-means++",
        n_init: int = 10,
        max_iter: int = 300,
        random_state: int = 42,
    ) -> "DeepAnalyzer":
        """
        K-Means 聚类分析

        Args:
            features: 特征列 (None=所有数值列)
            n_clusters: 聚类数
            scale: 是否标准化 (推荐，K-Means 对尺度敏感)
            init_method: 初始化方法
            n_init: 不同初始值运行次数
            max_iter: 最大迭代次数
            random_state: 随机种子

        Returns:
            DeepAnalyzer: 支持链式调用
        """
        logger.info(f"K-Means 聚类分析: n_clusters={n_clusters}, scale={scale}")

        # 获取数值列
        if features is None:
            features = self.df.select_dtypes(include=[np.number]).columns.tolist()
            # 排除 id 列
            features = [c for c in features if c.lower() not in ["id", "index"]]
        else:
            # 验证列存在
            for col in features:
                if col not in self.df.columns:
                    logger.warning(f"列 '{col}' 不存在，跳过 K-Means 分析")
                    return self

        if len(features) < 2:
            logger.warning("K-Means 需要至少 2 个数值列")
            return self

        # 准备数据
        X = self.df[features].copy()
        rows_before = len(X)
        X = X.dropna()
        if rows_before > len(X):
            logger.info(f"K-Means 聚类: 删除 {rows_before - len(X)} 行含缺失值的数据")
        if len(X) < 10:
            logger.warning("K-Means 需要至少 10 行数据")
            return self

        # 标准化
        if scale:
            scaler = StandardScaler()
            X_scaled = scaler.fit_transform(X)
        else:
            X_scaled = X.values

        # 自动选择 K (肘部法则)
        if n_clusters is None or n_clusters == "auto":
            k_range = range(2, min(11, len(X)))
            sse = []
            silhouette_scores = []
            for k in k_range:
                kmeans_temp = KMeans(n_clusters=k, init=init_method, n_init=n_init,
                                     max_iter=max_iter, random_state=random_state)
                kmeans_temp.fit(X_scaled)
                sse.append(kmeans_temp.inertia_)
                if k < len(X):
                    silhouette_scores.append(silhouette_score(X_scaled, kmeans_temp.labels_))

            # 选择最优 K (轮廓系数最高)
            if silhouette_scores:
                n_clusters = k_range[np.argmax(silhouette_scores)]
            else:
                n_clusters = 3

            # 肘部图
            fig, axes = plt.subplots(1, 2, figsize=(12, 5))
            axes[0].plot(k_range, sse, 'bo-')
            axes[0].set_xlabel('聚类数 K', fontsize=9)
            axes[0].set_ylabel('SSE (误差平方和)', fontsize=9)
            axes[0].set_title('肘部法则', fontsize=10)
            axes[0].tick_params(labelsize=8)

            if silhouette_scores:
                axes[1].plot(k_range, silhouette_scores, 'ro-')
                axes[1].set_xlabel('聚类数 K', fontsize=9)
                axes[1].set_ylabel('轮廓系数', fontsize=9)
                axes[1].set_title('轮廓系数 vs K', fontsize=10)
                axes[1].tick_params(labelsize=8)

            self._save_figure(fig, "kmeans_elbow_method")
            plt.close(fig)

        # 执行 K-Means
        kmeans = KMeans(n_clusters=n_clusters, init=init_method, n_init=n_init,
                        max_iter=max_iter, random_state=random_state)
        labels = kmeans.fit_predict(X_scaled)

        # 计算轮廓系数
        if len(set(labels)) > 1 and len(set(labels)) < len(X):
            silhouette_avg = silhouette_score(X_scaled, labels)
            if len(X) <= 5000:
                silhouette_vals = silhouette_samples(X_scaled, labels)
            else:
                silhouette_vals = None
        else:
            silhouette_avg = 0
            silhouette_vals = None

        # 聚类统计
        cluster_sizes = {}
        cluster_means = {}
        for i in range(n_clusters):
            cluster_mask = labels == i
            cluster_sizes[i] = int(np.sum(cluster_mask))
            cluster_means[i] = X[cluster_mask].mean().to_dict() if np.sum(cluster_mask) > 0 else {}

        # PCA 降维可视化
        if X.shape[1] > 2:
            pca = PCA(n_components=2)
            X_pca = pca.fit_transform(X_scaled)
            explained_var = pca.explained_variance_ratio_
        else:
            X_pca = X_scaled
            explained_var = [1.0, 1.0]

        fig, ax = plt.subplots(figsize=self.figsize)
        colors = plt.cm.Set2(np.linspace(0, 1, n_clusters))
        for i in range(n_clusters):
            mask = labels == i
            ax.scatter(X_pca[mask, 0], X_pca[mask, 1], c=[colors[i]],
                       label=f'聚类 {i} (n={cluster_sizes[i]})', alpha=0.6, s=50)
        ax.set_xlabel(f'PC1 ({explained_var[0]:.1%} 方差)', fontsize=9)
        ax.set_ylabel(f'PC2 ({explained_var[1]:.1%} 方差)', fontsize=9)
        ax.set_title('K-Means 聚类结果 (PCA 降维)', fontsize=10)
        ax.legend(fontsize=8)
        ax.tick_params(labelsize=8)
        self._save_figure(fig, "kmeans_pca_scatter")
        plt.close(fig)

        # 轮廓图 (样本数 <= 5000)
        if silhouette_vals is not None:
            fig, ax = plt.subplots(figsize=self.figsize)
            y_lower = 10
            for i in range(n_clusters):
                ith_silhouette_vals = silhouette_vals[labels == i]
                ith_silhouette_vals.sort()
                size_cluster_i = ith_silhouette_vals.shape[0]
                y_upper = y_lower + size_cluster_i
                color = colors[i]
                ax.fill_betweenx(np.arange(y_lower, y_upper), 0, ith_silhouette_vals,
                                  facecolor=color, edgecolor=color, alpha=0.7)
                ax.text(-0.05, y_lower + 0.5 * size_cluster_i, str(i), fontsize=8)
                y_lower = y_upper + 10
            ax.axvline(x=silhouette_avg, color="red", linestyle="--",
                       label=f'平均轮廓系数: {silhouette_avg:.3f}')
            ax.set_xlabel('轮廓系数', fontsize=9)
            ax.set_ylabel('聚类标签', fontsize=9)
            ax.set_title('轮廓系数分布', fontsize=10)
            ax.legend(fontsize=8)
            ax.tick_params(labelsize=8)
            self._save_figure(fig, "kmeans_silhouette")
            plt.close(fig)

        # 生成结论
        lines = [f"\n### K-Means 聚类分析 (K={n_clusters})",
                 f"\n**轮廓系数**: {silhouette_avg:.3f}",
                 f"\n**聚类分布**:",
                 f"| 聚类 | 样本数 | 占比 |",
                 f"|------|--------|------|"]
        for i in range(n_clusters):
            ratio = cluster_sizes[i] / len(X) * 100
            lines.append(f"| {i} | {cluster_sizes[i]} | {ratio:.1f}% |")

        lines.append(f"\n**各聚类特征均值**:")
        lines.append(f"| 特征 | " + " | ".join([f"聚类 {i}" for i in range(n_clusters)]) + " |")
        lines.append(f"|------|" + "|".join(["------" for _ in range(n_clusters)]) + "|")
        for feature in features[:5]:  # 只显示前5个特征
            row = [feature]
            for i in range(n_clusters):
                mean_val = cluster_means[i].get(feature, 0)
                row.append(f"{mean_val:.2f}")
            lines.append("| " + " | ".join(row) + " |")

        finding = f"K-Means 聚类 (K={n_clusters}) 轮廓系数={silhouette_avg:.3f}"
        level = "significant" if silhouette_avg > 0.5 else "warning" if silhouette_avg > 0.25 else "info"

        # 生成建议
        rule_context = {
            "silhouette_score": silhouette_avg,
            "n_clusters": n_clusters,
            "cluster_sizes": cluster_sizes,
        }
        suggestions = self._generate_suggestions("kmeans_clustering", finding, level, rule_context)

        self.all_suggestions.append({
            "analysis": "kmeans_clustering",
            "finding": finding,
            "level": level,
            "suggestions": suggestions,
        })

        self.sections.append("\n".join(lines))
        return self

    def add_dbscan_clustering(
        self,
        features: list = None,
        eps: float = None,
        min_samples: int = 5,
        scale: bool = True,
    ) -> "DeepAnalyzer":
        """
        DBSCAN 密度聚类分析

        Args:
            features: 特征列 (None=所有数值列)
            eps: 邻域半径 (None=自动估计 via k-distance)
            min_samples: 最小样本数
            scale: 是否标准化

        Returns:
            DeepAnalyzer: 支持链式调用
        """
        logger.info(f"DBSCAN 聚类分析: eps={eps}, min_samples={min_samples}, scale={scale}")

        # 获取数值列
        if features is None:
            features = self.df.select_dtypes(include=[np.number]).columns.tolist()
            features = [c for c in features if c.lower() not in ["id", "index"]]
        else:
            for col in features:
                if col not in self.df.columns:
                    logger.warning(f"列 '{col}' 不存在，跳过 DBSCAN 分析")
                    return self

        if len(features) < 2:
            logger.warning("DBSCAN 需要至少 2 个数值列")
            return self

        # 准备数据
        X = self.df[features].copy()
        rows_before = len(X)
        X = X.dropna()
        if rows_before > len(X):
            logger.info(f"DBSCAN 聚类: 删除 {rows_before - len(X)} 行含缺失值的数据")
        if len(X) < 20:
            logger.warning("DBSCAN 需要至少 20 行数据")
            return self

        # 标准化
        if scale:
            scaler = StandardScaler()
            X_scaled = scaler.fit_transform(X)
        else:
            X_scaled = X.values

        # 自动估计 eps (k-distance 图)
        if eps is None:
            from sklearn.neighbors import NearestNeighbors
            neigh = NearestNeighbors(n_neighbors=min_samples)
            neigh.fit(X_scaled)
            distances, _ = neigh.kneighbors(X_scaled)
            k_distances = np.sort(distances[:, min_samples - 1])

            # 找拐点 (简单启发式: 最大曲率点)
            diffs = np.diff(k_distances)
            if len(diffs) > 0:
                knee_idx = np.argmax(diffs) + 1
                eps = k_distances[min(knee_idx, len(k_distances) - 1)]
            else:
                eps = 0.5

            # k-distance 图
            fig, ax = plt.subplots(figsize=self.figsize)
            ax.plot(range(len(k_distances)), k_distances, 'b-')
            ax.axhline(y=eps, color='r', linestyle='--', label=f'eps = {eps:.3f}')
            ax.set_xlabel('样本点 (按距离排序)', fontsize=9)
            ax.set_ylabel(f'{min_samples}-距离', fontsize=9)
            ax.set_title('k-distance 图 (用于确定 eps)', fontsize=10)
            ax.legend(fontsize=8)
            ax.tick_params(labelsize=8)
            self._save_figure(fig, "dbscan_k_distance")
            plt.close(fig)

        # 执行 DBSCAN
        dbscan = DBSCAN(eps=eps, min_samples=min_samples)
        labels = dbscan.fit_predict(X_scaled)

        # 统计聚类
        unique_labels = set(labels)
        n_clusters = len(unique_labels) - (1 if -1 in unique_labels else 0)
        n_noise = list(labels).count(-1)
        noise_ratio = n_noise / len(labels)

        cluster_sizes = {}
        for label in unique_labels:
            cluster_sizes[label] = int(np.sum(labels == label))

        # PCA 降维可视化
        if X.shape[1] > 2:
            pca = PCA(n_components=2)
            X_pca = pca.fit_transform(X_scaled)
            explained_var = pca.explained_variance_ratio_
        else:
            X_pca = X_scaled
            explained_var = [1.0, 1.0]

        fig, ax = plt.subplots(figsize=self.figsize)
        colors = plt.cm.Set2(np.linspace(0, 1, max(n_clusters, 1) + 1))

        for i, label in enumerate(unique_labels):
            if label == -1:
                color = [0.5, 0.5, 0.5, 1.0]  # 灰色表示噪声
                label_name = f'噪声 (n={cluster_sizes[label]})'
            else:
                color = colors[i % len(colors)]
                label_name = f'聚类 {label} (n={cluster_sizes[label]})'
            mask = labels == label
            ax.scatter(X_pca[mask, 0], X_pca[mask, 1], c=[color],
                       label=label_name, alpha=0.6, s=50)

        ax.set_xlabel(f'PC1 ({explained_var[0]:.1%} 方差)', fontsize=9)
        ax.set_ylabel(f'PC2 ({explained_var[1]:.1%} 方差)', fontsize=9)
        ax.set_title(f'DBSCAN 聚类结果 (eps={eps:.3f}, n_clusters={n_clusters})', fontsize=10)
        ax.legend(fontsize=8)
        ax.tick_params(labelsize=8)
        self._save_figure(fig, "dbscan_pca_scatter")
        plt.close(fig)

        # 聚类大小饼图
        if n_clusters > 0:
            fig, ax = plt.subplots(figsize=self.figsize)
            sizes = [cluster_sizes[k] for k in cluster_sizes.keys() if k != -1]
            labels_pie = [f'聚类 {k}' for k in cluster_sizes.keys() if k != -1]
            if -1 in cluster_sizes:
                sizes.append(cluster_sizes[-1])
                labels_pie.append('噪声')
            ax.pie(sizes, labels=labels_pie, autopct='%1.1f%%', startangle=90)
            ax.set_title('聚类大小分布', fontsize=10)
            self._save_figure(fig, "dbscan_cluster_sizes")
            plt.close(fig)

        # 生成结论
        lines = [f"\n### DBSCAN 聚类分析",
                 f"\n**参数**: eps={eps:.3f}, min_samples={min_samples}"]

        # v3.0: DBSCAN 失败检测
        valid_labels = [l for l in unique_labels if l != -1]
        max_cluster_ratio = max(cluster_sizes.values()) / len(labels) if cluster_sizes else 1.0
        dbscan_effective = True  # 是否发现有效聚类结构

        if n_clusters == 0:
            # 全部噪声
            lines.append(f"\n**结果**: [!!] 未发现有效聚类结构，所有样本被标记为噪声")
            finding = f"DBSCAN 未发现有效聚类结构，全部 {len(labels)} 个样本为噪声"
            level = "warning"
            dbscan_effective = False
        elif max_cluster_ratio >= 0.95:
            # ≥95% 样本归为同一类
            dominant = max(cluster_sizes.keys(), key=lambda k: cluster_sizes[k])
            dominant_name = "噪声" if dominant == -1 else f"聚类 {dominant}"
            lines.append(f"\n**结果**: [!!] 未发现有效聚类结构，{max_cluster_ratio:.1%} 的样本归为 {dominant_name}")
            finding = f"DBSCAN 未发现有效聚类结构，{max_cluster_ratio:.1%} 样本归为同一类"
            level = "warning"
            dbscan_effective = False
        else:
            lines.append(f"\n**结果**: 发现 {n_clusters} 个聚类，噪声点 {n_noise} 个 ({noise_ratio:.1%})")
            finding = f"DBSCAN 发现 {n_clusters} 个聚类，噪声比例 {noise_ratio:.1%}"
            level = "significant" if 0.05 < noise_ratio < 0.3 else "warning"

        if dbscan_effective:
            lines.append(f"\n**聚类分布**:")
            lines.append(f"| 聚类 | 样本数 | 占比 |")
            lines.append(f"|------|--------|------|")
            for label in sorted(unique_labels):
                ratio = cluster_sizes[label] / len(X) * 100
                name = "噪声" if label == -1 else f"聚类 {label}"
                lines.append(f"| {name} | {cluster_sizes[label]} | {ratio:.1f}% |")

        # v3.0: 记录 DBSCAN 有效性
        self._dbscan_effective = dbscan_effective

        # 生成建议
        rule_context = {
            "silhouette_score": 0,  # DBSCAN 不计算轮廓系数
            "n_clusters": n_clusters,
            "cluster_sizes": cluster_sizes,
            "noise_ratio": noise_ratio,
        }
        suggestions = self._generate_suggestions("dbscan_clustering", finding, level, rule_context)

        self.all_suggestions.append({
            "analysis": "dbscan_clustering",
            "finding": finding,
            "level": level,
            "suggestions": suggestions,
        })

        self.sections.append("\n".join(lines))
        return self

    # ==================== 分析模块: 时序分析 ====================

    def add_time_series_decomposition(
        self,
        value_col: str,
        date_col: str = None,
        period: int = None,
        model: str = "additive",
    ) -> "DeepAnalyzer":
        """
        时序分解 (趋势 + 季节性 + 残差)

        Args:
            value_col: 数值列（时间序列值）
            date_col: 日期列 (None=用索引)
            period: 周期 (None=自动检测)
            model: "additive" / "multiplicative"

        Returns:
            DeepAnalyzer: 支持链式调用
        """
        logger.info(f"时序分解: value_col={value_col}, period={period}, model={model}")

        # 验证列
        if value_col not in self.df.columns:
            logger.warning(f"列 '{value_col}' 不存在，跳过时序分解")
            return self

        # 获取日期列
        if date_col is None:
            # 尝试自动查找 datetime 列
            datetime_cols = self.df.select_dtypes(include=['datetime64']).columns.tolist()
            if datetime_cols:
                date_col = datetime_cols[0]
            elif isinstance(self.df.index, pd.DatetimeIndex):
                dates = self.df.index
                ts_data = self.df[value_col].copy()
            else:
                logger.warning("未找到日期列，请指定 date_col")
                return self
        else:
            if date_col not in self.df.columns:
                logger.warning(f"日期列 '{date_col}' 不存在")
                return self

        if date_col is not None:
            dates = pd.to_datetime(self.df[date_col])
            ts_data = self.df[value_col].copy()
            ts_data.index = dates

        # 排序
        ts_data = ts_data.sort_index()

        # 处理缺失值
        if ts_data.isna().sum() > 0:
            ts_data = ts_data.interpolate(method='linear')
            logger.info(f"插值填充了 {ts_data.isna().sum()} 个缺失值")

        # 自动检测周期
        if period is None:
            # 通过 ACF 检测
            from statsmodels.tsa.stattools import acf
            acf_vals = acf(ts_data.dropna(), nlags=min(len(ts_data)//2, 100), fft=True)
            # 找第一个显著峰值 (排除 lag 0)
            for i in range(2, len(acf_vals)):
                if acf_vals[i] > 0.3 and acf_vals[i] > acf_vals[i-1] and acf_vals[i] > acf_vals[i+1]:
                    period = i
                    break
            if period is None:
                period = 12 if len(ts_data) >= 24 else max(2, len(ts_data) // 4)
            logger.info(f"自动检测周期: {period}")

        # 需要至少 2 个周期
        if len(ts_data) < 2 * period:
            logger.warning(f"数据不足，需要至少 {2 * period} 个数据点")
            return self

        # 执行分解
        try:
            decomposition = seasonal_decompose(ts_data, model=model, period=period)
        except Exception as e:
            logger.warning(f"时序分解失败: {e}")
            return self

        # 分解图 (四合一)
        fig, axes = plt.subplots(4, 1, figsize=(12, 10))
        ts_data.plot(ax=axes[0], title='原始数据', color='blue')
        decomposition.trend.plot(ax=axes[1], title='趋势', color='red')
        decomposition.seasonal.plot(ax=axes[2], title='季节性', color='green')
        decomposition.resid.plot(ax=axes[3], title='残差', color='gray')
        for ax in axes:
            ax.tick_params(labelsize=8)
        plt.tight_layout()
        self._save_figure(fig, "time_series_decomposition")
        plt.close(fig)

        # 趋势叠加图
        fig, ax = plt.subplots(figsize=self.figsize)
        ax.plot(ts_data.index, ts_data.values, label='原始数据', alpha=0.5, color='blue')
        ax.plot(decomposition.trend.index, decomposition.trend.values, label='趋势', color='red', linewidth=2)
        ax.set_xlabel('时间', fontsize=9)
        ax.set_ylabel(value_col, fontsize=9)
        ax.set_title('原始数据 + 趋势', fontsize=10)
        ax.legend(fontsize=8)
        ax.tick_params(labelsize=8)
        self._save_figure(fig, "time_series_trend")
        plt.close(fig)

        # ACF 图
        from statsmodels.tsa.stattools import acf
        fig, ax = plt.subplots(figsize=self.figsize)
        acf_vals = acf(ts_data.dropna(), nlags=min(len(ts_data)//2, 50), fft=True)
        ax.bar(range(len(acf_vals)), acf_vals, alpha=0.7)
        ax.axhline(y=0, color='black', linestyle='-', linewidth=0.5)
        ax.axhline(y=0.2, color='red', linestyle='--', alpha=0.5, label='阈值')
        ax.axhline(y=-0.2, color='red', linestyle='--', alpha=0.5)
        ax.set_xlabel('滞后 (lag)', fontsize=9)
        ax.set_ylabel('自相关系数', fontsize=9)
        ax.set_title('自相关函数 (ACF)', fontsize=10)
        ax.legend(fontsize=8)
        ax.tick_params(labelsize=8)
        self._save_figure(fig, "time_series_acf")
        plt.close(fig)

        # 趋势分析
        trend_clean = decomposition.trend.dropna()
        if len(trend_clean) > 1:
            trend_start = trend_clean.iloc[0]
            trend_end = trend_clean.iloc[-1]
            trend_change = trend_end - trend_start
            if abs(trend_change) / (abs(trend_start) + 1e-6) < 0.05:
                trend_direction = "stable"
            elif trend_change > 0:
                trend_direction = "increasing"
            else:
                trend_direction = "decreasing"
        else:
            trend_direction = "unknown"

        # 季节性分析
        seasonal_std = decomposition.seasonal.std()
        residual_std = decomposition.resid.std()
        seasonal_significant = seasonal_std > residual_std * 0.5

        # 残差随机性 (简单判断: 残差自相关)
        resid_clean = decomposition.resid.dropna()
        if len(resid_clean) > 2:
            resid_acf = np.corrcoef(resid_clean[:-1], resid_clean[1:])[0, 1]
            residual_random = abs(resid_acf) < 0.2
        else:
            residual_random = True

        # 生成结论
        lines = [f"\n### 时序分解分析",
                 f"\n**模型**: {model}",
                 f"\n**周期**: {period}",
                 f"\n**趋势**: {'上升' if trend_direction == 'increasing' else '下降' if trend_direction == 'decreasing' else '平稳'}",
                 f"\n**季节性**: {'显著' if seasonal_significant else '不显著'} (季节性标准差: {seasonal_std:.3f})",
                 f"\n**残差随机性**: {'是' if residual_random else '否 (可能有未捕获的模式)'}"]

        finding = f"时序分解: 趋势{trend_direction}, 季节性{'显著' if seasonal_significant else '不显著'}"
        level = "significant" if seasonal_significant else "info"

        # 生成建议
        rule_context = {
            "trend_direction": trend_direction,
            "seasonal_significant": seasonal_significant,
            "period": period,
            "residual_random": residual_random,
        }
        suggestions = self._generate_suggestions("time_series", finding, level, rule_context)

        self.all_suggestions.append({
            "analysis": "time_series",
            "finding": finding,
            "level": level,
            "suggestions": suggestions,
        })

        self.sections.append("\n".join(lines))
        return self

    def add_moving_average(
        self,
        value_col: str,
        windows: list = None,
        date_col: str = None,
    ) -> "DeepAnalyzer":
        """
        移动平均分析 (趋势平滑)

        Args:
            value_col: 数值列
            windows: 窗口大小列表 (None=[7, 30, 90] 或根据数据量调整)
            date_col: 日期列

        Returns:
            DeepAnalyzer: 支持链式调用
        """
        logger.info(f"移动平均分析: value_col={value_col}, windows={windows}")

        # 验证列
        if value_col not in self.df.columns:
            logger.warning(f"列 '{value_col}' 不存在，跳过移动平均分析")
            return self

        # 获取日期列
        if date_col is None:
            datetime_cols = self.df.select_dtypes(include=['datetime64']).columns.tolist()
            if datetime_cols:
                date_col = datetime_cols[0]
            elif isinstance(self.df.index, pd.DatetimeIndex):
                dates = self.df.index
                ts_data = self.df[value_col].copy()
            else:
                logger.warning("未找到日期列，请指定 date_col")
                return self
        else:
            if date_col not in self.df.columns:
                logger.warning(f"日期列 '{date_col}' 不存在")
                return self

        if date_col is not None:
            dates = pd.to_datetime(self.df[date_col])
            ts_data = self.df[value_col].copy()
            ts_data.index = dates

        # 排序
        ts_data = ts_data.sort_index()

        # 默认窗口
        if windows is None:
            n = len(ts_data)
            if n >= 100:
                windows = [7, 30, 90]
            elif n >= 30:
                windows = [3, 7, 14]
            else:
                windows = [2, 3, 5]

        # 计算移动平均
        fig, ax = plt.subplots(figsize=(12, 6))
        ax.plot(ts_data.index, ts_data.values, label='原始数据', alpha=0.4, color='gray', linewidth=1)

        colors = plt.cm.Set2(np.linspace(0, 1, len(windows)))
        for i, window in enumerate(windows):
            if window < len(ts_data):
                sma = ts_data.rolling(window=window).mean()
                ax.plot(sma.index, sma.values, label=f'SMA-{window}', color=colors[i], linewidth=2)

        # EMA
        ema_span = windows[len(windows)//2] if windows else 7
        ema = ts_data.ewm(span=ema_span).mean()
        ax.plot(ema.index, ema.values, label=f'EMA-{ema_span}', color='red', linewidth=2, linestyle='--')

        ax.set_xlabel('时间', fontsize=9)
        ax.set_ylabel(value_col, fontsize=9)
        ax.set_title(f'移动平均分析 (窗口: {windows})', fontsize=10)
        ax.legend(fontsize=8)
        ax.tick_params(labelsize=8)
        self._save_figure(fig, "moving_average")
        plt.close(fig)

        # 趋势判断 (用最大窗口的 SMA)
        max_window = max(windows) if windows else 7
        if max_window < len(ts_data):
            long_sma = ts_data.rolling(window=max_window).mean()
            valid_sma = long_sma.dropna()
            if len(valid_sma) > 1:
                trend_start = valid_sma.iloc[0]
                trend_end = valid_sma.iloc[-1]
                trend_change = trend_end - trend_start
                if abs(trend_change) / (abs(trend_start) + 1e-6) < 0.05:
                    trend_direction = "stable"
                elif trend_change > 0:
                    trend_direction = "increasing"
                else:
                    trend_direction = "decreasing"
            else:
                trend_direction = "unknown"
        else:
            trend_direction = "unknown"

        # 波动性分析
        volatility = ts_data.std() / (ts_data.mean() + 1e-6)

        # 生成结论
        lines = [f"\n### 移动平均分析",
                 f"\n**窗口大小**: {windows}",
                 f"\n**趋势**: {'上升' if trend_direction == 'increasing' else '下降' if trend_direction == 'decreasing' else '平稳'}",
                 f"\n**波动性 (变异系数)**: {volatility:.3f}",
                 f"\n**说明**: SMA=简单移动平均, EMA=指数加权移动平均"]

        finding = f"移动平均: 趋势{trend_direction}, 波动性 {volatility:.3f}"
        level = "info"

        # 生成建议
        rule_context = {
            "trend_direction": trend_direction,
            "volatility": "high" if volatility > 0.3 else "normal",
        }
        suggestions = self._generate_suggestions("moving_average", finding, level, rule_context)

        self.all_suggestions.append({
            "analysis": "moving_average",
            "finding": finding,
            "level": level,
            "suggestions": suggestions,
        })

        self.sections.append("\n".join(lines))
        return self

    # ==================== 报告生成 ====================

    def generate(self) -> Dict[str, Any]:
        """
        生成完整深度分析报告

        Returns:
            dict: {
                "report_md": str,      # Markdown 格式的完整报告
                "charts": list[str],   # 生成的图表文件路径列表
                "suggestions": list[dict],  # 所有建议汇总
            }
        """
        logger.info(f"生成深度分析报告: {self.title}")

        lines = []
        lines.append(f"# {self.title}")
        lines.append(f"\n**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"**数据规模**: {self.df.shape[0]} 行 x {self.df.shape[1]} 列")
        lines.append(f"**数据列**: {', '.join(self.df.columns)}")

        if self.sections:
            lines.append("\n---")
            lines.append("\n".join(self.sections))
        else:
            lines.append("\n---\n未添加任何分析模块。")

        # 智能建议汇总
        if self.all_suggestions:
            lines.append("\n---")
            lines.append("\n## 💡 智能建议汇总\n")

            for idx, suggestion in enumerate(self.all_suggestions, 1):
                level_icon = {"significant": "🔥", "warning": "[!]", "info": "💡"}.get(suggestion['level'], "💡")
                lines.append(f"### {idx}. {level_icon} {suggestion['analysis']}")
                lines.append(f"**发现**: {suggestion['finding']}\n")

                for s in suggestion['suggestions']:
                    lines.append(f"- {s}")
                lines.append("")

        lines.append(f"\n---\n*报告生成于 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*")

        report_md = "\n".join(lines)
        logger.info("报告生成完成")

        return {
            "report_md": report_md,
            "charts": self.chart_files.copy(),
            "suggestions": self.all_suggestions.copy(),
        }

    def save(self, file_path: Optional[str] = None) -> Dict[str, Any]:
        """
        生成并保存报告 + 图表

        Args:
            file_path: 报告保存路径 (None=自动生成)

        Returns:
            dict: 同 generate()，额外包含 "report_path" 键
        """
        if file_path is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            file_path = os.path.join(os.path.dirname(self.output_dir), f"deep_analysis_report_{timestamp}.md")

        result = self.generate()

        # 保存报告
        dirpath = os.path.dirname(file_path)
        if dirpath:
            os.makedirs(dirpath, exist_ok=True)
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(result['report_md'])

        logger.info(f"报告已保存: {file_path}")
        result['report_path'] = file_path

        return result


# ==================== 独立测试代码 ====================

if __name__ == "__main__":
    import numpy as np

    logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')

    # 合成测试数据（200行）
    logger.info("创建测试数据...")
    np.random.seed(42)
    n = 200

    test_data = {
        "id": list(range(1, n + 1)),
        "name": [f"员工{i}" for i in range(1, n + 1)],
        "age": np.random.normal(35, 8, n).astype(int),
        "salary": np.random.normal(12000, 3000, n),
        "city": np.random.choice(["北京", "上海", "广州", "深圳"], n),
        "department": np.random.choice(["技术", "市场", "销售", "财务"], n),
        "years_experience": np.random.uniform(1, 20, n),
        "performance_score": np.random.uniform(60, 100, n),
        "is_promoted": np.random.choice([0, 1], n, p=[0.7, 0.3]),
    }

    # 添加一些相关性
    for i in range(n):
        test_data["salary"][i] += test_data["years_experience"][i] * 500
        test_data["salary"][i] += test_data["performance_score"][i] * 50
        if test_data["city"][i] == "北京":
            test_data["salary"][i] += 2000

    df = pd.DataFrame(test_data)
    logger.info(f"测试数据: {len(df)} 行 x {len(df.columns)} 列")

    # 保存测试数据
    data_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'data', 'test_data.csv')
    os.makedirs(os.path.dirname(data_path), exist_ok=True)
    df.to_csv(data_path, index=False, encoding='utf-8-sig')
    logger.info(f"测试数据已保存: {data_path}")

    # 创建输出目录
    output_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'outputs', 'charts')
    output_report = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'outputs', 'deep_analysis_report.md')

    # 运行深度分析
    logger.info("=" * 60)
    logger.info("开始深度分析")
    logger.info("=" * 60)

    analyzer = DeepAnalyzer(df, output_dir=output_dir, title="深度分析报告 - 测试数据")

    # 1. 正态性检验
    logger.info("\n[1] 正态性检验...")
    analyzer.add_normality_test(columns=["age", "salary", "years_experience"], alpha=0.05)

    # 2. t 检验（使用二分类列 is_promoted）
    logger.info("\n[2] t 检验...")
    analyzer.add_t_test(value_col="performance_score", group_col="is_promoted", alpha=0.05, equal_var=False)

    # 3. ANOVA
    logger.info("\n[3] ANOVA...")
    analyzer.add_anova(value_col="salary", group_col="department", alpha=0.05, post_hoc="tukey")

    # 4. 卡方检验
    logger.info("\n[4] 卡方检验...")
    analyzer.add_chi_square(col1="city", col2="department", alpha=0.05)

    # 5. 线性回归
    logger.info("\n[5] 线性回归...")
    analyzer.add_linear_regression(
        target="salary",
        features=["age", "years_experience", "performance_score"],
        alpha=0.05,
        test_size=0.2,
    )

    # 6. 逻辑回归
    logger.info("\n[6] 逻辑回归...")
    analyzer.add_logistic_regression(
        target="is_promoted",
        features=["age", "years_experience", "performance_score", "salary"],
        alpha=0.05,
        test_size=0.2,
    )

    # ==================== S3 新增测试 ====================
    logger.info("\n" + "=" * 60)
    logger.info("S3 新增分析模块测试")
    logger.info("=" * 60)

    # 创建带时间序列的合成数据
    logger.info("\n[S3-0] 创建时序测试数据...")
    np.random.seed(42)
    n_ts = 200
    dates = pd.date_range(start='2024-01-01', periods=n_ts, freq='D')
    trend = np.linspace(100, 150, n_ts)
    seasonal = 10 * np.sin(2 * np.pi * np.arange(n_ts) / 30)  # 30天周期
    noise = np.random.normal(0, 5, n_ts)
    ts_values = trend + seasonal + noise

    ts_test_data = {
        "date": dates,
        "value": ts_values,
        "feature_a": np.random.normal(50, 10, n_ts),
        "feature_b": np.random.normal(30, 5, n_ts),
        "feature_c": np.random.normal(100, 20, n_ts),
    }
    df_ts = pd.DataFrame(ts_test_data)
    logger.info(f"时序测试数据: {len(df_ts)} 行 x {len(df_ts.columns)} 列")

    # 创建新的分析器用于 S3 测试
    analyzer_s3 = DeepAnalyzer(df_ts, output_dir=output_dir, title="深度分析报告 - S3 时序测试")

    # S3-1: K-Means 聚类
    logger.info("\n[S3-1] K-Means 聚类分析...")
    analyzer_s3.add_kmeans_clustering(
        features=["feature_a", "feature_b", "feature_c"],
        n_clusters=3,
        scale=True,
    )

    # S3-2: DBSCAN 聚类
    logger.info("\n[S3-2] DBSCAN 聚类分析...")
    analyzer_s3.add_dbscan_clustering(
        features=["feature_a", "feature_b", "feature_c"],
        eps=None,  # 自动估计
        min_samples=5,
        scale=True,
    )

    # S3-3: 时序分解
    logger.info("\n[S3-3] 时序分解...")
    analyzer_s3.add_time_series_decomposition(
        value_col="value",
        date_col="date",
        period=None,  # 自动检测
        model="additive",
    )

    # S3-4: 移动平均
    logger.info("\n[S3-4] 移动平均分析...")
    analyzer_s3.add_moving_average(
        value_col="value",
        date_col="date",
        windows=[7, 14, 30],
    )

    # 保存 S3 报告
    output_report_s3 = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'outputs', 'deep_analysis_report_s3.md')
    logger.info("\n[S3-5] 生成 S3 报告...")
    result_s3 = analyzer_s3.save(output_report_s3)

    logger.info("\n" + "=" * 60)
    logger.info("S3 分析完成 [OK]")
    logger.info("=" * 60)
    logger.info(f"S3 报告路径: {result_s3['report_path']}")
    logger.info(f"S3 图表数量: {len(result_s3['charts'])}")
    logger.info(f"S3 建议数量: {len(result_s3['suggestions'])}")

    # 合并到原分析器 (可选)
    analyzer.sections.extend(analyzer_s3.sections)
    analyzer.chart_files.extend(analyzer_s3.chart_files)
    analyzer.all_suggestions.extend(analyzer_s3.all_suggestions)

    # 生成并保存报告
    logger.info("\n[7] 生成报告...")
    result = analyzer.save(output_report)

    logger.info("\n" + "=" * 60)
    logger.info("分析完成 [OK]")
    logger.info("=" * 60)
    logger.info(f"报告路径: {result['report_path']}")
    logger.info(f"图表数量: {len(result['charts'])}")
    logger.info(f"建议数量: {len(result['suggestions'])}")
    logger.info(f"\n图表文件:")
    for chart in result['charts']:
        logger.info(f"  - {chart}")
