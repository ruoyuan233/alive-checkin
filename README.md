# 死了吗您内

## 多账号与独立计时

- 点击「登录 / 注册」自助创建账号，用户名支持 3–32 个中文、字母、数字、下划线、点或短横线，密码为 8–128 个字符。
- 注册和登录不会自动签到。完成第一次签到后开始计时，每次签到只重置自己的计时。
- 每个账号独立保存最近签到、提醒邮箱、超时时间和通知记录。管理页与快捷签到页共享登录状态，页面显示每秒更新的剩余时间。
- 登录使用 HttpOnly Cookie；生产 HTTPS 会话自动设置 Secure，Cookie 路径适配 `/alive-checkin/`。会话有效期为 14 天，退出登录立即撤销。
- 仅支持账号登录。

### 仅账号登录

本版本只支持用户名、密码与登录会话，已移除旧密钥认证、绑定入口和兼容逻辑。受保护接口必须先登录账号。

从旧密钥模式切换时，先停止服务并备份旧 SQLite，再初始化全新的账号数据库。保留 `.env` 中的 SMTP 配置与 `DB_URL`；不再需要全局登录密钥。正常启动和后续更新不会自动清空账号数据。

回滚时应先停止服务并另存当前数据库，再恢复对应的代码、数据库和配置快照。

### 账号接口与开发测试

账号接口为 `POST /auth/register`、`POST /auth/login`、`POST /auth/logout` 和 `GET /auth/me`。浏览器请求使用同源 Cookie，所有写请求附加 `X-Requested-With: AliveCheckin`，注册和登录发送 JSON。`/status`、`/checkin`、`/settings`、`/scan_and_notify` 由当前登录账号决定数据范围，不接受前端指定其他用户。

运行 `python -m pip install -r requirements-dev.txt` 后执行 `python -m pytest -q`。测试使用临时 SQLite，并模拟 SMTP，覆盖账号隔离、独立计时、通知去重与失败重试、旧密钥失效、会话过期与注销、跨站请求限制。设置 `ENABLE_AUTO_SCAN=0` 可在本地预览时停用后台扫描；正式运行保持默认值 `1`。

提醒仍使用服务器原有 SMTP 配置。密码使用独立随机盐和 PBKDF2-SHA256（600,000 轮），会话数据库仅保存令牌摘要；账号接口有单进程、按来源 IP 的尝试频率限制。

一个简单的存活签到系统。

用户需要定期进行签到；如果超过设定时间仍未签到，系统会自动向预设联系人发送邮件提醒。

（最初版本尝试使用 Twilio 进行短信通知，但经实践以及20美元损失后发现国内运营商对部分境外短信存在拦截，最终改为邮箱提醒方案。）

## 功能

- 定期签到
- 查询最近一次签到状态
- 自定义提醒邮箱
- 自定义超时时间
- 超时后自动发送邮件提醒
- 提供适合手机使用的快捷签到页面

## 技术栈

- FastAPI
- SQLAlchemy
- SQLite
- Jinja2
- JavaScript
- CSS

## 项目结构

```text
alive-checkin/
├─ main.py
├─ requirements.txt
├─ environment.yml
├─ README.md
├─ .gitignore
├─ .env
├─ tst_smtp.py
├─ static/
│  ├─ app.js
│  └─ style.css
└─ templates/
   ├─ index.html
   └─ checkin.html
```

---

# VPS 部署（systemd）

推荐使用 `systemd` 托管服务，而不是直接后台运行 `uvicorn`。

下面示例基于 Ubuntu。服务器和本地开发统一使用 Conda 环境 `Alive_Checkin_env`，避免不同机器上的 Python / venv / pip 版本不一致。

建议使用 Python 3.11 或 3.12。不要在服务器上使用过新的预览/非主流 Python 版本，否则 `pydantic-core` 等二进制依赖可能出现兼容问题。

## 1. 克隆项目

```bash
git clone git@github.com:ruoyuan233/alive-checkin.git
cd alive-checkin
```

## 2. 安装 Conda

服务器上需要先安装 Miniconda 或 Anaconda。安装完成后，确认 `conda` 可用：

```bash
conda --version
```

如果当前 shell 还不能直接使用 `conda`，先加载 Conda：

```bash
source ~/miniconda3/etc/profile.d/conda.sh
```

如果你的 Conda 安装在其他路径，需要把 `~/miniconda3` 换成实际路径。

## 3. 创建 Conda 环境

```bash
conda env create -f environment.yml
conda activate Alive_Checkin_env
```

如果环境已经存在，需要按 `environment.yml` 更新：

```bash
conda env update -f environment.yml --prune
conda activate Alive_Checkin_env
```

确认当前使用的是 Conda 环境里的 Python：

```bash
which python
python --version
python -c "import fastapi, pydantic_core; print('deps ok')"
```

`which python` 应该指向 Conda 的 `Alive_Checkin_env` 环境。

## 4. 配置 `.env`

在项目根目录创建 `.env` 文件：

```env
QQ_SMTP_USER=your_email@qq.com
QQ_SMTP_PASS=your_smtp_authorization_code
QQ_SMTP_HOST=smtp.qq.com

SCAN_INTERVAL_SECONDS=600

DB_URL=sqlite:///./checkin.db
```

说明：

- `QQ_SMTP_PASS` 不是 QQ 邮箱密码，而是 SMTP 授权码
- 可在 QQ 邮箱 → 设置 → 账户 → POP3/SMTP服务 中开启获取
- 修改 `.env` 后需要重启服务：`sudo systemctl restart alive-checkin`

## 5. 测试 SMTP

```bash
python tst_smtp.py
```

如果 SMTP 测试失败，先检查服务器安全组、防火墙、云服务商是否允许访问 `smtp.qq.com:465` / `587`。

## 6. 测试运行

```bash
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

如果能正常访问：

```text
http://服务器公网IP:8000
```

说明项目运行正常。

测试完成后按 `Ctrl+C` 停止前台进程，再交给 systemd 托管。

## 7. 创建 systemd 服务

创建服务文件：

```bash
sudo nano /etc/systemd/system/alive-checkin.service
```

写入：

```ini
[Unit]
Description=Alive CheckIn FastAPI Service
After=network.target

[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/alive-checkin
EnvironmentFile=/home/ubuntu/alive-checkin/.env

ExecStart=/home/ubuntu/miniconda3/envs/Alive_Checkin_env/bin/python -m uvicorn main:app --host 0.0.0.0 --port 8000

Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

如果你的用户名、项目路径或 Conda 安装路径不同，需要同步修改上述路径。重点检查：

- `WorkingDirectory`
- `EnvironmentFile`
- `ExecStart` 里的 Conda 环境 Python 路径

## 8. 启动服务

```bash
sudo systemctl daemon-reload

sudo systemctl enable alive-checkin
sudo systemctl start alive-checkin

sudo systemctl status alive-checkin
```

## 9. 常用命令

```bash
# 重启服务
sudo systemctl restart alive-checkin

# 停止服务
sudo systemctl stop alive-checkin

# 查看实时日志
sudo journalctl -u alive-checkin -f
```

---

# 本地运行

本地开发推荐使用 Conda，避免 Windows 下多个 Python / venv / base 环境混用导致依赖不一致。

## 1. 克隆项目

```bash
git clone https://github.com/ruoyuan233/alive-checkin.git
cd alive-checkin
```

## 2. 创建 Conda 环境

```powershell
conda env create -f environment.yml
conda activate Alive_Checkin_env
```

如果环境已经存在，需要按 `environment.yml` 更新：

```powershell
conda env update -f environment.yml --prune
conda activate Alive_Checkin_env
```

确认当前使用的是 Conda 环境里的 Python：

```powershell
where.exe python
python --version
python -c "import fastapi, pydantic_core; print('deps ok')"
```

`where.exe python` 的第一行应该指向 Conda 的 `Alive_Checkin_env` 环境，而不是项目里的 `.venv` 或系统 Python。

## 3. 配置环境变量

在项目根目录创建 `.env` 文件：

```env
QQ_SMTP_USER=your_email@qq.com
QQ_SMTP_PASS=your_smtp_authorization_code
QQ_SMTP_HOST=smtp.qq.com

SCAN_INTERVAL_SECONDS=600

DB_URL=sqlite:///./checkin.db
```

修改 `.env` 后需要重启服务，运行中的进程不会自动重新读取这些变量。

## 4. 测试 QQ 邮箱 SMTP

先确认本机能连接 QQ SMTP 端口：

```powershell
Test-NetConnection smtp.qq.com -Port 465
Test-NetConnection smtp.qq.com -Port 587
```

如果 `TcpTestSucceeded` 为 `True`，再测试 Python 是否能实际发送邮件：

```powershell
python .\tst_smtp.py
```

如果端口连通但 Python 报 `WinError 10013`，通常是 Windows 防火墙、安全软件、代理或 VPN 阻止当前 Python 解释器联网。请允许 Conda 环境中的 `python.exe` 访问网络，或用管理员 PowerShell 重试。

如果报 SMTP 认证失败，才优先检查 `QQ_SMTP_USER` 和 `QQ_SMTP_PASS`。`QQ_SMTP_PASS` 是 QQ 邮箱 SMTP 授权码，不是登录密码。

## 5. 启动项目

```powershell
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

启动后默认访问：

- 管理页面：`http://127.0.0.1:8000/`
- 快捷签到页：`http://127.0.0.1:8000/checkin_page`
- API 文档：`http://127.0.0.1:8000/docs`

---

# 接口

## `POST /checkin`

执行一次签到。

## `GET /status`

查看当前状态。

## `GET /settings`

获取当前设置。

## `POST /settings`

修改提醒邮箱和超时时间。

## `POST /scan_and_notify`

立即执行一次超时检查。

浏览器登录后自动携带同源 Cookie。写操作附加 `X-Requested-With: AliveCheckin`。未登录请求返回 HTTP 401。

---

# 注意事项

- 不要将 `.env`、`checkin.db`、`.venv/` 上传到 GitHub
- 本地推荐使用 Conda 环境 `Alive_Checkin_env`，不要同时混用 `(.venv)` 和 `(base)`
- 项目默认使用 SQLite，适合个人或轻量部署
- 若直接暴露 Uvicorn，需要在云服务器安全组中开放 8000 端口
- 如果使用 Nginx 反向代理，推荐仅开放 80 / 443 端口
- 每个账号的每次签到只会成功发送一次超时提醒。邮件发送失败时会在后续扫描中重试，不影响其他账号的检查。

---

# 项目定位

这是一个小型个人项目，也是一个简单的 Dead Man's Switch 实现。

它的目标不是做复杂的平台，而是用尽可能直接的方式解决：

> “定时确认状态，超时自动提醒。”
