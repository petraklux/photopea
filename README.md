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

自动构建与发布

修改 `version.txt`，例如：

```text
1.0.1
```

推送到 `main` 后自动构建 `linux/amd64` 和 `linux/arm64`，并发布：

- `petraklux/photopea:latest`
- `petraklux/photopea:1.0.1`

也可以在 GitHub → Actions → Build Photopea Docker Image → Run workflow 手动触发。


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

