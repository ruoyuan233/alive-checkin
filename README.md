# 死了吗您内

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
API_KEY=your_api_key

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
API_KEY=your_api_key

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

PowerShell 示例：

```powershell
$apiKey = "your_api_key"
Invoke-WebRequest -UseBasicParsing -Method Post http://127.0.0.1:8000/scan_and_notify -Headers @{ "X-API-Key" = $apiKey }
```

---

# API Key

部分接口需要在请求头中携带：

```text
X-API-Key: your_api_key
```

---

# 注意事项

- 不要将 `.env`、`checkin.db`、`.venv/` 上传到 GitHub
- 本地推荐使用 Conda 环境 `Alive_Checkin_env`，不要同时混用 `(.venv)` 和 `(base)`
- 项目默认使用 SQLite，适合个人或轻量部署
- 若直接暴露 Uvicorn，需要在云服务器安全组中开放 8000 端口
- 如果使用 Nginx 反向代理，推荐仅开放 80 / 443 端口
- 当前版本每次签到只会触发一次超时提醒。如果某次提醒发送失败但已经写入通知记录，修复 SMTP 后需要重新签到再测试，或者清理对应的 `notifications` 记录。

---

# 项目定位

这是一个小型个人项目，也是一个简单的 Dead Man's Switch 实现。

它的目标不是做复杂的平台，而是用尽可能直接的方式解决：

> “定时确认状态，超时自动提醒。”
