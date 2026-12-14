---
title: "Zero to real-time on QNX 8.0 with an AI agent"
subtitle: "Boot your own QNX image, read from a user-space device, and measure wake-up jitter with a repeatable serial workflow."
minutes: 4
---

## What you will build

Your first program will print its own QNX release from inside a minimal QEMU guest. Then you'll boot a separate image that starts a resource manager at `/dev/sensor0`. Finally, you'll package a timing probe with QNX Pilot, transfer a fresh copy to a running guest over serial, and ask for a second measurement. You can drive that last workflow directly with the CLI or give the same operations to an MCP-capable agent.

The examples use **QNX SDP 8.0**, **QNX OS 8.0 on x86_64**, and **QEMU TCG**. TCG emulates the CPU in software. It makes these experiments possible on a build host without hardware virtualization. The measured runs show how to collect timing evidence and why deadlines can be missed under emulation.

## Before you start

- Use an x86_64 Linux build host with QEMU, Bash and a licensed QNX SDP 8.0 installation. A graphical desktop or remote desktop is needed for the Software Center route in step 1. Bring your own myQNX account and license.
- Clone or download [the QNX Pilot source on GitHub](https://github.com/dotprogrammers/qnx-pilot). The repository root contains `qnx_pilot/`, `infra/`, `images/`, `apps/` and `experiments/`. Steps identify commands that run inside the build environment, on the control computer, or in the guest. When running in a container, the build environment is the shell *inside* that container.
- For Pilot, use Python 3.11 or newer and OpenSSH on the control computer. Configure key-based SSH and verify the Linux build host's host key before connecting. A macOS control computer works with a remote x86_64 Linux build host.
- You can read the whole tutorial and try the clearly marked simulator in step 7 without the SDP. The real path uses standalone Multiboot images. It needs no vendor Quick Start disk, guest network interface or guest SSH login.

## Steps

<!-- TOC -->
