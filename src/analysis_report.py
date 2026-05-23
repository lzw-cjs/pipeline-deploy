"""
数据分析报告引擎 v2.0 - analysis_report.py
整合基础分析 + 深度分析，生成图文混排报告
"""

import pandas as pd
import numpy as np
import os
import sys
import io
import logging
import base64
import json
import re
import html as html_module
from datetime import datetime
from typing import Optional, List, Dict, Any, Tuple
from pathlib import Path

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

logger = logging.getLogger(__name__)


class AnalysisReport:
    """
    v2.0 统一分析报告引擎
    整合基础分析 + 深度分析，生成图文混排报告
    """

    def __init__(
        self,
        df: pd.DataFrame,
        title: str = "数据分析报告",
        output_dir: str = None,
        theme: str = "default",  # "default" / "dark" / "minimal"
        quality_score: float = None,     # v3.0: 原始数据质量评分 (0-100)
        cleaning_info: dict = None,      # v3.0: 清洗信息 {warnings, constant_columns, high_missing_filled}
        analysis_info: dict = None,      # v3.0: 分析信息 {method_results, total_count, ...}
    ):
        """
        Args:
            df: 分析后的 DataFrame
            title: 报告标题
            output_dir: 图表输出目录
            theme: 报告主题
            quality_score: 原始数据质量评分 (0-100)
            cleaning_info: 清洗上下文信息
            analysis_info: 分析结果上下文信息
        """
        self.df = df.copy()
        self.title = title
        self.output_dir = output_dir or "./outputs/reports"
        self.theme = theme

        # v3.0: 上下文信息
        self._quality_score = quality_score
        self._cleaning_info = cleaning_info or {}
        self._analysis_info = analysis_info or {}

        # 数据源存储
        self._basic_sections = []  # v1.0 基础分析段落
        self._deep_sections = []   # v2.0 深度分析段落
        self._chart_files = []     # 图表文件路径
        self._deep_suggestions = []  # 深度分析建议
        self._quality_text = ""    # 数据质量报告
        self._cleaning_text = ""   # 数据清洗日志

        # 统计信息
        self._findings_count = {"significant": 0, "warning": 0, "info": 0}

        # 缓存
        self._health_score_cache: Optional[Dict[str, Any]] = None

        logger.info(f"初始化 AnalysisReport: {len(self.df)} 行 x {len(self.df.columns)} 列, 主题={theme}")

    # ==================== 数据源注册 ====================

    def add_basic_report(self, report_generator) -> "AnalysisReport":
        """
        注入 v1.0 基础分析结果

        从 ReportGenerator 对象读取已注册的 sections，
        提取其文本内容添加到报告。
        """
        if hasattr(report_generator, 'sections'):
            self._basic_sections = report_generator.sections.copy()
            logger.info(f"已注入 {len(self._basic_sections)} 个基础分析段落")
        else:
            logger.warning("ReportGenerator 对象没有 sections 属性")
        return self

    def add_deep_analysis(self, deep_analyzer) -> "AnalysisReport":
        """
        注入 v2.0 深度分析结果

        从 DeepAnalyzer 对象读取:
        - sections (各分析方法的 Markdown)
        - chart_files (图表路径列表)
        - all_suggestions (建议列表)
        """
        if hasattr(deep_analyzer, 'sections'):
            self._deep_sections = deep_analyzer.sections.copy()
            logger.info(f"已注入 {len(self._deep_sections)} 个深度分析段落")

        if hasattr(deep_analyzer, 'chart_files'):
            self._chart_files = deep_analyzer.chart_files.copy()
            logger.info(f"已注入 {len(self._chart_files)} 个图表文件")

        if hasattr(deep_analyzer, 'all_suggestions'):
            self._deep_suggestions = deep_analyzer.all_suggestions.copy()
            # 统计发现数量
            for sugg in self._deep_suggestions:
                level = sugg.get('level', 'info')
                if level in self._findings_count:
                    self._findings_count[level] += 1
            logger.info(f"已注入 {len(self._deep_suggestions)} 条建议")

        return self

    def add_quality_report(self, quality_text: str) -> "AnalysisReport":
        """注入数据质量报告文本"""
        self._quality_text = quality_text
        logger.info("已注入数据质量报告")
        return self

    def add_cleaning_summary(self, cleaning_log_text: str) -> "AnalysisReport":
        """注入数据清洗日志文本"""
        self._cleaning_text = cleaning_log_text
        logger.info("已注入数据清洗日志")
        return self

    # ==================== 智能建议引擎 ====================

    def _generate_executive_summary(self) -> str:
        """
        生成执行摘要（报告顶部的高层概览）

        内容:
        - 数据概况 (行数、列数、数值列/分类列比例)
        - 主要发现数量统计 (显著发现/警告/提示)
        - Top 3 关键发现摘要
        - 整体数据健康度评分 (基于质量+清洗+分析结果)
        """
        lines = []

        # 数据概况
        n_rows, n_cols = self.df.shape
        numeric_cols = self.df.select_dtypes(include='number').columns
        categorical_cols = self.df.select_dtypes(include='object').columns

        lines.append(f"**数据规模**: {n_rows} 行 × {n_cols} 列")
        lines.append(f"**数值列**: {len(numeric_cols)} 列 ({', '.join(numeric_cols[:5])}{'...' if len(numeric_cols) > 5 else ''})")
        lines.append(f"**分类列**: {len(categorical_cols)} 列 ({', '.join(categorical_cols[:3])}{'...' if len(categorical_cols) > 3 else ''})")

        # 主要发现统计
        total_findings = sum(self._findings_count.values())
        lines.append(f"\n**分析发现统计**:")
        lines.append(f"- 🔥 显著发现: {self._findings_count['significant']} 项")
        lines.append(f"- [!] 警告: {self._findings_count['warning']} 项")
        lines.append(f"- 💡 提示: {self._findings_count['info']} 项")
        lines.append(f"- 总计: {total_findings} 项分析洞察")

        # Top 3 关键发现 (优先 significant > warning > info)
        lines.append(f"\n**关键发现摘要**:")
        priority_order = ['significant', 'warning', 'info']
        top_suggestions = sorted(
            self._deep_suggestions,
            key=lambda s: priority_order.index(s.get('level', 'info')) if s.get('level') in priority_order else 99
        )[:3]
        for i, sugg in enumerate(top_suggestions, 1):
            analysis = sugg.get('analysis', '未知分析')
            finding = sugg.get('finding', '')
            level_icon = {"significant": "🔥", "warning": "[!]", "info": "💡"}.get(sugg.get('level'), "💡")
            lines.append(f"{i}. {level_icon} **{analysis}**: {finding[:100]}{'...' if len(finding) > 100 else ''}")

        if not top_suggestions:
            lines.append("暂无分析发现，请确认数据已正确加载。")

        # 健康度评分
        health = self._health_score()
        lines.append(f"\n**数据健康度评分**: {health['score']}/100 (等级: {health['grade']})")

        return "\n".join(lines)

    def _match_suggestion(self, analysis_keywords: list, finding_keywords: list = None, level: str = None) -> bool:
        """
        通用建议匹配器
        
        Args:
            analysis_keywords: analysis 字段中需要包含的关键词 (任一匹配即可)
            finding_keywords: finding 字段中需要包含的关键词 (任一匹配即可)，None 则不检查 finding
            level: 建议级别过滤，None 则不过滤
        
        Returns:
            是否有匹配的建议
        """
        for s in self._deep_suggestions:
            if level and s.get('level') != level:
                continue
            if not any(kw in s.get('analysis', '') for kw in analysis_keywords):
                continue
            if finding_keywords:
                finding = s.get('finding', '')
                if not any(kw in finding for kw in finding_keywords):
                    continue
            return True
        return False

    def _generate_business_suggestions(self) -> List[Dict[str, Any]]:
        """
        生成业务建议（综合所有分析结果的高层建议）

        不同于 DeepAnalyzer 的单分析建议，
        这里做跨分析的交叉推理。

        规则:
        1. 正态性 + 回归交叉: 非正态分布变量参与回归 → 建议变换或非参数方法
        2. 聚类 + ANOVA/t检验交叉: 聚类分组间差异检验 → 验证聚类质量
        3. 时序趋势 + 相关性交叉: 趋势变量与其他变量相关 → 因果关系提示
        4. 卡方检验 + 聚类交叉: 分类变量关联 + 数值聚类 → 策略细分建议
        5. 逻辑回归 + 分组分析交叉: 二分类预测 + 分组特征 → 目标群体画像
        6. 健康度 + 分析可靠性交叉: 低质量数据 → 建议谨慎解读分析结果
        7. 高相关特征 + 回归多重共线性
        8. 显著性检验 + 效应量综合评估

        Returns:
            list of {"category": str, "priority": "high"|"medium"|"low", "title": str, "detail": str, "related_analyses": list[str]}
        """
        suggestions = []

        # 规则 1: 正态性 + 回归交叉
        # 匹配: analysis 包含"正态" + finding 包含"不符合" (或 warning 级别的正态性检验)
        #       且存在回归分析
        try:
            has_non_normal = self._match_suggestion(
                analysis_keywords=['正态'],
                finding_keywords=['不符合', 'non-normal', 'non normal', 'not normal'],
            )
            # 也检查 warning 级别的正态性检验 (DeepAnalyzer 对非正态数据标记为 warning)
            if not has_non_normal:
                has_non_normal = self._match_suggestion(
                    analysis_keywords=['正态'],
                    level='warning',
                )
            has_regression = self._match_suggestion(
                analysis_keywords=['回归', 'regression'],
            )
            if has_non_normal and has_regression:
                suggestions.append({
                    "category": "建模建议",
                    "priority": "medium",
                    "title": "非正态数据参与回归分析",
                    "detail": "检测到非正态分布变量参与了回归分析。建议对目标变量进行对数变换或 Box-Cox 变换，或考虑使用非参数回归方法（如分位数回归）。",
                    "related_analyses": ["正态性检验", "线性回归"]
                })
        except Exception as e:
            logger.debug(f"规则1执行失败: {e}")

        # 规则 2: 聚类 + ANOVA/t检验交叉
        try:
            has_clustering = self._match_suggestion(
                analysis_keywords=['聚类', 'cluster', 'kmeans', 'K-Means', 'DBSCAN'],
            )
            has_group_test = self._match_suggestion(
                analysis_keywords=['t检验', 'ANOVA', 't_test', '方差分析'],
            )
            if has_clustering and has_group_test:
                suggestions.append({
                    "category": "统计发现",
                    "priority": "high",
                    "title": "聚类质量验证建议",
                    "detail": "已进行聚类分析和分组差异检验。建议将聚类结果作为分组变量，对各数值特征进行 ANOVA 检验，以验证聚类的统计显著性和业务可解释性。",
                    "related_analyses": ["K-Means聚类", "ANOVA", "t检验"]
                })
        except Exception as e:
            logger.debug(f"规则2执行失败: {e}")

        # 规则 3: 时序趋势 + 相关性交叉
        # 匹配: analysis 包含"时序" 且 finding 包含趋势词 (中英文)
        try:
            has_trend = self._match_suggestion(
                analysis_keywords=['时序', 'time_series', '移动平均', 'moving_average'],
                finding_keywords=['上升', '下降', 'increasing', 'decreasing', 'trend', '趋势'],
            )
            # 即使没有明确趋势关键词，只要有深度分析 + 基础分析中也包含相关性，就提示
            has_deep_analysis = len(self._deep_suggestions) > 0
            has_correlation = self._match_suggestion(
                analysis_keywords=['相关', 'correlation'],
            )
            if has_trend and has_correlation:
                suggestions.append({
                    "category": "业务洞察",
                    "priority": "medium",
                    "title": "时序趋势与变量关联分析",
                    "detail": "检测到显著趋势和相关性。建议进一步分析时序变量与其他变量的格兰杰因果关系，以确定是否存在领先-滞后关系，可用于预测建模。",
                    "related_analyses": ["时序分解", "相关性分析"]
                })
        except Exception as e:
            logger.debug(f"规则3执行失败: {e}")

        # 规则 4: 卡方检验 + 聚类交叉
        # 不再要求 finding 中有"显著"，只要有卡方检验和聚类就建议交叉分析
        try:
            has_chi_square = self._match_suggestion(
                analysis_keywords=['卡方', 'chi_square', 'chi-square'],
            )
            if has_chi_square and has_clustering:
                suggestions.append({
                    "category": "业务洞察",
                    "priority": "medium",
                    "title": "分类变量与数值聚类的交叉策略",
                    "detail": "分类变量存在关联且数值聚类已进行。建议结合分类变量标签和数值聚类结果，制定更精细化的分群策略和业务方案。可通过交叉表分析验证分类变量与聚类结果的关系。",
                    "related_analyses": ["卡方检验", "聚类分析"]
                })
        except Exception as e:
            logger.debug(f"规则4执行失败: {e}")

        # 规则 5: 逻辑回归 + 分组分析交叉
        try:
            has_logistic = self._match_suggestion(
                analysis_keywords=['逻辑回归', 'logistic'],
            )
            has_group_analysis = len(self._basic_sections) > 0 and any('分组' in s for s in self._basic_sections)
            if has_logistic and has_group_analysis:
                suggestions.append({
                    "category": "业务洞察",
                    "priority": "high",
                    "title": "目标群体画像构建",
                    "detail": "逻辑回归模型已识别关键预测特征。结合分组分析结果，可以构建目标群体的详细画像，包括人口统计特征、行为模式等，用于精准营销。",
                    "related_analyses": ["逻辑回归", "分组分析"]
                })
        except Exception as e:
            logger.debug(f"规则5执行失败: {e}")

        # 规则 6: 健康度 + 分析可靠性交叉
        try:
            health = self._health_score()
            if health['score'] < 70:
                suggestions.append({
                    "category": "数据质量",
                    "priority": "high",
                    "title": "数据质量影响分析可靠性",
                    "detail": f"数据健康度评分为 {health['score']}/100 (等级 {health['grade']})，存在数据质量问题。建议谨慎解读分析结果，优先处理缺失值、异常值等问题后再做关键业务决策。",
                    "related_analyses": ["数据质量评估"]
                })
        except Exception as e:
            logger.debug(f"规则6执行失败: {e}")

        # 规则 7: 高相关特征 + 回归多重共线性
        try:
            has_linear_reg = self._match_suggestion(
                analysis_keywords=['线性回归', 'linear_regression'],
            )
            if has_linear_reg:
                # 从基础分析的相关性部分寻找强相关
                has_high_corr = False
                for section in self._basic_sections:
                    if '相关' in section and ('强相关' in section or '**0.7' in section or '**0.8' in section or '**0.9' in section or '**1.0' in section):
                        has_high_corr = True
                        break
                # 也检查深度分析中的相关性建议
                if not has_high_corr:
                    has_high_corr = self._match_suggestion(
                        analysis_keywords=['相关', 'correlation'],
                        finding_keywords=['强相关', 'strong'],
                    )
                if has_high_corr:
                    suggestions.append({
                        "category": "建模建议",
                        "priority": "medium",
                        "title": "多重共线性风险提醒",
                        "detail": "检测到强相关特征对且进行了线性回归。建议检查 VIF 值，若存在严重多重共线性（VIF > 10），考虑使用 PCA 降维、正则化回归（Ridge/Lasso）或删除冗余特征。",
                        "related_analyses": ["相关性分析", "线性回归"]
                    })
        except Exception as e:
            logger.debug(f"规则7执行失败: {e}")

        # 规则 8: 显著性检验 + 效应量综合评估
        try:
            import re
            sig_tests = [
                s for s in self._deep_suggestions
                if s.get('level') == 'significant'
                and any(kw in s.get('analysis', '') for kw in ['t检验', 'ANOVA', '方差分析'])
            ]
            for test in sig_tests:
                finding = test.get('finding', '')
                # 检查是否有效应量信息 (Cohen's d 或 η²)
                d_match = re.search(r'[dD]\s*=\s*([\d.]+)', finding)
                eta_match = re.search(r'[η\u03b7]\s*[²2]\s*=\s*([\d.]+)', finding)
                if d_match:
                    d = float(d_match.group(1))
                    if abs(d) < 0.2:
                        suggestions.append({
                            "category": "统计发现",
                            "priority": "low",
                            "title": "统计显著但实际效应较小",
                            "detail": f"检测到统计显著但效应量较小（Cohen's d = {d:.3f}）。虽然 p 值显著，但实际业务意义可能有限，建议结合效应量和业务背景综合判断。",
                            "related_analyses": [test.get('analysis', '统计检验')]
                        })
                elif eta_match:
                    eta = float(eta_match.group(1))
                    if eta < 0.06:
                        suggestions.append({
                            "category": "统计发现",
                            "priority": "low",
                            "title": "ANOVA 显著但效应量较小",
                            "detail": f"检测到 ANOVA 统计显著但效应量较小（η² = {eta:.4f}）。建议评估实际业务意义，考虑增加样本量以提高检验力。",
                            "related_analyses": [test.get('analysis', 'ANOVA')]
                        })
        except Exception as e:
            logger.debug(f"规则8执行失败: {e}")

        return suggestions

    def _health_score(self) -> Dict[str, Any]:
        """
        v3.0: 数据健康度评分 (带缓存)

        基于以下维度打分 (0-100):
        - 数据质量(30分): 使用原始质量评分
        - 清洗效果(20分): 常量列、高缺失填充、异常值裁剪
        - 分析可靠性(30分): 方法有效性、DBSCAN、回归R²、共线性
        - 结果质量(20分): 有效发现数量、建议条数

        Returns:
            {"score": int, "grade": "A"|"B"|"C"|"D", "details": dict}
        """
        if self._health_score_cache is not None:
            return self._health_score_cache

        details = {}

        # ========== 1. 数据质量 (0-30) ==========
        if self._quality_score is not None:
            quality = int(self._quality_score * 0.3)
            details['quality'] = {'score': quality, 'raw_score': self._quality_score, 'source': 'quality_report'}
        else:
            # 回退: 用 DataFrame 当前状态估算
            try:
                missing_ratio = self.df.isnull().sum().sum() / max(1, self.df.shape[0] * self.df.shape[1])
                quality = max(0, int(30 - missing_ratio * 100))
                details['quality'] = {'score': quality, 'raw_score': None, 'source': 'estimated'}
            except Exception:
                quality = 15
                details['quality'] = {'score': quality, 'raw_score': None, 'source': 'fallback'}

        # ========== 2. 清洗效果 (0-20) ==========
        cleaning_score = 20
        cleaning_deductions = []

        # 常量列扣分
        constant_cols = self._cleaning_info.get('constant_columns', [])
        if constant_cols:
            deduction = min(len(constant_cols) * 3, 12)
            cleaning_score -= deduction
            cleaning_deductions.append(f"常量列 x{len(constant_cols)} (-{deduction})")

        # 高缺失填充扣分
        high_missing = self._cleaning_info.get('high_missing_filled', [])
        if high_missing:
            deduction = min(len(high_missing) * 2, 10)
            cleaning_score -= deduction
            cleaning_deductions.append(f"高缺失填充 x{len(high_missing)} (-{deduction})")

        # 清洗警告扣分 (每条 -1)
        warnings = self._cleaning_info.get('warnings', [])
        if warnings:
            warning_deduction = min(len(warnings), 5)
            cleaning_score -= warning_deduction
            cleaning_deductions.append(f"清洗警告 x{len(warnings)} (-{warning_deduction})")

        cleaning_score = max(0, cleaning_score)
        details['cleaning'] = {'score': cleaning_score, 'deductions': cleaning_deductions}

        # ========== 3. 分析可靠性 (0-30) ==========
        analysis_score = 30
        analysis_deductions = []

        method_results = self._analysis_info.get('methods', [])
        total_methods = self._analysis_info.get('total_count', 0)
        success_count = sum(1 for m in method_results if m.get('status') == 'ok')

        if total_methods > 0:
            success_ratio = success_count / total_methods
            if success_ratio == 0:
                analysis_score -= 15
                analysis_deductions.append("全部方法失败 (-15)")
            elif success_ratio < 0.5:
                analysis_score -= int((1 - success_ratio) * 10)
                analysis_deductions.append(f"方法成功率 {success_ratio:.0%} (-{int((1 - success_ratio) * 10)})")
        else:
            analysis_score -= 10
            analysis_deductions.append("无分析方法执行 (-10)")

        # DBSCAN 失败检测
        dbscan_effective = self._analysis_info.get('dbscan_effective', None)
        if dbscan_effective is False:
            analysis_score -= 5
            analysis_deductions.append("DBSCAN 未发现有效聚类 (-5)")

        # 回归 R² 低解释力
        low_r2 = self._analysis_info.get('low_r2', False)
        if low_r2:
            analysis_score -= 3
            analysis_deductions.append("回归 R² < 0.1 (-3)")

        # 共线性警告
        high_vif = self._analysis_info.get('high_vif', False)
        if high_vif:
            analysis_score -= 3
            analysis_deductions.append("严重共线性 (-3)")

        analysis_score = max(0, analysis_score)
        details['analysis_reliability'] = {'score': analysis_score, 'deductions': analysis_deductions}

        # ========== 4. 结果质量 (0-20) ==========
        result_score = 15  # 基础分

        # 有效发现
        if hasattr(self, '_deep_suggestions') and self._deep_suggestions:
            significant = sum(1 for s in self._deep_suggestions if s.get('level') == 'significant')
            total = len(self._deep_suggestions)
            if total > 0:
                significant_ratio = significant / total
                result_score = int(10 + significant_ratio * 10)
            # 有建议就加分
            result_score = min(20, result_score + min(total, 3))
        details['result_quality'] = {'score': min(20, result_score)}

        # ========== 计算总分 ==========
        total_score = quality + cleaning_score + analysis_score + min(20, result_score)

        if total_score >= 90:
            grade = "A"
        elif total_score >= 75:
            grade = "B"
        elif total_score >= 60:
            grade = "C"
        else:
            grade = "D"

        result = {
            "score": total_score,
            "grade": grade,
            "details": details
        }
        self._health_score_cache = result
        return result

    # ==================== 报告生成 ====================

    def _get_theme_css(self) -> str:
        """获取主题 CSS 样式"""
        if self.theme == "dark":
            return """
                :root {
                    --bg-color: #1e293b;
                    --text-color: #e2e8f0;
                    --text-secondary: #94a3b8;
                    --border-color: #334155;
                    --card-bg: #334155;
                    --code-bg: #1e293b;
                    --table-header-bg: #475569;
                    --table-row-even: #334155;
                    --table-row-odd: #1e293b;
                    --primary: #60a5fa;
                    --success: #4ade80;
                    --warning: #fbbf24;
                    --danger: #f87171;
                    --info: #38bdf8;
                }
            """
        elif self.theme == "minimal":
            return """
                :root {
                    --bg-color: #ffffff;
                    --text-color: #000000;
                    --text-secondary: #333333;
                    --border-color: #cccccc;
                    --card-bg: #ffffff;
                    --code-bg: #f5f5f5;
                    --table-header-bg: #eeeeee;
                    --table-row-even: #ffffff;
                    --table-row-odd: #f9f9f9;
                    --primary: #000000;
                    --success: #000000;
                    --warning: #666666;
                    --danger: #000000;
                    --info: #333333;
                }
            """
        else:  # default
            return """
                :root {
                    --bg-color: #ffffff;
                    --text-color: #1f2937;
                    --text-secondary: #6b7280;
                    --border-color: #e5e7eb;
                    --card-bg: #f9fafb;
                    --code-bg: #f8fafc;
                    --table-header-bg: #f3f4f6;
                    --table-row-even: #f8fafc;
                    --table-row-odd: #ffffff;
                    --primary: #2563eb;
                    --success: #10b981;
                    --warning: #f59e0b;
                    --danger: #ef4444;
                    --info: #3b82f6;
                }
            """

    def _get_base_css(self) -> str:
        """获取基础 CSS 样式"""
        theme_css = self._get_theme_css()
        return f"""
        <style>
        {theme_css}

        * {{
            box-sizing: border-box;
        }}

        body {{
            font-family: system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
            line-height: 1.6;
            color: var(--text-color);
            background-color: var(--bg-color);
            max-width: 1200px;
            margin: 0 auto;
            padding: 20px;
        }}

        h1 {{
            font-size: 2rem;
            font-weight: 700;
            color: var(--primary);
            border-bottom: 3px solid var(--primary);
            padding-bottom: 10px;
            margin-bottom: 20px;
        }}

        h2 {{
            font-size: 1.5rem;
            font-weight: 600;
            color: var(--text-color);
            margin-top: 30px;
            margin-bottom: 15px;
            padding-bottom: 8px;
            border-bottom: 2px solid var(--border-color);
        }}

        h3 {{
            font-size: 1.25rem;
            font-weight: 600;
            color: var(--text-color);
            margin-top: 25px;
            margin-bottom: 10px;
        }}

        h4 {{
            font-size: 1.1rem;
            font-weight: 600;
            color: var(--text-secondary);
            margin-top: 20px;
            margin-bottom: 8px;
        }}

        p {{
            margin: 10px 0;
        }}

        .meta-info {{
            background-color: var(--card-bg);
            border-left: 4px solid var(--primary);
            padding: 15px;
            margin: 20px 0;
            border-radius: 4px;
        }}

        .meta-info p {{
            margin: 5px 0;
            color: var(--text-secondary);
        }}

        table {{
            width: 100%;
            border-collapse: collapse;
            margin: 15px 0;
            font-size: 0.9rem;
        }}

        th, td {{
            padding: 10px 12px;
            text-align: left;
            border-bottom: 1px solid var(--border-color);
        }}

        th {{
            background-color: var(--table-header-bg);
            font-weight: 600;
            color: var(--text-color);
        }}

        tr:nth-child(even) {{
            background-color: var(--table-row-even);
        }}

        tr:nth-child(odd) {{
            background-color: var(--table-row-odd);
        }}

        tr:hover {{
            background-color: var(--border-color);
        }}

        img {{
            max-width: 100%;
            height: auto;
            border-radius: 4px;
            margin: 15px 0;
            box-shadow: 0 2px 8px rgba(0,0,0,0.1);
        }}

        .executive-summary {{
            background-color: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 20px;
            margin: 20px 0;
        }}

        .executive-summary h3 {{
            margin-top: 0;
            color: var(--primary);
        }}

        .suggestion-card {{
            border-left: 4px solid;
            padding: 15px;
            margin: 15px 0;
            background-color: var(--card-bg);
            border-radius: 0 4px 4px 0;
        }}

        .suggestion-card.high {{
            border-left-color: var(--danger);
        }}

        .suggestion-card.medium {{
            border-left-color: var(--warning);
        }}

        .suggestion-card.low {{
            border-left-color: var(--info);
        }}

        .suggestion-card h4 {{
            margin-top: 0;
            margin-bottom: 8px;
        }}

        .suggestion-card .category {{
            display: inline-block;
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 0.75rem;
            font-weight: 600;
            margin-bottom: 8px;
            background-color: var(--border-color);
        }}

        .health-score-container {{
            display: flex;
            align-items: center;
            gap: 30px;
            padding: 20px;
            background-color: var(--card-bg);
            border-radius: 8px;
            margin: 20px 0;
        }}

        .health-score-circle {{
            width: 120px;
            height: 120px;
            border-radius: 50%;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            font-weight: 700;
            font-size: 2rem;
            color: white;
            flex-shrink: 0;
        }}

        .health-score-circle.grade-a {{
            background: linear-gradient(135deg, #10b981, #059669);
        }}

        .health-score-circle.grade-b {{
            background: linear-gradient(135deg, #3b82f6, #2563eb);
        }}

        .health-score-circle.grade-c {{
            background: linear-gradient(135deg, #f59e0b, #d97706);
        }}

        .health-score-circle.grade-d {{
            background: linear-gradient(135deg, #ef4444, #dc2626);
        }}

        .health-score-circle .label {{
            font-size: 0.75rem;
            font-weight: 500;
            opacity: 0.9;
        }}

        .health-details {{
            flex: 1;
        }}

        .health-detail-item {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 8px 0;
            border-bottom: 1px solid var(--border-color);
        }}

        .health-detail-item:last-child {{
            border-bottom: none;
        }}

        .progress-bar {{
            width: 100px;
            height: 8px;
            background-color: var(--border-color);
            border-radius: 4px;
            overflow: hidden;
        }}

        .progress-bar-fill {{
            height: 100%;
            border-radius: 4px;
            transition: width 0.3s ease;
        }}

        .progress-bar-fill.high {{
            background-color: var(--success);
        }}

        .progress-bar-fill.medium {{
            background-color: var(--warning);
        }}

        .progress-bar-fill.low {{
            background-color: var(--danger);
        }}

        code {{
            background-color: var(--code-bg);
            padding: 2px 6px;
            border-radius: 3px;
            font-family: 'Consolas', 'Monaco', monospace;
            font-size: 0.9em;
        }}

        pre {{
            background-color: var(--code-bg);
            padding: 15px;
            border-radius: 4px;
            overflow-x: auto;
            font-size: 0.85rem;
            line-height: 1.5;
        }}

        .section-divider {{
            border: none;
            border-top: 2px solid var(--border-color);
            margin: 30px 0;
        }}

        .chart-container {{
            text-align: center;
            margin: 20px 0;
        }}

        .chart-container img {{
            max-width: 100%;
            height: auto;
        }}

        .chart-caption {{
            color: var(--text-secondary);
            font-size: 0.9rem;
            margin-top: 8px;
        }}

        ul, ol {{
            padding-left: 25px;
        }}

        li {{
            margin: 5px 0;
        }}

        strong {{
            font-weight: 600;
        }}

        .footer {{
            margin-top: 40px;
            padding-top: 20px;
            border-top: 1px solid var(--border-color);
            color: var(--text-secondary);
            font-size: 0.85rem;
            text-align: center;
        }}

        @media print {{
            body {{
                padding: 10px;
                font-size: 12pt;
            }}

            .no-print {{
                display: none !important;
            }}

            h1 {{
                font-size: 1.5rem;
            }}

            h2 {{
                font-size: 1.25rem;
            }}

            .suggestion-card {{
                break-inside: avoid;
            }}

            .chart-container {{
                break-inside: avoid;
            }}

            img {{
                max-height: 400px;
            }}
        }}

        @media (max-width: 768px) {{
            body {{
                padding: 10px;
            }}

            .health-score-container {{
                flex-direction: column;
                text-align: center;
            }}

            table {{
                font-size: 0.8rem;
            }}

            th, td {{
                padding: 6px 8px;
            }}
        }}
        </style>
        """

    def _image_to_base64(self, image_path: str) -> str:
        """将图片转换为 base64 编码"""
        try:
            with open(image_path, 'rb') as f:
                image_data = f.read()
            return base64.b64encode(image_data).decode('utf-8')
        except Exception as e:
            logger.warning(f"图片转 base64 失败: {image_path}, 错误: {e}")
            return ""

    def _markdown_to_html(self, markdown_text: str) -> str:
        """简单的 Markdown 转 HTML"""
        lines = markdown_text.split('\n')
        html_lines = []
        in_code_block = False
        in_table = False
        table_lines = []

        for line in lines:
            # 代码块处理
            if line.startswith('```'):
                if in_code_block:
                    html_lines.append('</pre>')
                    in_code_block = False
                else:
                    html_lines.append('<pre>')
                    in_code_block = True
                continue

            if in_code_block:
                html_lines.append(line)
                continue

            # 表格处理
            if line.startswith('|'):
                if not in_table:
                    in_table = True
                    table_lines = ['<table>']
                # 跳过分隔行
                if '---' in line or '------' in line:
                    continue
                # 解析表格行
                cells = [c.strip() for c in line.split('|')[1:-1]]
                if cells:
                    if len(table_lines) == 1:  # 表头
                        table_lines.append('<tr>' + ''.join(f'<th>{c}</th>' for c in cells) + '</tr>')
                    else:
                        table_lines.append('<tr>' + ''.join(f'<td>{c}</td>' for c in cells) + '</tr>')
                continue
            else:
                if in_table:
                    table_lines.append('</table>')
                    html_lines.extend(table_lines)
                    in_table = False
                    table_lines = []

            # 标题处理
            if line.startswith('# '):
                html_lines.append(f'<h1>{line[2:]}</h1>')
            elif line.startswith('## '):
                html_lines.append(f'<h2>{line[3:]}</h2>')
            elif line.startswith('### '):
                html_lines.append(f'<h3>{line[4:]}</h3>')
            elif line.startswith('#### '):
                html_lines.append(f'<h4>{line[5:]}</h4>')
            # 列表处理
            elif line.startswith('- ') or line.startswith('* '):
                content = line[2:]
                # 处理加粗
                content = self._process_inline_formatting(content)
                html_lines.append(f'<li>{content}</li>')
            # 图片处理
            elif line.startswith('!['):
                match = re.match(r'!\[(.*?)\]\((.*?)\)', line)
                if match:
                    alt, src = match.groups()
                    html_lines.append(f'<div class="chart-container"><img src="{src}" alt="{alt}"/><div class="chart-caption">{alt}</div></div>')
                else:
                    html_lines.append(line)
            # 普通段落
            elif line.strip():
                content = self._process_inline_formatting(line)
                html_lines.append(f'<p>{content}</p>')
            else:
                html_lines.append('')

        # 关闭未关闭的表格
        if in_table:
            table_lines.append('</table>')
            html_lines.extend(table_lines)

        return '\n'.join(html_lines)

    def _process_inline_formatting(self, text: str) -> str:
        """处理行内格式：加粗、斜体、代码"""
        # 加粗 **text**
        text = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', text)
        # 斜体 *text*
        text = re.sub(r'\*(.*?)\*', r'<em>\1</em>', text)
        # 行内代码 `code`
        text = re.sub(r'`(.*?)`', r'<code>\1</code>', text)
        return text

    def _generate_health_score_html(self) -> str:
        """生成健康度评分 HTML"""
        health = self._health_score()
        grade_class = f"grade-{health['grade'].lower()}"

        details_html = []
        for key, value in health['details'].items():
            score = value.get('score', 0)
            progress_class = 'high' if score >= 15 else 'medium' if score >= 10 else 'low'
            details_html.append(f"""
                <div class="health-detail-item">
                    <span>{key.capitalize()}</span>
                    <div style="display: flex; align-items: center; gap: 10px;">
                        <span>{score}/20</span>
                        <div class="progress-bar">
                            <div class="progress-bar-fill {progress_class}" style="width: {score * 5}%"></div>
                        </div>
                    </div>
                </div>
            """)

        return f"""
        <div class="health-score-container">
            <div class="health-score-circle {grade_class}">
                <div>{health['score']}</div>
                <div class="label">等级 {health['grade']}</div>
            </div>
            <div class="health-details">
                <h4>数据健康度详情</h4>
                {''.join(details_html)}
            </div>
        </div>
        """

    def generate_markdown(self) -> str:
        """
        生成 Markdown 格式报告

        结构:
        1. 报告标题 + 元信息
        2. 执行摘要 (Executive Summary)
        3. 数据质量概览 (如果有)
        4. 数据清洗摘要 (如果有)
        5. 基础分析 (描述性统计、分布、相关性、分组)
        6. 深度分析 (统计检验 + 回归 + 聚类 + 时序)
           — 每个分析模块独立一节，图表以 ![描述](路径) 引用
        7. 智能建议汇总 (分优先级)
        8. 数据健康度评分卡
        9. 附录: 分析方法说明
        """
        lines = []

        # 1. 报告标题 + 元信息
        lines.append(f"# {self.title}")
        lines.append(f"\n**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"**数据规模**: {self.df.shape[0]} 行 x {self.df.shape[1]} 列")
        lines.append(f"**数据列**: {', '.join(self.df.columns)}")

        # 2. 执行摘要
        lines.append("\n---")
        lines.append("\n## 执行摘要")
        lines.append(self._generate_executive_summary())

        # 3. 数据质量概览
        if self._quality_text:
            lines.append("\n---")
            lines.append("\n## 数据质量概览")
            lines.append(self._quality_text)

        # 4. 数据清洗摘要
        if self._cleaning_text:
            lines.append("\n---")
            lines.append("\n## 数据清洗摘要")
            lines.append(self._cleaning_text)

        # 5. 基础分析
        if self._basic_sections:
            lines.append("\n---")
            lines.append("\n## 基础分析")
            for section in self._basic_sections:
                lines.append(section)

        # 6. 深度分析
        if self._deep_sections:
            lines.append("\n---")
            lines.append("\n## 深度分析")
            for section in self._deep_sections:
                lines.append(section)

        # 7. 智能建议汇总
        business_suggestions = self._generate_business_suggestions()
        if business_suggestions:
            lines.append("\n---")
            lines.append("\n## 智能建议汇总")
            priority_icons = {"high": "[!!]", "medium": "🟡", "low": "🔵"}
            for i, sugg in enumerate(business_suggestions, 1):
                priority = sugg.get('priority', 'low')
                icon = priority_icons.get(priority, "🔵")
                lines.append(f"\n### {i}. {icon} {sugg['title']}")
                lines.append(f"**类别**: {sugg['category']} | **优先级**: {priority.upper()}")
                lines.append(f"\n{sugg['detail']}")
                if sugg.get('related_analyses'):
                    lines.append(f"\n**相关分析**: {', '.join(sugg['related_analyses'])}")

        # 8. 数据健康度评分卡
        lines.append("\n---")
        lines.append("\n## 数据健康度评分卡")
        health = self._health_score()
        lines.append(f"\n**总评分**: {health['score']}/100")
        lines.append(f"**等级**: {health['grade']}")
        lines.append("\n**各维度得分**:")
        for key, value in health['details'].items():
            lines.append(f"- {key.capitalize()}: {value.get('score', 0)}/20")

        # 9. 附录
        lines.append("\n---")
        lines.append("\n## 附录: 分析方法说明")
        lines.append("\n本报告使用了以下分析方法:")
        lines.append("- **描述性统计**: 均值、中位数、标准差等基础统计量")
        lines.append("- **相关性分析**: Pearson 相关系数")
        lines.append("- **正态性检验**: Shapiro-Wilk / Kolmogorov-Smirnov 检验")
        lines.append("- **t 检验**: 独立样本 t 检验")
        lines.append("- **ANOVA**: 单因素方差分析")
        lines.append("- **卡方检验**: 分类变量独立性检验")
        lines.append("- **线性回归**: 最小二乘法 (OLS)")
        lines.append("- **逻辑回归**: 二分类预测模型")
        lines.append("- **K-Means 聚类**: 基于距离的聚类算法")
        lines.append("- **DBSCAN**: 基于密度的聚类算法")
        lines.append("- **时序分解**: 趋势 + 季节性 + 残差分解")

        lines.append(f"\n---\n*报告生成于 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*")

        return "\n".join(lines)

    def generate_html(self, inline_images: bool = True) -> str:
        """
        生成 HTML 格式报告

        特性:
        - 自带 CSS 样式 (内嵌 style 标签，无外部依赖)
        - 响应式布局
        - 图表 base64 内嵌 (inline_images=True) 或文件引用
        - 表格样式美化
        - 健康度评分卡可视化 (CSS 进度条)
        - 建议按优先级颜色标记 (红/黄/蓝)
        - 支持 theme 参数切换样式
        - 打印友好 (@media print)
        """
        css = self._get_base_css()

        # 构建 HTML 内容
        content_parts = []

        # 元信息
        content_parts.append(f"""
        <div class="meta-info">
            <p><strong>生成时间</strong>: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
            <p><strong>数据规模</strong>: {self.df.shape[0]} 行 × {self.df.shape[1]} 列</p>
            <p><strong>数据列</strong>: {html_module.escape(', '.join(self.df.columns))}</p>
        </div>
        """)

        # 执行摘要
        content_parts.append("<div class='executive-summary'>")
        content_parts.append("<h3>📋 执行摘要</h3>")
        content_parts.append(self._markdown_to_html(self._generate_executive_summary()))
        content_parts.append("</div>")

        # 数据质量概览
        if self._quality_text:
            content_parts.append("<hr class='section-divider'>")
            content_parts.append("<h2>数据质量概览</h2>")
            content_parts.append(self._markdown_to_html(self._quality_text))

        # 数据清洗摘要
        if self._cleaning_text:
            content_parts.append("<hr class='section-divider'>")
            content_parts.append("<h2>数据清洗摘要</h2>")
            content_parts.append(self._markdown_to_html(self._cleaning_text))

        # 基础分析
        if self._basic_sections:
            content_parts.append("<hr class='section-divider'>")
            content_parts.append("<h2>基础分析</h2>")
            for section in self._basic_sections:
                content_parts.append(self._markdown_to_html(section))

        # 深度分析
        if self._deep_sections:
            content_parts.append("<hr class='section-divider'>")
            content_parts.append("<h2>深度分析</h2>")
            for section in self._deep_sections:
                content_parts.append(self._markdown_to_html(section))

        # 图表
        if self._chart_files:
            content_parts.append("<hr class='section-divider'>")
            content_parts.append("<h2>可视化图表</h2>")
            for chart_path in self._chart_files:
                if os.path.exists(chart_path):
                    if inline_images:
                        img_data = self._image_to_base64(chart_path)
                        if img_data:
                            ext = os.path.splitext(chart_path)[1].lower().replace('.', '')
                            if ext == 'jpg':
                                ext = 'jpeg'
                            img_src = f"data:image/{ext};base64,{img_data}"
                            content_parts.append(f'<div class="chart-container"><img src="{img_src}" alt="{os.path.basename(chart_path)}"/><div class="chart-caption">{os.path.basename(chart_path)}</div></div>')
                    else:
                        content_parts.append(f'<div class="chart-container"><img src="{chart_path}" alt="{os.path.basename(chart_path)}"/><div class="chart-caption">{os.path.basename(chart_path)}</div></div>')

        # 智能建议汇总
        business_suggestions = self._generate_business_suggestions()
        if business_suggestions:
            content_parts.append("<hr class='section-divider'>")
            content_parts.append("<h2>💡 智能建议汇总</h2>")
            for i, sugg in enumerate(business_suggestions, 1):
                priority = sugg.get('priority', 'low')
                content_parts.append(f"""
                <div class="suggestion-card {priority}">
                    <span class="category">{sugg['category']}</span>
                    <h4>{i}. {sugg['title']}</h4>
                    <p>{sugg['detail']}</p>
                    <p><small><strong>相关分析</strong>: {', '.join(sugg.get('related_analyses', []))}</small></p>
                </div>
                """)

        # 数据健康度评分卡
        content_parts.append("<hr class='section-divider'>")
        content_parts.append("<h2>[i] 数据健康度评分卡</h2>")
        content_parts.append(self._generate_health_score_html())

        # 附录
        content_parts.append("<hr class='section-divider'>")
        content_parts.append("<h2>附录: 分析方法说明</h2>")
        content_parts.append("<ul>")
        content_parts.append("<li><strong>描述性统计</strong>: 均值、中位数、标准差等基础统计量</li>")
        content_parts.append("<li><strong>相关性分析</strong>: Pearson 相关系数</li>")
        content_parts.append("<li><strong>正态性检验</strong>: Shapiro-Wilk / Kolmogorov-Smirnov 检验</li>")
        content_parts.append("<li><strong>t 检验</strong>: 独立样本 t 检验</li>")
        content_parts.append("<li><strong>ANOVA</strong>: 单因素方差分析</li>")
        content_parts.append("<li><strong>卡方检验</strong>: 分类变量独立性检验</li>")
        content_parts.append("<li><strong>线性回归</strong>: 最小二乘法 (OLS)</li>")
        content_parts.append("<li><strong>逻辑回归</strong>: 二分类预测模型</li>")
        content_parts.append("<li><strong>K-Means 聚类</strong>: 基于距离的聚类算法</li>")
        content_parts.append("<li><strong>DBSCAN</strong>: 基于密度的聚类算法</li>")
        content_parts.append("<li><strong>时序分解</strong>: 趋势 + 季节性 + 残差分解</li>")
        content_parts.append("</ul>")

        # 页脚
        content_parts.append(f"""
        <div class="footer">
            <p>报告生成于 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | 数据分析流水线 v2.0</p>
        </div>
        """)

        html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{html_module.escape(self.title)}</title>
    {css}
</head>
<body>
    <h1>{html_module.escape(self.title)}</h1>
    {''.join(content_parts)}
</body>
</html>"""

        return html

    def save_html(self, file_path: str = None, inline_images: bool = True) -> str:
        """保存 HTML 报告，返回文件路径"""
        if file_path is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            file_path = os.path.join(self.output_dir, f"analysis_report_{timestamp}.html")

        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        html_content = self.generate_html(inline_images=inline_images)

        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(html_content)

        logger.info(f"HTML 报告已保存: {file_path}")
        return file_path

    def save_markdown(self, file_path: str = None) -> str:
        """保存 Markdown 报告，返回文件路径"""
        if file_path is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            file_path = os.path.join(self.output_dir, f"analysis_report_{timestamp}.md")

        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        md_content = self.generate_markdown()

        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(md_content)

        logger.info(f"Markdown 报告已保存: {file_path}")
        return file_path

    def save_pdf(self, file_path: str = None) -> str:
        """
        保存 PDF 报告

        实现:
        - 优先使用 weasyprint (pip install weasyprint)
        - 降级: 使用 pdfkit (需要 wkhtmltopdf)
        - 最终降级: 提示用户手动从 HTML 打印为 PDF

        Returns:
            str | None: 成功返回文件路径，不可用时返回 None 并 log 警告
        """
        if file_path is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            file_path = os.path.join(self.output_dir, f"analysis_report_{timestamp}.pdf")

        os.makedirs(os.path.dirname(file_path), exist_ok=True)

        # 优先尝试 weasyprint
        try:
            from weasyprint import HTML
            html_content = self.generate_html(inline_images=True)
            HTML(string=html_content).write_pdf(file_path)
            logger.info(f"PDF 报告已保存 (weasyprint): {file_path}")
            return file_path
        except ImportError:
            logger.debug("weasyprint 未安装，尝试 pdfkit")
        except Exception as e:
            logger.debug(f"weasyprint 生成 PDF 失败: {e}")

        # 降级尝试 pdfkit
        try:
            import pdfkit
            html_path = self.save_html(inline_images=True)
            pdfkit.from_file(html_path, file_path)
            logger.info(f"PDF 报告已保存 (pdfkit): {file_path}")
            return file_path
        except ImportError:
            logger.debug("pdfkit 未安装")
        except Exception as e:
            logger.debug(f"pdfkit 生成 PDF 失败: {e}")

        # 最终降级: 保存 HTML 并提示用户
        html_path = self.save_html(inline_images=True)
        logger.warning(f"PDF 生成不可用。已保存 HTML 报告: {html_path}")
        logger.warning("请手动打开 HTML 文件并使用浏览器打印功能保存为 PDF")
        return None

    def generate(self) -> Dict[str, Any]:
        """
        生成完整报告包

        Returns:
            {
                "markdown": str,
                "html": str,
                "charts": list[str],      # 所有图表路径
                "suggestions": list[dict], # 建议列表
                "health_score": dict,
                "executive_summary": str,
            }
        """
        business_suggestions = self._generate_business_suggestions()

        return {
            "markdown": self.generate_markdown(),
            "html": self.generate_html(inline_images=True),
            "charts": self._chart_files.copy(),
            "suggestions": business_suggestions,
            "health_score": self._health_score(),
            "executive_summary": self._generate_executive_summary(),
        }


# ==================== 测试代码 ====================

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')

    # 添加项目路径
    sys.path.insert(0, os.path.dirname(__file__))

    try:
        from report_generator import ReportGenerator
        from deep_analyzer import DeepAnalyzer
    except ImportError as e:
        logger.error(f"导入依赖模块失败: {e}")
        logger.error("请确保 report_generator.py 和 deep_analyzer.py 在当前目录")
        sys.exit(1)

    logger.info("=" * 60)
    logger.info("创建合成测试数据 (~200行)")
    logger.info("=" * 60)

    np.random.seed(42)
    n = 200

    # 创建合成数据 (使用非正态分布触发更多建议规则)
    test_data = {
        "id": list(range(1, n + 1)),
        "name": [f"员工{i}" for i in range(1, n + 1)],
        "age": np.random.exponential(10, n).astype(int).clip(18, 65),
        "salary": np.random.lognormal(9, 0.5, n),
        "city": np.random.choice(["北京", "上海", "广州", "深圳"], n),
        "department": np.random.choice(["技术", "市场", "销售", "财务"], n),
        "years_experience": np.random.uniform(1, 20, n),
        "performance_score": np.random.uniform(60, 100, n),
        "is_promoted": np.random.choice([0, 1], n, p=[0.7, 0.3]),
        "date": pd.date_range('2024-01-01', periods=n, freq='D'),
    }

    # 添加相关性
    for i in range(n):
        test_data["salary"][i] += test_data["years_experience"][i] * 500
        test_data["salary"][i] += test_data["performance_score"][i] * 50
        if test_data["city"][i] == "北京":
            test_data["salary"][i] += 2000

    df = pd.DataFrame(test_data)
    logger.info(f"测试数据: {len(df)} 行 x {len(df.columns)} 列")

    # 创建输出目录
    output_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'outputs', 'reports')
    os.makedirs(output_dir, exist_ok=True)

    logger.info("\n" + "=" * 60)
    logger.info("1. 基础分析 (ReportGenerator)")
    logger.info("=" * 60)

    gen = ReportGenerator(df, "员工数据分析报告")
    gen.add_descriptive_stats()
    gen.add_categorical_distribution()
    gen.add_correlation_analysis()
    gen.add_group_analysis(group_by='department', value_cols=['salary', 'age'])

    logger.info("\n" + "=" * 60)
    logger.info("2. 深度分析 (DeepAnalyzer)")
    logger.info("=" * 60)

    chart_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'outputs', 'charts')
    analyzer = DeepAnalyzer(df, output_dir=chart_dir, title="深度分析报告")

    # 正态性检验
    logger.info("[2.1] 正态性检验...")
    analyzer.add_normality_test(columns=["age", "salary", "years_experience"])

    # t 检验
    logger.info("[2.2] t 检验...")
    analyzer.add_t_test(value_col="performance_score", group_col="is_promoted")

    # ANOVA
    logger.info("[2.3] ANOVA...")
    analyzer.add_anova(value_col="salary", group_col="department")

    # 卡方检验
    logger.info("[2.4] 卡方检验...")
    analyzer.add_chi_square(col1="city", col2="department")

    # 线性回归
    logger.info("[2.5] 线性回归...")
    analyzer.add_linear_regression(
        target="salary",
        features=["age", "years_experience", "performance_score"]
    )

    # 逻辑回归
    logger.info("[2.6] 逻辑回归...")
    analyzer.add_logistic_regression(
        target="is_promoted",
        features=["age", "years_experience", "performance_score", "salary"]
    )

    # K-Means 聚类
    logger.info("[2.7] K-Means 聚类...")
    analyzer.add_kmeans_clustering(features=["age", "years_experience", "performance_score"])

    # 时序分解
    logger.info("[2.8] 时序分解...")
    analyzer.add_time_series_decomposition(date_col="date", value_col="salary")

    logger.info("\n" + "=" * 60)
    logger.info("3. 统一报告 (AnalysisReport)")
    logger.info("=" * 60)

    # 创建统一报告
    report = AnalysisReport(df, title="员工数据综合分析报告", output_dir=output_dir, theme="default")
    report.add_basic_report(gen)
    report.add_deep_analysis(analyzer)
    report.add_quality_report("数据质量良好，缺失值比例 < 1%")
    report.add_cleaning_summary("已处理 3 个异常值，填充 5 个缺失值")

    # 生成报告
    logger.info("[3.1] 生成 Markdown 报告...")
    md_path = os.path.join(output_dir, "analysis_report.md")
    report.save_markdown(md_path)

    logger.info("[3.2] 生成 HTML 报告 (base64 内嵌图表)...")
    html_path = os.path.join(output_dir, "analysis_report.html")
    report.save_html(html_path, inline_images=True)

    logger.info("[3.3] 尝试生成 PDF 报告...")
    pdf_path = os.path.join(output_dir, "analysis_report.pdf")
    result_path = report.save_pdf(pdf_path)
    if result_path is None:
        logger.info("PDF 生成不可用，请查看 HTML 报告")

    # 获取完整报告包
    logger.info("[3.4] 生成完整报告包...")
    result = report.generate()

    logger.info("\n" + "=" * 60)
    logger.info("报告生成完成!")
    logger.info("=" * 60)
    logger.info(f"Markdown: {md_path}")
    logger.info(f"HTML: {html_path}")
    if result_path:
        logger.info(f"PDF: {result_path}")
    logger.info(f"图表数量: {len(result['charts'])}")
    logger.info(f"智能建议数量: {len(result['suggestions'])}")
    logger.info(f"数据健康度评分: {result['health_score']['score']}/100 (等级 {result['health_score']['grade']})")

    # 打印智能建议
    logger.info("\n智能建议汇总:")
    for i, sugg in enumerate(result['suggestions'][:5], 1):
        logger.info(f"  {i}. [{sugg['priority'].upper()}] {sugg['title']} ({sugg['category']})")