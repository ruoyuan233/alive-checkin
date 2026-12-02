# 死了吗您内 · Alive CheckIn

一个简单的存活签到系统。平时点一下「立即签到」，超过设定时间还没有新的签到，就给预先设置的联系人发一封提醒邮件。

## 怎么用

1. 在签到簿注册或登录账号，然后完成第一次签到。光登录不会开始计时。
2. 在「提醒设置」填写收件邮箱和超时时间。默认是 72 小时，每次签到都会重新计时。
3. 点击「自定义邮件」，编辑主题、正文和附件。主题或正文留空时会使用默认内容，默认正文包含最近签到时间和超时信息。
4. 点击「保存邮件内容」。附件最多保存 5 个，合计 10 MiB。勾选已有附件旁的「移除」并保存即可删除附件。

每个账号有自己的签到记录、计时、提醒邮箱和附件。管理页和快捷签到页共享登录状态。后台默认每 10 分钟检查一次，也可以在页面手动点击「检查并通知」。同一次超时签到成功发送一封提醒后会记录发送结果，发送失败则留待下次检查重试。

## 本地运行

项目使用 FastAPI、Jinja2 和 SQLite，环境文件使用 Python 3.12。

```bash
git clone https://github.com/ruoyuan233/alive-checkin.git
cd alive-checkin
conda env create -f environment.yml
conda activate Alive_Checkin_env
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

已有 Python 3.12 环境时，也可以用 `python -m pip install -r requirements.txt` 安装依赖。

- [管理页](http://127.0.0.1:8000/)
- [快捷签到页](http://127.0.0.1:8000/checkin_page)
- [接口文档](http://127.0.0.1:8000/docs)

### 配置邮件

在项目目录创建 `.env`，把示例值换成自己的配置。只预览页面时可以先跳过 SMTP 设置，并设 `ENABLE_AUTO_SCAN=0` 关闭后台检查。

```dotenv
QQ_SMTP_USER=your_email@qq.com
QQ_SMTP_PASS=your_smtp_authorization_code
QQ_SMTP_HOST=smtp.qq.com
DB_URL=sqlite:///./checkin.db
SCAN_INTERVAL_SECONDS=600
ENABLE_AUTO_SCAN=1
```

`QQ_SMTP_PASS` 填邮箱的 SMTP 授权码。配置正确后，可运行 `python tst_smtp.py` 向配置的邮箱发送一封真实测试邮件。`.env` 和 SQLite 数据库存放在私有目录。

## VPS 部署

可以用 systemd 运行 Uvicorn，并由 Nginx 对外提供 HTTPS。下面以 Ubuntu 部署到 `/alive-checkin/` 为例，替换用户名、项目目录和 Python 的实际路径。

```ini
[Unit]
Description=Alive CheckIn
After=network.target

[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/alive-checkin
EnvironmentFile=/home/ubuntu/alive-checkin/.env
ExecStart=/home/ubuntu/miniconda3/envs/Alive_Checkin_env/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000 --root-path /alive-checkin --proxy-headers --forwarded-allow-ips 127.0.0.1
Restart=on-failure
UMask=0077

[Install]
WantedBy=multi-user.target
```

将单元保存为 `/etc/systemd/system/alive-checkin.service`，然后运行 `sudo systemctl daemon-reload` 和 `sudo systemctl enable --now alive-checkin`。在 Nginx 的 HTTPS 站点内添加以下位置，并在 `sudo nginx -t` 通过后重载 Nginx。

```nginx
location = /alive-checkin {
    return 308 /alive-checkin/$is_args$args;
}

location ^~ /alive-checkin/ {
    client_max_body_size 12m;
    proxy_pass http://127.0.0.1:8000/;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

`12m` 给 multipart 表单留出空间，程序仍按 5 个附件和合计 10 MiB 检查。部署在域名根路径时，可省略 Uvicorn 的 `--root-path`，并将 Nginx 代理配到 `/`。

### 从已有版本升级

- 已经使用账号版时，先备份应用和 SQLite，保留 `.env` 与原 `DB_URL`。用服务实际使用的 Python 安装 `python-multipart`，部署新代码后重启服务。应用启动时会在原库中创建提醒邮件和附件表。
- 仍在使用早期的 API Key 版时，先备份旧数据库，再为账号版使用新的 SQLite 文件。旧版签到记录不会自动归属到新账号。

## API 与测试

受保护的接口使用账号会话 Cookie。写操作需要请求头 `X-Requested-With: AliveCheckin`。

| 接口 | 用途 |
| --- | --- |
| `POST /auth/register`、`POST /auth/login` | 注册或登录 |
| `GET /auth/me`、`POST /auth/logout` | 查看会话或注销 |
| `POST /checkin`、`GET /status` | 签到或读取计时状态 |
| `GET /settings` | 读取提醒设置，包括 `email_subject`、`email_body` 和 `attachments` |
| `POST /settings` | 使用 JSON 保存提醒邮箱和超时时间 |
| `PUT /settings` | 使用 multipart 更新邮件内容、添加附件或按 ID 移除附件 |
| `POST /scan_and_notify` | 立即检查当前账号是否超时 |

`PUT /settings` 的 `settings` 表单字段是 JSON 对象，包含 `email_subject`、`email_body` 和可选的 `remove_attachment_ids`。新增文件以重复的 `attachments` 字段提交。只更新邮件内容时，原有的提醒邮箱和超时时间会保留。

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

测试使用临时 SQLite 和模拟 SMTP，覆盖账号隔离、附件上限、邮件内容和发送失败重试。
