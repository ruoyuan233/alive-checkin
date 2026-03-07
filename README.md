# 死了吗您内

一个简单的存活签到系统。

用户需要定期点击签到按钮，如果超过设定时间没有签到，系统会自动发送邮件提醒联系人。

## 技术栈

- FastAPI
- SQLAlchemy
- SQLite
- Email Notification

## 运行

安装依赖：

pip install -r requirements.txt

启动：

uvicorn main:app --reload