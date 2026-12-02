"""
ci.py — headless integration check for PluginBuilder_V2 (no TouchDesigner needed).

    python dev/ci.py                 # unit tests + scaffold every template + configure/build BasicCHOP
    python dev/ci.py --all           # build every non-CUDA template
    python dev/ci.py --project <dir> # additionally configure+build an existing plugin project (e.g. Plugin_FFT/PluginProjects/FFT)
    python dev/ci.py --no-build      # scaffold only (no compiler required)

Uses PluginBuilderCore exactly like the TouchDesigner extension does: toolchain discovery via
settings.ini / vswhere, MSVC environment capture, BuildRunner jobs with exit codes and diagnostics.
Exit code is non-zero on any failure, so it can run in GitHub Actions (windows-latest) as-is.

Pipeline: unittest discover (tests/) -> scaffold every template into a temp dir
(CMakeBlocks.assemble + render_source + plugin.json) -> discover_toolchain ->
BuildRunner(capture_vc_env with PLUGINBUILDER_BUILD=1) -> configure+build targets
(default: BasicCHOP only; --all = every non-CUDA template; --project <dir> = existing
Plugin_FFT-style projects, built in their own <dir>/build/ci tree so the project's build/ cache is
never touched). Uses the exact same Core entry points as
PluginBuilderExt.build_plugin / compile_plugin.
"""

import argparse
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(ROOT, 'source'))

import PluginBuilderCore as core  # noqa: E402
import CMakeBlocks  # noqa: E402


def log(msg):
    print(f'[ci] {msg}', flush=True)


def load_settings():
    """Read %APPDATA%/IntentDev/PluginBuilder/settings.ini; force PluginBuilderDir=ROOT.

    Same ini that PluginBuilderExt parses in TouchDesigner, but the repo root always
    wins so CI does not depend on a developer machine's [Paths] PluginBuilderDir.
    """
    appdata = os.environ.get('APPDATA', '')
    ini = os.path.join(appdata, 'IntentDev', 'PluginBuilder', 'settings.ini')
    text = ''
    if os.path.exists(ini):
        with open(ini, 'r', encoding='utf-8', errors='replace') as f:
            text = f.read()
    s = core.parse_settings(text, os.environ.get('USERPROFILE', os.path.expanduser('~')))
    s['paths']['PluginBuilderDir'] = ROOT
    return s


def scaffold(template_name, meta, dest_root, settings):
    """Materialise one template as dest_root/PluginProjects/Ci<Name>/ (CMakeLists + sources).

    Mirrors create_plugin: assemble() CMakeLists, write_plugin_manifest, then
    render_source over every file in meta['dir']/source with sanitize_op_type /
    make_op_icon / settings [PluginInfo] placeholders.
    """
    name = f'Ci{template_name}'
    project_dir = os.path.join(dest_root, 'PluginProjects', name)
    os.makedirs(os.path.join(project_dir, 'source'))
    text = CMakeBlocks.assemble(name, meta['family'], ROOT.replace('\\', '/'), features=meta.get('features', []),
                                extra_lines=core.template_cmake_lines(meta, name))
    with open(os.path.join(project_dir, 'CMakeLists.txt'), 'w', encoding='utf-8') as f:
        f.write(text)
    core.write_plugin_manifest(project_dir, {'name': name, 'family': meta['family'], 'template': template_name})
    rep = core.template_replacements(name, core.sanitize_op_type(name), name, core.make_op_icon(name),
                                     settings['plugininfo']['Author'], settings['plugininfo']['Email'])
    core.scaffold_template_files(meta, project_dir, name, rep)
    return name, project_dir


def run_job(runner, job, timeout=900):
    """Submit a BuildJob and pump runner.poll() until on_done fires (or timeout).

    Streams ('line', ...) events to stdout; raises on a failed ('env', False, ...)
    event so a missing vcvarsall fails fast. Timeout kills the current child.
    """
    done = {}
    job.on_done = lambda j: done.setdefault('job', j)
    runner.submit(job)
    t0 = time.time()
    while 'job' not in done and time.time() - t0 < timeout:
        for ev in runner.poll():
            if ev[0] == 'line':
                sys.stdout.write(ev[2])
            elif ev[0] == 'env' and not ev[1]:
                raise RuntimeError(f'MSVC environment failed: {ev[2]}')
        time.sleep(0.02)
    if 'job' not in done:
        runner.kill_current()
        raise RuntimeError(f'{job.label} timed out')
    return done['job']


def _default_samples_dir():
    """TD_SAMPLES_DIR from the environment, else the newest installed TouchDesigner's Samples/CPlusPlus.

    2.2.1: the old default was the unversioned "TouchDesigner/Samples/CPlusPlus", which a 2025+ install
    (TouchDesigner.<year>.<build>) does not have.
    """
    env = os.environ.get('TD_SAMPLES_DIR')
    if env:
        return env
    installs = core.find_td_installs()
    return os.path.join(installs[0][1], 'Samples', 'CPlusPlus') if installs else ''


def build_project(runner, project_dir, name, family, build_dir='build', config='Release',
                  warnings_strict=False, asan=False, extra_cmake_args=()):
    """cmake -B <build_dir> -G Ninja (PLUGIN_BUILDER_DIR=ROOT) then ninja -C <build_dir>.

    Deploy dir is a throwaway __deploy__ under the project so CI never touches a real
    __Plugins__ next to the user's .toe. On failure, prints parse_diagnostics rows and
    raises; on success asserts <build_dir>/bin/<config>/<name>.dll exists.

    2.2.1: an EXISTING project (--project) is built in its own build/ci tree. Configuring the project's
    real build/ with -DPLUGIN_DIR=__deploy__ wrote that into its CMake cache, so every later standalone
    build of the project silently deployed to __deploy__ instead of __Plugins__/<name> - and TouchDesigner
    kept loading the stale DLL.
    """
    samples = _default_samples_dir()
    cfg_args = ['cmake', '-B', build_dir, '-G', 'Ninja', f'-DPLUGIN_BUILDER_DIR={ROOT}',
                f'-DPLUGIN_DIR={project_dir}/__deploy__', f'-DCMAKE_BUILD_TYPE={config}',
                '-DCMAKE_EXPORT_COMPILE_COMMANDS=ON']
    if warnings_strict:
        cfg_args.append('-DTD_PLUGIN_WARNINGS=ON')
    if asan:
        cfg_args.append('-DTD_PLUGIN_ASAN=ON')
    if extra_cmake_args:
        cfg_args.extend(extra_cmake_args)
    if os.path.isdir(samples):
        cfg_args.append(f'-DTD_SAMPLES_DIR={samples}')
    j = run_job(runner, core.BuildJob('configure', cfg_args, project_dir, label=f'configure {name} [{config}]'))
    if not j.ok:
        for d in core.parse_diagnostics(j.output):
            log(f"  {d['severity']}: {d['file']}({d['line']}): {d['message']}")
        raise RuntimeError(f'configure failed for {name} [{config}] (exit {j.returncode})')
    j = run_job(runner, core.BuildJob('build', ['ninja', '-C', build_dir], project_dir, label=f'build {name} [{config}]'))
    diags = core.parse_diagnostics(j.output)
    errors, warnings = core.summarize_diagnostics(diags)
    for d in diags:
        log(f"  {d['severity']}: {d['file']}({d['line']}): {d['code']} {d['message']}")
    if not j.ok:
        raise RuntimeError(f'build failed for {name} [{config}] (exit {j.returncode}, {errors} errors)')
    dll = os.path.join(project_dir, build_dir, 'bin', config, f'{name}.dll')
    if not os.path.exists(dll):
        raise RuntimeError(f'{dll} not produced')
    log(f'OK {name} [{config}]: {os.path.getsize(dll)} bytes in {j.duration_ms:.0f} ms ({warnings} warnings)')
    # Projects with td_plugin_add_test targets: run them (timing gates labelled "perf" excluded).
    if os.path.exists(os.path.join(project_dir, build_dir, 'CTestTestfile.cmake')):
        t = run_job(runner, core.BuildJob('test', ['ctest', '--test-dir', build_dir, '--output-on-failure', '-LE', 'perf'],
                                          project_dir, label=f'ctest {name} [{config}]'))
        tail = ''.join(t.output[-3:]).strip().replace('\n', ' | ')
        if not t.ok:
            raise RuntimeError(f'ctest failed for {name} [{config}] (exit {t.returncode}): {tail}')
        log(f'   tests OK {name} [{config}]: {tail[-120:]}')


def main():
    """Run unit tests, scaffold all templates, optionally configure+build targets."""
    ap = argparse.ArgumentParser()
    ap.add_argument('--all', action='store_true', help='build every non-CUDA template (plus CUDA with --cuda)')
    ap.add_argument('--cuda', action='store_true', help='include CUDA templates (requires CUDA Toolkit)')
    ap.add_argument('--template', action='append', default=[], help='specific template name(s) to build')
    ap.add_argument('--config', action='append', choices=['Release', 'Debug', 'RelWithDebInfo'], default=[],
                    help='CMake build configuration(s) to build (repeatable; default Release)')
    ap.add_argument('--warnings', action='store_true', help='pass -DTD_PLUGIN_WARNINGS=ON (/W4 /permissive-)')
    ap.add_argument('--asan', action='store_true', help='pass -DTD_PLUGIN_ASAN=ON (Debug AddressSanitizer)')
    ap.add_argument('--no-build', action='store_true')
    ap.add_argument('--project', action='append', default=[], help='existing plugin project dir to build')
    ap.add_argument('--keep', action='store_true', help='keep the temporary scaffold directory')
    args = ap.parse_args()
    configs = args.config or ['Release']

    log('unit tests')
    suite = unittest.defaultTestLoader.discover(os.path.join(ROOT, 'tests'))
    res = unittest.TextTestRunner(verbosity=1).run(suite)
    if not res.wasSuccessful():
        return 1

    settings = load_settings()
    templates = core.load_templates(os.path.join(ROOT, 'templates'))
    log(f'{len(templates)} templates: {", ".join(templates)}')
    tmp = tempfile.mkdtemp(prefix='pluginbuilder_ci_')
    log(f'scaffolding into {tmp}')
    scaffolded = []
    for name, meta in templates.items():
        pname, pdir = scaffold(name, meta, tmp, settings)
        scaffolded.append((name, pname, pdir, meta))
        log(f'  scaffolded {pname} ({meta["family"]}, features={meta.get("features")})')

    rc = 0
    if not args.no_build:
        tc = core.discover_toolchain(settings['paths'], extra_search_dirs=[os.path.join(os.path.expanduser('~'), 'ninja')])
        if tc['errors']:
            for e in tc['errors']:
                log(f'ERROR: {e}')
            return 2
        log(f"toolchain: {tc['sources']}")
        runner = core.BuildRunner(lambda: core.capture_vc_env(tc['vcvarsall'], 'x64',
                                                              extra_path_dirs=[tc['ninja_dir'], tc['cmake_dir']],
                                                              extra_env={'PLUGINBUILDER_BUILD': '1', 'PLUGIN_BUILDER_DIR': ROOT}),
                                  capture_output=True)
        runner.start()
        try:
            if args.template:
                wanted = set(args.template)
                targets = [s for s in scaffolded if s[0] in wanted]
                missing = wanted - {s[0] for s in targets}
                if missing:
                    log(f'ERROR: unknown template(s): {", ".join(sorted(missing))}')
                    return 2
            elif args.all:
                targets = [s for s in scaffolded if (args.cuda or 'cuda' not in s[3].get('features', []))]
            elif args.cuda:
                targets = [s for s in scaffolded if 'cuda' in s[3].get('features', [])]
            else:
                targets = [s for s in scaffolded if s[0] == 'BasicCHOP']
            for tname, pname, pdir, meta in targets:
                for cfg in configs:
                    bdir = 'build' if (len(configs) == 1 and cfg == 'Release') else f'build_{cfg}'
                    try:
                        build_project(runner, pdir, pname, meta['family'], build_dir=bdir, config=cfg,
                                      warnings_strict=args.warnings, asan=args.asan)
                    except Exception as e:  # noqa: BLE001
                        log(f'FAILED {pname} [{cfg}]: {e}')
                        rc = 1
            for pdir in args.project:
                pdir = os.path.abspath(pdir)
                m = core.read_plugin_manifest(pdir) or {'name': os.path.basename(pdir), 'family': '?'}
                for cfg in configs:
                    bdir = os.path.join('build', 'ci') if (len(configs) == 1 and cfg == 'Release') else os.path.join('build', f'ci_{cfg}')
                    try:
                        build_project(runner, pdir, m['name'], m['family'], build_dir=bdir, config=cfg,
                                      warnings_strict=args.warnings, asan=args.asan)
                    except Exception as e:  # noqa: BLE001
                        log(f'FAILED {pdir} [{cfg}]: {e}')
                        rc = 1
        finally:
            runner.shutdown()
    if not args.keep:
        shutil.rmtree(tmp, ignore_errors=True)
    log('DONE' if rc == 0 else 'FAILED')
    return rc


if __name__ == '__main__':
    sys.exit(main())
