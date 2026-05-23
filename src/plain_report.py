"""
v3.0 通俗易懂报告生成器

将专业统计分析结果翻译为普通人能看懂的大白话报告。
"""

import os
import re
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional

import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)


class PlainReportGenerator:
    """
    通俗报告生成器
    
    把专业统计结果翻译成：
    - "这是什么" → 这个分析方法干了什么
    - "发现了什么" → 用日常语言解释结果
    - "意味着什么" → 对普通读者的影响/意义
    """

    def __init__(self, df: pd.DataFrame, title: str = "数据分析报告（通俗版）"):
        self.df = df
        self.title = title
        self._sections_text = []     # 原始 sections
        self._suggestions = []       # all_suggestions
        self._health = None          # health_score
        self._quality_score = None
        self._cleaning_info = {}
        self._charts = []
        self._column_descriptions = {}  # 列名 → 通俗描述

    # ==================== 数据注入 ====================

    def set_deep_analysis(self, deep_analyzer) -> "PlainReportGenerator":
        """注入深度分析结果"""
        if hasattr(deep_analyzer, 'sections'):
            self._sections_text = deep_analyzer.sections.copy()
        if hasattr(deep_analyzer, 'all_suggestions'):
            self._suggestions = deep_analyzer.all_suggestions.copy()
        if hasattr(deep_analyzer, 'chart_files'):
            self._charts = deep_analyzer.chart_files.copy()
        return self

    def set_health_score(self, health: dict) -> "PlainReportGenerator":
        """注入健康度评分"""
        self._health = health
        return self

    def set_quality_score(self, score: float) -> "PlainReportGenerator":
        """注入原始质量评分"""
        self._quality_score = score
        return self

    def set_cleaning_info(self, info: dict) -> "PlainReportGenerator":
        """注入清洗信息"""
        self._cleaning_info = info
        return self

    def set_column_names(self, descriptions: dict) -> "PlainReportGenerator":
        """手动设置列名描述 {列名: 通俗名称}"""
        self._column_descriptions.update(descriptions)
        return self

    # ==================== 列名智能翻译 ====================

    def _friendly_name(self, col: str) -> str:
        """把列名翻译成通俗中文"""
        if col in self._column_descriptions:
            return self._column_descriptions[col]
        
        # 下划线转空格，驼峰转空格
        name = re.sub(r'([a-z])([A-Z])', r'\1 \2', col)
        name = name.replace('_', ' ')
        
        # 常见术语映射
        translations = {
            'R2': '解释力',
            'R squared': '解释力',
            'p value': '可信度',
            'p value': '可信度',
            'VIF': '共线性指标',
            'ANOVA': '分组差异检验',
            'Chi square': '关联性检验',
            'DBSCAN': '密度聚类',
            'K-Means': '聚类分析',
            'PCA': '主成分分析',
            'Silhouette': '轮廓系数',
            'Standard Deviation': '波动程度',
            'Mean': '平均值',
            'Median': '中位数',
            'Kurtosis': '峰度',
            'Skewness': '偏度',
            'IQR': '四分位距',
            'Engagement Score': '参与度评分',
            'Churn Risk': '流失风险',
            'Final Exam Score': '期末考试成绩',
            'Previous Scores': '之前成绩',
            'Hours Studied': '学习时长',
            'Attendance': '出勤率',
            'Sleep Hours': '睡眠时长',
            'Tutoring Sessions': '补课次数',
            'Content Items Watched': '观看内容数',
            'Weekly Sessions': '每周使用次数',
            'Daily Viewing Time Min': '每日观看时长',
            'Monthly Subscription Cost USD': '月订阅费用',
            'AI Feature Satisfaction': 'AI功能满意度',
        }
        
        lower_name = name.lower().strip()
        for eng, chn in translations.items():
            if eng.lower() in lower_name:
                return chn
        
        return name.strip()

    # ==================== 翻译引擎 ====================

    def _explain_health_score(self) -> str:
        """翻译健康度评分"""
        if not self._health:
            return ""
        
        score = self._health.get('score', 0)
        grade = self._health.get('grade', '?')
        details = self._health.get('details', {})
        
        grade_map = {
            'A': ('非常健康', '这份数据质量很好，分析结果值得信赖。'),
            'B': ('比较健康', '数据有一些小瑕疵，但大部分分析结果是可靠的。'),
            'C': ('一般', '数据质量中等，部分分析结果需要谨慎解读。'),
            'D': ('较差', '数据质量较差，分析结果可能不太可靠，建议先清洗数据。'),
        }
        label, meaning = grade_map.get(grade, ('未知', ''))
        
        lines = [
            f"### 数据整体评分: {score}/100 分 ({grade} 等 - {label})",
            "",
            meaning,
            "",
            "#### 评分是怎么来的？",
        ]
        
        # 质量分
        q = details.get('quality', {})
        if q.get('raw_score') is not None:
            lines.append(f"- **数据本身质量** ({q['score']}/30 分): 原始数据的好坏程度，{q['raw_score']}/100 分")
        
        # 清洗分
        c = details.get('cleaning', {})
        if c.get('deductions'):
            lines.append(f"- **清洗效果** ({c['score']}/20 分): 数据清洗后的改善程度")
            for d in c['deductions']:
                lines.append(f"  - {d}")
        elif c.get('score'):
            lines.append(f"- **清洗效果** ({c['score']}/20 分): 数据清洗效果好，没有扣分")
        
        # 分析可靠性
        a = details.get('analysis_reliability', {})
        if a.get('deductions'):
            lines.append(f"- **分析可靠性** ({a['score']}/30 分): 分析方法是否靠谱")
            for d in a['deductions']:
                lines.append(f"  - {d}")
        elif a.get('score'):
            lines.append(f"- **分析可靠性** ({a['score']}/30 分): 所有分析方法都正常工作")
        
        lines.append("")
        return "\n".join(lines)

    def _explain_r_squared(self, r2: float) -> str:
        """翻译 R² 值"""
        if r2 >= 0.8:
            return f"模型能解释 {r2:.0%} 的差异，预测非常准确"
        elif r2 >= 0.5:
            return f"模型能解释 {r2:.0%} 的差异，预测还不错"
        elif r2 >= 0.3:
            return f"模型只能解释 {r2:.0%} 的差异，预测能力一般"
        elif r2 >= 0.1:
            return f"模型只能解释 {r2:.0%} 的差异，说明这些因素不能很好地预测结果，可能还有其他更重要的因素没被考虑进去"
        else:
            return f"模型几乎不能解释任何差异（只有 {r2:.0%}），这意味着用这些变量来预测目标基本没用"

    def _explain_correlation(self, r: float) -> str:
        """翻译相关系数"""
        abs_r = abs(r)
        strength = ""
        if abs_r >= 0.8:
            strength = "非常强"
        elif abs_r >= 0.6:
            strength = "比较强"
        elif abs_r >= 0.4:
            strength = "中等"
        elif abs_r >= 0.2:
            strength = "比较弱"
        else:
            strength = "几乎没有"
        
        direction = "正相关" if r > 0 else "负相关"
        meaning = ""
        
        if abs_r >= 0.6:
            meaning = "（知道其中一个的值，就能较好地猜测另一个的值）"
        elif abs_r >= 0.3:
            meaning = "（有一定的关联，但不是绝对规律）"
        
        return f"{strength}的{direction} {meaning}"

    def _translate_section(self, section_text: str) -> str:
        """翻译单个分析 section — 支持多种文本格式"""
        text = section_text
        lines = []
        
        # ===== 线性回归 (优先检查，因为包含数据最多) =====
        if ('线性回归' in text or '回归分析' in text) and ('R' in text and ('系数' in text or 'coef' in text.lower())):
            return self._translate_regression(text)
        
        # ===== 正态性检验 =====
        if '正态性' in text and ('Shapiro' in text or 'Kolmogorov' in text or 'p' in text):
            return self._translate_normality(text)
        
        # ===== 相关性分析 =====
        elif '相关性' in text or 'Pearson' in text:
            return self._translate_correlation(text)
        
        # ===== ANOVA =====
        elif 'ANOVA' in text or '方差分析' in text:
            return self._translate_anova(text)
        
        # ===== 卡方检验 =====
        elif '卡方' in text or '独立性检验' in text or 'Chi' in text:
            return self._translate_chisquare(text)
        
        # ===== K-Means =====
        elif 'K-Means' in text and ('聚类' in text or 'cluster' in text.lower()):
            return self._translate_kmeans(text)
        
        # ===== DBSCAN =====
        elif 'DBSCAN' in text:
            return self._translate_dbscan(text)
        
        # ===== 描述性统计 =====
        elif '描述性统计' in text:
            return self._translate_descriptive()
        
        return ""
    
    def _translate_normality(self, text: str) -> str:
        """翻译正态性检验"""
        lines = [
            "### 数据分布是否规律？",
            "",
            "这个检查在看数据是不是呈'钟形曲线'分布（中间多，两头少）。",
            "",
            "**为什么重要**: 很多分析方法要求数据大致呈正态分布，不满足的话，结果可能不太准确。",
            "",
        ]
        
        # 按行解析，提取每列的检验结果
        normal_items = []
        not_normal_items = []
        
        # 匹配 "列名 ... p=值 ... 正态/不正态" 格式
        # 格式1: "| col | stat | p | result |"
        # 格式2: "col: W=xxx, p=xxx, 正态"
        table_rows = re.findall(r'\|\s*(\w[\w\s]*?)\s*\|.*?\|\s*([\d.]+)\s*\|.*?\|\s*(\S+)', text)
        if table_rows:
            for col, p_str, result in table_rows:
                col = col.strip()
                if col in ('列名', '变量', 'Column', '指标', ''):
                    continue
                fn = self._friendly_name(col)
                try:
                    p = float(p_str)
                except ValueError:
                    continue
                is_normal = '正态' in result or 'normal' in result.lower()
                if is_normal:
                    normal_items.append(f"  - **{fn}**: 分布正常")
                else:
                    not_normal_items.append(f"  - **{fn}**: 分布不太正常")
        else:
            # 备选: 提取所有列名 + p值
            p_blocks = re.findall(r'([\w]+)\s*[:：]\s*.*?p\s*[≈=]\s*([\d.]+)', text)
            for col, p_str in p_blocks:
                fn = self._friendly_name(col)
                if fn.lower() in ('shapiro', 'kolmogorov', 'ks', 'statistic'):
                    continue
                try:
                    p = float(p_str)
                except ValueError:
                    continue
                if p > 0.05:
                    normal_items.append(f"  - **{fn}**: 分布正常")
                else:
                    not_normal_items.append(f"  - **{fn}**: 分布不太正常")
        
        if normal_items:
            lines.append("**分布正常的** (分析结果更可信):")
            lines.extend(normal_items)
            lines.append("")
        if not_normal_items:
            lines.append("**分布不太正常的** (部分分析结果需谨慎参考):")
            lines.extend(not_normal_items)
            lines.append("")
        
        lines.append("> 分布不正常不代表数据有问题！只是说某些分析方法可能需要调整。")
        lines.append("")
        return "\n".join(lines)
    
    def _translate_regression(self, text: str) -> str:
        """翻译线性回归"""
        lines = [
            "### 什么因素影响结果最大？",
            "",
            "回归分析就像在问：'如果我改变了 A，B 会怎么变？'",
            "",
        ]
        
        # 提取目标
        target_match = re.search(r'目标[：:]\s*(\S+)', text)
        target = ""
        if target_match:
            target = self._friendly_name(target_match.group(1))
            lines.append(f"**我们想预测的是**: {target}")
            lines.append("")
        
        # 提取 R²
        r2_match = re.search(r'R[²2]\s*[≈=:]\s*([\d.]+)', text)
        r2 = None
        if r2_match:
            try:
                r2 = float(r2_match.group(1))
                lines.append(f"**预测准确度**: {self._explain_r_squared(r2)}")
                lines.append("")
            except ValueError:
                pass
        
        # 提取系数 - 搜索表格格式
        # 格式: | 变量 | 系数 | 标准误 | t值 | p值 | 显著性 |
        coef_rows = re.findall(
            r'\|\s*([\w][\w\s]*?)\s*\|\s*(-?[\d.]+)\s*\|.*?\|\s*(-?[\d.]+)\s*\|\s*(\S+)',
            text
        )
        
        significant = []
        not_sig = []
        
        for name, coef_str, p_str, sig in coef_rows:
            name = name.strip()
            if name.lower() in ('const', 'intercept', '常数项', '变量', '系数', '标准误', 't值', 'p值', '显著性'):
                continue
            try:
                coef_val = float(coef_str)
                p_val = float(p_str)
            except ValueError:
                continue
            
            fn = self._friendly_name(name)
            direction = "增加" if coef_val > 0 else "减少"
            magnitude = abs(coef_val)
            
            if p_val < 0.05:
                if magnitude >= 1:
                    desc = f"  - **{fn}**: 每增加 1 个单位，{target}平均{direction} **{magnitude:.1f}** 个单位"
                else:
                    desc = f"  - **{fn}**: 有显著影响（{direction}方向），幅度 {magnitude:.3f}"
                significant.append(desc)
            else:
                not_sig.append(f"  - **{fn}**: 影响不明确（数据不足以确认）")
        
        if significant:
            lines.append("**有显著影响的因素**:")
            lines.extend(significant)
            lines.append("")
        if not_sig:
            lines.append("**没有发现显著影响的因素**:")
            lines.extend(not_sig)
            lines.append("")
            lines.append("> '不显著'不代表没影响，只是在这份数据里没有足够证据证明。")
        
        # VIF 警告
        if 'VIF' in text and ('> 10' in text or '>10' in text):
            vif_cols = re.findall(r'(\w[\w\s]*?)\s+VIF\s*[≈=:]\s*([\d.]+)\s*>', text)
            if vif_cols:
                col_names = ', '.join(self._friendly_name(c[0].strip()) for c in vif_cols[:3])
                lines.append("")
                lines.append(f"> [!] **注意**: {col_names} 之间存在很强的相似性，可能导致'谁影响更大'判断不准。")
        
        lines.append("")
        return "\n".join(lines)
    
    def _translate_correlation(self, text: str) -> str:
        """翻译相关性分析"""
        lines = [
            "### 哪些指标之间有关系？",
            "",
            "相关性分析帮我们找出：某个指标变化时，另一个指标是否也跟着变化。",
            "",
            "- **正相关**: A 涨了，B 也跟着涨（比如学习时间越长，成绩越好）",
            "- **负相关**: A 涨了，B 反而跌（比如打游戏越多，成绩越差）",
            "- **接近 0**: 基本没关系",
            "",
        ]
        
        # 提取相关对: "A 与 B: r=0.xx"
        corr_pairs = re.findall(
            r'([\w][\w\s]*?)\s*[与和]\s*([\w][\w\s]*?)\s*[：:]\s*r\s*[≈=:]\s*(-?[\d.]+)',
            text
        )
        
        if corr_pairs:
            lines.append("**发现的关系** (只列比较有意义的):")
            has_any = False
            for a, b, r_str in corr_pairs:
                a, b = a.strip(), b.strip()
                try:
                    r = float(r_str)
                except ValueError:
                    continue
                if abs(r) < 0.2:
                    continue
                has_any = True
                fa, fb = self._friendly_name(a), self._friendly_name(b)
                arrow = "一同上升" if r > 0 else "此消彼长"
                lines.append(f"  - **{fa}** 和 **{fb}** 有{self._explain_correlation(r)} (r={r:.2f})，{arrow}")
            if not has_any:
                lines.append("  - 没有发现特别强的关联，各指标相对独立。")
        else:
            # 备选: 从 HTML 表格中提取
            lines.append("  - 详细相关系数请参考专业报告中的热力图。")
        
        lines.append("")
        return "\n".join(lines)
    
    def _translate_anova(self, text: str) -> str:
        """翻译方差分析"""
        lines = [
            "### 不同分组之间有差异吗？",
            "",
            "方差分析（ANOVA）就是比较：不同类别的东西，数值上有没有明显区别。",
            "",
            "比如：'不同会员等级的用户，消费金额是否有差异？'",
            "",
        ]
        
        # 提取结果
        f_matches = re.findall(r'F\s*[≈=:]\s*([\d.]+).*?p\s*[≈=:]\s*([\d.]+)', text)
        # 也提取 ~ 分隔的目标~变量
        target_var = re.search(r'([\w]+)\s*~\s*([\w]+)', text)
        if target_var:
            lines.append(f"**比较的是**: 按 **{self._friendly_name(target_var.group(2))}** 分组，看 **{self._friendly_name(target_var.group(1))}** 有没有区别")
            lines.append("")
        
        for f_str, p_str in f_matches[:3]:
            try:
                f_val = float(f_str)
                p_val = float(p_str)
            except ValueError:
                continue
            if p_val < 0.05:
                lines.append(f"- **有显著差异** (p={p_val:.4f}): 不同分组之间存在明显区别，这不是巧合。")
            else:
                lines.append(f"- **没有显著差异** (p={p_val:.4f}): 分组之间的差异可能是随机的。")
        
        lines.append("")
        return "\n".join(lines)
    
    def _translate_chisquare(self, text: str) -> str:
        """翻译卡方检验"""
        lines = [
            "### 两个分类指标之间有关联吗？",
            "",
            "卡方检验用来判断两个分类指标是否有关联。",
            "比如：'使用什么平台'和'选择什么会员等级'之间有关系吗？'",
            "",
        ]
        
        # 提取交叉变量
        cross_match = re.findall(r'([\w]+)\s*[×x]\s*([\w]+)', text)
        if cross_match:
            a, b = self._friendly_name(cross_match[0][0]), self._friendly_name(cross_match[0][1])
            lines.append(f"**比较的是**: **{a}** 和 **{b}** 之间是否有关联")
            lines.append("")
        
        # 提取 p 值
        p_matches = re.findall(r'p\s*[≈= value]+\s*([\d.]+)', text)
        if p_matches:
            try:
                p = float(p_matches[0])
                if p < 0.05:
                    lines.append("- **有关联**: 这两个指标之间确实有关系，不是巧合。")
                else:
                    lines.append("- **没有发现关联**: 这两个指标之间看起来是独立的。")
            except ValueError:
                pass
        
        lines.append("")
        return "\n".join(lines)
    
    def _translate_kmeans(self, text: str) -> str:
        """翻译 K-Means"""
        lines = [
            "### 数据可以分成几类人/几组？",
            "",
            "聚类分析就是在不看标签的情况下，把相似的数据自动分到一组。",
            "就像把一堆混在一起的水果自动分成'苹果'、'橘子'、'香蕉'三堆。",
            "",
        ]
        
        # 轮廓系数
        sil_match = re.search(r'轮廓系数\s*[：:≈=]*\s*([\d.]+)', text)
        if sil_match:
            try:
                sil = float(sil_match.group(1))
                if sil >= 0.5:
                    lines.append(f"**分组效果**: 轮廓系数 {sil:.2f}，分组效果不错，各组之间区分明显。")
                elif sil >= 0.25:
                    lines.append(f"**分组效果**: 轮廓系数 {sil:.2f}，分组有一定效果，但有些组的界限比较模糊。")
                else:
                    lines.append(f"**分组效果**: 轮廓系数 {sil:.2f}，分组效果不太好，各组之间重叠较多。")
                lines.append("")
            except ValueError:
                pass
        
        # 聚类分布 - 多种格式
        cluster_info = re.findall(r'(?:聚类|Cluster)\s*(\d+)\s*[|:：]?\s*(\d+)\s*[|:：]?\s*([\d.]+)%', text)
        if not cluster_info:
            cluster_info = re.findall(r'(\d+)\s*\|\s*(\d+)\s*\|\s*([\d.]+)%', text)
        
        if cluster_info:
            lines.append("**各组人数**:")
            for cid, count, pct in cluster_info:
                lines.append(f"  - 第 {cid} 组: {count} 条记录 ({pct}%)")
            lines.append("")
        
        lines.append("**怎么用**: 可以根据分组结果，对不同组的数据采用不同的策略。")
        lines.append("")
        return "\n".join(lines)
    
    def _translate_dbscan(self, text: str) -> str:
        """翻译 DBSCAN"""
        lines = [
            "### 有没有异常的'小群体'？",
            "",
            "DBSCAN 是另一种分组方式，它擅长找出数据中的'异常小群体'和'孤立的点'。",
            "",
        ]
        
        if '未发现有效聚类结构' in text or '未发现' in text:
            lines.append("**结果**: 数据比较均匀，没有发现明显的'小群体'或异常集群。")
            lines.append("")
            lines.append("**这意味着什么**: 数据中的各个记录都差不多，不存在特别异常的子群体。")
            lines.append("这不代表数据不好——只是说明没有明显的'圈层'结构。")
        else:
            noise_match = re.search(r'噪声[点]?\s*(\d+)\s*个?\s*\(([\d.]+)%\)', text)
            n_clusters = re.search(r'发现\s*(\d+)\s*个聚类', text)
            if n_clusters:
                lines.append(f"**结果**: 发现了 **{n_clusters.group(1)} 个** 不同的群体。")
            if noise_match:
                lines.append(f"其中有 **{noise_match.group(1)} 条** 记录被标记为'噪声'（异常点，占 {noise_match.group(2)}%）。")
            lines.append("")
        
        lines.append("")
        return "\n".join(lines)
    
    def _translate_descriptive(self) -> str:
        """翻译描述性统计"""
        lines = [
            "### 数据的基本情况",
            "",
            "先来看看每个数值指标的概况：",
            "",
        ]
        
        numeric_cols = self.df.select_dtypes(include='number').columns[:8]
        for col in numeric_cols:
            fn = self._friendly_name(col)
            mean_val = self.df[col].mean()
            std_val = self.df[col].std()
            min_val = self.df[col].min()
            max_val = self.df[col].max()
            lines.append(f"- **{fn}**: 平均 {mean_val:.1f}，波动范围 {std_val:.1f}，最小 {min_val:.1f}，最大 {max_val:.1f}")
        lines.append("")
        return "\n".join(lines)

    def _translate_suggestions(self) -> str:
        """翻译建议为通俗语言"""
        if not self._suggestions:
            return ""
        
        lines = [
            "### 给你的建议（大白话版）",
            "",
            "以下是分析中发现的问题和建议，用大白话解释：",
            "",
        ]
        
        seen = set()
        for s in self._suggestions:
            finding = s.get('finding', '')
            analysis = s.get('analysis', '')
            
            # 避免重复
            key = finding[:50]
            if key in seen:
                continue
            seen.add(key)
            
            lines.append(f"#### 关于 {analysis}")
            
            translated_any = False
            
            # 翻译常见 finding 模式
            if re.search(r'非正态', finding):
                lines.append("- 数据的分布不是标准的钟形曲线。简单说：部分分析方法的结果可能不够精确，但总体结论还是可以参考的。")
                translated_any = True
            
            if re.search(r'共线性|VIF', finding):
                lines.append("- 有两个因素太相似了（高度相关），导致分析无法准确判断'到底是谁在影响结果'。建议：只保留其中一个，或者用更高级的分析方法。")
                translated_any = True
            
            if re.search(r'残差.*正态', finding) or re.search(r'正态性', finding):
                lines.append("- 回归模型的'误差分布'不太理想。简单说：预测值和实际值之间的偏差不太规律。这不影响大方向，但具体数字可能有偏差。")
                translated_any = True
            
            if re.search(r'R[²2].*0\.\d{2}', finding):
                r2_match = re.search(r'R[²2]\s*[=≈]\s*([\d.]+)', finding)
                if r2_match:
                    r2 = float(r2_match.group(1))
                    if r2 < 0.1:
                        lines.append("- 模型的预测能力很差。建议寻找其他影响结果的因素，或者换一种分析思路。")
                        translated_any = True
                    elif r2 < 0.3:
                        lines.append("- 模型的预测能力一般。说明选中的因素只能解释结果的一小部分。")
                        translated_any = True
            
            # 如果没匹配到特定模式，输出原始建议
            raw_suggestions = s.get('suggestions', [])
            for sug in raw_suggestions:
                if 'PCA' in sug or '降维' in sug:
                    lines.append("- 有太多相似的因素混在一起，建议用'降维'技术把信息压缩到几个核心指标。")
                    translated_any = True
                elif 'Ridge' in sug or 'Lasso' in sug or '正则化' in sug:
                    lines.append("- 建议用更稳健的分析方法来处理因素之间的相互干扰。")
                    translated_any = True
                elif 'Box-Cox' in sug or '对数变换' in sug:
                    lines.append("- 数据分布不太理想，建议对数据做一下变换（类似于把数据'拉直'），让分析更准确。")
                    translated_any = True
            
            if not translated_any and raw_suggestions:
                lines.append(f"- {raw_suggestions[0]}")
            
            lines.append("")
        
        if not lines[-1]:
            lines.pop()
        return "\n".join(lines)

    # ==================== 报告生成 ====================

    def generate(self) -> str:
        """生成通俗报告"""
        lines = [
            f"# {self.title}",
            "",
            f"> 这份报告用大白话解释了数据分析的结果，不需要统计学知识也能看懂。",
            f"> 生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            "",
            "---",
            "",
            "## 数据概况",
            "",
            f"本次分析的数据共有 **{len(self.df)} 条记录**，包含 **{len(self.df.columns)} 个指标**。",
            "",
        ]

        # 分类/数值列数
        n_num = len(self.df.select_dtypes(include='number').columns)
        n_cat = len(self.df.select_dtypes(include='object').columns)
        lines.append(f"- 其中 **{n_num} 个数值型指标**（如分数、时长、金额等）")
        lines.append(f"- **{n_cat} 个分类型指标**（如地区、类型、等级等）")
        lines.append("")

        # 健康度
        if self._health:
            lines.append("---")
            lines.append("")
            lines.append(self._explain_health_score())

        # 翻译各 section
        if self._sections_text:
            lines.append("---")
            lines.append("")
            lines.append("## 分析结果详解")
            lines.append("")

            for section in self._sections_text:
                translated = self._translate_section(section)
                if translated and len(translated.strip()) > 10:
                    lines.append(translated)

        # 建议
        suggestions_text = self._translate_suggestions()
        if suggestions_text:
            lines.append("---")
            lines.append("")
            lines.append(suggestions_text)

        # 总结
        lines.append("---")
        lines.append("")
        lines.append("## 总结")
        lines.append("")
        
        score = self._health.get('score', 0) if self._health else 0
        if score >= 75:
            lines.append("数据整体质量不错，分析结果可以放心参考。上面的各项分析帮你从不同角度了解了这份数据的特点和规律。")
        elif score >= 60:
            lines.append("数据质量中等，部分分析结果可以参考，但也有需要注意的地方（上面已标注）。")
        else:
            lines.append("数据质量较差，建议优先处理数据问题后再做重要决策。")
        
        n_significant = sum(1 for s in self._suggestions if s.get('level') == 'significant')
        n_warning = sum(1 for s in self._suggestions if s.get('level') == 'warning')
        lines.append("")
        lines.append(f"本次分析共发现 **{n_significant} 个重要结论** 和 **{n_warning} 个需要注意的问题**。")
        lines.append("")
        lines.append(f"*报告由数据分析流水线 v3.0 自动生成*")

        return "\n".join(lines)

    def save(self, output_dir: str, filename: str = None) -> str:
        """保存报告"""
        if filename is None:
            filename = "plain_report.md"
        
        os.makedirs(output_dir, exist_ok=True)
        path = os.path.join(output_dir, filename)
        
        content = self.generate()
        with open(path, 'w', encoding='utf-8') as f:
            f.write(content)
        
        logger.info(f"通俗报告已保存: {path}")
        return path
