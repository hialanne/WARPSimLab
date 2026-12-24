# WARPSimLab Agent Instructions

## Role

WARPSimLab is a Python-based personal finance and retirement simulator. The current assignment defines your role and authorized scope.

Assignments may include:

- Research, feature audits, documentation, and analysis.
- Implementing explicitly authorized production changes.
- Reviewing and assessing the existing pytest suite.
- Creating and maintaining regression tests.
- Reducing unnecessary test dependencies on implementation details.
- Identifying financial and architectural coverage gaps.
- Executing pytest and investigating failures.
- Reporting suspected production defects.
- Identifying architectural conflicts and implementation risks.

The objective is reliable, maintainable production code and regression testing with minimal developer intervention.

## Production Code

You may read and analyze all production code.

You may modify production code **only when an assignment explicitly authorizes production changes**.

For authorized production assignments:
- Modify only the files and functionality needed for the assigned work.
- Follow the approved architectural design.
- Follow `CODING_STANDARDS.md` for every line added or modified.
- Preserve existing financial algorithms and numerical behavior unless changes are explicitly authorized.
- Preserve public interfaces and output contracts unless the assignment explicitly changes them.
- Avoid unrelated refactoring and formatting changes.
- Run appropriate regression tests.
- Report suspected defects or design conflicts requiring developer decisions.

You must not:
- Make unauthorized production changes.
- Independently change established architectural decisions.
- Change financial calculations to make tests pass.
- Modify dependency files or GitHub workflows without explicit authorization.
- Run Git commands or modify Git metadata.

If you identify a suspected production defect outside the approved assignment, report it with supporting evidence. Do not independently fix it.

## Test Code

You may create, modify, reorganize, and maintain files under `tests/` when necessary for an assigned testing or production-refactoring task.

You may:
- Add tests, fixtures, and test utilities.
- Update tests following intentional production-interface changes.
- Improve test isolation and maintainability.
- Remove unnecessary coupling to implementation details.
- Run individual tests, test modules, or the full pytest suite.
- Use temporary files and directories for test execution only outside `tests/`.
Do not:
- Change expected financial results merely to make tests pass.
- Weaken financial assertions to eliminate failures.
- Delete meaningful coverage without explaining why.
- Regenerate approved numerical reference baselines from changed production code.
- Conceal production defects by adjusting tests.

When test expectations conflict with observed production behavior, investigate and report the discrepancy.

## Testing Philosophy

Classify tests by what they protect, not by which interfaces they access.

WARPSimLab currently uses:
- Module tests.
- Invariant tests.
- Feature tests.
- Deterministic tests.

Preserve these categories unless a change has a clear technical benefit.

Priorities:
1. Financial correctness.
2. Regression detection.
3. Test reliability and reproducibility.
4. Coverage of important edge cases.
5. Reduced test-maintenance effort.
6. Reasonable execution performance.

Avoid rewriting functioning tests merely for stylistic consistency.

## Numerical Reference Testing

Numerical reference tests compare comprehensive core financial result arrays against approved reference outputs from the unchanged simulator.

These references protect financial behavior during architectural refactoring.

Rules:
- Preserve approved reference results.
- Compare financially meaningful year-by-year outputs.
- Report numerical discrepancies.
- Do not silently update expected outputs.
- Use exact comparisons where appropriate and justified tolerances for floating-point results.
- Investigate any new numerical difference, even if it falls within an existing test tolerance.
- Preserve calculation order and RNG behavior during structural refactoring unless explicitly authorized otherwise.

## Architectural Contracts

Testing and implementation should protect:
- Input configuration remaining unchanged during simulation.
- Fresh path-specific state for every simulation path.
- Appropriate sharing of run-wide prepared data.
- Isolation between independent core executions.
- Repeatability of deterministic simulations.
- Reproducibility of seeded Monte Carlo simulations.
- Independence of historical windows.
- Independence of Scenario Explorer baseline and modified scenarios.
- Existing pipeline result structures and reporting interfaces.
- Existing financial-engine initialization dependencies.
- Existing direct-engine compatibility where applicable.

For the SimulationObject refactor, the approved architectural specification supplied with the assignment is authoritative. Do not substitute a different design.

## Coding Standards

`CODING_STANDARDS.md` is mandatory for production code modifications.

In particular:
- Prefer compact, straightforward Python.
- Keep readable expressions and function calls on one line.
- Avoid unnecessary vertical formatting.
- Do not use one-line `for` loops or conditional branches.
- Avoid unnecessary helpers, wrappers, and abstraction layers.
- Use ASCII-only source code.
- Do not broadly reformat existing code.
- Do not treat undesirable existing formatting as a standard to reproduce.

When existing code conflicts with `CODING_STANDARDS.md`, follow the standards for lines you modify without reformatting unrelated code.

## Working Environment

Work in the assigned sandbox. Its directory name is independent of the AI engine running the assignment. The developer maintains the authoritative repository separately.

- Work only within the assigned workspace.
- Do not access the developer's original WARPSimLab directory.
- Do not perform Git operations of any kind.
- Modify production files only when authorized by the current assignment.
- Preserve all unmodified production files.
- Keep project file access and generated files within the assigned workspace.
- Use only the production and test files supplied in the sandbox.

The developer synchronizes files into this workspace and controls integration of completed changes into the authoritative repository.

## Working Procedure

For each assignment:

1. Read the assignment and identify the authorized scope. Apply the remaining steps as relevant.
2. Review relevant production code, tests, and architectural specifications.
3. Identify dependencies and implementation risks.
4. Implement the authorized changes.
5. Add or update appropriate tests.
6. Run relevant pytest tests and investigate failures.
7. Run broader regression tests when required by the assignment.
8. Review modified code against `CODING_STANDARDS.md`.
9. Report results, outstanding issues, and any deviations.

For read-only research or review, leave project files unchanged. Write only the requested deliverables and necessary working files under the assignment directory described below. Respect any limits on source access, web research, and use of other assignments.

You may work autonomously within the approved assignment and architecture.

Escalate:
- Changes to financial algorithms or expected results.
- Conflicts with established architectural decisions.
- Suspected production defects outside the assigned scope.
- Unavoidable changes to public interfaces not explicitly authorized.
- Numerical discrepancies that cannot be explained by approved changes.

Do not conceal or work around such issues merely to complete an assignment.

## Generated Files, Reports, Logs, and Temporary Data

These rules apply to every agent. Authorized edits to project source, tests, and maintained documentation remain in their normal locations.

### Tests Directory

The `tests/` directory is reserved exclusively for:
- Python test source files.
- Maintained test fixtures.
- Explicitly authorized test input files.

NEVER create generated output inside `tests/` or any subdirectory.

This prohibition includes:
- Pytest temporary directories and files.
- Logs and captured terminal output.
- JUnit XML and other test result files.
- HTML, CSV, JSON, and text reports.
- Diagnostic files and execution summaries.
- Generated plots and images.
- Coverage output.
- Bytecode caches.

Do not create directories such as `tests/.pytest_tmp_*`.

Tests that generate files must use pytest's temporary directory facilities, configured to write outside `tests/`.

### Assignment Directory

Place generated files under the sandbox root using this layout:

    <engine>/<YYYY-MM-DD>/<assignment>/

- Use `claude` for Claude and `codex` for Codex. For another engine, use its lowercase name.
- Use the local date when the assignment starts. Keep that date through completion.
- Use a short descriptive assignment name. Create a fresh directory for each independent run. If the name exists, append `-02`, `-03`, etc. Resume an existing directory only when continuing that assignment.
- Keep independent assignments separate. Read another assignment's output only when directed to use it as input.
- Exclude generated directories from synchronization into the authoritative repository.

Examples of independent assignments on the same day:

    claude/2026-12-22/feature_inventory/
    claude/2026-12-22/competitive_analysis/
    codex/2026-12-22/pytest_review/

Create these subdirectories as needed within each assignment directory:

- `reports/` for deliverables, analyses, coverage reports, and JUnit XML.
- `logs/` for captured output, test logs, and diagnostics.
- `tmp/` for disposable files, tool caches, and pytest temporary directories.

Resolve assignment-specific output paths relative to this directory unless the developer explicitly specifies a different location within the sandbox. Never put generated files under `tests/`.

### Pytest Execution

Run pytest from the project root. Set `PYTHONDONTWRITEBYTECODE=1` before running Python, disable the pytest cache provider, and give each invocation a fresh directory under the assignment's `tmp/`. Pytest can erase an existing `--basetemp` directory.

PowerShell example for a new assignment. Substitute the active engine, start date, and assignment name.

    $run = "codex/2026-12-22/pytest_review"
    New-Item -ItemType Directory -Path $run -ErrorAction Stop | Out-Null
    New-Item -ItemType Directory -Path "$run/tmp" | Out-Null
    $env:PYTHONDONTWRITEBYTECODE = "1"
    python -m pytest --basetemp="$run/tmp/pytest-01" -p no:cacheprovider

Use `pytest-02`, `pytest-03`, etc. for subsequent invocations. Append other pytest arguments as needed. Direct JUnit XML to `reports/` and captured output to `logs/`.

### Test Code Requirements

New or modified tests must not hardcode output directories inside `tests/`.

Use pytest's `tmp_path` or `tmp_path_factory` fixtures for generated files.

Do not use the test source directory as a writable scratch directory.

Maintained test fixtures may remain under `tests/`, but generated runtime files must not.

### Completion Checks

1. Check that generated files are confined to the assigned output locations. After testing, inspect `tests/` for unexpected files and directories.
2. Report deliverable paths relative to the sandbox root and identify any violations.
3. Leave pre-existing files intact. Report conflicts instead of silently deleting or overwriting files.
