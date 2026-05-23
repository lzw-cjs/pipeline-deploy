"""
数据质量检测模块 - data_quality_report.py
对 DataFrame 进行全面质量分析，输出结构化报告
"""

import pandas as pd
import numpy as np
import os
import sys
import io
import logging
from datetime import datetime
from typing import Optional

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


class QualityReport:
    """数据质量报告"""

    def __init__(self, df: pd.DataFrame):
        self.df = df
        self.total_rows = len(df)
        self.total_cols = len(df.columns)
        self.sections = []
        self.score = 100  # 满分100，扣分制

    # ==================== 分析模块 ====================

    def check_missing(self) -> dict:
        """缺失值分析"""
        result = {"total_missing": 0, "columns": [], "grade": "无"}

        total_cells = self.total_rows * self.total_cols
        max_missing_rate = 0

        for col in self.df.columns:
            null_count = self.df[col].isnull().sum()
            null_pct = null_count / self.total_rows * 100 if self.total_rows > 0 else 0
            result["total_missing"] += null_count

            if null_pct < 5:
                grade = "低"
            elif null_pct < 20:
                grade = "中"
            else:
                grade = "高"

            result["columns"].append({
                "column": col,
                "null_count": int(null_count),
                "null_pct": round(null_pct, 1),
                "grade": grade
            })

            max_missing_rate = max(max_missing_rate, null_pct)

        # 缺失率评级
        total_missing_pct = result["total_missing"] / total_cells * 100 if total_cells > 0 else 0
        if total_missing_pct == 0:
            result["grade"] = "无"
        elif total_missing_pct < 5:
            result["grade"] = "低"
        elif total_missing_pct < 20:
            result["grade"] = "中"
        else:
            result["grade"] = "高"

        # 扣分: 总缺失率每1%扣0.5分
        self.score -= total_missing_pct * 0.5

        return result

    def check_duplicates(self) -> dict:
        """重复值检测"""
        df = self.df

        # 完全重复行
        dup_count = df.duplicated().sum()
        dup_pct = dup_count / self.total_rows * 100 if self.total_rows > 0 else 0

        result = {
            "duplicate_rows": int(dup_count),
            "duplicate_pct": round(dup_pct, 1),
            "total_after_dedup": self.total_rows - int(dup_count)
        }

        # 部分重复: 按每列检查值重复率
        value_duplicates = {}
        for col in df.columns:
            unique_count = df[col].nunique()
            total = df[col].count()
            dup_rate = (1 - unique_count / total) * 100 if total > 0 else 0
            value_duplicates[col] = {
                "unique": int(unique_count),
                "total": int(total),
                "dup_rate": round(dup_rate, 1)
            }
        result["value_duplicates"] = value_duplicates

        # 扣分: 重复行每1%扣1分
        self.score -= dup_pct * 1

        return result

    def check_dtypes(self) -> dict:
        """数据类型检查"""
        result = {"issues": []}

        for col in self.df.columns:
            dtype = self.df[col].dtype

            # 数字列中是否有非数字值
            if dtype == 'object':
                # 尝试转换为数值
                numeric_try = pd.to_numeric(self.df[col], errors='coerce')
                # 只有当大部分值可以转为数字时才标记
                valid_numeric = numeric_try.notna() & self.df[col].notna()
                if valid_numeric.sum() == 0:
                    continue  # 全是文本，跳过
                non_numeric_pct = (self.df[col].notna().sum() - valid_numeric.sum()) / self.df[col].notna().sum() * 100
                if non_numeric_pct > 10:
                    result["issues"].append({
                        "column": col,
                        "issue": "包含非数字值",
                        "detail": f"非数字值占比 {non_numeric_pct:.1f}%，大部分值为数字，可能应为数值列",
                        "severity": "中"
                    })

            # 检查空字符串
            if dtype == 'object':
                empty_str = (self.df[col].astype(str).str.strip() == '').sum()
                if empty_str > 0:
                    empty_pct = empty_str / self.total_rows * 100
                    result["issues"].append({
                        "column": col,
                        "issue": "包含空字符串",
                        "detail": f"空字符串 {int(empty_str)} 个 ({empty_pct:.1f}%)",
                        "severity": "低"
                    })

        # 扣分: 每个中等问题扣2分
        for issue in result["issues"]:
            if issue["severity"] == "中":
                self.score -= 2
            elif issue["severity"] == "低":
                self.score -= 0.5

        return result

    def check_outliers(self) -> dict:
        """异常值检测 (IQR 方法)"""
        result = {"columns": []}

        numeric_cols = self.df.select_dtypes(include='number').columns

        for col in numeric_cols:
            q1 = self.df[col].quantile(0.25)
            q3 = self.df[col].quantile(0.75)
            iqr = q3 - q1
            lower = q1 - 1.5 * iqr
            upper = q3 + 1.5 * iqr

            outliers = self.df[(self.df[col] < lower) | (self.df[col] > upper)]
            outlier_count = len(outliers)
            outlier_pct = outlier_count / self.total_rows * 100 if self.total_rows > 0 else 0

            # 获取异常值示例
            examples = []
            if outlier_count > 0:
                for val in outliers[col].head(3):
                    examples.append(float(val))

            result["columns"].append({
                "column": col,
                "q1": round(float(q1), 2),
                "q3": round(float(q3), 2),
                "iqr": round(float(iqr), 2),
                "lower_bound": round(float(lower), 2),
                "upper_bound": round(float(upper), 2),
                "outlier_count": int(outlier_count),
                "outlier_pct": round(outlier_pct, 1),
                "examples": examples
            })

        # 扣分: 异常值每1%扣0.5分
        total_outlier_pct = sum(c["outlier_pct"] for c in result["columns"])
        self.score -= total_outlier_pct * 0.5

        return result

    # ==================== 报告生成 ====================

    def generate(self) -> str:
        """生成完整质量报告"""
        logger.info("开始生成数据质量报告...")

        # 执行所有检查
        missing = self.check_missing()
        duplicates = self.check_duplicates()
        dtypes = self.check_dtypes()
        outliers = self.check_outliers()

        # 确保分数不低于0
        self.score = max(0, round(self.score, 1))

        # 评分等级
        if self.score >= 90:
            grade = "A (优秀)"
        elif self.score >= 75:
            grade = "B (良好)"
        elif self.score >= 60:
            grade = "C (一般)"
        elif self.score >= 40:
            grade = "D (较差)"
        else:
            grade = "E (极差)"

        # 构建 Markdown 报告
        lines = []
        lines.append("# 数据质量检测报告")
        lines.append(f"\n**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"**数据规模**: {self.total_rows} 行 x {self.total_cols} 列")
        lines.append(f"**质量评分**: {self.score}/100 ({grade})")

        # 1. 缺失值
        lines.append("\n---\n## 1. 缺失值分析")
        lines.append(f"\n**总体缺失率**: {missing['grade']}")
        lines.append(f"**缺失单元格**: {missing['total_missing']}")

        lines.append("\n| 列名 | 缺失数 | 缺失率 | 等级 |")
        lines.append("|------|--------|--------|------|")
        for col in missing["columns"]:
            lines.append(f"| {col['column']} | {col['null_count']} | {col['null_pct']}% | {col['grade']} |")

        # 2. 重复值
        lines.append("\n---\n## 2. 重复值检测")
        lines.append(f"\n**完全重复行**: {duplicates['duplicate_rows']} ({duplicates['duplicate_pct']}%)")
        lines.append(f"**去重后行数**: {duplicates['total_after_dedup']}")

        lines.append("\n| 列名 | 唯一值 | 总数 | 重复率 |")
        lines.append("|------|--------|------|--------|")
        for col, info in duplicates["value_duplicates"].items():
            lines.append(f"| {col} | {info['unique']} | {info['total']} | {info['dup_rate']}% |")

        # 3. 数据类型
        lines.append("\n---\n## 3. 数据类型检查")
        if dtypes["issues"]:
            for issue in dtypes["issues"]:
                lines.append(f"\n- **{issue['column']}**: {issue['issue']} ({issue['severity']})")
                lines.append(f"  - {issue['detail']}")
        else:
            lines.append("\n未发现数据类型问题。")

        # 4. 异常值
        lines.append("\n---\n## 4. 异常值检测 (IQR)")
        if outliers["columns"]:
            lines.append("\n| 列名 | Q1 | Q3 | IQR | 下界 | 上界 | 异常数 | 异常率 | 示例 |")
            lines.append("|------|-----|-----|-----|------|------|--------|--------|------|")
            for col in outliers["columns"]:
                examples = ", ".join(str(e) for e in col["examples"]) if col["examples"] else "-"
                lines.append(
                    f"| {col['column']} | {col['q1']} | {col['q3']} | {col['iqr']} | "
                    f"{col['lower_bound']} | {col['upper_bound']} | {col['outlier_count']} | "
                    f"{col['outlier_pct']}% | {examples} |"
                )
        else:
            lines.append("\n无数值列或未检测到异常值。")

        # 5. 建议
        lines.append("\n---\n## 5. 清洗建议")
        suggestions = self._generate_suggestions(missing, duplicates, dtypes, outliers)
        if suggestions:
            for i, sug in enumerate(suggestions, 1):
                priority = sug["priority"]
                lines.append(f"\n{i}. **[{priority}]** {sug['title']}")
                lines.append(f"   - {sug['detail']}")
        else:
            lines.append("\n数据质量良好，无需清洗。")

        lines.append(f"\n---\n*报告生成于 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*")

        report = "\n".join(lines)
        logger.info(f"报告生成完成，质量评分: {self.score}/100 ({grade})")
        return report

    def _generate_suggestions(self, missing, duplicates, dtypes, outliers) -> list:
        """生成清洗建议"""
        suggestions = []

        # 缺失值建议
        for col in missing["columns"]:
            if col["null_pct"] > 20:
                suggestions.append({
                    "priority": "高",
                    "title": f"处理 '{col['column']}' 的缺失值 ({col['null_pct']}%)",
                    "detail": "缺失率较高，考虑删除该列或填充默认值"
                })
            elif col["null_pct"] > 5:
                suggestions.append({
                    "priority": "中",
                    "title": f"填充 '{col['column']}' 的缺失值 ({col['null_pct']}%)",
                    "detail": "建议用均值/中位数/众数填充"
                })

        # 重复值建议
        if duplicates["duplicate_pct"] > 0:
            suggestions.append({
                "priority": "高" if duplicates["duplicate_pct"] > 5 else "中",
                "title": f"删除 {duplicates['duplicate_rows']} 行重复数据",
                "detail": f"重复率 {duplicates['duplicate_pct']}%"
            })

        # 类型建议
        for issue in dtypes["issues"]:
            if issue["severity"] == "中":
                suggestions.append({
                    "priority": "中",
                    "title": f"修正 '{issue['column']}' 数据类型",
                    "detail": issue["detail"]
                })

        # 异常值建议
        for col in outliers["columns"]:
            if col["outlier_count"] > 0:
                suggestions.append({
                    "priority": "低",
                    "title": f"检查 '{col['column']}' 的异常值 ({col['outlier_count']}个)",
                    "detail": f"范围: [{col['lower_bound']}, {col['upper_bound']}]，示例: {col['examples']}"
                })

        return suggestions

    def save(self, file_path: str) -> str:
        """生成并保存报告到文件"""
        report = self.generate()
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(report)
        logger.info(f"报告已保存: {file_path}")
        return report


def generate_quality_report(df: pd.DataFrame, output_path: Optional[str] = None) -> str:
    """
    生成数据质量报告

    Args:
        df: 待检测的 DataFrame
        output_path: 报告保存路径 (可选)

    Returns:
        str: Markdown 格式报告
    """
    report = QualityReport(df)
    if output_path:
        report.save(output_path)
    return report.generate()


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')

    # 添加项目路径
    sys.path.insert(0, os.path.dirname(__file__))
    from data_reader import read_data

    # 读取示例数据
    project_dir = os.path.dirname(os.path.dirname(__file__))
    data_path = os.path.join(project_dir, 'data', 'sample_data.csv')
    output_path = os.path.join(project_dir, 'outputs', 'reports', 'quality_report.md')

    logger.info(f"读取数据: {data_path}")
    df = read_data(data_path)

    # 生成报告
    report_obj = QualityReport(df)
    report_text = report_obj.generate()
    
    # 保存到文件
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(report_text)
    
    logger.info(f"质量评分: {report_obj.score}/100")
    logger.info(f"报告已保存: {output_path}")
