# Derived only from the pristine, local official task image. Never a gold-run container.
ARG BASE_IMAGE
FROM ${BASE_IMAGE}
USER root
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ARG BASE_COMMIT
ARG BASE_TREE
ARG AGENT_UID
ARG AGENT_GID
# The official image may contain a synthetic commit. Retain its identity as
# evidence, but never trust its worktree or git history as the canonical source.
RUN set -eux; \
    git -C /testbed rev-parse HEAD > /opt/sofie-image-head; \
    git -C /testbed rev-parse HEAD^{tree} > /opt/sofie-image-tree; \
    rm -rf /testbed; mkdir /testbed
COPY canonical-source/ /testbed/
RUN set -eux; \
    git -C /testbed init -q; \
    git -C /testbed -c core.hooksPath=/dev/null -c core.autocrlf=false add -f -A; \
    test "$(git -C /testbed write-tree)" = "$BASE_TREE"; \
    git -C /testbed -c user.name=Baseline -c user.email=baseline@invalid \
      -c core.hooksPath=/dev/null commit -qm 'Clean task baseline'; \
    printf '%s\n' "$BASE_COMMIT" > /opt/sofie-base-commit; \
    printf '%s\n' "$BASE_TREE" > /opt/sofie-base-tree; \
    printf 'Official image HEAD: '; cat /opt/sofie-image-head; \
    printf 'Official image tree: '; cat /opt/sofie-image-tree; \
    printf 'Canonical tree: %s\n' "$BASE_TREE"; \
    test "$(git -C /testbed rev-list --all --count)" = 1; \
    test -z "$(git -C /testbed remote)"
# Use the task image's actual test environment; fail if layout is unsupported.
RUN set -eux; \
    envdir=""; \
    for d in /opt/miniconda3/envs/testbed /opt/conda/envs/testbed /opt/miniconda/envs/testbed /root/miniconda3/envs/testbed; do \
      if test -x "$d/bin/python"; then envdir="$d"; break; fi; \
    done; \
    test -n "$envdir"; \
    ln -s "$envdir" /opt/sofie-test-env; \
    test -x /opt/sofie-test-env/bin/python
COPY bun /usr/local/bin/bun
COPY opencode/ /opt/opencode/
WORKDIR /opt/opencode
# Public dependencies, no model credential or dataset in build context.
RUN set -eux; \
    test "$(bun --version)" = 1.4.4; \
    mkdir /tmp/sofie-build-home; \
    env -i HOME=/tmp/sofie-build-home PATH=/usr/local/bin:/usr/bin:/bin CI=1 \
      bun install --frozen-lockfile; \
    rm -rf /tmp/sofie-build-home
COPY repository_agent.ts /opt/opencode/packages/sdk/test/sofie-repository.ts
COPY repository_container.py /opt/sofie-container.py
RUN set -eux; \
    if ! getent group "$AGENT_GID" >/dev/null; then groupadd -g "$AGENT_GID" sofie-agent; fi; \
    if ! getent passwd "$AGENT_UID" >/dev/null; then useradd -u "$AGENT_UID" -g "$AGENT_GID" -d /home/sofie-agent -s /bin/bash sofie-agent; fi; \
    mkdir -p /home/sofie-agent; \
    chown -R "$AGENT_UID:$AGENT_GID" /testbed /home/sofie-agent; \
    chmod 700 /home/sofie-agent; \
    chmod a+r /opt/sofie-container.py /opt/sofie-base-commit /opt/sofie-base-tree
# The exported checkout was created under the host's private umask.
# Runtime needs read/traverse access, not ownership or write access.
RUN set -eux; \
    chown -R root:root /opt/opencode; \
    chmod -R a+rX,go-w /opt/opencode
WORKDIR /testbed
USER ${AGENT_UID}:${AGENT_GID}
RUN test -x /opt/opencode/packages/sdk && \
    test -r /opt/opencode/packages/sdk/test/sofie-repository.ts && \
    test ! -w /opt/opencode/packages/sdk && \
    /usr/local/bin/bun --version
