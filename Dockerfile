# Runs the demo by default; pass a command to link your own data, for example:
#   docker run --rm -v "$PWD:/work" -w /work alberta-record-linkage linkage run --config my.yaml
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install .

COPY configs ./configs
COPY data/sample ./data/sample

# Run as an unprivileged user. The demo writes synthetic data and outputs
# under /app; both folders are writable by any user id, so `--user` works too.
RUN useradd --create-home --uid 1000 linkage \
    && mkdir -p data/synthetic outputs \
    && chmod 1777 data/synthetic outputs
USER linkage

CMD ["sh", "-c", "linkage synth --out data/synthetic/demo --population 3000 --scale 0.1 && linkage run --config configs/demo.yaml && linkage evaluate --config configs/demo.yaml && linkage report --config configs/demo.yaml"]
