"""Plugins van de computer vinden en presets terugzetten (zonder echte plugins)."""

import json
import os
import plistlib
import struct
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock

import logic_arrange
import render_jobs
from engine import plugins as P


def make_vst3(folder, name, vendor="", instrument=False):
    bundle = os.path.join(folder, f"{name}.vst3")
    os.makedirs(os.path.join(bundle, "Contents", "Resources"))
    info = {"Factory Info": {"Vendor": vendor},
            "Classes": [{"Category": "Audio Module Class", "Sub Categories": ["Instrument"] if instrument else ["Fx"]}]}
    with open(os.path.join(bundle, "Contents", "Resources", "moduleinfo.json"), "w") as fh:
        json.dump(info, fh)
    return bundle


def make_au(folder, bundle_name, components):
    bundle = os.path.join(folder, f"{bundle_name}.component")
    os.makedirs(os.path.join(bundle, "Contents"))
    with open(os.path.join(bundle, "Contents", "Info.plist"), "wb") as fh:
        plistlib.dump({"AudioComponents": [
            {"name": name, "type": kind, "subtype": sub, "manufacturer": manu}
            for name, kind, sub, manu in components]}, fh)
    return bundle


class FakePlugin:
    """Gedraagt zich als een Pedalboard-plugin die maar één toestandsformaat leest."""

    def __init__(self, accepts):
        self._accepts = accepts
        self._state = b"default"
        self.parameters = {"gain": mock.Mock(raw_value=0.5), "mix": mock.Mock(raw_value=1.0)}

    @property
    def raw_state(self):
        return self._state

    @raw_state.setter
    def raw_state(self, value):
        self._state = value
        if value == b"default":
            self.parameters["gain"].raw_value = 0.5
        elif self._accepts(value):
            self.parameters["gain"].raw_value = 0.8


class ScanAndFindTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vst3 = os.path.join(self.tmp.name, "VST3")
        self.au = os.path.join(self.tmp.name, "Components")
        os.makedirs(self.vst3)
        os.makedirs(self.au)
        make_vst3(self.vst3, "Serum", "Xfer Records", instrument=True)
        make_vst3(self.vst3, "Pro-Q 3", "FabFilter")
        make_au(self.au, "FabFilter Pro-Q 3", [("FabFilter: Pro-Q 3", "aumf", "FQ3p", "FabF")])
        make_au(self.au, "Auto-Tune Access", [("Antares: Auto-Tune Access", "aufx", "ATac", "Antr")])
        patch = mock.patch.dict(os.environ, {"VST3_PATH": self.vst3, "AU_PATH": self.au})
        patch.start()
        self.addCleanup(patch.stop)
        with mock.patch.object(P, "vst3_directories", return_value=[P.Path(self.vst3)]), \
                mock.patch.object(P, "au_directories", return_value=[P.Path(self.au)]):
            P.scan(refresh=True)
        self.addCleanup(lambda: setattr(P, "_SCAN", None))

    def test_scan_reads_vst3_and_audio_units(self):
        found = {(item.name, item.format) for item in P.scan()}
        self.assertIn(("Serum", "vst3"), found)
        self.assertIn(("Pro-Q 3", "au"), found)
        serum = next(item for item in P.scan() if item.name == "Serum")
        self.assertTrue(serum.instrument)
        self.assertEqual(serum.vendor, "Xfer Records")
        access = next(item for item in P.scan() if item.name == "Auto-Tune Access")
        self.assertEqual(access.au_codes, ("aufx", "ATac", "Antr"))
        self.assertEqual(access.load_name, "Antares: Auto-Tune Access")

    def test_find_by_codes_name_and_format_preference(self):
        self.assertEqual(P.find(["whatever"], au_codes=("aufx", "ATac", "Antr"))[0].name, "Auto-Tune Access")
        # "FF Pro-Q 3" zoals Logic hem afkort, en het pad van een andere computer
        first = P.find(["FF Pro-Q 3"], path="C:\\Program Files\\Common Files\\VST3\\Pro-Q 3.vst3")
        self.assertEqual((first[0].name, first[0].format), ("Pro-Q 3", "vst3"))
        au_first = P.find(["Pro-Q 3"], prefer=("au", "vst3"))
        self.assertEqual(au_first[0].format, "au")
        self.assertEqual(P.find(["Nexus"]), [])


class StateTests(unittest.TestCase):
    def test_juce_base64_matches_juce_bit_order(self):
        def reference(data):  # MemoryBlock::getBitRange, letterlijk
            size = len(data)
            out = []
            for i in range(((size << 3) + 5) // 6):
                start, res, bits, num = i * 6, 0, 0, 6
                byte, off = start >> 3, start & 7
                while num > 0 and byte < size:
                    take = min(num, 8 - off)
                    mask = (0xFF >> (8 - take)) << off
                    res |= ((data[byte] & mask) >> off) << bits
                    bits += take
                    num -= take
                    byte += 1
                    off = 0
                out.append(P._JUCE_B64[res])
            return f"{size}." + "".join(out)

        for size in range(0, 50):
            data = os.urandom(size)
            self.assertEqual(P.juce_base64_encode(data), reference(data))
            self.assertEqual(P.juce_base64_decode(P.juce_base64_encode(data)), data)

    def test_vst3_state_round_trip(self):
        state = P.vst3_state(b"component", b"controller")
        self.assertEqual(state[:4], b"VC2!")
        self.assertEqual(struct.unpack_from("<I", state, 4)[0], len(state) - 9)
        self.assertEqual(P.vst3_parts(state), {"IComponent": b"component", "IEditController": b"controller"})

    def test_au_class_info_and_candidates(self):
        info = plistlib.loads(P.au_class_info(("aumf", "FQ3p", "FabF"), b"blob"))
        self.assertEqual(info["subtype"], int.from_bytes(b"FQ3p", "big"))
        self.assertEqual(info["jucePluginState"], b"blob")
        plist = plistlib.dumps({"data": b"x"})
        labels = [label for label, _ in P.state_candidates(b"junk" + plist + b"tail", "au", ("aumf", "FQ3p", "FabF"))]
        self.assertEqual(labels[0], "plist")
        fxp = (b"CcnK" + struct.pack(">I", 0) + b"FPCh" + b"\x00" * 44 + struct.pack(">I", 5) + b"hello")
        labels = dict(P.state_candidates(b"\x01\x02" + fxp, "vst3"))
        self.assertEqual(P.vst3_parts(labels["vst3-fxp"])["IComponent"], b"hello")
        pair = struct.pack("<I", 3) + b"abc" + struct.pack("<I", 2) + b"de"
        labels = dict(P.state_candidates(pair, "vst3"))
        self.assertEqual(P.vst3_parts(labels["vst3-pair"]), {"IComponent": b"abc", "IEditController": b"de"})

    def test_restore_state_keeps_the_first_wrapping_that_changes_the_plugin(self):
        plugin = FakePlugin(lambda value: P.vst3_parts(value).get("IComponent") == b"real-chunk")
        blob = struct.pack("<I", 10) + b"real-chunk"
        label = P.restore_state(plugin, P.state_candidates(blob, "vst3"))
        self.assertEqual(label, "vst3-block0")
        self.assertEqual(plugin.parameters["gain"].raw_value, 0.8)

    def test_restore_state_falls_back_to_the_default(self):
        plugin = FakePlugin(lambda value: False)
        self.assertIsNone(P.restore_state(plugin, P.state_candidates(b"nothing useful here", "vst3")))
        self.assertEqual(plugin.raw_state, b"default")
        self.assertEqual(plugin.parameters["gain"].raw_value, 0.5)

    def test_describe(self):
        report = [P.PluginReport("Vox", "Pro-Q 3", "preset"), P.PluginReport("Vox", "Nexus", "missing"),
                  P.PluginReport("Vox", "3 Logic plugins", "unsupported")]
        text = P.describe(report)
        self.assertIn("1 with their own settings", text)
        self.assertIn("1 not installed", text)
        self.assertIsNone(P.describe([]))


class OpenPluginTests(unittest.TestCase):
    def test_bundle_names_are_matched_to_what_pedalboard_calls_them(self):
        import types

        known = ["Guitar Rig 7 FX", "Guitar Rig 7 MFX"]
        opened = []

        def load_plugin(path, plugin_name=None):
            if plugin_name not in known:
                raise ValueError(f'contains 2 plugins, and the provided plugin_name "{plugin_name}" matched no plugins.')
            opened.append(plugin_name)
            return plugin_name

        fake = types.SimpleNamespace(
            load_plugin=load_plugin,
            AudioUnitPlugin=types.SimpleNamespace(get_plugin_names_for_file=lambda path: known))
        with mock.patch.dict(sys.modules, {"pedalboard": fake}):
            self.assertEqual(P.open_plugin("/x/Guitar Rig 7.component", "Native Instruments: Guitar Rig 7 MFX"),
                             "Guitar Rig 7 MFX")
            self.assertEqual(P.open_plugin("/x/Guitar Rig 7.component", "Native Instruments: Guitar Rig 7 FX"),
                             "Guitar Rig 7 FX")


class CrossFormatTests(unittest.TestCase):
    def test_fabfilter_au_parameters_become_a_vst3_component(self):
        current = (b"FabF" + struct.pack("<II", 2, 15) + b"Default Setting" + struct.pack("<II", 0, 4)
                   + struct.pack("<4f", 0.0, -18.0, 0.6, 18.0))
        data = struct.pack(">III", 0, 0, 3) + b"".join(struct.pack(">If", i, v) for i, v in ((0, 1.0), (1, -31.0), (3, 5.0)))
        info = {"manufacturer": int.from_bytes(b"FabF", "big"), "name": "Vox", "data": data}
        plugin = FakePlugin(lambda value: False)
        plugin._state = P.vst3_state(current, b"FFed" + bytes(8))
        candidates = dict(P.cross_format_candidates(plistlib.dumps(info), plugin, "vst3"))
        body = P.vst3_parts(candidates["ff-params"])["IComponent"]
        self.assertEqual(body[:12], b"FabF" + struct.pack("<II", 2, 3))
        self.assertEqual(body[12:15], b"Vox")
        self.assertEqual(struct.unpack_from("<4f", body, 15 + 8), (1.0, -31.0, 0.6000000238418579, 5.0))
        self.assertEqual(P.vst3_parts(candidates["ff-params"])["IEditController"], b"FFed" + bytes(8))

    def test_fabfilter_plugin_state_is_used_as_is(self):
        info = {"manufacturer": int.from_bytes(b"FabF", "big"), "FabFilterPluginState": b"FFBS" + bytes(20)}
        plugin = FakePlugin(lambda value: False)
        plugin._state = P.vst3_state(b"FFBS" + bytes(30))
        labels = [label for label, _ in P.cross_format_candidates(plistlib.dumps(info), plugin, "vst3")]
        self.assertIn("ff-state", labels)
        self.assertIn("ff-state-nocontroller", labels)
        info["FabFilterPluginState"] = b"FFBS" + struct.pack("<II", 1, 2) + struct.pack("<2f", 3.0, 4.0) + b"au-tail"
        plugin._state = P.vst3_state(b"FFBS" + struct.pack("<II", 1, 2) + struct.pack("<2f", 0.0, 0.0) + b"vst3")
        first = P.cross_format_candidates(plistlib.dumps(info), plugin, "vst3")[0]
        self.assertEqual(first[0], "ff-values")
        self.assertEqual(P.vst3_parts(first[1])["IComponent"][-12:], struct.pack("<2f", 3.0, 4.0) + b"vst3")
        self.assertIn("ff-state-fit", labels)
        self.assertEqual(P.cross_format_candidates(plistlib.dumps({"data": b"x"}), plugin, "au"), [])


class FlWrapperTests(unittest.TestCase):
    @staticmethod
    def wrapper(name, guid=b"", state=b"", path=b"", marker=12):
        blocks = [(1, bytes(20)), (52, guid), (54, name.encode()), (53, state), (55, path)]
        return struct.pack("<I", marker) + b"".join(struct.pack("<IQ", i, len(d)) + d for i, d in blocks)

    def test_fl25_audio_unit_wrapper(self):
        from engine.wrappers import parse_wrapper

        info = parse_wrapper(self.wrapper("Auto-Tune Pro", b" TSVfmua18TA" + bytes(4), b"\x00\x01bplist00"))
        self.assertEqual(info["name"], "Auto-Tune Pro")
        self.assertEqual(info["au_codes"], ("aumf", "AT81", "VST "))
        self.assertEqual(info["state"], b"\x00\x01bplist00")
        self.assertIsNone(parse_wrapper(self.wrapper("X", marker=3)))
        vst3 = parse_wrapper(self.wrapper("Serum", bytes(range(16)), path=b"/x/Serum.vst3", marker=10))
        self.assertIsNone(vst3["au_codes"])
        self.assertEqual(vst3["path"], "/x/Serum.vst3")

    def test_fl25_slots_are_rebuilt_in_their_real_order(self):
        from engine.model import EffectInfo, InsertInfo
        from engine.wrappers import rebuild_effects

        # pyflp 2.2 schuift bij FL 25 alles één slot op: de limiter heet "Auto-Tune Pro".
        limiter = EffectInfo(0, "Auto-Tune Pro", "Fruity Limiter", params={"volume": 3})
        inserts = [InsertInfo(2, "Vox", effects=[limiter, EffectInfo(1, "Fruity Parametric EQ 2", "Fruity Parametric EQ 2",
                                                                      enabled=False)])]
        wrapper = {"name": "Auto-Tune Pro", "path": "", "vendor": "Antares", "state": b"s",
                   "au_codes": ("aumf", "AT81", "VST ")}
        slots = [{"insert": 2, "slot": 0, "internal": "Fruity Limiter"},
                 {"insert": 2, "slot": 1, "internal": "Fruity Wrapper", "name": "Auto-Tune Pro", "wrapper": wrapper},
                 {"insert": 2, "slot": 2, "internal": "Fruity Parametric EQ 2"},
                 {"insert": 9, "slot": 0, "internal": "Fruity Limiter"}]
        self.assertEqual(rebuild_effects(inserts, slots), 3)
        effects = inserts[0].effects
        self.assertEqual([(e.index, e.name, e.kind) for e in effects],
                         [(0, "Fruity Limiter", "native"), (1, "Auto-Tune Pro", "vst"), (2, "Fruity Parametric EQ 2", "native")])
        self.assertEqual(effects[0].params, {"volume": 3})
        self.assertEqual((effects[1].vst_state, effects[1].au_codes), (b"s", ("aumf", "AT81", "VST ")))
        self.assertFalse(effects[1].enabled)  # het aan/uit-vlag hoort bij het slotnummer, niet bij pyflp's plugin
        self.assertTrue(effects[0].enabled)


class LogicInsertTests(unittest.TestCase):
    def record(self, slot, name, manufacturer, kind, subtype, state):
        head = bytearray(0x90)
        head[0:4] = b"\x08\x01\x00\x00"
        head[6:8] = slot.to_bytes(2, "little")
        head[0x76:0x78] = b"\x02\x02"
        head[0x78:0x78 + len(name)] = name.encode()
        head[0x84:0x88] = manufacturer.encode()[::-1]
        head[0x88:0x8C] = kind.encode()[::-1]
        head[0x8C:0x90] = subtype.encode()[::-1]
        return bytes(head) + b"\x00" * 22 + state

    def test_audio_unit_slot_with_its_class_info(self):
        state = plistlib.dumps({"name": "Vocal", "FabFilterPluginState": b"x"})
        info = logic_arrange._plugin(self.record(3, "Pro-Q 3", "FabF", "aumf", "FQ3p", state))
        self.assertEqual(info["slot"], 3)
        self.assertEqual(info["codes"], ("aumf", "FQ3p", "FabF"))
        self.assertEqual(info["name"], "Pro-Q 3")
        self.assertEqual(plistlib.loads(info["state"])["name"], "Vocal")

    def test_logic_own_plugin(self):
        payload = bytearray(0x40)
        payload[0:4] = b"\x08\x01\x00\x00"
        payload[6] = 1
        payload[14:14 + 9] = b"vocal.pst"
        info = logic_arrange._plugin(bytes(payload))
        self.assertEqual(info, {"slot": 1, "builtin": True, "preset": "vocal.pst"})
        self.assertIsNone(logic_arrange._plugin(b"\x30\x00\x00\x00" + bytes(40)))


FAKE_ENGINE = textwrap.dedent('''
    import json, sys, wave
    argv = sys.argv[1:]
    args = dict(zip(argv[::2], argv[1::2])) if "--no-plugins" not in argv else {}
    out = argv[argv.index("--out") + 1]
    with wave.open(out, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(8000)
        w.writeframes(b"\\x00\\x00" * 2 * 80)
    plugins = [] if "--no-plugins" in argv else [{"where": "Insert 1", "name": "Pro-Q 3", "status": "preset"}]
    print(json.dumps({"ok": True, "path": out, "duration": 0.01, "plugins": plugins,
                      "warnings": ["Plugins: 1 with their own settings."] if plugins else []}), flush=True)
''')


class RenderInfoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "index.db")
        engine = os.path.join(self.tmp.name, "engine.py")
        with open(engine, "w") as fh:
            fh.write(FAKE_ENGINE)
        path = os.path.join(self.tmp.name, "song.flp")
        open(path, "w").close()
        self.project = {"id": 1, "path": path, "mtime": 1.0, "size": 1, "kind": "flp"}
        self.done = {}
        self.commands = []

        def command(flp, out, samples, **options):
            self.commands.append(options)
            extra = ["--no-plugins"] if options.get("plugins") is False else []
            return [sys.executable, engine, "--flp", flp, "--out", out, "--samples", samples, *extra]

        for patch in (mock.patch.object(render_jobs, "engine_problem", return_value=None),
                      mock.patch.object(render_jobs, "engine_command", command)):
            patch.start()
            self.addCleanup(patch.stop)
        self.queue = render_jobs.RenderQueue(self.db, lambda pid: self.project, lambda p: {},
                                             lambda pid, out: self.done.__setitem__(pid, out))

    def wait(self):
        deadline = time.time() + 20
        while time.time() < deadline:
            status = self.queue.status()
            if not status["running"] and not status["queued"]:
                return status
            time.sleep(0.05)
        self.fail("queue did not finish")

    def test_plugin_report_is_kept_next_to_the_render(self):
        self.queue.enqueue([1])
        status = self.wait()
        self.assertEqual(status["jobs"]["1"]["plugins"][0]["name"], "Pro-Q 3")
        info = render_jobs.render_info(self.db, self.done[1])
        self.assertTrue(info["with_plugins"])
        self.assertEqual(info["plugins"][0]["status"], "preset")

    def test_without_plugins_is_its_own_render(self):
        self.queue.enqueue([1])
        self.wait()
        with_plugins = self.done[1]
        self.queue.enqueue([1], force=True, options={"plugins": False})
        self.wait()
        self.assertEqual(self.commands[-1], {"plugins": False})
        self.assertNotEqual(self.done[1], with_plugins)
        info = render_jobs.render_info(self.db, self.done[1])
        self.assertFalse(info["with_plugins"])
        self.assertEqual(info["plugins"], [])



class EngineCommandTests(unittest.TestCase):
    def test_engine_command_flags(self):
        command = render_jobs.engine_command("a.flp", "o.wav", "s.json", mixer=True, plugins=False)
        self.assertIn("--no-plugins", command)
        self.assertIn("--mixer", command)
        self.assertNotIn("--no-plugins", render_jobs.engine_command("a.flp", "o.wav", "s.json"))


class ServerPluginTests(unittest.TestCase):
    def test_installed_plugins_and_status(self):
        from server import create_server

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        server = create_server("127.0.0.1", 0, os.path.join(tmp.name, "i.db"))
        self.addCleanup(server.server_close)
        app = server.app if hasattr(server, "app") else server.RequestHandlerClass.app
        fake = [P.PluginFile("/x/Serum.vst3", "Serum", "vst3", instrument=True),
                P.PluginFile("/System/Library/Components/CoreAudio.component", "AUDelay", "au")]
        with mock.patch.object(P, "scan", return_value=fake):
            data = app.installed_plugins()
            rows = app.plugin_status(["Serum", "Nexus", "Fruity Limiter"])
        self.assertEqual([p["name"] for p in data["plugins"]], ["Serum"])
        self.assertEqual(data["system"], 1)
        self.assertEqual(rows[0], {"name": "Serum", "installed": True, "native": False, "formats": ["vst3"]})
        self.assertFalse(rows[1]["installed"])
        self.assertTrue(rows[2]["native"])


if __name__ == "__main__":
    unittest.main()
