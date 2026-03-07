# 死了吗您内

一个简单的存活签到系统。

用户需要定期点击签到按钮；如果超过设定时间仍未签到，系统会使用预留qq邮箱自动向预设联系人发送邮件提醒。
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

### 3. 启动项目

```bash
uvicorn main:app --reload
```

启动后可访问：

- 管理页面：`http://127.0.0.1:8000/`
- 快捷签到页：`http://127.0.0.1:8000/checkin_page`
- API 文档：`http://127.0.0.1:8000/docs`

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