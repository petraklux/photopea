# Photopea Docker（字体精简版）

说明：中文只有Noto Sans SC，Noto Serif SC这二个字体。在编辑图像需输入中文时手动选择这二种字体

## 项目结构

```text
.
├── .github/workflows/build.yml
├── Dockerfile
├── filter_fonts.py    # 决定保留哪些字体，改写字体索引和 fonts.png 缩略图
├── download_fonts.py  # 并行下载保留的字体
├── latin-fonts.txt    # 保留的英文字体家族白名单（可自行增删）
├── serve.py           # 静态文件服务
├── compose.yaml
├── version.txt
└── README.md
```

## 运行容器

```bash
docker run -d --name photopea --restart unless-stopped -p 8887:8887 petraklux/photopea:latest
```

浏览器访问：`http://服务器IP:8887`

更新镜像：

```bash
docker pull petraklux/photopea:latest
docker rm -f photopea
docker compose up -d   # 或重新执行上面的 docker run
```
