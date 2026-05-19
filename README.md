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
├─ README.md
├─ .gitignore
├─ .env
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

下面示例基于 Ubuntu。

## 1. 克隆项目

```bash
git clone git@github.com:ruoyuan233/alive-checkin.git
cd alive-checkin
```

## 2. 创建虚拟环境并安装依赖

```bash
python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
```

## 3. 配置 `.env`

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

## 4. 测试运行

```bash
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

如果能正常访问：

```text
http://服务器公网IP:8000
```

说明项目运行正常。

## 5. 创建 systemd 服务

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

ExecStart=/home/ubuntu/alive-checkin/.venv/bin/python -m uvicorn main:app --host 0.0.0.0 --port 8000

Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

如果你的用户名或项目路径不同，需要同步修改上述路径。

## 6. 启动服务

```bash
sudo systemctl daemon-reload

sudo systemctl enable alive-checkin
sudo systemctl start alive-checkin

sudo systemctl status alive-checkin
```

## 7. 常用命令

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

## 1. 克隆项目

```bash
git clone https://github.com/ruoyuan233/alive-checkin.git
cd alive-checkin
```

## 2. 创建虚拟环境

```bash
python3 -m venv .venv
source .venv/bin/activate
```

## 3. 安装依赖

```bash
pip install -r requirements.txt
```

## 4. 配置环境变量

在项目根目录创建 `.env` 文件：

```env
API_KEY=your_api_key

QQ_SMTP_USER=your_email@qq.com
QQ_SMTP_PASS=your_smtp_authorization_code
QQ_SMTP_HOST=smtp.qq.com

SCAN_INTERVAL_SECONDS=600

DB_URL=sqlite:///./checkin.db
```

## 5. 启动项目

```bash
uvicorn main:app --reload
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

---

# API Key

部分接口需要在请求头中携带：

```text
X-API-Key: your_api_key
```

---

# 注意事项

- 不要将 `.env`、`checkin.db`、`.venv/` 上传到 GitHub
- 项目默认使用 SQLite，适合个人或轻量部署
- 若直接暴露 Uvicorn，需要在云服务器安全组中开放 8000 端口
- 如果使用 Nginx 反向代理，推荐仅开放 80 / 443 端口

---

# 项目定位

这是一个小型个人项目，也是一个简单的 Dead Man's Switch 实现。

它的目标不是做复杂的平台，而是用尽可能直接的方式解决：

> “定时确认状态，超时自动提醒。”