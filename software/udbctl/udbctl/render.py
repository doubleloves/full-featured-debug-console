"""Human-readable renderers for UDB-CTL results and events."""

from __future__ import annotations

import json
from typing import Any, Mapping

from .reporting import flatten_measure_result


def _cell(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _fault_text(fault: Any) -> str:
    if isinstance(fault, Mapping):
        return str(fault.get("code", "fault"))
    if fault:
        return str(fault)
    return "none"


def _active_channels_text(channels: Any) -> list[str]:
    if isinstance(channels, list):
        return [str(channel) for channel in channels]
    return []


def render_info(result: Mapping[str, Any]) -> str:
    target = result.get("target") if isinstance(result.get("target"), Mapping) else {}
    ext = result.get("ext") if isinstance(result.get("ext"), Mapping) else {}
    input_data = result.get("input") if isinstance(result.get("input"), Mapping) else {}
    telemetry = (
        result.get("telemetry")
        if isinstance(result.get("telemetry"), Mapping)
        else {}
    )
    telemetry_active = telemetry.get("active")
    if telemetry_active:
        telemetry_text = (
            "on ("
            + ",".join(_active_channels_text(telemetry.get("channels")))
            + f" @ {telemetry.get('interval_ms')} ms)"
        )
    else:
        telemetry_text = "off"

    header_parts = [
        f"fw {_cell(result.get('fw'))}",
        f"hw {_cell(result.get('hw'))}",
        f"serial {_cell(result.get('serial'))}",
    ]
    if result.get("protocol"):
        header_parts.append(f"protocol {result.get('protocol')}")
    if result.get("simulated"):
        header_parts.append("SIMULATED")
    lines = [" | ".join(header_parts)]
    lines.append(f"source: {str(result.get('source', '-')).upper()}")
    target_text = "target: {on} | {mv} mV | ilim {ilim} mA".format(
        on="on" if target.get("on") else "off",
        mv=_cell(target.get("mv")),
        ilim=_cell(target.get("ilim_ma")),
    )
    if target.get("fault"):
        target_text += f" | fault: {_fault_text(target.get('fault'))}"
    lines.append(target_text)
    boot = result.get("boot") if isinstance(result.get("boot"), Mapping) else {}
    if boot:
        lines.append(
            "boot: BOOT0={b0} BOOT1={b1}".format(
                b0=1 if boot.get("boot0") else 0,
                b1=1 if boot.get("boot1") else 0,
            )
        )
    buzzer = result.get("buzzer") if isinstance(result.get("buzzer"), Mapping) else {}
    if buzzer:
        if buzzer.get("active"):
            lines.append(
                "buzzer: on | {hz} Hz | {rem} ms left".format(
                    hz=_cell(buzzer.get("hz")),
                    rem=_cell(buzzer.get("remaining_ms")),
                )
            )
        else:
            lines.append("buzzer: off")
    ext_text = "ext: {on} | range {rng} ({mode})".format(
        on="on" if ext.get("on") else "off",
        rng=_cell(ext.get("range")),
        mode=_cell(ext.get("range_mode")),
    )
    if ext.get("fault"):
        ext_text += f" | fault: {_fault_text(ext.get('fault'))}"
    lines.append(ext_text)
    # The input-source model is simulator-only; firmware info has no input key.
    if "input" in result and isinstance(result.get("input"), Mapping):
        valid = input_data.get("valid")
        valid_text = ", ".join(str(v) for v in valid) if isinstance(valid, list) else "-"
        lines.append(
            "input: {active} | {mv} mV | {ma} mA | {mw} mW | valid: {valid}".format(
                active=_cell(input_data.get("active")),
                mv=_cell(input_data.get("mv")),
                ma=_cell(input_data.get("ma")),
                mw=_cell(input_data.get("mw")),
                valid=valid_text,
            )
        )
    if "vtref_mv" in result:
        lines.append(f"vtref: {_cell(result.get('vtref_mv'))} mV")
    lines.append(f"telemetry: {telemetry_text}")
    capabilities = result.get("capabilities")
    if isinstance(capabilities, list) and capabilities:
        lines.append("capabilities: " + ", ".join(str(c) for c in capabilities))
    return "\n".join(lines)


def render_target(result: Mapping[str, Any], *, cycle: bool = False) -> str:
    prefix = "target cycle" if cycle else "target"
    text = (
        f"{prefix}: {'on' if result.get('on') else 'off'} | "
        f"{_cell(result.get('mv'))} mV | ilim {_cell(result.get('ilim_ma'))} mA"
    )
    if cycle:
        if "off_ms" in result:
            text += f" | off_ms {result.get('off_ms')}"
        if "settle_ms" in result:
            text += f" | settle_ms {result.get('settle_ms')}"
    return text


def render_ext(result: Mapping[str, Any], *, cycle: bool = False) -> str:
    prefix = "ext cycle" if cycle else "ext"
    text = (
        f"{prefix}: {'on' if result.get('on') else 'off'} | "
        f"range {_cell(result.get('range'))} ({_cell(result.get('range_mode'))})"
    )
    if cycle and "off_ms" in result:
        text += f" | off_ms {result.get('off_ms')}"
    return text


def render_ext_range(result: Mapping[str, Any]) -> str:
    return f"ext range: {_cell(result.get('range'))} (mode {_cell(result.get('mode'))})"


def render_gpio_config(result: Mapping[str, Any]) -> str:
    return (
        f"gpio {result.get('port')}{result.get('channel')}: "
        f"dir={result.get('dir')}"
    )


def render_gpio_write(result: Mapping[str, Any]) -> str:
    return (
        f"gpio {result.get('port')}{result.get('channel')}: "
        f"value={result.get('value')}"
    )


def render_gpio_read(result: Mapping[str, Any]) -> str:
    if "values" in result:
        return f"gpio {result.get('port')}: {result.get('values')}"
    ports = result.get("ports") if isinstance(result.get("ports"), Mapping) else None
    lines = []
    for port in ("ctrl", "exp"):
        values = ports.get(port) if ports is not None else result.get(port)
        if isinstance(values, list):
            lines.append(f"gpio {port}: {values}")
    if not lines:
        return json.dumps(dict(result), ensure_ascii=False, sort_keys=True)
    return "\n".join(lines)


def render_boot_set(result: Mapping[str, Any]) -> str:
    return (
        f"boot: BOOT0={_cell(result.get('boot0'))} "
        f"BOOT1={_cell(result.get('boot1'))}"
    )


def render_reset_pulse(result: Mapping[str, Any]) -> str:
    return f"reset pulse: {_cell(result.get('ms'))} ms"


def render_buzzer_beep(result: Mapping[str, Any]) -> str:
    return (
        f"buzzer: {_cell(result.get('ms'))} ms @ "
        f"{_cell(result.get('hz'))} Hz"
    )


def render_selftest(result: Mapping[str, Any]) -> str:
    lines = [
        "selftest {scope}: {status} | source {source} | vtref {vtref}".format(
            scope=result.get("scope", "quick"),
            status="PASS" if result.get("ok") else "FAIL",
            source=str(result.get("source", "-")).upper(),
            vtref=_cell(result.get("vtref")),
        )
    ]
    items = result.get("items")
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, Mapping):
                continue
            text = "  {status} {name}".format(
                status="ok" if item.get("ok") else "FAIL",
                name=_cell(item.get("name")),
            )
            if "mv" in item or "ma" in item or "mw" in item:
                text += " | {mv} mV | {ma} mA | {mw} mW".format(
                    mv=_cell(item.get("mv")),
                    ma=_cell(item.get("ma")),
                    mw=_cell(item.get("mw")),
                )
            if "pressed_mask" in item or "in_c_mask" in item:
                text += " | pressed_mask={p} in_c_mask={c}".format(
                    p=_cell(item.get("pressed_mask")),
                    c=_cell(item.get("in_c_mask")),
                )
            lines.append(text)
    return "\n".join(lines)


def render_measure(result: Mapping[str, Any]) -> str:
    flat = flatten_measure_result(result)
    lines = [
        "channel: {ch} | samples: {n} | start/end: {start}..{end} ms | "
        "duration {dur} ms | interval {interval} ms".format(
            ch=_cell(flat.get("channel")),
            n=_cell(flat.get("samples")),
            start=_cell(flat.get("start_ms")),
            end=_cell(flat.get("end_ms")),
            dur=_cell(flat.get("duration_ms")),
            interval=_cell(flat.get("interval_ms")),
        )
    ]
    if any(flat.get(f"avg_{q}") is not None for q in ("mv", "ma", "mw")):
        lines.append(
            "avg: {mv} mV, {ma} mA, {mw} mW".format(
                mv=_cell(flat.get("avg_mv")),
                ma=_cell(flat.get("avg_ma")),
                mw=_cell(flat.get("avg_mw")),
            )
        )
        lines.append(
            "min/max: mV {minv}/{maxv}; mA {mina}/{maxa}; mW {minw}/{maxw}".format(
                minv=_cell(flat.get("min_mv")),
                maxv=_cell(flat.get("max_mv")),
                mina=_cell(flat.get("min_ma")),
                maxa=_cell(flat.get("max_ma")),
                minw=_cell(flat.get("min_mw")),
                maxw=_cell(flat.get("max_mw")),
            )
        )
        lines.append(
            "last: {mv} mV, {ma} mA, {mw} mW".format(
                mv=_cell(flat.get("last_mv")),
                ma=_cell(flat.get("last_ma")),
                mw=_cell(flat.get("last_mw")),
            )
        )
    if flat.get("range") is not None:
        lines.append(
            "range: {rng} ({mode}), switches={switches}".format(
                rng=_cell(flat.get("range")),
                mode=_cell(flat.get("range_mode")),
                switches=_cell(flat.get("range_switches")),
            )
        )
    return "\n".join(lines)


def _telemetry_channel_text(
    name: str, obj: Any, extra_key: str | None = None
) -> str:
    if not isinstance(obj, Mapping):
        return f"{name}=null"
    text = (
        f"{name}={obj.get('mv', '-')} mV/{obj.get('ma', '-')} mA/"
        f"{obj.get('mw', '-')} mW"
    )
    if extra_key is not None:
        text += f" [{obj.get(extra_key, '-')}]"
    return text


def render_telemetry_sample(event: Mapping[str, Any]) -> str:
    data = event.get("data") if isinstance(event.get("data"), Mapping) else {}
    # Firmware emits target/ext/pd. Legacy host simulator samples that carried
    # both `input` and `pd` are still rendered under the canonical `pd` label.
    pd_data = data.get("pd")
    if not isinstance(pd_data, Mapping) and isinstance(data.get("input"), Mapping):
        pd_data = data.get("input")
    parts = [
        _telemetry_channel_text("target", data.get("target")),
        _telemetry_channel_text("ext", data.get("ext"), "range"),
        _telemetry_channel_text("pd", pd_data),
    ]
    return f"[{event.get('ts_ms', '-')} ms] " + " | ".join(parts)


def render_event(event: Mapping[str, Any]) -> str:
    """Render a non-telemetry event compactly as JSON."""

    return "event: " + json.dumps(
        dict(event), ensure_ascii=False, separators=(",", ":"), sort_keys=True
    )


def render_fault_clear(result: Mapping[str, Any]) -> str:
    faults = result.get("faults")
    faults_text = "none"
    if isinstance(faults, list) and faults:
        faults_text = ", ".join(str(item) for item in faults)
    return (
        f"fault clear: cleared={'yes' if result.get('cleared') else 'no'} | "
        f"faults: {faults_text}"
    )


def render_sim_config(result: Mapping[str, Any]) -> str:
    input_data = result.get("input") if isinstance(result.get("input"), Mapping) else {}
    faults = result.get("faults") if isinstance(result.get("faults"), Mapping) else {}
    gpio_input = (
        result.get("gpio_input")
        if isinstance(result.get("gpio_input"), Mapping)
        else {}
    )
    lines = [
        f"sim source: {str(result.get('source', '-')).upper()}",
        "sim loads: target {tl} mA | ext {el} mA | ext supply {es} mV | "
        "external VTREF {vt} mV".format(
            tl=_cell(result.get("target_load_ma")),
            el=_cell(result.get("ext_load_ma")),
            es=_cell(result.get("ext_supply_mv")),
            vt=_cell(result.get("external_vtref_mv")),
        ),
        "sim input: {active} | {mv} mV | {ma} mA".format(
            active=_cell(input_data.get("active")),
            mv=_cell(input_data.get("mv")),
            ma=_cell(input_data.get("ma")),
        ),
        "sim faults: target={t} ext={e}".format(
            t=_cell(faults.get("target")), e=_cell(faults.get("ext"))
        ),
    ]
    if gpio_input:
        lines.append(
            "sim gpio input: "
            + " | ".join(
                f"{port}={gpio_input.get(port)}" for port in ("ctrl", "exp")
            )
        )
    return "\n".join(lines)


def render_action_result(
    action: str,
    result: Mapping[str, Any],
    args: Mapping[str, Any] | None = None,
    file: str | None = None,
) -> str:
    """Render the result of one YAML recipe step (used by ``sequence run``)."""

    args = args or {}
    if action == "power_target":
        text = render_target(dict(result), cycle=args.get("state") == "cycle")
    elif action == "power_ext":
        if "mode" in result and "range" in result and "on" not in result:
            text = render_ext_range(result)
        else:
            text = render_ext(dict(result), cycle=args.get("state") == "cycle")
    elif action == "boot":
        text = render_boot_set(result)
    elif action == "reset":
        text = render_reset_pulse(result)
    elif action == "buzzer":
        text = render_buzzer_beep(result)
    elif action == "wait":
        text = f"waited {_cell(result.get('waited_ms'))} ms"
    elif action == "measure":
        text = render_measure(result)
    elif action == "telemetry":
        count = result.get("count", result.get("samples"))
        if isinstance(count, list):
            count = len(count)
        text = f"telemetry: captured {_cell(count)} telemetry.sample events"
        samples = result.get("samples")
        if isinstance(samples, list) and samples:
            text += "\n" + "\n".join(render_telemetry_sample(s) for s in samples)
    elif action == "gpio":
        op = args.get("op")
        if op == "config":
            text = render_gpio_config(result)
        elif op == "write":
            text = render_gpio_write(result)
        elif op == "read":
            text = render_gpio_read(result)
        else:
            text = json.dumps(dict(result), ensure_ascii=False, sort_keys=True)
    elif action == "assert":
        text = "assert ok"
    elif action == "sim_set":
        text = render_sim_config(result)
    else:
        text = json.dumps(dict(result), ensure_ascii=False, sort_keys=True)
    if file:
        text += f"\nfile: {file}"
    return text


def render_step_header(index: int, total: int, action: str, args: Mapping[str, Any]) -> str:
    compact_args = json.dumps(dict(args), ensure_ascii=False, sort_keys=True)
    return f"[{index}/{total}] {action} {compact_args}"
