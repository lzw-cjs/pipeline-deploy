"""
数据分析流水线 - Streamlit Web应用
版本: 1.0.0
作者: Builder
"""

import streamlit as st
import pandas as pd
import os
import sys
import time
import tempfile
from datetime import datetime

# 添加src到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'web_modules'))

# 导入分析包装器
from analysis_wrapper import WebAnalysisWrapper

# 页面配置
st.set_page_config(
    page_title="数据分析流水线 Web版",
    layout="wide",
    initial_sidebar_state="expanded"
)

# 自定义CSS样式
st.markdown("""
<style>
    /* 优化卡片样式 */
    .metric-container {
        background-color: #f0f2f6;
        padding: 1.5rem;
        border-radius: 0.5rem;
        margin: 0.5rem 0;
    }

    /* 优化表格样式 */
    .dataframe {
        border-radius: 0.5rem;
        overflow: hidden;
    }

    /* 优化按钮样式 */
    .stButton > button {
        width: 100%;
        margin: 0.25rem 0;
        border-radius: 0.5rem;
        font-weight: 500;
    }

    /* 优化expander样式 */
    .streamlit-expanderHeader {
        font-weight: 500;
        border-radius: 0.5rem;
    }

    /* 优化文件上传区域 */
    .uploadedFile {
        margin: 1rem 0;
    }

    /* 优化进度条 */
    .stProgress > div > div > div > div {
        background-color: #00b4d8;
    }
</style>
""", unsafe_allow_html=True)

# 侧边栏
with st.sidebar:
    st.header("⚙️ 配置")
    st.markdown("---")

    # 清洗配置
    st.subheader("数据清洗")
    fill_strategy = st.selectbox(
        "缺失值填充",
        ["median", "mean", "mode", "ffill", "bfill", "drop"],
        index=0,
        help="选择缺失值填充策略"
    )
    outlier_strategy = st.selectbox(
        "异常值处理",
        ["clip", "remove", "keep"],
        index=0,
        help="选择异常值处理策略"
    )

    st.markdown("---")

    # 分析配置
    st.subheader("深度分析")
    deep_analysis = st.checkbox("启用深度分析", value=True)

    if deep_analysis:
        method_selection = st.radio(
            "方法选择",
            ["自动选择", "手动选择"],
            horizontal=True
        )

        if method_selection == "手动选择":
            available_methods = [
                ("正态性检验", "normality"),
                ("t检验", "ttest"),
                ("ANOVA", "anova"),
                ("卡方检验", "chi_square"),
                ("线性回归", "linear_regression"),
                ("逻辑回归", "logistic_regression"),
                ("K-Means聚类", "kmeans"),
                ("DBSCAN聚类", "dbscan"),
                ("时序分解", "time_series"),
                ("移动平均", "moving_average")
            ]
            selected_methods = st.multiselect(
                "选择分析方法",
                available_methods,
                format_func=lambda x: x[0],
                default=available_methods[:5]
            )
            selected_methods = [m[1] for m in selected_methods] if selected_methods else "all"
        else:
            selected_methods = "all"

        enable_audit = st.checkbox("启用数据审查", value=True, help="使用智能数据审查推荐分析方法")
    else:
        selected_methods = "all"
        enable_audit = False

    st.markdown("---")

    # 报告配置
    st.subheader("报告输出")
    theme = st.selectbox(
        "报告主题",
        ["default", "dark", "minimal"],
        index=0
    )
    output_format = st.multiselect(
        "输出格式",
        ["HTML", "Markdown"],
        default=["HTML"]
    )
    output_format = ','.join([f.lower() for f in output_format])

    st.markdown("---")
    st.markdown("### 🎨 阶段6：UI优化")
    st.markdown("所有核心功能已完成 ✅")

# 主区域
tab1, tab2, tab3 = st.tabs(["📊 单文件分析", "📁 批量分析", "📋 历史记录"])

with tab1:
    st.header("单文件分析")
    st.markdown("上传CSV或Excel文件进行数据分析")

    # 文件上传
    uploaded_file = st.file_uploader(
        "上传数据文件",
        type=["csv", "xlsx", "xls"],
        help="支持 CSV 和 Excel 格式"
    )

    if uploaded_file:
        # 数据预览
        st.subheader("📋 数据预览")

        try:
            if uploaded_file.name.endswith('.csv'):
                df = pd.read_csv(uploaded_file)
            else:
                df = pd.read_excel(uploaded_file)

            # 统计信息
            col1, col2, col3 = st.columns(3)
            col1.metric("行数", f"{len(df):,}")
            col2.metric("列数", len(df.columns))
            col3.metric("文件大小", f"{len(uploaded_file.getvalue())/1024/1024:.2f} MB")

            # 数据表格
            st.dataframe(df.head(100), use_container_width=True)

            # 开始分析按钮
            st.markdown("---")
            if st.button("🚀 开始分析", type="primary", use_container_width=True):
                # 创建进度条
                progress_bar = st.progress(0, text="准备分析...")

                try:
                    # 创建分析包装器
                    wrapper = WebAnalysisWrapper()

                    # 更新进度
                    progress_bar.progress(10, text="正在分析...")
                    with st.spinner("正在运行分析流程，请稍候..."):
                        start_time = time.time()

                        # 运行分析
                        results, stdout, stderr = wrapper.run_analysis(
                            uploaded_file=uploaded_file,
                            fill_strategy=fill_strategy,
                            outlier_strategy=outlier_strategy,
                            enable_deep=deep_analysis,
                            enable_audit=enable_audit,
                            methods=selected_methods,
                            format=output_format,
                            theme=theme
                        )

                        elapsed = time.time() - start_time

                    progress_bar.progress(100, text="分析完成！")

                    # 显示结果
                    st.markdown("---")
                    st.markdown("## 📊 分析结果")

                    if results.get('success'):
                        # 成功信息卡片
                        st.markdown("### ✅ 分析成功")
                        col1, col2, col3 = st.columns(3)
                        with col1:
                            st.success("状态: 成功")
                        with col2:
                            st.info(f"耗时: {elapsed:.1f} 秒")
                        with col3:
                            st.info(f"开始: {results.get('start_time', '')}")

                        # 分析步骤概览
                        st.markdown("---")
                        st.subheader("🔍 分析步骤")

                        steps = results.get('steps', {})
                        for step_name, step_info in steps.items():
                            status_emoji = {
                                'ok': '✅',
                                'failed': '❌',
                                'skipped': '⏭️'
                            }.get(step_info.get('status', ''), '❓')

                            step_display_name = {
                                'read': '数据读取',
                                'quality': '质量检测',
                                'cleaning': '数据清洗',
                                'basic_analysis': '基础分析',
                                'audit': '数据审查',
                                'deep_analysis': '深度分析',
                                'unified_report': '统一报告',
                                'storage': '数据存储'
                            }.get(step_name, step_name)

                            with st.expander(f"{status_emoji} {step_display_name}"):
                                if step_info.get('status') == 'ok':
                                    st.write(step_info)
                                else:
                                    st.error(step_info.get('error', '未知错误'))

                        # 生成的文件
                        st.markdown("---")
                        st.subheader("📁 生成的文件")

                        files = results.get('files', {})
                        if files:
                            col1, col2 = st.columns(2)

                            with col1:
                                for file_type, file_path in files.items():
                                    if file_path and os.path.exists(file_path):
                                        file_size = os.path.getsize(file_path) / 1024
                                        file_name = os.path.basename(file_path)
                                        st.success(f"📄 {file_name} ({file_size:.1f} KB)")

                                        # 提供下载
                                        with open(file_path, 'rb') as f:
                                            file_content = f.read()

                                        file_type_display = {
                                            'quality_report': '质量报告',
                                            'cleaning_log': '清洗日志',
                                            'basic_report': '基础报告',
                                            'audit_report': '审查报告',
                                            'analysis_report_md': '分析报告(MD)',
                                            'analysis_report_html': '分析报告(HTML)',
                                            'analysis_report_pdf': '分析报告(PDF)',
                                            'cleaned_data_csv': '清洗后数据(CSV)',
                                            'cleaned_data_excel': '清洗后数据(Excel)'
                                        }.get(file_type, file_type)

                                        st.download_button(
                                            label=f"下载 {file_type_display}",
                                            data=file_content,
                                            file_name=file_name,
                                            mime='application/octet-stream',
                                            use_container_width=True
                                        )

                        # 显示HTML报告（如果有）
                        html_report = wrapper.get_report_file('html')
                        if html_report and os.path.exists(html_report):
                            st.markdown("---")
                            st.subheader("📄 分析报告预览")
                            with st.container():
                                with open(html_report, 'r', encoding='utf-8') as f:
                                    st.components.v1.html(f.read(), height=600, scrolling=True)

                        # 显示MD报告（如果有）
                        md_report = wrapper.get_report_file('md')
                        if md_report and os.path.exists(md_report):
                            st.markdown("---")
                            st.subheader("📄 Markdown报告")
                            with st.expander("查看Markdown报告"):
                                md_content = wrapper.get_report_content(md_report)
                                if md_content:
                                    st.markdown(md_content)

                        # 保存历史记录
                        from history_manager import HistoryManager
                        if 'history_manager' not in st.session_state:
                            st.session_state.history_manager = HistoryManager()

                        history_mgr = st.session_state.history_manager
                        history_mgr.add_record(
                            file_name=uploaded_file.name,
                            file_size=len(uploaded_file.getvalue()),
                            success=True,
                            elapsed=elapsed,
                            results=results,
                            output_dir=results.get('output_dir'),
                            config={
                                'fill_strategy': fill_strategy,
                                'outlier_strategy': outlier_strategy,
                                'deep_analysis': deep_analysis,
                                'methods': selected_methods,
                                'theme': theme
                            }
                        )

                        # 清理包装器
                        wrapper.cleanup()

                    else:
                        # 失败信息
                        st.error("❌ 分析失败")
                        st.error(results.get('error', '未知错误'))

                        if stderr:
                            st.markdown("---")
                            st.subheader("错误日志")
                            st.code(stderr, language='text')

                except Exception as e:
                    progress_bar.empty()
                    st.error(f"❌ 执行过程中发生错误: {e}")
                    st.exception(e)

        except Exception as e:
            st.error(f"❌ 文件读取失败: {e}")
            st.exception(e)

with tab2:
    st.header("批量分析")
    st.markdown("选择多个文件进行批量数据分析")

    # 多文件上传
    uploaded_files = st.file_uploader(
        "选择多个文件",
        type=["csv", "xlsx", "xls"],
        accept_multiple_files=True,
        help="支持 CSV 和 Excel 格式"
    )

    if uploaded_files:
        st.write(f"已选择 {len(uploaded_files)} 个文件")

        # 文件列表
        col1, col2, col3 = st.columns([3, 2, 1])
        for i, file in enumerate(uploaded_files):
            with col1:
                st.write(f"**{i+1}. {file.name}**")
            with col2:
                st.write(f"{len(file.getvalue())/1024:.1f} KB")

        # 批量分析按钮
        st.markdown("---")
        if st.button("🚀 批量分析", type="primary", use_container_width=True):
            # 进度占位符
            progress_placeholder = st.empty()
            progress_bar = st.progress(0, text="准备批量分析...")
            status_text = st.empty()

            try:
                # 创建进度回调
                def progress_callback(current, total, message):
                    progress = current / total
                    progress_bar.progress(progress, text=message)
                    status_text.info(f"{message}")

                # 创建批量处理器
                from batch_processor import BatchProcessor
                processor = BatchProcessor(progress_callback=progress_callback)

                # 运行批量分析
                with st.spinner("正在批量分析，请稍候..."):
                    results = processor.run_batch(
                        uploaded_files=uploaded_files,
                        fill_strategy=fill_strategy,
                        outlier_strategy=outlier_strategy,
                        enable_deep=deep_analysis,
                        enable_audit=enable_audit,
                        methods=selected_methods,
                        format=output_format,
                        theme=theme
                    )

                progress_bar.progress(100, text="批量分析完成！")
                status_text.empty()

                # 显示汇总结果
                st.markdown("---")
                st.markdown("## 📊 批量分析汇总")

                summary = processor.get_summary()

                # 概览卡片
                st.markdown("### 📈 概览统计")
                col1, col2, col3, col4 = st.columns(4)
                with col1:
                    st.metric("总文件数", summary['total'])
                with col2:
                    st.metric("成功", summary['success'], delta_color="normal")
                with col3:
                    st.metric("失败", summary['failed'], delta_color="inverse")
                with col4:
                    st.metric("成功率", f"{summary['success_rate']*100:.1f}%")

                # 详细统计
                col1, col2 = st.columns(2)
                with col1:
                    st.metric("总耗时", f"{summary['total_elapsed']:.1f} 秒")
                with col2:
                    st.metric("平均耗时", f"{summary['avg_elapsed']:.1f} 秒")

                if summary['avg_health_score'] is not None:
                    st.metric("平均健康度", f"{summary['avg_health_score']:.1f}/100")

                # 文件详情表格
                st.markdown("---")
                st.subheader("📋 文件详情")

                df = processor.generate_summary_dataframe()
                st.dataframe(df, use_container_width=True)

                # 步骤统计
                if summary['step_stats']:
                    st.markdown("---")
                    st.subheader("🔍 各步骤统计")

                    step_df = pd.DataFrame.from_dict(summary['step_stats'], orient='index')
                    step_df['总计'] = step_df['ok'] + step_df['failed'] + step_df['skipped']
                    st.dataframe(step_df, use_container_width=True)

                # 导出汇总报告
                st.markdown("---")
                st.subheader("📁 导出汇总报告")

                # 生成临时汇总文件
                import tempfile
                with tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.md', encoding='utf-8') as f:
                    temp_summary_path = f.name

                processor.export_summary(temp_summary_path)

                # 提供下载
                with open(temp_summary_path, 'rb') as f:
                    summary_content = f.read()

                st.download_button(
                    label="📥 下载批量分析汇总报告",
                    data=summary_content,
                    file_name=f"batch_summary_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md",
                    mime='text/markdown',
                    use_container_width=True
                )

                # 保存批量历史记录
                from history_manager import HistoryManager
                if 'history_manager' not in st.session_state:
                    st.session_state.history_manager = HistoryManager()

                history_mgr = st.session_state.history_manager
                history_mgr.add_batch_records(
                    batch_results=summary['results'],
                    config={
                        'fill_strategy': fill_strategy,
                        'outlier_strategy': outlier_strategy,
                        'deep_analysis': deep_analysis,
                        'methods': selected_methods,
                        'theme': theme
                    }
                )

                # 清理临时文件
                os.unlink(temp_summary_path)

            except Exception as e:
                progress_bar.empty()
                status_text.empty()
                st.error(f"❌ 批量分析失败: {e}")
                st.exception(e)

with tab3:
    st.header("历史记录")
    st.markdown("查看和管理历史分析记录")

    # 初始化历史管理器
    if 'history_manager' not in st.session_state:
        from history_manager import HistoryManager
        st.session_state.history_manager = HistoryManager()

    manager = st.session_state.history_manager

    # 统计信息
    stats = manager.get_statistics()

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("总记录数", stats['total_records'])
    col2.metric("单文件分析", stats['single_file_count'])
    col3.metric("批量分析", stats['batch_count'])
    col4.metric("成功率", f"{stats['success_rate']*100:.1f}%")

    # 操作按钮
    col1, col2, col3 = st.columns([5, 2, 1])
    with col2:
        if st.button("🔄 刷新", use_container_width=True):
            st.rerun()
    with col3:
        if st.button("🗑️ 清空", use_container_width=True):
            if st.session_state.get('confirm_clear'):
                manager.clear_all()
                st.session_state.confirm_clear = False
                st.success("历史记录已清空")
                st.rerun()
            else:
                st.session_state.confirm_clear = True

    if st.session_state.get('confirm_clear'):
        st.warning("⚠️ 确认清空所有历史记录？再次点击「清空」按钮确认。")

    # 历史记录列表
    st.markdown("---")
    st.subheader("📋 历史记录")

    records = manager.get_records(limit=100)

    if not records:
        st.info("暂无历史记录，请先进行分析")
    else:
        # 显示记录表格
        df = manager.export_to_dataframe()
        st.dataframe(df, use_container_width=True)

        # 查看详情
        st.markdown("---")
        st.subheader("🔍 查看详情")

        # 选择记录
        record_ids = [r['id'] for r in records]
        record_options = {r['id']: f"{r['id']} - {r.get('file_name', r.get('type', '-'))}" for r in records}
        selected_id = st.selectbox("选择记录", record_ids)

        if selected_id:
            record = manager.get_record(selected_id)

            if record:
                # 显示基本信息
                st.info(f"**记录ID**: {record.get('id')}")
                st.info(f"**时间**: {record.get('timestamp', '')}")

                # 单文件分析
                if record.get('type') != 'batch':
                    col1, col2, col3 = st.columns(3)
                    col1.metric("状态", '✅ 成功' if record.get('success') else '❌ 失败')
                    col2.metric("耗时", f"{record.get('elapsed', 0):.1f} 秒")
                    if record.get('health_score') is not None:
                        col3.metric("健康度", f"{record.get('health_score')}/{record.get('health_grade')}")

                    # 下载报告
                    st.markdown("---")
                    st.subheader("📁 下载报告")

                    output_files = record.get('output_files', {})
                    if output_files:
                        col1, col2 = st.columns(2)

                        for file_type, file_path in output_files.items():
                            if file_path and os.path.exists(file_path):
                                with col1 if list(output_files.keys()).index(file_type) % 2 == 0 else col2:
                                    file_size = os.path.getsize(file_path) / 1024
                                    file_name = os.path.basename(file_path)

                                    # 读取文件
                                    with open(file_path, 'rb') as f:
                                        file_content = f.read()

                                    file_type_display = {
                                        'quality_report': '质量报告',
                                        'cleaning_log': '清洗日志',
                                        'basic_report': '基础报告',
                                        'audit_report': '审查报告',
                                        'analysis_report_md': '分析报告(MD)',
                                        'analysis_report_html': '分析报告(HTML)',
                                        'analysis_report_pdf': '分析报告(PDF)'
                                    }.get(file_type, file_type)

                                    st.download_button(
                                        label=f"📥 {file_type_display} ({file_size:.1f} KB)",
                                        data=file_content,
                                        file_name=file_name,
                                        mime='application/octet-stream',
                                        use_container_width=True
                                    )

                    # 删除记录
                    st.markdown("---")
                    st.subheader("⚠️ 删除记录")

                    if st.button("🗑️ 删除此记录", use_container_width=True):
                        if manager.delete_record(selected_id):
                            st.success("记录已删除")
                            st.rerun()
                        else:
                            st.error("删除失败")

                # 批量分析
                else:
                    st.metric("文件总数", record.get('total_files'))
                    st.metric("成功", record.get('success_count'))
                    st.metric("失败", record.get('failed_count'))
                    st.metric("成功率", f"{record.get('success_rate')*100:.1f}%")

                    # 显示文件列表
                    results = record.get('results', [])
                    if results:
                        st.markdown("---")
                        st.subheader("📋 文件列表")

                        for r in results[:10]:  # 最多显示10个
                            file_name = r.get('file_name', '-')
                            status = '✅ 成功' if r.get('success') else '❌ 失败'
                            elapsed = f"{r.get('elapsed', 0):.1f}s"
                            st.write(f"{file_name} | {status} | {elapsed}")
