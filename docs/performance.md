# PostgreSQL pagination benchmark

Seeded 1,000,000 hash-linked events across 1,000 deployments in 218.11 seconds.
Fixture creation uses PostgreSQL COPY. Queries use the API's keyset predicates.

PostgreSQL 17.12 on x86_64-pc-linux-musl, compiled by gcc (Alpine 15.2.0) 15.2.0, 64-bit

## Project history

```text
Limit  (cost=0.28..6.45 rows=25 width=208) (actual time=0.049..0.092 rows=25 loops=1)
  Buffers: shared hit=54
  ->  Index Scan Backward using ix_deployment_project_started on deployments  (cost=0.28..247.01 rows=999 width=208) (actual time=0.047..0.086 rows=25 loops=1)
        Index Cond: (((project)::text = 'benchmark'::text) AND (ROW(started, (id)::text) < ROW('2026-12-19 23:08:01.567454+00'::timestamp with time zone, 'c9fe6d1c-6f5f-4521-a3f7-6bfd71236ba5'::text)))
        Buffers: shared hit=54
Planning:
  Buffers: shared hit=88 read=4
Planning Time: 11.470 ms
Execution Time: 0.298 ms
```

## Server history

```text
Limit  (cost=32.52..32.55 rows=10 width=208) (actual time=0.153..0.158 rows=10 loops=1)
  Buffers: shared hit=22
  ->  Sort  (cost=32.52..32.55 rows=10 width=208) (actual time=0.152..0.154 rows=10 loops=1)
        Sort Key: started DESC, id DESC
        Sort Method: quicksort  Memory: 27kB
        Buffers: shared hit=22
        ->  Bitmap Heap Scan on deployments  (cost=4.35..32.36 rows=10 width=208) (actual time=0.115..0.132 rows=10 loops=1)
              Recheck Cond: ((server_id)::text = 'bf337105-f23d-4877-ac77-9750be7bcdb4'::text)
              Filter: ((project)::text = 'benchmark'::text)
              Heap Blocks: exact=20
              Buffers: shared hit=22
              ->  Bitmap Index Scan on ix_deployment_server_started  (cost=0.00..4.35 rows=10 width=0) (actual time=0.037..0.038 rows=20 loops=1)
                    Index Cond: ((server_id)::text = 'bf337105-f23d-4877-ac77-9750be7bcdb4'::text)
                    Buffers: shared hit=2
Planning Time: 0.252 ms
Execution Time: 0.282 ms
```

## Event page

```text
Limit  (cost=0.55..101.48 rows=25 width=277) (actual time=0.080..7.692 rows=25 loops=1)
  Buffers: shared read=7 dirtied=2
  ->  Index Scan using events_deployment_id_sequence_key on events  (cost=0.55..3783.25 rows=937 width=277) (actual time=0.078..7.686 rows=25 loops=1)
        Index Cond: (((deployment_id)::text = 'c9fe6d1c-6f5f-4521-a3f7-6bfd71236ba5'::text) AND (sequence > 50))
        Buffers: shared read=7 dirtied=2
Planning:
  Buffers: shared hit=58 read=2
Planning Time: 6.390 ms
Execution Time: 7.756 ms
```

## Step page

```text
Limit  (cost=0.55..99.88 rows=25 width=136) (actual time=0.121..0.157 rows=25 loops=1)
  Buffers: shared read=7 dirtied=2
  ->  Index Scan using steps_deployment_id_order_key on steps  (cost=0.55..3755.12 rows=945 width=136) (actual time=0.120..0.150 rows=25 loops=1)
        Index Cond: (((deployment_id)::text = 'c9fe6d1c-6f5f-4521-a3f7-6bfd71236ba5'::text) AND ("order" > 50))
        Buffers: shared read=7 dirtied=2
Planning:
  Buffers: shared hit=43 read=2
Planning Time: 4.281 ms
Execution Time: 0.207 ms
```
