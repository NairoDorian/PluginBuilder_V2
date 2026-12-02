# PluginBuilder_V2 — Architecture & Audit (refreshed 2026-12-02 / v2.4.0)

> Scope: what the repository contains and does today, verified by the 68-test headless suite
> (`python -W error::ResourceWarning -m unittest discover -s tests -v`), `dev/ci.py --all --cuda`
> (all 9 templates, 0 warnings), live TouchDesigner 2025.33230 verification of `PluginBuilder_V2.tox`,
> `dev/dev.toe`, `SetSettings.toe`, and `Plugin_FFT.toe` via `TD_MCP` 1.20.0, multi-config checks
> (`Debug`, `RelWithDebInfo`, `Debug+ASAN`, strict `/W4`), and the cross-repo `Plugin_FFT` build + `ctest`
> on Windows 11 / Visual Studio 2026 (MSVC 19.52.37029) / CMake 4.4.4 / Ninja 1.13.2 / CUDA 13.5.37 /
> TouchDesigner 2025.33230.
>
> For the comparative study against upstream and references, see `../UPSTREAM_AND_AUDIT_2026-12-02.md`;
> for the live TouchDesigner / `.tox` / `.toe` audit via `TD_MCP`, see `../TD_MCP_LIVE_AUDIT_2026-12-02.md`.

## 1. Layout

```text
PluginBuilder_V2/
├── .github/workflows/ci.yml    # GitHub Actions Windows CI (unit tests, all non-CUDA templates, Debug/RelWithDebInfo)
├── cmake/
│   ├── TDPlugin.cmake          # shared module: td_add_plugin, td_plugin_use_*, td_plugin_optimize, test/bench
│   ├── TDDeploy.cmake          # multi-slot (.old..old50) rename-in-place deploy for standalone builds
│   └── td_runtime/td_cpu_guard.h  # AVX2+FMA / AVX-512F runtime CPU guard
├── include/                    # TouchDesigner 2025.33230 SDK headers (CHOP 10 / Common 3 + BitMaskFlags.h)
├── source/
│   ├── PluginBuilderCore.py    # TouchDesigner-independent logic (tested headlessly)
│   ├── PluginBuilderExt.py     # TouchDesigner COMP extension adapter
│   ├── CMakeBlocks.py          # generator for the ~15-line per-project CMakeLists.txt
│   ├── ParamGen.py             # parameters.json -> Parameters.h/.cpp (NaN-safe clamps, headers, enable_if)
│   └── CMakePresets.json / launch.vs.json
├── templates/<Name>/           # 9 scaffolds (BasicCHOP, CHOPWithPythonClass, RealtimeCHOP, BasicDAT,
│                               # CPUMemoryTOP, CudaTOP, SimpleShapesSOP, SimpleShapesPOP, CudaPOP)
├── tests/
│   ├── test_core.py            # Core, CMakeBlocks, ParamGen, BuildRunner, diagnostics, deploy tests
│   └── test_ext.py             # Ext smoke tests against a fake TouchDesigner surface (mirroring, reload, callbacks)
├── dev/                        # ci.py, sync_templates.py, deploy.py, gen_parameters.py, settings_template.ini, dev.toe
├── 3rdParty/{opencv, Python}   # fallback headers/import libs (TD's own install is preferred when present)
├── PluginBuilder_V2.tox, SetSettings.toe, README.md, CHANGELOG.md, LICENSE, THIRD_PARTY_NOTICES.md
```

Sibling consumer (outside this tree): `../Plugin_FFT/PluginProjects/FFT` — production FFT CHOP exercised by
`python dev/ci.py --project ../Plugin_FFT/PluginProjects/FFT`.

## 2. Data flow

```text
settings.ini ─▶ parse_settings ─▶ discover_toolchain (settings > PATH > lazy single-call vswhere -format json)
Create Plugin ─▶ validate name / sanitize opType ─▶ CMakeBlocks.assemble (forward-slash paths) + plugin.json + IDE files + template sources
              ─▶ BuildRunner (WindowsJobObject): [configure] cmake -B build -G Ninja -DPLUGIN_BUILDER_DIR=...
              ─▶ [build] ninja -C build ─▶ exit code + parsed diagnostics (MSVC/cl/LNK/CMake/Ninja/NVCC) ─▶ Status page / build_errors DAT
Source save   ─▶ OnSourceUpdate (if Compile On Update) ─▶ [build] (coalesced) ─▶ off-thread staging job (absolute paths)
Hot reload    ─▶ safe_replace_file (.old..old50, size+mtime+SHA-256) ─▶ _reload_loader_fresh (recreate if TD kept stale pars, rollback on failure)
Mirror        ─▶ sync_custom_parameters (page-preserving, tuplet-size aware, BIND) + coalesced _sync_enable_states (2-frame delay)
Install       ─▶ off-thread copy to Windows Known Folder Documents/Derivative/Plugins/<Name>/ (honours OneDrive redirection)
Bake          ─▶ standalone cplusplus<Family> node next to COMP (project-relative DLL, constant values, preserves position & wires)
```

## 3. Contracts a plugin project relies on

| Contract | Where |
|---|---|
| `include(${PLUGIN_BUILDER_DIR}/cmake/TDPlugin.cmake)` + `td_add_plugin(<Name> FAMILY <fam>)` | generated `CMakeLists.txt` |
| Output at `build/bin/<Config>/<Name>.dll`; declared runtime DLLs listed in `build/<Name>_runtime_dlls.txt` | `TDPlugin.cmake` |
| `PLUGINBUILDER_BUILD=1` in the environment -> CMake skips its own POST_BUILD deploy | `TDPlugin.cmake` / `BuildRunner` env |
| `plugin.json` (`name`, `family`, `optype`, `features`, `deps`); legacy `# {'plugin_type': ...}` header still parsed | `PluginBuilderCore.read_plugin_manifest` |
| `__Plugins__/<Name>/<Name>.dll` is what `plugin_loader` and `<Name>_baked` point at (project-relative) | `PluginBuilderExt` |
| Release CRT (`MultiThreadedDLL`) forced for Python & OpenCV targets so Debug builds stay ABI-compatible with TD | `TDPlugin.cmake` |
| `TD_SDK_INCLUDE_DIR` and 3rdParty headers marked `SYSTEM` (`/external:W0` under `TD_PLUGIN_WARNINGS=ON`) | `TDPlugin.cmake` |
| `TD_PLUGIN_UNICODE` opt-in (`OFF` by default) so existing ANSI console tools (e.g. `Plugin_FFT` tests/probes) never break | `TDPlugin.cmake` |

## 4. Comparison with upstream (`IntentDev/PluginBuilder`) and Derivative (`CustomOperatorSamples`)

- **Upstream (`IntentDev/PluginBuilder`, HEAD `65a56b2`, 2024-07-08):** No upstream commits since 2024. V2 is a full
  architectural evolution (Core/Ext split, `TDPlugin.cmake`, `BuildRunner` + `WindowsJobObject`, API 10 / Common 3
  headers, POP & `RealtimeCHOP` templates, `ParamGen`, live enable-state mirror, Bake for Performance, 63 tests, CI).
- **Derivative `CustomOperatorSamples` (`cmake-migration` `9ad4dd9` & `CUDA13` `d9d538b`, Nov 2026):** Derivative
  adopted a CMake-first sample framework (`TouchDesignerCustomOP.cmake`, `TouchDesignerCUDAToolkit.cmake`). Key
  hardening lessons adopted into `TDPlugin.cmake` 2.3.0:
  - Release CRT (`MultiThreadedDLL`) + `Py_NO_LINK_LIB` for Python & OpenCV in Debug builds;
  - TD 2026 Python (`bin/include`, `bin/libs`, free-threaded `3.xxt` / `Py_GIL_DISABLED=1`) and OpenCV 5 (`include/opencv5`, `version.hpp` matching);
  - CUDA 13 `CUDA_RUNTIME_LIBRARY None` (hybrid driver runtime) + CUDA 12/VS 2026 incompatibility guard + `TD_CUDA_ALLOW_UNSUPPORTED_COMPILER`;
  - Windows Known Folder `Documents` resolution (honouring OneDrive redirection) in `install_plugin()`;
  - `source_group`, `VS_DEBUGGER_COMMAND`, and `TOUCH_TEXT_CONSOLE=1` in VS launch/debugger settings.

## 5. Known limitations / open items

- **Windows only** (macOS `.plugin` bundle and Metal ObjC++ support exist in Derivative's `TouchDesignerCustomOP.cmake`
  and could be ported if macOS support is needed).
- **`PluginBuilder_V2.tox` embedded fallback DATs**: the `.tox` loads `source/*.py` from `PluginBuilderDir/source` on
  disk at init, so 2.3.0 Python changes are live immediately; re-running `dev/deploy.py` inside `dev/dev.toe` on the
  next TouchDesigner session will also refresh the embedded fallback copy inside the `.tox`.
- **GitHub Actions CUDA builds**: `windows-latest` runners do not ship a CUDA Toolkit; CUDA templates are verified
  locally via `python dev/ci.py --all --cuda` (passing on CUDA 13.5 + VS 2026).
- **Live TD confirmation**: the 2.2.0 live enable-state mirror (`_sync_enable_states`) and 2.3.0 `BasicDAT`
  `setParameterEnableStates` migration are verified headlessly against fake TD objects; confirm visually in TD on next
  interactive session.

## 6. Relationship to `../Plugin_FFT` (joint contract)

| Shared piece | PluginBuilder side | Plugin_FFT side |
|---|---|---|
| CMake module | `cmake/TDPlugin.cmake` (`td_add_plugin`, `td_plugin_use_fftw3`, `td_plugin_optimize`) | `PluginProjects/FFT/CMakeLists.txt` includes it via `PLUGIN_BUILDER_DIR` (default `../../../PluginBuilder_V2`) |
| Manifest | `plugin.json` schema + reopen-by-name workflow | `plugin.json`: family CHOP, optype `Fftcustom`, version source |
| Deploy | in-TD rename-in-place + fresh-loader recreate; standalone `TDDeploy.cmake` (.old..old50) | `__Plugins__/FFT/{FFT.dll,libfftw3f-3.3.11-avx2.dll,licenses}` |
| SDK headers | `include/` (CHOP 10, Common 3) + `dev/sync_templates.py` | same headers through `TDPlugin.cmake` |
| CI | `dev/ci.py --all --cuda` + `.github/workflows/ci.yml` | `dev/ci.py --project ../Plugin_FFT/PluginProjects/FFT` (and pinned `PLUGIN_BUILDER_REF` in FFT's workflow) |

Run **both** `python dev/ci.py --all` and `python dev/ci.py --project ../Plugin_FFT/PluginProjects/FFT` before accepting
changes to `cmake/`, `source/PluginBuilderExt.py`, `plugin.json` handling, or `include/`.
