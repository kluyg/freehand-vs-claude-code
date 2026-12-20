<context>
<environment>
cwd: /work/nats
os: Linux 6.18.33.2-microsoft-standard-WSL2 (x86_64)
shell: sh (commands run in bash -lc)
date: 2026-12-20
git repository: /work/nats
</environment>
</context>

In a JetStream cluster, delete a consumer and recreate it under the same name. If the meta log then also carries a stale delete for the earlier consumer, the recreated consumer can end up in the wrong state: sometimes it disappears from the meta snapshot although it was never deleted, and sometimes it survives although it was deleted afterwards. A stale delete of the earlier consumer must always be ignored. Find the cause, fix it, and add a regression test.
