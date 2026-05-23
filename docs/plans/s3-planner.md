# S3 Planner 规格文档 — 深度分析 (下): 聚类分析 + 时序分析

**规划时间**: 2026-03-23 20:04 GMT+8
**Planner**: GLM5Turbo
**目标阶段**: S3 / 5
**产出文件**: `src/deep_analyzer.py`（追加，不新建文件）
**前置依赖**: S2 已完成的 deep_analyzer.py（61KB）

---

## 1. 任务说明

在现有 `deep_analyzer.py` 的 S3 预留位置（L1392-1408）**追加** 4 个分析方法：
- `add_kmeans_clustering()` — K-Means 聚类
- `add_dbscan_clustering()` — DBSCAN 密度聚类
- `add_time_series_decomposition()` — 时序分解
- `add_moving_average()` — 移动平均分析

同时在建议引擎中追加聚类和时序的建议规则。

**注意**: 是追加到现有文件，不是新建文件。Builder 需要替换预留的注释块。

---

## 2. 接口定义

### 2.1 K-Means 聚类

```python
def add_kmeans_clustering(
    self,
    features: list = None,          # 特征列 (None=所有数值列)
    n_clusters: int = 3,            # 聚类数
    scale: bool = True,             # 是否标准化 (推荐，K-Means 对尺度敏感)
    init_method: str = "k-means++", # 初始化方法
    n_init: int = 10,               # 不同初始值运行次数
    max_iter: int = 300,            # 最大迭代次数
    random_state: int = 42,
) -> "DeepAnalyzer":
    """
    K-Means 聚类分析

    自动评估:
    - 肘部法则 (Elbow Method): 计算 K=2 到 K=10 的 SSE
    - 轮廓系数 (Silhouette Score): 评估聚类质量
    - 如果用户指定 n_clusters，直接用；否则自动选择最优 K

    前提:
    - 至少 2 个数值列
    - 至少 10 行数据

    生成图表:
    1. 肘部法则图 (SSE vs K) — 自动选择 K 时生成
    2. 轮廓系数图 (Silhouette per sample) — 如果样本量 <= 5000
    3. 聚类散点图 (PCA 降维到 2D) — 彩色显示各聚类
    4. 聚类特征雷达图 / 平行坐标图 — 展示各聚类特征分布

    生成建议:
    - 轮廓系数 > 0.7 → 聚类效果良好
    - 轮廓系数 0.4-0.7 → 聚类效果一般
    - 轮廓系数 < 0.4 → 聚类效果较差
    - 各聚类的样本量和特征特征描述
    """
    ...
```

### 2.2 DBSCAN 聚类

```python
def add_dbscan_clustering(
    self,
    features: list = None,          # 特征列
    eps: float = None,              # 邻域半径 (None=自动估计 via k-distance)
    min_samples: int = 5,           # 最小样本数
    scale: bool = True,             # 是否标准化
) -> "DeepAnalyzer":
    """
    DBSCAN 密度聚类分析

    特点:
    - 不需预先指定聚类数
    - 能发现任意形状的聚类
    - 自动识别噪声点（异常值）

    自动评估:
    - eps 自动估计: 使用 k-distance 图（k=min_samples）找拐点
    - 如果用户指定 eps，直接用

    前提:
    - 至少 2 个数值列
    - 至少 20 行数据

    生成图表:
    1. k-distance 图 (用于确定 eps) — 自动估计时生成
    2. 聚类散点图 (PCA 降维到 2D) — 噪声点用灰色标记
    3. 聚类大小分布饼图

    生成建议:
    - 噪声点比例过高 → 调大 eps 或调小 min_samples
    - 只找到 1 个聚类 → eps 过大或数据本身无聚类结构
    - 找到过多聚类 → eps 过小
    - 与 K-Means 结果对比建议
    """
    ...
```

### 2.3 时序分解

```python
def add_time_series_decomposition(
    self,
    value_col: str,                 # 数值列（时间序列值）
    date_col: str = None,           # 日期列 (None=用索引)
    period: int = None,             # 周期 (None=自动检测)
    model: str = "additive",        # "additive" / "multiplicative"
) -> "DeepAnalyzer":
    """
    时序分解 (趋势 + 季节性 + 残差)

    自动检测:
    - 日期列: 自动查找 datetime 类型的列
    - 周期: 通过自相关函数 (ACF) 自动检测，或用户指定

    前提:
    - 需要时间序列数据（日期列 + 数值列）
    - 至少 2 个完整周期
    - 缺失值处理: 自动线性插值

    生成图表:
    1. 时序分解图 (趋势 / 季节性 / 残差 四合一)
    2. 原始数据 + 趋势线 叠加图
    3. ACF 自相关图 (用于辅助周期判断)

    生成建议:
    - 趋势方向和强度
    - 季节性是否显著
    - 残差是否随机（是否还有未捕获的模式）
    - 预测建议
    """
    ...
```

### 2.4 移动平均分析

```python
def add_moving_average(
    self,
    value_col: str,                 # 数值列
    windows: list = None,           # 窗口大小列表 (None=[7, 30, 90])
    date_col: str = None,           # 日期列
) -> "DeepAnalyzer":
    """
    移动平均分析 (趋势平滑)

    支持:
    - 简单移动平均 (SMA)
    - 指数加权移动平均 (EMA)
    - 自适应窗口: 根据数据量自动推荐窗口大小

    前提:
    - 需要时间序列数据
    - 数据按时间排序

    生成图表:
    1. 多窗口移动平均叠加图 (原始数据 + SMA + EMA)
    2. 不同窗口平滑效果对比

    生成建议:
    - 哪个窗口最适合当前数据
    - 趋势方向
    - 波动性分析
    """
    ...
```

---

## 3. 建议引擎扩展

在 `_generate_suggestions()` 路由中追加：

```python
elif analysis_type == "kmeans_clustering":
    return self._suggest_clustering("kmeans", finding, level, rule_context)
elif analysis_type == "dbscan_clustering":
    return self._suggest_clustering("dbscan", finding, level, rule_context)
elif analysis_type == "time_series":
    return self._suggest_time_series(finding, level, rule_context)
elif analysis_type == "moving_average":
    return self._suggest_time_series(finding, level, rule_context)
```

### 聚类建议规则 (`_suggest_clustering`)

| 场景 | 建议 |
|------|------|
| 轮廓系数 > 0.7 | 聚类效果优秀，各聚类分离度高 |
| 轮廓系数 0.5-0.7 | 聚类效果良好 |
| 轮廓系数 0.25-0.5 | 聚类效果一般，可调整 K |
| 轮廓系数 < 0.25 | 聚类效果较差，数据可能不适合 K-Means |
| 某聚类样本量 < 5% | 该聚类过小，考虑合并或调整 K |
| 某聚类样本量 > 60% | 该聚类过大，可能需要增加 K |
| DBSCAN 噪声点 > 30% | 噪声比例过高，建议调大 eps |
| DBSCAN 只找到 1 类 | 数据可能无聚类结构，或 eps 过大 |

### 时序建议规则 (`_suggest_time_series`)

| 场景 | 建议 |
|------|------|
| 趋势显著上升 | 整体呈上升趋势，考虑增长预测 |
| 趋势显著下降 | 整体呈下降趋势，需关注原因 |
| 趋势平稳 | 无明显趋势，数据相对稳定 |
| 季节性显著 | 存在周期性波动，周期={period}，可做季节性预测 |
| 残差有自相关 | 残差中仍有模式未捕获，考虑 ARIMA 等模型 |
| 残差随机 | 分解效果良好，趋势和季节性已充分提取 |
| 波动增大 | 近期波动加大，不确定性增加 |

---

## 4. 编码规范（与 S2 一致）

1. **替换预留注释块**: 将 L1392-1408 的 TODO 注释替换为实际代码
2. **分隔注释**: 用 `# ==================== 分析模块: 聚类分析 ====================` 和 `# ==================== 分析模块: 时序分析 ====================` 分隔
3. **链式调用**: 所有 add_* 方法 return self
4. **中文 docstring**: Args / Returns 格式
5. **每个分析**: 生成图表 + 文字结论 + 建议，格式与 S2 一致
6. **错误处理**: 列不存在 / 数据不足 / 类型不匹配 → 友好提示 + return self
7. **plt.close()**: 每次保存图表后关闭
8. **导入**: 在文件顶部追加 `from sklearn.cluster import KMeans, DBSCAN`、`from sklearn.preprocessing import StandardScaler`、`from sklearn.decomposition import PCA`、`from sklearn.metrics import silhouette_score`、`from scipy.signal import periodogram` 等（检查 S2 是否已导入，避免重复）

---

## 5. 依赖追加

大部分依赖 scikit-learn 和 scipy 已在 S2 引入，确认即可：
```
scikit-learn>=1.0.0    # S2 已引入 (KMeans, DBSCAN, StandardScaler, PCA, silhouette_score)
scipy>=1.7.0           # S2 已引入 (ACF 用于周期检测)
statsmodels>=0.13.0    # S2 已引入 (seasonal_decompose)
```

如需额外依赖（如 `statsmodels.tsa.seasonal.seasonal_decompose`），确认已在 S2 引入范围内。

---

## 6. 验收标准

### 功能完整性
- [ ] K-Means 聚类：自动/手动 K、肘部法则、轮廓系数、PCA 可视化
- [ ] DBSCAN 聚类：自动 eps 估计、噪声点识别、密度可视化
- [ ] 时序分解：自动日期检测、自动周期检测、三成分提取
- [ ] 移动平均：多窗口 SMA/EMA、趋势对比

### 图表
- [ ] 每个分析至少 2 张图表
- [ ] K-Means: 肘部图 + 轮廓图 + PCA 散点图 + 特征分布图 (至少3张)
- [ ] DBSCAN: k-distance 图 + PCA 散点图 + 聚类大小饼图 (至少2张)
- [ ] 时序分解: 分解图 + 趋势叠加图 + ACF 图 (至少2张)
- [ ] 移动平均: 多窗口叠加图 (至少1张)

### 建议引擎
- [ ] `_suggest_clustering()` 实现所有聚类建议规则
- [ ] `_suggest_time_series()` 实现所有时序建议规则
- [ ] `_generate_suggestions()` 路由包含 4 个新类型

### 代码质量
- [ ] 语法正确，与 S2 代码无冲突
- [ ] 不破坏 S2 已有的任何方法
- [ ] 新增 import 不重复
- [ ] 风格与 S2 完全一致

---

## 7. `__main__` 更新

在现有测试代码中追加 S3 的测试（使用合成数据）：
- 生成一个带时间列的合成数据集（200行，3个数值特征 + 1个日期列）
- 测试 K-Means 聚类
- 测试 DBSCAN 聚类
- 测试时序分解
- 测试移动平均

---

## 8. 实现要点（Builder 注意）

### 8.1 替换策略
- 找到 `# ==================== 分析模块: 聚类分析 (S3 预留) ====================` 到 `# ==================== 报告生成 ====================` 之间的内容
- 替换为实际的聚类和时序分析方法
- 不要修改 `# ==================== 报告生成 ====================` 之后的任何代码

### 8.2 PCA 降维
- 当特征 > 2 时，用 PCA 降到 2D 做散点图
- 在图中标注 PCA 解释方差比例

### 8.3 时序数据准备
- 自动查找 datetime 类型的列作为日期列
- 如果没有，检查 DataFrame 索引是否为 DatetimeIndex
- 自动按日期排序

### 8.4 缺失值处理
- 聚类: 删除含缺失值的行（并提示删除了多少行）
- 时序: 线性插值填充（更合理）

### 8.5 建议引擎路由
- 在 `_generate_suggestions()` 的 `else` 分支之前追加聚类和时序的 elif 分支
- 新增 `_suggest_clustering()` 和 `_suggest_time_series()` 方法
- 位置放在 `_suggest_chi_square()` 之后、`# ==================== 图表工具 ====================` 之前

---

*Planner: GLM5Turbo | 2026-03-23 20:04 GMT+8*
*下一步: 交给 Builder (GLM47) 追加实现*
