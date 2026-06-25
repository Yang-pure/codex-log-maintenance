# Codex Log Maintenance / Codex 日志维护

## English

### Overview

`codex-log-maintenance` is used to inspect, shrink, and control the growth of Codex SQLite log databases, especially `~/.codex/logs_2.sqlite`.

It is designed for situations where:

* TRACE logs dominate the database.
* `logs_2.sqlite-wal` grows abnormally.
* SQLite log levels need to be counted and diagnosed.
* A trigger is needed to block future TRACE log inserts.
* The database should be cleaned without deleting useful DEBUG, INFO, WARN, or ERROR records.

The workflow is intentionally conservative: **diagnose first, clean only when evidence supports it or when the user explicitly requests cleanup.**

---

### Default Database Path

By default, the tool operates on:

```bash
~/.codex/logs_2.sqlite
```

For a custom database path, pass `--db` explicitly:

```bash
python scripts/manage_codex_logs.py --db /path/to/logs_2.sqlite --json
```

---

### Dry Diagnosis

Before changing anything, run a dry diagnosis:

```bash
python scripts/manage_codex_logs.py --json
```

This reports:

* Main database size
* WAL file size
* SHM file size
* Total row count
* Log level counts
* Log level percentages
* TRACE ratio
* Whether TRACE appears suspicious or dominant

TRACE should be treated as suspicious when:

* It is the largest log level, or
* It accounts for at least 50% of all rows.

TRACE should be treated as dominant when:

* It accounts for 80% or more of all rows, and
* Sampling shows that it is still growing.

---

### Growth Sampling

To confirm whether the log database is still growing, run a short sample:

```bash
python scripts/manage_codex_logs.py --sample-count 3 --sample-delay 5 --json
```

This takes 3 samples with a 5-second delay between samples.

Use this when:

* WAL size is increasing.
* TRACE rows appear dominant.
* You need evidence before applying cleanup.

---

### Cleanup

Apply cleanup only when clearly warranted or explicitly requested:

```bash
python scripts/manage_codex_logs.py --apply --json
```

Apply mode does the following:

1. Verifies the target database is a Codex log database.
2. Creates the trigger `block_trace_log_inserts`.
3. Deletes existing rows where `level = 'TRACE'`.
4. Preserves DEBUG, INFO, WARN, and ERROR records.
5. Runs `VACUUM`.
6. Truncates WAL using:

```sql
PRAGMA wal_checkpoint(TRUNCATE);
```

---

### Safety Rules

Do **not** run `--apply` on arbitrary SQLite databases.

The target database must:

* Contain a `logs` table.
* Contain a `level` column.
* Be intended for Codex logs.

Cleanup must only delete rows where:

```sql
level = 'TRACE'
```

Do not delete DEBUG, INFO, WARN, or ERROR records.

If the database is locked, stop and report the lock. Do not force deletion.

If only statistics are requested, run dry diagnosis only and do not modify the database.

If the `sqlite3` CLI is unavailable, use:

* `scripts/manage_codex_logs.py`, or
* Python’s built-in `sqlite3` module.

---

### Verification

After cleanup, verify the result:

```bash
python scripts/manage_codex_logs.py --json
python -m unittest discover -s tests -v
```

Expected post-cleanup signs:

* TRACE count is `0`.
* Trigger `block_trace_log_inserts` exists.
* Main database size is smaller after `VACUUM`.
* WAL size is `0`, or no longer growing after checkpoint.
* Unit tests pass.

---

### Common Mistakes

| Mistake                                    | Correction                                                                  |
| ------------------------------------------ | --------------------------------------------------------------------------- |
| Deleting all low-level logs                | Delete only rows where `level = 'TRACE'`.                                   |
| Running cleanup without evidence           | Run dry diagnosis first and report level percentages.                       |
| Assuming `sqlite3` CLI exists              | Use the bundled Python script or Python’s standard `sqlite3` module.        |
| Forgetting WAL size                        | Check both `logs_2.sqlite` and `logs_2.sqlite-wal`.                         |
| Forcing cleanup on a locked database       | Stop and report the lock instead.                                           |
| Applying cleanup to unrelated SQLite files | Only operate on Codex log databases with a `logs` table and `level` column. |

---

### Typical Workflow

```bash
# 1. Diagnose the default Codex log database
python scripts/manage_codex_logs.py --json

# 2. Optional: confirm growth
python scripts/manage_codex_logs.py --sample-count 3 --sample-delay 5 --json

# 3. Apply cleanup only when warranted
python scripts/manage_codex_logs.py --apply --json

# 4. Verify cleanup and tests
python scripts/manage_codex_logs.py --json
python -m unittest discover -s tests -v
```

---

### Custom Path Example

```bash
python scripts/manage_codex_logs.py --db /path/to/logs_2.sqlite --json
python scripts/manage_codex_logs.py --db /path/to/logs_2.sqlite --apply --json
```

Only use a custom path when the file is known to be a Codex log database.

---

## 中文

### 概述

`codex-log-maintenance` 用于检查、压缩并控制 Codex SQLite 日志数据库的增长，尤其是默认日志文件：

```bash
~/.codex/logs_2.sqlite
```

它主要适用于以下情况：

* TRACE 日志占比过高。
* `logs_2.sqlite-wal` 文件异常膨胀。
* 需要统计 SQLite 日志等级数量。
* 需要阻止未来继续插入 TRACE 日志。
* 想清理日志体积，但保留 DEBUG、INFO、WARN、ERROR 等有价值记录。

该工具的原则是：**先诊断，再清理。只有在证据表明 TRACE 是主要问题，或者用户明确要求清理时，才执行修改操作。**

---

### 默认数据库路径

默认操作对象是：

```bash
~/.codex/logs_2.sqlite
```

如果需要指定其他路径，必须显式传入 `--db`：

```bash
python scripts/manage_codex_logs.py --db /path/to/logs_2.sqlite --json
```

---

### 干运行诊断

修改数据库前，先运行诊断：

```bash
python scripts/manage_codex_logs.py --json
```

诊断会输出：

* 主数据库大小
* WAL 文件大小
* SHM 文件大小
* 总日志行数
* 各日志等级数量
* 各日志等级百分比
* TRACE 占比
* TRACE 是否可疑或占主导

当满足以下任一条件时，应将 TRACE 视为可疑：

* TRACE 是数量最多的日志等级。
* TRACE 占总行数至少 50%。

当满足以下条件时，可认为 TRACE 占主导：

* TRACE 占总行数 80% 或以上。
* 采样显示 TRACE 仍在持续增长。

---

### 增长采样

如果需要确认数据库是否还在增长，可以运行短时间采样：

```bash
python scripts/manage_codex_logs.py --sample-count 3 --sample-delay 5 --json
```

该命令会采样 3 次，每次间隔 5 秒。

适用场景：

* WAL 文件仍在变大。
* TRACE 日志占比明显过高。
* 执行清理前需要进一步证据。

---

### 执行清理

只有在确认需要清理，或用户明确要求时，才运行：

```bash
python scripts/manage_codex_logs.py --apply --json
```

`--apply` 模式会执行以下操作：

1. 确认目标数据库是 Codex 日志数据库。
2. 创建触发器 `block_trace_log_inserts`。
3. 删除已有的 `level = 'TRACE'` 记录。
4. 保留 DEBUG、INFO、WARN、ERROR 记录。
5. 执行 `VACUUM` 压缩主数据库。
6. 使用以下语句截断 WAL：

```sql
PRAGMA wal_checkpoint(TRUNCATE);
```

---

### 安全规则

不要对任意 SQLite 数据库运行 `--apply`。

目标数据库必须满足：

* 包含 `logs` 表。
* 包含 `level` 字段。
* 明确是 Codex 日志数据库。

清理时只能删除：

```sql
level = 'TRACE'
```

不能删除 DEBUG、INFO、WARN、ERROR 记录。

如果数据库被锁定，应停止操作并报告锁定情况，不要强制删除。

如果用户只是要求查看统计信息，只运行干诊断，不修改数据库。

如果系统没有安装 `sqlite3` 命令行工具，应使用：

* `scripts/manage_codex_logs.py`，或
* Python 标准库中的 `sqlite3` 模块。

---

### 清理后验证

执行清理后，运行：

```bash
python scripts/manage_codex_logs.py --json
python -m unittest discover -s tests -v
```

预期结果：

* TRACE 数量为 `0`。
* 触发器 `block_trace_log_inserts` 存在。
* `VACUUM` 后主数据库体积变小。
* WAL 文件大小为 `0`，或 checkpoint 后不再增长。
* 单元测试通过。

---

### 常见错误

| 错误                    | 正确做法                                        |
| --------------------- | ------------------------------------------- |
| 删除所有低等级日志             | 只删除 `level = 'TRACE'` 的记录。                  |
| 没有证据就清理               | 先运行干诊断，并展示各等级百分比。                           |
| 假设系统一定有 `sqlite3` CLI | 使用项目自带 Python 脚本或 Python 标准库 `sqlite3`。     |
| 忘记检查 WAL 文件           | 同时检查 `logs_2.sqlite` 和 `logs_2.sqlite-wal`。 |
| 数据库被锁仍强制处理            | 停止并报告锁定情况。                                  |
| 对无关 SQLite 文件执行清理     | 只处理包含 `logs` 表和 `level` 字段的 Codex 日志数据库。    |

---

### 推荐流程

```bash
# 1. 诊断默认 Codex 日志数据库
python scripts/manage_codex_logs.py --json

# 2. 可选：确认是否仍在增长
python scripts/manage_codex_logs.py --sample-count 3 --sample-delay 5 --json

# 3. 只有在证据充分时才执行清理
python scripts/manage_codex_logs.py --apply --json

# 4. 清理后验证
python scripts/manage_codex_logs.py --json
python -m unittest discover -s tests -v
```

---

### 自定义路径示例

```bash
python scripts/manage_codex_logs.py --db /path/to/logs_2.sqlite --json
python scripts/manage_codex_logs.py --db /path/to/logs_2.sqlite --apply --json
```

只有在确认该文件确实是 Codex 日志数据库时，才应使用自定义路径执行清理。

---

## License / 许可证

This maintenance workflow may be used and modified as part of Codex-related tooling.

该维护流程可作为 Codex 相关工具的一部分使用和修改。
