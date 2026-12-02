"""
deploy.py — PluginBuilder release packaging (run from inside dev/dev.toe).

Resets the PluginBuilder COMP to a clean default state, verifies that the code DATs are
file-synced to ../source/*.py (so the .tox never ships stale embedded copies), strips
__pycache__ folders, and exports ../PluginBuilder_V2.tox.

Run inside dev/dev.toe (Text DAT with file sync or pasted execute). Uses TD globals
(op, project) — not importable headlessly. Steps mirror the numbered comments below:
(1) verify DAT.par.file points at source/*.py so the .tox never ships a stale embed,
(2) reset creation/status parameters to defaults, (3) drop __pycache__ under the repo
root, (4) save ../PluginBuilder_V2.tox. Warnings print but do not abort the export.
"""

import os
import shutil

print('[Deploy] Packaging PluginBuilder_V2.tox release component...')

# TD globals available inside the .toe: op() resolves a sibling/child COMP by name.
PluginBuilderComp = op('PluginBuilder')

# 1. Verify that the extension/support DATs are linked to the source files on disk.
#    Stale embedded DATs are the classic "code changed but .tox still runs old logic"
#    failure; syncfile=True forces a re-read from the linked path before save.
expected = {'PluginBuilderExt': 'PluginBuilderExt.py', 'PluginBuilderCore': 'PluginBuilderCore.py', 'CMakeBlocks': 'CMakeBlocks.py'}
problems = []
for dat_name, file_name in expected.items():
    dat = PluginBuilderComp.op(dat_name) or PluginBuilderComp.op(f'builder/{dat_name}')
    if dat is None:
        problems.append(f'DAT {dat_name} not found in the COMP (create a Text DAT named {dat_name} linked to source/{file_name})')
        continue
    file_par = getattr(dat.par, 'file', None)
    if file_par is None or not str(file_par.eval()).replace('\\', '/').endswith(f'source/{file_name}'):
        problems.append(f'DAT {dat_name} is not linked to source/{file_name} (par.file = {file_par.eval() if file_par else None})')
    try:
        dat.par.syncfile = True
    except Exception:  # noqa: BLE001
        pass
for p in problems:
    print('[Deploy] WARNING:', p)

# Optional: sync ParamGen DAT if this .toe embeds one (otherwise PluginBuilderExt loads source/ParamGen.py from disk).
pg_dat = PluginBuilderComp.op('ParamGen') or PluginBuilderComp.op('builder/ParamGen')
if pg_dat is not None:
    pg_file = getattr(pg_dat.par, 'file', None)
    if pg_file is None or not str(pg_file.eval()).replace('\\', '/').endswith('source/ParamGen.py'):
        print(f'[Deploy] WARNING: optional DAT ParamGen is not linked to source/ParamGen.py (par.file = {pg_file.eval() if pg_file else None})')
    try:
        pg_dat.par.syncfile = True
    except Exception:  # noqa: BLE001
        pass

# 2. Reset creation parameters to defaults
#    EnableCreatePars() re-enables the create UI (create_plugin disables it outside DevMode);
#    status pars are cleared so the shipped .tox opens clean.
PluginBuilderComp.EnableCreatePars()
PluginBuilderComp.par.Pluginname = ''
PluginBuilderComp.par.Plugintemplate.menuIndex = 0
PluginBuilderComp.par.Createinputop = False
PluginBuilderComp.par.Compileonupdate = True
PluginBuilderComp.par.Buildconfig = 'Release'
for name in ('Buildstatus', 'Lastbuild', 'Loadeddll'):
    if hasattr(PluginBuilderComp.par, name):
        setattr(PluginBuilderComp.par, name, '')
PluginBuilderComp.op('CMakeLists').text = ''
errors_dat = PluginBuilderComp.op('builder/build_errors')
if errors_dat is not None:
    errors_dat.clear()
PluginBuilderComp.unstore('PB_mirror_pages')

# 3. Strip bytecode caches next to the sources
#    project.folder is the dev .toe's directory; its parent is the PluginBuilder_V2 repo root.
root = os.path.abspath(os.path.join(project.folder, '..'))
for dirpath, dirnames, _files in os.walk(root):
    if '__pycache__' in dirnames:
        shutil.rmtree(os.path.join(dirpath, '__pycache__'), ignore_errors=True)

# 4. Export — relative to project.folder, i.e. PluginBuilder_V2/PluginBuilder_V2.tox
PluginBuilderComp.save('../PluginBuilder_V2.tox')
print('[Deploy] Successfully exported PluginBuilder_V2.tox' + (' (with warnings)' if problems else ''))
