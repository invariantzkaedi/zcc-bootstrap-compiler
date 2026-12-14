#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "sqlite3.h"

static int g_failures = 0;

static void check_cond(int cond, const char *label, const char *detail) {
    if (!cond) {
        g_failures++;
        printf("FAIL|%s|%s\n", label, detail ? detail : "");
    } else {
        printf("PASS|%s\n", label);
    }
}

static void exec_sql(sqlite3 *db, const char *sql, const char *label) {
    char *errmsg = NULL;
    int rc = sqlite3_exec(db, sql, NULL, NULL, &errmsg);
    if (rc != SQLITE_OK) {
        g_failures++;
        printf("FAIL|%s|rc=%d msg=%s\n", label, rc, errmsg ? errmsg : "(null)");
        sqlite3_free(errmsg);
    } else {
        printf("PASS|%s\n", label);
    }
}

/* Custom scalar UDF to test function pointer ABI callbacks into/out of SQLite */
static void udf_rot_xor(sqlite3_context *ctx, int argc, sqlite3_value **argv) {
    if (argc != 2 || sqlite3_value_type(argv[0]) == SQLITE_NULL || sqlite3_value_type(argv[1]) == SQLITE_NULL) {
        sqlite3_result_null(ctx);
        return;
    }
    sqlite3_int64 a = sqlite3_value_int64(argv[0]);
    sqlite3_int64 b = sqlite3_value_int64(argv[1]);
    sqlite3_int64 res = (a * 31) ^ (b + 17);
    sqlite3_result_int64(ctx, res);
}

/* Custom aggregate UDF to verify step/final callbacks and aggregate state */
typedef struct {
    sqlite3_int64 sum;
    sqlite3_int64 count;
} HarmState;

static void agg_weighted_step(sqlite3_context *ctx, int argc, sqlite3_value **argv) {
    HarmState *st = (HarmState *)sqlite3_aggregate_context(ctx, (int)sizeof(HarmState));
    if (!st || argc != 2) return;
    if (sqlite3_value_type(argv[0]) == SQLITE_NULL || sqlite3_value_type(argv[1]) == SQLITE_NULL) return;
    st->sum += sqlite3_value_int64(argv[0]) * sqlite3_value_int64(argv[1]);
    st->count += sqlite3_value_int64(argv[1]);
}

static void agg_weighted_final(sqlite3_context *ctx) {
    HarmState *st = (HarmState *)sqlite3_aggregate_context(ctx, 0);
    if (!st || st->count == 0) {
        sqlite3_result_null(ctx);
        return;
    }
    sqlite3_result_int64(ctx, st->sum / st->count);
}

int main(int argc, char **argv) {
    const char *db_path = (argc > 1) ? argv[1] : ":memory:";
    sqlite3 *db = NULL;
    sqlite3_stmt *stmt = NULL;
    int rc;

    /* 1. Library metadata and threadsafety */
    printf("META|version=%s|num=%d|threadsafe=%d\n",
           sqlite3_libversion(), sqlite3_libversion_number(), sqlite3_threadsafe());
    check_cond(strcmp(sqlite3_libversion(), "3.45.0") == 0, "libversion_3_45_0", sqlite3_libversion());
    check_cond(sqlite3_libversion_number() == 3045000, "libversion_number", NULL);
    check_cond(sqlite3_threadsafe() >= 1, "threadsafe_enabled", NULL);

    /* 2. Open DB, WAL mode, FK enforcement */
    rc = sqlite3_open_v2(db_path, &db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE, NULL);
    check_cond(rc == SQLITE_OK && db != NULL, "open_v2", db ? sqlite3_errmsg(db) : "null");
    if (!db) return 1;

    exec_sql(db, "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON;", "pragmas_wal_fk");

    /* 3. DDL, Constraints, FK CASCADE, Triggers, ALTER TABLE */
    exec_sql(db,
        "CREATE TABLE dept("
        "  id INTEGER PRIMARY KEY,"
        "  name TEXT NOT NULL UNIQUE,"
        "  budget INTEGER CHECK(budget >= 0)"
        ");"
        "CREATE TABLE emp("
        "  id INTEGER PRIMARY KEY,"
        "  dept_id INTEGER NOT NULL REFERENCES dept(id) ON DELETE CASCADE,"
        "  name TEXT NOT NULL,"
        "  salary INTEGER NOT NULL,"
        "  payload BLOB"
        ");"
        "CREATE TABLE audit_log("
        "  seq INTEGER PRIMARY KEY AUTOINCREMENT,"
        "  evt TEXT NOT NULL"
        ");"
        "CREATE TRIGGER tr_emp_ins AFTER INSERT ON emp BEGIN "
        "  INSERT INTO audit_log(evt) VALUES('INS:' || NEW.name || ':' || NEW.salary);"
        "END;"
        "ALTER TABLE dept ADD COLUMN tag TEXT DEFAULT 'core';",
        "ddl_trigger_alter");

    /* 4. Bound parameters, INT64 extremes, NaN->NULL, BLOB roundtrip */
    rc = sqlite3_prepare_v2(db, "INSERT INTO dept(id, name, budget, tag) VALUES(?1, ?2, ?3, ?4)", -1, &stmt, NULL);
    check_cond(rc == SQLITE_OK, "prep_dept_ins", sqlite3_errmsg(db));
    sqlite3_bind_int64(stmt, 1, 1);
    sqlite3_bind_text(stmt, 2, "compiler", -1, SQLITE_STATIC);
    sqlite3_bind_int64(stmt, 3, 500000);
    sqlite3_bind_text(stmt, 4, "sys", -1, SQLITE_STATIC);
    check_cond(sqlite3_step(stmt) == SQLITE_DONE, "step_dept_1", NULL);
    sqlite3_reset(stmt);
    sqlite3_clear_bindings(stmt);
    sqlite3_bind_int64(stmt, 1, 2);
    sqlite3_bind_text(stmt, 2, "runtime", -1, SQLITE_STATIC);
    sqlite3_bind_int64(stmt, 3, 300000);
    sqlite3_bind_null(stmt, 4);
    check_cond(sqlite3_step(stmt) == SQLITE_DONE, "step_dept_2", NULL);
    sqlite3_finalize(stmt);
    stmt = NULL;

    /* BLOB + INT64 + NaN bind test */
    exec_sql(db, "CREATE TABLE kv(k INTEGER PRIMARY KEY, big INT, dbl REAL, raw BLOB);", "ddl_kv");
    const unsigned char raw_blob[8] = {0xde, 0xad, 0xbe, 0xef, 0x00, 0x42, 0x7f, 0xff};
    rc = sqlite3_prepare_v2(db, "INSERT INTO kv(k, big, dbl, raw) VALUES(?1, ?2, ?3, ?4)", -1, &stmt, NULL);
    check_cond(rc == SQLITE_OK, "prep_kv_ins", NULL);
    sqlite3_bind_int64(stmt, 1, 1);
    sqlite3_bind_int64(stmt, 2, INT64_MAX);
    sqlite3_bind_double(stmt, 3, NAN);
    sqlite3_bind_blob(stmt, 4, raw_blob, 8, SQLITE_STATIC);
    check_cond(sqlite3_step(stmt) == SQLITE_DONE, "step_kv_1", NULL);
    sqlite3_reset(stmt);
    sqlite3_bind_int64(stmt, 1, 2);
    sqlite3_bind_int64(stmt, 2, INT64_MIN);
    sqlite3_bind_double(stmt, 3, -12.375);
    sqlite3_bind_blob(stmt, 4, raw_blob, 0, SQLITE_STATIC);
    check_cond(sqlite3_step(stmt) == SQLITE_DONE, "step_kv_2", NULL);
    sqlite3_finalize(stmt);
    stmt = NULL;

    rc = sqlite3_prepare_v2(db, "SELECT big, typeof(dbl), dbl, raw FROM kv ORDER BY k", -1, &stmt, NULL);
    check_cond(rc == SQLITE_OK, "prep_kv_sel", NULL);
    if (sqlite3_step(stmt) == SQLITE_ROW) {
        sqlite3_int64 b1 = sqlite3_column_int64(stmt, 0);
        const char *tp1 = (const char *)sqlite3_column_text(stmt, 1);
        const void *bl = sqlite3_column_blob(stmt, 3);
        int blen = sqlite3_column_bytes(stmt, 3);
        check_cond(b1 == INT64_MAX && tp1 && strcmp(tp1, "null") == 0 && blen == 8 && memcmp(bl, raw_blob, 8) == 0,
                   "kv_row1_int64_nan_blob", NULL);
    } else {
        check_cond(0, "kv_row1_missing", NULL);
    }
    if (sqlite3_step(stmt) == SQLITE_ROW) {
        sqlite3_int64 b2 = sqlite3_column_int64(stmt, 0);
        double d2 = sqlite3_column_double(stmt, 2);
        check_cond(b2 == INT64_MIN && fabs(d2 - (-12.375)) < 1e-12, "kv_row2_int64_min_real", NULL);
    } else {
        check_cond(0, "kv_row2_missing", NULL);
    }
    sqlite3_finalize(stmt);
    stmt = NULL;

    /* 5. Nested savepoints + rollback */
    exec_sql(db,
        "BEGIN;"
        "INSERT INTO emp(id, dept_id, name, salary) VALUES(10, 1, 'Alice', 100);"
        "SAVEPOINT sp1;"
        "INSERT INTO emp(id, dept_id, name, salary) VALUES(11, 1, 'Bob', 200);"
        "SAVEPOINT sp2;"
        "DELETE FROM emp WHERE id=10;"
        "ROLLBACK TO sp2;"
        "RELEASE sp2;"
        "INSERT INTO emp(id, dept_id, name, salary) VALUES(12, 2, 'Carol', 150);"
        "RELEASE sp1;"
        "COMMIT;",
        "nested_savepoints");

    /* 6. UPSERT */
    exec_sql(db,
        "INSERT INTO emp(id, dept_id, name, salary) VALUES(11, 1, 'Bob', 250) "
        "ON CONFLICT(id) DO UPDATE SET salary = excluded.salary + 50 WHERE excluded.salary > emp.salary;",
        "upsert_conflict_update");

    /* 7. Recursive CTE + Window functions + Joins */
    rc = sqlite3_prepare_v2(db,
        "WITH RECURSIVE fib(n, a, b) AS ("
        "  SELECT 1, 0, 1 UNION ALL SELECT n+1, b, a+b FROM fib WHERE n < 10"
        ") SELECT GROUP_CONCAT(a, ',') FROM fib;",
        -1, &stmt, NULL);
    check_cond(rc == SQLITE_OK, "prep_fib_cte", NULL);
    if (sqlite3_step(stmt) == SQLITE_ROW) {
        const char *fibs = (const char *)sqlite3_column_text(stmt, 0);
        printf("DATA|fib10=%s\n", fibs ? fibs : "");
        check_cond(fibs && strcmp(fibs, "0,1,1,2,3,5,8,13,21,34") == 0, "recursive_cte_fib", fibs);
    } else {
        check_cond(0, "recursive_cte_fib_row", NULL);
    }
    sqlite3_finalize(stmt);
    stmt = NULL;

    rc = sqlite3_prepare_v2(db,
        "SELECT e.id, d.name, e.salary, "
        "SUM(e.salary) OVER (ORDER BY e.id ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS running "
        "FROM emp e JOIN dept d ON d.id = e.dept_id ORDER BY e.id;",
        -1, &stmt, NULL);
    check_cond(rc == SQLITE_OK, "prep_window", NULL);
    int wrows = 0;
    long long last_running = 0;
    while (sqlite3_step(stmt) == SQLITE_ROW) {
        wrows++;
        last_running = sqlite3_column_int64(stmt, 3);
    }
    printf("DATA|window_rows=%d|running_total=%lld\n", wrows, last_running);
    check_cond(wrows == 3 && last_running == 550, "window_running_total", NULL);
    sqlite3_finalize(stmt);
    stmt = NULL;

    /* 8. Built-in JSON */
    rc = sqlite3_prepare_v2(db,
        "SELECT json_extract(json_object('zcc', 64, 'arr', json_array(10, 20, 30)), '$.arr[1]');",
        -1, &stmt, NULL);
    check_cond(rc == SQLITE_OK, "prep_json", sqlite3_errmsg(db));
    if (sqlite3_step(stmt) == SQLITE_ROW) {
        int jv = sqlite3_column_int(stmt, 0);
        check_cond(jv == 20, "json_extract_20", NULL);
    } else {
        check_cond(0, "json_extract_row", NULL);
    }
    sqlite3_finalize(stmt);
    stmt = NULL;

    /* 9. Custom UDF scalar + aggregate callbacks */
    rc = sqlite3_create_function_v2(db, "rot_xor", 2, SQLITE_UTF8 | SQLITE_DETERMINISTIC, NULL, udf_rot_xor, NULL, NULL, NULL);
    check_cond(rc == SQLITE_OK, "register_scalar_udf", NULL);
    rc = sqlite3_create_function_v2(db, "weighted_avg", 2, SQLITE_UTF8, NULL, NULL, agg_weighted_step, agg_weighted_final, NULL);
    check_cond(rc == SQLITE_OK, "register_agg_udf", NULL);

    rc = sqlite3_prepare_v2(db,
        "SELECT rot_xor(7, 5), (SELECT weighted_avg(salary, dept_id) FROM emp);",
        -1, &stmt, NULL);
    check_cond(rc == SQLITE_OK, "prep_udf", NULL);
    if (sqlite3_step(stmt) == SQLITE_ROW) {
        sqlite3_int64 rx = sqlite3_column_int64(stmt, 0);
        sqlite3_int64 wa = sqlite3_column_int64(stmt, 1);
        /* rot_xor(7,5) = (7*31)^(5+17) = 217 ^ 22 = 207 */
        /* weighted_avg: (100*1 + 300*1 + 150*2) / (1+1+2) = 700/4 = 175 */
        printf("DATA|rot_xor=%lld|weighted_avg=%lld\n", (long long)rx, (long long)wa);
        check_cond(rx == 207 && wa == 175, "udf_scalar_and_agg", NULL);
    } else {
        check_cond(0, "udf_row", NULL);
    }
    sqlite3_finalize(stmt);
    stmt = NULL;

    /* 10. Negative constraint & FK cascade checks */
    char *errmsg = NULL;
    rc = sqlite3_exec(db, "INSERT INTO dept(id, name, budget) VALUES(3, 'bad', -1);", NULL, NULL, &errmsg);
    sqlite3_free(errmsg);
    check_cond(rc == SQLITE_CONSTRAINT, "negative_check_constraint", NULL);

    rc = sqlite3_exec(db, "SELECT FROM;", NULL, NULL, &errmsg);
    sqlite3_free(errmsg);
    check_cond(rc == SQLITE_ERROR, "negative_syntax_error", NULL);

    exec_sql(db, "DELETE FROM dept WHERE id=1;", "fk_cascade_delete_dept1");
    rc = sqlite3_prepare_v2(db, "SELECT COUNT(*) FROM emp;", -1, &stmt, NULL);
    check_cond(rc == SQLITE_OK, "prep_post_cascade", NULL);
    int emp_rem = (sqlite3_step(stmt) == SQLITE_ROW) ? sqlite3_column_int(stmt, 0) : -1;
    sqlite3_finalize(stmt);
    stmt = NULL;
    check_cond(emp_rem == 1, "fk_cascade_remaining_1", NULL);

    /* 11. WAL checkpoint and integrity check */
    rc = sqlite3_prepare_v2(db, "PRAGMA integrity_check;", -1, &stmt, NULL);
    check_cond(rc == SQLITE_OK, "prep_integrity", NULL);
    const char *ic = (sqlite3_step(stmt) == SQLITE_ROW) ? (const char *)sqlite3_column_text(stmt, 0) : "";
    check_cond(ic && strcmp(ic, "ok") == 0, "pragma_integrity_check_ok", ic);
    sqlite3_finalize(stmt);
    stmt = NULL;

    int log_frames = 0, ckpt_frames = 0;
    rc = sqlite3_wal_checkpoint_v2(db, NULL, SQLITE_CHECKPOINT_TRUNCATE, &log_frames, &ckpt_frames);
    check_cond(rc == SQLITE_OK, "wal_checkpoint_truncate", NULL);

    rc = sqlite3_close_v2(db);
    check_cond(rc == SQLITE_OK, "close_v2", NULL);

    printf("SUMMARY|failures=%d\n", g_failures);
    return g_failures == 0 ? 0 : 1;
}
