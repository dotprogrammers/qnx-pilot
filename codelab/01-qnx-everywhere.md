---
step: 1
title: "Get QNX Everywhere and install SDP 8.0"
minutes: 25
requires_toolchain: false
---

# 1. Get QNX Everywhere and install SDP 8.0

The Software Development Platform supplies the cross-compiler, QNX headers, target libraries and boot components. QEMU is a separate host program. Start by getting a QNX license and installing the SDP on the Linux machine where you'll build.

## Get the license and installer

1. Follow [QNX Everywhere](https://qnx.software/en/developers/get-started/qnx-everywhere) to get the non-commercial QNX SDP entitlement through your myQNX account.
2. Download [QNX Software Center for Linux](https://www.qnx.com/download/feature.html?programid=79441). The reference environment used the x86_64 Linux installer version 2.0.4, build `202501021438`. If you download another version, use its actual filename in the next command.
3. In a graphical Linux session, open a Bash terminal in the download directory and run the installer. Read its license terms and continue if you accept them.

```bash
chmod +x qnx-setup-2.0.4-202501021438-linux.run
./qnx-setup-2.0.4-202501021438-linux.run
```

Expect an installer and then the Software Center application. Sign into Software Center, activate your entitlement, and install **QNX Software Development Platform 8.0** with x86_64 target support. Record the installation directory. If you maintain the SDK in a container, install and activate it as the same user that will run the compiler. The core tutorial needs the SDP itself. Leave the Quick Start Target Image for a later exercise.

## Load the environment

Open a Bash terminal in your build environment. Use the path you selected in Software Center. This example uses `/opt/qnx/qnx800`, the reference install location.

```bash
export QNX_SDP_DIR=/opt/qnx/qnx800
source "$QNX_SDP_DIR/qnxsdp-env.sh"
printf 'QNX_TARGET=%s\n' "$QNX_TARGET"
command -v qcc mkifs ntox86_64-readelf
qcc -Vgcc_ntox86_64 --version
```

The path and tool version can differ with your installation and SDP update. This line is from the E01 compiler record.

```expected
Toolchain:  12.2.0	Version:  gcc_ntox86_64
```

You will need to source the environment again in each new build shell. Inside the project's Ubuntu toolchain container, `source /work/infra/qnx-env.sh` is a convenience wrapper that looks for the SDP and honors `QNX_SDP_DIR`. A successful version check gives you the compiler configuration. The first boot will check that the resulting program actually runs on QNX.

::: checkpoint Checkpoint
`qcc`, `mkifs` and `ntox86_64-readelf` resolve to QNX tools, and the compiler version command identifies `gcc_ntox86_64`.
:::
