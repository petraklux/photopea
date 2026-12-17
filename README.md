Photopea Docker https://hub.docker.com/r/petraklux/photopea

中文只有Noto Sans SC、Noto Serif SC和LXGW WenKai TC、LXGW WenKai Mono TC、LXGW Marker Gothic几种字体，在编辑图像需输入中文时手动选择这二种字体。英文也只有一些常用开源字体。但在实际使用时可以在字体菜单里启用“本地字体”。


## 运行容器

```bash
docker run -d --name photopea --restart unless-stopped -p 8887:8887 petraklux/photopea:latest
```

浏览器访问：`http://服务器IP:8887`

更新镜像：

```bash
docker pull petraklux/photopea:latest
docker rm -f photopea
重新执行上面的 docker run
```



## 字体策略

- 中文：只保留 `zh-fonts.txt` 里列出的家族（可写成 `家族: Regular, Bold` 只留指定字重）。构建日志会打印"保留的 / 未保留的 CJK 家族"（按字体索引的 FLG 第 7 位判断），方便挑选。微软雅黑、黑体、楷体不在上游字体库里，无法打进镜像。
- 英文：只保留 `latin-fonts.txt` 里列出的家族，需**完全一致**（同一家族的所有字重都保留）。构建日志会列出"写了但字体库里没找到"的名字，方便校对。
- 其他语种由 `EXCLUDE_KEYWORDS` 排除。

