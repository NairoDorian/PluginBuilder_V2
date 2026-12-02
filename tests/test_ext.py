"""
Headless smoke tests for source/PluginBuilderExt.py (the TouchDesigner adapter).

PluginBuilderExt only runs inside TouchDesigner, so until now nothing automated even compiled it -
which is how a "comments only" pass shipped a file that raised IndentationError, a module-level helper
folded into dead code, and a for/else that bound one mirrored parameter instead of all of them. These
tests import the module against a tiny fake of the TouchDesigner objects it touches and drive the
parameter-mirroring and reload-persistence paths.

    python -m unittest discover -s tests -v
"""

import os
import py_compile
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
SOURCE = os.path.join(ROOT, 'source')
sys.path.insert(0, SOURCE)

import PluginBuilderCore as core  # noqa: E402


# ------------------------------------------------------------------------------------------------
# Minimal fake of the TouchDesigner surface PluginBuilderExt uses in these paths
# ------------------------------------------------------------------------------------------------
class ParMode:
    CONSTANT, EXPRESSION, BIND = 'CONSTANT', 'EXPRESSION', 'BIND'


class FakePage:
    def __init__(self, owner, name):
        self.owner, self.name, self._pars = owner, name, []

    @property
    def pars(self):
        return list(self._pars)

    def _append(self, style, name, label='', size=1):
        comps = []
        for i in range(size):
            pname = name if size == 1 else f'{name}{"xyzw"[i]}'
            p = FakePar(pname, style, self, tuplet_name=name, vec_index=i, label=label, custom=True)
            comps.append(p)
            self._pars.append(p)
            self.owner._pars[pname] = p
        for p in comps:
            p.tuplet = comps
        return comps

    def __getattr__(self, attr):
        if attr.startswith('append'):
            style = attr[len('append'):]
            return lambda name, label='', size=1: self._append(style, name, label, size)
        raise AttributeError(attr)

    def destroy(self):
        self.owner._pages.remove(self)
        for p in list(self._pars):
            p.destroy()


class FakePar:
    def __init__(self, name, style, page, tuplet_name=None, vec_index=0, label='', custom=False, menu=()):
        self.name, self.style, self.page = name, style, page
        self.tupletName, self.vecIndex, self.label = tuplet_name or name, vec_index, label or name
        self.isCustom, self.menuNames, self.menuLabels = custom, tuple(menu), tuple(menu)
        self.val, self.expr, self.bindExpr, self.mode = 0, '', '', ParMode.CONSTANT
        self.default = self.min = self.max = self.normMin = self.normMax = 0
        self.clampMin = self.clampMax = False
        self.enable, self.readOnly, self.help = True, False, ''
        self.tuplet = [self]
        self.isPulse = style == 'Pulse'

    def destroy(self):
        owner = self.page.owner
        if self in self.page._pars:
            self.page._pars.remove(self)
        owner._pars.pop(self.name, None)

    def eval(self):
        return self.val

    def pulse(self):
        self.pulsed = getattr(self, 'pulsed', 0) + 1


class ParAccessor:
    def __init__(self, owner):
        object.__setattr__(self, '_owner', owner)

    def __getattr__(self, name):
        try:
            return self._owner._pars[name]
        except KeyError:
            raise AttributeError(name)


class FakeOp:
    def __init__(self, name, parent=None):
        self.name, self.valid, self.viewer = name, True, False
        self._pars, self._pages, self._children, self._storage = {}, [], {}, {}
        self.par = ParAccessor(self)
        self.cooks = 0

    # ops
    def op(self, path):
        return self._children.get(path)

    def cook(self, force=False):
        self.cooks += 1

    def pars(self):
        return list(self._pars.values())

    # pages / storage
    @property
    def customPages(self):
        return list(self._pages)

    def appendCustomPage(self, name):
        pg = FakePage(self, name)
        self._pages.append(pg)
        return pg

    def fetch(self, key, default=None):
        return self._storage.get(key, default)

    def store(self, key, value):
        self._storage[key] = value


def make_loader():
    """A loader with a 'Spectrum' page holding a float, a menu, an XY pair and a pulse, plus a header."""
    loader = FakeOp('plugin_loader')
    pg = loader.appendCustomPage('Spectrum')
    pg.appendFloat('Gain', label='Gain')
    menu = pg.appendMenu('Scale', label='Scale')[0]
    menu.menuNames = menu.menuLabels = ('log', 'mel')
    menu.val = 'mel'
    pg.appendFloat('Pos', label='Position', size=2)
    pg.appendPulse('Reset', label='Reset')
    pg.appendHeader('Hdr', label='Section')
    loader.par.Gain.val = 0.5
    loader.par.Posx.mode, loader.par.Posx.expr = ParMode.EXPRESSION, 'absTime.frame'
    # built-in value parameter (persisted) and reload-control parameter (not persisted)
    loader._pars['timeslice'] = FakePar('timeslice', 'Toggle', pg)
    loader._pars['plugin'] = FakePar('plugin', 'File', pg)
    loader.par.plugin.val = 'old.dll'
    return loader


def import_ext():
    """Import PluginBuilderExt as a fresh module with the fake TD globals injected."""
    path = os.path.join(SOURCE, 'PluginBuilderExt.py')
    mod = types.ModuleType('PluginBuilderExt_under_test')
    mod.__file__ = path
    mod.ParMode = ParMode
    mod.run = lambda *a, **k: None
    mod.runs = []
    with open(path, 'r', encoding='utf-8') as f:
        code = compile(f.read(), path, 'exec')
    exec(code, mod.__dict__)
    return mod


def make_ext(mod, owner):
    ext = object.__new__(mod.PluginBuilderExt)
    ext.ownerComp = owner
    ext.core = core
    ext.loader_op = owner.op('plugin_loader')
    ext.mirror_pages = True
    ext.verbose = False
    ext._last_synced_sig = None
    ext._last_synced_pars = None
    ext._enable_sync_pending = False
    ext.on_par_value_change_map = {}
    ext.on_par_pulse_map = {}
    ext._log = lambda *a, **k: None
    return ext


class ExtCompileTests(unittest.TestCase):
    def test_every_source_file_compiles(self):
        """py_compile every .py under source/ and dev/ (catches IndentationError / SyntaxError)."""
        for folder in ('source', 'dev', 'tests'):
            for fn in os.listdir(os.path.join(ROOT, folder)):
                if fn.endswith('.py'):
                    py_compile.compile(os.path.join(ROOT, folder, fn), doraise=True,
                                       cfile=os.devnull if os.name != 'nt' else None)

    def test_module_level_helpers_exist(self):
        """_par_mode must be a module-level function (the reload paths call it by bare name)."""
        mod = import_ext()
        self.assertTrue(callable(getattr(mod, '_par_mode', None)))
        self.assertIs(mod._par_mode(), ParMode)


class ExtMirrorTests(unittest.TestCase):
    def setUp(self):
        self.mod = import_ext()
        self.owner = FakeOp('PluginBuilder')
        self.owner.appendCustomPage('Builder')           # the builder's own UI page
        self.owner._children['plugin_loader'] = make_loader()
        self.ext = make_ext(self.mod, self.owner)

    def test_rebuild_binds_every_mirrored_parameter(self):
        """The rebuild path must bind ALL value parameters (a for/else once bound only the last)."""
        self.ext.sync_custom_parameters(force_rebuild=True)
        loader = self.owner.op('plugin_loader')
        for name in ('Gain', 'Scale', 'Posx', 'Posy'):
            p = getattr(self.owner.par, name)
            self.assertEqual(p.mode, ParMode.BIND, name)
            self.assertEqual(p.bindExpr, f"me.op('{loader.name}').par.{name}", name)
        # pulses and headers stay unbound
        self.assertEqual(self.owner.par.Reset.bindExpr, '')
        self.assertEqual(self.owner.par.Hdr.bindExpr, '')
        # pages preserved
        self.assertEqual(self.owner.par.Gain.page.name, 'Spectrum')

    def test_labels_refreshed_for_existing_parameters(self):
        self.ext.sync_custom_parameters(force_rebuild=False)
        self.owner.op('plugin_loader').par.Gain.label = 'Gain (dB)'
        self.ext._last_synced_sig = None                 # force the rebuild path with existing mirror pars
        self.ext.sync_custom_parameters(force_rebuild=False)
        self.assertEqual(self.owner.par.Gain.label, 'Gain (dB)')

    def test_enable_states_follow_the_loader_after_an_edit(self):
        """X2: an edit of a mirrored parameter queues ONE deferred pass that copies enable/readOnly."""
        self.ext.sync_custom_parameters(force_rebuild=True)
        loader = self.owner.op('plugin_loader')
        queued = []
        self.mod.run = lambda *a, **k: queued.append((a, k))
        self.ext._enable_sync_pending = False
        self.owner.par.Gain.mode = ParMode.BIND
        self.ext.OnParValueChange(self.owner.par.Gain, 0.0)
        self.ext.OnParValueChange(self.owner.par.Gain, 0.1)   # coalesced: still one queued pass
        self.assertEqual(len(queued), 1)
        self.assertGreaterEqual(queued[0][1].get('delayFrames', 0), 1)
        # the plugin greyed Scale out and made Gain read-only on the loader
        loader.par.Scale.enable = False
        loader.par.Gain.readOnly = True
        self.assertEqual(self.ext._sync_enable_states(), 2)
        self.assertFalse(self.owner.par.Scale.enable)
        self.assertTrue(self.owner.par.Gain.readOnly)
        self.assertFalse(self.ext._enable_sync_pending)
        self.assertEqual(self.ext._sync_enable_states(), 0)  # steady state writes nothing

    def test_snapshot_restore_round_trip(self):
        """_snapshot_loader_values / _restore_loader_values work (they call the module-level _par_mode)."""
        old = self.owner.op('plugin_loader')
        snap = self.ext._snapshot_loader_values(old)
        kinds = {n: k for n, k, _v in snap}
        self.assertEqual(kinds.get('Gain'), 'val')
        self.assertEqual(kinds.get('Posx'), 'expr')
        self.assertIn('timeslice', kinds)
        self.assertNotIn('plugin', kinds)               # reload-control parameter
        self.assertNotIn('Reset', kinds)                # pulse
        fresh = make_loader()
        fresh.par.Gain.val = 0.0
        fresh.par.Scale.menuNames = ('log',)             # 'mel' vanished from the menu
        restored, skipped = self.ext._restore_loader_values(snap, target=fresh)
        self.assertEqual(fresh.par.Gain.val, 0.5)
        self.assertEqual(fresh.par.Posx.mode, ParMode.EXPRESSION)
        self.assertTrue(any(s.startswith("Scale='mel'") for s in skipped), skipped)
        self.assertGreater(restored, 0)

    def test_tuplet_size_change_recreates_mirror_par(self):
        """2.3.0: changing a parameter's vector size (e.g. Float x1 -> Float x2) recreates the mirror."""
        self.ext.sync_custom_parameters(force_rebuild=True)
        self.assertEqual(len(self.owner.par.Gain.tuplet), 1)
        loader = self.owner.op('plugin_loader')
        spec_page = loader._pages[0]
        loader.par.Gain.destroy()
        spec_page.appendFloat('Gain', label='Gain XY', size=2)
        self.ext.sync_custom_parameters(force_rebuild=False)
        self.assertTrue(hasattr(self.owner.par, 'Gainx') and hasattr(self.owner.par, 'Gainy'))
        self.assertEqual(len(self.owner.par.Gainx.tuplet), 2)
        self.assertEqual(self.owner.par.Gainy.bindExpr, "me.op('plugin_loader').par.Gainy")

    def test_on_par_pulse_schedules_enable_sync(self):
        """2.3.0: pulsing a mirrored plugin pulse parameter forwards the pulse and schedules enable sync."""
        self.ext.sync_custom_parameters(force_rebuild=True)
        queued = []
        self.mod.run = lambda *a, **k: queued.append((a, k))
        self.ext._enable_sync_pending = False
        self.ext.OnParPulse(self.owner.par.Reset)
        self.assertEqual(getattr(self.owner.op('plugin_loader').par.Reset, 'pulsed', 0), 1)
        self.assertEqual(len(queued), 1)

    def test_bind_components_uses_par_mode_helper(self):
        """2.3.0: _bind_components resolves ParMode via _par_mode() rather than bare global ParMode."""
        saved_pm = self.mod.ParMode
        del self.mod.ParMode
        self.mod._par_mode = lambda: saved_pm
        try:
            self.ext.sync_custom_parameters(force_rebuild=True)
        finally:
            self.mod.ParMode = saved_pm
        self.assertEqual(self.owner.par.Gain.mode, ParMode.BIND)


class UnloadingLoader(FakeOp):
    """A loader whose custom parameters disappear while unloaded (so a reload needs no node recreate) and
    whose cook throws when asked to map `fail_path` - a DLL that cannot be loaded."""
    fail_path = None

    def pars(self):
        if self.par.__dict__.get('unloadplugin') is True:
            return [p for p in self._pars.values() if not p.isCustom]
        return super().pars()

    def cook(self, force=False):
        super().cook(force)
        if self.par.__dict__.get('unloadplugin') is False and self.par.__dict__.get('plugin') == self.fail_path:
            raise RuntimeError('cannot map the DLL')


class ExtReloadTests(unittest.TestCase):
    """2.2.1: _reload_loader_fresh says whether the new DLL loaded; a rollback must not count as loaded."""
    def _make(self, fail_path):
        mod = import_ext()
        owner = FakeOp('PluginBuilder')
        loader = UnloadingLoader('plugin_loader')
        loader.fail_path = fail_path
        pg = loader.appendCustomPage('Spectrum')
        pg.appendFloat('Gain', label='Gain')
        loader.par.Gain.val = 0.25
        loader._pars['plugin'] = FakePar('plugin', 'File', pg)
        loader.par.plugin.val = 'old.dll'
        owner._children['plugin_loader'] = loader
        return make_ext(mod, owner), loader

    def test_successful_reload_returns_true(self):
        ext, loader = self._make(fail_path=None)
        self.assertTrue(ext._reload_loader_fresh('new.dll'))
        self.assertEqual(loader.par.plugin, 'new.dll')
        self.assertEqual(loader.par.Gain.val, 0.25)          # value restored after the reload

    def test_failed_reload_rolls_back_and_returns_false(self):
        ext, loader = self._make(fail_path='new.dll')
        self.assertFalse(ext._reload_loader_fresh('new.dll'))
        self.assertEqual(loader.par.plugin, 'old.dll')        # rolled back to the DLL that was working
        self.assertIs(loader.par.unloadplugin, False)         # and left loaded

    def test_missing_loader_returns_false(self):
        mod = import_ext()
        ext = make_ext(mod, FakeOp('PluginBuilder'))
        self.assertFalse(ext._reload_loader_fresh('new.dll'))


class FakeConnector:
    def __init__(self, op):
        self.op, self.connections = op, []

    def connect(self, other):
        self.connections.append(other)
        other.connections.append(self)


class WiredOp(FakeOp):
    """FakeOp with a parent, a position, one input / one output connector and create()."""
    def __init__(self, name, parent=None):
        super().__init__(name)
        self._parent, self.nodeX, self.nodeY, self.path = parent, 0, 0, f'/project1/{name}'
        self.inputConnectors, self.outputConnectors = [FakeConnector(self)], [FakeConnector(self)]
        if parent is not None:
            parent._children[name] = self

    def parent(self):
        return self._parent

    def create(self, _type, name):
        return WiredOp(name, self)

    def destroy(self):
        for c in self.inputConnectors + self.outputConnectors:
            for o in c.connections:
                o.connections.remove(c)
            c.connections = []
        self._parent._children.pop(self.name, None)
        self.valid = False


class ExtBakeTests(unittest.TestCase):
    def test_rebake_keeps_position_and_wires(self):
        """2.2.2: Bake replaced an existing <name>_baked node with an unwired one at the default position."""
        mod = import_ext()
        net = WiredOp('project1')
        owner = WiredOp('PluginBuilder', net)
        page = owner.appendCustomPage('Builder')
        owner._pars['Pluginname'] = FakePar('Pluginname', 'Str', page)
        owner.par.Pluginname.val = 'FFT'
        loader = WiredOp('plugin_loader', owner)
        loader.appendCustomPage('Spectrum').appendFloat('Gain', label='Gain')
        ext = make_ext(mod, owner)
        ext.plugins_dir = '__Plugins__'                                      # set by __init__, which make_ext skips
        ext.bake_plugin()
        baked = net.op('FFT_baked')
        self.assertIsNotNone(baked)
        self.assertEqual(baked.par.plugin, '__Plugins__/FFT/FFT.dll')      # project-relative (2.2.1)
        src, dst = WiredOp('audio', net), WiredOp('viz', net)
        src.outputConnectors[0].connect(baked.inputConnectors[0])
        baked.outputConnectors[0].connect(dst.inputConnectors[0])
        baked.nodeX, baked.nodeY = 777, -333
        ext.bake_plugin()                                                     # re-bake
        rebaked = net.op('FFT_baked')
        self.assertIsNot(rebaked, baked)
        self.assertEqual((rebaked.nodeX, rebaked.nodeY), (777, -333))
        self.assertEqual([c.op for c in rebaked.inputConnectors[0].connections], [src])
        self.assertEqual([c.op for c in rebaked.outputConnectors[0].connections], [dst])


class ExtBuildCallbacksTests(unittest.TestCase):
    """2.3.0: cancelled jobs do not raise COMP errors; compile diagnostics print one per line."""

    def _make_ext_with_stub_runner(self):
        import io
        from contextlib import redirect_stdout
        mod = import_ext()
        owner = FakeOp('PluginBuilder')
        page = owner.appendCustomPage('Builder')
        owner._pars['Pluginname'] = FakePar('Pluginname', 'Str', page)
        owner.par.Pluginname.val = 'FFT'
        owner._pars['Buildconfig'] = FakePar('Buildconfig', 'Menu', page)
        owner.par.Buildconfig.val = 'Release'
        ext = make_ext(mod, owner)
        ext.plugin_projects_dir = 'PluginProjects'
        ext.plugins_dir = '__Plugins__'
        ext.settings = {'paths': {'PluginBuilderDir': 'C:/PB'}, 'options': {'ParallelJobs': ''}}
        ext._last_configure_hash = None
        ext._rebuild_after_current = False
        ext.user_home = 'C:/Users/me'
        errors, statuses = [], []
        ext._set_error = errors.append
        ext._set_status = statuses.append
        ext._clear_errors = lambda: None
        ext._publish_diagnostics = lambda _d: None
        ext._schedule_poll = lambda: None
        ext._ensure_runner = lambda: True

        submitted = []

        class StubRunner:
            current_job = None

            def pending_kinds(self):
                return []

            def submit(self, job):
                submitted.append(job)
                return job

        ext.runner = StubRunner()
        mod.project = types.SimpleNamespace(folder='C:/proj', name='demo.toe')
        return ext, mod, submitted, errors, statuses, io, redirect_stdout

    def test_cancelled_configure_test_install_never_set_error(self):
        ext, mod, submitted, errors, statuses, _io, _redir = self._make_ext_with_stub_runner()
        # Drive build_plugin, run_tests, install_plugin with temporary paths so their on_done callbacks register.
        import tempfile
        import shutil
        d = tempfile.mkdtemp()
        try:
            mod.project = types.SimpleNamespace(folder=d, name='demo.toe')
            proj = os.path.join(d, 'PluginProjects', 'FFT')
            plug = os.path.join(d, '__Plugins__', 'FFT')
            os.makedirs(proj, exist_ok=True)
            os.makedirs(plug, exist_ok=True)
            with open(os.path.join(proj, 'CMakeLists.txt'), 'w', encoding='utf-8') as f:
                f.write('project(FFT)\n')
            saved_cwd = os.getcwd()
            os.chdir(d)
            try:
                ext.build_plugin(force=True)
                ext.run_tests()
                ext.install_plugin()
            finally:
                os.chdir(saved_cwd)
            self.assertEqual(len(submitted), 3)
            for job in submitted:
                job.cancelled = True
                job.returncode = -2
                job.on_done(job)
            self.assertEqual(errors, [])
            self.assertTrue(any('cancelled' in s.lower() for s in statuses))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_compile_failure_prints_diagnostics_with_newlines(self):
        ext, mod, submitted, errors, _statuses, io, redirect_stdout = self._make_ext_with_stub_runner()
        import tempfile
        import shutil
        d = tempfile.mkdtemp()
        try:
            mod.project = types.SimpleNamespace(folder=d, name='demo.toe')
            proj = os.path.join(d, 'PluginProjects', 'FFT')
            os.makedirs(proj, exist_ok=True)
            with open(os.path.join(proj, 'CMakeLists.txt'), 'w', encoding='utf-8') as f:
                f.write('project(FFT)\n')
            saved_cwd = os.getcwd()
            os.chdir(d)
            try:
                ext.compile_plugin()
            finally:
                os.chdir(saved_cwd)
            job = submitted[0]
            job.returncode = 1
            job.output = [
                "C:/p/a.cpp(10): error C2065: 'x': undeclared\n",
                "C:/p/b.cpp(20): error C2065: 'y': undeclared\n",
            ]
            buf = io.StringIO()
            with redirect_stdout(buf):
                job.on_done(job)
            lines = buf.getvalue().splitlines()
            self.assertEqual(len(lines), 2, buf.getvalue())
            self.assertIn('a.cpp(10)', lines[0])
            self.assertIn('b.cpp(20)', lines[1])
            self.assertEqual(len(errors), 1)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_empty_plugin_name_returns_empty_paths_and_false_exists(self):
        ext, _mod, _sub, _err, _st, _io, _red = self._make_ext_with_stub_runner()
        ext.ownerComp.par.Pluginname = types.SimpleNamespace(eval=lambda: '')
        self.assertEqual(ext.CMakeListsPath, '')
        self.assertFalse(ext.CMakeListsExists)
        self.assertEqual(ext.SourceDir, '')
        self.assertFalse(ext.SourceDirExists)
        self.assertEqual(ext.CurrentBinDir, '')
        self.assertFalse(ext.CurrentBinDirExists)

    def test_ensure_status_pars_creates_refreshcustompars(self):
        mod = import_ext()
        owner = FakeOp('PluginBuilder')
        ext = make_ext(mod, owner)
        ext._ensure_status_pars()
        self.assertTrue(hasattr(owner.par, 'Refreshcustompars'))
        self.assertEqual(owner.par.Refreshcustompars.style, 'Pulse')

    def test_sync_drops_empty_custom_page_when_named_pages_exist(self):
        mod = import_ext()
        owner = FakeOp('PluginBuilder')
        owner.appendCustomPage('Builder')
        owner.appendCustomPage('Custom')  # orphaned empty Custom page
        owner._children['plugin_loader'] = make_loader()  # puts Gain/Scale on 'Spectrum'
        ext = make_ext(mod, owner)
        ext.sync_custom_parameters(force_rebuild=True)
        page_names = [pg.name for pg in owner.customPages]
        self.assertIn('Spectrum', page_names)
        self.assertNotIn('Custom', page_names)

    def test_animated_continuous_par_throttles_enable_sync(self):
        mod = import_ext()
        owner = FakeOp('PluginBuilder')
        owner.appendCustomPage('Builder')
        owner._children['plugin_loader'] = make_loader()
        ext = make_ext(mod, owner)
        ext.sync_custom_parameters(force_rebuild=True)
        queued = []
        mod.run = lambda *a, **k: queued.append((a, k))
        ext._enable_sync_pending = False
        ext._last_animated_enable_sync = 0.0

        # Simulate frame-rate expression on continuous Float par Gain
        owner.par.Gain.mode = ParMode.EXPRESSION
        ext.OnParValueChange(owner.par.Gain, 0.0)
        ext._enable_sync_pending = False  # simulate previous pass finishing immediately
        ext.OnParValueChange(owner.par.Gain, 0.1)
        ext.OnParValueChange(owner.par.Gain, 0.2)
        # Only the first frame triggered within ANIMATED_ENABLE_SYNC_INTERVAL
        self.assertEqual(len(queued), 1)

        # A discrete Menu change still schedules immediately even in EXPRESSION mode
        owner.par.Scale.mode = ParMode.EXPRESSION
        ext._enable_sync_pending = False
        ext.OnParValueChange(owner.par.Scale, 'Linear')
        self.assertEqual(len(queued), 2)

    def test_load_time_watches_ignored_until_refresh_dats(self):
        ext, _mod, _sub, _err, _st, _io, _red = self._make_ext_with_stub_runner()
        compiles = []
        builds = []
        ext.compile_plugin = lambda: compiles.append(1)
        ext.build_plugin = lambda **kw: builds.append(kw)
        ext.ownerComp.par.Compileonupdate = types.SimpleNamespace(eval=lambda: True)
        ext.CMakeListsDat = types.SimpleNamespace(text='project(FFT)\n', cook=lambda force=False: None)
        ext.folder_binDat = None
        ext.folder_sourceDat = None
        ext.sync_custom_parameters = lambda: None
        ext._watches_ready = False
        ext._last_cmake_text = None

        import tempfile, shutil
        d = tempfile.mkdtemp()
        try:
            proj = os.path.join(d, 'PluginProjects', 'FFT')
            os.makedirs(proj, exist_ok=True)
            with open(os.path.join(proj, 'CMakeLists.txt'), 'w', encoding='utf-8') as f:
                f.write('project(FFT)\n')
            saved_cwd = os.getcwd()
            os.chdir(d)
            try:
                # Before RefreshDats: ignored!
                ext.OnSourceUpdate()
                ext.OnCMakeListsUpdate()
                self.assertEqual(compiles, [])
                self.assertEqual(builds, [])

                # RefreshDats settles watches
                ext.RefreshDats()
                self.assertTrue(ext._watches_ready)

                # Identical CMakeLists text is skipped
                ext.OnCMakeListsUpdate()
                self.assertEqual(builds, [])

                # Real edit after RefreshDats triggers!
                ext.OnSourceUpdate()
                ext.CMakeListsDat.text = 'project(FFT)\n# edited\n'
                ext.OnCMakeListsUpdate()
                self.assertEqual(len(compiles), 1)
                self.assertEqual(len(builds), 1)
            finally:
                os.chdir(saved_cwd)
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
