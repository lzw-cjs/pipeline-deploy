# S5 规格文档 — main.py CLI 整合 + 文档 + 端到端测试

**项目**: data-analysis-pipeline v2.0
**阶段**: S5 / 5 (收官)
**文件**: `main.py` (重写) + `README.md` (更新)
**预估产出**: ~20-30KB

---

## 1. 目标

将 v2.0 全部模块 (data_store / deep_analyzer / analysis_report) 整合到 `main.py` CLI，实现一键端到端分析。

**v1.0 流程**: 读取 → 质量检测 → 清洗 → 基础报告
**v2.0 流程**: 读取 → 质量检测 → 清洗 → 基础报告 → [深度分析] → [统一报告] → [MySQL存储]

---

## 2. CLI 参数设计

```
python main.py <file> [options]

必选:
  <file>                          输入数据文件 (CSV/Excel)

基本选项:
  -o, --output DIR                输出目录 (默认: outputs/)
  --fill STRATEGY                 缺失值填充: mean/median/mode/ffill/bfill/drop (默认: median)
  --outlier STRATEGY              异常值处理: clip/remove/keep (默认: clip)
  --group-by COL                  分组分析列名
  --no-clean                      跳过数据清洗
  --no-quality                    跳过质量检测
  --demo                          使用内置示例数据

v2.0 新增:
  --deep                          启用深度分析
  --methods METHOD1,METHOD2,...   指定深度分析方法 (默认: all)
  --theme THEME                   HTML 报告主题: default/dark/minimal (默认: default)
  --format FMT                    输出格式: md/html/pdf (默认: html, 可多选: md,html)
  --store                         启用 MySQL 存储
  --db-url URL                    MySQL 连接 URL (默认: mysql://root:password@localhost:3306/data_analysis)
  --no-report                     跳过报告生成 (仅清洗+存储)

信息:
  --list-methods                  列出所有可用的深度分析方法并退出
  --version                       显示版本号
  -h, --help                      帮助信息
```

---

## 3. 深度分析方法自动选择

当用户使用 `--deep` 但未指定 `--methods` 时，根据数据特征自动选择合适的方法：

```python
def auto_select_methods(df: pd.DataFrame) -> List[str]:
    """
    自动选择适合的深度分析方法

    规则:
    - 数值列 >= 1: 正态性检验
    - 数值列 >= 1 且 分类列 >= 1: t 检验, ANOVA
    - 分类列 >= 2: 卡方检验
    - 数值列 >= 2: 线性回归 (用第一个数值列作 target)
    - 存在二值列 (0/1): 逻辑回归
    - 数值列 >= 3: K-Means 聚类
    - 数值列 >= 3: DBSCAN 聚类
    - 存在日期列 且 数值列 >= 1: 时序分解 + 移动平均

    Returns:
        list[str]: 方法名列表
    """
```

**`--methods` 可选值**:
`normality`, `ttest`, `anova`, `chi_square`, `linear_regression`, `logistic_regression`, `kmeans`, `dbscan`, `time_series`, `moving_average`, `all`

---

## 4. 主流程 (run_pipeline)

```python
def run_pipeline(args) -> dict:
    """
    v2.0 完整流水线

    Steps:
    1. 读取数据 (CSV/Excel/demo)
    2. 质量检测 (可跳过)
    3. 数据清洗 (可跳过)
    4. 基础分析报告 (ReportGenerator) — 始终执行
    5. 深度分析 (DeepAnalyzer) — 仅当 --deep
       5.1 自动选择或用户指定方法
       5.2 逐个执行分析方法
    6. 统一报告 (AnalysisReport) — 仅当 --deep
       6.1 整合基础分析 + 深度分析 + 质量 + 清洗
       6.2 生成 Markdown/HTML/PDF
    7. MySQL 存储 (DataStore) — 仅当 --store
    8. 输出结果摘要
    """
```

### 4.1 输出目录结构

```
outputs/
├── reports/
│   ├── quality_report.md          # 质量报告
│   ├── cleaning_log.md            # 清洗日志
│   ├── basic_report.md            # 基础分析报告 (v1.0 格式)
│   ├── analysis_report.md         # 统一报告 Markdown (--deep 时)
│   └── analysis_report.html       # 统一报告 HTML (--deep 时)
└── charts/                        # 图表目录
    ├── normality_*.png
    ├── ttest_*.png
    ├── ...
```

---

## 5. 模块对接细节

### 5.1 深度分析方法参数映射

```python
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
```

### 5.2 自动参数选择辅助函数

```python
def _auto_ttest(analyzer, df):
    """自动选择 t 检验参数: 找第一个二值列做 group_col"""
    binary_cols = [c for c in df.columns if set(df[c].dropna().unique()) <= {0, 1}]
    numeric_cols = df.select_dtypes(include='number').columns.tolist()
    if binary_cols and numeric_cols:
        analyzer.add_t_test(value_col=numeric_cols[0], group_col=binary_cols[0])

def _auto_anova(analyzer, df):
    """自动选择 ANOVA 参数: 找分类列做 group_col"""
    cat_cols = df.select_dtypes(include='object').columns.tolist()
    numeric_cols = df.select_dtypes(include='number').columns.tolist()
    if cat_cols and numeric_cols:
        analyzer.add_anova(value_col=numeric_cols[0], group_col=cat_cols[0])

def _auto_chi_square(analyzer, df):
    """自动选择卡方检验参数"""
    cat_cols = df.select_dtypes(include='object').columns.tolist()
    if len(cat_cols) >= 2:
        analyzer.add_chi_square(col1=cat_cols[0], col2=cat_cols[1])

def _auto_linear_regression(analyzer, df):
    """自动选择线性回归参数"""
    numeric_cols = df.select_dtypes(include='number').columns.tolist()
    if len(numeric_cols) >= 2:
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
    date_cols = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]
    numeric_cols = df.select_dtypes(include='number').columns.tolist()
    if date_cols and numeric_cols:
        if method == 'ma':
            analyzer.add_moving_average(date_col=date_cols[0], value_col=numeric_cols[0])
        else:
            analyzer.add_time_series_decomposition(date_col=date_cols[0], value_col=numeric_cols[0])
```

---

## 6. --list-methods 输出格式

```
可用深度分析方法:

  normality       正态性检验 (Shapiro-Wilk / K-S)
  ttest           独立样本 t 检验
  anova           单因素方差分析 (ANOVA)
  chi_square      卡方独立性检验
  linear_regression  线性回归 (OLS)
  logistic_regression 逻辑回归
  kmeans          K-Means 聚类分析
  dbscan          DBSCAN 密度聚类
  time_series     时序分解 (趋势/季节性/残差)
  moving_average  移动平均 (SMA/EMA)

  all             执行所有自动选择的方法

使用 --deep 启用深度分析，--methods 指定方法 (逗号分隔)。
```

---

## 7. 运行结果摘要 (终端输出)

```
============================================================
  数据分析流水线 v2.0
  2026-03-23 21:45:00
============================================================

[1/7] 读取数据...          ✅ 200 行 x 10 列
[2/7] 质量检测...          ✅ quality_report.md
[3/7] 数据清洗...          ✅ 200→198行, 缺失值 -4
[4/7] 基础分析...          ✅ 4 个分析段落
[5/7] 深度分析...          ✅ 8/8 方法完成, 10 张图表
[6/7] 统一报告...          ✅ HTML + Markdown, 4 条建议, 健康 94/A
[7/7] MySQL 存储...        ⏭️  未启用

============================================================
  完成! 耗时 12.34s
============================================================

📊 数据健康度: 94/100 (等级 A)
💡 智能建议: 4 条
   1. [HIGH] 聚类质量验证建议
   2. [MEDIUM] 非正态数据参与回归分析
   3. [MEDIUM] 分类变量与数值聚类的交叉策略
   4. [MEDIUM] 多重共线性风险提醒

📁 输出文件:
   outputs/reports/analysis_report.html
   outputs/reports/analysis_report.md
   outputs/charts/ (10 张图表)
```

---

## 8. README.md 更新

更新项目 README，包含:
- 项目简介
- v2.0 功能特性
- 安装依赖
- 快速开始 (3 个示例: 基础分析 / 深度分析 / 深度+存储)
- CLI 参数说明
- 深度分析方法列表
- 报告主题说明
- MySQL 配置
- 项目结构

---

## 9. 代码质量要求

- 类型注解
- docstring
- logger 替代 print
- Windows 编码兼容
- 异常处理: 每个步骤独立 try/except，失败不中断流水线
- 导入错误友好提示 (如缺少 mysql-connector-python)
- 不修改 src/ 下的任何现有文件
- v1.0 的基础分析流程保持完全兼容 (不加 --deep 时行为与 v1.0 一致)

---

## 10. 不要做的事

- ❌ 不要修改 `src/` 下的任何文件
- ❌ 不要引入新的 pip 依赖 (除已有的 pandas/numpy/matplotlib/scipy/sklearn/mysql-connector-python)
- ❌ 不要使用 argparse 之外的 CLI 库 (不用 click/typer)
- ❌ 不要硬编码中文路径
- ❌ 不要使用 emoji 在 logger 输出中 (终端编码兼容性)

---

## 11. 测试

文件末尾 `if __name__ == "__main__"` 之外，在 `main.py` 中保留原有入口。

手动测试命令 (写入 README):
```bash
# 基础分析 (v1.0 兼容)
python main.py --demo

# 深度分析
python main.py --demo --deep

# 指定方法和主题
python main.py --demo --deep --methods normality,ttest,anova --theme dark

# HTML + Markdown 双输出
python main.py --demo --deep --format md,html

# 列出方法
python main.py --list-methods

# 版本
python main.py --version
```

---

*S5 Planner 完成: 2026-03-23 21:45 GMT+8*
*预估 Builder 产出: 20-30KB*
