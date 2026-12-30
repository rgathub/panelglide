# Main image: Intel GPU or CPU.   docker build -t panelglide .
# NVIDIA image:                   docker build -t panelglide:cuda --build-arg GPU=nvidia .
# Without a panel model:          --build-arg MODEL=none
ARG MODEL=own
FROM node:26-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY web/ ./
RUN npx vite build --outDir /static

# Its packages are pinned by hash in requirements/. Dependabot keeps the images and packages up to date
FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

FROM ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd AS base
ARG GPU=intel
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_NO_CACHE=1 UV_PYTHON_INSTALL_DIR=/opt/python VIRTUAL_ENV=/venv PATH=/venv/bin:$PATH
# 7zip-rar adds RAR support. Ubuntu 24.04 is no use here: its plugin crashes on RAR4 files
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates tzdata 7zip 7zip-rar \
    $([ "$GPU" = intel ] && echo intel-opencl-icd) \
 && rm -rf /var/lib/apt/lists/*
# The Intel build of ONNX Runtime has no release for Ubuntu's own Python 3.14
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv uv venv --python 3.13 /venv
COPY requirements/image-$GPU.txt /tmp/requirements.txt
# ONNX Runtime asks for more than it uses to run a model. tools/check_image.sh checks that nothing it needs is missing
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv uv pip install --require-hashes -r /tmp/requirements.txt \
 && uv pip uninstall $([ "$GPU" = intel ] && echo sympy mpmath || echo nvidia-cufft nvidia-nvjitlink)

# The dictionary for books. Another release: change it in tools/dictionary.py too
FROM base AS words
ADD --checksum=sha256:126d271824ccfb57a991bbdfdf4d73b2662bda54b461a010b1aed83eb2a04597 https://github.com/globalwordnet/english-wordnet/releases/download/2026-edition/english-wordnet-2026-json.zip /tmp/words.zip
COPY tools/dictionary.py /tmp/
RUN python /tmp/dictionary.py /tmp/words.zip /tmp/words.db

# PanelGlide's own panel model, the only one that may be in an image. Another release: change it in tools/check_image.sh too
FROM scratch AS model-own
ADD --checksum=sha256:b8a83c47e22749ddaf9b1f35afc7981751b0df9f76f59ceaffd4ca3025c91eb4 --chmod=644 https://huggingface.co/nirmoh/panelglide/resolve/3571dc887bfd75093c7591c2de8761abadba0206/panelglide.onnx /model/
ADD --checksum=sha256:8cabf52c61130fc97a7e5da5e3685ccf44841c0c53d6f881189369b136603cca --chmod=644 https://huggingface.co/nirmoh/panelglide/resolve/3571dc887bfd75093c7591c2de8761abadba0206/LICENSE /model/panelglide.onnx.LICENSE
FROM scratch AS model-none
WORKDIR /model
FROM model-${MODEL} AS model

FROM base
WORKDIR /app
COPY src/ LICENSE THIRD_PARTY_NOTICES.md /app/
COPY --from=web /static /app/panelglide/static
COPY --from=words /tmp/words.db /app/panelglide/words.db
COPY --from=model /model/ /app/panelglide/
ENV PYTHONPATH=/app PANELGLIDE_LIBRARY=/comics PANELGLIDE_DATA=/data
RUN (userdel -r ubuntu 2>/dev/null || true) && useradd -u 1000 -m panelglide && mkdir /data /comics && chown panelglide /data
USER panelglide
VOLUME /data
EXPOSE 8080
HEALTHCHECK --start-period=60s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/api/health', timeout=5)"]
CMD ["python", "-m", "panelglide"]
