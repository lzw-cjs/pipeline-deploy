# S6 规格文档 — 数据审查模块 (data_auditor.py)

**项目**: data-analysis-pipeline v2.1
**阶段**: S6
**文件**: `src/data_auditor.py`（新增） + `main.py`（改动）
**预估产出**: ~600-800 行 Python

---

## 1. 模块概述

### 1.1 目标

在现有流水线的「基础分析」与「深度分析」之间插入一个**数据审查**步骤，自动对清洗后的数据做多维度画像，评估 10 种深度分析方法的适用性，输出：
1. **审查报告**（Markdown）：数据画像 + 各维度检查结果 + 方法推荐列表（带理由）
2. **结构化推荐结果**（dict）：供流水线直接使用，决定跑哪些深度分析方法

### 1.2 流程变更

```
v2.0: 读取 → 质量检测 → 清洗 → 基础分析 → [深度分析] → 统一报告
v2.1: 读取 → 质量检测 → 清洗 → 基础分析 → [数据审查] → [深度分析] → 统一报告
```

### 1.3 设计原则

- **独立模块**：`DataAuditor` 不依赖 `DeepAnalyzer` 或 `AnalysisReport`，只依赖 pandas / numpy / scipy
- **纯检查、零修改**：审查过程不修改 DataFrame，不产生图表（报告为纯文本 Markdown）
- **可跳过**：`--no-audit` 参数允许跳过审查，回退到原有 `auto_select_methods()` 逻辑
- **可审计**：所有推荐决策可追溯到具体维度检查结果

### 1.4 依赖

```
pandas >= 1.5
numpy >= 1.23
scipy >= 1.9        (stats.ks_2samp)
```

不新增第三方依赖。

---

## 2. 数据类型画像规范

### 2.1 语义类型识别规则

对每一列，依次判断以下语义类型（按优先级从高到低）：

| 优先级 | 语义类型 | 识别条件 | 标签 |
|--------|----------|----------|------|
| 1 | `identifier` | dtype 为 object/int，唯一值数 == 行数，或列名匹配 `id|ID|uuid|UUID|序号` | 🆔 标识符 |
| 2 | `binary` | dtype 为数值，非空唯一值 ⊆ {0, 1} | 🔢 二值 |
| 3 | `datetime` | dtype 为 datetime64，**或**通过了日期识别增强检测 | 📅 日期 |
| 4 | `numeric` | dtype 为 int/float 且非 binary | 🔢 数值 |
| 5 | `categorical` | dtype 为 object 且非 identifier | 🏷️ 分类 |
| 6 | `unknown` | 以上均不匹配 | ❓ 未知 |

### 2.2 列卡片输出格式

```python
{
    'name': 'Salary',
    'dtype': 'float64',
    'semantic_type': 'numeric',
    'cardinality': 987,
    'unique_ratio': 0.876,
    'missing_rate': 0.002,
    'non_null_count': 998,
    'sample_values': [8000, 12000, 15000, 9000, 11000],
    'stats': {           # 仅 numeric 列
        'mean': 10500.0,
        'std': 2500.0,
        'min': 5000.0,
        'max': 25000.0,
        'median': 10000.0,
    }
}
```

### 2.3 画像报告 Markdown 片段

```markdown
### 列: Salary
| 属性 | 值 |
|------|-----|
| dtype | float64 |
| 语义类型 | 🔢 数值 |
| 基数 | 987 (唯一值占比 87.6%) |
| 缺失率 | 0.2% (2/1000) |
| 均值 | 10,500.00 |
| 标准差 | 2,500.00 |
| 范围 | 5,000.00 ~ 25,000.00 |
| 样本值 | 8000, 12000, 15000, 9000, 11000 |
```

---

## 3. 日期识别增强规范

### 3.1 问题

`pd.read_csv` 默认将日期列读为 `object` dtype。例如 `InvoiceDate` 列值为 `"2024-01-15 14:30:00"` 但 dtype 是 `object`，现有 `auto_select_methods()` 仅检查 `pd.api.types.is_datetime64_any_dtype`，会遗漏这些列。

### 3.2 检测算法

```python
def _detect_date_columns(self, df: pd.DataFrame) -> List[Dict]:
    """
    对所有 object dtype 列尝试日期解析。

    策略:
    1. 跳过已被 pandas 识别为 datetime64 的列
    2. 对每个 object 列，取前 min(100, N) 行
    3. 用 pd.to_datetime(..., errors='coerce') 尝试解析
    4. 如果解析成功率 >= 90% → 标记为候选日期列
    5. 额外检查：解析后值的唯一值数 >= 2（排除全是同一日期的情况）
    """
```

### 3.3 输出

```python
{
    'detected': [
        {
            'column': 'InvoiceDate',
            'dtype': 'object',          # 原始 dtype
            'suggested_dtype': 'datetime64[ns]',
            'parse_success_rate': 0.98,  # 解析成功率
            'sample_original': ['2024-01-15 14:30', '2024-02-20 09:00', ...],
            'sample_parsed': ['2024-01-15 14:30:00', '2024-02-20 09:00:00', ...],
            'unique_count': 456,
            'date_range': ('2024-01-01', '2024-12-31'),  # 解析后的范围
        }
    ],
    'warnings': []
}
```

### 3.4 阈值

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `DATE_SAMPLE_ROWS` | 100 | 用于检测日期的采样行数 |
| `DATE_PARSE_THRESHOLD` | 0.90 | 解析成功率阈值（≥ 此值判定为日期列） |
| `DATE_MIN_UNIQUE` | 2 | 最小唯一日期数（排除全同日期） |

---

## 4. 各审查维度详细规格

### 4.1 样本量评估

**检查逻辑**：将清洗后 DataFrame 行数 N 与各方法最低要求比对。

| 方法 | 最低要求 | 条件说明 |
|------|----------|----------|
| `normality` | 3 ≤ N | Shapiro 最少 3 个样本；N > 5000 自动切换 K-S |
| `ttest` | 每组 ≥ 2 | 二值列的两个 group 各需至少 2 行 |
| `anova` | 每组 ≥ 2，总组数 ≥ 2 | 分类列至少 2 个类，每类至少 2 行 |
| `chi_square` | N ≥ 20，期望频数 ≥ 5 | 经典卡方检验条件 |
| `linear_regression` | N ≥ 特征数 + 2 | OLS 至少需要比参数多 1 个观测 |
| `logistic_regression` | 每类 ≥ 10 | 二值列的 0 和 1 各需 ≥ 10 |
| `kmeans` | N ≥ 50 | 聚类有效性需要足够样本 |
| `dbscan` | N ≥ 50 | 同上 |
| `time_series` | N ≥ 24（月度）或 N ≥ 8（年度） | 时序分解需要足够周期 |
| `moving_average` | N ≥ 8 | 窗口期需要数据支撑 |

**输出**：

```python
{
    'total_rows': 1000,
    'assessments': {
        'normality': {'met': True, 'detail': 'N=1000, 需要≥3'},
        'ttest':     {'met': True, 'detail': '组0: 500行, 组1: 500行, 需要≥2'},
        'anova':     {'met': True, 'detail': '5组, 最小组: 80行, 需要每组≥2'},
        ...
    }
}
```

### 4.2 共线性检测

**检查逻辑**：

1. 取所有 `semantic_type == 'numeric'` 的列
2. 如果数值列 < 2，跳过此维度
3. 计算 Pearson 相关系数矩阵
4. 标记所有 |r| > `COLLINEARITY_THRESHOLD`（默认 0.8）的列对
5. 为每个数值列计算 VIF（Variance Inflation Factor），标记 VIF > 10 的列

**输出**：

```python
{
    'matrix': [[1.0, 0.85, ...], [0.85, 1.0, ...], ...],  # 相关系数矩阵
    'columns': ['Salary', 'Age', ...],
    'high_corr_pairs': [
        {'col1': 'Salary', 'col2': 'Bonus', 'r': 0.92, 'level': 'severe'},
        {'col1': 'Age', 'col2': 'YearsExp', 'r': 0.83, 'level': 'moderate'},
    ],
    'vif': {
        'Salary': 12.5,
        'Bonus': 11.8,
        'Age': 3.2,
        ...
    },
    'warnings': [
        '⚠️ Salary 与 Bonus 高度共线 (r=0.92)，线性回归时建议移除其一',
        '⚠️ Salary VIF=12.5 > 10，存在多重共线性风险'
    ]
}
```

**阈值**：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `COLLINEARITY_THRESHOLD` | 0.8 | |r| 超过此值标记为共线性 |
| `VIF_THRESHOLD` | 10.0 | VIF 超过此值标记为多重共线性 |

### 4.3 正态性预检

**检查逻辑**：

1. 取所有 `semantic_type == 'numeric'` 的列
2. 排除 `identifier` 和 `binary` 类型的列
3. 对每列的非空值：
   - N ≤ 5000：Shapiro-Wilk 检验
   - N > 5000：Kolmogorov-Smirnov 检验（对比标准正态，需先 z-score 标准化）
4. 分类结果：
   - p ≥ 0.05 → `normal`（近似正态）
   - p < 0.05 且偏度绝对值 > 2 → `skewed`（偏态）
   - p < 0.05 且偏度绝对值 ≤ 2 → `other`（非正态但非严重偏态）

**输出**：

```python
{
    'results': {
        'Salary': {
            'distribution': 'skewed',
            'method': 'Kolmogorov-Smirnov',
            'statistic': 0.12,
            'p_value': 0.001,
            'skewness': 2.5,
            'sample_size': 998
        },
        'Age': {
            'distribution': 'normal',
            'method': 'Shapiro-Wilk',
            'statistic': 0.995,
            'p_value': 0.34,
            'skewness': 0.15,
            'sample_size': 1000
        }
    },
    'summary': {
        'normal_count': 3,
        'skewed_count': 2,
        'other_count': 1
    }
}
```

**阈值**：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `NORMALITY_ALPHA` | 0.05 | 正态性检验显著性水平 |
| `NORMALITY_SAMPLE_LIMIT` | 5000 | 大于此数使用 K-S 而非 Shapiro |
| `SKEWNESS_THRESHOLD` | 2.0 | 偏度绝对值超过此值判定为偏态 |

### 4.4 分类分布

**检查逻辑**：

1. 取所有 `semantic_type == 'categorical'` 的列
2. 排除 `identifier` 类型的列
3. 对每列统计：
   - 类别数（唯一值数）
   - 最大类占比
   - 最大类名称
   - 是否均衡：最大类占比 > `IMBALANCE_THRESHOLD`（默认 0.80）视为不均衡

**输出**：

```python
{
    'results': {
        'Department': {
            'n_categories': 5,
            'max_category': 'Engineering',
            'max_ratio': 0.65,
            'is_balanced': True,
            'distribution': {'Engineering': 0.65, 'Marketing': 0.15, ...}
        },
        'Country': {
            'n_categories': 15,
            'max_category': 'China',
            'max_ratio': 0.85,
            'is_balanced': False,
            'distribution': {'China': 0.85, 'USA': 0.05, ...}
        }
    },
    'summary': {
        'total_categorical': 4,
        'balanced_count': 2,
        'imbalanced_count': 2
    }
}
```

**阈值**：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `IMBALANCE_THRESHOLD` | 0.80 | 最大类占比超过此值判定为不均衡 |

### 4.5 缺失值残留

**检查逻辑**：

1. 统计 DataFrame 中剩余的缺失值（清洗后）
2. 逐列统计：缺失数、缺失率
3. 统计行级缺失：缺失列数分布（0 列缺失的行数、1 列缺失的行数、……）

**输出**：

```python
{
    'total_missing': 15,
    'total_cells': 8000,
    'overall_rate': 0.001875,
    'by_column': {
        'Salary': {'missing': 10, 'rate': 0.01},
        'Notes': {'missing': 5, 'rate': 0.005},
    },
    'by_row': {
        'rows_with_0_missing': 985,
        'rows_with_1_missing': 13,
        'rows_with_2_missing': 2,
    },
    'warnings': [
        'Salary 列仍有 1.0% 缺失值（10/1000）',
    ]
}
```

### 4.6 时间维度检测

**检查逻辑**：

1. 取所有 `semantic_type == 'datetime'` 的列（包括增强识别出的日期列）
2. 如果没有日期列，标记为「无时序特征」
3. 对每个日期列：
   - 检查是否有序（排序后与原序列对比，计算逆序比例）
   - 检查时间间隔的规律性（计算相邻时间间隔，统计众数占比）
   - 判断时间粒度：年/月/周/日/时/分钟/秒（基于最小间隔）
4. 综合判断时序分析可行性：
   - 有序 + 间隔规律 → **强时序特征**
   - 有序 + 间隔不规律 → **弱时序特征**
   - 无序 → **无时序特征**

**输出**：

```python
{
    'date_columns': ['InvoiceDate'],
    'results': {
        'InvoiceDate': {
            'is_sorted': True,
            'inversion_rate': 0.0,
            'interval_stats': {
                'median': '1 day',
                'mode_ratio': 0.85,      # 众数间隔占比
                'is_regular': True,
            },
            'granularity': 'day',
            'time_range': ('2024-01-01', '2024-12-31'),
            'n_points': 365,
            'ts_feature': 'strong'       # strong / weak / none
        }
    },
    'overall_ts_feasibility': True,
    'recommended_granularity': 'day',
    'warnings': []
}
```

**阈值**：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `INVERSION_RATE_THRESHOLD` | 0.05 | 逆序比例超过此值视为无序 |
| `MODE_RATIO_THRESHOLD` | 0.60 | 间隔众数占比超过此值视为规律 |

---

## 5. 综合推荐算法

### 5.1 总体思路

综合推荐是一个**多条件过滤**过程。对每个方法，按「硬性条件 → 软性建议 → 优先级」三级评估。

- **硬性条件不满足** → `skipped`（不推荐）
- **硬性条件满足 + 软性条件良好** → `recommended`（推荐）
- **硬性条件满足 + 软性条件有警告** → `recommended_with_warning`（推荐但附警告）
- **硬性条件满足但无实际价值** → `skipped`（跳过，理由说明）

### 5.2 各方法决策树

#### 5.2.1 normality — 正态性检验

```
IF 数值列数(非binary, 非identifier) == 0
  → skip: "无数值列可供检验"
ELSE
  → recommend, priority=3
  理由: "N 个数值列可执行正态性检验"
  额外: 列出哪些列近似正态、哪些偏态（来自正态性预检维度）
```

#### 5.2.2 ttest — 独立样本 t 检验

```
IF 二值列数 == 0
  → skip: "无二值列作为分组变量"
ELIF 数值列数(非binary) == 0
  → skip: "无数值列作为因变量"
ELIF 二值列任一组的样本数 < 2
  → skip: "二值列 [X] 组样本不足（组0: A行, 组1: B行，需要≥2）"
ELIF 二值列 0/1 比例 < 5% 或 > 95%
  → recommend_with_warning, priority=5
  理由: "二值列 [X] 极度不均衡（0: A, 1: B），t 检验结果需谨慎解读"
ELSE
  → recommend, priority=5
  理由: "二值列 [X] 可做分组（组0: A行, 组1: B行），数值列 [Y, Z, ...] 可做因变量"
```

#### 5.2.3 anova — 单因素方差分析

```
IF 分类列数(低基数, ≤30个唯一值) == 0
  → skip: "无低基数分类列（≤30个类别）作为分组变量"
ELIF 数值列数(非binary) == 0
  → skip: "无数值列作为因变量"
ELIF 存在分类列的某些组样本数 < 2
  → skip: "分类列 [X] 的组 [Y] 仅有 Z 行（需要≥2）"
ELIF 最低基数分类列的类别数 > 30
  → skip: "最合适的分类列 [X] 有 N 个类别，ANOVA + Tukey 事后检验计算量过大"
ELSE
  → recommend, priority=5
  理由: "分类列 [X]（N组）可做分组，数值列 [Y, Z, ...] 可做因变量"
  额外: 若分类列不均衡 → warning
```

#### 5.2.4 chi_square — 卡方独立性检验

```
IF 分类列数(低基数, ≤50个唯一值) < 2
  → skip: "低基数分类列（≤50个类别）不足 2 个，无法构建列联表"
ELIF 总样本数 < 20
  → skip: "样本量 N < 20，不满足卡方检验最低要求"
ELSE
  检查期望频数:
  对每对低基数分类列构建列联表:
    IF 任何期望频数 < 5 且该格占比 > 20%
      → recommend_with_warning, priority=6
      理由: "[X] × [Y] 列联表期望频数 < 5，考虑 Fisher 精确检验替代"
    ELSE
      → recommend, priority=6
      理由: "[X] × [Y] 列联表满足期望频数要求"
```

#### 5.2.5 linear_regression — 线性回归

```
IF 数值列数(非binary, 非identifier) < 2
  → skip: "数值列不足 2 个（需要因变量 + 自变量）"
ELIF N < 特征数 + 2
  → skip: "样本量 N < 特征数 + 2，自由度不足"
ELIF 共线性维度: 存在 |r| > 0.95 的列对
  → recommend_with_warning, priority=7
  理由: "存在严重共线性（[A] vs [B], r=C），回归系数可能不稳定"
ELSE
  → recommend, priority=7
  理由: "N 个数值列可构建回归模型"
  额外: 列出高 VIF 列警告
```

#### 5.2.6 logistic_regression — 逻辑回归

```
IF 二值列数 == 0
  → skip: "无二值列作为目标变量"
ELIF 数值列数(非binary) < 2
  → skip: "数值特征列不足 2 个"
ELIF 二值列任一类样本数 < 10
  → skip: "二值列 [X] 类 [Y] 仅 Z 行（需要≥10），逻辑回归不适用"
ELIF 二值列 0/1 比例 < 5% 或 > 95%
  → recommend_with_warning, priority=7
  理由: "目标变量 [X] 极度不均衡，建议使用 class_weight='balanced'"
ELSE
  → recommend, priority=7
  理由: "二值列 [X] 可做目标（0: A行, 1: B行），数值列 [Y, Z, ...] 可做特征"
```

#### 5.2.7 kmeans — K-Means 聚类

```
IF 数值列数(非binary, 非identifier) < 2
  → skip: "数值特征列不足 2 个"
ELIF N < 50
  → skip: "样本量 N < 50，聚类分析无意义"
ELSE
  → recommend, priority=8
  理由: "N 个数值列可作为聚类特征（N 行数据）"
  额外: 若存在共线性 → warning "高相关特征可能影响聚类结果"
```

#### 5.2.8 dbscan — DBSCAN 密度聚类

```
IF 数值列数(非binary, 非identifier) < 2
  → skip: "数值特征列不足 2 个"
ELIF N < 50
  → skip: "样本量 N < 50，密度聚类无意义"
ELSE
  → recommend, priority=8
  理由: "N 个数值列可作为密度聚类特征"
  额外: 
    - 若列数 > 10 → warning "高维空间中 DBSCAN 效果可能不佳，建议先降维"
    - 若 N > 10000 → warning "DBSCAN 在大数据集上较慢，可能需要调优"
```

#### 5.2.9 time_series — 时序分解

```
IF 日期列数 == 0
  → skip: "无日期列，时序分析不可用"
ELIF 时序维度检测结果为 'none'
  → skip: "日期列 [X] 非时序数据（无序）"
ELIF 日期列的 N < 24（日/周/月粒度）且 N < 8（年粒度）
  → skip: "日期列 [X] 数据点过少（N 个），时序分解需要至少 L 个点"
ELSE
  → recommend, priority=6
  理由: "日期列 [X] 具有时序特征（粒度: G, N 个数据点）"
```

#### 5.2.10 moving_average — 移动平均

```
IF 日期列数 == 0
  → skip: "无日期列"
ELIF 时序维度检测结果为 'none'
  → skip: "无时序特征"
ELIF 日期列的 N < 8
  → skip: "数据点过少（N 个），移动平均至少需要 8 个点"
ELIF 数值列数 == 0
  → skip: "无数值列作为移动平均目标"
ELSE
  → recommend, priority=6
  理由: "日期列 [X] + 数值列 [Y, Z, ...] 可执行移动平均"
```

### 5.3 优先级排序

推荐方法按 priority 数值排序（越小越优先执行）：

| priority | 含义 | 典型方法 |
|----------|------|----------|
| 3 | 描述性统计延伸 | normality |
| 5 | 经典假设检验 | ttest, anova |
| 6 | 关联/时序 | chi_square, time_series, moving_average |
| 7 | 回归建模 | linear_regression, logistic_regression |
| 8 | 无监督学习 | kmeans, dbscan |

### 5.4 返回值结构

```python
{
    'recommended_methods': [
        {'method': 'normality', 'priority': 3, 'status': 'recommended'},
        {'method': 'ttest', 'priority': 5, 'status': 'recommended'},
        ...
    ],
    'skipped_methods': [
        {'method': 'logistic_regression', 'reason': '无二值列作为目标变量'},
        {'method': 'time_series', 'reason': '无日期列，时序分析不可用'},
    ],
    'reasons': {
        'normality': '5 个数值列可执行正态性检验（3 个近似正态, 2 个偏态）',
        'ttest': '二值列 [Promoted] 可做分组（组0: 650行, 组1: 350行）',
        ...
    },
    'warnings': [
        '⚠️ Salary 与 Bonus 高度共线 (r=0.92)，线性回归时建议移除其一',
        '⚠️ DBSCAN 在 15000 行数据上可能较慢',
    ],
    'date_columns_detected': ['InvoiceDate'],    # 增强识别出的日期列
    'profile': {
        'column_cards': [...],                    # 全部列卡片
        'date_detection': {...},                  # 日期识别结果
        'sample_assessment': {...},               # 样本量评估
        'collinearity': {...},                    # 共线性检测
        'normality_check': {...},                 # 正态性预检
        'categorical_dist': {...},                # 分类分布
        'missing_residual': {...},                # 缺失值残留
        'time_dimension': {...},                  # 时间维度检测
    }
}
```

---

## 6. 接口定义

### 6.1 类定义

```python
class DataAuditor:
    """
    数据审查器 — 在深度分析之前对数据进行多维度画像和方法推荐
    """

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
```

### 6.2 公开方法

#### `audit() -> dict`

执行完整审查流程，返回结构化推荐结果。

```python
def audit(self) -> dict:
    """
    执行完整审查，返回推荐结果。

    调用顺序:
    1. _build_column_profile()    -- 列画像
    2. _detect_date_columns()     -- 日期识别增强
    3. _assess_sample_size()      -- 样本量评估
    4. _check_collinearity()      -- 共线性检测
    5. _check_normality()         -- 正态性预检
    6. _check_categorical_dist()  -- 分类分布
    7. _check_missing_residual()  -- 缺失值残留
    8. _detect_time_dimension()   -- 时间维度检测
    9. _generate_recommendations() -- 综合推荐

    Returns:
        dict: 见 5.4 节的完整返回值结构
    """
```

#### `save_report(path: str = None) -> str`

将审查结果渲染为 Markdown 并保存。

```python
def save_report(self, path: str = None) -> str:
    """
    保存审查报告为 Markdown 文件。

    Args:
        path: 输出路径（为 None 时使用 output_dir/audit_report.md）

    Returns:
        str: 保存后的文件绝对路径
    """
```

### 6.3 内部方法

| 方法 | 功能 | 返回类型 |
|------|------|----------|
| `_build_column_profile()` | 构建全部列画像 | `List[Dict]` |
| `_classify_semantic_type(col)` | 语义类型分类 | `str` |
| `_detect_date_columns()` | 日期识别增强 | `Dict` |
| `_assess_sample_size()` | 样本量评估 | `Dict` |
| `_check_collinearity()` | 共线性检测 | `Dict` |
| `_check_normality()` | 正态性预检 | `Dict` |
| `_check_categorical_dist()` | 分类分布检查 | `Dict` |
| `_check_missing_residual()` | 缺失值残留检查 | `Dict` |
| `_detect_time_dimension()` | 时间维度检测 | `Dict` |
| `_generate_recommendations()` | 综合推荐算法 | `Dict` |
| `_render_report()` | 渲染 Markdown 报告 | `str` |

### 6.4 可调参数（类常量）

```python
class DataAuditor:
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
```

---

## 7. 报告模板

审查报告输出为 Markdown，结构如下：

```markdown
# 📋 数据审查报告

**标题**: {title}
**生成时间**: {timestamp}
**数据规模**: {n_rows} 行 × {n_cols} 列

---

## 1. 数据类型画像

{按列输出卡片表格}

### 概要统计

| 语义类型 | 列数 | 列名 |
|----------|------|------|
| 🔢 数值 | {n} | {cols} |
| 🏷️ 分类 | {n} | {cols} |
| 📅 日期 | {n} | {cols} |
| 🔢 二值 | {n} | {cols} |
| 🆔 标识符 | {n} | {cols} |

---

## 2. 日期识别增强

{如果检测到新日期列}
### 发现的日期列

| 列名 | 原始 dtype | 解析成功率 | 建议转换 |
|------|-----------|-----------|---------|
| InvoiceDate | object | 98.0% | datetime64[ns] |

{否则}
未发现需要转换的日期列。

---

## 3. 样本量评估

| 方法 | 要求 | 实际 | 是否满足 |
|------|------|------|----------|
| normality | ≥ 3 行 | 1000 行 | ✅ |
| ttest | 每组 ≥ 2 行 | 组0: 650, 组1: 350 | ✅ |
| ... | ... | ... | ... |

---

## 4. 共线性检测

{如果存在共线性}
### ⚠️ 共线性警告

| 列对 | 相关系数 | 严重程度 |
|------|---------|---------|
| Salary ↔ Bonus | 0.92 | 🔴 严重 |

### VIF 分析

| 列名 | VIF | 状态 |
|------|-----|------|
| Salary | 12.5 | ⚠️ > 10 |

{否则}
未检测到显著共线性（|r| < 0.8）。

---

## 5. 正态性预检

| 列名 | 分布形态 | 检验方法 | p 值 | 偏度 |
|------|---------|---------|------|------|
| Age | 正态 ✅ | Shapiro-Wilk | 0.340 | 0.15 |
| Salary | 偏态 ⚠️ | K-S | 0.001 | 2.50 |

---

## 6. 分类分布

| 列名 | 类别数 | 最大类 | 最大占比 | 均衡性 |
|------|--------|--------|---------|--------|
| Department | 5 | Engineering | 65% | ✅ 均衡 |
| Country | 15 | China | 85% | ❌ 不均衡 |

---

## 7. 缺失值残留

{如果有缺失}
### 残留缺失统计

| 列名 | 缺失数 | 缺失率 |
|------|--------|--------|
| Salary | 10 | 1.0% |

**总体缺失率**: 0.19% (15 / 8000)

{否则}
数据无缺失值，清洗完整。

---

## 8. 时间维度检测

{如果有日期列}
| 列名 | 有序性 | 间隔规律 | 粒度 | 数据点 | 时序特征 |
|------|--------|---------|------|--------|---------|
| InvoiceDate | ✅ 有序 | ✅ 规律 | 日 | 365 | 强 |

**时序分析可行性**: ✅ 可执行

{否则}
无日期列，时序分析不可用。

---

## 9. 综合推荐

### ✅ 推荐执行的方法

| 优先级 | 方法 | 说明 |
|--------|------|------|
| 1 | normality | 5 个数值列可执行正态性检验 |
| 2 | ttest | 二值列 Promoted 可做分组 |
| ... | ... | ... |

### ❌ 跳过的方法

| 方法 | 原因 |
|------|------|
| logistic_regression | 无二值列作为目标变量 |
| time_series | 无日期列 |
| ... | ... |

### ⚠️ 全局警告

{如果有}
- Salary 与 Bonus 高度共线 (r=0.92)
- ...

---

*审查完成。推荐 {n} 个方法，跳过 {m} 个方法。*
```

---

## 8. main.py 改动规格

### 8.1 新增 import

```python
try:
    from data_auditor import DataAuditor
    HAS_DATA_AUDITOR = True
except ImportError as e:
    HAS_DATA_AUDITOR = False
    DataAuditor = None
```

与现有模块导入风格一致（try/except 包裹，设 boolean flag）。

### 8.2 新增 CLI 参数

```python
parser.add_argument(
    '--no-audit',
    action='store_true',
    help='跳过数据审查步骤，回退到自动方法选择'
)
```

### 8.3 步骤编号变更

```
v2.0:  total_steps = 7 (deep) / 4 (basic) + store
v2.1:  total_steps = 8 (deep) / 5 (deep+no-audit) / 4 (basic) + store
```

具体逻辑：
- `args.deep and not args.no_audit` → total_steps = 8
- `args.deep and args.no_audit` → total_steps = 7（与 v2.0 相同）
- `not args.deep` → total_steps = 4（不变）

### 8.4 新增步骤：数据审查（步骤 5）

插入位置：步骤 4（基础分析）之后、原步骤 5（深度分析）之前。

```python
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
            skipped = [m['method'] for m in audit_result['skipped_methods']]

            results['steps']['audit'] = {
                'status': 'ok',
                'path': audit_report_path,
                'recommended': recommended,
                'skipped': skipped,
                'warnings': audit_result['warnings'],
            }
            results['files']['audit_report'] = audit_report_path

            print(f"OK (推荐 {len(recommended)}, 跳过 {len(skipped)})")
            if audit_result['warnings']:
                for w in audit_result['warnings'][:3]:
                    print(f"      {w}")
        except Exception as e:
            print(f"\n[WARN] 数据审查失败: {e}")
            results['steps']['audit'] = {'status': 'failed', 'error': str(e)}
elif args.deep and args.no_audit:
    step_num += 1
    print(f"[{step_num}/{total_steps}] 跳过数据审查 (--no-audit)")
    results['steps']['audit'] = {'status': 'skipped'}
```

### 8.5 深度分析方法选择逻辑变更

将原 `auto_select_methods(df)` 替换为审查结果驱动：

```python
# 原逻辑:
if args.methods == 'all':
    methods_to_run = auto_select_methods(df)
else:
    methods_to_run = [m.strip() for m in args.methods.split(',')]

# 新逻辑:
if args.methods == 'all':
    if audit_result:
        methods_to_run = [m['method'] for m in audit_result['recommended_methods']]
    else:
        methods_to_run = auto_select_methods(df)  # 回退
else:
    methods_to_run = [m.strip() for m in args.methods.split(',')]
```

### 8.6 完成摘要更新

在输出文件部分追加审查报告路径：

```python
if 'audit_report' in results['files']:
    print(f"  - 审查报告: {results['files']['audit_report']}")
```

### 8.7 版本号

`VERSION` 保持 `"2.0.0"` 不变（审查作为 v2.0 的增强，不做大版本号变更）。或者在文档中标记为 `v2.1.0`。

---

## 9. 边界情况和异常处理

### 9.1 空数据

```python
if df.empty or len(df.columns) == 0:
    return {
        'recommended_methods': [],
        'skipped_methods': [all 10 methods],
        'reasons': {each: '数据为空'},
        ...
    }
```

### 9.2 全部为单一类型

- 全数值列、无分类列：chi_square / anova / ttest 跳过
- 全分类列、无数值列：normality / ttest / anova / linear_regression / logistic_regression / kmeans / dbscan 跳过
- 全标识符列：全部跳过

### 9.3 极大数据集

- 列画像：对高基数列，`sample_values` 最多取 5 个（已设计）
- 日期检测：采样前 100 行（`DATE_SAMPLE_ROWS`）
- 正态性预检：大样本自动切换 K-S
- 相关系数矩阵：数值列过多（> 50）时仅计算前 50 列，并给出 warning

### 9.4 单列 DataFrame

- 1 列且为数值：仅 normality 可推荐
- 1 列且为分类：全部跳过

### 9.5 全缺失列

- 若某列 100% 缺失：在列画像中标记，该列不参与任何分析维度
- 在缺失值残留中给出强烈警告

### 9.6 混合 dtype 列（object 列中含数字）

- `pd.to_datetime` 尝试失败不算错误，只是不标记为日期
- object 列中如果大部分值可转为 numeric，在列画像的 `sample_values` 中反映原始值

### 9.7 特殊值

- 列中含 `inf` / `-inf`：在画像中标记，共线性/正态性检测时排除
- 列中含全相同值（cardinality = 1）：在画像中标记，不参与相关系数计算（标准差为 0）

### 9.8 编码问题

- 继承现有 Windows 编码修复机制（TextIOWrapper）
- 报告文件使用 `encoding='utf-8'` 写入
- 日志通过 logging 模块输出，不直接 print 中文

---

## 10. 测试用例

### 10.1 测试文件

`tests/test_data_auditor.py` — 使用 pytest

### 10.2 测试用例清单

#### TC-01: 标准多类型数据

```python
def test_standard_mixed_data():
    """标准场景：数值列 + 分类列 + 二值列 + 日期列"""
    df = pd.DataFrame({
        'ID': range(100),
        'Name': [f'person_{i}' for i in range(100)],
        'Age': np.random.randint(20, 60, 100),
        'Salary': np.random.normal(10000, 2000, 100),
        'Department': np.random.choice(['Tech', 'Marketing', 'Sales', 'HR'], 100),
        'Promoted': np.random.randint(0, 2, 100),
        'JoinDate': pd.date_range('2020-01-01', periods=100, freq='D'),
    })
    auditor = DataAuditor(df, '/tmp/test_audit')
    result = auditor.audit()
    
    # 应推荐大多数方法
    assert 'normality' in [m['method'] for m in result['recommended_methods']]
    assert 'ttest' in [m['method'] for m in result['recommended_methods']]
    assert 'time_series' in [m['method'] for m in result['recommended_methods']]
    # ID 列应被识别为 identifier，不参与分析
    assert 'ID' not in result['profile']['normality_check']['results']
```

#### TC-02: 纯数值数据

```python
def test_pure_numeric():
    """纯数值：无分类列、无日期列"""
    df = pd.DataFrame({
        'X1': np.random.normal(0, 1, 200),
        'X2': np.random.normal(0, 1, 200),
        'X3': np.random.normal(0, 1, 200),
    })
    result = DataAuditor(df, '/tmp/test_audit').audit()
    
    recommended = [m['method'] for m in result['recommended_methods']]
    skipped = [m['method'] for m in result['skipped_methods']]
    
    assert 'normality' in recommended
    assert 'linear_regression' in recommended
    assert 'kmeans' in recommended
    assert 'ttest' in skipped
    assert 'chi_square' in skipped
    assert 'time_series' in skipped
```

#### TC-03: 日期列误判检测

```python
def test_date_column_detection():
    """object dtype 的日期列应被增强识别"""
    df = pd.DataFrame({
        'InvoiceDate': pd.date_range('2024-01-01', periods=100, freq='D').astype(str),
        'Amount': np.random.normal(100, 20, 100),
    })
    result = DataAuditor(df, '/tmp/test_audit').audit()
    
    assert 'InvoiceDate' in result['date_columns_detected']
```

#### TC-04: 共线性检测

```python
def test_collinearity_detection():
    """高度相关的列对应被标记"""
    x = np.random.normal(0, 1, 200)
    df = pd.DataFrame({
        'X1': x,
        'X2': x * 0.95 + np.random.normal(0, 0.05, 200),  # r ≈ 0.95
        'X3': np.random.normal(0, 1, 200),
    })
    result = DataAuditor(df, '/tmp/test_audit').audit()
    
    pairs = result['profile']['collinearity']['high_corr_pairs']
    assert len(pairs) > 0
    assert any(p['col1'] == 'X1' and p['col2'] == 'X2' for p in pairs)
```

#### TC-05: 小样本

```python
def test_small_sample():
    """5 行数据应跳过大部分方法"""
    df = pd.DataFrame({
        'Val': [1, 2, 3, 4, 5],
        'Cat': ['A', 'B', 'A', 'B', 'A'],
        'Bin': [0, 1, 0, 1, 0],
    })
    result = DataAuditor(df, '/tmp/test_audit').audit()
    
    recommended = [m['method'] for m in result['recommended_methods']]
    skipped = [m['method'] for m in result['skipped_methods']]
    
    assert 'kmeans' in skipped   # N < 50
    assert 'dbscan' in skipped
    assert 'normality' in recommended  # N >= 3
```

#### TC-06: 空数据

```python
def test_empty_dataframe():
    """空 DataFrame 应返回全部 skip"""
    df = pd.DataFrame()
    result = DataAuditor(df, '/tmp/test_audit').audit()
    
    assert len(result['recommended_methods']) == 0
    assert len(result['skipped_methods']) == 10
```

#### TC-07: 全缺失列

```python
def test_all_missing_column():
    """全缺失列不应导致崩溃"""
    df = pd.DataFrame({
        'Good': [1, 2, 3, 4, 5],
        'Bad': [np.nan, np.nan, np.nan, np.nan, np.nan],
    })
    result = DataAuditor(df, '/tmp/test_audit').audit()
    # 不应抛出异常
    assert result['profile']['missing_residual']['by_column']['Bad']['rate'] == 1.0
```

#### TC-08: 报告生成

```python
def test_report_generation(tmp_path):
    """验证报告文件生成"""
    df = pd.DataFrame({
        'A': np.random.normal(0, 1, 50),
        'B': np.random.normal(0, 1, 50),
    })
    auditor = DataAuditor(df, str(tmp_path))
    auditor.audit()
    path = auditor.save_report()
    
    assert os.path.exists(path)
    content = open(path, encoding='utf-8').read()
    assert '# 📋 数据审查报告' in content or '数据审查报告' in content
    assert '综合推荐' in content
```

#### TC-09: 无二值列时逻辑回归跳过

```python
def test_no_binary_skips_logistic():
    """无二值列 → logistic_regression 跳过"""
    df = pd.DataFrame({
        'X1': np.random.normal(0, 1, 100),
        'X2': np.random.normal(0, 1, 100),
        'Cat': np.random.choice(['A', 'B', 'C'], 100),
    })
    result = DataAuditor(df, '/tmp/test_audit').audit()
    
    skipped_methods = [m['method'] for m in result['skipped_methods']]
    assert 'logistic_regression' in skipped_methods
```

#### TC-10: 时序特征检测

```python
def test_time_series_detection():
    """有序日期列应被识别为时序数据"""
    df = pd.DataFrame({
        'Date': pd.date_range('2023-01-01', periods=365, freq='D'),
        'Value': np.random.normal(100, 10, 365),
    })
    result = DataAuditor(df, '/tmp/test_audit').audit()
    
    ts = result['profile']['time_dimension']
    assert ts['overall_ts_feasibility'] is True
    recommended = [m['method'] for m in result['recommended_methods']]
    assert 'time_series' in recommended
    assert 'moving_average' in recommended
```

---

## 附录 A: 现有 `auto_select_methods()` 与审查推荐对比

| 场景 | auto_select_methods | 审查推荐 |
|------|---------------------|---------|
| 样本量不足 | ❌ 不检查 | ✅ 跳过 + 理由 |
| 共线性 | ❌ 不检查 | ✅ 带警告推荐 |
| 正态性 | ❌ 不检查 | ✅ 预检并影响解释 |
| 日期列误判 | ❌ 仅看 dtype | ✅ 增强识别 |
| 分类不均衡 | ❌ 不检查 | ✅ 带警告 |
| 缺失值残留 | ❌ 不检查 | ✅ 统计 + 警告 |
| 极度不均衡二值列 | ❌ 正常推荐 | ✅ 带强烈警告 |
| 高维 DBSCAN | ❌ 正常推荐 | ✅ 带性能警告 |

## 附录 B: 审查报告注入统一报告

审查报告的 Markdown 内容应被 `AnalysisReport` 注入，作为深度分析的前置说明。

在 `main.py` 统一报告步骤中追加：

```python
if audit_report_path and os.path.exists(audit_report_path):
    with open(audit_report_path, 'r', encoding='utf-8') as f:
        report.add_audit_report(f.read())
```

`AnalysisReport` 需新增方法：

```python
def add_audit_report(self, audit_text: str) -> "AnalysisReport":
    """注入数据审查报告文本"""
    self._audit_text = audit_text
    return self
```

并在统一报告的 `_render_sections()` 中将审查报告排在深度分析段落之前。
