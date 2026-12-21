# Main image: Intel GPU or CPU.   docker build -t panelglide .
# NVIDIA image:                   docker build -t panelglide:cuda --build-arg GPU=nvidia .
FROM node:25-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY web/ ./
RUN npx vite build --outDir /static

FROM ubuntu:26.04 AS base
ARG GPU=intel
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_NO_CACHE=1 UV_PYTHON_INSTALL_DIR=/opt/python VIRTUAL_ENV=/venv PATH=/venv/bin:$PATH
# 7zip-rar adds RAR support. Ubuntu 24.04 is no use here: its plugin crashes on RAR4 files
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates tzdata 7zip 7zip-rar \
    $([ "$GPU" = intel ] && echo intel-opencl-icd) \
 && rm -rf /var/lib/apt/lists/*
# The Intel build of ONNX Runtime has no release for Ubuntu's own Python 3.14
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/
RUN uv venv --python 3.13 /venv
RUN uv pip install numpy pillow opencv-python-headless fastapi uvicorn \
    $([ "$GPU" = nvidia ] && echo "onnxruntime-gpu[cuda,cudnn]" || echo onnxruntime-openvino openvino)

FROM base
WORKDIR /app
COPY src/ /app/
COPY --from=web /static /app/panelglide/static
ENV PYTHONPATH=/app PANELGLIDE_LIBRARY=/comics PANELGLIDE_DATA=/data
RUN (userdel -r ubuntu 2>/dev/null || true) && useradd -u 1000 -m panelglide && mkdir /data /comics && chown panelglide /data
USER panelglide
VOLUME /data
EXPOSE 8080
HEALTHCHECK --start-period=60s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/api/health', timeout=5)"]
CMD ["python", "-m", "panelglide"]
