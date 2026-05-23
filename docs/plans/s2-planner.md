# S2 Planner 规格文档 — 深度分析 (上): 统计检验 + 回归分析

**规划时间**: 2026-03-23 19:34 GMT+8
**Planner**: GLM5Turbo
**目标阶段**: S2 / 5
**产出文件**: `src/deep_analyzer.py`
**前置依赖**: 无新依赖（基于 scipy + statsmodels + matplotlib + seaborn）

---

## 1. 模块定位

`DeepAnalyzer` 是深度分析的核心引擎，与现有 `ReportGenerator`（基础统计报告）互补：
- ReportGenerator：描述性统计 + 分布 + 相关性 + 分组（已有）
- DeepAnalyzer：**统计检验 + 回归分析**（S2）+ 聚类 + 时序（S3）

本阶段（S2）实现前两个分析维度，S3 追加后两个。

---

## 2. 设计理念

### 2.1 自动化优先
用户传入 DataFrame，DeepAnalyzer **自动判断**哪些分析适用：
- 数值列 ≥ 2 → 相关性 + 回归
- 分类列 + 数值列 → t 检验 / ANOVA
- 两分类列 → 卡方检验
- 用户也可手动指定分析目标（override 自动判断）

### 2.2 图文一体
每个分析自动生成：
1. **图表**：matplotlib/seaborn 保存为 PNG 文件
2. **文字结论**：结构化的分析结论（Markdown）
3. **智能建议**：基于结果自动生成可操作的业务建议

### 2.3 链式调用（与 ReportGenerator 风格一致）
```python
analyzer = DeepAnalyzer(df, output_dir="./charts")
analyzer.add_normality_test()
       .add_t_test(group_col="城市", value_col="工资")
       .add_anova(group_col="部门", value_col="销售额")
       .add_chi_square(col1="性别", col2="购买")
       .add_linear_regression(target="销售额", features=["广告费", "价格"])
       .add_logistic_regression(target="购买", features=["年龄", "收入"])

report = analyzer.generate()
```

---

## 3. 接口定义

### 3.1 DeepAnalyzer 主类

```python
class DeepAnalyzer:
    """
    深度分析器 - 统计检验与回归分析

    支持分析:
    - 正态性检验 (Shapiro-Wilk)
    - 独立样本 t 检验
    - 单因素方差分析 (ANOVA)
    - 卡方独立性检验
    - 线性回归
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
        ...
```

### 3.2 分析方法（S2 范围）

#### A. 正态性检验

```python
def add_normality_test(
    self,
    columns: list = None,       # None=所有数值列
    alpha: float = 0.05,
    method: str = "shapiro",    # "shapiro" / "kstest" / "both"
) -> "DeepAnalyzer":
    """
    正态性检验

    自动判断:
    - 样本量 < 5000: Shapiro-Wilk
    - 样本量 >= 5000: Kolmogorov-Smirnov
    - method="both": 两种都做

    生成图表:
    - QQ 图 + 直方图 (每个数值列一张，合并在一个 figure 中)

    生成建议:
    - 非正态 → 建议用非参数检验替代
    - 正态 → 可以放心用参数检验
    """
    ...
```

#### B. 独立样本 t 检验

```python
def add_t_test(
    self,
    value_col: str = None,      # 数值列 (None=自动选第一个)
    group_col: str = None,      # 分类列 (None=自动选第一个二分类列)
    alpha: float = 0.05,
    equal_var: bool = False,    # Welch's t-test (更稳健)
) -> "DeepAnalyzer":
    """
    独立样本 t 检验

    前提检查:
    - group_col 必须恰好有 2 个唯一值，否则报错并建议用 ANOVA
    - 自动检查正态性，如果非正态会在结论中标注

    生成图表:
    - 箱线图 (两组对比)
    - 分布密度图 (KDE，两组叠加)

    生成建议:
    - 显著差异 → 描述差异方向和大小
    - 不显著 → 样本量是否足够？效应量多少？
    """
    ...
```

#### C. 单因素方差分析 (ANOVA)

```python
def add_anova(
    self,
    value_col: str = None,      # 数值列
    group_col: str = None,      # 分类列 (需 >=3 个类别)
    alpha: float = 0.05,
    post_hoc: str = "tukey",    # "tukey" / "bonferroni" / None
) -> "DeepAnalyzer":
    """
    单因素方差分析

    前提检查:
    - group_col 需 >= 3 个唯一值，否则建议用 t 检验
    - 自动检查方差齐性 (Levene's test)

    生成图表:
    - 箱线图 (多组对比)
    - 均值折线图 + 误差棒

    生成建议:
    - 整体显著 → 哪些组之间有差异？（事后检验）
    - 整体不显著 → 可能原因分析
    """
    ...
```

#### D. 卡方检验

```python
def add_chi_square(
    self,
    col1: str = None,           # 分类列
    col2: str = None,           # 分类列
    alpha: float = 0.05,
) -> "DeepAnalyzer":
    """
    卡方独立性检验

    前提检查:
    - 两列均为分类列
    - 每个期望频次 >= 5（否则用 Fisher 精确检验）

    生成图表:
    - 堆叠条形图 (百分比对比)
    - 热力图 (交叉频次)

    生成建议:
    - 显著关联 → 哪些类别组合贡献最大？（残差分析）
    - 不显著 → 两变量可能独立
    """
    ...
```

#### E. 线性回归

```python
def add_linear_regression(
    self,
    target: str,                # 目标变量（数值）
    features: list = None,      # 特征列 (None=所有其他数值列)
    alpha: float = 0.05,
    test_size: float = 0.2,     # 训练/测试分割比例
) -> "DeepAnalyzer":
    """
    线性回归分析

    流程:
    1. 自动处理缺失值（删除含缺失的行）
    2. 划分训练集/测试集
    3. 拟合 OLS 模型
    4. 输出回归系数、R²、调整R²、F检验、p值
    5. 残差诊断

    生成图表:
    - 实际值 vs 预测值散点图
    - 残差分布图 (直方图 + QQ 图)
    - 系数重要性图（水平条形图，带 p 值标注）

    生成建议:
    - 哪些特征显著影响目标？
    - 正向/负向影响？
    - 模型拟合度如何？是否需要改进？
    """
    ...
```

#### F. 逻辑回归

```python
def add_logistic_regression(
    self,
    target: str,                # 目标变量（二分类: 0/1 或 True/False）
    features: list = None,      # 特征列
    alpha: float = 0.05,
    test_size: float = 0.2,
    threshold: float = 0.5,     # 分类阈值
) -> "DeepAnalyzer":
    """
    逻辑回归分析

    前提检查:
    - target 必须是二分类变量
    - 自动将非 0/1 的值映射为二分类（最多取值的两个 → 0/1）

    生成图表:
    - ROC 曲线 + AUC 值
    - 混淆矩阵热力图
    - 系数重要性图（Odds Ratio）

    生成建议:
    - 哪些特征显著影响分类？
    - 模型准确率、召回率如何？
    - 哪类错误更多？实际影响？
    """
    ...
```

### 3.3 报告生成

```python
def generate(self) -> dict:
    """
    生成完整深度分析报告

    Returns:
        dict: {
            "report_md": str,      # Markdown 格式的完整报告
            "charts": list[str],   # 生成的图表文件路径列表
            "suggestions": list[dict],  # 所有建议汇总
        }
    """

def save(self, file_path: str = None) -> dict:
    """
    生成并保存报告 + 图表

    Args:
        file_path: 报告保存路径 (None=自动生成)

    Returns:
        dict: 同 generate()，额外包含 "report_path" 键
    """
```

---

## 4. 智能建议引擎

每个分析方法内部调用 `_generate_suggestions()` 生成建议。建议结构：

```python
{
    "analysis": "t检验: 工资 ~ 城市(北京vs上海)",
    "finding": "北京平均工资(12667)显著高于上海(10500), p=0.032",
    "level": "significant",          # "significant" / "warning" / "info"
    "suggestions": [
        "北京和上海的工资存在显著差异(差值2167元)，建议进一步分析是否受行业分布影响。",
        "考虑控制工作经验变量后重新比较，排除混淆因素。",
    ]
}
```

建议生成规则（写在代码中，不调外部 API）：

### 统计检验建议规则
| 场景 | 建议 |
|------|------|
| p < 0.001 | 极显著差异，结论可靠 |
| p < 0.05 | 显著差异，建议报告效应量 |
| p < 0.10 | 边缘显著，可能需要更大样本 |
| p >= 0.10 | 不显著，检查样本量是否充足 |
| 非正态 + 参数检验 | 警告：建议用 Mann-Whitney U 替代 t 检验 |
| 方差不齐 | 警告：已使用 Welch 校正 |
| 卡方期望频次 < 5 | 警告：结果可能不可靠 |

### 回归分析建议规则
| 场景 | 建议 |
|------|------|
| R² > 0.8 | 模型解释力很强 |
| R² 0.5-0.8 | 模型解释力中等 |
| R² < 0.5 | 模型解释力较弱，考虑增加特征或换模型 |
| 某特征 p < 0.05 | 该特征对目标有显著影响 |
| 残差不正态 | 模型假设不满足，考虑对数变换 |
| VIF > 10 | 多重共线性严重，建议删除该特征 |
| AUC > 0.9 | 分类能力极强 |
| AUC 0.7-0.9 | 分类能力良好 |
| AUC < 0.7 | 分类能力一般 |

---

## 5. 图表规范

### 5.1 中文字体处理
```python
# Windows
plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

# macOS
# plt.rcParams['font.sans-serif'] = ['Arial Unicode MS', 'PingFang SC']

# Linux
# plt.rcParams['font.sans-serif'] = ['WenQuanYi Micro Hei', 'DejaVu Sans']
```

### 5.2 图表命名
- 文件名格式：`{analysis_type}_{columns}_{timestamp}.png`
- 例如：`ttest_工资_城市_20260323_193400.png`
- 每张图表标题清晰标注分析内容

### 5.3 图表样式统一
- 使用 seaborn 样式（默认 whitegrid）
- 调色板统一（默认 Set2）
- figsize 默认 (10, 6)
- 所有图表保存为 PNG（dpi=150）
- 关闭 plt.show()（服务端运行），只保存文件

---

## 6. 依赖

```
scipy>=1.7.0
statsmodels>=0.13.0
matplotlib>=3.5.0
seaborn>=0.12.0
scikit-learn>=1.0.0      # 仅用于 train_test_split
```

（pandas, numpy 已有依赖）

---

## 7. 文件结构

```
src/
├── data_reader.py          # (v1.0)
├── data_quality_report.py  # (v1.0)
├── data_cleaner.py         # (v1.0)
├── report_generator.py     # (v1.0)
├── data_store.py           # (S1 ✅)
├── deep_analyzer.py        # (S2/S3 新增) ← 本次目标 (统计检验+回归部分)
└── __pycache__/
```

> **注意**: S2 和 S3 共用同一个文件 `deep_analyzer.py`。S2 实现统计检验和回归分析方法，S3 追加聚类和时序分析方法。Builder 在 S2 中需要预留好扩展结构（方法按类别用分隔注释组织）。

---

## 8. 内部结构（方法组织顺序）

```python
class DeepAnalyzer:
    # ==================== 初始化 ====================
    def __init__(...)

    # ==================== 分析模块: 统计检验 ====================
    def add_normality_test(...)
    def add_t_test(...)
    def add_anova(...)
    def add_chi_square(...)

    # ==================== 分析模块: 回归分析 ====================
    def add_linear_regression(...)
    def add_logistic_regression(...)

    # ==================== 分析模块: 聚类分析 (S3 预留) ====================
    # def add_kmeans_clustering(...)
    # def add_dbscan_clustering(...)

    # ==================== 分析模块: 时序分析 (S3 预留) ====================
    # def add_time_series_decomposition(...)
    # def add_moving_average(...)

    # ==================== 建议引擎 ====================
    def _generate_suggestions(...)      # 建议生成总入口
    def _suggest_statistical_test(...)  # 统计检验建议
    def _suggest_regression(...)        # 回归分析建议

    # ==================== 图表工具 ====================
    def _setup_plot_style(...)          # 中文字体 + seaborn 样式
    def _save_figure(...)               # 统一保存图表

    # ==================== 辅助方法 ====================
    def _auto_detect_columns(...)       # 自动检测列类型
    def _check_normality(...)           # 单列正态性检查
    def _effect_size_cohen_d(...)       # Cohen's d 效应量
    def _effect_size_eta_squared(...)   # η² 效应量
    def _cramers_v(...)                # Cramér's V 效应量

    # ==================== 报告生成 ====================
    def generate(...)                   # 生成报告
    def save(...)                       # 保存报告
```

---

## 9. 验收标准

### 功能完整性
- [ ] 正态性检验：Shapiro-Wilk / K-S / both，自动根据样本量选择
- [ ] t 检验：前提检查（2组）、Welch 校正、效应量
- [ ] ANOVA：前提检查（>=3组）、Levene 方差齐性、事后检验 (Tukey)
- [ ] 卡方检验：前提检查（分类列）、期望频次检查、残差分析
- [ ] 线性回归：训练/测试分割、OLS 拟合、系数表、R²、F 检验、VIF、残差诊断
- [ ] 逻辑回归：二分类检查、ROC/AUC、混淆矩阵、Odds Ratio
- [ ] 每个分析生成 >= 1 张图表
- [ ] 每个分析生成文字结论
- [ ] 每个分析生成 >= 1 条智能建议

### 代码质量
- [ ] 中文字体正确显示（Windows/macOS/Linux 三平台）
- [ ] plt.close() 正确关闭，不内存泄漏
- [ ] 缺失值正确处理（不崩溃，有明确提示）
- [ ] 列不存在 / 类型不匹配等错误有友好提示
- [ ] 所有公开方法有完整类型注解和中文 docstring
- [ ] generate() 返回 dict（report_md + charts + suggestions）
- [ ] save() 保存报告和图表到指定目录

### 风格一致性
- [ ] Windows 编码修复
- [ ] 中文 docstring
- [ ] logging 使用方式
- [ ] 分隔注释风格 `# ==================== ... ====================`
- [ ] 与 ReportGenerator 的链式调用风格一致

### 预留扩展
- [ ] 内部结构中为聚类分析和时序分析预留了分隔注释和位置
- [ ] `_suggest_regression` 可被 S3 的聚类/时序建议复用

---

## 10. `__main__` 测试代码

使用 v1.0 的 sample_data.csv（6行×4列：姓名/年龄/城市/工资）+ 一个合成的稍大数据集进行测试：
- 对"工资"做正态性检验
- 对"城市"中两两城市做 t 检验
- 对"年龄"和"工资"做线性回归
- 生成图表保存到 outputs/charts/

---

*Planner: GLM5Turbo | 2026-03-23 19:34 GMT+8*
*下一步: 交给 Builder (GLM47) 实现 deep_analyzer.py (S2 部分)*
