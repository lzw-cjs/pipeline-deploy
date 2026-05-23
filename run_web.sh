#!/bin/bash

echo "=========================================="
echo "  数据分析流水线 Web版"
echo "=========================================="
echo ""
echo "启动 Streamlit 服务器..."
echo ""

streamlit run web_app.py --server.port 8501
