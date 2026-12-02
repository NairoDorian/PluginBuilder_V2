# Changelog — PluginBuilder_V2

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

> **Sibling project:** [`../Plugin_FFT`](../Plugin_FFT) is the production consumer of this builder
> (FFT analysis CHOP). Cross-repo verification:
> `python dev/ci.py --project ../Plugin_FFT/PluginProjects/FFT`. Several fixes below (notably
> 2.1.1's parameter-definition refresh and the `td_plugin_use_fftw3` `VERSION`/`DYNAMIC` flags)
> were driven by needs discovered while building and hot-reloading that plugin.

---

## [2.4.0] - 2026-12-02

Live TouchDesigner 2025.33230 + `TD_MCP` 1.20.0 audit of the `.tox` / `.toe` binary internals (`PluginBuilder_V2.tox`,
`dev/dev.toe`, `SetSettings.toe`, and `Plugin_FFT.toe`). See `../TD_MCP_LIVE_AUDIT_2026-12-02.md`.

### Fixed
- **Per-frame idle Python overhead in `PluginBuilder_V2.tox` (`builder/execute_output`).** The V1-era Execute DAT still
  ran `onFrameStart` → `CheckAndPrintOutput()` every frame (measured live at 60 calls/sec while idle), completely
  defeating `PluginBuilderExt._poll()`'s self-disarming loop. `execute_output` now disables `framestart`/`frameend` (0
  idle Python calls/sec) and enables `exit` (`onExit` calls `parent(2).close_subprocess()`).
- **Full-repository recursive scans & wrong watch column (`builder/folder_bin`, `source/sync/folder_source`, `select_*`).**
  Both Folder DATs left `rootfolder` empty and recursively scanned the entire project tree (`.git/`, `Backup/`,
  `build/`, `3rdParty/`), while `folder_bin` watched `dateaccessedcol` (disabled by default on Windows NTFS) and matched
  extensionless files (`COPYING`, `VERSION`), and both Select DATs ran unescaped `re.match(...)` on Windows paths.
  `folder_bin` now scopes to `CurrentBinDir` (gated by `CurrentBinDirExists`), watches `datemodifiedcol` + `sizecol`,
  and `select_current_bin` filters `.lower().endswith('.dll')`. `folder_source` scopes to `SourceDir` (gated by
  `SourceDirExists`) with source extensions (`h hpp hxx c cc cpp cxx cu cuh inl json`), and `select_source` filters
  without regex.
- **Underscore & subdirectory filename corruption in source sync (`source/sync/replicator1_callbacks`).** The V1
  expression `me.name.replace('_', '.')` corrupted any source file containing an underscore (`my_helper.h` →
  `my.helper.h`) and broke subdirectories (`sub/nested_file.cpp`). Replicants now store their exact relative path
  (`c.store('relpath', rel)`) and bind `par.file` to `f"{parent(2).SourceDir}/{me.fetch('relpath', '')}"` — live-verified
  with both `my_helper.h` and `sub/nested_file.cpp`.
- **First-run `settings.ini` directory creation bug (`get_settings_path` in `.tox`, `dev/dev.toe`, `SetSettings.toe`).**
  `os.makedirs(os.path.dirname(settings_dir), exist_ok=True)` created `IntentDev/` instead of `IntentDev/PluginBuilder/`.
  Now uses `%APPDATA%` with `os.makedirs(settings_dir, exist_ok=True)`. `get_ext_path` now guards empty/malformed
  settings and normalizes Windows slashes.
- **Extension initialization re-entrancy & load-time file-watch storms (`source/PluginBuilderExt.py`).** Avoided reading
  `CMakeListsDat.text` during `__init__` (which triggered `tdError: Cannot use an extension during its initialization`),
  added `_watches_ready` + `_last_cmake_text` to ignore project-load `syncfile` bursts until `RefreshDats()` settles,
  and guarded empty `Pluginname` in `CMakeListsPath`/`SourceDir`/`CurrentBinDir`.
- **Animated mirrored parameter enable-sync churn (`source/PluginBuilderExt.py`).** Live TD probing showed expressions on
  continuous mirrored parameters (e.g. `Warp`) queued `_schedule_enable_sync()` 60+ times/sec. `OnParValueChange` now
  throttles enable-sync to 0.5 s for `EXPRESSION`/`EXPORT` continuous parameters while keeping 2-frame sync for
  interactive edits and discrete parameters (`Toggle`, `Menu`, `StrMenu`, `Int`, `Pulse`).
- **Orphaned empty `Custom` page & missing `Refreshcustompars` pulse (`source/PluginBuilderExt.py`).**
  `sync_custom_parameters()` now drops an empty `Custom` tab when the plugin defines its own named pages, and
  `_ensure_status_pars()` creates the `Refreshcustompars` pulse on the `Status` page.
- **Stale `dev/dev.toe`, dead `master_source1` bloat, and embedded machine paths.** Rebuilt `dev/dev.toe` from 2024 V1
  to 2025.33230 V2.4.0, linked `PluginBuilderCore` & `ParamGen` DATs + `build_errors` tableDAT inside `builder/`, cleared
  10 KB of dead 2023 code in `master_source1`, updated `dev/deploy.py`, and sanitized embedded `builder/settings` text in
  `PluginBuilder_V2.tox`, `dev/dev.toe`, and `SetSettings.toe` offline via `TD_MCP` `toe_writer`.

### Verified
- Live TouchDesigner 2025.33230 via `TD_MCP` 1.20.0: `PluginBuilder_V2.tox` reports **0 errors, 0 warnings**, `health`
  `clean=true` (`0 cooked during check`), `validate_network` `0 issues`, **0 idle `CheckAndPrintOutput` calls/sec**,
  underscore + nested source replication verified (`my_helper.h` & `sub/nested_file.cpp`), and zero leaked user paths in
  `.tox`/`.toe` files via `toe_reader`.
- Headless unit tests: **68/68 OK** (`-W error::ResourceWarning`); `dev/ci.py --all --cuda`: **9/9 templates, 0 warnings**.

---

## [2.3.0] - 2026-12-02

Full upstream & reference-project sync and audit (`../UPSTREAM_AND_AUDIT_2026-12-02.md`), incorporating findings from
Derivative's November 2026 official CMake migration (`TouchDesigner/CustomOperatorSamples` `cmake-migration` and
`CUDA13` branches: `TouchDesignerCustomOP.cmake` / `TouchDesignerCUDAToolkit.cmake`) and `DarienBrito/EssentiaTD`
(`v2.1.0` + `fix/config-failure-diagnostics`).

### Fixed
- **CMake backslash escape error on newly created projects (`source/CMakeBlocks.py`).** `PluginBuilderExt.create_plugin`
  passes `os.path.normpath`'d Windows paths with backslashes (`C:\Users\...`), which were written verbatim into
  `set(PLUGIN_BUILDER_DIR "...")` in generated `CMakeLists.txt` — causing CMake escape-sequence syntax errors (`\U`,
  `\P`, `\T`) on standalone configures. `CMakeBlocks.assemble()` now normalizes backslashes to forward slashes.
- **`RelWithDebInfo` and `Debug + ASAN` MSVC compile/link errors (`cmake/TDPlugin.cmake`).**
  `CMAKE_MSVC_DEBUG_INFORMATION_FORMAT` emitted `/ZI` (`EditAndContinue`) for `RelWithDebInfo` (fatal MSVC `D8016`
  conflict with `/O2` from `td_plugin_optimize`) and for `Debug` with `TD_PLUGIN_ASAN=ON` (incompatible with
  `/fsanitize=address` and `/INCREMENTAL`). `RelWithDebInfo`, `Release`, `TD_PLUGIN_ASAN=ON`, and CUDA targets now use
  `ProgramDatabase` (`/Zi`), and `TD_PLUGIN_ASAN=ON` links with `/INCREMENTAL:NO`.
- **Debug CRT / `Py_DEBUG` ABI mismatch for Python and OpenCV plugins (`cmake/TDPlugin.cmake`).** Learned from
  Derivative's `TouchDesignerCustomOP.cmake`: TouchDesigner ships Release builds of Python and OpenCV; building a
  plugin in `Debug` with `/MDd` defined `_DEBUG` -> `Py_DEBUG` (different `PyObject` layout and `python3XX_d.lib` link
  failure at load time). `td_plugin_use_python` and `td_plugin_use_opencv` now set
  `MSVC_RUNTIME_LIBRARY "MultiThreadedDLL"` on MSVC, and `td_plugin_use_python` defines `Py_NO_LINK_LIB`.
- **Console targets still inherited `TD_PLUGIN_FFTW3_DYNAMIC=1` (`cmake/TDPlugin.cmake`).** `_td_add_console()` called
  `list(REMOVE_ITEM _defs TD_PLUGIN_FFTW3_DYNAMIC)` while `td_plugin_use_fftw3(... DYNAMIC)` defines
  `TD_PLUGIN_FFTW3_DYNAMIC=1`. Now stripped with a regex filter (`^TD_PLUGIN_FFTW3_DYNAMIC(=.*)?$`).
- **Standalone deploy failed on a second hot-swap while `.old` was mapped (`cmake/TDDeploy.cmake`, `cmake/TDPlugin.cmake`).**
  `TDDeploy.cmake` only tried a single `.old` slot and failed `file(RENAME)` once TouchDesigner held `.old` open. It now
  cleans unlocked `.old*` leftovers and probes `.old`, `.old1` .. `.old50` (matching `PluginBuilderCore._free_old_slot`).
  `td_add_plugin` clears stale `<name>_runtime_dlls.txt` manifests on reconfigure, and standalone runtime-DLL staging
  deploys via `TDDeploy.cmake`.
- **Cancelling a running build reported `BUILD FAILED` + COMP error (`source/PluginBuilderCore.py`, `source/PluginBuilderExt.py`).**
  `BuildRunner.kill_current()` terminated the process tree without setting `job.cancelled = True`, so `on_done` treated
  the non-zero exit as a build failure. `kill_current()` now marks the running job cancelled under `_lock`, `_run_job()`
  guards pre-spawn races, `_worker()` drains already-queued jobs if `_env_factory()` fails (preventing a permanent
  `busy=True` hang), and `build_plugin` / `run_tests` / `install_plugin` `on_done` callbacks handle `job.cancelled`.
- **Compiler errors printed on one concatenated line (`source/PluginBuilderExt.py`).** `compile_plugin()` called
  `print(line, end='')` on strings with no trailing newline.
- **`install_plugin()` hardcoded `~/Documents` (`source/PluginBuilderCore.py`, `source/PluginBuilderExt.py`).** Added
  `windows_documents_dir()` using a private `ctypes.WinDLL('shell32')` `SHGetFolderPathW(CSIDL_PERSONAL)` query so
  OneDrive-redirected Documents folders resolve accurately with zero subprocess overhead.
- **`_do_copy_plugin()` lost `force=True` on retry and passed relative paths to the worker thread (`source/PluginBuilderExt.py`).**
  Retry runs now forward `force`, all staging paths are resolved to absolute paths on the main thread before handing off
  to the worker (protecting against TD process-CWD drift), and `loader_op` is re-resolved in `_do_copy_plugin()` and
  `_sync_enable_states()`.
- **Parameter mirroring edge cases (`source/PluginBuilderExt.py`).** `_bind_components()` now resolves `ParMode` via
  `_par_mode()` instead of bare global `ParMode`; `sync_custom_parameters()` recreates mirrored parameters when tuplet
  size changes (e.g. `Float` x1 -> `Float` x2); `OnParPulse()` schedules an enable-state sync after forwarding a plugin
  pulse.
- **`find_visual_studio()` ran `vswhere.exe` twice and omitted `-requires` on the second call (`source/PluginBuilderCore.py`).**
  Now runs a single `-format json` call with `-requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64`, cutting
  latency in half and guaranteeing `installationPath` and `displayName` come from the same VS instance.
- **Diagnostic parser gaps (`source/PluginBuilderCore.py`).** `parse_diagnostics()` now parses MSVC command-line
  diagnostics (`cl : Command line error/warning Dxxxx`), `nvcc fatal : ...` and `#code` lines, and flushes CMake
  error blocks *after* capturing their indented message so distinct CMake errors on the same line are not deduplicated
  away.
- **`capture_vc_env()` Windows env key case collisions (`source/PluginBuilderCore.py`).** Case-insensitive deduplication
  when merging `extra_env` / `job.env_extra`.
- **NaN-safe float clamping in `ParamGen` (`source/ParamGen.py`).** Clamped float reads now check `std::isfinite(raw)`
  before `std::clamp` (falling back to the default on `NaN`/`inf` instead of passing `NaN` through). Added `validate()`
  checks for `clamp[0] > clamp[1]`, `min > max`, and duplicate menu item names.
- **`CMakePresets.json` x64 architecture inheritance (`source/CMakePresets.json`).** Moved
  `"architecture": {"value": "x64", "strategy": "external"}` into `windows-base` so `release` and `relwithdebuginfo`
  presets inherit x64 alongside `debug`.
- **Template fixes (`templates/`).**
  - `BasicDAT`: migrated from deprecated `inputs->enablePar()` inside `execute()` to Common API 3
    `setParameterEnableStates()` (matching `BasicCHOP` and `CHOPWithPythonClass`); fixed signed/unsigned comparison.
  - `RealtimeCHOP`: added `sanitizedCookRate()` (EssentiaTD F3), audio-time `dtMs` for audio-rate inputs (EssentiaTD /
    Plugin_FFT v2.13), guarded `Job::fill()` against `memcpy(nullptr, ..., 0)` UB when `n == 0`, and suppressed
    intentional MSVC `C4324` alignment-padding warnings on `rt::TripleBuffer`.
  - `SimpleShapesPOP`: added missing null check after `myContext->createBuffer()` in `createBuffer()`.

### Added
- **CUDA 13 & TouchDesigner 2026 forward compatibility (`cmake/TDPlugin.cmake`).**
  - `td_plugin_use_cuda`: CUDA 13 `CUDA_RUNTIME_LIBRARY None` (hybrid driver runtime, avoiding deprecated
    `-cudart=shared` warnings), `CUDA_STANDARD 17`, PTX forward-compat (`90-virtual` / `120-virtual`),
    `TD_CUDA_ALLOW_UNSUPPORTED_COMPILER` option, and an explicit error when pairing CUDA 12 with Visual Studio 2026
    (`MSVC_VERSION >= 1950`).
  - `td_plugin_use_python`: supports both TD 2026 (`<TD>/bin/include` + `<TD>/bin/libs`, including free-threaded
    `python3XXt` / `Py_GIL_DISABLED=1`) and TD 2025 / vendored `3rdParty/Python`.
  - `td_plugin_use_opencv`: supports `include/opencv5` (TD 2026) and `include/opencv4` / `include` (TD 2025), reading
    `CV_VERSION_{MAJOR,MINOR,REVISION}` from `opencv2/core/version.hpp` to version-match `COMPONENTS`.
- **Strict `/W4` SDK header isolation & opt-in Unicode (`cmake/TDPlugin.cmake`).** SDK and 3rdParty include directories
  are marked `SYSTEM PRIVATE` and `TD_PLUGIN_WARNINGS=ON` passes `/external:anglebrackets /external:W0` on MSVC so `/W4`
  reports plugin warnings without 40+ Derivative header `C4100` warnings. Added `TD_PLUGIN_UNICODE` option (default
  `OFF` for backward compatibility with existing ANSI-tool consumers like `Plugin_FFT`).
- **IDE ergonomics (`cmake/TDPlugin.cmake`, `source/launch.vs.json`).** `source_group` organization (`Headers`,
  `Sources`, `CUDA`), `VS_DEBUGGER_COMMAND` + `VS_DEBUGGER_ENVIRONMENT "TOUCH_TEXT_CONSOLE=1"` when TD is detected, and
  `"env": {"TOUCH_TEXT_CONSOLE": "1"}` in `source/launch.vs.json`.
- **`ParamGen` `header` type & `help` tooltips (`source/ParamGen.py`).** Supports visual section headers (`appendHeader`)
  and per-parameter `help` strings.
- **Expanded `dev/ci.py` & GitHub Actions CI (`.github/workflows/ci.yml`).** Added `--cuda`, `--config` (repeatable:
  `Release`, `Debug`, `RelWithDebInfo`), `--template`, `--warnings`, and `--asan` to `dev/ci.py`, plus a `windows-latest`
  CI workflow.

### Removed
- Removed tracked 2024 TouchDesigner auto-backups `dev/dev.160.toe` and `dev/dev.161.toe`.

### Verified (2026-12-02, VS 2026 / MSVC 19.52.37029, CMake 4.4.4, Ninja 1.13.2, CUDA 13.5.37, TD 2025.33230)
- **63 unit tests OK** (`python -W error::ResourceWarning -m unittest discover -s tests -v`, +10 new tests).
- **`dev/ci.py --all --cuda`**: all **9/9 templates** (7 non-CUDA + `CudaTOP` + `CudaPOP`) build with **0 warnings**;
  `RealtimeCHOP` `ctest` 100% passed.
- **Multi-config & hardening**: `CHOPWithPythonClass [Debug]` (0 warnings), `RealtimeCHOP [RelWithDebInfo]` (0 warnings,
  ctest OK), `RealtimeCHOP [Debug + ASAN]` (0 warnings, ctest OK), `RealtimeCHOP [Release + /W4]` (0 warnings, ctest OK).
- **`TDDeploy.cmake`**: multi-slot locked `.old` -> `.old1` fallback and SHA-256 unchanged short-circuit verified.
- **Cross-repo `Plugin_FFT` (`v2.14.0`)**: `dev/ci.py --project ../Plugin_FFT/PluginProjects/FFT` builds `FFT.dll` +
  `fft_tests` + `fft_bench` + probes with **0 warnings**, `fft_tests` **100% passed**, `Plugin_FFT` git tree untouched.

---

## [2.2.2] - 2026-11-19

### Changed
- **`PluginBuilder_V2.tox` is the distributable.** It was re-exported from a live V2 session (2.2.1); the 2024
  upstream `PluginBuilder.tox` is removed from the tree (it is in git history) so nobody installs the stale one.
  `dev/deploy.py` now writes `PluginBuilder_V2.tox`; the README points to it.

### Fixed
- **Cancel no longer misses a job the worker has just dequeued.** `cancel_pending()` decided from what was still
  in the queue; a job taken by the worker but not yet started escaped and ran. It now cancels everything in
  `_pending` under the lock, and a shutdown sentinel found in the queue is put back.
- **Re-baking keeps the baked node's wires and position.** Bake for Performance destroyed an existing
  `<name>_baked` and created an unwired one at the default position, silently disconnecting a show from the
  plugin. Wires in and out are now restored (the connector calls `_recreate_loader_node` uses) and the log says
  how many.

### Added
- **Licensing:** your copyright line in `LICENSE` (MIT) for the V2 work, and `THIRD_PARTY_NOTICES.md` — what the
  MIT license does *not* cover: `include/` and the Derivative-sample templates (Derivative's Shared Use License),
  `3rdParty/opencv` (OpenCV 4.8.0, Apache-2.0) and `3rdParty/Python` (CPython 3.11, PSF License).

### Tests
- 53 unit tests (+2: the dequeued-job cancel, and a re-bake that must keep position and both wires, against a
  wired fake network).

---

## [2.2.1] - 2026-11-18

Release-prep audit of both repositories: `../RELEASE_AUDIT_2026-11-18.md`.

### Fixed
- **A failed hot reload no longer counts as loaded.** `_do_copy_plugin` recorded the new DLL's hash after
  `_reload_loader_fresh` even when that rolled back to the previous DLL, so the next copy of the very same DLL was
  skipped as "unchanged" although it had never loaded. `_reload_loader_fresh` now returns whether the new DLL
  loaded, and the hash is recorded only then.
- **Cancel Build kills the whole build.** `BuildRunner.kill_current()` killed only the direct child; cmake / ninja /
  cl.exe kept running (holding `.obj` / `.pdb` locks) until the runner shut down, and the orphans kept the output
  pipe open, so the cancelled job could not even report done. It now terminates the job object, i.e. the
  running build's whole process tree.
- **`WindowsJobObject` declares its kernel32 signatures** (a private `ctypes.WinDLL`, so no other Python in the
  TouchDesigner process is affected). HANDLEs were passed and returned as 32-bit C ints.
- **`dev/ci.py --project` no longer reconfigures the project's own `build/`.** It passed
  `-DPLUGIN_DIR=<project>/__deploy__`, which stayed in that build tree's CMake cache: every later standalone build
  of the project then deployed to `__deploy__` instead of `__Plugins__/<name>`, and TouchDesigner kept loading a stale
  DLL. Existing projects are now built in `<project>/build/ci`. Its `TD_SAMPLES_DIR` default is the newest
  installed TouchDesigner (`find_td_installs`) instead of an unversioned path a 2025 install does not have.
- **Bake for Performance writes a project-relative DLL path**, like `plugin_loader`. The absolute path broke the
  baked node as soon as the `.toe` moved to another folder or machine.

### Changed
- **`vswhere` runs only when it is needed.** Toolchain discovery ran it (two child processes, ~250 ms measured) on
  TouchDesigner's main thread at every extension init, even when settings.ini named every tool. It now runs only
  when a tool is missing from settings.ini / PATH, and at most once.

### Tests
- 51 unit tests (46 + 5): Cancel kills a grandchild process (Windows; the test fails against the 2.2.0 behaviour),
  `vswhere` is skipped / run once, and three Ext reload tests (success → True, a rolled-back load → False with the
  previous DLL restored and loaded, no loader → False). A pre-existing unclosed-file `ResourceWarning` in the
  RealtimeCHOP scaffold test is fixed; the suite is clean under `-W error::ResourceWarning`.
- `dev/ci.py --all`: every non-CUDA template builds with 0 warnings on MSVC 14.52.37025; RealtimeCHOP's ctest passes.
  `dev/ci.py --project ../Plugin_FFT/PluginProjects/FFT`: build (0 warnings) + ctest pass.

### Still open
- `PluginBuilder.tox` (2024-04-20) and `dev/dev.toe` (2024-07-08) still need a re-export from a live session
  (`dev/deploy.py`). This is the release blocker for distributing the `.tox`.
- The live enable-state mirror (2.2.0) is still not confirmed in TouchDesigner.

---

## [2.2.0] - 2026-11-08

### Added
- **Live enable-state mirror.** A plugin greys parameters out with `setParameterEnableStates` (C++ API
  Common 3) on the hidden `plugin_loader`. The COMP's mirrored parameters copied `enable` / `readOnly` only
  during a full `sync_custom_parameters` (init, reload, Refreshcustompars), so a plugin's greying rules never
  showed on the COMP while you edited it. Now an edit of any mirrored parameter queues **one** deferred pass
  (`_sync_enable_states`, `run(..., delayFrames=2)`, coalesced) that copies just those two attributes, loader
  → mirror. Nothing runs per frame when idle; a pass that finds nothing changed writes nothing. Plugin_FFT
  2.13's Multi-FFT ("Window Sampling is taken over") is the first rule that depends on it.

### Recorded here for the first time (shipped in `24b8ff5`, 2026-09-23, previously in no CHANGELOG entry)
- Off-thread staging and install: rename-in-place deploy, a size+mtime fast path for files older than 2 s,
  a runtime-DLL manifest, and fresh-loader reload with a parameter snapshot/restore.
- **ParamGen** (`source/ParamGen.py`, `dev/gen_parameters.py`): `parameters.json` → `Parameters.h/.cpp`;
  Generate Parameters and Bake for Performance pulses.
- **RealtimeCHOP template** (core header, tests, bench) and a NOTES.md per template; the templates build
  warning-free.
- `cmake/TDPlugin.cmake`: `td_plugin_optimize REALTIME`, `td_plugin_add_bench GATE` (ctest label `perf`),
  `cmake/td_runtime/td_cpu_guard.h`; CUDA enabled at directory scope, MSVC flags scoped to CXX.
- `include/`: SDK headers synced to TouchDesigner 2025.33230 (Common API 3, `BitMaskFlags.h`).
- `dev/ci.py` runs each project's ctest (the `perf` label is excluded).

### Tests
- 46 unit tests (45 + `test_enable_states_follow_the_loader_after_an_edit`: one queued pass per burst of
  edits, enable/readOnly copied, 0 writes in the steady state).

### Still open
- **Not yet confirmed in TouchDesigner** that the CPlusPlus CHOP host applies `setParameterEnableStates` to
  the loader's custom parameters at a point the 2-frame delay catches. If it does not, the delay is the knob
  (`ENABLE_SYNC_DELAY_FRAMES`); the fallback is evaluating a ParamGen spec's `enable_if` rules in Python.
- `PluginBuilder.tox` (2024-04-20) and `dev/dev.toe` (2024-07-08) still need a re-export from a live session.

---

## [docs] - 2026-09-22 — documentation pass (shipped in `24b8ff5`; no version bump)

### Documentation
- **Docs refresh pass.** README and AUDIT brought up to date with the code as of 2.1.4:
  test count corrected **23 → 29** (the 2.1.3 suite), AUDIT dated and annotated with the
  2.1.1–2.1.4 delta, source-map table added to README, and a *Relationship to Plugin_FFT*
  section added to both README and a new AUDIT §6 documenting the cross-repo contract
  (CMake module, manifest, `__Plugins__/` layout, `ci.py --project`, hot-reload feedback loop).
- **Code comments.** Extensive explanatory comments added throughout `source/`, `dev/`,
  `tests/`, `cmake/` and `templates/` (no logic changes).

---

## [2.1.4] - 2026-09-14

### Fixed
- **Header parameters excluded from parameter binding and persistence.** `Header` / `Header2` styles are
  now treated identically to `Pulse` in `_bind_components` (no `bindExpr`, no `ParMode.BIND`), and in
  `is_persisted_par` / `snapshot_par` (headers are visual labels with no value to mirror). Previously the
  sync silently attempted to bind headers, relying on the swallowed `try/except`. (§6.1C)

## [2.1.3] - 2026-09-13

### Fixed
- **Build-queue guard always-True bug.** `any(True for _ in [0])` — which always passed — replaced with
  a real early return; stale-plugin_loader_fresh tolerance, DLL-map failure rollback, re-resolve/
  defensive fallback and per-wire failure logging all hardened. `dedupe_consecutive` added for MSVC
  repeat-diagnostics during batch builds.
- 6 new pure tests for par persistence + dedupe → 29/29 green.

## [2.1.2] - 2026-09-12

### Fixed
- **Hot-reload hardening in `PluginBuilderExt`.** Built-in parameters now persisted across a fresh-node
  reload; stale-`plugin_loader_fresh` tolerance; DLL-map failure rollback with re-resolve/defensive
  fallback; per-wire failure logging.

---

## [2.1.1] - 2026-09-10

### Fixed
- **Hot reload now refreshes parameter definitions.** TouchDesigner keeps the parameter objects of a C++ OP across
  a plugin re-init: `setupParameters()` adds new parameters, but an existing one keeps its stored definition, so a
  changed menu entry / label / range only appeared after restarting TouchDesigner (seen with the FFT plugin's new
  `FFT Planner = Patient` entry). Every reload (automatic after a build, and `Force Reload Plugin`) now unloads the
  plugin first, recreates the `plugin_loader` node (same name, position and wires) when TouchDesigner kept the
  parameter objects, loads the new DLL, and restores every custom parameter value / expression / binding (menu
  values by entry name). The log reports added / removed parameters and changed menus.

## [2.1.0] - 2026-08-26

### SDK
- **C++ API 10 headers** (CHOP 10 / TOP 12 / SOP 4 / DAT 4 / POP 1, Common 2) synced from TouchDesigner
  2025.33070 `Samples/CPlusPlus` by the new `dev/sync_templates.py`; `include/sdk_versions.json` records what is
  vendored and the extension warns at init when the running TouchDesigner ships different versions.
  (2.0.0 claimed a "2026.20000 SDK sync" but still carried the API-9 headers.)
- All templates regenerated from the installed samples with `setAPIVersion()`, `opHelpURL` and metadata placeholders;
  **new POP templates** `SimpleShapesPOP` and `CudaPOP`. Templates are described by `templates/<Name>/template.json`
  and discovered at runtime (the template menu is populated from them).

### Build system
- **`cmake/TDPlugin.cmake`** shared module (`td_add_plugin`, `td_plugin_optimize`, `td_plugin_use_fftw3/cuda/python/opencv`,
  `td_plugin_add_runtime_dll`, `td_plugin_add_test`, `td_plugin_add_bench`) + `cmake/TDDeploy.cmake`
  (rename-in-place deploy for standalone builds). Generated `CMakeLists.txt` is 15 lines and includes the module,
  so fixes reach existing projects on their next configure.
- `-DPLUGIN_BUILDER_DIR` / `-DPLUGIN_DIR` passed by PluginBuilder are honoured (2.0.0 baked absolute paths with
  `CACHE … FORCE`, silently ignoring both). `PLUGIN_BUILDER_DIR` can also come from the environment.
- `compile_commands.json` exported on every configure; `/Zi` only for Debug/RelWithDebInfo, `/INCREMENTAL:NO` for
  Release; `_USE_MATH_DEFINES`, `/utf-8`, `/Zc:__cplusplus`, optional `/W4 /permissive-` (`TD_PLUGIN_WARNINGS`)
  and `/fsanitize=address` (`TD_PLUGIN_ASAN`); CUDA architectures 75…120; explicit `python3xx.lib` link.
- `plugin.json` manifest per project (family, optype, template, features, API versions); the legacy
  `# {'plugin_type': …}` header is still written and read.

### Extension (`source/PluginBuilderExt.py`, `source/PluginBuilderCore.py`)
- **Build runner with exit codes**: `vcvarsall` is captured once into an environment, cmake/ninja/ctest run as
  individual jobs inside a Windows job object (children die with the runner), output is drained on the main thread,
  and every job reports success/failure and duration. Compiler/linker/CMake/Ninja diagnostics are parsed into
  `builder/build_errors` and surfaced as COMP errors; new **Status** page (`Build Status`, `Last Build`,
  `Loaded DLL`, `Cancel Build`, `Clean Build Dir`, `Force Reload Plugin`, `Run Tests`).
- **Hot reload without an unload gap**: the built DLL is hashed (no reload when unchanged), the loaded DLL is
  renamed to `.old` and the new one copied in (Windows allows renaming a mapped DLL), then the loader re-inits.
  Runtime DLLs staged next to the plugin (e.g. `libfftw3f-3.dll`) are deployed the same way. `file_locked()`
  now tests for write access (a mapped DLL is readable, so the old check never detected locks).
- **Parameter mirroring** keeps the plugin's parameter **pages** (`MirrorPages` option), groups vector
  components through `tupletName`, copies menus before values, uses a signature to skip rebuilds when nothing
  changed, and re-binds cheaply otherwise.
- **Graceful configuration**: missing/invalid `settings.ini` no longer kills the extension; only
  `PluginBuilderDir` is required — `vcvarsall`, `ninja` and `cmake` are discovered via `vswhere`, `PATH` and the
  Visual Studio-bundled tools. Lazy runner start; no CMake configure at every init (inputs are hashed).
- Plugin name validation and opType sanitisation (`FFT_v2` → `Fftv2`) with a built-in operator collision check;
  `TDProjectName` handles dotted names; `Compile On Update` is respected by `OnSourceUpdate`; repeated saves
  during a build coalesce into one rebuild; `.vscode/` generated per project.
- POP loader support (`cplusplusPOP`) when the running TouchDesigner has it.
- The extension loads `PluginBuilderCore` / `CMakeBlocks` from `PluginBuilderDir/source` on disk, so a stale
  DAT inside the `.tox` can no longer shadow the current code.

### Tooling
- `tests/test_core.py` — 23 headless unit tests (naming, settings, templates, manifests, diagnostics, runner,
  hot-swap, SDK versions, VS Code rendering).
- `dev/ci.py` — scaffolds every template, configures + builds the non-CUDA ones and optional existing projects
  (`--project`), usable in GitHub Actions `windows-latest`.
- `dev/sync_templates.py` — regenerates `include/` and `templates/` from an installed TouchDesigner.
- `dev/deploy.py` verifies the code DATs are file-linked and strips `__pycache__` before exporting the `.tox`.

### Docs
- README rewritten; AUDIT.md replaced by a current-state audit; settings template documents the optional keys.

---

## [2.0.0] - 2026-07-24

- Dynamic parameter mirroring onto the COMP's `Custom` page with BIND expressions and vector support.
- Targeted loader re-init instead of recursive COMP cooking; persistent `cmd.exe` + `vcvarsall` subprocess with
  auto-restart; debounced DLL copy with file-lock retries; `ast.literal_eval` for the CMake header comment;
  `CONFIGURE_DEPENDS` globbing; tagged logging.
