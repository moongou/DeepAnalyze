# DeepAnalyze MCP 镜像（linux/arm64）。由 packaging/mcp/build_docker.py 渲染后构建，占位符 @BASE@、@VERSION@ 在构建时替换。
#
# 镜像里的内容与离线安装包逐字节相同：同一个安装包、同一个安装脚本，只是以 container 模式装入。
# 容器内位置固定：代码 /opt/deepanalyze-mcp，数据 /data，监听 8300；
# 宿主机的端口与数据目录由 docker run 的 -p 宿主端口:8300、-v 宿主机目录:/data 决定。

# ---- 第一阶段：解开安装包并按 container 模式安装（这一阶段不进入最终镜像）----
FROM @BASE@ AS builder
ADD payload.tar.gz /payload/
# 基础镜像不带 useradd：直接写入账户文件。UID/GID 固定为 10001，宿主机上数据目录的属主显示为这个数字。
RUN echo 'deepanalyze-mcp:x:10001:' >> /etc/group \
 && echo 'deepanalyze-mcp:x:10001:10001:DeepAnalyze MCP:/data:/sbin/nologin' >> /etc/passwd \
 && bash /payload/*/install.sh --yes --service-mode container --data-dir /data --no-start

# ---- 最终镜像：基础系统 + 安装结果 ----
FROM @BASE@
LABEL org.opencontainers.image.title="DeepAnalyze MCP" \
      org.opencontainers.image.description="数据分析智能体的 MCP 服务与管理页（Streamable HTTP）" \
      org.opencontainers.image.version="@VERSION@" \
      org.opencontainers.image.base.name="@BASE@"
RUN echo 'deepanalyze-mcp:x:10001:' >> /etc/group \
 && echo 'deepanalyze-mcp:x:10001:10001:DeepAnalyze MCP:/data:/sbin/nologin' >> /etc/passwd
COPY --from=builder /opt/deepanalyze-mcp /opt/deepanalyze-mcp
# /data 的初始内容（服务设置与标记文件）：使用具名卷时 Docker 会把它复制进新卷；使用宿主机目录时由入口补建。
# 顶层目录不保留属主，须显式指定；权限与安装器一致（700），否则具名卷首启后服务账户无法写入。
COPY --from=builder --chown=10001:10001 /data /data
RUN chmod 700 /data \
 && ln -sf /opt/deepanalyze-mcp/bin/deepanalyze-mcp /usr/local/bin/deepanalyze-mcp

# 容器内端口固定为 8300，可用 -e DEEPANALYZE_MCP_PORT=端口 覆盖；DEEPANALYZE_MCP_CONTAINER 让管理页按容器模式显示。
ENV DEEPANALYZE_MCP_CONTAINER=1 \
    DEEPANALYZE_MCP_DATA_DIR=/data \
    DEEPANALYZE_MCP_HOST=0.0.0.0 \
    DEEPANALYZE_MCP_PORT=8300 \
    TZ=Asia/Shanghai
EXPOSE 8300
HEALTHCHECK --interval=30s --timeout=6s --start-period=60s --retries=3 CMD ["deepanalyze-mcp", "healthcheck"]
# 以 root 启动：入口先把挂入的数据目录交给服务账户，再降权运行。不带参数即 serve（容器的 1 号进程）；
# 带参数则执行管理命令，例如 docker run --rm deepanalyze-mcp:<版本> doctor。
ENTRYPOINT ["deepanalyze-mcp"]
CMD ["serve"]
