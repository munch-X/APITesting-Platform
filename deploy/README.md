# deploy · 部署专区

本目录集中存放**与部署相关的一切**，与业务代码（`backend/`、`frontend/`、`mitm_addon/`）和产品文档（`docs/`）物理分离。

## 目录内容

| 路径 | 说明 |
| --- | --- |
| `scripts/install.sh` | tar.gz 部署包一键安装（生成 `.env` → 装依赖 → 迁移 → 启动） |
| `scripts/serve.sh` | 前台运行，供 systemd / 容器托管 |
| `scripts/start-server.sh` / `stop-server.sh` | 后台启停 |
| `scripts/build-package.sh` | 白名单打包，版本号读自 `backend/VERSION.txt` |
| `scripts/dev-start.sh` / `dev-status.sh` / `dev-stop.sh` | 本地开发一键起停与探活 |
| `docs/installation-guide.md` | 面向操作者的安装操作手册（含验证、运维、排障） |
| `docs/deployment.md` | 部署架构、验收细节与运维命令 |
| `requirements.txt` | Python 依赖清单（Dockerfile / install.sh / CI 共用同一位置） |
| `docker-compose.yml` | PostgreSQL + 后端 + 前端编排 |
| `release/` | 打包产物（`.tar.gz` + `SHA256SUMS.txt`），已被 `.gitignore` 忽略 |

## 常用命令（在仓库根目录执行）

```bash
# 本地开发
./deploy/scripts/dev-start.sh
./deploy/scripts/dev-status.sh
./deploy/scripts/dev-stop.sh

# 生成交付包 deploy/release/APITesting-Platform v1.0.0.tar.gz
./deploy/scripts/build-package.sh
./deploy/scripts/build-package.sh --skip-frontend   # 前端源码未变时复用 dist

# Docker Compose（需先在根目录 .env 配置密钥）
docker compose -f deploy/docker-compose.yml config --quiet
docker compose -f deploy/docker-compose.yml up -d --build
```

> 脚本会按自身位置自动判定根目录：源码树位于 `deploy/scripts`（上溯两级到仓库根），部署包内位于 `scripts`（上溯一级到包目录），因此同一份脚本在两种布局下都能直接运行。

## 部署包内的路径差异

`build-package.sh` 会把 `deploy/scripts/` 下的四个运维脚本复制到包内 `scripts/`，把 `deploy/docs/` 的两份手册复制到包内 `docs/`。因此：

- 在**仓库**里操作，命令是 `./deploy/scripts/install.sh`；
- 在**解压后的部署包**里操作，命令是 `./scripts/install.sh`（手册中的命令均按此语境书写）。

完整步骤见 [安装操作手册](docs/installation-guide.md)，仓库首页说明见 [README](../README.md)。
