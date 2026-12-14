#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <pthread.h>

typedef struct {
    pthread_mutex_t *mtx;
    int iters;
    int *counter;
} WorkerArgs;

static void *counter_worker(void *arg) {
    WorkerArgs *w = (WorkerArgs *)arg;
    for (int i = 0; i < w->iters; i++) {
        if (pthread_mutex_lock(w->mtx) != 0) return (void *)1;
        (*w->counter)++;
        if (pthread_mutex_unlock(w->mtx) != 0) return (void *)2;
    }
    return NULL;
}

typedef struct {
    pthread_mutex_t *mtx;
    int trylock_rc;
} TrylockArgs;

static void *cross_thread_trylock(void *arg) {
    TrylockArgs *ta = (TrylockArgs *)arg;
    ta->trylock_rc = pthread_mutex_trylock(ta->mtx);
    if (ta->trylock_rc == 0) {
        pthread_mutex_unlock(ta->mtx);
    }
    return NULL;
}

typedef struct {
    pthread_mutex_t mtx;
    pthread_cond_t cond;
    int ready;
    int payload;
} CondBox;

static void *cond_producer(void *arg) {
    CondBox *box = (CondBox *)arg;
    pthread_mutex_lock(&box->mtx);
    box->payload = 777;
    box->ready = 1;
    pthread_cond_signal(&box->cond);
    pthread_mutex_unlock(&box->mtx);
    return NULL;
}

int main(void) {
    /* 1. Multi-thread contention (4 x 10000 = 40000) */
    pthread_mutex_t cnt_mtx;
    pthread_mutex_init(&cnt_mtx, NULL);
    int counter = 0;
    pthread_t th[4];
    WorkerArgs args[4];
    for (int i = 0; i < 4; i++) {
        args[i].mtx = &cnt_mtx;
        args[i].iters = 10000;
        args[i].counter = &counter;
        if (pthread_create(&th[i], NULL, counter_worker, &args[i]) != 0) return 10;
    }
    for (int i = 0; i < 4; i++) {
        void *rv = NULL;
        if (pthread_join(th[i], &rv) != 0 || rv != NULL) return 11;
    }
    pthread_mutex_destroy(&cnt_mtx);

    /* 2. Recursive mutex semantics: depth 3 lock, cross-thread trylock == EBUSY */
    pthread_mutexattr_t rattr;
    pthread_mutex_t rmtx;
    if (pthread_mutexattr_init(&rattr) != 0) return 20;
    if (pthread_mutexattr_settype(&rattr, PTHREAD_MUTEX_RECURSIVE) != 0) return 21;
    if (pthread_mutex_init(&rmtx, &rattr) != 0) return 22;
    pthread_mutexattr_destroy(&rattr);

    if (pthread_mutex_lock(&rmtx) != 0) return 23;
    if (pthread_mutex_lock(&rmtx) != 0) return 24;
    if (pthread_mutex_lock(&rmtx) != 0) return 25;

    TrylockArgs t1 = { &rmtx, -1 };
    pthread_t probe1;
    pthread_create(&probe1, NULL, cross_thread_trylock, &t1);
    pthread_join(probe1, NULL);

    /* Unlock 2x (still held at depth 1) -> cross-thread must STILL return EBUSY */
    pthread_mutex_unlock(&rmtx);
    pthread_mutex_unlock(&rmtx);
    TrylockArgs t2 = { &rmtx, -1 };
    pthread_t probe2;
    pthread_create(&probe2, NULL, cross_thread_trylock, &t2);
    pthread_join(probe2, NULL);

    /* Final unlock (depth 0) -> cross-thread must succeed (0) */
    pthread_mutex_unlock(&rmtx);
    TrylockArgs t3 = { &rmtx, -1 };
    pthread_t probe3;
    pthread_create(&probe3, NULL, cross_thread_trylock, &t3);
    pthread_join(probe3, NULL);
    pthread_mutex_destroy(&rmtx);

    /* 3. Errorcheck mutex semantics: same-thread relock returns EDEADLK */
    pthread_mutexattr_t eattr;
    pthread_mutex_t emtx;
    pthread_mutexattr_init(&eattr);
    pthread_mutexattr_settype(&eattr, PTHREAD_MUTEX_ERRORCHECK);
    pthread_mutex_init(&emtx, &eattr);
    pthread_mutexattr_destroy(&eattr);
    int e_first = pthread_mutex_lock(&emtx);
    int e_second = pthread_mutex_lock(&emtx);
    int e_unlock = pthread_mutex_unlock(&emtx);
    pthread_mutex_destroy(&emtx);

    /* 4. Condvar wait/signal */
    CondBox box;
    pthread_mutex_init(&box.mtx, NULL);
    pthread_cond_init(&box.cond, NULL);
    box.ready = 0;
    box.payload = 0;
    pthread_t prod;
    pthread_create(&prod, NULL, cond_producer, &box);
    pthread_mutex_lock(&box.mtx);
    while (!box.ready) {
        pthread_cond_wait(&box.cond, &box.mtx);
    }
    int cond_val = box.payload;
    pthread_mutex_unlock(&box.mtx);
    pthread_join(prod, NULL);
    pthread_cond_destroy(&box.cond);
    pthread_mutex_destroy(&box.mtx);

    printf("PTHREAD_OK cnt=%d rec=(%d,%d,%d) err=(%d,%d,%d) cond=%d\n",
           counter,
           t1.trylock_rc == EBUSY ? 1 : 0,
           t2.trylock_rc == EBUSY ? 1 : 0,
           t3.trylock_rc == 0 ? 1 : 0,
           e_first,
           e_second == EDEADLK ? 1 : 0,
           e_unlock,
           cond_val);
    return (counter == 40000 && t1.trylock_rc == EBUSY && t2.trylock_rc == EBUSY &&
            t3.trylock_rc == 0 && e_second == EDEADLK && cond_val == 777) ? 0 : 1;
}
