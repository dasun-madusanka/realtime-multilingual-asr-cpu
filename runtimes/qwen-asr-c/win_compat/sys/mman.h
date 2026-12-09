/* Minimal read-only mmap for MinGW, enough for qwen_asr_safetensors.c. */
#ifndef WIN_COMPAT_MMAN_H
#define WIN_COMPAT_MMAN_H

#include <io.h>
#include <stddef.h>
#include <windows.h>

#define PROT_READ 1
#define MAP_PRIVATE 2
#define MAP_FAILED ((void *)-1)

static inline void *mmap(void *addr, size_t len, int prot, int flags, int fd, long off) {
    (void)addr; (void)prot; (void)flags; (void)off;
    HANDLE file = (HANDLE)_get_osfhandle(fd);
    if (file == INVALID_HANDLE_VALUE) return MAP_FAILED;
    HANDLE map = CreateFileMappingA(file, NULL, PAGE_READONLY, 0, 0, NULL);
    if (!map) return MAP_FAILED;
    void *view = MapViewOfFile(map, FILE_MAP_READ, 0, 0, len);
    CloseHandle(map); /* the view keeps the mapping alive */
    return view ? view : MAP_FAILED;
}

static inline int munmap(void *addr, size_t len) {
    (void)len;
    return UnmapViewOfFile(addr) ? 0 : -1;
}

#endif
