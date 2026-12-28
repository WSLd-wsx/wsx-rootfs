// SPDX-License-Identifier: GPL-2.0-or-later
// Xorg modesetting probes XRGB8888 support with a temporary dumb BO.
// SectionFS accepts GPU-backed scanout only. Substitute one GBM allocation
// for the depth probe, leaving AddFB, RmFB and actual scanout to the DDX.
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include <dlfcn.h>
#include <errno.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <sys/ioctl.h>

struct create_dumb {
    uint32_t height, width, bpp, flags, handle, pitch;
    uint64_t size;
};
struct gbm_device;
struct gbm_bo;
union handle { void *ptr; uint32_t u32; uint64_t u64; };
extern struct gbm_device *gbm_create_device(int);
extern void gbm_device_destroy(struct gbm_device *);
extern struct gbm_bo *gbm_bo_create(struct gbm_device *, uint32_t, uint32_t, uint32_t, uint32_t);
extern union handle gbm_bo_get_handle(struct gbm_bo *);
extern uint32_t gbm_bo_get_stride(struct gbm_bo *);
extern void gbm_bo_destroy(struct gbm_bo *);
// Stable public GBM and KMS ABI. The ISO may omit development headers.
enum { XRGB8888 = 0x34325258, SCANOUT = 1, RENDERING = 4, LINEAR = 16 };
__attribute__((constructor)) static void isolate_probe(void) { unsetenv("LD_PRELOAD"); }
static struct gbm_device *dev;
static struct gbm_bo *bo;
static int device_fd = -1;

int drmIoctl(int fd, unsigned long request, void *arg)
{
    int (*real)(int, unsigned long, void *) = dlsym(RTLD_NEXT, "drmIoctl");
    if (!real) { errno = ENOSYS; return -1; }
    if (request == _IOWR('d', 0xb4, uint32_t) && bo && fd == device_fd &&
        *(uint32_t *)arg == gbm_bo_get_handle(bo).u32) {
        gbm_bo_destroy(bo);
        gbm_device_destroy(dev);
        bo = NULL;
        dev = NULL;
        device_fd = -1;
        return 0;
    }
    int rc = real(fd, request, arg);
    if (request != _IOWR('d', 0xb2, struct create_dumb) || rc != -1 ||
        errno != EOPNOTSUPP || dev) return rc;
    struct create_dumb *p = arg;
    struct stat a, b;
    const char *card = getenv("WSX_DRM_CARD");
    if (p->width != 32 || p->height != 32 || p->bpp != 32 || p->flags ||
        !card || fstat(fd, &a) || stat(card, &b) || !S_ISCHR(a.st_mode) ||
        !S_ISCHR(b.st_mode) || a.st_rdev != b.st_rdev) return rc;
    dev = gbm_create_device(fd);
    if (!dev) return -1;
    bo = gbm_bo_create(dev, p->width, p->height, XRGB8888, SCANOUT | RENDERING | LINEAR);
    if (!bo) {
        gbm_device_destroy(dev);
        dev = NULL;
        errno = EOPNOTSUPP;
        return -1;
    }
    device_fd = fd;
    p->handle = gbm_bo_get_handle(bo).u32;
    p->pitch = gbm_bo_get_stride(bo);
    p->size = (uint64_t)p->pitch * p->height;
    return 0;
}
