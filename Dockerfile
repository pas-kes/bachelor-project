# QLever with the SplitId (`-DUSE_SPLIT_LAYOUT=ON`), for Linux on x86_64 and
# for a Mac with Apple silicon (arm64).
#
# This is the Dockerfile of QLever on master (commit below) with three changes:
# QLever is cloned from GitHub instead of copied from a checkout, it is built
# with `-DUSE_SPLIT_LAYOUT=ON`, and the final image also has `libatomic1`,
# which the 16-byte atomics of the SplitId need at runtime. Everything else,
# including the `qlever` command line tool and the entrypoint, is the same as in
# the official image `adfreiburg/qlever`, so it is used in the same way.
#
# The commands for building and running are at the end of this file.

FROM ubuntu:24.04 AS base
ENV LANG=C.UTF-8
ENV LC_ALL=C.UTF-8
ENV LC_CTYPE=C.UTF-8
ENV DEBIAN_FRONTEND=noninteractive

# Packages for building the binaries (separate stage to keep the image small).
FROM base AS builder
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y wget
RUN wget https://apt.kitware.com/kitware-archive.sh && chmod +x kitware-archive.sh && ./kitware-archive.sh
RUN apt-get update && apt-get install -y build-essential cmake libicu-dev tzdata pkg-config uuid-runtime uuid-dev git libjemalloc-dev ninja-build libzstd-dev libssl-dev mold liburing-dev libboost1.83-dev libboost-program-options1.83-dev libboost-iostreams1.83-dev libboost-url1.83-dev libboost-container1.83-dev

# The QLever commit to build. The default is the master of 2026-12-13, which
# has all parts of the SplitId. Another commit of master works as well.
ARG QLEVER_COMMIT=3cc4cc12e004c2928d0b679d7769eae5504fb3ff
WORKDIR /qlever
RUN git init -q && git remote add origin https://github.com/ad-freiburg/qlever.git \
    && git fetch -q --depth 1 origin ${QLEVER_COMMIT} && git checkout -q FETCH_HEAD

# Build the binaries. With `--build-arg RUN_TESTS=true` also build and run all
# tests (takes much longer and needs more memory). `QLEVER_ENABLE_LTO=true` is
# the link-time optimization of the published image. `BUILD_JOBS` is the number
# of parallel compile jobs, about one per 2 GB of free memory (6 fits the
# default memory of Docker Desktop on a Mac).
# The other options are explained in the Dockerfile of QLever.
ARG RUN_TESTS=false
ARG QLEVER_ENABLE_LTO=true
ARG BUILD_JOBS=6
WORKDIR /qlever/build/
RUN cmake -DCMAKE_BUILD_TYPE=Release -DLOGLEVEL=INFO -D_NO_TIMING_TESTS=ON -DCOMPILER_SUPPORTS_MARCH_NATIVE=FALSE -DQLEVER_ENABLE_LTO=${QLEVER_ENABLE_LTO} -DCMAKE_EXE_LINKER_FLAGS="-fuse-ld=mold" -DCMAKE_SHARED_LINKER_FLAGS="-fuse-ld=mold" -DCMAKE_GTEST_DISCOVER_TESTS_DISCOVERY_MODE=PRE_TEST -DCMAKE_CXX_FLAGS="-Wno-psabi" -DUSE_SPLIT_LAYOUT=ON -GNinja ..
RUN if [ "$RUN_TESTS" = "true" ]; then \
      cmake --build . -j ${BUILD_JOBS} && ctest --rerun-failed --output-on-failure; \
    else \
      cmake --build . -j ${BUILD_JOBS} --target qlever-index qlever-server qlever-upgrade-index && echo "Skipping tests"; \
    fi

# The final image, the same as the official one plus `libatomic1`.
FROM base AS runtime
WORKDIR /qlever
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y wget python3-yaml unzip curl bzip2 pkg-config libicu74 python3-icu uuid-runtime make lbzip2 libjemalloc2 libatomic1 liburing2 libzstd1 zstd libboost-program-options1.83.0 libboost-iostreams1.83.0 libboost-url1.83.0 pipx bash-completion vim sudo && rm -rf /var/lib/apt/lists/*

# User `qlever` with temporary sudo rights (removed by the entrypoint).
RUN groupadd -r qlever && useradd --no-log-init -d /qlever -r -g qlever qlever
RUN chown qlever:qlever /qlever
RUN echo "qlever ALL=(ALL) NOPASSWD:ALL" >> /etc/sudoers

# Profile script for login shells (and `/qlever/.bashrc` for podman).
ENV QLEVER_PROFILE=/etc/profile.d/qlever.sh
RUN echo "eval \"\$(register-python-argcomplete qlever)\"" >> $QLEVER_PROFILE
RUN echo "export QLEVER_ARGCOMPLETE_ENABLED=1 && export QLEVER_IS_RUNNING_IN_CONTAINER=1" >> $QLEVER_PROFILE
RUN echo "PATH=/qlever:/qlever/.local/bin:$PATH && PS1=\"\u@docker:\W\$ \"" >> $QLEVER_PROFILE
RUN echo 'alias ll="ls -l"' >> $QLEVER_PROFILE
RUN echo "if [ -d /data ]; then cd /data; fi" >> $QLEVER_PROFILE
RUN cp $QLEVER_PROFILE /qlever/.bashrc

# The `qlever` command line tool.
USER qlever
ENV PATH=/qlever:/qlever/.local/bin:$PATH
RUN pipx install qlever
ENV QLEVER_ARGCOMPLETE_ENABLED=1
ENV QLEVER_IS_RUNNING_IN_CONTAINER=1

# The binaries and the entrypoint script of QLever.
COPY --from=builder /qlever/build/qlever-* /qlever/
COPY --from=builder /qlever/build/*Main /qlever/
COPY --from=builder /qlever/e2e/* /qlever/e2e/
COPY --from=builder --chmod=755 /qlever/docker-entrypoint.sh /qlever/

ENTRYPOINT ["/qlever/docker-entrypoint.sh"]

# Build the image (about 30 to 60 minutes, at least 12 GB of memory). Docker
# builds for the architecture of the machine, so the same command works on
# Linux (x86_64) and on a Mac (arm64). With more memory, add for example
# `--build-arg BUILD_JOBS=12`.
#
# docker build -t qlever-splitid .
#
# For the other architecture (runs emulated and takes hours):
#
# docker build --platform linux/amd64 -t qlever-splitid .
# docker build --platform linux/arm64 -t qlever-splitid .
#
# Running the image without arguments prints how to use it. Example with the
# Olympics data set (1.8 million triples), in a new empty folder:
#
# docker run -it --rm -e UID=$(id -u) -e GID=$(id -g) -v $(pwd):/data -w /data qlever-splitid -c "qlever setup-config olympics && qlever get-data && qlever index"
#
# Or with the `qlever` tool outside of the container, in the folder of a
# Qleverfile, with this in its `[runtime]` section:
#
# SYSTEM = docker
# IMAGE  = qlever-splitid
#
# qlever index && qlever start
#
# Do not use an index of the official image with this image (or the other way
# round). QLever does not check this yet, so build the index again with this
# image, in its own folder.
