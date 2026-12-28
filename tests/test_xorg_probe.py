# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the Xorg depth probe against a simulated libdrm and GBM."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

CC = os.environ.get('CC', 'cc')
ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which(CC), 'C compiler required')
class XorgProbe(unittest.TestCase):
    def test_probe_scope_and_lifetime(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'test.c'
            source.write_text(r"""
#include <assert.h>
#include <fcntl.h>
#include <unistd.h>
#include "xorg-probe.c"

static int allocated, closed, result = EOPNOTSUPP;
static int kernel(int fd, unsigned long request, void *arg) {
    if (!result) return 0;
    errno = result;
    return -1;
}
void *dlsym(void *handle, const char *name) { return kernel; }
struct gbm_device *gbm_create_device(int fd) { return (void *)&allocated; }
void gbm_device_destroy(struct gbm_device *d) { ++closed; }
struct gbm_bo *gbm_bo_create(struct gbm_device *d, uint32_t w, uint32_t h,
                             uint32_t fmt, uint32_t flags) {
    assert(w == 32 && h == 32 && fmt == XRGB8888 && flags == 21);
    ++allocated;
    return (void *)&allocated;
}
union handle gbm_bo_get_handle(struct gbm_bo *b) { return (union handle){.u32=42}; }
uint32_t gbm_bo_get_stride(struct gbm_bo *b) { return 128; }
void gbm_bo_destroy(struct gbm_bo *b) { --allocated; }

int main(void) {
    int fd = open("/dev/null", O_RDWR);
    assert(fd >= 0);
    struct create_dumb p = {.width=32, .height=32, .bpp=32};
    unsigned long create = _IOWR('d', 0xb2, struct create_dumb);
    unsigned long destroy = _IOWR('d', 0xb4, uint32_t);
    setenv("WSX_DRM_CARD", "/dev/zero", 1);
    assert(drmIoctl(fd, create, &p) == -1 && !allocated);
    setenv("WSX_DRM_CARD", "/dev/null", 1);
    result = EACCES;
    assert(drmIoctl(fd, create, &p) == -1 && errno == EACCES && !allocated);
    result = 0;
    assert(!drmIoctl(fd, create, &p) && !allocated);
    result = EOPNOTSUPP;
    p.width = 1920;
    assert(drmIoctl(fd, create, &p) == -1 && !allocated);
    p.width = 32;
    assert(!drmIoctl(fd, create, &p) && allocated == 1);
    assert(p.handle == 42 && p.pitch == 128 && p.size == 4096);
    uint32_t other = 43;
    assert(drmIoctl(fd, destroy, &other) == -1 && allocated == 1);
    assert(!drmIoctl(fd, destroy, &p.handle) && !allocated && closed == 1);
    close(fd);
}
""")
            exe = Path(directory) / 'check'
            subprocess.run([CC, '-D_GNU_SOURCE', '-I', ROOT / 'guest', source,
                            '-o', exe, '-ldl'], check=True)
            subprocess.run([exe], check=True)
