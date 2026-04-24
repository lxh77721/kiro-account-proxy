# Kiro Proxy 管理增强版

这是一个面向 Kiro 凭证代理、账号管理与批量注册场景的增强版本项目。

## 项目说明

本项目基于原项目二次开发，保留原有代理能力，并针对实际使用场景补充了更多管理与注册相关功能。

- 原项目： [petehsu/KiroProxy](https://github.com/petehsu/KiroProxy)
- 当前版本定位：在原项目基础上做界面、账号管理、批量注册、日志控制台和部署体验增强

## 当前增强内容

- 管理后台风格的 Web UI
- 更紧凑的账号卡片与分页展示
- 注册、登录、扫描、手动添加等操作改为弹窗交互
- Kiro 批量注册
- 注册控制台默认显示
- 注册日志增量输出
- 支持手动停止注册任务
- 控制台支持关闭自动跟随，便于查看历史日志
- 批量注册支持代理池轮换
- 注册时输出代理信息与代理地区探测结果

## 适用场景

- 将 Kiro 能力以代理方式接入现有客户端或工具链
- 管理多个账号并轮换使用
- 批量注册测试账号
- 在服务器或 Docker 环境中部署统一入口

## 快速启动

### 本地运行

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
py -3 run.py --no-ui
```

启动后默认访问：

```text
http://127.0.0.1:8080
```

### Docker 部署

```bash
docker build -t kiro-proxy .
docker run -d -p 8080:8080 \
  -e KIRO_PROXY_TOKEN_DIR=/data/tokens \
  -v /your/local/data:/data \
  kiro-proxy
```

如果部署环境提示 token 目录不可写，请显式设置：

```text
KIRO_PROXY_TOKEN_DIR=/data/tokens
```

## 批量注册说明

- 批量注册依赖自动邮箱服务
- 注册代理为必填项
- 批量注册支持多代理输入
- 多个代理可按换行或逗号分隔
- 系统会按任务轮换代理，并在日志中输出代理与地区信息

## 目录结构

```text
kiro_proxy/
├─ auth/              注册、登录、邮箱与授权流程
├─ core/              账号、状态、调度、统计等核心能力
├─ credential/        凭证解析与刷新
├─ handlers/          FastAPI 管理接口
├─ providers/         各协议请求适配
├─ web/               Web UI 与前端页面
└─ main.py            应用入口
```

## 声明

- 本项目为基于原项目的二次开发版本
- 原项目版权与历史贡献归原作者及原仓库贡献者所有
- 如需了解原始能力、基础实现与历史版本，请访问原项目仓库：
  [https://github.com/petehsu/KiroProxy](https://github.com/petehsu/KiroProxy)
