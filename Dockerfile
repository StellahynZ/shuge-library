FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    SHUGE_DATA_DIR=/data \
    SHUGE_LIBRARY=/library \
    SHUGE_PORT=8765

WORKDIR /app
COPY server.py shuge_ops.py shuge_auth.py shuge_fts.py shuge_ext.py shuge_formats.py shuge_qr.py ./
COPY web ./web
COPY LICENSE THIRD_PARTY_NOTICES.md ./

# 数据目录（数据库/备份/日志）与书库目录（你的电子书）
RUN mkdir -p /data /library
VOLUME ["/data", "/library"]
EXPOSE 8765

# 绑定 0.0.0.0 会自动启用局域网共享（需登录）模式，且服务端只放行本机回环 / 私网来源 IP，公网请求一律 403。
# compose 默认把端口只映射到宿主机 127.0.0.1；需要局域网内手机访问时自行改为 "8765:8765"。
CMD ["python", "server.py", "--host", "0.0.0.0", "--port", "8765", "--no-browser"]