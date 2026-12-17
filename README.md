# Photopea Docker（字体精简版）

基于 GitFlic 上游 Photopea 项目构建静态网站镜像。构建时先更新主资源和字体索引，再筛选字体，**只下载保留的字体**，最后由容器内的 `serve.py`（仅标准库）提供网页，直接用 `IP:8887` 访问。支持 `linux/amd64` 和 `linux/arm64`。

## 项目结构

```text
.
├── .github/workflows/build.yml
├── Dockerfile
├── filter_fonts.py    # 决定保留哪些字体，改写字体索引和 fonts.png 缩略图
├── download_fonts.py  # 并行下载保留的字体
├── latin-fonts.txt    # 保留的英文字体家族白名单（可自行增删）
├── zh-fonts.txt       # 保留的中文字体（可只留指定字重）
├── serve.py           # 静态文件服务
├── compose.yaml
├── version.txt
└── README.md
```

## 运行容器

```bash
docker compose up -d
# 或
docker run -d --name photopea --restart unless-stopped -p 8887:8887 petraklux/photopea:latest
```

浏览器访问：`http://服务器IP:8887`

更新镜像：

```bash
docker pull petraklux/photopea:latest
docker rm -f photopea
docker compose up -d   # 或重新执行上面的 docker run
```

## 构建流程

Dockerfile 分三个阶段，且都只在构建机原生架构上运行一次（不再为 arm64 在 QEMU 里重复下载）：

1. **site**：克隆上游脚本，`Updater.py`（不带 `--fonts`）从 photopea.com 下载站点文件，`filter_fonts.py --manifest-out` 只决定、不下载，输出保留字体清单。上游仓库自带的过期 `DBS*.js` 快照会被忽略并删除。
2. **fonts**：`download_fonts.py` 按清单并行下载（默认 24 并发，自动重试）。缓存键是清单内容：站点更新但保留的字体没变时，这一步直接命中缓存。
3. **builder**：合并字体，`filter_fonts.py --apply --drop-missing` 改写索引（上游已删除的字体同时从索引去掉）、按新顺序重排 `fonts.png` 缩略图，预压缩文本文件，写入 `build-info.json`。

下载规则：上游返回 404 的字体只警告并跳过；缺失超过 5% 或其他错误重试后仍失败，则构建失败，不会发布缺字体的镜像。

## 字体策略

- 中文：只保留 `zh-fonts.txt` 里列出的家族（可写成 `家族: Regular, Bold` 只留指定字重）。构建日志会打印"保留的 / 未保留的 CJK 家族"（按字体索引的 FLG 第 7 位判断），方便挑选。微软雅黑、黑体、楷体不在上游字体库里，无法打进镜像。
- 英文：只保留 `latin-fonts.txt` 里列出的家族，需**完全一致**（同一家族的所有字重都保留）。构建日志会列出"写了但字体库里没找到"的名字，方便校对。
- 其他语种由 `EXCLUDE_KEYWORDS` 排除。

## 自动构建与发布

| 触发 | 行为 |
| --- | --- |
| 每周一 04:00（北京时间） | 检查上游脚本仓库和 photopea.com 的资源版本，有变化才构建 |
| 修改 `version.txt`、`Dockerfile`、脚本等并推送到 `main` | 构建；同一版本+同一指纹已发布时报错，提示先升版本 |
| 手动 Run workflow | 勾选 `force` 可强制重建 |

每次发布推送 `latest`、`<version>`、`v<version>-<指纹>`（不可变）三个标签，并创建同名 GitHub Release（构建记录、站点资源版本变化、上游脚本提交、本仓库变更）。发布前会用与线上相同的加固参数启动容器做冒烟测试，任一项失败都不会推送。

需要的 Secrets：`DOCKERHUB_USERNAME`（必须是 `petraklux`）、`DOCKERHUB_TOKEN`。

## 本地构建

```bash
docker build -t petraklux/photopea:local .
# 看每一步耗时：
docker buildx build --progress=plain -t petraklux/photopea:local . 2>&1 | tee build.log
```

## 说明

- `serve.py` 以非 root 用户运行，不列目录，带跨源隔离头和 gzip 预压缩支持，适合个人自托管；公网部署建议再配防火墙/访问控制。
- 站点文件是构建时从 photopea.com 现下载的，固定 `PHOTOPEA_REF` 只能固定上游脚本，固定不了站点内容。
- 本项目不包含 Photopea 源码，请自行确认上游项目及相关资源的许可和使用条件；公开发布镜像前尤其需要留意。
