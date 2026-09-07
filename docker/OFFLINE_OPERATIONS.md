# 麒麟 V10 ARM64 离线发布与恢复

## 联网构建机

运行 `bash scripts/package_local_docker_bundle.sh`；默认目标 `linux/arm64`，需要 Docker Buildx/BuildKit。优先在 ARM64 机器构建，跨架构模拟更慢。Python/pandas/Arrow 使用 Linux 镜像自己的运行库，宿主麒麟不必安装 Python 分析包。麒麟内核及 Docker 兼容性仍需在目标机验收。

pyarrow 22.0.0 已固定；[官方 PyPI](https://pypi.org/project/pyarrow/22.0.0/)提供 CPython 3.12 manylinux 2.28 ARM64 wheel，构建禁止 Arrow 源码编译，真实验证 Decimal、前导零、空值及 zstd Parquet 读写。镜像包含组件，内网启动不会下载安装 Arrow。

修改应用代码后，固定依赖层和 pip/npm BuildKit 缓存可复用。不要每次 prune 缓存或使用 --no-cache。包目录应在新位置；已有镜像可 `--skip-build`，但会验证目标架构。压缩采用 gzip -1 减少 CPU 时间。依赖变更仍需要联网重新构建；当前依赖清单和 npm lock 随包交付，未宣称所有传递依赖已完全哈希锁定。

## 内网安装与通信

将整个发布目录搬入内网，确保宿主安装 Docker、Python 3、curl；执行 `bash load-and-run.sh`。程序先验证完整性及 Docker 架构，再导入镜像；不会 docker pull。对运行时自检失败的镜像不会自动联网补包。

配置文件应放在包目录外（包中增删文件会导致校验失败）：复制 runtime.env.example 至受限目录并 chmod 600，通过 `DEEPANALYZE_RUNTIME_ENV=/absolute/runtime.env bash load-and-run.sh` 启动。模型 URL、MaxCompute Service Endpoint 与 Tunnel Endpoint、数据库 DNS/端口都必须从容器可达。127.0.0.1 在容器内指本容器；宿主模型使用 host.docker.internal，其他 ECS 用内网 DNS/IP。代理环境存在时准确配置 NO_PROXY，避免把内网流量送外网代理。不要关闭 TLS 证书校验；内部 CA 可由管理员预装到镜像或受控挂载并配置客户端信任。

浏览器使用单一地址如 https://analysis.internal；参考 nginx-intranet.conf.example 在宿主 HTTPS 入口关闭缓冲、保留 Authorization 并延长 SSE 空闲时间。模型令牌留在服务端配置，不放 URL。分析仍需可用的内网模型服务，离线不表示容器 network=none。

默认服务端端口 18200/18100 仅绑定本机；页面端口18400供内网访问。不要把 Docker socket 挂入应用。文件、配置、数据库等通过分别持久化的卷保留，不把整个 /app/demo/chat 挂载成数据卷。

## 升级、诊断与回滚

Office预览要求镜像内同时具备LibreOffice Writer、Impress、Calc；新镜像构建会执行 `docker/office_preview_smoke.py` 实际验证Word/PPT/Excel转换。内网可用 `docker exec deepanalyze-local python /app/docker/office_preview_smoke.py` 诊断，缺组件时重新打包完整镜像，不在运行时联网补包。左侧Office预览通过同源认证接口在本地转换为PDF，Excel展示打印版式；原文件下载保持不变。首次转换会短请求轮询，50MB以上文件、加密/损坏文件或不支持的链接资源会明确提示下载查看。

升级脚本停止旧容器后备份 configs/workspace/projects/logs/state/yutu_backups，并检查 SQLite。备份失败会重启旧容器、中止升级。新镜像启动失败会保留旧容器与备份；不要直接启动共享已迁移数据的旧镜像。

诊断：`docker logs deepanalyze-local`，以及 `docker exec deepanalyze-local python /app/docker/parquet_smoke.py`。后端详细日志在 logs 卷 backend.log。分享日志前清理令牌和业务数据。应用健康只说明服务存活；还需用系统设置测试模型、保存的数据源、文档转换，再做一次取数→分析→图表→报告→浏览器下载预览验收。

恢复到新目录：`python3 offline_bundle.py restore /absolute/backup /absolute/new-data-root`；输出包含旧镜像ID和引用。停止新容器，使用输出的旧镜像及 `DEEPANALYZE_DATA_ROOT=/absolute/new-data-root` 运行对应旧版本发布包，另取容器名/确认端口释放。保留失败容器和原卷直至验收。不要直接覆盖运行中 SQLite。历史整个代码目录卷须人工导出业务数据到分别的数据卷，再升级，脚本不会冒险自动删除旧卷。

## 目标机发布验收

阻断公网但允许内网模型和数据库后首次启动；检查模型真实最小调用、MaxCompute取数和Tunnel回退、Parquet精度、自定义字体PDF/DOCX、鉴权下载/预览、长时间SSE、浏览器断开/重连以及备份恢复。当前仅完成脚本与本机组件测试，未经目标麒麟 ARM64 实机验收不得声称部署成功。

容器内部 API 端口固定为 8200，因为 Next 的 API/文件代理在镜像构建时确定。runtime.env 不得把 DEEPANALYZE_API_PORT 改为其他端口，否则入口脚本会明确中止。宿主机端口可通过 Docker `-p 宿主端口:8200` 变更，无需改容器内端口。
