---
step: 3
title: "Cross-compile your first QNX program"
minutes: 10
requires_toolchain: true
---

# 3. Cross-compile your first QNX program

Now recreate the example in a clean directory in the Bash build environment with the SDP sourced. The program checks the *target* at compile time and then asks the *running guest* for its identity. That gives you a stronger check than a hello string alone.

```bash
mkdir -p "$HOME/qnx-codelab/hello"
cd "$HOME/qnx-codelab/hello"
cat > hello.c <<'SRC'
#include <stdio.h>
#include <sys/utsname.h>

#if !defined(__QNXNTO__) || !defined(__x86_64__)
#error This smoke test must be built for QNX x86-64.
#endif

int main(void)
{
    struct utsname info;
    if (uname(&info) == -1) {
        perror("uname");
        return 1;
    }

    printf("QNX_PILOT_HELLO sysname=%s release=%s arch=x86_64 machine=%s build=%s\n",
           info.sysname, info.release, info.machine, info.version);
    return fflush(stdout) == 0 ? 0 : 1;
}
SRC
qcc -Vgcc_ntox86_64 -Wall -Wextra -o hello hello.c
file hello
ntox86_64-readelf -l hello | grep interpreter
```

E01's `file` output identified the executable as x86-64, dynamically linked, with interpreter `/usr/lib/ldqnx-64.so.2`. Build IDs and other metadata may differ. The interpreter line you should find with `readelf` is:

```expected
[Requesting program interpreter: /usr/lib/ldqnx-64.so.2]
```

`qcc` is the QNX compiler driver. The `-Vgcc_ntox86_64` configuration selects the QNX x86_64 C compiler and runtime. An executable can have the same CPU architecture as your Linux host and still require a different OS ABI. Keep `hello` for the IFS in the next step. Target tools such as `ntox86_64-readelf` examine it safely on Linux.

::: checkpoint Checkpoint
Both inspection tools identify the x86_64 executable and its QNX loader. The guest identity line comes when you run it in step 4.
:::
