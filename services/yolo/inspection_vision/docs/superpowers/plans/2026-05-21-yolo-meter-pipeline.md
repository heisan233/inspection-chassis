# YOLO Meter Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement a testable Python pipeline for chaining three Ultralytics YOLO models and assembling ordered meter readings.

**Architecture:** Keep model orchestration separate from pure post-processing. Use `unittest` for dependency-free tests because this repository does not currently include a test framework.

**Tech Stack:** Python 3.12, Ultralytics YOLO, Pillow, standard library `unittest`.

---

### Task 1: Core Post-Processing

**Files:**
- Create: `src/inspection_vision/postprocess.py`
- Test: `tests/test_postprocess.py`

- [ ] Write failing tests for class threshold filtering, row-major sorting, and multi-row multi-group character assembly.
- [ ] Run `./.venv/bin/python -m unittest tests.test_postprocess -v` and verify failure.
- [ ] Implement dataclasses and pure functions in `postprocess.py`.
- [ ] Re-run tests and verify pass.

### Task 2: Configuration Loading

**Files:**
- Create: `src/inspection_vision/config.py`
- Modify: `config/app.yaml`
- Test: `tests/test_config.py`

- [ ] Write failing tests for JSON class loading and YAML-like config loading.
- [ ] Run `./.venv/bin/python -m unittest tests.test_config -v` and verify failure.
- [ ] Implement config parsing with a small YAML subset parser, with JSON fallback for class files.
- [ ] Re-run tests and verify pass.

### Task 3: Pipeline and CLI

**Files:**
- Create: `src/inspection_vision/pipeline.py`
- Create: `src/inspection_vision/cli.py`
- Test: `tests/test_pipeline.py`

- [ ] Write failing tests using fake model runners to verify all frames/screens are traversed and value keys are ordered.
- [ ] Run `./.venv/bin/python -m unittest tests.test_pipeline -v` and verify failure.
- [ ] Implement Ultralytics adapter, crop orchestration, coordinate offsets, nested output, and CLI JSON output.
- [ ] Re-run all tests with `./.venv/bin/python -m unittest discover -v`.
