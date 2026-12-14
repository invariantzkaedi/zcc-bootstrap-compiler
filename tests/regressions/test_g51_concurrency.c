#define _GNU_SOURCE
#include <errno.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include "sqlite3.h"

typedef struct {
    int tid;
    int iters;
    const char *db_path;
    pthread_mutex_t *start_mu;
    pthread_cond_t *start_cv;
    int *go_flag;
    int *ready_count;
    int total_threads;
    long long local_sum;
    int committed;
    int busy_retries;
    int errors;
} WorkerArg;

static uint64_t monotonic_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000ULL + (uint64_t)ts.tv_nsec / 1000ULL;
}

typedef struct {
    pthread_mutex_t *mu;
    int trylock_rc;
} ProbeArg;

static void *trylock_probe_thread(void *p) {
    ProbeArg *pa = (ProbeArg *)p;
    pa->trylock_rc = pthread_mutex_trylock(pa->mu);
    if (pa->trylock_rc == 0) {
        pthread_mutex_unlock(pa->mu);
    }
    return NULL;
}

typedef struct {
    pthread_mutex_t *mu;
    pthread_cond_t *cv;
    int *signaled;
} WakeArg;

static void *waker_thread(void *p) {
    WakeArg *wa = (WakeArg *)p;
    struct timespec nap = {0, 10000000L}; /* 10ms */
    nanosleep(&nap, NULL);
    pthread_mutex_lock(wa->mu);
    *(wa->signaled) = 1;
    pthread_cond_signal(wa->cv);
    pthread_mutex_unlock(wa->mu);
    return NULL;
}

static int test_pthread_semantics(void) {
    /* 1. Recursive mutex semantics + cross-thread trylock EBUSY */
    pthread_mutexattr_t r_attr;
    pthread_mutex_t r_mu;
    if (pthread_mutexattr_init(&r_attr) != 0) return 1;
    if (pthread_mutexattr_settype(&r_attr, PTHREAD_MUTEX_RECURSIVE) != 0) return 2;
    if (pthread_mutex_init(&r_mu, &r_attr) != 0) return 3;

    for (int i = 0; i < 4; i++) {
        if (pthread_mutex_lock(&r_mu) != 0) return 4;
    }
    ProbeArg pa = {&r_mu, 0};
    pthread_t th;
    pthread_create(&th, NULL, trylock_probe_thread, &pa);
    pthread_join(th, NULL);
    if (pa.trylock_rc != EBUSY) return 5;

    for (int i = 0; i < 3; i++) {
        if (pthread_mutex_unlock(&r_mu) != 0) return 6;
    }
    /* Still held once: probe must still see EBUSY */
    pa.trylock_rc = 0;
    pthread_create(&th, NULL, trylock_probe_thread, &pa);
    pthread_join(th, NULL);
    if (pa.trylock_rc != EBUSY) return 7;

    if (pthread_mutex_unlock(&r_mu) != 0) return 8;
    /* Now unheld: probe must succeed */
    pa.trylock_rc = -1;
    pthread_create(&th, NULL, trylock_probe_thread, &pa);
    pthread_join(th, NULL);
    if (pa.trylock_rc != 0) return 9;

    pthread_mutex_destroy(&r_mu);
    pthread_mutexattr_destroy(&r_attr);

    /* 2. Errorcheck mutex semantics: self-deadlock EDEADLK and unowned unlock EPERM */
    pthread_mutexattr_t e_attr;
    pthread_mutex_t e_mu;
    pthread_mutexattr_init(&e_attr);
    pthread_mutexattr_settype(&e_attr, PTHREAD_MUTEX_ERRORCHECK);
    pthread_mutex_init(&e_mu, &e_attr);

    if (pthread_mutex_unlock(&e_mu) != EPERM) return 10;
    if (pthread_mutex_lock(&e_mu) != 0) return 11;
    if (pthread_mutex_lock(&e_mu) != EDEADLK) return 12;
    if (pthread_mutex_unlock(&e_mu) != 0) return 13;
    pthread_mutex_destroy(&e_mu);
    pthread_mutexattr_destroy(&e_attr);

    /* 3. Condvar timedwait timeout (ETIMEDOUT) and wakeup */
    pthread_mutex_t c_mu = PTHREAD_MUTEX_INITIALIZER;
    pthread_cond_t c_cv = PTHREAD_COND_INITIALIZER;
    struct timespec dl;
    clock_gettime(CLOCK_REALTIME, &dl);
    dl.tv_nsec += 15000000L; /* +15ms */
    if (dl.tv_nsec >= 1000000000L) {
        dl.tv_sec += 1;
        dl.tv_nsec -= 1000000000L;
    }
    pthread_mutex_lock(&c_mu);
    int wrc = pthread_cond_timedwait(&c_cv, &c_mu, &dl);
    pthread_mutex_unlock(&c_mu);
    if (wrc != ETIMEDOUT) return 14;

    int signaled = 0;
    WakeArg wa = {&c_mu, &c_cv, &signaled};
    pthread_create(&th, NULL, waker_thread, &wa);
    clock_gettime(CLOCK_REALTIME, &dl);
    dl.tv_sec += 2;
    pthread_mutex_lock(&c_mu);
    while (!signaled) {
        int rc2 = pthread_cond_timedwait(&c_cv, &c_mu, &dl);
        if (rc2 != 0) {
            pthread_mutex_unlock(&c_mu);
            pthread_join(th, NULL);
            return 15;
        }
    }
    pthread_mutex_unlock(&c_mu);
    pthread_join(th, NULL);
    pthread_cond_destroy(&c_cv);
    pthread_mutex_destroy(&c_mu);
    return 0;
}

static int exec_retry_busy(sqlite3 *db, const char *sql, int *busy_retries) {
    for (int attempt = 0; attempt < 200; attempt++) {
        char *err = NULL;
        int rc = sqlite3_exec(db, sql, NULL, NULL, &err);
        if (rc == SQLITE_OK) return SQLITE_OK;
        sqlite3_free(err);
        if (rc == SQLITE_BUSY || rc == SQLITE_LOCKED) {
            (*busy_retries)++;
            struct timespec nap = {0, 1000000L}; /* 1ms */
            nanosleep(&nap, NULL);
            continue;
        }
        return rc;
    }
    return SQLITE_BUSY;
}

static void *wal_worker(void *arg) {
    WorkerArg *wa = (WorkerArg *)arg;
    sqlite3 *db = NULL;
    if (sqlite3_open_v2(wa->db_path, &db, SQLITE_OPEN_READWRITE, NULL) != SQLITE_OK) {
        wa->errors++;
        return NULL;
    }
    sqlite3_busy_timeout(db, 10000);

    pthread_mutex_lock(wa->start_mu);
    (*(wa->ready_count))++;
    pthread_cond_broadcast(wa->start_cv);
    while (!(*(wa->go_flag))) {
        pthread_cond_wait(wa->start_cv, wa->start_mu);
    }
    pthread_mutex_unlock(wa->start_mu);

    sqlite3_stmt *ins_stmt = NULL;
    sqlite3_stmt *upd_stmt = NULL;
    if (sqlite3_prepare_v2(db, "INSERT INTO ops(tid, seq, val) VALUES(?1, ?2, ?3);", -1, &ins_stmt, NULL) != SQLITE_OK ||
        sqlite3_prepare_v2(db, "UPDATE totals SET acc = acc + ?1 WHERE k = 1;", -1, &upd_stmt, NULL) != SQLITE_OK) {
        wa->errors++;
        if (ins_stmt) sqlite3_finalize(ins_stmt);
        if (upd_stmt) sqlite3_finalize(upd_stmt);
        sqlite3_close_v2(db);
        return NULL;
    }

    for (int s = 0; s < wa->iters; s++) {
        int val = wa->tid * 1000 + s + 1;
        if (exec_retry_busy(db, "BEGIN IMMEDIATE;", &wa->busy_retries) != SQLITE_OK) {
            wa->errors++;
            break;
        }
        sqlite3_reset(ins_stmt);
        sqlite3_bind_int(ins_stmt, 1, wa->tid);
        sqlite3_bind_int(ins_stmt, 2, s);
        sqlite3_bind_int(ins_stmt, 3, val);
        int rc1 = sqlite3_step(ins_stmt);
        if (rc1 != SQLITE_DONE) {
            exec_retry_busy(db, "ROLLBACK;", &wa->busy_retries);
            wa->errors++;
            break;
        }

        if ((s % 5) == 0) {
            if (exec_retry_busy(db, "SAVEPOINT sp; INSERT INTO ops(tid, seq, val) VALUES(-1, -1, 999999); ROLLBACK TO sp; RELEASE sp;", &wa->busy_retries) != SQLITE_OK) {
                exec_retry_busy(db, "ROLLBACK;", &wa->busy_retries);
                wa->errors++;
                break;
            }
        }

        sqlite3_reset(upd_stmt);
        sqlite3_bind_int(upd_stmt, 1, val);
        int rc2 = sqlite3_step(upd_stmt);
        if (rc2 != SQLITE_DONE) {
            exec_retry_busy(db, "ROLLBACK;", &wa->busy_retries);
            wa->errors++;
            break;
        }

        if (exec_retry_busy(db, "COMMIT;", &wa->busy_retries) != SQLITE_OK) {
            exec_retry_busy(db, "ROLLBACK;", &wa->busy_retries);
            wa->errors++;
            break;
        }
        wa->local_sum += val;
        wa->committed++;
    }

    sqlite3_finalize(ins_stmt);
    sqlite3_finalize(upd_stmt);
    sqlite3_close_v2(db);
    return NULL;
}

int main(int argc, char **argv) {
    if (argc < 4) {
        fprintf(stderr, "usage: %s <db_path> <threads> <iters>\n", argv[0]);
        return 2;
    }
    const char *db_path = argv[1];
    int nthreads = atoi(argv[2]);
    int iters = atoi(argv[3]);
    if (nthreads < 1 || nthreads > 64 || iters < 1) return 2;

    int prc = test_pthread_semantics();
    if (prc != 0) {
        printf("FAIL|pthread_semantics|code=%d\n", prc);
        return 1;
    }

    unlink(db_path);
    sqlite3 *db = NULL;
    if (sqlite3_open_v2(db_path, &db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE, NULL) != SQLITE_OK) {
        printf("FAIL|open_init\n");
        return 1;
    }
    char *err = NULL;
    int rc = sqlite3_exec(db,
        "PRAGMA journal_mode=WAL;"
        "PRAGMA synchronous=NORMAL;"
        "CREATE TABLE ops(tid INT NOT NULL, seq INT NOT NULL, val INT NOT NULL, PRIMARY KEY(tid, seq));"
        "CREATE TABLE totals(k INTEGER PRIMARY KEY, acc INTEGER NOT NULL);"
        "INSERT INTO totals(k, acc) VALUES(1, 0);",
        NULL, NULL, &err);
    if (rc != SQLITE_OK) {
        printf("FAIL|schema|msg=%s\n", err ? err : "");
        sqlite3_free(err);
        sqlite3_close_v2(db);
        return 1;
    }

    pthread_mutex_t start_mu = PTHREAD_MUTEX_INITIALIZER;
    pthread_cond_t start_cv = PTHREAD_COND_INITIALIZER;
    int go_flag = 0;
    int ready_count = 0;

    WorkerArg args[64];
    pthread_t tids[64];
    for (int i = 0; i < nthreads; i++) {
        args[i].tid = i;
        args[i].iters = iters;
        args[i].db_path = db_path;
        args[i].start_mu = &start_mu;
        args[i].start_cv = &start_cv;
        args[i].go_flag = &go_flag;
        args[i].ready_count = &ready_count;
        args[i].total_threads = nthreads;
        args[i].local_sum = 0;
        args[i].committed = 0;
        args[i].busy_retries = 0;
        args[i].errors = 0;
        if (pthread_create(&tids[i], NULL, wal_worker, &args[i]) != 0) {
            printf("FAIL|pthread_create|i=%d\n", i);
            sqlite3_close_v2(db);
            return 1;
        }
    }

    pthread_mutex_lock(&start_mu);
    while (ready_count < nthreads) {
        pthread_cond_wait(&start_cv, &start_mu);
    }
    uint64_t t0 = monotonic_us();
    go_flag = 1;
    pthread_cond_broadcast(&start_cv);
    pthread_mutex_unlock(&start_mu);

    long long expected_sum = 0;
    int total_committed = 0;
    int total_retries = 0;
    int total_errors = 0;
    for (int i = 0; i < nthreads; i++) {
        pthread_join(tids[i], NULL);
        expected_sum += args[i].local_sum;
        total_committed += args[i].committed;
        total_retries += args[i].busy_retries;
        total_errors += args[i].errors;
    }
    uint64_t elapsed_us = monotonic_us() - t0;

    int log_f = 0, ckpt_f = 0;
    sqlite3_wal_checkpoint_v2(db, NULL, SQLITE_CHECKPOINT_TRUNCATE, &log_f, &ckpt_f);

    sqlite3_stmt *q = NULL;
    long long db_count = -1, db_sum = -1, acc_val = -1;
    if (sqlite3_prepare_v2(db, "SELECT COUNT(*), COALESCE(SUM(val), 0), (SELECT acc FROM totals WHERE k=1) FROM ops;", -1, &q, NULL) == SQLITE_OK) {
        if (sqlite3_step(q) == SQLITE_ROW) {
            db_count = sqlite3_column_int64(q, 0);
            db_sum = sqlite3_column_int64(q, 1);
            acc_val = sqlite3_column_int64(q, 2);
        }
        sqlite3_finalize(q);
    }

    char ic_buf[64] = {0};
    if (sqlite3_prepare_v2(db, "PRAGMA integrity_check;", -1, &q, NULL) == SQLITE_OK) {
        if (sqlite3_step(q) == SQLITE_ROW) {
            const char *txt = (const char *)sqlite3_column_text(q, 0);
            if (txt) snprintf(ic_buf, sizeof(ic_buf), "%s", txt);
        }
        sqlite3_finalize(q);
    }
    sqlite3_close_v2(db);

    long long want_rows = (long long)nthreads * (long long)iters;
    int ok = (total_errors == 0 && total_committed == want_rows && db_count == want_rows &&
              db_sum == expected_sum && acc_val == expected_sum && strcmp(ic_buf, "ok") == 0);

    printf("CONCURRENCY|threads=%d|iters=%d|committed=%lld|sum=%lld|acc=%lld|retries=%d|integrity=%s|elapsed_us=%llu|status=%s\n",
           nthreads, iters, db_count, db_sum, acc_val, total_retries, ic_buf,
           (unsigned long long)elapsed_us, ok ? "PASS" : "FAIL");
    return ok ? 0 : 1;
}
