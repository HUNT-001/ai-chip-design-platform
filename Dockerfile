# ── AVA Verification Platform ─────────────────────────────────────────────────
# Multi-stage build:
#   stage 1 (toolchain): installs Spike ISS + RISC-V GCC from source
#   stage 2 (runtime):   final lean image with Python + EDA tools
#
# Build:
#   docker build -t ava-platform .
#
# Run (interactive):
#   docker run --rm -it -v $(pwd)/runs:/workspace/runs ava-platform bash
#
# Run Agent G baseline test gen:
#   docker run --rm -v $(pwd)/runs:/workspace/runs ava-platform \
#       python -m rv32im_testgen.generate_tests --no-assemble --outdir /workspace/runs
# ─────────────────────────────────────────────────────────────────────────────

# ── Stage 1: EDA toolchain builder ───────────────────────────────────────────
# Every tool is pinned to a full commit and fetched by it, and each RUN checks that HEAD is that
# commit; the base image is pinned by digest (ubuntu:22.04 as of 2026-12-16).  Tags can move.
#
# SPIKE_COMMIT is the commit validation/ibex's Spike was built from: validation/ibex pins the
# binary's sha256 (PINNED_SPIKE_SHA256=e2c2f472...c478 in run_spike.sh), and that binary is the
# build of a riscv-isa-sim clone at this commit.  Built here, with another compiler, the same
# commit gives a different binary, so run_spike.sh will still refuse this image's Spike (#273).
FROM ubuntu:22.04@sha256:f8094bc50f643efc04935a4bc01e4050c7e117cfaefc6653c8215aa876f7762f AS toolchain-builder

# riscv-gnu-toolchain tag 2024.02.02
ARG RISCV_GNU_TOOLCHAIN_COMMIT=59ab58e8a4aed4ed8f711ebab307757a5ebaa1f5
# verilator tag v5.022
ARG VERILATOR_COMMIT=2b4852048dba27d0fbde0fb0481f0278a38d2bbe
# riscv-isa-sim master on 2026-05-02, the source of validation/ibex's Spike
ARG SPIKE_COMMIT=20feb9c2bf2a7deab964d8190b0cbd4b4131bec3

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    autoconf automake autotools-dev curl python3 python3-pip libmpc-dev \
    libmpfr-dev libgmp-dev gawk build-essential bison flex texinfo gperf \
    libtool patchutils bc zlib1g-dev libexpat-dev ninja-build git cmake \
    libboost-regex-dev libboost-system-dev pkg-config help2man \
    device-tree-compiler libfdt-dev \
    && rm -rf /var/lib/apt/lists/*

# Build RISC-V GNU toolchain (RV32IMAC bare-metal)
RUN git init -q /tmp/riscv-gnu-toolchain && cd /tmp/riscv-gnu-toolchain \
    && git fetch -q --depth=1 https://github.com/riscv-collab/riscv-gnu-toolchain ${RISCV_GNU_TOOLCHAIN_COMMIT} \
    && git checkout -q FETCH_HEAD \
    && test "$(git rev-parse HEAD)" = "${RISCV_GNU_TOOLCHAIN_COMMIT}" \
    && ./configure --prefix=/opt/riscv --with-arch=rv32im --with-abi=ilp32 \
    && make -j$(nproc) \
    && rm -rf /tmp/riscv-gnu-toolchain

# Build Spike ISS
RUN git init -q /tmp/spike && cd /tmp/spike \
    && git fetch -q --depth=1 https://github.com/riscv-software-src/riscv-isa-sim ${SPIKE_COMMIT} \
    && git checkout -q FETCH_HEAD \
    && test "$(git rev-parse HEAD)" = "${SPIKE_COMMIT}" \
    && mkdir build && cd build \
    && ../configure --prefix=/opt/riscv \
    && make -j$(nproc) \
    && make install \
    && rm -rf /tmp/spike

# Build Verilator
RUN git init -q /tmp/verilator && cd /tmp/verilator \
    && git fetch -q --depth=1 https://github.com/verilator/verilator ${VERILATOR_COMMIT} \
    && git checkout -q FETCH_HEAD \
    && test "$(git rev-parse HEAD)" = "${VERILATOR_COMMIT}" \
    && autoconf \
    && ./configure --prefix=/opt/verilator \
    && make -j$(nproc) \
    && make install \
    && rm -rf /tmp/verilator


# ── Stage 2: Python runtime ───────────────────────────────────────────────────
FROM ubuntu:22.04@sha256:f8094bc50f643efc04935a4bc01e4050c7e117cfaefc6653c8215aa876f7762f AS runtime

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.11 python3.11-dev python3-pip \
    make gcc g++ libfdt-dev libboost-regex-dev libboost-system-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy EDA toolchain from builder stage
COPY --from=toolchain-builder /opt/riscv      /opt/riscv
COPY --from=toolchain-builder /opt/verilator  /opt/verilator

ENV PATH="/opt/riscv/bin:/opt/verilator/bin:${PATH}"

# Set working directory
WORKDIR /workspace

# Install Python dependencies (core only; ML stack is optional)
COPY requirements.txt requirements-ml.txt ./
RUN python3.11 -m pip install --no-cache-dir --upgrade pip \
    && python3.11 -m pip install --no-cache-dir -r requirements.txt

# Copy project source
COPY . .

# Make AGENT_G importable as rv32im_testgen via the conftest path setup
ENV PYTHONPATH="/workspace:/workspace/AGENT_B:/workspace/AGENT_B/ava:/workspace/AGENT_B/backends:/workspace/AGENT_C:/workspace/AGENT_D:/workspace/AGENT_E:/workspace/AGENT_F:/workspace/AGENT_G"

# Default: run all tests
CMD ["python3.11", "-m", "pytest", "--tb=short", "-v"]
