# Photopea Docker（字体精简版）

基于 GitFlic 上游 Photopea 项目构建静态网站镜像，在构建阶段先更新 Photopea 主资源和字体索引，再筛选字体索引，仅并行下载保留的字体，最终通过容器内 Python HTTP Server 提供网页。

## 项目结构

```text
.
├── .github/workflows/build.yml
├── Dockerfile
├── filter_fonts.py
├── download_fonts.py
├── build-info.json
├── version.txt
├── .dockerignore
└── README.md
```

## 1. GitHub 仓库准备

将本目录内容提交到 GitHub 仓库的 `main` 分支。工作流必须位于 `.github/workflows/build.yml`。

在 GitHub 仓库 Settings → Secrets and variables → Actions 中添加：

- `DOCKERHUB_USERNAME`：设置为 `petraklux`（Docker Hub 用户名）。
- `DOCKERHUB_TOKEN`：Docker Hub Access Token，不要填写账户登录密码。

工作流会推送到 `petraklux/photopea`。

## 2. 自动构建与发布

修改 `version.txt`，例如：

```text
1.0.2
```

推送到 `main` 后自动构建 `linux/amd64` 和 `linux/arm64`，并发布：

- `petraklux/photopea:latest`
- `petraklux/photopea:1.0.2`

也可以在 GitHub → Actions → Build Photopea Docker Image → Run workflow 手动触发。

每次成功构建会生成 `build-info.json`、`build-record.md` 和 `release-notes.md`，作为 GitHub Actions Artifact 保存 90 天；同时尝试创建对应的 GitHub Release（`v版本号`）。

## 3. 本地构建

在项目根目录执行：

```bash
docker build -t petraklux/photopea:local .
```

本地构建使用仓库内的默认 `build-info.json`。若要固定上游分支或标签，可传入：

```bash
docker build \
  --build-arg PHOTOPEA_REF=<上游分支或标签> \
  -t petraklux/photopea:local .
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
  petraklux/photopea:latest
```

浏览器访问：`http://服务器IP:8887`

查看日志：

```bash
docker logs -f photopea
```

更新镜像：

```bash
docker pull petraklux/photopea:latest
docker stop photopea
docker rm photopea
docker run -d --name photopea --restart unless-stopped -p 8887:8887 petraklux/photopea:latest
```

## 5. 字体筛选与并行下载

构建阶段采用“先筛选、后下载”的顺序：

1. `Updater.py` 不带 `--fonts` 运行，只更新 Photopea 主资源和字体索引，不触发全量字体下载。
2. `filter_fonts.py` 解析 `code/dbs/DBS*.js` 中的 `FNTS.list`，只按常用英文及中文字体白名单改写字体索引，并输出待下载 URL 清单。
3. `download_fonts.py` 读取清单，通过线程池并行下载保留的字体，默认并发数为 24。
4. 任一保留字体下载失败，构建会失败，避免生成字体索引完整但字体文件缺失的镜像。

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

Docker 构建时使用以下等效流程自动执行：

```bash
python3 filter_fonts.py --apply --yes --keep-files --manifest-out /tmp/photopea-fonts.json
python3 download_fonts.py --manifest /tmp/photopea-fonts.json --workers 24
```

数据库在首次修改前会创建 `.js.bak` 备份。并发数可通过 `download_fonts.py --workers N` 调整（允许 1–128）；已存在且非空的字体文件会跳过。

常见保留字体包括：

- 英文：Arial、Calibri、Cambria、Comic Sans MS、Consolas、Courier New、Georgia、Impact、Segoe UI、Tahoma、Times New Roman、Trebuchet MS、Verdana、Roboto、Open Sans、Lato、Montserrat、Inter、Poppins、Nunito、Ubuntu、Liberation Sans/Serif/Mono、DejaVu Sans/Serif/Mono 等。
- 中文：Noto Sans/Serif SC、Noto Sans/Serif TC/HK、思源黑体/思源宋体、微软雅黑、宋体、黑体、楷体、仿宋、等线、苹方、文泉驿、霞鹜文楷、马善政、龙藏、刘建毛草、站酷系列、阿里巴巴普惠体、HarmonyOS Sans、MiSans 等。

字体筛选采用严格字体家族白名单，不再默认保留所有 ASCII/拉丁字体；日文、韩文及其他非目标文字系统字体会排除。未列入白名单的字体即使支持英文或中文，也不会下载。需要增加字体家族时，可在 `filter_fonts.py` 的 `EN_KEEP_FAMILIES` 或 `ZH_KEEP_FAMILIES` 中添加名称。建议先单独运行预览并检查保留清单；筛选规则变化后，重新构建时应清理 Docker 构建缓存，以免复用旧的字体下载层。

## 6. 重要说明

- 本镜像使用 Python `http.server` 提供静态文件，适合个人自托管和轻量使用。公网部署建议在前方配置 Nginx/Caddy、HTTPS 和访问控制。
- `EXPOSE 8887` 只是镜像端口声明，运行时仍需 `-p 8887:8887` 映射端口。
- 上游 Photopea 项目和资源可能变化；建议通过 `PHOTOPEA_REF` 固定经过验证的上游分支、标签或提交，并记录构建时的上游 commit。
- 本项目不包含 Photopea 上游源码；构建时从配置的 GitFlic 仓库克隆。请自行确认上游项目及相关资源的许可和使用条件。
- 工作流的 GitHub Release 使用 `v版本号` 标签。每次发布请递增 `version.txt`，避免复用已发布版本号。
