# Recorded live MCP stdio transcript

These exchanges came from one real session. Arguments are preserved and responses are allowlisted extracts.

MCP `2025-11-25` negotiated successfully, followed by `notifications/initialized` and `tools/list`.
The following `tools/call` requests all used the SSH backend with simulation and dry-run disabled.

## 4. `qnx_doctor`

Started `2026-12-14T10:42:38.269741+00:00` UTC. Response time **8.140 s**.

```json
{
  "jsonrpc": "2.0",
  "id": 4,
  "method": "tools/call",
  "params": {
    "name": "qnx_doctor",
    "arguments": {}
  }
}
```

Validated response extract

```json
{
  "ready": true,
  "qcc_version": "12.2.0",
  "qemu_version": "8.2.2"
}
```

## 5. `qnx_build`

Started `2026-12-14T10:42:46.410607+00:00` UTC. Response time **4.024 s**.

```json
{
  "jsonrpc": "2.0",
  "id": 5,
  "method": "tools/call",
  "params": {
    "name": "qnx_build",
    "arguments": {
      "sources": [
        "qnx_pilot/examples/clockcycles_probe.c"
      ],
      "output": "build/clockcycles-probe"
    }
  }
}
```

Validated response extract

```json
{
  "artifact": "build/clockcycles-probe",
  "tool": "qcc -Vgcc_ntox86_64"
}
```

## 6. `qnx_mkifs`

Started `2026-12-14T10:42:50.435782+00:00` UTC. Response time **13.317 s**.

```json
{
  "jsonrpc": "2.0",
  "id": 6,
  "method": "tools/call",
  "params": {
    "name": "qnx_mkifs",
    "arguments": {
      "buildfile": "qnx_pilot/examples/minimal-x86_64.build",
      "output": "build/minimal.ifs"
    }
  }
}
```

Validated response extract

```json
{
  "artifact": "build/minimal.ifs",
  "tool": "mkifs -v"
}
```

## 7. `qnx_boot`

Started `2026-12-14T10:43:03.753107+00:00` UTC. Response time **17.545 s**.

```json
{
  "jsonrpc": "2.0",
  "id": 7,
  "method": "tools/call",
  "params": {
    "name": "qnx_boot",
    "arguments": {
      "ifs": "build/minimal.ifs",
      "guest_ssh": "off",
      "wait": 60,
      "serial_marker": "QNX_PILOT_CONSOLE_READY"
    }
  }
}
```

Validated response extract

```json
{
  "ifs": "build/minimal.ifs",
  "fresh_vm": true,
  "guest_network": false,
  "serial_ready": true
}
```

## 8. `qnx_deploy`

Started `2026-12-14T10:43:21.299079+00:00` UTC. Response time **109.810 s**.

```json
{
  "jsonrpc": "2.0",
  "id": 8,
  "method": "tools/call",
  "params": {
    "name": "qnx_deploy",
    "arguments": {
      "artifact": "build/clockcycles-probe"
    }
  }
}
```

Validated response extract

```json
{
  "guest_channel": "serial",
  "bytes": 13976,
  "checksum_gate_passed": true
}
```

## 9. `qnx_run`

Started `2026-12-14T10:45:11.110890+00:00` UTC. Response time **31.076 s**.

```json
{
  "jsonrpc": "2.0",
  "id": 9,
  "method": "tools/call",
  "params": {
    "name": "qnx_run",
    "arguments": {
      "name": "clockcycles-probe",
      "args": [
        "100",
        "1000"
      ],
      "timeout": 60
    }
  }
}
```

Validated response extract

```json
{
  "guest_channel": "serial",
  "exit_code": 0,
  "probe": {
    "samples": 100,
    "period_us": 1000,
    "min_us": 628.44,
    "mean_us": 1812.314,
    "p50_us": 995.918,
    "p90_us": 2173.656,
    "p99_us": 10732.523,
    "max_us": 50380.722,
    "histogram": [
      {
        "upper_us": 1,
        "count": 0
      },
      {
        "upper_us": 5,
        "count": 0
      },
      {
        "upper_us": 10,
        "count": 0
      },
      {
        "upper_us": 25,
        "count": 0
      },
      {
        "upper_us": 50,
        "count": 0
      },
      {
        "upper_us": 100,
        "count": 0
      },
      {
        "upper_us": 250,
        "count": 0
      },
      {
        "upper_us": 500,
        "count": 0
      },
      {
        "upper_us": null,
        "count": 100
      }
    ]
  }
}
```

## 10. `qnx_latency`

Started `2026-12-14T10:45:42.187261+00:00` UTC. Response time **21.649 s**.

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "qnx_latency",
    "arguments": {
      "name": "clockcycles-probe",
      "samples": 100,
      "period_us": 1000,
      "timeout": 60
    }
  }
}
```

Validated response extract

```json
{
  "guest_channel": "serial",
  "samples": 100,
  "period_us": 1000,
  "min_us": 151.916,
  "mean_us": 1659.791,
  "p50_us": 995.814,
  "p90_us": 2731.764,
  "p99_us": 8425.201,
  "max_us": 13582.804,
  "histogram": [
    {
      "upper_us": 1,
      "count": 0
    },
    {
      "upper_us": 5,
      "count": 0
    },
    {
      "upper_us": 10,
      "count": 0
    },
    {
      "upper_us": 25,
      "count": 0
    },
    {
      "upper_us": 50,
      "count": 0
    },
    {
      "upper_us": 100,
      "count": 0
    },
    {
      "upper_us": 250,
      "count": 1
    },
    {
      "upper_us": 500,
      "count": 0
    },
    {
      "upper_us": null,
      "count": 99
    }
  ]
}
```

## 11. `qnx_stop`

Started `2026-12-14T10:46:03.837118+00:00` UTC. Response time **5.182 s**.

```json
{
  "jsonrpc": "2.0",
  "id": 11,
  "method": "tools/call",
  "params": {
    "name": "qnx_stop",
    "arguments": {}
  }
}
```

Validated response extract

```json
{
  "stopped": true
}
```
