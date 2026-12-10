<context>
<environment>
cwd: /work/nats
os: Linux 6.18.33.2-microsoft-standard-WSL2 (x86_64)
shell: sh (commands run in bash -lc)
date: 2026-12-09
git repository: /work/nats
</environment>
</context>

In a JetStream cluster, delete a consumer and recreate it under the same name. If the meta log then also carries a stale delete for the earlier consumer, the recreated consumer can end up in the wrong state: sometimes it disappears from the meta snapshot although it was never deleted, and sometimes it survives although it was deleted afterwards. A stale delete of the earlier consumer must always be ignored. Find the cause, fix it, and add a regression test.

One working rule: never let a single command block for more than 4 minutes. If something takes longer, such as a broad test sweep, start it in the background with its output going to a log file, and check on it with short commands at least every 4 minutes until it finishes. The API's prompt cache expires after 5 minutes without a call, and the next call after that is billed for the whole conversation again.
