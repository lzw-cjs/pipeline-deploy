"""
数据清洗模块 - data_cleaner.py
根据质量检测报告自动清洗数据，支持多种策略和清洗日志
"""

import pandas as pd
import numpy as np
import os
import sys
import io
import re
import logging
from datetime import datetime
from typing import Optional, Union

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


class DataCleaner:
    """
    数据清洗器 - 链式操作，逐步清洗

    支持操作:
    - fill_missing: 缺失值填充 (mean/median/mode/constant/ffill/bfill/drop)
    - remove_duplicates: 删除重复行
    - fix_dtypes: 数据类型修正
    - handle_outliers: 异常值处理 (remove/clip/keep)
    """

    def __init__(self, df: pd.DataFrame):
        """
        Args:
            df: 原始 DataFrame (不会被修改)
        """
        self.original = df.copy()
        self.df = df.copy()
        self.original_rows = len(df)
        self.original_cols = len(df.columns)
        self.log_entries = []
        self.warnings = []           # v3.0: 清洗警告列表
        self.constant_columns = []   # v3.0: 填充后变成常量的列
        self.high_missing_filled = []  # v3.0: 高缺失率(>50%)填充的列
        self._snapshot_before = self._make_snapshot(self.df)

    # ==================== 快照工具 ====================

    def _make_snapshot(self, df: pd.DataFrame) -> dict:
        """创建数据快照"""
        cols = list(df.columns)
        return {
            "rows": len(df),
            "cols": len(cols),
            "columns": cols,
            "dtypes": {col: str(df[col].dtype) for col in cols},
            "null_counts": {col: int(df[col].isnull().sum()) for col in cols},
            "total_nulls": int(df.isnull().sum().sum()),
            "duplicated": int(df.duplicated().sum()),
        }

    def _add_log(self, step: str, action: str, details: str, changed: bool = True):
        """添加清洗日志"""
        after = self._make_snapshot(self.df)
        self.log_entries.append({
            "step": step,
            "action": action,
            "details": details,
            "before": self._snapshot_before,
            "after": after,
            "changed": changed,
        })
        self._snapshot_before = after

    # ==================== v3.0: 智能缺失值分层处理 ====================

    def smart_fill_missing(
        self,
        low_threshold: float = 0.1,
        high_threshold: float = 0.5,
        high_action: str = "fill",
        drop_cols: bool = False,
    ) -> "DataCleaner":
        """
        v3.0: 按缺失率分层填充

        Args:
            low_threshold: 低缺失率阈值 (默认 0.1 = 10%)
            high_threshold: 高缺失率阈值 (默认 0.5 = 50%)
            high_action: 高缺失列处理方式
                - "fill": 强制填充 (当前行为，加警告)
                - "drop": 删除该列
            drop_cols: 是否删除高缺失列 (等价于 high_action="drop")

        Returns:
            self
        """
        if drop_cols:
            high_action = "drop"

        n_rows = len(self.df)
        total_filled = 0
        total_dropped_cols = []
        layer_stats = {"low": 0, "mid": 0, "high": 0, "dropped": 0}

        for col in list(self.df.columns):
            null_count = self.df[col].isnull().sum()
            null_rate = null_count / n_rows if n_rows > 0 else 0

            if null_count == 0:
                continue

            is_numeric = pd.api.types.is_numeric_dtype(self.df[col])

            if null_rate <= low_threshold:
                # ===== 低缺失率 (<10%): 中位数/众数填充 =====
                if is_numeric:
                    fill_val = self.df[col].median()
                else:
                    mode_vals = self.df[col].mode()
                    fill_val = mode_vals.iloc[0] if len(mode_vals) > 0 else ""
                before = int(self.df[col].isnull().sum())
                self.df[col] = self.df[col].fillna(fill_val)
                filled = before - int(self.df[col].isnull().sum())
                total_filled += filled
                layer_stats["low"] += 1

            elif null_rate <= high_threshold:
                # ===== 中缺失率 (10-50%): 中位数/众数填充 + 警告 =====
                if is_numeric:
                    fill_val = self.df[col].median()
                else:
                    mode_vals = self.df[col].mode()
                    fill_val = mode_vals.iloc[0] if len(mode_vals) > 0 else ""
                before = int(self.df[col].isnull().sum())
                self.df[col] = self.df[col].fillna(fill_val)
                filled = before - int(self.df[col].isnull().sum())
                total_filled += filled
                layer_stats["mid"] += 1
                self.warnings.append(
                    f"[!] [{col}] 缺失率 {null_rate:.1%} ({null_count}/{n_rows})，"
                    f"已用中位数/众数填充，分析结果可能受影响"
                )

            else:
                # ===== 高缺失率 (>50%): 警告 + 按策略处理 =====
                layer_stats["high"] += 1
                self.high_missing_filled.append({
                    "column": col,
                    "null_rate": round(null_rate, 4),
                    "null_count": int(null_count),
                })

                if high_action == "drop":
                    self.df = self.df.drop(columns=[col])
                    total_dropped_cols.append(col)
                    layer_stats["dropped"] += 1
                    self.warnings.append(
                        f"[!] [{col}] 缺失率 {null_rate:.1%}，已删除该列"
                    )
                else:
                    # 强制填充 + 强警告
                    if is_numeric:
                        fill_val = self.df[col].median()
                    else:
                        mode_vals = self.df[col].mode()
                        fill_val = mode_vals.iloc[0] if len(mode_vals) > 0 else ""
                    before = int(self.df[col].isnull().sum())
                    self.df[col] = self.df[col].fillna(fill_val)
                    filled = before - int(self.df[col].isnull().sum())
                    total_filled += filled
                    self.warnings.append(
                        f"[!!] [{col}] 缺失率 {null_rate:.1%} ({null_count}/{n_rows})，"
                        f"强制填充后结果可能严重失真，建议谨慎解读"
                    )

        # v3.0: 常量列检测（填充后唯一值 ≤ 2 的列）
        self._detect_constant_columns()

        drop_info = f"，删除 {len(total_dropped_cols)} 列 ({', '.join(total_dropped_cols)})" if total_dropped_cols else ""
        self._add_log(
            "智能缺失值处理 (v3.0)",
            f"分层策略: <{low_threshold:.0%} 填充 / {low_threshold:.0%}-{high_threshold:.0%} 填充+警告 / >{high_threshold:.0%} {'删除' if high_action == 'drop' else '填充+警告'}",
            f"低缺失 {layer_stats['low']} 列 | 中缺失 {layer_stats['mid']} 列 | 高缺失 {layer_stats['high']} 列{drop_info} | 共填充 {total_filled} 个缺失值"
        )
        return self

    def _detect_constant_columns(self):
        """v3.0: 检测清洗后变成常量的列 (唯一值 ≤ 2)"""
        for col in self.df.columns:
            n_unique = self.df[col].nunique(dropna=True)
            if n_unique <= 2:
                vals = self.df[col].dropna().unique().tolist()
                self.constant_columns.append({
                    "column": col,
                    "n_unique": int(n_unique),
                    "values": vals[:5],
                })
                if n_unique <= 2 and len(self.original.columns) > 0 and col in self.original.columns:
                    orig_null_rate = self.original[col].isnull().sum() / len(self.original)
                    if orig_null_rate > 0.3:
                        self.warnings.append(
                            f"[!] [{col}] 填充后仅 {n_unique} 个唯一值 ({vals})，"
                            f"可能不适合参与统计分析和建模"
                        )

    def get_cleaning_warnings(self) -> list:
        """v3.0: 获取清洗警告列表"""
        return self.warnings.copy()

    def get_constant_columns(self) -> list:
        """v3.0: 获取常量列列表"""
        return self.constant_columns.copy()

    # ==================== 清洗操作 ====================

    def fill_missing(
        self,
        strategy: str = "median",
        columns: Optional[list] = None,
        fill_value: Optional[Union[str, int, float]] = None,
    ) -> "DataCleaner":
        """
        缺失值填充

        Args:
            strategy: 填充策略
                - mean: 均值 (仅数值列)
                - median: 中位数 (仅数值列)
                - mode: 众数 (所有列)
                - constant: 自定义常量 (需配合 fill_value)
                - ffill: 前向填充
                - bfill: 后向填充
                - drop: 删除含缺失值的行
            columns: 指定列 (None=全部)
            fill_value: 自定义填充值 (strategy='constant' 时使用)

        Returns:
            self (链式调用)
        """
        valid_strategies = ["mean", "median", "mode", "constant", "ffill", "bfill", "drop"]
        if strategy not in valid_strategies:
            raise ValueError(f"不支持的策略: {strategy}，可选: {valid_strategies}")

        target_cols = columns if columns else list(self.df.columns)
        total_filled = 0

        if strategy == "drop":
            before_rows = len(self.df)
            self.df = self.df.dropna(subset=target_cols).reset_index(drop=True)
            dropped = before_rows - len(self.df)
            self._add_log("缺失值处理", f"drop (列: {target_cols})", f"删除 {dropped} 行")
            return self

        for col in target_cols:
            null_count = self.df[col].isnull().sum()
            if null_count == 0:
                continue

            is_numeric = pd.api.types.is_numeric_dtype(self.df[col])

            if strategy == "mean" and is_numeric:
                fill_val = self.df[col].mean()
            elif strategy == "median" and is_numeric:
                fill_val = self.df[col].median()
            elif strategy in ("mean", "median") and not is_numeric:
                # 非数值列回退到 mode
                mode_vals = self.df[col].mode()
                fill_val = mode_vals.iloc[0] if len(mode_vals) > 0 else None
            elif strategy == "mode":
                mode_vals = self.df[col].mode()
                fill_val = mode_vals.iloc[0] if len(mode_vals) > 0 else None
            elif strategy == "constant":
                fill_val = fill_value
            elif strategy == "ffill":
                fill_val = None  # 用 fillna(ffill) 方法
            elif strategy == "bfill":
                fill_val = None
            else:
                mode_vals = self.df[col].mode()
                fill_val = mode_vals.iloc[0] if len(mode_vals) > 0 else None

            if strategy == "ffill":
                before = self.df[col].isnull().sum()
                self.df[col] = self.df[col].ffill()
                filled = before - self.df[col].isnull().sum()
            elif strategy == "bfill":
                before = self.df[col].isnull().sum()
                self.df[col] = self.df[col].bfill()
                filled = before - self.df[col].isnull().sum()
            elif fill_val is not None:
                before = self.df[col].isnull().sum()
                self.df[col] = self.df[col].fillna(fill_val)
                filled = before - self.df[col].isnull().sum()
            else:
                filled = 0

            total_filled += int(filled)
            if filled > 0:
                logger.info(f"  [{col}] 填充 {filled} 个缺失值 (策略: {strategy})")

        self._add_log(
            "缺失值处理",
            f"strategy={strategy} (列: {target_cols})",
            f"共填充 {total_filled} 个缺失值"
        )
        return self

    def remove_duplicates(self, keep: str = "first") -> "DataCleaner":
        """
        删除重复行

        Args:
            keep: 保留哪一条 ('first' / 'last' / False=全部删除)

        Returns:
            self
        """
        if keep not in ("first", "last", False):
            raise ValueError(f"keep 参数无效: {keep}")

        before = len(self.df)
        self.df = self.df.drop_duplicates(keep=keep).reset_index(drop=True)
        removed = before - len(self.df)

        self._add_log(
            "重复值处理",
            f"remove_duplicates (keep={keep})",
            f"删除 {removed} 行重复数据"
        )
        return self

    # 标识符/编码列名称模式 (大小写不敏感)
    _ID_PATTERNS = re.compile(
        r'^(id$|.*_id$|.*_no$|.*_code$|.*_num$|'
        r'invoice\w*|stock\w*|product\w*|order\w*|customer\w*|'
        r'zip\w*|postal\w*|phone\w*|email\w*|'
        r'\w*[Nn]umber\w*|\w*[Cc]ode\w*|\w*[Ii][Dd]\w*)$',
        re.IGNORECASE,
    )

    def fix_dtypes(self, columns: Optional[dict] = None, auto: bool = True,
                   exclude: Optional[list] = None) -> "DataCleaner":
        """
        数据类型修正

        Args:
            columns: 指定列的类型映射，如 {'age': 'int64', 'salary': 'float64'}
            auto: 是否自动检测可转换的列
            exclude: 要排除的列名列表 (不会自动转换)

        Returns:
            self
        """
        excluded = set(exclude or [])
        changes = []

        # 指定列强制转换
        if columns:
            for col, dtype in columns.items():
                if col not in self.df.columns:
                    continue
                old_dtype = str(self.df[col].dtype)
                try:
                    if dtype in ("int", "int64"):
                        self.df[col] = pd.to_numeric(self.df[col], errors='coerce')
                        self.df[col] = self.df[col].astype('Int64')
                    elif dtype in ("float", "float64"):
                        self.df[col] = pd.to_numeric(self.df[col], errors='coerce')
                    else:
                        self.df[col] = self.df[col].astype(dtype)
                    new_dtype = str(self.df[col].dtype)
                    if old_dtype != new_dtype:
                        changes.append(f"{col}: {old_dtype} → {new_dtype}")
                except Exception as e:
                    logger.warning(f"类型转换失败 [{col}]: {e}")

        # 自动检测
        if auto:
            for col in self.df.columns:
                if not pd.api.types.is_object_dtype(self.df[col]):
                    continue

                # 跳过排除列
                if col in excluded:
                    continue

                # 跳过名称匹配标识符/编码模式的列
                if self._ID_PATTERNS.match(col):
                    logger.info(f"  [跳过] {col}: 匹配标识符模式，保持原类型")
                    continue

                # 尝试转为数值
                numeric_try = pd.to_numeric(self.df[col], errors='coerce')
                valid = numeric_try.notna() & self.df[col].notna()

                if valid.sum() == 0:
                    continue  # 纯文本列跳过

                # 如果 >80% 能转换，自动转换
                convert_rate = valid.sum() / self.df[col].notna().sum()
                if convert_rate > 0.8:
                    old_dtype = str(self.df[col].dtype)
                    self.df[col] = numeric_try
                    new_dtype = str(self.df[col].dtype)
                    changes.append(f"{col}: {old_dtype} → {new_dtype} (自动, 转换率 {convert_rate:.0%})")

        self._add_log(
            "类型修正",
            f"auto={auto}, columns={columns}",
            f"修改 {len(changes)} 列类型: {', '.join(changes) if changes else '无变化'}"
        )
        return self

    def handle_outliers(
        self,
        strategy: str = "clip",
        columns: Optional[list] = None,
        factor: float = 1.5,
    ) -> "DataCleaner":
        """
        异常值处理

        Args:
            strategy: 处理策略
                - remove: 删除异常行
                - clip: 截断到边界值 (IQR 方法)
                - iqr: 标记异常值但不修改 (仅输出警告)
                - zscore: 3σ 截断
                - keep: 不处理
            columns: 指定列 (None=所有数值列)
            factor: IQR 倍数 (默认 1.5) 或 Z-score 阈值 (strategy=zscore 时默认 3)

        Returns:
            self
        """
        if strategy == "keep":
            self._add_log("异常值处理", "keep", "保留所有异常值", changed=False)
            return self

        valid_strategies = ["remove", "clip", "iqr", "zscore"]
        if strategy not in valid_strategies:
            raise ValueError(f"不支持的策略: {strategy}，可选: {valid_strategies}")

        numeric_cols = self.df.select_dtypes(include='number').columns
        target_cols = columns if columns else list(numeric_cols)

        outlier_indices = set()
        outlier_details = []

        if strategy == "zscore":
            # ===== Z-score 策略 =====
            if factor == 1.5:
                factor = 3.0  # zscore 默认用 3σ
            for col in target_cols:
                if col not in numeric_cols:
                    continue
                col_data = self.df[col].dropna()
                if len(col_data) == 0 or col_data.std() == 0:
                    continue
                z_scores = np.abs((col_data - col_data.mean()) / col_data.std())
                mask = z_scores > factor
                count = int(mask.sum())
                if count > 0:
                    outlier_indices.update(col_data[mask].index.tolist())
                    outlier_details.append(f"{col}: {count}个异常值 (|z|>{factor})")

            # 截断
            if strategy == "zscore" and outlier_indices:
                for col in target_cols:
                    if col not in numeric_cols:
                        continue
                    col_data = self.df[col].dropna()
                    if len(col_data) == 0 or col_data.std() == 0:
                        continue
                    mean = col_data.mean()
                    std = col_data.std()
                    lower = mean - factor * std
                    upper = mean + factor * std
                    self.df[col] = self.df[col].clip(lower=lower, upper=upper)
        else:
            # ===== IQR 策略 (clip/remove/iqr) =====
            for col in target_cols:
                if col not in numeric_cols:
                    continue

                q1 = self.df[col].quantile(0.25)
                q3 = self.df[col].quantile(0.75)
                iqr = q3 - q1
                lower = q1 - factor * iqr
                upper = q3 + factor * iqr

                mask = (self.df[col] < lower) | (self.df[col] > upper)
                count = mask.sum()

                if count > 0:
                    outlier_indices.update(self.df[mask].index.tolist())
                    outlier_details.append(f"{col}: {count}个异常值 [{lower:.1f}, {upper:.1f}]")

                    if strategy == "clip":
                        self.df[col] = self.df[col].clip(lower=lower, upper=upper)
                    # strategy == "iqr" 或 "remove": 不修改值

        if strategy == "remove" and outlier_indices:
            self.df = self.df.drop(index=list(outlier_indices)).reset_index(drop=True)

        # v3.0: 异常值裁剪比例警告
        if outlier_indices:
            n_rows = len(self.original)
            clip_rate = len(outlier_indices) / n_rows
            if clip_rate > 0.1:
                self.warnings.append(
                    f"[!] 异常值裁剪 {len(outlier_indices)}/{n_rows} ({clip_rate:.1%})，"
                    f"比例较高，真实极端值可能被误删"
                )

        action_label = {"clip": "IQR截断", "remove": "IQR删除", "iqr": "IQR标记(不修改)", "zscore": "Z-score截断"}
        self._add_log(
            "异常值处理",
            f"strategy={strategy}, factor={factor}",
            f"{action_label.get(strategy, strategy)}: 处理 {len(outlier_indices)} 个异常值: {'; '.join(outlier_details) if outlier_details else '无异常值'}"
        )
        return self

    # ==================== 结果获取 ====================

    def get_result(self) -> pd.DataFrame:
        """获取清洗后的 DataFrame"""
        return self.df.copy()

    def get_changes_summary(self) -> dict:
        """获取清洗变化摘要"""
        before = self.log_entries[0]["before"] if self.log_entries else self._make_snapshot(self.original)
        after = self._make_snapshot(self.df)

        return {
            "rows_before": self.original_rows,
            "rows_after": self.df.shape[0],
            "rows_removed": self.original_rows - self.df.shape[0],
            "cols_before": self.original_cols,
            "cols_after": self.df.shape[1],
            "nulls_before": before["total_nulls"],
            "nulls_after": after["total_nulls"],
            "nulls_removed": before["total_nulls"] - after["total_nulls"],
            "duplicates_before": before["duplicated"],
            "duplicates_after": after["duplicated"],
            "steps_executed": len([e for e in self.log_entries if e["changed"]]),
        }

    # ==================== 日志生成 ====================

    def get_log(self) -> str:
        """生成 Markdown 格式清洗日志"""
        summary = self.get_changes_summary()
        lines = []

        lines.append("# 数据清洗日志")
        lines.append(f"\n**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"**执行步骤**: {summary['steps_executed']}")

        # 摘要
        lines.append("\n---\n## 清洗摘要")
        lines.append("\n| 指标 | 清洗前 | 清洗后 | 变化 |")
        lines.append("|------|--------|--------|------|")
        lines.append(f"| 行数 | {summary['rows_before']} | {summary['rows_after']} | -{summary['rows_removed']} |")
        lines.append(f"| 列数 | {summary['cols_before']} | {summary['cols_after']} | {summary['cols_after'] - summary['cols_before']} |")
        lines.append(f"| 缺失值 | {summary['nulls_before']} | {summary['nulls_after']} | -{summary['nulls_removed']} |")
        lines.append(f"| 重复行 | {summary['duplicates_before']} | {summary['duplicates_after']} | -{summary['duplicates_before']} |")

        # 类型变化
        if self.log_entries:
            first = self.log_entries[0]["before"]
            last = self._make_snapshot(self.df)
            dtype_changes = []
            for col in first["dtypes"]:
                if col in last["dtypes"] and first["dtypes"][col] != last["dtypes"][col]:
                    dtype_changes.append(f"{col}: {first['dtypes'][col]} → {last['dtypes'][col]}")

            if dtype_changes:
                lines.append("\n**类型变化**: " + "; ".join(dtype_changes))

        # 详细步骤
        lines.append("\n---\n## 清洗步骤")
        if not self.log_entries:
            lines.append("\n未执行任何清洗操作。")
        else:
            for i, entry in enumerate(self.log_entries, 1):
                status = "[OK]" if entry["changed"] else "⏭️"
                lines.append(f"\n### {i}. {entry['step']} {status}")
                lines.append(f"- **操作**: {entry['action']}")
                lines.append(f"- **详情**: {entry['details']}")

        lines.append(f"\n---\n*清洗完成于 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*")

        return "\n".join(lines)

    def save_log(self, file_path: str) -> str:
        """生成并保存清洗日志"""
        log = self.get_log()
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(log)
        logger.info(f"清洗日志已保存: {file_path}")
        return log


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')

    sys.path.insert(0, os.path.dirname(__file__))
    from data_reader import read_data

    project_dir = os.path.dirname(os.path.dirname(__file__))
    data_path = os.path.join(project_dir, 'data', 'sample_data.csv')
    log_path = os.path.join(project_dir, 'outputs', 'reports', 'cleaning_log.md')

    logger.info(f"读取数据: {data_path}")
    df = read_data(data_path)

    logger.info("开始清洗...")
    cleaner = DataCleaner(df)
    cleaner.fill_missing(strategy='median')
    cleaner.remove_duplicates()
    cleaner.fix_dtypes(auto=True)
    cleaner.handle_outliers(strategy='clip')

    cleaned = cleaner.get_result()
    summary = cleaner.get_changes_summary()
    log = cleaner.save_log(log_path)

    logger.info(f"清洗完成: {summary['rows_before']}→{summary['rows_after']}行, "
                f"缺失值 {summary['nulls_before']}→{summary['nulls_after']}, "
                f"日志已保存")
