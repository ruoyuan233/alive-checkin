# 死了吗您内

一个简单的存活签到系统。

用户需要定期点击签到按钮；如果超过设定时间仍未签到，系统会使用邮箱自动向预设联系人发送邮件提醒。
（其实本来初版是利用twilio平台进行短信通知，但是经实践以及二十美元的经济损失后发现联通会拦截美国手机号发送的短信）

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
├─ static/
│  ├─ app.js
│  └─ style.css
└─ templates/
   ├─ index.html
   └─ checkin.html
```

## 本地运行

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置环境变量

在项目根目录创建 `.env` 文件，示例：

```env
API_KEY=your_api_key
QQ_SMTP_USER=your_email@qq.com
QQ_SMTP_PASS=your_smtp_authorization_code
QQ_SMTP_HOST=smtp.qq.com
SCAN_INTERVAL_SECONDS=600
DB_URL=sqlite:///./checkin.db
```

### 3. 本地开发启动

```bash
uvicorn main:app --reload
```

启动后可访问：

- 管理页面：`http://127.0.0.1:8000/`
- 快捷签到页：`http://127.0.0.1:8000/checkin_page`
- API 文档：`http://127.0.0.1:8000/docs`

## VPS 部署（systemd）

VPS 上建议用 `systemd` 托管服务，而不是直接运行 `uvicorn --reload`。`--reload` 适合本地开发，线上部署应使用普通 `uvicorn` 命令，并交给 `systemd` 负责后台运行、失败重启和开机自启。

下面示例假设项目目录是 `/opt/alive-checkin`，虚拟环境目录是 `/opt/alive-checkin/venv`。如果你的实际目录不同，把命令里的路径替换成自己的路径即可。

### 1. 安装依赖

```bash
cd /opt/alive-checkin
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. 配置环境变量

在项目目录创建 `.env` 文件：

```env
API_KEY=your_api_key
QQ_SMTP_USER=your_email@qq.com
QQ_SMTP_PASS=your_smtp_authorization_code
QQ_SMTP_HOST=smtp.qq.com
SCAN_INTERVAL_SECONDS=600
DB_URL=sqlite:///./checkin.db
```

### 3. 创建 systemd 服务

创建服务文件：

```bash
sudo nano /etc/systemd/system/alive-checkin.service
```

写入以下内容：

```ini
[Unit]
Description=Alive CheckIn FastAPI Service
After=network.target

[Service]
User=root
WorkingDirectory=/opt/alive-checkin
EnvironmentFile=/opt/alive-checkin/.env
ExecStart=/opt/alive-checkin/venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

如果你不想用 `root` 运行服务，把 `User=root` 改成实际部署用户，并确保该用户能读写项目目录和 `checkin.db`。

### 4. 启动并设置开机自启

```bash
sudo systemctl daemon-reload
sudo systemctl enable alive-checkin
sudo systemctl start alive-checkin
sudo systemctl status alive-checkin
```

### 5. 常用管理命令

```bash
# 重启服务
sudo systemctl restart alive-checkin

# 停止服务
sudo systemctl stop alive-checkin

# 禁止开机自启
sudo systemctl disable alive-checkin

# 查看实时日志
sudo journalctl -u alive-checkin -f
```

如果前面还有 Nginx 反向代理，修改 Nginx 配置后可以运行：

```bash
sudo nginx -t
sudo systemctl restart nginx
```

## 主要接口

- `POST /checkin`：执行一次签到
- `GET /status`：查看当前状态
- `GET /settings`：获取当前设置
- `POST /settings`：修改提醒邮箱和超时时间
- `POST /scan_and_notify`：立即执行一次超时检查并尝试发送提醒

需要在请求头中携带：

```text
X-API-Key: your_api_key
```

## 使用说明

1. 先在设置页面填写提醒邮箱和超时时间
2. 之后按设定频率进行签到
3. 系统会自动定时检查最后一次签到时间
4. 如果超过设定时长未签到，会自动发送提醒邮件

## 注意事项

- 不要将 `.env`、`checkin.db`、`venv/` 上传到 GitHub
- `QQ_SMTP_PASS` 不是邮箱登录密码，而是 SMTP 授权码
- 当前项目默认使用 SQLite，适合个人使用和轻量部署

## 项目定位

这是一个小型个人项目，也是一个简单的 Dead Man's Switch 实现。  
它的目标不是做复杂的平台，而是用尽可能直接的方式解决“定时确认状态、超时自动提醒”这个问题。
