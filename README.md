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


## 本地构建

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

## 运行容器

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


常见保留字体包括：

- 英文：Arial、Calibri、Cambria、Comic Sans MS、Consolas、Courier New、Georgia、Impact、Segoe UI、Tahoma、Times New Roman、Trebuchet MS、Verdana、Roboto、Open Sans、Lato、Montserrat、Inter、Poppins、Nunito、Ubuntu、Liberation Sans/Serif/Mono、DejaVu Sans/Serif/Mono 等。
- 中文：Noto Sans SC、Noto Serif SC、微软雅黑、宋体、黑体、楷体、仿宋、霞鹜文楷等。

