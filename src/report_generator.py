"""
分析报告生成模块 - report_generator.py
对清洗后的数据进行统计分析，生成结构化 Markdown 报告
"""

import pandas as pd
import numpy as np
import os
import sys
import io
import logging
from datetime import datetime
from typing import Optional, List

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


class ReportGenerator:
    """
    数据分析报告生成器 - 链式添加分析模块，一次性生成报告

    支持模块:
    - add_descriptive_stats: 描述性统计
    - add_categorical_distribution: 分类变量分布
    - add_correlation_analysis: 相关性分析
    - add_group_analysis: 分组对比分析
    """

    def __init__(self, df: pd.DataFrame, title: str = "数据分析报告", sample_threshold: int = 50000):
        """
        Args:
            df: 数据 (不会被修改)
            title: 报告标题
            sample_threshold: 数据行数超过此阈值时自动采样用于分析
        """
        self.title = title
        self.sections = []
        self._sampled = False

        # 大数据量自动采样
        if len(df) > sample_threshold:
            sample_size = min(50000, len(df))
            self.df = df.sample(n=sample_size, random_state=42).reset_index(drop=True)
            self._sampled = True
            logger.info(f"ReportGenerator: 数据量 {len(df)} 行超过阈值 {sample_threshold}，采样 {sample_size} 行用于基础分析")
        else:
            self.df = df.copy()

    # ==================== 分析模块 ====================

    def add_descriptive_stats(self) -> "ReportGenerator":
        """描述性统计"""
        lines = []
        lines.append("## 1. 描述性统计\n")

        # 数值列统计
        numeric_cols = self.df.select_dtypes(include='number').columns
        if len(numeric_cols) > 0:
            lines.append("### 数值列统计\n")
            stats = self.df[numeric_cols].describe().T
            stats = stats.round(2)

            header = "| 列名 | 数量 | 均值 | 标准差 | 最小值 | 25% | 50% | 75% | 最大值 |"
            sep = "|------|------|------|--------|--------|-----|-----|-----|--------|"
            lines.append(header)
            lines.append(sep)

            for col in stats.index:
                row = stats.loc[col]
                lines.append(
                    f"| {col} | {int(row['count'])} | {row['mean']} | {row['std']} | "
                    f"{row['min']} | {row['25%']} | {row['50%']} | {row['75%']} | {row['max']} |"
                )

        # 文本列统计
        object_cols = self.df.select_dtypes(include='object').columns
        if len(object_cols) > 0:
            lines.append("\n### 文本列统计\n")
            header = "| 列名 | 非空数 | 唯一值 | 最常见值 | 频次 |"
            sep = "|------|--------|--------|----------|------|"
            lines.append(header)
            lines.append(sep)

            for col in object_cols:
                non_null = self.df[col].notna().sum()
                unique = self.df[col].nunique()
                top = self.df[col].mode()
                top_val = top.iloc[0] if len(top) > 0 else "-"
                top_freq = self.df[col].value_counts().iloc[0] if non_null > 0 else 0
                lines.append(f"| {col} | {non_null} | {unique} | {top_val} | {top_freq} |")

        if len(numeric_cols) == 0 and len(object_cols) == 0:
            lines.append("无数据列可统计。")

        self.sections.append("\n".join(lines))
        return self

    def add_categorical_distribution(self, max_display: int = 10) -> "ReportGenerator":
        """
        分类变量分布

        Args:
            max_display: 每列最多显示多少个类别
        """
        lines = []
        lines.append("## 2. 分类变量分布\n")

        object_cols = self.df.select_dtypes(include='object').columns

        if len(object_cols) == 0:
            lines.append("无分类变量。")
            self.sections.append("\n".join(lines))
            return self

        for col in object_cols:
            counts = self.df[col].value_counts()
            total = counts.sum()
            max_val = counts.max() if len(counts) > 0 else 1

            lines.append(f"### {col} (唯一值: {len(counts)})\n")

            display_counts = counts.head(max_display)
            for val, cnt in display_counts.items():
                pct = cnt / total * 100
                bar_len = int(cnt / max_val * 15)
                bar = "█" * bar_len
                lines.append(f"  {bar} {val}: {cnt} ({pct:.1f}%)")

            if len(counts) > max_display:
                lines.append(f"  ... 还有 {len(counts) - max_display} 个类别")
            lines.append("")

        self.sections.append("\n".join(lines))
        return self

    def add_correlation_analysis(
        self,
        threshold_strong: float = 0.7,
        threshold_medium: float = 0.4,
    ) -> "ReportGenerator":
        """
        相关性分析 (Pearson)

        Args:
            threshold_strong: 强相关阈值
            threshold_medium: 中等相关阈值
        """
        lines = []
        lines.append("## 3. 相关性分析 (Pearson)\n")

        numeric_cols = self.df.select_dtypes(include='number').columns

        if len(numeric_cols) < 2:
            lines.append("数值列不足 2 列，无法进行相关性分析。")
            self.sections.append("\n".join(lines))
            return self

        corr = self.df[numeric_cols].corr().round(3)

        # 相关矩阵表格
        cols = list(corr.columns)
        header = "| " + " | ".join([""] + cols) + " |"
        sep = "|" + "|".join(["------"] * (len(cols) + 1)) + "|"
        lines.append(header)
        lines.append(sep)

        for row_col in cols:
            cells = []
            for col in cols:
                val = corr.loc[row_col, col]
                if row_col == col:
                    cells.append(" **1.000** ")
                elif abs(val) >= threshold_strong:
                    cells.append(f" **{val:.3f}** ")
                elif abs(val) >= threshold_medium:
                    cells.append(f" *{val:.3f}* ")
                else:
                    cells.append(f" {val:.3f} ")
            lines.append(f"| {row_col} |" + "|".join(cells) + "|")

        lines.append("")
        lines.append(f"**注**: **粗体** = 强相关 (|r| >= {threshold_strong}), *斜体* = 中等相关 (|r| >= {threshold_medium})")

        # 找出强相关对
        strong_pairs = []
        medium_pairs = []
        for i in range(len(cols)):
            for j in range(i + 1, len(cols)):
                val = corr.iloc[i, j]
                pair = f"{cols[i]} ↔ {cols[j]}: {val:.3f}"
                if abs(val) >= threshold_strong:
                    strong_pairs.append(pair)
                elif abs(val) >= threshold_medium:
                    medium_pairs.append(pair)

        if strong_pairs:
            lines.append(f"\n**强相关对** ({len(strong_pairs)}):")
            for p in strong_pairs:
                lines.append(f"  - {p}")

        if medium_pairs:
            lines.append(f"\n**中等相关对** ({len(medium_pairs)}):")
            for p in medium_pairs:
                lines.append(f"  - {p}")

        if not strong_pairs and not medium_pairs:
            lines.append("\n未发现显著相关关系。")

        self.sections.append("\n".join(lines))
        return self

    def add_group_analysis(
        self,
        group_by: Optional[str] = None,
        value_cols: Optional[List[str]] = None,
        agg_funcs: Optional[List[str]] = None,
    ) -> "ReportGenerator":
        """
        分组分析

        Args:
            group_by: 分组列 (None=自动选第一个分类列)
            value_cols: 统计列 (None=所有数值列)
            agg_funcs: 聚合函数 (None=['count','mean','std','min','max'])
        """
        lines = []
        lines.append("## 4. 分组分析\n")

        # 自动选择分组列
        if group_by is None:
            object_cols = self.df.select_dtypes(include='object').columns
            if len(object_cols) == 0:
                lines.append("无分类列可用于分组。")
                self.sections.append("\n".join(lines))
                return self
            group_by = object_cols[0]

        if group_by not in self.df.columns:
            lines.append(f"分组列 '{group_by}' 不存在。")
            self.sections.append("\n".join(lines))
            return self

        # 自动选择数值列
        if value_cols is None:
            value_cols = list(self.df.select_dtypes(include='number').columns)

        if not value_cols:
            lines.append("无数值列可用于统计。")
            self.sections.append("\n".join(lines))
            return self

        if agg_funcs is None:
            agg_funcs = ["count", "mean", "std", "min", "max"]

        lines.append(f"**分组列**: {group_by}\n")

        grouped = self.df.groupby(group_by, dropna=False)
        MAX_GROUP_ROWS = 20  # 最多显示 20 个分组

        for col in value_cols:
            if col == group_by:
                continue

            lines.append(f"### {group_by} → {col}\n")

            try:
                agg = grouped[col].agg(agg_funcs)
                agg = agg.round(2)
                n_groups = len(agg)

                # 构建表格
                func_cols = list(agg.columns)
                header = "| " + group_by + " | " + " | ".join(func_cols) + " |"
                sep = "|" + "|".join(["------"] * (len(func_cols) + 1)) + "|"
                lines.append(header)
                lines.append(sep)

                # 只显示前 MAX_GROUP_ROWS 行
                display_agg = agg.head(MAX_GROUP_ROWS)
                for idx in display_agg.index:
                    row = agg.loc[idx]
                    cells = [str(idx)]
                    for func in func_cols:
                        val = row[func]
                        cells.append(f"{val}" if not pd.isna(val) else "-")
                    lines.append("| " + " | ".join(cells) + " |")

                if n_groups > MAX_GROUP_ROWS:
                    lines.append(f"\n*（共 {n_groups} 个分组，仅显示前 {MAX_GROUP_ROWS} 个。如需完整数据，请使用 `--format csv` 导出）*")

                lines.append("")
            except Exception as e:
                lines.append(f"  聚合失败: {e}\n")

        self.sections.append("\n".join(lines))
        return self

    # ==================== 报告生成 ====================

    def generate(self) -> str:
        """生成完整分析报告"""
        logger.info(f"生成分析报告: {self.title}")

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

        lines.append(f"\n---\n*报告生成于 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*")

        report = "\n".join(lines)
        logger.info("报告生成完成")
        return report

    def save(self, file_path: str) -> str:
        """生成并保存报告"""
        report = self.generate()
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(report)
        logger.info(f"报告已保存: {file_path}")
        return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')

    sys.path.insert(0, os.path.dirname(__file__))
    from data_reader import read_data
    from data_cleaner import DataCleaner

    project_dir = os.path.dirname(os.path.dirname(__file__))
    data_path = os.path.join(project_dir, 'data', 'sample_data.csv')
    output_path = os.path.join(project_dir, 'outputs', 'reports', 'analysis_report.md')

    logger.info(f"读取数据: {data_path}")
    df = read_data(data_path)

    logger.info("清洗数据...")
    cleaner = DataCleaner(df)
    cleaner.fill_missing('median')
    cleaner.remove_duplicates()
    cleaner.fix_dtypes(auto=True)
    cleaned = cleaner.get_result()

    logger.info("生成分析报告...")
    gen = ReportGenerator(cleaned, "示例数据分析报告")
    gen.add_descriptive_stats()
    gen.add_categorical_distribution()
    gen.add_correlation_analysis()
    gen.add_group_analysis(group_by='城市', value_cols=['工资', '年龄'])

    report = gen.save(output_path)
    logger.info("分析报告生成完成")
