"""Concise local network and Windows security-status reporting."""

from __future__ import annotations

import shutil
import subprocess
import time

import psutil


def _process_name(pid: int | None) -> str:
    if pid is None:
        return "unknown process"
    try:
        return psutil.Process(pid).name() or "unknown process"
    except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
        return "unknown process"


def _security_product_status() -> str:
    executable = shutil.which("powershell.exe") or shutil.which("powershell")
    if not executable:
        return "Windows Defender: status unavailable (PowerShell not found)."
    command = (
        "$s = Get-MpComputerStatus; "
        "$s | Select-Object RealTimeProtectionEnabled,AntivirusEnabled | ConvertTo-Json -Compress"
    )
    try:
        completed = subprocess.run(
            [executable, "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "Windows Defender: status unavailable."
    if completed.returncode != 0 or not completed.stdout.strip():
        return "Windows Defender: status unavailable (query failed or access denied)."
    output = completed.stdout.strip().replace('"', "")
    return f"Windows Defender: {output[:180]}."


def _firewall_status() -> str:
    executable = shutil.which("netsh.exe") or shutil.which("netsh")
    if not executable:
        return "Windows Firewall: status unavailable (netsh not found)."
    try:
        completed = subprocess.run(
            [executable, "advfirewall", "show", "allprofiles", "state"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "Windows Firewall: status unavailable."
    if completed.returncode != 0:
        return "Windows Firewall: status unavailable (query failed or access denied)."
    states = [
        line.strip()
        for line in completed.stdout.splitlines()
        if "state" in line.casefold() or line.strip().casefold() in {"on", "off"}
    ]
    return "Windows Firewall: " + ("; ".join(states[:6]) or "state unavailable") + "."


def _high_cpu_processes() -> list[str]:
    before: dict[int, tuple[psutil.Process, float, str]] = {}
    for process in psutil.process_iter(["pid", "name"]):
        try:
            name = process.info.get("name") or "unknown process"
            if process.pid == 0 or name.casefold() == "system idle process":
                continue
            cpu_times = process.cpu_times()
            before[process.pid] = (
                process,
                cpu_times.user + cpu_times.system,
                name,
            )
        except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
            continue

    time.sleep(0.12)
    cpu_count = max(psutil.cpu_count() or 1, 1)
    high_usage = []
    for pid, (process, previous_cpu, name) in before.items():
        try:
            cpu_times = process.cpu_times()
            elapsed_cpu = cpu_times.user + cpu_times.system - previous_cpu
        except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
        percent = max(0.0, elapsed_cpu / 0.12 / cpu_count * 100)
        if percent >= 15:
            high_usage.append((percent, name, pid))
    high_usage.sort(reverse=True)
    return [f"{name} (PID {pid}, {percent:.0f}% CPU)" for percent, name, pid in high_usage[:3]]


def run_security_scan() -> str:
    """Summarize active TCP connections, listeners, and Windows protections."""
    lines = []
    try:
        connections = psutil.net_connections(kind="tcp")
    except (psutil.AccessDenied, OSError):
        connections = None

    if connections is None:
        lines.append("TCP connections: unavailable (permission denied or unsupported).")
    else:
        outbound = [
            connection for connection in connections
            if connection.status == psutil.CONN_ESTABLISHED and connection.raddr
        ]
        listeners = [
            connection for connection in connections
            if connection.status == psutil.CONN_LISTEN
        ]
        outbound_summary = [
            f"{_process_name(item.pid)} (PID {item.pid}, {item.raddr.ip}:{item.raddr.port})"
            for item in outbound[:5]
        ]
        listener_summary = [
            f"{_process_name(item.pid)} (PID {item.pid}, port {item.laddr.port})"
            for item in listeners[:5]
        ]
        lines.append(
            f"Active outbound TCP: {len(outbound)}"
            + (f"; {', '.join(outbound_summary)}" if outbound_summary else ".")
        )
        lines.append(
            f"Listening TCP ports: {len(listeners)}"
            + (f"; {', '.join(listener_summary)}" if listener_summary else ".")
        )

        network_processes = sorted(
            {
                f"{_process_name(item.pid)} (PID {item.pid})"
                for item in outbound
            }
        )
        if network_processes:
            lines.append("Processes with outbound connections: " + ", ".join(network_processes[:5]) + ".")

    lines.append(_security_product_status())
    lines.append(_firewall_status())
    high_cpu = _high_cpu_processes()
    lines.append(
        "High CPU processes: " + (", ".join(high_cpu) if high_cpu else "none above 15% during the sample.")
    )
    if connections is not None and any(item.pid is None for item in connections):
        lines.append("Some network connections did not expose an owning process.")
    return "\n".join(lines)
