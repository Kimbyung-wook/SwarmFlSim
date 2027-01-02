# SwarmFlSim Ubuntu 26.04 LTS 멀티스테이지 Docker 이미지 (Zenoh 1.10.2 + Eclipse Cyclone DDS + MCAP v2.2.0)
# 빌드: docker build -t swarmflsim:ubuntu26.04 .

# ── Stage 1: C++ 의존성 설치 및 Release 빌드 (Zenoh + Cyclone DDS + 테스트 바이너리) ──
FROM ubuntu:26.04 AS deps-and-build

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    cmake \
    ninja-build \
    libprotobuf-dev \
    protobuf-compiler \
    libeigen3-dev \
    cyclonedds-dev \
    cyclonedds-tools \
    pkg-config \
    git \
    curl \
    ca-certificates \
    unzip \
    && rm -rf /var/lib/apt/lists/*

# 공식 릴리스 Zenoh 1.10.2 (zenoh-c + zenoh-cpp) 및 MCAP v2.2.0 → /opt/swarm-deps
ARG ZENOH_VERSION=1.10.2
ARG MCAP_TAG=releases/cpp/v2.2.0

RUN mkdir -p /opt/swarm-deps/include /tmp/deps \
    && curl -fsSL "https://github.com/eclipse-zenoh/zenoh-c/releases/download/${ZENOH_VERSION}/zenoh-c-${ZENOH_VERSION}-x86_64-unknown-linux-gnu-standalone.zip" \
       -o /tmp/deps/zenoh-c.zip \
    && curl -fsSL "https://github.com/eclipse-zenoh/zenoh-cpp/releases/download/${ZENOH_VERSION}/zenohcpp-${ZENOH_VERSION}-standalone.zip" \
       -o /tmp/deps/zenoh-cpp.zip \
    && unzip -q -o /tmp/deps/zenoh-c.zip -d /opt/swarm-deps \
    && unzip -q -o /tmp/deps/zenoh-cpp.zip -d /opt/swarm-deps \
    && git clone --depth 1 --branch "${MCAP_TAG}" https://github.com/foxglove/mcap.git /tmp/deps/mcap \
    && cp -r /tmp/deps/mcap/cpp/mcap/include/mcap /opt/swarm-deps/include/ \
    && rm -rf /tmp/deps

WORKDIR /app
COPY . /app

RUN cmake -S /app -B /app/build/linux-dds -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DSWARM_BUILD_TESTS=ON \
    -DSWARM_REQUIRE_ZENOH=ON \
    -DSWARM_BUS_WITH_DDS=ON \
    -DCMAKE_PREFIX_PATH=/opt/swarm-deps \
    -DMCAP_INCLUDE_DIR=/opt/swarm-deps/include \
    && cmake --build /app/build/linux-dds --parallel


# ── Stage 2: 런타임 + Python 3.12 (uv) + Cyclone DDS Python 바인딩 ──
FROM ubuntu:26.04 AS runtime

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    cmake \
    dpkg-dev \
    libprotobuf-dev \
    cyclonedds-dev \
    cyclonedds-tools \
    ca-certificates \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

# Zenoh·MCAP 공유 라이브러리/헤더 및 ldconfig 등록
COPY --from=deps-and-build /opt/swarm-deps /opt/swarm-deps
RUN echo "/opt/swarm-deps/lib" > /etc/ld.so.conf.d/swarm.conf && ldconfig

# Ubuntu multiarch CYCLONEDDS_HOME=/opt/cyclonedds 심볼릭 접두 구성
RUN mkdir -p /opt/cyclonedds \
    && ln -s /usr/include /opt/cyclonedds/include \
    && ln -s /usr/bin /opt/cyclonedds/bin \
    && ln -s "/usr/lib/$(dpkg-architecture -qDEB_HOST_MULTIARCH)" /opt/cyclonedds/lib

# uv 설치
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /app
COPY . /app
COPY --from=deps-and-build /app/build/linux-dds /app/build/linux-dds

ENV SWARM_BUILD_DIR=/app/build/linux-dds \
    SWARM_DDS_BUILD_DIR=/app/build/linux-dds \
    CYCLONEDDS_HOME=/opt/cyclonedds \
    UV_PYTHON_DOWNLOADS=automatic \
    PATH="/app/.venv/bin:$PATH"

RUN uv python install 3.12 \
    && uv sync --python 3.12 \
    && CYCLONEDDS_HOME=/opt/cyclonedds uv pip install --python .venv/bin/python -e "interfaces/api/python[dds]" \
    && uv run --no-sync python scripts/gen_proto.py

CMD ["bash"]
