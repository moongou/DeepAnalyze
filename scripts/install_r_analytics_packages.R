#!/usr/bin/env Rscript
# DeepAnalyze 数据分析 R 包一键安装（本机 / ECS / 容器通用，可复现）。
# 用法：Rscript scripts/install_r_analytics_packages.R
# 说明：仅安装 Depends/Imports/LinkingTo 硬依赖，避免拉入 Suggests 中
#       依赖系统库（GSL/GDAL/rsvg 等）的包，从而规避 macOS/Linux 编译失败。

options(repos = c(CRAN = "https://mirrors.tuna.tsinghua.edu.cn/CRAN/"))
options(Ncpus = max(1L, parallel::detectCores() - 1L))

pkgs <- c(
  # 数据整理与可视化（tidyverse 全家桶 + 高性能 data.table）
  "tidyverse", "data.table",
  # 时间序列
  "forecast", "tseries", "zoo",
  # 统计推断与建模
  "car", "lmtest", "multcomp", "lme4", "nlme",
  # 可视化扩展
  "patchwork", "ggrepel", "scales", "RColorBrewer",
  # 数据交换与日期
  "jsonlite", "lubridate", "readxl", "arrow", "broom"
)

missing <- setdiff(pkgs, rownames(installed.packages()))
if (length(missing) == 0L) {
  cat("所有 R 分析包均已安装。\n")
} else {
  cat("正在安装", length(missing), "个包：", paste(missing, collapse = ", "), "\n")
  install.packages(missing, dependencies = c("Depends", "Imports", "LinkingTo"))
}

# 校验
failed <- setdiff(pkgs, rownames(installed.packages()))
if (length(failed) == 0L) {
  cat("R 分析环境就绪，共", length(pkgs), "个核心包可用。\n")
} else {
  cat("以下包安装失败：", paste(failed, collapse = ", "), "\n")
}
