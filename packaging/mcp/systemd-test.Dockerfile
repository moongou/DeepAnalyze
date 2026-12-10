# 构建机上的验证工具：带 systemd 的 arm64 容器，用来演练安装包的 systemd 托管模式。
# 不能替代麒麟实机验收（这里的 glibc 与 systemd 版本都比麒麟 V10 新）。
#
#   docker build -f packaging/mcp/systemd-test.Dockerfile -t deepanalyze-mcp-systemd-test packaging/mcp
#   bash packaging/mcp/test_package_systemd.sh exports/mcp/dist/<安装包>.run
#
# APT_MIRROR 可换成其他 Ubuntu 镜像；arm64 使用其中的 ubuntu-ports 目录。
FROM ubuntu:24.04
# 基础镜像里没有 CA 证书，安装之前只能走 HTTP 镜像；arm64 使用其中的 ubuntu-ports 目录。
ARG APT_MIRROR=http://mirrors.aliyun.com/ubuntu
RUN sed -i \
      -e "s|http://archive.ubuntu.com/ubuntu|${APT_MIRROR}|g" \
      -e "s|http://security.ubuntu.com/ubuntu|${APT_MIRROR}|g" \
      -e "s|http://ports.ubuntu.com/ubuntu-ports|${APT_MIRROR}-ports|g" \
      /etc/apt/sources.list.d/ubuntu.sources \
    && apt-get update -qq \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends systemd systemd-sysv dbus \
    && rm -rf /var/lib/apt/lists/*
# 容器停止时向 PID 1 发送这个信号，让 systemd 正常关机。
STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]
