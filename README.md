# photopea
Photopea Offline, a great free alternative to Photoshop.https://www.photopea.com/

docker for photopea 
based on https://gitflic.ru/project/photopea-v2/photopea-v-2

本镜像只包含常用中英字体文件

使用：

docker  run -d --restart unless-stopped  --name photopea -p 8887:8887 ramuses/photopea:latest
