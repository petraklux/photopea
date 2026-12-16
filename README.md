# Photopea Docker https://hub.docker.com/r/petraklux/photopea

说明：中文只有Noto Sans SC和Noto Serif SC字体，在编辑图像需输入中文时手动选择这二种字体。英文也只有一些常用字体。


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
