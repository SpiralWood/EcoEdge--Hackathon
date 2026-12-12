#include <libproc.h>
#include <sys/resource.h>
#include <unistd.h>
#include <stdint.h>

// Return the process energy reported by macOS, in nanojoules.
int read_process_energy(uint64_t *energy_nj) {
    struct rusage_info_v6 usage = {0};
    int status = proc_pid_rusage(getpid(), RUSAGE_INFO_V6, (rusage_info_t *)&usage);
    if (status == 0)
        *energy_nj = usage.ri_energy_nj;
    return status;
}
