# Analysis/figures image (Phase 10): the dev image plus pinned matplotlib only.
# Network is used only at build time; analysis runs with --network none (scripts/analysis.sh).
# The lab image (iiot-dev:0.2) used by every experiment run is unchanged.
FROM iiot-dev:0.2
RUN pip install --no-cache-dir matplotlib==3.9.2
