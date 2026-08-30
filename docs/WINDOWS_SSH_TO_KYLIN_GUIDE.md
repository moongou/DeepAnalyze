# Windows 通过 SSH 连接麒麟系统 操作指南

> 目标：在 Windows 电脑上 SSH 连接麒麟 V10 SP1（aarch64）服务器，并把 DeepAnalyze 镜像包（2.4G）安全传过去。
>
> **全文占位符说明**（替换成你的真实信息）：
> - `<麒麟IP>` — 麒麟服务器的 IP 地址或主机名
> - `<用户名>` — 你的登录用户名（截图中为 `yuanmugui`）
> - `<端口>` — SSH 端口，默认 `22`，如果不是 22 请替换

---

## 零、先确认 3 个信息

如果你还不知道麒麟的 IP，**先在麒麟服务器本机上**执行：

```bash
ip addr
# 或
hostname -I
```

记下 IP、用户名、SSH 端口。如果 SSH 服务没开：

```bash
sudo systemctl status sshd      # 查看状态
sudo systemctl start sshd       # 启动
sudo systemctl enable sshd      # 开机自启
```

---

## 一、Windows 上启用 SSH 客户端

### 1.1 检查是否已装（Win10 1809+ / Win11 通常自带）

打开 **PowerShell**（Win+X → Windows PowerShell 或 终端）：

```powershell
ssh -V
```

若显示 `OpenSSH_for_Windows_8.x` 之类，说明已装，跳到第二步。

### 1.2 没装则启用（二选一）

**方法 A：图形界面**
`设置` → `应用` → `可选功能` → `查看功能` → 勾选 **OpenSSH 客户端** → 安装。

**方法 B：PowerShell（管理员身份运行）**

```powershell
Add-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0
```

验证：

```powershell
ssh -V
```

> 💡 建议再装 **Windows Terminal**（微软商店搜 "Windows Terminal"），多标签、体验比自带控制台好很多。

---

## 二、首次连接（密码登录）

```powershell
ssh <用户名>@<麒麟IP>
```

如果不是 22 端口：

```powershell
ssh -p <端口> <用户名>@<麒麟IP>
```

**首次连接会看到指纹确认提示**：

```
The authenticity of host 'xxx (xxx)' can't be established.
ED25519 key fingerprint is SHA256:xxxxxxxx.
Are you sure you want to continue connecting (yes/no)?
```

输入 `yes` 回车，然后输入密码。**输入密码时屏幕不显示任何字符，这是正常的**，输完直接回车。

看到类似 `[yuanmugui@tra-ecs-brgf-ylj-mxxl-02 ~]$` 就成功了。

退出用 `exit`。

---

## 三、配置 SSH 密钥免密登录（推荐）

免密后不用每次敲密码，传文件也更稳。

### 3.1 生成密钥对

```powershell
ssh-keygen -t ed25519 -C "windows-to-kylin"
```

提示 `Enter file in which to save the key` 直接回车（用默认路径 `C:\Users\你的用户名\.ssh\id_ed25519`）。
提示 `Enter passphrase` 直接回车（不设密码，方便自动化；设了更安全但每次要输）。

生成两个文件：
- `id_ed25519` — **私钥，绝不能外传**
- `id_ed25519.pub` — 公钥，要放到服务器上

### 3.2 把公钥复制到麒麟

⚠️ **Windows 的 OpenSSH 不带 `ssh-copy-id`**，用下面这条命令代替。

**PowerShell：**

```powershell
type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh <用户名>@<麒麟IP> "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys"
```

**CMD（命令提示符）：**

```cmd
type %USERPROFILE%\.ssh\id_ed25519.pub | ssh <用户名>@<麒麟IP> "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys"
```

这一步会要求输入一次密码，之后就不用了。

### 3.3 验证免密

```powershell
ssh <用户名>@<麒麟IP>
```

**不再提示输入密码，直接登录成功** = 配置成功。

### 3.4 （可选）配置别名，以后只敲 4 个字母

```powershell
notepad $env:USERPROFILE\.ssh\config
```

粘贴以下内容（替换占位符），保存：

```
Host kylin
    HostName <麒麟IP>
    User <用户名>
    Port 22
    IdentityFile ~/.ssh/id_ed25519
```

之后连接只需：

```powershell
ssh kylin
```

---

## 四、文件传输（重点：传 2.4G 镜像包）

> ⚠️ **教训**：之前 9.2G 的包用 `scp` 传输，中断后留下半截坏文件（`gzip: invalid checksum`）。
> 大文件**强烈建议用方案 A（WinSCP）或方案 B（rsync）**，它们支持断点续传。

### 方案 A：WinSCP（图形界面，⭐ 最推荐）

支持拖拽、断点续传，最适合大文件。

1. **下载安装**：https://winscp.net/eng/download.php （免费开源）
2. **新建会话**：
   - 文件协议：`SFTP`
   - 主机名：`<麒麟IP>`
   - 端口号：`22`
   - 用户名：`<用户名>`
   - 密码：留空（如果配了密钥，点「高级」→「SSH」→「验证」→ 密钥文件选 `id_ed25519.ppk`）
     > 注意：WinSCP 用 `.ppk` 格式。如果只有 `id_ed25519`，用 WinSCP 自带的「工具 → 运行 PuTTYgen → Load」转换并 Save private key。
   - 点「登录」，指纹确认选「是」
3. **传输**：左侧是 Windows 本地，右侧是麒麟。把 `deepanalyze-local-2.0.26-linux-arm64.tar.gz` 从左边拖到右边目标目录。
4. **断点续传**：传输中断后，重新拖同一个文件，WinSCP 会问「续传 / 覆盖 / 跳过」→ 选**续传**。

### 方案 B：WSL + rsync（命令行，支持断点续传）

如果你装了 WSL（Windows Subsystem for Linux）：

```bash
# 在 WSL 终端里
rsync -avzP --partial \
  /mnt/d/path/to/deepanalyze-local-2.0.26-linux-arm64.tar.gz \
  <用户名>@<麒麟IP>:~/software/docker-images/deepanalyze-local-2.0.26/
```

- `-P` = 显示进度 + 保留部分传输的文件
- `--partial` = 中断后保留已传部分，**重新执行同一条命令会接着传**

没装 WSL？管理员 PowerShell 执行 `wsl --install`，重启后按提示设置。

### 方案 C：scp（简单，但断了要重头传）

```powershell
scp -P 22 "D:\software\deepanalyze-local-2.0.26-linux-arm64.tar.gz" <用户名>@<麒麟IP>:~/software/docker-images/deepanalyze-local-2.0.26/
```

> ⚠️ 注意：`scp` 用**大写 `-P`** 指定端口，`ssh` 用**小写 `-p`**，别搞混。
> 2.4G 用 scp 通常没问题，但网络不稳时中断就要重来。

---

## 五、传完必须校验（关键！）

不要传完就直接 `docker load`，**先校验**：

```bash
# 在麒麟上执行
cd ~/software/docker-images/deepanalyze-local-2.0.26/
sha256sum -c deepanalyze-local-2.0.26-linux-arm64.tar.gz.sha256
```

**期待输出**：

```
deepanalyze-local-2.0.26-linux-arm64.tar.gz: OK
```

看到 `OK` 才能继续。看到 `FAILED` 说明传坏了，删掉重传。

对比大小（本机 2.4G）：

```bash
ls -lh deepanalyze-local-2.0.26-linux-arm64.tar.gz
```

---

## 六、加载并启动镜像

校验通过后：

```bash
cd ~/software/docker-images/deepanalyze-local-2.0.26/

# 加载镜像（如果没配 docker 组，用 sudo）
sudo docker load -i deepanalyze-local-2.0.26-linux-arm64.tar.gz

# 启动容器
sudo docker run -d \
  --name deepanalyze-local \
  -p 18400:4000 \
  -p 18200:8200 \
  -p 18100:8100 \
  --add-host=host.docker.internal:host-gateway \
  --mount type=volume,source=deepanalyze-configs,target=/app/demo/chat/configs \
  deepanalyze-local:2.0.26

# 验证
sudo docker ps
curl http://127.0.0.1:18200/health
```

看到 `{"status":"ok",...}` 即成功。浏览器打开 `http://<麒麟IP>:18400`。

> 💡 `--add-host=host.docker.internal:host-gateway` 是为后续访问宿主机大模型准备的，详见《DOCKER_ACCESS_HOST_LLM_AND_ODPS.md》。

---

## 七、常见问题排查

| 错误信息 | 原因 | 解决 |
| --- | --- | --- |
| `ssh: command not found` | 没装 OpenSSH 客户端 | 回到 §1.2 安装 |
| `Connection timed out` | IP 不通 / 防火墙挡了 | 麒麟上 `sudo systemctl stop firewalld` 或放行 22 端口；确认 IP 正确 |
| `Connection refused` | SSH 服务没开或端口错 | 麒麟上 `sudo systemctl start sshd`；确认端口 |
| `Permission denied (publickey)` | 公钥没配对 | 重做 §3.2；检查麒麟上 `~/.ssh/authorized_keys` 权限是 600 |
| `Permission denied (password)` | 密码错，或 SSH 禁用了密码登录 | 确认密码；或检查 `/etc/ssh/sshd_config` 里 `PasswordAuthentication yes` |
| 传大文件中断后文件损坏 | scp 不支持续传 | 删掉坏文件，换 WinSCP / rsync（§4 方案 A/B） |
| `docker load` 报 `gzip: invalid checksum` | 文件传坏了 | 重新传输并 `sha256sum -c` 校验 |
| Windows 提示 `WARNING: UNPROTECTED PRIVATE KEY FILE` | 私钥权限太开放 | 私钥右键 → 属性 → 安全 → 高级 → 禁用继承 → 只保留当前用户 |

---

## 八、速查表

```powershell
# === Windows 端（PowerShell）===
ssh -V                                   # 检查 SSH 客户端
ssh-keygen -t ed25519 -C "windows-to-kylin"   # 生成密钥
type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh <用户名>@<麒麟IP> "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys"   # 传公钥
ssh <用户名>@<麒麟IP>                     # 连接
ssh kylin                                # 用别名连接（配了 config 后）
scp -P 22 "D:\xxx.tar.gz" <用户名>@<麒麟IP>:~/   # 传文件
```

```bash
# === 麒麟端 ===
ip addr                                  # 查本机 IP
sudo systemctl status sshd               # 查 SSH 服务
sudo systemctl start sshd                # 启 SSH
sha256sum -c deepanalyze-local-2.0.26-linux-arm64.tar.gz.sha256   # 校验包
sudo docker load -i deepanalyze-local-2.0.26-linux-arm64.tar.gz   # 加载镜像
curl http://127.0.0.1:18200/health       # 健康检查
```
