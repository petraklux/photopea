# Photopea Docker（字体精简版）

基于 GitFlic 上游 Photopea 项目构建静态网站镜像，在构建阶段更新字体资源并按 `filter_fonts.py` 规则精简字体，最终通过容器内 Python HTTP Server 提供网页。

## 项目结构

```text
.
├── .github/workflows/build.yml
├── Dockerfile
├── filter_fonts.py
├── build-info.json
├── version.txt
├── .dockerignore
└── README.md
```

## 1. GitHub 仓库准备

将本目录内容提交到 GitHub 仓库的 `main` 分支。工作流必须位于 `.github/workflows/build.yml`。

在 GitHub 仓库 Settings → Secrets and variables → Actions 中添加：

- `DOCKERHUB_USERNAME`：Docker Hub 用户名（默认目标仓库为 `ramuses/photopea`）。
- `DOCKERHUB_TOKEN`：Docker Hub Access Token，不要填写账户登录密码。

如果使用其他 Docker Hub 用户名，工作流会按该用户名推送到 `<用户名>/photopea`。

## 2. 自动构建与发布

修改 `version.txt`，例如：

```text
1.0.1
```

推送到 `main` 后自动构建 `linux/amd64` 和 `linux/arm64`，并发布：

- `ramuses/photopea:latest`
- `ramuses/photopea:1.0.1`

也可以在 GitHub → Actions → Build Photopea Docker Image → Run workflow 手动触发。

每次成功构建会生成 `build-info.json`、`build-record.md` 和 `release-notes.md`，作为 GitHub Actions Artifact 保存 90 天；同时尝试创建对应的 GitHub Release（`v版本号`）。



也可以直接使用 Docker：

```bash
docker run -d \
  --name photopea \
  --restart unless-stopped \
  -p 8887:8887 \
  ramuses/photopea:latest
```

浏览器访问：`http://服务器IP:8887`

查看日志：

```bash
docker logs -f photopea
```
\
