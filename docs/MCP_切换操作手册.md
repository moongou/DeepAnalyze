# DeepAnalyze MCP 安装与切换指引

适用版本：`DeepAnalyze MCP 2.1.0+mcp.8`（2026-12-11，应用版本 2.1.0）。目标机器：麒麟 V10 / 鲲鹏 920 / arm64，不能连互联网。

这份指引面向把 MCP 版装到内网机器上的人：从拿到安装包到验收通过，每一步写明做什么、看到什么算对、不对时怎么办。
装好之后表目录、数据表检索、表业务描述怎么用，见附 D。

## 先看这里：你属于哪种情况

| 你的情况 | 按顺序做这几步 |
|---|---|
| 机器上运行着旧版 DeepAnalyze 容器（不是 MCP 版），要换成 MCP 版，**旧配置继续用** | 第 0 步 → 第 1 步 → 第 2 步 → 第 3 步 → 第 4 步 → 第 5 步 → 第 6 步 → 第 8 步 |
| 全新安装，机器上没有旧版 | 第 0 步 → 第 2 步 → 第 3 步 → 第 5 步 → 第 6 步 |
| 原生安装装不上或验收不过 | 第 7 步（Docker 方式） |
| 已经装好了，想用表目录、数据表检索、表业务描述 | 附 D（要用表业务描述的，先看 5.1 节的“解析模型”） |

**只需要安装一种方式。** 两个安装包都带进内网（免得再跑一趟），但只执行其中一个的安装步骤：
先试原生安装（第 2 步），验收通过就不使用 Docker；通不过再走 Docker（第 7 步）。

旧配置沿用是“把旧版的配置文件复制到新版本的数据目录”，不需要在页面上重填。这一节的每条命令都在
带 systemd 的 arm64 Linux 容器里逐条演练过，包括用真实的模型与数据库配置按文件带入后完成一次分析（第 4 步）。

### 路线图

```
第 0 步  准备：两个安装包、校验、机器自查
   ↓
第 1 步  旧容器下架：只停止、先备份，不删除        （没有旧容器就跳过）
   ↓
第 2 步  方案一：原生安装                          （走 Docker 的改为第 7 步）
   ↓
第 3 步  设置管理员口令
   ↓
第 4 步  把旧版本的配置数据带过来                  （没有可带的配置就跳过）
   ↓
第 5 步  核对并补齐配置：模型、数据源、访问令牌
   ↓
第 6 步  试运行与验收
   ↓
第 8 步  验收通过之后：清理旧容器；日后怎么回退、升级
```

### 约定

- 命令里的 `<…>` 是占位符，换成实际值再执行。
- “有 root”指当前用户就是 root，或者能用 `sudo`（下面的命令已经带上了 `sudo`）；
  “没有 root”指两者都没有，命令不带 `sudo`，程序装在用户目录下。
- 换了终端窗口之后，用到 `BACKUP`、`OLD` 这类变量的命令要先重新执行一遍给它们赋值的那一行。
- 这份指引本身也要带进去：打印出来，或者拷到管理网的电脑上。

和旧版本相比，使用方式变了：旧容器带的网页界面（文件上传、Office 预览、普通聊天、战法库等）不再提供，
新版本的页面只用来配置和测试；分析由你们的 MCP 客户端发起，或在管理页的“MCP 测试台”里发起。

---

## 第 0 步 准备

### 0.1 两个安装包

| 文件 | 是什么 | 什么时候用 | 大小 | sha256 前 16 位 |
|---|---|---|---|---|
| `deepanalyze-mcp-2.1.0+mcp.8-linux-aarch64.run` | **原生安装包**。自带解释器和全部依赖，只用到系统的 `bash`、`tar`、`gzip` | 方案一（第 2 步） | 714 MB | `3fb65035c3f8840b` |
| `deepanalyze-mcp-2.1.0+mcp.8-docker-linux-aarch64.tar.gz` | **Docker 镜像包**。用 `docker load` 导入 | 方案二（第 7 步） | 856 MB | `d314bfac432af7c8` |
| 上面两个文件各自的 `.sha256` 文件 | 校验值 | 拷贝之后校验用 | — | — |

两个包里的程序完全相同，只是安装方式不同。同目录下如果还有 `…linux-aarch64.tar.gz`，它与 `.run` 的内容相同，
是给不能执行 `.run` 的场合准备的备用形式，一般用不到。

### 0.2 机器条件自查

在云内机器上执行，把结果记下来：

```bash
cat /etc/os-release | head -n 4           # 系统版本，应为麒麟 V10
uname -m                                 # 应为 aarch64
getconf GNU_LIBC_VERSION                 # 应为 glibc 2.28 或更高
df -h /opt /var/lib /home                   # 看安装位置所在文件系统的剩余空间；打算把数据或备份放在别的磁盘上时，把那个磁盘的挂载点也加上
free -h                                  # 内存
ss -lnt | grep -E ':(8300|18400|18200|18100)\s'   # 看这些端口谁在用；没有输出表示都空着
id -u                                    # 0 表示当前是 root
systemctl --version | head -n 1          # 没有这一命令说明系统不用 systemd
docker version --format '服务端 {{.Server.Version}}'   # 方案二用；20.10.6 可以直接用
```

| 你的情况 | 结果 |
|---|---|
| 有 root（或 sudo），系统用 systemd | 装到 `/opt/deepanalyze-mcp`，数据在 `/var/lib/deepanalyze-mcp`，开机自启 |
| 没有 root | 装到 `~/deepanalyze-mcp`，数据在 `~/deepanalyze-mcp/data`；**不开机自启**，机器重启后要手动执行 `~/deepanalyze-mcp/bin/deepanalyze-mcp start` |
| 8300 端口已被占用 | 安装时加 `--port <其他端口>`，后文的 8300 都换成它 |
| `/opt` 或 `/var/lib` 空间不够 | 安装时加 `--prefix <空间够的目录>/deepanalyze-mcp --data-dir <空间够的目录>/deepanalyze-mcp-data` |

磁盘：安装位置所在文件系统要有 3 GB 以上可用（安装包约 0.7 GB，安装后约 2.3 GB）；连同数据、旧数据备份，
整盘建议留 10 GB 以上。Docker 方式：镜像导入后约 2.4 GB，另加数据目录。

时间：在机器上操作约 1 小时（不含拷贝文件和等分析跑完）。

---

## 第 1 步 旧容器下架并备份

没有旧容器就跳过这一步。这一步的原则：**在新版本验收通过之前，旧容器只停不删**——容器、数据卷、镜像、
旧发布包目录都留着，随时能切回去。

### 1.1 找到旧容器，记下它是怎么启动的

```bash
docker ps -a --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}'

docker inspect deepanalyze-local --format '镜像：{{.Config.Image}}
自动重启：{{.HostConfig.RestartPolicy.Name}}
数据位置：
{{range .Mounts}}  {{.Type}}  {{.Name}}  {{.Source}}  ->  {{.Destination}}
{{end}}'

docker inspect deepanalyze-local --format '{{range .Config.Env}}{{println .}}{{end}}' | cut -d= -f1
```

- 预期：容器名是 `deepanalyze-local`（如果你当年指定过别的名字，后文都换成那个名字），端口是
  `18400->4000`（旧网页）、`127.0.0.1:18200->8200`、`127.0.0.1:18100->8100`。
- “数据位置”里每一行是一个数据卷或宿主机目录，旧版本的数据都在这里。账户配置在挂载到
  `/app/demo/chat/configs` 的那一项里（数据卷名通常是 `deepanalyze-configs`）。
- 最后一条命令只列出环境变量的**名字**，不含值。
- 把这三段的输出抄下来或存成文件。
- 之前重复运行过 `load-and-run.sh` 的话，还会有 `deepanalyze-local-previous-<时间戳>` 这样的旧容器（已停止）。
  后面“不要删除”的提醒对它们同样适用。

### 1.2 停止，并取消自动重启

```bash
docker stop deepanalyze-local
docker update --restart=no deepanalyze-local
```

正在运行的分析会被中断；旧页面 `http://<主机IP>:18400` 从这一步起打不开。

### 1.3 备份旧数据

备份放在旧发布包目录**之外**，放在空间够的磁盘上：

```bash
BACKUP=/data/deepanalyze-backup-$(date +%Y%m%d-%H%M%S)     # 换成你的备份位置
cd <旧发布包目录>            # 当年执行 bash load-and-run.sh 的那个目录，里面有 offline_bundle.py
python3 offline_bundle.py backup deepanalyze-local "$BACKUP"
ls "$BACKUP"
```

- 预期：列出 `configs`、`workspace`、`projects`、`logs`、`state`、`yutu_backups` 和 `snapshot.json`。
- 这个工具要求容器处于停止状态，会顺便检查数据库文件是否完好。
- 提示 `Missing critical data directory`（缺 `configs`、`workspace`、`projects` 或 `state`）时不要继续，把输出发我。
  只是因为缺 `logs`、`yutu_backups` 这两个可选目录而报错时，改用下面的手动复制。

找不到旧发布包目录时，手动复制：

```bash
mkdir -p "$BACKUP" && chmod 700 "$BACKUP"
for part in configs workspace projects logs state yutu_backups; do
  docker cp "deepanalyze-local:/app/demo/chat/$part/." "$BACKUP/$part" || echo "没有 $part，已跳过"
done
docker inspect deepanalyze-local --format '{{.Image}} {{.Config.Image}}' > "$BACKUP/旧镜像.txt"
```

如果当年用 `DEEPANALYZE_RUNTIME_ENV=…` 指定过配置文件，也复制一份：

```bash
cp <runtime.env 的路径> "$BACKUP/runtime.env" && chmod 600 "$BACKUP/runtime.env"
```

最后收紧权限并确认账户目录名（第 4 步要用）：

```bash
chmod -R go-rwx "$BACKUP"
du -sh "$BACKUP"
ls "$BACKUP/configs"                     # 账户目录名；有多个时，记下你平时登录使用的那个
```

备份里有模型密钥和 AccessKey，保持仅本人可读，不要外发。备份完成后不要再启动旧容器；如果又启动过，重新备份一次。

### 1.4 核对：旧版本已不再运行

```bash
docker ps --format '{{.Names}}  {{.Status}}'                 # 不应再出现 deepanalyze-local
ss -lnt | grep -E ':(18400|18200|18100)\s' || echo "旧端口已释放"
```

### 1.5 现在不要做的事

不要执行 `docker rm`、`docker volume rm`、`docker rmi`，不要删除旧发布包目录和备份目录。
等新版本验收通过、稳定运行几天之后再清理（第 8.1 节）。

想切回旧版本时：

```bash
docker start deepanalyze-local && docker update --restart=unless-stopped deepanalyze-local
```

---

## 第 2 步 方案一：原生安装

### 2.1 拷贝并校验安装包

```bash
cd <安装包所在目录>
sha256sum deepanalyze-mcp-2.1.0+mcp.8-linux-aarch64.run
cat deepanalyze-mcp-2.1.0+mcp.8-linux-aarch64.run.sha256     # 第一行应与上一条命令的输出一致
bash deepanalyze-mcp-2.1.0+mcp.8-linux-aarch64.run --check   # 应输出：安装包完整（sha256 校验通过）
```

### 2.2 安装

有 root：

```bash
sudo bash deepanalyze-mcp-2.1.0+mcp.8-linux-aarch64.run --port 8300 --data-dir /var/lib/deepanalyze-mcp
```

没有 root：

```bash
bash deepanalyze-mcp-2.1.0+mcp.8-linux-aarch64.run --port 8300
```

过程：环境检查 → 校验安装包 → 解释器自检 → 显示“安装计划”并问“是否继续？[Y/n]” → 直接回车 →
装入、预编译（1–3 分钟）→ 启动并等待健康检查 → 输出“安装完成”。全程约半分钟到 3 分钟。

“安装完成”下面有几行要记下来：**管理页地址**、**MCP 端点**、**一次性设置令牌**（第 3 步要用）。

安装后各东西的位置：

| 东西 | 有 root | 没有 root |
|---|---|---|
| 安装目录 | `/opt/deepanalyze-mcp` | `~/deepanalyze-mcp` |
| 当前版本的程序 | 上面目录下的 `current/` | 同左 |
| 数据目录（配置、令牌、运行记录都在这里） | `/var/lib/deepanalyze-mcp` | `~/deepanalyze-mcp/data` |
| 管理命令 | `deepanalyze-mcp` | `~/deepanalyze-mcp/bin/deepanalyze-mcp` |
| 服务账户 | 系统用户 `deepanalyze-mcp` | 你自己 |
| 托管方式 | systemd 服务 `deepanalyze-mcp`，开机自启 | 后台监督进程，不开机自启 |
| 服务日志 | `/var/lib/deepanalyze-mcp/logs/mcp-service.log` | `~/deepanalyze-mcp/data/logs/mcp-service.log` |

下文的 `deepanalyze-mcp` 命令，没有 root 时都写成全路径 `~/deepanalyze-mcp/bin/deepanalyze-mcp`；
安装时换过目录或端口的，把后文的路径和 8300 换成自己的。

安装前检查失败时不会改动系统，按提示处理：

| 提示里出现 | 处理 |
|---|---|
| `本安装包只适用于 arm64` | 机器不是鲲鹏/arm64。方案二同样不适用，把 `uname -m` 的结果发我 |
| `系统 glibc 版本 … 低于安装包要求` | 把 `getconf GNU_LIBC_VERSION` 的结果发我 |
| `文件系统空间不足` | 腾出空间，或按 0.2 节换安装目录 |
| `端口被占用` | 加 `--port <其他端口>` |
| `随包解释器无法在本机运行` | 系统缺运行库。把完整输出发我，然后进入第 7 步 |
| `服务启动失败` | 按提示看日志：`sudo tail -n 100 /var/lib/deepanalyze-mcp/logs/mcp-service.log` |

### 2.3 确认服务正常

```bash
deepanalyze-mcp status
```

预期里有“健康检查：通过”。刚装完可能显示“未通过（服务未运行或仍在启动）”，等 1 分钟再查；
还没有就看日志：`deepanalyze-mcp logs -f`（按 Ctrl+C 退出）。

```bash
deepanalyze-mcp doctor
```

预期最后一行是“合计：N 通过，M 提示，0 失败”。“提示”不算问题，“失败”要处理。

### 2.4 放行端口

安装输出里如果出现“检测到 firewalld 正在运行”，执行它给出的那条命令：

```bash
sudo firewall-cmd --permanent --add-port=8300/tcp && sudo firewall-cmd --reload
```

没有这一行就不用管。SELinux 为 Enforcing 时服务照常以 systemd 服务身份运行，一般不用额外设置；
如果站点有自定义策略，按提示放行端口和数据目录。

---

## 第 3 步 设置管理员口令

在管理网的任意一台电脑上，用浏览器打开 `http://<主机IP>:8300/`：页面标题是“DeepAnalyze MCP 服务管理”。
在“一次性设置令牌”里粘贴安装输出里的那个令牌，设置口令（至少 8 位，要输两遍），点“完成初始化并登录”。

令牌没记下来可以再看（没有 root 时把路径换成 `~/deepanalyze-mcp/data/service/setup.token`；Docker 方式见 7.5 节）：

```bash
sudo cat /var/lib/deepanalyze-mcp/service/setup.token      # 看 token 字段的值
```

**装好后尽快做这一步**：设置口令之前，能访问 8300 端口的人都可以用这个令牌成为管理员。

登录后左侧有八项：概览与接入、大模型、数据源、业务知识、访问令牌、MCP 测试台、运行记录、服务设置。
“概览与接入”里能看到监听端点、数据目录、内部配置归属账户（默认 `mcp`）和给 MCP 客户端的配置示例。

---

## 第 4 步 把旧版本的配置数据带过来

没有旧版本、或者想在新版本里从零开始配置的，跳过这一步，直接到第 5 步在页面上填。

### 4.1 旧版本的配置在哪里，哪些要带

旧版本把每个账户的全部配置和数据放在 `configs/<账户>/` 下（就是备份里 `$BACKUP/configs/<账户>/`）。
新版本读的是数据目录里的 `configs/mcp/`。两边是同一套文件、同一种格式，所以**把文件复制过去就能直接用**，
不需要在页面上重填，密钥也不会经过浏览器。

| 旧账户目录里的内容 | 新版本用它做什么 | 处理 |
|---|---|---|
| `model_providers.json` | 模型配置：接口地址、模型名、密钥、每种用途当前选用的模型 | 带入 |
| `database_connections.json` | 已保存的数据源（MaxCompute 等）及其参数 | 带入 |
| `business_knowledge/` | 离线业务知识库 | 带入 |
| `table_descriptions/` | 表业务描述（上传的资料原件与整理、确认后的表描述） | 带入 |
| `confirmed_dictionary.sqlite3`、`current_database_knowledge.json`、`current_database_knowledge_sources.json`、`database_knowledge_base.json`、`data_dictionary_knowledge_base.json`、`knowledge_settings.json` | 已确认数据字典、当前数据库知识、知识库设置 | 带入 |
| `datasource_memory.json` | 数据源业务记忆（口径规则） | 带入 |
| `tactics/` | 战法库；其中**已发布**的战法会作为分析的参考 | 带入 |
| `case_finding/` | 旧版网页的“案件研究”：连接器配置、任务与结果库 | **不带入**。MCP 版没有这个功能的界面，看不到也管不了它；而服务里负责案件研究的后台线程还在，带上配置它就会照旧工作（启用着的“抓取”类连接器会按原来的间隔在后台继续访问远端并运行分析） |
| `analysis_history/`、`analysis_history_settings.json` | 旧版网页里的历史分析记录 | 不带入。它们绑定旧版网页里的会话，新版没有对应的界面 |
| `task_execution/`、`task_execution_code/` | 旧会话的任务账本与代码归档 | 不带入。同上 |
| `config_snapshots.json` | 旧版网页“配置快照”功能的导出文件（含密钥） | 不带入 |
| `hub_resource_preferences.json`、`hub_resource_verifications.json`、`marketplace_registry.json` | 旧版网页的界面偏好与技能市场登记 | 不带入 |

不在带入范围内的还有：旧版的登录账户、聊天会话、上传的文件、历史报告和项目（`workspace/`、`projects/`、
`state/`、`yutu_backups/`）。MCP 版不使用旧版的账户体系，也没有查看历史会话与历史报告的界面；
这些数据留在备份里，需要时把旧容器启动回去就能看。

先看一眼旧账户目录里实际有什么（只列文件名）：

```bash
OLD="$BACKUP/configs/<账户>"        # 1.3 节 ls 看到的账户目录名
ls -la "$OLD"
```

表里列的文件不一定都有，没有的那一项复制时会自动跳过。

### 4.2 复制

**先停服务，再复制**。下面三种情况选一种。

#### 有 root（原生安装）

```bash
OLD="$BACKUP/configs/<账户>"
NEW=/var/lib/deepanalyze-mcp/configs/mcp          # 安装时换过数据目录的，换成 <数据目录>/configs/mcp

sudo deepanalyze-mcp stop
sudo mkdir -p "$NEW"

for name in model_providers.json database_connections.json business_knowledge table_descriptions \
            confirmed_dictionary.sqlite3 current_database_knowledge.json \
            current_database_knowledge_sources.json database_knowledge_base.json \
            data_dictionary_knowledge_base.json knowledge_settings.json datasource_memory.json \
            tactics; do
  if [ -e "$OLD/$name" ]; then
    sudo cp -a "$OLD/$name" "$NEW/"
  else
    echo "旧版本里没有 ${name}，跳过"
  fi
done

# 数据库文件的配套文件（通常没有；没有输出就对了）
for name in "$OLD"/*.sqlite3-wal "$OLD"/*.sqlite3-shm; do
  [ -e "$name" ] && sudo cp -a "$name" "$NEW/"
done

sudo chown -R deepanalyze-mcp: "$NEW"              # 这一条不能省
sudo deepanalyze-mcp start
```

#### 没有 root（原生安装）

```bash
OLD="$BACKUP/configs/<账户>"
NEW="$HOME/deepanalyze-mcp/data/configs/mcp"

~/deepanalyze-mcp/bin/deepanalyze-mcp stop
mkdir -p "$NEW"

for name in model_providers.json database_connections.json business_knowledge table_descriptions \
            confirmed_dictionary.sqlite3 current_database_knowledge.json \
            current_database_knowledge_sources.json database_knowledge_base.json \
            data_dictionary_knowledge_base.json knowledge_settings.json datasource_memory.json \
            tactics; do
  if [ -e "$OLD/$name" ]; then
    cp -a "$OLD/$name" "$NEW/"
  else
    echo "旧版本里没有 ${name}，跳过"
  fi
done

~/deepanalyze-mcp/bin/deepanalyze-mcp start
```

#### Docker 方式（在宿主机上执行）

```bash
OLD="$BACKUP/configs/<账户>"
NEW=/data/deepanalyze-mcp/configs/mcp             # docker run 那条 -v 前半段的目录，后面接 /configs/mcp

docker stop deepanalyze-mcp
sudo mkdir -p "$NEW"

for name in model_providers.json database_connections.json business_knowledge table_descriptions \
            confirmed_dictionary.sqlite3 current_database_knowledge.json \
            current_database_knowledge_sources.json database_knowledge_base.json \
            data_dictionary_knowledge_base.json knowledge_settings.json datasource_memory.json \
            tactics; do
  if [ -e "$OLD/$name" ]; then
    sudo cp -a "$OLD/$name" "$NEW/"
  else
    echo "旧版本里没有 ${name}，跳过"
  fi
done

sudo chown -R 10001:10001 "$NEW"                   # 10001 是容器内服务账户的编号，这一条不能省
docker start deepanalyze-mcp
```

**`-v` 前半段是卷名而不是目录时**（例如 `-v deepanalyze-mcp:/data`），宿主机上没有可以直接复制的目录。
这时用镜像本身启动一个一次性容器来复制：把下面的 `<卷名>` 换成 `-v` 前半段的卷名，`$BACKUP` 仍用 1.3 节的绝对路径。

```bash
docker stop deepanalyze-mcp

docker run --rm --entrypoint bash \
  -v <卷名>:/data -v "$BACKUP":/backup:ro \
  deepanalyze-mcp:2.1.0-mcp.8 -c '
    NEW=/data/configs/mcp
    mkdir -p "$NEW"
    for name in model_providers.json database_connections.json business_knowledge \
                confirmed_dictionary.sqlite3 current_database_knowledge.json \
                current_database_knowledge_sources.json database_knowledge_base.json \
                data_dictionary_knowledge_base.json knowledge_settings.json datasource_memory.json \
                tactics; do
      if [ -e "/backup/configs/<账户>/$name" ]; then
        cp -a "/backup/configs/<账户>/$name" "$NEW/"
      else
        echo "旧版本里没有 ${name}，跳过"
      fi
    done
    chown -R 10001:10001 "$NEW"                   # 这一条不能省
  '

docker start deepanalyze-mcp
```

- 一次性容器以 root 身份运行，读得了只属于 root 的备份文件；`--rm` 表示用完即删。
- 备份目录以只读方式挂入（后面的 `:ro`），不会被改动。
- 容器里的 `/data/configs/mcp` 就是上面的 `/data/deepanalyze-mcp/configs/mcp`（卷挂在 `/data`）。
- 按 7.4 节的目录方式启动的，用不到这一段。

复制时注意：

- **逐项复制，不要把整个账户目录复制过去**，否则会把 `case_finding/`、历史记录这些不该带的也带进来。
- 目标里已经有同名**文件**时（比如你之前在新版页面上保存过模型），会被旧版本的文件**覆盖**；
  想保留新版里填过的，就先别复制那一项。
- 目标里已经有 `business_knowledge` **文件夹**时（之前在新版页面上导入过资料），`cp` 会把旧库放进它的子目录，不起作用。
  先把已有的那个改名留底再复制，例如
  `sudo mv /var/lib/deepanalyze-mcp/configs/mcp/business_knowledge /var/lib/deepanalyze-mcp/configs/mcp/business_knowledge.before`。
- 带过来的是备份时点的内容，旧版本停止之后不会再变；以后都在新版本里改。

### 4.3 核对

服务启动约 1 分钟后：

```bash
deepanalyze-mcp status          # 健康检查：通过（Docker 方式见 7.5 节）
```

回到浏览器（提示需要重新登录的话，用第 3 步的口令登录），逐项看：

| 页面 | 应该看到 |
|---|---|
| 大模型 → 分析模型 | 旧版本保存的模型都在，原来在用的那个标着“当前启用”。对它点“测试”，应通过 |
| 数据源 | 旧版本保存的数据源都在，密码显示为遮蔽后的占位符。对每一条点“测试”，应通过；点“浏览表”，点开一张表，应能看到字段和前 10 行样例 |
| 业务知识 | “已导入文档”等于旧版本里的文档数；在“检索验证”里输入旧资料里的一个表名，点“检索”，应有命中 |

模型测试不通过、提示里出现 `host.docker.internal`：旧容器里用这个名字访问“本机”上的模型，原生安装下不适用。
在“大模型”页点“编辑”，把接口地址里的 `host.docker.internal` 换成模型所在机器的 IP（模型就在本机时写 `127.0.0.1`），
保存后再测。Docker 方式按 7.4 节加 `--add-host` 参数重建容器。

### 4.4 做错时的现象

| 现象 | 原因 | 处理 |
|---|---|---|
| “大模型”页是空的；“数据源”页提示 **“数据库配置读取失败，请修复文件或恢复有效备份；未覆盖原配置。”** | 复制后忘了改属主：文件归 root 所有，服务账户读不了。原来的数据没有被覆盖 | 补执行 4.2 节里 `chown` 那一条，再执行 `sudo deepanalyze-mcp restart`（Docker 方式 `docker restart deepanalyze-mcp`） |
| “业务知识”页提示“服务账户无法读写业务知识库目录……” | 同上 | 同上 |
| 页面上什么都没有 | 复制的位置不对。`ls /var/lib/deepanalyze-mcp/configs/mcp` 应能直接看到 `model_providers.json`；如果它在更深的一层（比如 `mcp/<账户>/` 或 `mcp/business_knowledge/business_knowledge/`），把它挪到正确位置再重启 |
| “业务知识”页的文档数是 0 | 旧库被放进了子目录（见 4.2 节的注意事项） | 把子目录里的内容挪到 `business_knowledge/` 下，改属主，重启 |
| 属主已经改了，“业务知识”页仍提示读写不了（SELinux 为 Enforcing 的机器） | 数据目录下 `configs` 的安全上下文不是系统默认 | `sudo restorecon -R /var/lib/deepanalyze-mcp/configs`，再 `sudo deepanalyze-mcp restart`。这一条我没有支持 SELinux 的实机可以验证，是按惯例给的 |

### 4.5 没有复制、想在页面上手动填的

只在自己的终端里看，不要把内容贴到聊天、工单里：

```bash
cat "$BACKUP/configs/<账户>/model_providers.json           # 模型
cat "$BACKUP/configs/<账户>/database_connections.json      # 数据源
cat "$BACKUP/runtime.env"                                   # 模型也可能配在这里
```

| 要填的值 | 在哪里 |
|---|---|
| 模型接口地址（Base URL）、模型名、API Key | 优先看 `runtime.env` 的 `DEEPANALYZE_DEFAULT_MODEL_BASE_URL`、`DEEPANALYZE_DEFAULT_MODEL_NAME`、`DEEPANALYZE_DEFAULT_MODEL_API_KEY`；没有这个文件时看 `model_providers.json`：`roles` → `analysis` → `providers`，每个里有 `label`（显示名称）、`baseUrl`、`model`、`apiKey` |
| MaxCompute 服务 Endpoint、Tunnel Endpoint、Project、Schema | `database_connections.json`：`connections` 里 `dbType` 为 `maxcompute` 的那条 → `config` 里的 `endpoint`（或 `host`）、`tunnel_endpoint`、`project`（或 `database`）、`schema` |
| AccessKey ID、AccessKey Secret | 同一条 `config` 里的 `access_id`（或 `user`）、`access_key`（或 `password`） |

然后到第 5 步，按“没有带入”的那一栏填。

### 4.6 之后还要加资料时

- 零散文件在“业务知识”页上传：选文件、填知识域，点“导入知识库”。单个文件不超过 32 MB，只按规则解析，不调用模型。
  同名文件内容变了会替换旧内容，内容没变不会重复入库；解析不了的文件会给出原因，并计入“失败”数。
- 资料很多时用命令行导入。有 root 时要以服务账户身份执行：用 root 导入会在知识库还不存在时把文件建成 root 的，服务就读不了了。

```bash
# 有 root
sudo -u deepanalyze-mcp env PYTHONPATH=/opt/deepanalyze-mcp/current/demo/chat \
  /opt/deepanalyze-mcp/current/runtime/bin/python3.12 -m business_knowledge \
  --root /var/lib/deepanalyze-mcp/configs/mcp/business_knowledge import <资料目录> --namespace <知识域>

# 没有 root
PYTHONPATH="$HOME/deepanalyze-mcp/current/demo/chat" "$HOME/deepanalyze-mcp/current/runtime/bin/python3.12" \
  -m business_knowledge --root "$HOME/deepanalyze-mcp/data/configs/mcp/business_knowledge" import <资料目录> --namespace <知识域>
```

---

## 第 5 步 核对并补齐配置

### 5.1 大模型

**第 4 步带入了的**：确认“分析模型”页签里原来在用的模型标着“当前启用”，点“测试”通过即可，不用再填。

**没有带入、要手动填的**：“大模型” → “分析模型”页签 → “新增模型”：

| 字段 | 填什么 |
|---|---|
| 协议类型 | 内网的 OpenAI 兼容接口选“OpenAI 兼容接口（推荐）” |
| 接口地址（Base URL） | 例如 `http://<模型主机>:<端口>/v1` |
| API Key | 接口不校验时留空 |
| 模型名称（model） | 4.5 节记下的模型名；点“拉取”可以从接口的模型列表里选 |
| 显示名称 | 随意，例如“内网分析模型” |

填好后点表单里的“测试连通”（用表单里刚填的值测试），通过后点“保存”；在列表里对它点“设为当前”。
保存之后列表里每一条都有“测试”和“设为当前”两个按钮，可以随时改用别的模型。

**“解析模型”页签**（要用“表业务描述”时看这一段，见附 D.3；不用可以不管）：“大模型” → “解析模型”页签 → “新增模型”，
字段填法与分析模型相同。整理表描述时由它读资料；没有单独配置时改用当前启用的分析模型，所以只配了分析模型也能用，
只是整理的质量和速度取决于那个模型。想单独指定时，填法和选法：

| 字段 | 填什么 |
|---|---|
| 协议类型、接口地址、API Key | 与分析模型相同；两个角色可以是同一个服务 |
| 模型名称（model） | 选一个**读文本、按格式输出稳定**的模型，不要求很强的推理能力，也不要求能看图。整理是一段一段读资料、每段输出一份 JSON，单次最多等 120 秒；推理很慢的模型容易超时 |
| 显示名称 | 随意，例如“内网解析模型” |

填好后点“测试连通”，通过后点“保存”，再在列表里点“设为当前”。之后在“业务知识” → “表业务描述”页顶部能看到
“整理模型：…”。可以随时换成别的模型，已经整理好的表描述不受影响。

原生安装下地址按本机填写：
模型就在这台机器上时写 `127.0.0.1` 或本机 IP，不要写 `host.docker.internal`。

### 5.2 数据源

**第 4 步带入了的**：每一条点“测试”应通过；点“浏览表”应能看到表。记下要用的那个数据源的 **ID**（条目上有“ID: …”），
6.2 节要用。不需要再新增。

**没有带入、要手动填的**：“数据源” → “新增数据源”：

| 字段 | 填什么 |
|---|---|
| 数据库类型 | 阿里云 MaxCompute (ODPS) |
| 显示名称 | 随意，例如“生产 ODPS 业务库” |
| 服务 Endpoint、Tunnel Endpoint、Project 名称、Schema（可选） | 4.5 节记下的值；没有启用 Schema 就留空 |
| Access Key ID、Access Key Secret | 同上 |
| Logview Host（可选）、Quota 名称（可选）、连接属性（可选） | 管理员给了再填；连接属性每行 `key=value`，以 `odps.` 开头的项作为 SQL hint |
| 结果读取方式 | 先保持“自动（优先 Tunnel，失败回退 Result 接口）” |

填好后点表单里的“连通测试”（用表单里刚填的值测试），通过后点“保存”；保存后在列表里对它点“浏览表”，
点开一张表，应能看到字段和前 10 行样例。列表里每一条都有“测试”“浏览表”“编辑”三个按钮。

连通测试不通过时：

1. 把“结果读取方式”改成“仅 Result 接口（私网没有 Tunnel 路由时选用）”，再点“连通测试”；
2. 还是不行就把页面上的失败信息发我（里面不含密钥）。

三个选项的含义：**自动**——优先用 Tunnel 接口取结果，不通时回退到普通接口；**仅 Result 接口**——只用普通接口，
私网里没有到 Tunnel 地址的路由时用它；**优先 Tunnel**——先用 Tunnel，不通再回退。

### 5.3 访问令牌

“访问令牌” → 填“令牌名称”（例如“内网管理端”），“有效天数”可留空（留空不过期）→ 点“生成令牌” →
点“复制令牌”并保存好。也可以点“在 MCP 测试台中使用”，它会自动填到测试台里。

明文只在生成时展示这一次，丢了就再生成一个、把旧的撤销。

---

## 第 6 步 试运行与验收

### 6.1 在测试台跑一次分析

“MCP 测试台” → “MCP 端点地址”保持预填的值 → “Bearer 访问令牌”里粘贴令牌 → 点“连接 MCP” →
工具列表里应有 12 个工具 → 填“分析问题” → 点“通过 MCP 发起分析”。

问题要是数据里真实答得出来的。第一次建议用明确、简单的统计或排名类问题，例如
“统计 <某张表> 中 <某个分类字段> 的记录数，列出前 10 名，绘制条形图，并输出 Markdown 与 PDF 报告”。

预期：几分钟内跑完，结果区的“正式报告”页签里有 Markdown 或 PDF 报告和图表，可以下载。

可能遇到的情况：

| 现象 | 含义与处理 |
|---|---|
| 提示“流程已结束，但没有登记任何任务……实际没有执行分析” | 模型给出的任务计划没通过应用校验，约 20 秒就结束。重新发起一次；连续出现说明这个模型不合适，换模型 |
| 状态是“已完成”，答复里写“部分完成”，部分任务“受阻” | 模型认为有些要求在数据里做不到，并在答复里说明。看报告是否满足需要；不满足就把问题问得更具体 |
| 很长时间停在同一任务，“待验收”数量不动 | 点“停止分析”，然后重新发起，或换个问法 |

### 6.2 命令行验收

回到机器上（Docker 方式见 7.6 节）：

```bash
deepanalyze-mcp smoke --url http://127.0.0.1:8300/mcp --token <令牌> \
  --source <数据源ID> --sql "SELECT 1" --analysis "<和 6.1 节同样类型的问题>"
echo $?
```

预期：输出的每一行都是“通过”，其中有“分析完成”“分析实际执行”“全部检查结束”；`echo $?` 输出 `0`。

### 6.3 用外部 MCP 客户端连接

在管理网的另一台电脑上先确认网络通：

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://<主机IP>:8300/healthz     # 应输出 200
```

然后在你们实际的 MCP 客户端里新建一个连接：地址 `http://<主机IP>:8300/mcp`，
请求头 `Authorization: Bearer <令牌>`（管理页“概览与接入”里的“复制配置”有示例）。连上后应能列出 12 个工具。

### 6.4 重启机器后的检查（有 root、systemd 托管时建议做一次）

```bash
sudo reboot
# 重新登录后
deepanalyze-mcp status
```

预期：“systemd 状态：active / 开机自启：enabled”和“健康检查：通过”。

没有 root 时服务不会开机自启，机器重启后要手动执行 `~/deepanalyze-mcp/bin/deepanalyze-mcp start`。

### 6.5 验收表

| 检查项 | 通过标准 |
|---|---|
| 安装 | 输出“安装完成”，给出管理页地址和一次性设置令牌 |
| 服务 | `deepanalyze-mcp status` 显示“健康检查：通过” |
| 自检 | `deepanalyze-mcp doctor` 最后一行“0 失败” |
| 网络 | 另一台电脑的浏览器能打开管理页，`/healthz` 返回 200 |
| 模型 | 连通测试通过 |
| 数据源 | 连通测试通过，能浏览表、看到字段和样例行 |
| 旧配置（第 4 步带入了的话） | 4.3 节的三项都符合 |
| 分析 | 6.1 节生成了报告；6.2 节 `smoke` 全部通过、退出码 0 |
| 外部客户端 | 你们实际的 MCP 客户端连上并列出工具 |
| 表目录（用了 MaxCompute 的建议做） | 5.2 节“浏览表”里填一个字段名点“查询”，能列出含这个字段的表（附 D.1） |
| 表业务描述（选做；要有可用的模型） | 附 D.3 第 1–6 步走通：资料整理出了表描述、对应到了物理表、`search_business_knowledge` 能查到 |

**全部满足：方案一成立，不需要 Docker**，到第 8 步。任何一项不满足，先看“常见问题”（附 B）；
处理不好就进入第 7 步，并把下面命令的输出发我（发之前确认里面没有令牌和业务数据）：

```bash
cat /etc/os-release | head -n 4; uname -m; getconf GNU_LIBC_VERSION; df -h /opt /var/lib
sudo deepanalyze-mcp status
sudo deepanalyze-mcp doctor
sudo journalctl -u deepanalyze-mcp -n 80 --no-pager
sudo tail -n 120 /var/lib/deepanalyze-mcp/logs/mcp-service.log
```

---

## 第 7 步 方案二：Docker（仅当方案一不通过）

### 7.1 卸载方案一

```bash
sudo deepanalyze-mcp uninstall --yes --purge
```

这会删除安装目录、systemd 单元和数据目录。Docker 方式用的是另一个数据目录，第 4 步的“带入旧配置”要按
Docker 的命令（4.2 节第三种情况）再做一次。只想停掉、保留数据时去掉 `--purge`。

### 7.2 确认 Docker 版本

```bash
docker version --format '服务端 {{.Server.Version}}'
```

- 20.10 及以上：本手册的 Docker 步骤在 **20.10.6**（就是你的版本号，含一次真实分析）、20.10.24、24.0.9、27.5.1 上做过完整演练。
  手册里用到的 Docker 命令和参数在 20.10.6 上都可用，不需要升级 Docker，也不需要改命令。
- 低于 20.10：镜像导入在 19.03 上验证过，运行没有验证过（我这边的机器模拟不了）。照下面做，卡住就把输出发我。

### 7.3 导入镜像

```bash
cd <镜像包所在目录>
sha256sum deepanalyze-mcp-2.1.0+mcp.8-docker-linux-aarch64.tar.gz
cat deepanalyze-mcp-2.1.0+mcp.8-docker-linux-aarch64.tar.gz.sha256     # 应与上一条命令的输出一致
docker load -i deepanalyze-mcp-2.1.0+mcp.8-docker-linux-aarch64.tar.gz     # 约 10–20 秒；应输出：Loaded image: deepanalyze-mcp:2.1.0-mcp.8
docker image inspect deepanalyze-mcp:2.1.0-mcp.8 --format '架构：{{.Os}}/{{.Architecture}}  端口：{{json .Config.ExposedPorts}}'
docker run --rm deepanalyze-mcp:2.1.0-mcp.8 doctor                # 环境自检；最后一行应是 0 失败
```

### 7.4 建数据目录并启动

```bash
sudo mkdir -p /data/deepanalyze-mcp        # 数据目录，换位置就换这里，后面所有命令里的路径一起换

docker run -d --name deepanalyze-mcp --restart unless-stopped \
  -p 8300:8300 \
  -v /data/deepanalyze-mcp:/data \
  deepanalyze-mcp:2.1.0-mcp.8
```

成功时输出一长串容器 ID。各参数的含义：

| 参数 | 含义 |
|---|---|
| `-d` | 在后台运行 |
| `--name deepanalyze-mcp` | 容器名，后面的命令都用它 |
| `--restart unless-stopped` | 机器重启或 Docker 重启后自动启动；你手动停止的除外 |
| `-p 8300:8300` | 宿主机端口:容器端口。**前一个可以换**（8300 被占用时换），后一个是容器内固定监听的 8300，不要改 |
| `-v /data/deepanalyze-mcp:/data` | 宿主机目录:容器内数据目录。配置、令牌、运行记录都保存在宿主机的这个目录里，删除容器不会丢 |
| `deepanalyze-mcp:2.1.0-mcp.8` | 镜像名和版本 |

端口和目录都是在这一条命令里定的，改法是删掉容器后换参数重新执行这一条（数据不丢）。

模型或数据库就在这台机器上时，`docker run` 那条加 `--add-host=host.docker.internal:host-gateway`（20.10 起支持，已在 20.10.6 上实测），
管理页里的地址写 `http://host.docker.internal:<端口>/…`。

Docker 方式下各东西的位置：

| 东西 | 位置 |
|---|---|
| 容器 | `deepanalyze-mcp` |
| 镜像 | `deepanalyze-mcp:2.1.0-mcp.8` |
| 宿主机端口 | 8300（`-p` 的前半段） |
| 数据目录 | 宿主机 `/data/deepanalyze-mcp`，容器内 `/data` |
| 管理命令 | `docker exec deepanalyze-mcp deepanalyze-mcp <命令>` |
| 服务日志 | `docker logs -f deepanalyze-mcp`；`/data/deepanalyze-mcp/logs/mcp-service.log` |

### 7.5 确认服务并设置管理员口令

```bash
docker ps --filter name=deepanalyze-mcp --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'   # 等 20–60 秒，STATUS 出现 (healthy)
docker exec deepanalyze-mcp deepanalyze-mcp doctor                  # 最后一行 0 失败
docker exec deepanalyze-mcp deepanalyze-mcp setup-token             # 打印一次性设置令牌
```

浏览器打开 `http://<主机IP>:8300/`，按第 3 步设置口令并登录。

宿主机运行着 firewalld 时放行端口（与安装方式无关）：

```bash
sudo firewall-cmd --permanent --add-port=8300/tcp && sudo firewall-cmd --reload
```

### 7.6 之后

- **旧配置**：按 4.2 节第三种情况（Docker 方式）复制，按 4.3 节核对；4.3 节里的 `deepanalyze-mcp status` 换成
  `docker exec deepanalyze-mcp deepanalyze-mcp status`。
- **模型、数据源、令牌**：第 5 步照做，页面和步骤完全一样。
- **试运行**：6.1、6.3 节照做。6.2 节的命令行验收改为：
  ```bash
  docker exec deepanalyze-mcp deepanalyze-mcp smoke --url http://127.0.0.1:8300/mcp --token <令牌> \
    --source <数据源ID> --sql "SELECT 1" --analysis "<问题>"
  ```
- **重启检查**：`sudo reboot` 后执行 `docker ps --filter name=deepanalyze-mcp --format '{{.Status}}'`，应出现 `(healthy)`。
- 旧容器同样保持停止；新旧端口不冲突。

Docker 方式下的限制：容器内的 `deepanalyze-mcp start`、`stop`、`configure` 不能用（会明确拒绝并提示替代做法）。
启停用 `docker start`、`docker stop`；换端口或数据目录按 7.4 节重建容器。

---

## 第 8 步 验收通过之后

### 8.1 清理旧容器

旧容器保持停止即可，不占 CPU 和内存。建议新版本稳定运行几天之后，再删除旧容器、数据卷和镜像。

先确认旧镜像没有被别的容器使用（包括之前留下的 `deepanalyze-local-previous-*`）：

```bash
docker ps -a --filter name=deepanalyze-local --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
docker image ls | grep -i deepanalyze            # 认出旧镜像的名称与标签（也记在备份目录的“旧镜像.txt”里）
```

然后删除：

```bash
docker rm deepanalyze-local
docker ps -a --format '{{.Names}}' | grep '^deepanalyze-local-previous-' | xargs -r docker rm
docker volume ls --format '{{.Name}}' | grep '^deepanalyze-'      # 先看有哪些旧数据卷
docker volume rm deepanalyze-configs deepanalyze-workspace deepanalyze-projects deepanalyze-logs deepanalyze-state deepanalyze-yutu_backups
docker rmi <旧镜像名:标签>
```

第三条只删 1.1 节“数据位置”里实际存在的卷（报 “no such volume” 的那几项本来就没有，不影响）。
`docker rmi` 提示镜像正被使用时，说明还有容器在用它：`docker ps -a --filter ancestor=<旧镜像名:标签>` 找出来，确认不要了再删。

备份目录和旧发布包目录确认新版本不再需要之后，再手动删除。

### 8.2 回退到旧版本

新版本出问题、暂时处理不了时，随时可以切回旧版本（旧容器一直没删）：

```bash
sudo deepanalyze-mcp stop          # 或 docker stop deepanalyze-mcp
docker start deepanalyze-local
docker update --restart=unless-stopped deepanalyze-local
```

切回之后旧页面 `http://<主机IP>:18400` 恢复可用，用的是停止那一刻的旧数据；在新版本里做过的配置和分析不会回到旧版本。

### 8.3 日后升级

- 原生方式：直接运行新版本的 `.run`（不带 `--data-dir`，会沿用原来的数据目录）。新版本起不来会自动回到上一版本；
  `deepanalyze-mcp rollback` 可以手动回滚。
- Docker 方式：`docker load` 新镜像包，`docker rm -f deepanalyze-mcp`，用同一条 `docker run` 换版本号重建。
  旧镜像先别删，回滚时用旧版本号重建即可。

两种方式下，配置、令牌、业务知识都保存在数据目录里，升级和回滚不影响。

---

## 附 A 日常运维

| 操作 | 原生安装 | Docker |
|---|---|---|
| 看状态 | `deepanalyze-mcp status` | `docker ps`、`docker exec deepanalyze-mcp deepanalyze-mcp status` |
| 看日志 | `deepanalyze-mcp logs -f`；`sudo journalctl -u deepanalyze-mcp -f` | `docker logs -f deepanalyze-mcp` |
| 启停重启 | `deepanalyze-mcp start`、`stop`、`restart` | `docker start`、`stop`、`restart deepanalyze-mcp` |
| 忘记管理员口令 | `deepanalyze-mcp reset-admin --yes`（生成新的一次性设置令牌并重启服务） | `docker exec deepanalyze-mcp deepanalyze-mcp reset-admin --yes` |
| 环境自检 | `deepanalyze-mcp doctor` | `docker exec deepanalyze-mcp deepanalyze-mcp doctor` |
| 换端口 | 管理页“服务设置”里改“主服务端口”，重启生效；或 `deepanalyze-mcp configure --port <端口>` 后 `deepanalyze-mcp restart` | 删除容器后用新的 `-p` 重建 |
| 备份数据 | 先 `deepanalyze-mcp stop`，整目录复制 `/var/lib/deepanalyze-mcp`，再 `start` | 先 `docker stop`，复制 `/data/deepanalyze-mcp`，再 `docker start` |
| 升级 | 见 8.3 节 | 见 8.3 节 |
| 回滚 | `deepanalyze-mcp rollback` | 用旧版本号重建容器 |
| 卸载 | `deepanalyze-mcp uninstall --yes`（保留数据目录）；加 `--purge` 连数据目录一起删 | `docker rm -f deepanalyze-mcp`、`docker rmi deepanalyze-mcp:2.1.0-mcp.8`；数据目录 `/data/deepanalyze-mcp` 确认不要了再手动删 |

systemd 托管时 `start`、`stop`、`restart`、`rollback`、`uninstall` 需要 root。

## 附 B 常见问题

| 现象 | 处理 |
|---|---|
| 另一台电脑打不开管理页 | 在机器本机执行 `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8300/healthz`。本机是 200 而别的电脑不行，是防火墙或网段问题（2.4 节）；本机也不是 200，执行 `deepanalyze-mcp status` 和 `logs` |
| `status` 显示健康检查未通过 | 刚启动要等 1 分钟左右；之后还不行就看 `deepanalyze-mcp logs` 和数据目录下的 `logs/mcp-service.log` |
| 模型测试不通 | 确认地址、密钥、模型名；模型在本机时地址用 `127.0.0.1`；在机器上执行 `curl -s -o /dev/null -w '%{http_code}\n' <接口地址>/models` 看是否有响应（返回 401 也说明网络是通的） |
| 数据源测试不通 | 见 5.2 节：先改“结果读取方式”为仅 Result 接口；确认 Endpoint、Project、AccessKey |
| 分析提示“没有登记任何任务” | 模型侧的原因，重新发起或换模型（6.1 节） |
| 带入旧配置后模型页是空的 | 见 4.4 节：多半是忘了改属主或复制位置不对 |
| “业务知识”页上传后被拒绝 | 页面显示的就是原因：旧版 `.doc`、`.et` 要先另存为 `.docx`、`.xlsx`，加密文件要先解除密码，单个文件不能超过 32 MB。被拒绝的文件会计入“失败”数 |
| “表业务描述”整理到一半停了 | 进度卡片上写着原因。多半是模型连不上、超时，或输出不合要求；到“大模型”里测试整理用的那个模型（解析模型，没单独配时是分析模型），通过后点“重试未完成的资料”。其余情况见附 D.3 的“常见情况” |
| 分析没用上表描述 | 先看这条描述是否对应到了物理表（没对应的不会用于分析），再看“在分析中使用”是否勾着，见附 D.3 |
| 没有 root，机器重启后页面打不开 | 服务不开机自启，执行 `~/deepanalyze-mcp/bin/deepanalyze-mcp start` |
| 要经 HTTPS 入口或反向代理对外提供 | 本手册按“按端口直接访问”写，反代我没有配置和验证过，需要的话告诉我入口的做法再做。代理须原样转发 `Authorization`，对 `/mcp` 关闭缓冲，读超时要大于单个请求可能持续的时长（状态长轮询最长 50 秒，只读查询最长 120 秒） |

## 附 C 从旧修订版升级到 mcp.8

- **不要再用 mcp.1–mcp.3 的安装包和镜像。** 它们带着构建机上的测试数据（`API/workspace/` 下 45 个文件：独立 API 服务留下的
  测试账号与密码哈希、审计记录、几份很小的测试报告）。都是自动化测试产生的数据，敏感度低，但不该出现在安装包里；
  mcp.4 已去掉，并且包体检会拦截这类文件。旧包请删除。
- **mcp.5–mcp.8 的变化**（数据目录不变，按下面的升级方法直接升级即可）：报告里的图片在管理页能正常显示、经 MCP 取结果时正常内嵌（mcp.5）；一次分析产出多个 `.md` 时，“正式报告”取与本轮最新 PDF 同名的那一份（mcp.6）；应用新增“表目录”，两万张表的项目先按字段名初判候选表再核对，管理页“浏览表”每页数量可选、关键字同时找表名和字段名，`query_data` 默认返回 1000 行（mcp.7）；应用新增“表业务描述”，管理页“业务知识”里可以上传或粘贴关于数据表的资料、由解析模型整理成每张表的口径并在确认后用于分析，`search_business_knowledge` 同时返回相关的表描述（mcp.8）。
- **升级方法**：原生方式直接运行 mcp.8 的 `.run`（数据目录不变，升级后健康检查不通过会自动回到上一版本）；
  Docker 方式 `docker load` 新镜像包，`docker rm -f` 旧容器，用同一条 `docker run` 换版本号重建（数据目录不变）。
- **升级后的三处变化**：
  1. 数据源的保存字段与网页版“数据库设置”统一了。旧版本管理页保存的 MaxCompute 数据源升级后照常可用，不需要迁移；
     以后在任一边保存的连接，另一边都能原样读出。
  2. 管理页的“结果读取方式”现在**真正生效**（mcp.1–mcp.3 里这个下拉框没有作用）。如果你以前选的是“仅 Result 接口”，
     升级后会按它读取结果；若当前分析正常，升级后请确认一次分析仍然成功，不正常就把这一项改回“自动”。
  3. 管理页的数据源表单补上了 Logview Host 与连接属性；关系型数据库那个不起作用的“Schema”框已去掉。
- **版本号的读法**：完整版本写成 `2.1.0+mcp.8`，`+` 前面是应用版本，后面是 MCP 服务的修订号。mcp.1–mcp.7 都基于应用
  2.0.52，mcp.8 开始应用版本升到 2.1.0（新增表目录、数据表检索、表业务描述）。管理页左侧栏底部和命令
  `deepanalyze-mcp version` 显示的都是完整版本。

## 附 D 装好之后：表目录、数据表检索与表业务描述怎么用

这一版给分析加了两样东西，都不用改你们的 MCP 客户端，也不用重新生成访问令牌。

| 功能 | 解决什么问题 | 需要人工做什么 |
|---|---|---|
| 表目录 | 表很多（几千到两万张）时，模型找不到表或找错表 | 不用。第一次用到 MaxCompute 数据源时后台自动建，分析时自动用 |
| 表业务描述 | 模型不懂业务口径（哪些状态算数、金额怎么折算、一行代表什么），只能按字面猜 | 要。放资料 → 整理 → 核对 → 确认（D.3） |

### D.1 表目录（自动）

- **什么时候建。** 第一次用到某个 MaxCompute 数据源时（发起一次分析，或在管理页对它点“浏览表”），后台开始把表名、字段名、
  类型、注释和分区字段建成索引。默认只对 MaxCompute 数据源建。第一次要读完整个项目，表多时耗时较长（本机没有这么大的库，
  实际要多久需实机确认）；没建完时分析照常进行，这一轮用到而索引里还没有的表，最多临时补读 5 张。
- **分析时怎么用。** 模型先按问题里的业务词对字段名初判候选表，每张用一条小查询核对，然后再写 SQL。不用在问题里特意交代。
- **怎么知道建得怎么样。** 管理页没有进度界面，用“数据源” → “浏览表”间接看：
  1. 标题行的“共可读 N 张表”，N 应该等于这个项目的表总数。偏小或为 0，说明表名清单还没取全。
  2. 筛选框里**只填一个字段名**（不是表名）点“查询”。能列出含这个字段的表，说明索引里已有这些表的字段；
     列不出来，说明还没读到，过一段时间再看。
- **出问题的样子。** 答复里说找不到表，或说明“只覆盖之前载入过结构的表”，表示表名清单没取到或索引没建完。
  这不会弄坏任何东西，只是这一轮回到原来的找表方式。把答复原文和数据源 ID 发我。

### D.2 数据表检索

- **管理页**：“数据源” → 对数据源点“浏览表”。筛选框里的关键字按**表名或字段名**做包含匹配，每页 50 / 200 / 500 张可选，
  点表名能看字段和前 10 行样例。这是给人找表用的，不取业务数据。
- **MCP 工具**：`list_tables`（按数据源分页列出表名，可带关键字）与 `describe_table`（字段、分区、注释，样例 0–10 行）。
- **分析时**：模型用的是同一份索引，会自己查，不需要你们另外调用。
- **同时用网页版的**：网页版“系统设置 › 数据字典 › 数据表检索”的写法更全（“并且”“或者”、`-词` 排除、`表:` `字段:` `释义:`
  限定范围、括号分组），和模型找表时是同一套写法，说明见源码仓库的 `docs/TABLE_CATALOG.md`。

### D.3 表业务描述

**它做什么。** 你把关于数据表的说明交给系统——Word、Excel、CSV、文本、Markdown、HTML、OFD 文件，或直接粘贴文字——
“解析模型”逐段读资料，整理成每张表的描述：表名、业务名与别名、摘要、粒度（一行代表什么）、口径（金额怎么算、统计哪些状态）、
注意事项、字段释义与代码；每一条都带着资料里的逐字引文和出处，可以对照原文。人工确认后，分析时模型先读这些描述，
再定口径、写 SQL、解释结果。

**资料怎么写，效果最好。** 把“口径”写清楚，并写出数据库里的真实表名和字段名（例如 `customs_declarations`、`decl_status`）；
只写中文名的话，系统对不上表。例如：

- “金额类指标只统计状态为已结关的报关单；外币按报关日汇率折算成人民币，没有汇率时按 1 美元 = 7.2 折算。”
- “`status` 字段：0 未申报、1 已申报、2 已结关、3 已退单。”
- “一张报关单对应多条商品明细，统计票数时要对报关单号去重。”

一份资料可以写多张表；一张表的内容可以分散在多份资料里，整理时会合并。

**支持与限制。**

| 项目 | 说明 |
|---|---|
| 格式 | Word（`.docx`）、Excel（`.xlsx`、`.xls`、`.et`）、CSV、文本、Markdown、HTML、OFD；也可以粘贴文字，或手工新建一条 |
| 不支持 | PDF 和旧版 `.doc`：先另存为 `.docx` 或文本。MCP 包里没有 LibreOffice，读不了的 `.et` 会提示先转成 `.xlsx` |
| 大小 | 单个文件不超过 25 MB、文字不超过 12 万字符，每批最多 20 个文件。超出会明确拒绝并提示拆分，不会悄悄截断 |
| 隐私 | 整理会**把资料文字发给解析模型**；资料里写的内容只当作数据，不会被执行 |

**操作步骤**（管理页“业务知识” → “表业务描述”）：

1. **放资料。** 在“添加资料”里选文件（可多选），点“上传并整理”；或在文本框里粘贴文字（起个名字，可不填），点
   “保存为资料并整理”。页顶的“整理模型：…”告诉你当前用哪个模型；还没有模型时先回到 5.1 节。
2. **等整理。** “整理进度”卡片列出每份资料到第几段、整理出几张表。整理进行中不能再次发起；要中断就点“停止”。
   模型第一次失败就停下这一批：已完成的资料保留，其余标成未整理，处理完后点“重试未完成的资料”。
3. **看采用了多少。** 每份资料后面写着“未采用：…”——表名、字段名没在资料原文里逐字出现，或找不到逐字引文的内容，
   系统直接丢弃，不入库。没采用得多，通常是资料里只写了中文名，补上真实表名、字段名后点这份资料的“重新整理”。
4. **核对并确认。** 在列表里点开一条：各字段都能改；下方“出处”列出资料原文的对应段落，可以逐条对照。
   没问题就点“确认”。整理出来的先是“待确认”，**待确认的也会用于分析**；只想用人工看过的，勾上“仅使用已确认的表描述”。
   再次整理同一份资料不会覆盖已确认的内容。
5. **对应到数据源的表。** 描述里的表名和物理表名相同，或去掉 `项目名.`、`项目名.模式名.` 前缀后相同，会自动对应。
   对不上的，详情里会提示“还没有对应到任何已保存的数据源”：在下面选数据源、填物理表名（输入时会从表目录里提示），点“关联”。
   **没有对应到物理表的描述不会用于分析。**
6. **确认生效。** 在“MCP 测试台”里按 6.1 节连上服务，在工具列表里选 `search_business_knowledge`，检索词（`query`）填表名或业务名：
   返回的 `table_descriptions` 里应有这张表，且 `physical_tables` 不为空。然后提一个要用到口径的问题，看答复和报告是不是按描述取数。

**两个开关**（页顶）：去掉“在分析中使用”就整体停用，资料和描述都保留；勾上“仅使用已确认的表描述”后，待确认的不参与分析。

**常见情况。**

| 现象 | 处理 |
|---|---|
| 上传后被拒绝 | 页面显示的就是原因（格式不支持、超过大小、文字超过 12 万字符）。超长的资料按主题拆成几份再传 |
| 整理停了，进度卡片上写着原因 | 连不上模型、超时、模型输出不合要求都会停下。先到“大模型”里对整理用的那个模型（“表业务描述”页顶“整理模型”后面显示的就是它）点“测试”，通过后点“重试未完成的资料”。内网模型输出不稳定时换一个模型再试，并把原因发我（原因里不含密钥） |
| 整理出的表比资料里写的少 | 见第 3 步：多半是表名、字段名和原文对不上 |
| 描述都在，但分析没用上 | 依次看：条目是否还没对应到物理表（第 5 步）；“在分析中使用”是否勾着；分析选的数据源是不是关联的那一个 |
| 一份资料整理很久 | 12 万字符的资料约 20 次模型调用，每次最长等 120 秒。慢的话在“解析模型”里换一个更快的模型 |
| 想搬到另一台机器 | 页面的“导出”得到一个 JSON 文件，在另一台机器上“导入”。导出的是表描述和引文，不含连接配置和密钥 |

### D.4 这些要在实机上才能确认

本机验证用的是模拟的 MaxCompute（只有 9 张表）和公网模型，下面几件事只有到了内网才知道。第一次使用时如果慢、报错或结果不对，
把数据源 ID、问题原文、答复原文和 `deepanalyze-mcp doctor` 的输出发我（发之前确认里面没有密钥和业务数据）。

1. 两万张表建索引要多久；目标项目是否允许批量读取表结构（不允许时逐张读，更慢）。
2. 核对候选表的小查询在你们的大表上要花多久；`MAX_PT('表名')` 这个函数能不能用。
3. 目标机的内存够不够放索引（两万张表约 171 MB，极端情况约 459 MB）。
4. 内网的解析模型能不能稳定地按格式输出；不稳定时表描述会停在第一处失败。
5. `.et` 文件能不能读（读不了会提示转成 `.xlsx`）。
