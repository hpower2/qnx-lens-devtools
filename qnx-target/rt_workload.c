/*
 * rt_workload.c — QNX SDP 8.0 Real-Time Workload & Priority Inversion Reproducer
 *
 * Demonstrates authentic QNX Neutrino 8.0 APIs:
 *   - pthread_mutexattr_setprotocol(&attr, PTHREAD_PRIO_INHERIT vs PTHREAD_PRIO_NONE)
 *   - SCHED_FIFO real-time thread priorities (high=63, medium=25, low=10)
 *   - QNX microkernel IPC: ChannelCreate(), ConnectAttach(), MsgSend(), MsgReceive(), MsgReply()
 *   - QNX System Profiler user tracepoints: TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT, ...)
 *   - QNX slog2 structured logging: slog2_register(), slog2f()
 *   - High-resolution hardware timing: ClockCycles() + SYSPAGE_ENTRY(qtime)->cycles_per_sec
 *
 * Build with QNX SDP 8.0:
 *   source $QNX_HOST/../qnxsdp-env.sh
 *   make ARCH=x86_64   # or ARCH=aarch64le
 *
 * Run on QNX 8.0 QEMU target:
 *   ./rt_workload --mode inversion   # triggers unbounded priority inversion
 *   ./rt_workload --mode pip         # enables QNX PTHREAD_PRIO_INHERIT fix
 */

#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include <sys/neutrino.h>
#include <sys/slog2.h>
#include <sys/syspage.h>
#include <sys/trace.h>

#define PRIO_HIGH_BRAKE   63
#define PRIO_MED_UI       25
#define PRIO_LOW_CAN      10
#define NUM_CYCLES        5

typedef struct {
    int use_pip;
    int chid;
    pthread_mutex_t shared_can_mutex;
    slog2_buffer_t slog_handle;
    volatile int stop;
    uint64_t cps;
} app_ctx_t;

typedef struct {
    uint32_t seq;
    uint64_t send_cycles;
} ipc_req_t;

typedef struct {
    uint32_t seq;
    int status;
} ipc_resp_t;

static void busy_spin_us(uint64_t cps, uint64_t usec) {
    uint64_t start = ClockCycles();
    uint64_t target = (cps / 1000000ULL) * usec;
    while ((ClockCycles() - start) < target) {
        __asm__ volatile("" ::: "memory");
    }
}

static void *ipc_server_thread(void *arg) {
    app_ctx_t *ctx = (app_ctx_t *)arg;
    ipc_req_t req;
    ipc_resp_t resp;

    while (!ctx->stop) {
        int rcvid = MsgReceive(ctx->chid, &req, sizeof(req), NULL);
        if (rcvid <= 0) {
            continue;
        }
        /* Simulate CAN frame validation on devc-can server */
        busy_spin_us(ctx->cps, 35);
        resp.seq = req.seq;
        resp.status = 0;
        MsgReply(rcvid, EOK, &resp, sizeof(resp));
    }
    return NULL;
}

static void *low_can_logger_thread(void *arg) {
    app_ctx_t *ctx = (app_ctx_t *)arg;
    for (int i = 0; i < NUM_CYCLES && !ctx->stop; i++) {
        pthread_mutex_lock(&ctx->shared_can_mutex);
        TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT, 10, "can_logger:locked_mutex");
        /* Hold shared CAN ring buffer mutex while doing work */
        busy_spin_us(ctx->cps, 600);
        TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT, 11, "can_logger:unlocking_mutex");
        pthread_mutex_unlock(&ctx->shared_can_mutex);
        usleep(4000);
    }
    return NULL;
}

static void *med_infotainment_thread(void *arg) {
    app_ctx_t *ctx = (app_ctx_t *)arg;
    usleep(150);
    for (int i = 0; i < NUM_CYCLES && !ctx->stop; i++) {
        TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT, 20, "infotainment_ui:preempt_burst");
        /* Medium-priority CPU burst preempts low_can_logger if PIP is disabled */
        busy_spin_us(ctx->cps, 2100);
        usleep(3000);
    }
    return NULL;
}

static void *high_brake_ctrl_thread(void *arg) {
    app_ctx_t *ctx = (app_ctx_t *)arg;
    int coid = ConnectAttach(0, 0, ctx->chid, _NTO_SIDE_CHANNEL, 0);

    for (int i = 0; i < NUM_CYCLES && !ctx->stop; i++) {
        usleep(200);
        uint64_t t0 = ClockCycles();
        TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT, 30, "brake_ctrl:acquire_mutex");
        pthread_mutex_lock(&ctx->shared_can_mutex);
        uint64_t wait_us = ((ClockCycles() - t0) * 1000000ULL) / ctx->cps;
        pthread_mutex_unlock(&ctx->shared_can_mutex);

        if (wait_us > 1000ULL) {
            slog2f(ctx->slog_handle, 102, SLOG2_ERROR,
                   "brake_ctrl deadline miss: mutex wait=%llu us > 1000 us SLA (pip=%d)",
                   (unsigned long long)wait_us, ctx->use_pip);
        } else {
            slog2f(ctx->slog_handle, 105, SLOG2_INFO,
                   "brake_ctrl cycle %d complete: mutex wait=%llu us (PASS, pip=%d)",
                   i, (unsigned long long)wait_us, ctx->use_pip);
        }

        if (coid >= 0) {
            ipc_req_t req = { .seq = (uint32_t)i, .send_cycles = ClockCycles() };
            ipc_resp_t resp;
            MsgSend(coid, &req, sizeof(req), &resp, sizeof(resp));
        }
        usleep(3500);
    }

    if (coid >= 0) {
        ConnectDetach(coid);
    }
    return NULL;
}

static int spawn_rt_thread(pthread_t *tid, int prio, void *(*fn)(void *), void *arg) {
    pthread_attr_t attr;
    struct sched_param sp;
    pthread_attr_init(&attr);
    pthread_attr_setinheritsched(&attr, PTHREAD_EXPLICIT_SCHED);
    pthread_attr_setschedpolicy(&attr, SCHED_FIFO);
    sp.sched_priority = prio;
    pthread_attr_setschedparam(&attr, &sp);
    int rc = pthread_create(tid, &attr, fn, arg);
    pthread_attr_destroy(&attr);
    return rc;
}

int main(int argc, char **argv) {
    app_ctx_t ctx;
    memset(&ctx, 0, sizeof(ctx));
    ctx.use_pip = 0;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--mode") == 0 && i + 1 < argc) {
            ctx.use_pip = (strcmp(argv[++i], "pip") == 0);
        } else if (strcmp(argv[i], "--pip") == 0) {
            ctx.use_pip = 1;
        }
    }

    ctx.cps = SYSPAGE_ENTRY(qtime)->cycles_per_sec;

    /* Register QNX slog2 buffer */
    slog2_buffer_set_config_t bcfg;
    memset(&bcfg, 0, sizeof(bcfg));
    bcfg.buffer_set_name = "rt_workload";
    bcfg.num_buffers = 1;
    bcfg.verbosity_level = SLOG2_INFO;
    bcfg.buffer_config[0].buffer_name = "adas";
    bcfg.buffer_config[0].num_pages = 4;
    if (slog2_register(&bcfg, &ctx.slog_handle, 0) != 0) {
        fprintf(stderr, "slog2_register failed: %s\n", strerror(errno));
    }

    /* Configure mutex protocol: PTHREAD_PRIO_INHERIT (fix) vs PTHREAD_PRIO_NONE (bug) */
    pthread_mutexattr_t mattr;
    pthread_mutexattr_init(&mattr);
    pthread_mutexattr_setprotocol(&mattr, ctx.use_pip ? PTHREAD_PRIO_INHERIT : PTHREAD_PRIO_NONE);
    pthread_mutex_init(&ctx.shared_can_mutex, &mattr);
    pthread_mutexattr_destroy(&mattr);

    /* Create QNX Neutrino IPC channel (inherits client priority unless _NTO_CHF_FIXED_PRIORITY) */
    ctx.chid = ChannelCreate(0);
    if (ctx.chid == -1) {
        perror("ChannelCreate");
        return 1;
    }

    slog2f(ctx.slog_handle, 100, SLOG2_INFO,
           "QNX 8.0 rt_workload starting (mode=%s, cps=%llu)",
           ctx.use_pip ? "pip" : "inversion", (unsigned long long)ctx.cps);

    pthread_t t_srv, t_low, t_med, t_high;
    spawn_rt_thread(&t_srv, 48, ipc_server_thread, &ctx);
    spawn_rt_thread(&t_low, PRIO_LOW_CAN, low_can_logger_thread, &ctx);
    spawn_rt_thread(&t_med, PRIO_MED_UI, med_infotainment_thread, &ctx);
    spawn_rt_thread(&t_high, PRIO_HIGH_BRAKE, high_brake_ctrl_thread, &ctx);

    pthread_join(t_high, NULL);
    pthread_join(t_med, NULL);
    pthread_join(t_low, NULL);

    ctx.stop = 1;
    ChannelDestroy(ctx.chid);
    pthread_mutex_destroy(&ctx.shared_can_mutex);

    printf("rt_workload complete (mode=%s)\n", ctx.use_pip ? "pip" : "inversion");
    return 0;
}
