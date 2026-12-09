/* Force-included on Windows. MinGW has no sysconf(). */
#ifndef WIN_COMPAT_H
#define WIN_COMPAT_H

#ifdef _WIN32
#include <windows.h>

#define _SC_NPROCESSORS_ONLN 84

static inline long win_sysconf(int name) {
    if (name != _SC_NPROCESSORS_ONLN) return -1;
    SYSTEM_INFO si;
    GetSystemInfo(&si);
    return (long)si.dwNumberOfProcessors;
}
#define sysconf win_sysconf
#endif

#endif
