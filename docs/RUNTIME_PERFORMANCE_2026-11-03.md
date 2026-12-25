# Cleanroom runtime measurement — 2026-11-03

`scripts/runtime_performance_gate.py` measures the source Qt desktop, real read-only tray counters, a 16 ms UI heartbeat and scan cancellation over temporary demo files. Storage for the harness and tray history is bounded. It refuses to overwrite an existing evidence directory.

```powershell
python scripts/runtime_performance_gate.py --output build/runtime-review --soak-seconds 120
```

The recorded Windows 10 build 19045 run used Python 3.13.2, the native Windows Qt platform and 16 logical CPUs. All 13 checks passed. Evidence is in `build/runtime-qualification-final-20261103/runtime-performance.json` and `.png`.

| Phase | Measured result |
| --- | --- |
| 20-second logo idle | RSS 117.887 MiB unchanged; 456 handles unchanged; no CPU-time increase at the measurement resolution; no sampler worker |
| 120-second CPU/RAM tray graph | 1.12% of one logical core / 0.070% of total host CPU; RSS 118.758 → 120.203 MiB; peak 120.203 MiB |
| Monitoring resources | 237 valid samples; history bounded at 60; one sampler worker; handles 472 → 470 |
| Monitoring event loop | Maximum heartbeat gap 40.942 ms; p99 upper bucket 22 ms (1 ms histogram resolution) |
| Five seconds after disabling | No sampler worker or new samples; RSS and handles stable |
| Scan stop | 20.355 ms after Stop; 1,201 of 10,000 files inspected; every fixture file preserved |

Default regression budgets are 5% of one core at logo idle, 10% while monitoring, 32 MiB monitoring RSS growth, a maximum 250 ms heartbeat gap, and cancellation within one second. These are test targets, not guarantees across machines or workloads. The measurement includes the harness heartbeat and one-second resource polling.

This is a two-minute source-app regression measurement. It is not packaged-app performance qualification, a 24-hour soak, reboot testing, Explorer-restart testing or Windows 11 acceptance. `--soak-seconds 86400` supports a bounded day-long run; only a completed measured run can establish that result. `--offscreen` is available for developer checks but cannot establish native Windows tray acceptance.

The host had no Hyper-V guests and no Windows ISO in the checked Downloads/standard ISO directories. The available code-signing certificate was self-issued development material, not a production signing identity. No private keys were exported or used.
