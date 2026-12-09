<context>
<environment>
cwd: /work/nats
os: Linux 6.18.33.2-microsoft-standard-WSL2 (x86_64)
shell: sh (commands run in bash -lc)
date: 2026-12-09
git repository: /work/nats
</environment>
</context>

In a 3-node JetStream cluster, publishes to an R3 stream time out while the JetStream lock on the stream leader is held for a few seconds, even though they should not need that lock. Find the cause, fix it without changing lock ordering, and add a regression test.
