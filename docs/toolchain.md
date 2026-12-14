# QNX SDP 8.0 toolchain

Target QNX OS 8.0 on x86-64 QEMU. QNX Everywhere supplies the non-commercial SDP license. The build host is x86-64 AlmaLinux 10.1 with Docker 29.10.2. An Ubuntu 24.04 container provides QEMU, the Software Center desktop, and the Linux build tools. The build host lacks `/dev/kvm`, so the QEMU commands here use TCG. [QNX Everywhere](https://qnx.software/en/developers/get-started/qnx-everywhere) · [Supported QEMU hosts](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti_qemu/about.html)

| Component | Version or package |
| --- | --- |
| QNX Software Center for Linux | 2.0.4, build `202501021438` |
| QNX Software Development Platform | QNX guest release `8.0.0`, kernel build `2026/10/30-09:10:05EDT` |
| QNX cross-compiler | GCC `12.2.0`, variant `gcc_ntox86_64` |
| QNX SDP 8.0 Quick Start Target Image for QEMU | `com.qnx.qnx800.quickstart.qemu`, documented build `0.5.0.00050T202609021847L` |
| Build container | `qnx-pilot-toolchain:ubuntu24.04` |
| QEMU (`qemu-system-x86`) | `1:8.2.2+ds-0ubuntu1.20` |
| Xvfb | `2:21.1.12-1ubuntu1.9` |
| x11vnc, noVNC, websockify | `0.9.16-10`, `1:1.3.0-2`, `0.10.0+dfsg1-5build2` |
| Python 3, Git, GCC, Make | `3.12.3-0ubuntu2.1`, `1:2.43.0-1ubuntu7.5`, `4:13.2.0-7ubuntu1`, `4.3-4.1build2` |

Software Center artifacts and the target image may be updated by QNX. The package names and versions above identify the official Linux installer and QEMU image documented for this setup. [Software Center download](https://www.qnx.com/download/feature.html?programid=79441) · [QNX Everywhere release notes](https://qnx.com/developers/docs/qnxeverywhere/rel_notes.html)

## Bring up the setup desktop

Run the following from a copy of the repository on an x86-64 Linux Docker host. The sprint copy is at `/root/qnx-pilot`.

```bash
sudo bash infra/bringup.sh
```

The container listens on `0.0.0.0:6080` internally. Docker publishes the port on the host's loopback interface, and an SSH tunnel protects browser traffic during myQNX login. On the browser computer, use the build host's key-authenticated SSH connection to forward the port.

```bash
ssh -NT -L 127.0.0.1:6080:127.0.0.1:6080 root@BUILD_HOST
```

Open [the noVNC desktop](http://127.0.0.1:6080/vnc.html). The generated VNC password is in `/root/qnx-pilot/infra/novnc-access.txt` on the build host. Read it privately over SSH. The password authenticates the desktop connection. Enter your myQNX sign-in details inside QNX Software Center after it launches. [noVNC and websockify](https://github.com/novnc/noVNC)

| Host path | Purpose |
| --- | --- |
| `/root/qnx-pilot` | Project on the build host, mounted at `/work` in the container |
| `/root/qnx-pilot/.qnx-pilot` | Pilot staging and VM state, writable by UID/GID 10001 as `/work/.qnx-pilot` |
| `/opt/qnx/downloads` | Installer staging |
| `/opt/qnx/home` | Persistent home for the container user `qnx`, including Software Center and license state |
| `/opt/qnx/qnx800` | SDP install path to select in Software Center |
| `/opt/qnx/qnx800/images/qemu` | QEMU Quick Start Target Image package contents |

## Install as the QNX account owner

1. Download [QNX Software Center 2.0.4 for Linux](https://www.qnx.com/download/feature.html?programid=79441) from QNX after signing in. The [exact installer URL](https://www.qnx.com/download/download/79441/qnx-setup-2.0.4-202501021438-linux.run) redirected to myQNX sign-in in the anonymous build-host request. QNX publishes the expected size of 104,701,288 bytes and MD5 `bca161a97ab3e14189cf8e7c8227fb7d`. The launcher checks both before running it.
2. From the browser computer, upload and stage the file on the build host. Replace `BUILD_HOST` with its SSH hostname or address.

   ```bash
   scp qnx-setup-2.0.4-202501021438-linux.run \
     root@BUILD_HOST:/opt/qnx/downloads/qnx-setup-2.0.4-202501021438-linux.run.upload
   ssh root@BUILD_HOST '
     installer=/opt/qnx/downloads/qnx-setup-2.0.4-202501021438-linux.run
     chmod 0755 "$installer.upload" && mv "$installer.upload" "$installer"
   '
   ```

3. Open the noVNC desktop and connect. The **QNX Software Center installer** opens in a terminal. Read the license terms, press `q` to leave the pager, and enter `y` at the prompt if you accept the terms. The installer puts Software Center at `/opt/qnx/home/qnx/qnxsoftwarecenter/qnxsoftwarecenter` and the desktop then opens it. [QNX Software Center installation notes](https://www.qnx.com/developers/articles/inst_6963_4.html)
4. Sign in to Software Center and activate the free QNX Everywhere license. Install **QNX Software Development Platform 8.0** to `/opt/qnx/qnx800`. In that installation's package list, install **QNX SDP 8.0 Quick Start Target Image for QEMU** (`com.qnx.qnx800.quickstart.qemu`). Clear **Show Only Latest Version** if the package is hidden. [Image installation](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti_qemu/getting_started.html) · [QNX Everywhere release notes](https://qnx.com/developers/docs/qnxeverywhere/rel_notes.html)

### Owner-operated CLI alternative

The installed Software Center includes `/opt/qnx/home/qnx/qnxsoftwarecenter/qnxsoftwarecenter_clt`. QNX documents `-syncLicenseKeys` and `-activateAll` for account entitlements, `-addLicenseKey` for a specific entitlement, and `-installBaseline` and `-installPackage` for installation. `@/absolute/path/to/options_file` loads arguments from a file with one argument per line. The owner can supply `-myqnx.user` and `-myqnx.password` in that private file. QNX warns that supplying the password directly on the command line can leave plaintext in its log. Keep the options file owner-controlled with mode `0600` and outside the project checkout. [QNX command-line reference](https://www.qnx.com/developers/docs/qsc/com.qnx.doc.qsc.user_guide/topic/commandline_qsc.html)

After the license is deployed, synchronized into Software Center, and activated, run the installer with the container's normal `qnx` user and home. Use a private options file containing the authentication arguments. The installer mirrors `qnx800`, queries the available package IDs, creates the `com.qnx.qnx800` baseline at `/opt/qnx/qnx800`, and then adds `com.qnx.qnx800.quickstart.qemu`. [QNX baseline install example](https://qnx.software/en/blog/2026/using-qnx-sdp-with-wsl2-on-windows) · [QNX image package](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti_qemu/getting_started.html)

```bash
docker exec qnx-pilot-toolchain bash /work/infra/install-sdp.sh /opt/qnx/home/private-qsc-options-file
```

The corresponding package commands are `qnxsoftwarecenter_clt @OPTIONS -destination /opt/qnx/qnx800 -installBaseline com.qnx.qnx800` and `qnxsoftwarecenter_clt @OPTIONS -destination /opt/qnx/qnx800 -installPackage com.qnx.qnx800.quickstart.qemu`. Here `@OPTIONS` stands for `@` followed by the absolute path to the owner's file. Package availability for the owner's entitlement is checked when the script runs. [QNX command-line reference](https://www.qnx.com/developers/docs/qsc/com.qnx.doc.qsc.user_guide/topic/commandline_qsc.html)

The owner's myQNX **Registered Products** page lists the deployed product's license key separately from its serial number. If Software Center needs the key explicitly, the owner can add `-addLicenseKey` and the product's license key as separate lines in a private options file and invoke `qnxsoftwarecenter_clt @OPTIONS`. This adds the specified entitlement and attempts to activate it. Online activation and package downloads may still require myQNX account authentication. [Registered Products](https://www.qnx.com/developers/docs/qsc/com.qnx.doc.qsc.user_guide/topic/view_registered_products.html) · [QNX CLI licensing](https://www.qnx.com/developers/docs/qsc/com.qnx.doc.qsc.user_guide/topic/commandline_qsc.html)

After GUI sign-in and activation, `qnxsoftwarecenter_clt -listLicenseKeys` can check the local entitlement under the same container user. Passing an empty options file to `install-sdp.sh` tests whether that installation can mirror and install without explicit authentication arguments. QNX documents myQNX authentication for server operations, so local key activation alone does not establish that the remote mirror will authorize the request. [QNX CLI authentication](https://www.qnx.com/developers/docs/qsc/com.qnx.doc.qsc.user_guide/topic/commandline_qsc.html)

## Build and make a boot image

Open a shell as the container user that owns the installation and license state.

```bash
docker exec -it qnx-pilot-toolchain bash
source /work/infra/qnx-env.sh
printf '%s\n' "$QNX_HOST" "$QNX_TARGET"
command -v qcc mkifs ntox86_64-readelf qemu-system-x86_64
qcc -V
qcc -Vgcc_ntox86_64 -Wall -Wextra -o hello hello.c
ntox86_64-readelf -h hello
mkifs -v hello.build hello.ifs
```

Use the full `gcc_ntox86_64` variant for QNX x86-64 C. The `ntox86_64-*` tools operate on QNX-target objects. In a Multiboot IFS, `mkifs` bundles the bootstrap, startup program, kernel, target executable, interpreter, and shared libraries from the buildfile. The project includes a runnable example in [infra/smoke-hello.sh](../infra/smoke-hello.sh). [qcc reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/q/qcc.html) · [QNX Multiboot hello tutorial](https://qnx.software/en/blog/2026/qnxe-ftbu-3)

### Standalone IFS smoke test

The verified [E01 run](../experiments/e01-hello-qemu/README.md) captured a QNX 8.0.0 x86-64 hello marker 2,322 ms after QEMU launched under TCG.

On the build host, run the bundled hello experiment. It builds a Multiboot IFS and boots it with `qemu-system-x86_64 -accel tcg -cpu max -smp 1 -display none -kernel hello.ifs`. The script checks the guest program's release and machine on serial and saves build and boot evidence.

```bash
install -d -o 10001 -g 10001 /root/qnx-pilot/experiments/e01-hello-qemu
docker exec -e QNX_KEEP_SMOKE_IFS=1 qnx-pilot-toolchain bash /work/infra/smoke-hello.sh
```

The SDP watcher on the build host runs the same command when the compiler and image tools appear. The environment helper finds `/opt/qnx/qnx800` or `/opt/qnx/home/qnx800`. Set `QNX_SDP_DIR` before sourcing it if you installed elsewhere. For Pilot MCP's SSH backend, set `QNX_PILOT_CONTAINER=qnx-pilot-toolchain` and `QNX_PILOT_SDP_ENV=/work/infra/qnx-env.sh`. This command boots the IFS from a passed smoke run and writes the guest serial stream to standard output. Stop it after reading the hello marker.

Use workspace-relative output paths under `.qnx-pilot/artifacts/` for Pilot's `build` and `mkifs` operations. Bring-up prepares this directory for the container user. Pilot also accepts other workspace-relative output directories when the container user has write permission there.

```bash
docker exec qnx-pilot-toolchain qemu-system-x86_64 -accel tcg -cpu max -smp 1 -m 256M -display none -monitor none -nic none -no-reboot -kernel /work/experiments/e01-hello-qemu/hello.ifs -serial stdio
```

### QEMU Quick Start Target Image

In the container, unpack the package after sourcing the SDP environment. The image includes a disk and an IFS under `output/`. QNX's stock launcher is `mkqnximage --run`, with `mkqnximage --run=-h` for headless mode. The 50,826,834,432-byte vendor extent passed `qemu-img info` on the build host. A headless TCG probe reached startup and mounted the disk filesystems. It did not reach a usable Screen service or a verified SSH login.

```bash
source /opt/qnx/qnx800/qnxsdp-env.sh
cd /opt/qnx/qnx800/images/qemu
test -f qemu/output/ifs.bin || bash ./unpack_qemu_image.sh
cd qemu

qemu-system-x86_64 \
  -accel tcg -cpu max -smp 4 -m 4G \
  -drive file=output/disk-qemu.vmdk,format=vmdk,if=ide,id=drv0 -snapshot \
  -kernel output/ifs.bin \
  -netdev user,id=net0 -device virtio-net-pci,netdev=net0,mac=52:54:00:91:01:ea \
  -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0 \
  -display none -monitor none -serial stdio
```

The Quick Start image and the standalone IFS exercise different paths. The former runs the vendor's disk image. The latter verifies the project's `qcc` → `mkifs` → serial boot path. [QEMU device and image options](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti_qemu/additional_specs.html) · [mkqnximage reference](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkqnximage.html)

## Check guest SSH for deploy and run

Run both probes as root on the build host once SDP 8.0 is active. Let the Quick Start package finish unpacking before starting its VM. Its `ifs.bin` and VMDK descriptor can appear before the VMDK disk extent is fully written. The probes forward guest SSH to the toolchain container's loopback on port 2224 for Quick Start and port 2225 for the custom IFS. Each probe checks the daemon, attempts public-key authentication, deploys a QNX executable over SSH, checks its output, and stops its VM.

```bash
cd /root/qnx-pilot
bash infra/probe-guest-ssh.sh quickstart
bash infra/probe-guest-ssh.sh ifs
```

The stock-image probe tries `qnxuser` and `root`. If SSH responds but refuses the dedicated public key, inspect the vendor guest's serial console to confirm the account and its authorized-keys path. Persist key enrollment in a dedicated `quickstart.qcow2` overlay in `/opt/qnx/home/.pilot-guest`, with the vendor VMDK as its backing file. The probe uses that overlay when present and discards its own changes. The custom IFS is a candidate for `qnxuser` with public-key authentication, VirtIO networking, and a writable RAM disk for deployment. Generated keys, IFS and per-run logs live in `/opt/qnx/home/.pilot-guest` on the build host. Treat the exact login and canonical boot command as pending until the host probe records `QNX_PILOT_DEPLOY_RUN`. [QNX guest console setup](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti_qemu/getting_started.html) · [QNX VirtIO PCI driver](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/d/devs-vtnet_pci.so.html) · [QNX SSH daemon](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/s/sshd.html)

The VirtIO test on the custom IFS showed `vtnet0` active at `10.0.2.15` and `sshd` listening on port 22. The private capture showed forwarded SYN packets on the virtual network without a SYN-ACK. The E1000 retry reached PCI driver attachment but timed out waiting for `em0`. The current custom probe tests legacy VirtIO with the same named volatile `/dev/pilotram0` as the serial demo. The vendor probe verifies the complete extent with `qemu-img info` before boot.

Single-vCPU tests also ended before SSH authentication. The custom daemon listened without offering a host key through the loopback forward, and Quick Start's `post_start` service timed out after Screen initialization failed. The next diagnostics compare the custom user-network policy and a separate offscreen SDL run of Quick Start.

## Capture the 1080p recording display

The `qnx-pilot-recording` container runs Xvfb `:98` at 1920×1080×24. It has its own port and access file. On the browser computer, forward port 6081 over SSH and open [the recording desktop](http://127.0.0.1:6081/vnc.html). The access file is `/root/qnx-pilot/recordings/novnc-access.txt` on the build host.

```bash
ssh -NT -L 127.0.0.1:6081:127.0.0.1:6081 root@BUILD_HOST
```

Run the recorder in that container so it uses the same X display and Xauthority. Captures go to `/root/qnx-pilot/recordings` on the host.

```bash
docker exec -it qnx-pilot-recording bash /work/video/record.sh --display :98 --out-dir /recordings
```
