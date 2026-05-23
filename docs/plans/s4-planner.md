# S4 规格文档 — analysis_report.py (图文混排报告 + 智能建议引擎)

**项目**: data-analysis-pipeline v2.0
**阶段**: S4 / 5
**文件**: `src/analysis_report.py`（新文件，与 v1.0 的 report_generator.py 并存）
**产出**: ~40-60KB 预估

---

## 1. 背景与目标

### 现状
- v1.0 有 `report_generator.py`：仅生成纯文本 Markdown 报告（描述性统计、分类分布、相关性、分组分析）
- v2.0 新增了 `deep_analyzer.py`（10 个深度分析方法，各带图表和建议）
- `deep_analyzer.generate()` 已返回 `{"report_md", "charts", "suggestions"}`

### S4 目标
创建全新的 `analysis_report.py`，作为 v2.0 的**统一报告引擎**：

1. **整合** v1.0 的基础分析报告 + v2.0 的深度分析报告
2. **图文混排** — 图表以 base64 内嵌方式写入 HTML，支持 PDF/HTML 双导出
3. **智能建议引擎** — 汇总所有分析结果，生成高层业务建议
4. **链式 API** — 与 `ReportGenerator` 和 `DeepAnalyzer` 风格一致

---

## 2. 文件结构

```
src/analysis_report.py   ← 新文件 (S4 产出)
```

---

## 3. 类设计

### 3.1 AnalysisReport

```python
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
    ):
        """
        Args:
            df: 分析后的 DataFrame
            title: 报告标题
            output_dir: 图表输出目录
            theme: 报告主题
        """

    # ==================== 数据源注册 ====================

    def add_basic_report(self, report_generator: ReportGenerator) -> "AnalysisReport":
        """
        注入 v1.0 基础分析结果

        从 ReportGenerator 对象读取已注册的 sections，
        提取其文本内容添加到报告。
        """

    def add_deep_analysis(self, deep_analyzer: DeepAnalyzer) -> "AnalysisReport":
        """
        注入 v2.0 深度分析结果

        从 DeepAnalyzer 对象读取:
        - sections (各分析方法的 Markdown)
        - chart_files (图表路径列表)
        - all_suggestions (建议列表)
        """

    def add_quality_report(self, quality_text: str) -> "AnalysisReport":
        """注入数据质量报告文本"""

    def add_cleaning_summary(self, cleaning_log_text: str) -> "AnalysisReport":
        """注入数据清洗日志文本"""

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

    def _generate_business_suggestions(self) -> List[Dict[str, Any]]:
        """
        生成业务建议（综合所有分析结果的高层建议）

        不同于 DeepAnalyzer 的单分析建议，
        这里做跨分析的交叉推理。

        规则示例:
        - 如果正态性检验显示非正态 + 回归分析已做 → 建议考虑非参数替代
        - 如果聚类分析找到明显分组 + 分组差异显著 → 建议针对性策略
        - 如果时序有明显趋势 + 某指标下降 → 预警建议
        - 如果相关性分析有强相关对 → 因果关系提示

        Returns:
            list of {"category": str, "priority": "high"|"medium"|"low", "title": str, "detail": str, "related_analyses": list[str]}
        """

    def _health_score(self) -> Dict[str, Any]:
        """
        数据健康度评分

        基于以下维度打分 (0-100):
        - 完整度: 缺失值比例
        - 一致性: 数据类型正确性
        - 唯一性: 重复行比例
        - 分布合理性: 异常值比例
        - 可分析性: 数值列/分类列比例

        Returns:
            {"score": int, "grade": "A"|"B"|"C"|"D", "details": dict}
        """

    # ==================== 报告生成 ====================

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
        7. 💡 智能建议汇总 (分优先级)
        8. 📊 数据健康度评分卡
        9. 附录: 分析方法说明
        """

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

        内嵌 CSS 要求:
        - 专业简洁风格
        - 表格: 斑马纹 + hover 效果
        - 标题层级清晰
        - 建议卡片: 左边框颜色编码
        - 健康度: 圆形进度指示或进度条
        """

    def save_html(self, file_path: str = None, inline_images: bool = True) -> str:
        """保存 HTML 报告，返回文件路径"""

    def save_markdown(self, file_path: str = None) -> str:
        """保存 Markdown 报告，返回文件路径"""

    def save_pdf(self, file_path: str = None) -> str:
        """
        保存 PDF 报告

        实现:
        - 优先使用 weasyprint (pip install weasyprint)
        - 降级: 使用 pdfkit (需要 wkhtmltopdf)
        - 最终降级: 提示用户手动从 HTML 打印为 PDF

        返回文件路径，如果 PDF 生成不可用则返回 None 并 log 警告
        """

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
```

---

## 4. 智能建议引擎详细规格

### 4.1 建议分类与优先级

| 类别 | 优先级 | 说明 |
|------|--------|------|
| 数据质量 | high | 缺失值过多、异常值密集、分布异常 |
| 统计发现 | high | 显著性检验通过、强相关、聚类明显 |
| 建模建议 | medium | 模型选择、变量筛选、数据变换 |
| 业务洞察 | medium | 分组差异、趋势预警、异常模式 |
| 优化建议 | low | 数据采集改进、特征工程、后续分析方向 |

### 4.2 跨分析推理规则（至少覆盖 6 条）

1. **正态性 + 回归交叉**: 非正态分布变量参与回归 → 建议变换或非参数方法
2. **聚类 + ANOVA/t检验交叉**: 聚类分组间差异检验 → 验证聚类质量
3. **时序趋势 + 相关性交叉**: 趋势变量与其他变量相关 → 因果关系提示
4. **卡方检验 + 聚类交叉**: 分类变量显著关联 + 数值聚类 → 策略细分建议
5. **逻辑回归 + 分组分析交叉**: 二分类预测 + 分组特征 → 目标群体画像
6. **健康度 + 分析可靠性交叉**: 低质量数据 → 建议谨慎解读分析结果

### 4.3 执行摘要生成逻辑

```
1. 统计各分析模块的发现数量:
   - significant: 显著发现 (p < 0.05)
   - warning: 警告
   - info: 提示信息

2. 按重要性排序，取 Top 3 作为摘要

3. 数据健康度评分 → 一句话总结数据质量

4. 生成 2-3 句话的结论
```

---

## 5. HTML 报告样式规格

### 5.1 主题: default

- 字体: system-ui, -apple-system, sans-serif
- 主色: #2563eb (蓝)
- 背景: #ffffff
- 代码/数据: #f8fafc 背景
- 表格: 斑马纹 (#f8fafc / white)
- 建议: 左边框 4px (红=#ef4444 / 黄=#f59e0b / 蓝=#3b82f6)

### 5.2 主题: dark

- 背景: #1e293b
- 文字: #e2e8f0
- 表格: 斑马纹 (#334155 / #1e293b)
- 建议边框颜色不变

### 5.3 主题: minimal

- 无装饰，黑白为主
- 适合打印

### 5.4 通用要求

- CSS 全部内嵌 `<style>` 标签
- 无外部字体、CDN、图片依赖
- `@media print` 隐藏导航元素，调整间距
- 表格 `width: 100%`, `border-collapse: collapse`
- 图片 `max-width: 100%`, `height: auto`
- 建议/健康度卡片用 flexbox 布局

---

## 6. 接口对接

### 6.1 与 ReportGenerator (v1.0) 对接

```python
gen = ReportGenerator(df, title)
gen.add_descriptive_stats()
gen.add_categorical_distribution()
gen.add_correlation_analysis()
gen.add_group_analysis()

report = AnalysisReport(df, title)
report.add_basic_report(gen)  # 从 gen.sections 提取
```

### 6.2 与 DeepAnalyzer (v2.0) 对接

```python
analyzer = DeepAnalyzer(df)
analyzer.add_normality_test()
analyzer.add_linear_regression(...)

report = AnalysisReport(df, title)
report.add_deep_analysis(analyzer)  # 从 analyzer.sections / chart_files / all_suggestions 提取
```

### 6.3 完整流水线对接

```python
# 1. 基础分析
gen = ReportGenerator(df)
gen.add_descriptive_stats().add_correlation_analysis()

# 2. 深度分析
analyzer = DeepAnalyzer(df)
analyzer.add_normality_test()
analyzer.add_t_test(...)

# 3. 统一报告
report = AnalysisReport(df, title)
report.add_basic_report(gen)
report.add_deep_analysis(analyzer)
report.add_quality_report(quality_text)
report.add_cleaning_summary(cleaning_text)

result = report.generate()
report.save_html(output_path)
```

---

## 7. 依赖

```
标准库: os, sys, io, logging, base64, json, datetime, typing, pathlib
第三方: pandas, numpy
PDF (可选): weasyprint, pdfkit
不需要: flask, jinja2, matplotlib (图表由 DeepAnalyzer 生成)
```

---

## 8. 代码质量要求

- 类型注解全覆盖
- 每个公共方法有 docstring
- logger 替代 print
- Windows 编码兼容 (`io.TextIOWrapper`)
- 异常处理: 建议引擎各规则独立 try/except
- 无外部模板引擎，HTML 用字符串拼接 + f-string

---

## 9. 测试要求

文件末尾 `if __name__ == "__main__"` 块中包含:

1. 创建合成数据 (~200 行，多类型列)
2. 创建 ReportGenerator 并添加基础分析
3. 创建 DeepAnalyzer 并添加 2-3 个分析方法
4. 创建 AnalysisReport 整合所有结果
5. 生成 HTML (含 base64 内嵌图表)
6. 保存 HTML + Markdown
7. 尝试 PDF (可能跳过)
8. 打印建议数量和健康度评分

---

## 10. 不要做的事

- ❌ 不要修改 `deep_analyzer.py` 或 `report_generator.py`
- ❌ 不要引入新的外部依赖（除 weasyprint/pdfkit 作为可选）
- ❌ 不要使用 Jinja2 或任何模板引擎
- ❌ 不要硬编码中文路径
- ❌ 不要在 HTML 中引用外部 CSS/JS/字体

---

*S4 Planner 完成: 2026-03-23 21:05 GMT+8*
*预计 Builder 产出: 40-60KB*
