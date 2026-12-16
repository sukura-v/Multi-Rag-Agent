# -*- coding: utf-8 -*-
"""数据集下载：把 MultiHop-RAG（HuggingFace: yixuantt/MultiHopRAG）下载到 data/。

用法：
    python download_data.py
"""

import sys
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
REPO_ID = "yixuantt/MultiHopRAG"
FILES = ["corpus.json", "query.json"]


def main():
    try:
        from huggingface_hub import list_repo_files, hf_hub_download
    except ImportError:
        print("请先安装依赖：pip install huggingface_hub")
        sys.exit(1)

    DATA_DIR.mkdir(exist_ok=True)

    # 确认仓库内实际文件名（防止数据集更新后改名）
    try:
        files = list_repo_files(REPO_ID, repo_type="dataset")
        print(f"数据集仓库文件：{files}")
    except Exception as e:
        print(f"列出仓库文件失败（可忽略，将按默认文件名下载）：{e}")
        files = FILES

    for name in FILES:
        if name not in files:
            print(f"警告：仓库中未找到 {name}，仓库实际文件：{files}")
            continue
        target = DATA_DIR / name
        if target.exists():
            print(f"已存在，跳过：{target}")
            continue
        print(f"下载 {name} ...")
        hf_hub_download(REPO_ID, filename=name, repo_type="dataset",
                        local_dir=DATA_DIR)
        print(f"完成：{target}")

    print("数据下载完成。下一步：python process_data.py")


if __name__ == "__main__":
    main()
