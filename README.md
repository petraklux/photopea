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

## 3. 本地构建

在项目根目录执行：

```bash
docker build -t ramuses/photopea:local .
```

本地构建使用仓库内的默认 `build-info.json`。若要固定上游分支或标签，可传入：

```bash
docker build \
  --build-arg PHOTOPEA_REF=<上游分支或标签> \
  -t ramuses/photopea:local .
```

默认不固定上游分支，构建时克隆上游默认分支最新提交。构建日志及网页目录中的 `photopea-upstream-commit.txt` 会记录实际上游提交。

## 4. 运行容器

推荐使用 Compose：

```bash
docker compose up -d
```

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

更新镜像：

```bash
docker pull ramuses/photopea:latest
docker stop photopea
docker rm photopea
docker run -d --name photopea --restart unless-stopped -p 8887:8887 ramuses/photopea:latest
```

## 5. 字体筛选脚本

`filter_fonts.py` 默认是预览模式，不修改文件：

```bash
python3 filter_fonts.py
```

确认后才执行实际修改和删除：

```bash
python3 filter_fonts.py --apply
```

仅更新字体索引、不删除字体文件：

```bash
python3 filter_fonts.py --apply --keep-files
```

Docker 构建时使用 `--apply --yes` 自动执行。数据库在首次修改前会创建 `.js.bak` 备份。

字体筛选依赖字体家族名、文件路径和关键词规则，是启发式筛选，不保证按字体内部 Unicode 字符覆盖范围精确分类。建议先在上游资源更新后单独运行预览并检查候选删除清单，再用于正式构建。

## 6. 重要说明

- 本镜像使用 Python `http.server` 提供静态文件，适合个人自托管和轻量使用。公网部署建议在前方配置 Nginx/Caddy、HTTPS 和访问控制。
- `EXPOSE 8887` 只是镜像端口声明，运行时仍需 `-p 8887:8887` 映射端口。
- 上游 Photopea 项目和资源可能变化；建议通过 `PHOTOPEA_REF` 固定经过验证的上游分支、标签或提交，并记录构建时的上游 commit。
- 本项目不包含 Photopea 上游源码；构建时从配置的 GitFlic 仓库克隆。请自行确认上游项目及相关资源的许可和使用条件。
- 工作流的 GitHub Release 使用 `v版本号` 标签。每次发布请递增 `version.txt`，避免复用已发布版本号。
