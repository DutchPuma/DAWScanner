"""Plugins uit een FL Studio-project laden: effecten en instrumenten.

FL bewaart per plugin de naam, het pad op de computer waar het project gemaakt
is en de toestand (preset) als blob. Hier wordt daar de geïnstalleerde plugin
bij gezocht — VST3 of Audio Unit, ook als het project een VST2 gebruikte — en
de preset teruggezet waar dat lukt (zie ``plugins.restore_state``).
"""

from __future__ import annotations

from . import plugins as P
from .model import ChannelInfo, EffectInfo


Loaded = P.Loaded


def _prefer(path: str) -> tuple[str, ...]:
    lower = (path or "").lower()
    if lower.endswith(".component"):
        return ("au", "vst3")
    return ("vst3", "au")


_load_with_state = P.load_with_state


def _not_found(names: list[str]) -> LookupError:
    if P.only_vst2(names):
        return LookupError("Only the VST2 version is on this computer; a render needs the VST3 or Audio Unit.")
    return LookupError("Not installed on this computer.")


def find_effect(effect: EffectInfo) -> list[P.PluginFile]:
    path = effect.vst_path_override or effect.vst_path
    prefer = ("au", "vst3") if effect.au_codes else _prefer(path)
    return P.find([effect.vst_name, effect.name], path=path, au_codes=effect.au_codes, prefer=prefer)


def load_effect(effect: EffectInfo, instance_key: str) -> Loaded:
    matches = find_effect(effect)
    if not matches:
        raise _not_found([effect.vst_name, effect.name])
    return _load_with_state(matches, effect.vst_state, instance_key, want_instrument=False)


def find_instrument(channel: ChannelInfo) -> list[P.PluginFile]:
    return P.find([channel.plugin_name or "", channel.name], path=channel.plugin_path,
                  prefer=_prefer(channel.plugin_path))


def load_instrument(channel: ChannelInfo) -> Loaded:
    matches = find_instrument(channel)
    if not matches:
        raise _not_found([channel.plugin_name or "", channel.name])
    return _load_with_state(matches, channel.plugin_state, f"channel:{channel.iid}", want_instrument=True)


def vst_parameters(plugin: object) -> dict[str, object]:
    params = getattr(plugin, "parameters", None)
    if not isinstance(params, dict):
        return {}
    result: dict[str, object] = {}
    for name, parameter in list(params.items())[:24]:
        try:
            result[name] = parameter.raw_value
        except Exception:
            continue
    return result
